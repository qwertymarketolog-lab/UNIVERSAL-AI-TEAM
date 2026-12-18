"""UAT Model Hub HTTP server integration tests (localhost, mock upstream).

Launches the ModelHubHTTPServer on 127.0.0.1, exercises bearер auth, /v1/models,
/v1/chat/completions (stream + non-stream), error paths, and verifies binding.

No real inference is performed; the upstream transport is mocked.
"""
import json
import socket
import sys
import threading
import unittest
from pathlib import Path
from urllib import error as urlerror
from urllib import request as urlrequest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations"))
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

from model_hub.catalog import AVAILABILITY_ACTIVE, VERIFICATION_VERIFIED, ModelCatalog, ModelEntry
from model_hub.gateway import OpenAICompatibleGateway
from model_hub.providers import ProviderAdapter, ProviderRegistry
from model_hub.quotas import QUOTA_UNKNOWN, QuotaRecord
from model_hub.router import HubRouter
from model_hub.server import ModelHubHTTPServer

TOKEN = "test-token-123"


def free_entry(model_id="deepseek-v4.1-flash-free", provider="opencode"):
    return ModelEntry(
        provider=provider, model_id=model_id,
        input_price=0.0, output_price=0.0, currency="USD",
        availability=AVAILABILITY_ACTIVE,
        verification_status=VERIFICATION_VERIFIED,
        quota_status="AVAILABLE",
        source="test",
    )


def make_gateway(*, transport=None):
    catalog = ModelCatalog()
    catalog.add(free_entry())
    providers = ProviderRegistry()
    providers.register(ProviderAdapter(
        name="opencode", base_url="https://anymodel.org/v1",
        api_key_resolver=lambda: "upstream-key-not-exposed"))
    router = HubRouter(catalog)
    return OpenAICompatibleGateway(
        catalog, providers, router, transport=transport,
        authorize_token=lambda t: t == TOKEN,
    )


def upstream_stub(adapter, payload, timeout):
    return {
        "id": "cmpl-1", "object": "chat.completion", "created": 1,
        "model": payload.get("model"),
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"},
                     "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    }


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        self.server = ModelHubHTTPServer(
            make_gateway(transport=upstream_stub),
            host="127.0.0.1", port=0, token=TOKEN,
        )
        self.server.start()
        # Discover bound port from the server's httpd sockets.
        self.port = self.server._httpd.server_address[1]

    def tearDown(self):
        self.server.stop()

    def _url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def _request(self, path, *, method="GET", body=None, token=TOKEN):
        data = None
        headers = {}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urlrequest.Request(self._url(path), data=data, headers=headers, method=method)
        try:
            with urlrequest.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urlerror.HTTPError as e:
            return e.code, e.read().decode("utf-8")

    def test_bind_is_localhost(self):
        host = self.server._httpd.server_address[0]
        self.assertEqual(host, "127.0.0.1")

    def test_models_requires_auth(self):
        code, _ = self._request("/v1/models", token=None)
        self.assertEqual(code, 401)
        code, _ = self._request("/v1/models", token="wrong")
        self.assertEqual(code, 401)

    def test_models_ok_with_token(self):
        code, body = self._request("/v1/models")
        self.assertEqual(code, 200)
        data = json.loads(body)
        self.assertEqual(data["object"], "list")
        ids = [m["id"] for m in data["data"]]
        self.assertIn("opencode/deepseek-v4.1-flash-free", ids)

    def test_chat_completions(self):
        code, body = self._request(
            "/v1/chat/completions", method="POST",
            body={"model": "opencode/deepseek-v4.1-flash-free",
                  "messages": [{"role": "user", "content": "hi"}]})
        self.assertEqual(code, 200)
        data = json.loads(body)
        self.assertEqual(data["choices"][0]["message"]["content"], "ok")

    def test_chat_completions_auth_required(self):
        code, _ = self._request(
            "/v1/chat/completions", method="POST",
            body={"model": "opencode/deepseek-v4.1-flash-free",
                  "messages": [{"role": "user", "content": "hi"}]},
            token=None)
        self.assertEqual(code, 401)

    def test_streaming(self):
        code, body = self._request(
            "/v1/chat/completions", method="POST",
            body={"model": "opencode/deepseek-v4.1-flash-free",
                  "messages": [{"role": "user", "content": "hi"}], "stream": True})
        self.assertEqual(code, 200)
        self.assertIn("data:", body)

    def test_unknown_model_404(self):
        code, body = self._request(
            "/v1/chat/completions", method="POST",
            body={"model": "opencode/nope", "messages": [{"role": "user", "content": "x"}]})
        self.assertEqual(code, 404)
        self.assertIn("model_not_found", body)

    def test_unknown_provider_rejected(self):
        # A model from an unregistered provider is not in the catalog => 404.
        code, body = self._request(
            "/v1/chat/completions", method="POST",
            body={"model": "mystery/model", "messages": [{"role": "user", "content": "x"}]})
        self.assertEqual(code, 404)

    def test_oversized_body_rejected(self):
        big = "x" * 2_000_000
        try:
            code, _ = self._request(
                "/v1/chat/completions", method="POST",
                body={"model": "opencode/deepseek-v4.1-flash-free",
                      "messages": [{"role": "user", "content": big}]})
        except urlerror.URLError:
            # The server refuses the oversized request and closes the socket,
            # which the client may observe as a broken pipe. Either way the
            # oversized body is rejected and no inference runs.
            return
        self.assertIn(code, (413,))

    def test_no_token_env_refuses(self):
        cat = ModelCatalog()
        cat.add(free_entry())
        prov = ProviderRegistry()
        prov.register(ProviderAdapter(name="opencode", base_url="https://anymodel.org/v1",
                                      api_key_resolver=lambda: "k"))
        router = HubRouter(cat)
        gw = OpenAICompatibleGateway(cat, prov, router,
                                     transport=upstream_stub,
                                     authorize_token=lambda t: False)
        srv = ModelHubHTTPServer(gw, host="127.0.0.1", port=0, token=None)
        srv.start()
        port = srv._httpd.server_address[1]
        try:
            req = urlrequest.Request(f"http://127.0.0.1:{port}/v1/models")
            try:
                urlrequest.urlopen(req, timeout=5)
                self.fail("expected auth failure")
            except urlerror.HTTPError as e:
                self.assertEqual(e.code, 401)
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)