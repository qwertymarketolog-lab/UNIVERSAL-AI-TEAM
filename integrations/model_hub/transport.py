"""UAT Model Hub OpenAI-compatible upstream HTTP transport."""
from __future__ import annotations

import json
import urllib.error
import urllib.request


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def openai_chat_transport(adapter, payload, timeout_seconds):
    """Send a bounded non-streaming OpenAI-compatible request upstream."""
    from .gateway import GatewayError

    try:
        api_key = adapter.api_key_resolver()
        if not api_key:
            raise RuntimeError("provider API key is empty")

        url = adapter.base_url.rstrip("/") + "/chat/completions"

        # The gateway implements client SSE as a bounded full-response stream.
        # Request JSON upstream and let the gateway encode the SSE response.
        upstream_payload = dict(payload)
        upstream_payload["stream"] = False

        body = json.dumps(upstream_payload).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": "Bearer " + api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )

        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            _NoRedirect(),
        )
        with opener.open(request, timeout=timeout_seconds) as response:
            raw = response.read(8_000_001)
            if len(raw) > 8_000_000:
                raise GatewayError(
                    "upstream response too large",
                    status_code=502,
                    code="upstream_response_too_large",
                )

        try:
            result = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GatewayError(
                "upstream returned invalid JSON",
                status_code=502,
                code="upstream_invalid_response",
            ) from exc

        if not isinstance(result, dict):
            raise GatewayError(
                "upstream response must be a JSON object",
                status_code=502,
                code="upstream_invalid_response",
            )
        return result

    except GatewayError:
        raise
    except urllib.error.HTTPError as exc:
        # 402/429 are explicit provider quota/billing exhaustion signals. Never
        # return upstream response bodies: they may contain sensitive data.
        if exc.code in (402, 429):
            raise GatewayError(
                "upstream paid quota exhausted",
                status_code=429,
                code="upstream_quota_exhausted",
            ) from exc
        raise GatewayError(
            f"upstream HTTP error ({exc.code})",
            status_code=502,
            code="upstream_http_error",
        ) from exc
    except (TimeoutError, urllib.error.URLError) as exc:
        raise GatewayError(
            "upstream connection failed",
            status_code=502,
            code="upstream_connection_error",
        ) from exc
    except Exception as exc:
        raise GatewayError(
            f"upstream transport error: {type(exc).__name__}",
            status_code=502,
            code="upstream_error",
        ) from exc
