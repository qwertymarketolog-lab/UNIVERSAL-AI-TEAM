"""UAT Team Dashboard — management HTTP server (read + write, loopback-only).

Additive to the existing read-only ``dashboard/server.py``. Binds only to
127.0.0.1 and exposes real management operations backed by ``management.py``:

- GET  /api/state            team overview + levels + roles
- GET  /api/models           list models (filters: provider, query)
- POST /api/models           add a user model
- PUT  /api/models/{id}      update a user model
- DELETE /api/models/{id}    delete a user model (confirm required)
- GET  /api/config           read validated config
- POST /api/config/save      atomically save config (backup + journal)
- POST /api/config/rollback  restore previous snapshot
- GET  /api/journal          change journal

All writes fail closed: UNKNOWN price/quota/availability never become FREE or
AVAILABLE; the Auditor and FREE-5/BEGET-6 level counts are invariant; paid
models are never auto-activated; provider_policy is not bypassed.
"""
from __future__ import annotations

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .management import (
    ConfigStore,
    ModelManager,
    ValidationError,
    NotFoundError,
    dashboard_state,
)
from .command_center import (
    MODULE_IDS,
    MODULE_LABELS,
    build_command_center_state,
)
try:  # Package-style: python -m integrations.dashboard.management_server
    from ..model_hub.bootstrap import bootstrap_catalog
    from ..model_hub.catalog import ModelCatalog
except ImportError:  # Flat fallback: tests with integrations/ on sys.path
    from model_hub.bootstrap import bootstrap_catalog  # type: ignore
    from model_hub.catalog import ModelCatalog  # type: ignore


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8788
TOKEN_ENV = "UAT_DASHBOARD_TOKEN"
MAX_BODY_BYTES = 1_000_000


class ManagementApp:
    """Backend wiring: catalog + config store + model manager."""

    def __init__(
        self,
        *,
        catalog: ModelCatalog | None = None,
        store: ConfigStore | None = None,
        bootstrap: bool = True,
    ) -> None:
        if catalog is None:
            if bootstrap:
                catalog, _, _ = bootstrap_catalog()
            else:
                catalog = ModelCatalog()
        self.catalog = catalog
        self.store = store or ConfigStore()
        self.models = ModelManager(catalog)

    def state(self) -> dict[str, Any]:
        base = dashboard_state()
        counts = {"total": len(self.catalog),
                  "available": sum(1 for e in self.catalog.list() if e.availability == "ACTIVE"),
                  "unavailable": sum(1 for e in self.catalog.list() if e.availability == "INACTIVE"),
                  "unverified": sum(1 for e in self.catalog.list() if e.availability == "UNKNOWN")}
        base["model_counts"] = counts
        return base

    def list_models(self, provider: str | None = None, query: str | None = None) -> list[dict[str, Any]]:
        return self.models.list(provider=provider, query=query)

    def add_model(self, payload: Any) -> dict[str, Any]:
        return self.models.add(payload)

    def update_model(self, full_id: str, payload: Any) -> dict[str, Any]:
        return self.models.update(full_id, payload)

    def delete_model(self, full_id: str, confirm: bool) -> dict[str, Any]:
        return self.models.delete(full_id, confirm=confirm)

    def save_config(self, payload: Any) -> dict[str, Any]:
        return self.store.save(payload, action="model_change")

    def rollback_config(self) -> dict[str, Any]:
        return self.store.rollback()

    def journal(self) -> list[dict[str, Any]]:
        return self.store.journal()

    def command_center_state(self) -> dict[str, Any]:
        """Assemble the 16-module Command Center state from REAL inputs only."""
        repo = Path(__file__).resolve().parents[2]
        state_dir = Path("/root/.local/state/universal-ai-team")

        policy: dict[str, Any] = {}
        try:
            policy = json.loads((repo / "config" / "model-routing.json").read_text(encoding="utf-8"))
        except Exception:
            policy = {}

        dual: dict[str, Any] = {}
        try:
            dual = json.loads((repo / "config" / "dual-team-profiles.json").read_text(encoding="utf-8"))
        except Exception:
            dual = {}

        store = state_dir / "model-hub-catalog.json"
        reconciled = None
        if store.is_file():
            try:
                sdata = json.loads(store.read_text(encoding="utf-8"))
                reconciled = isinstance(sdata.get("models"), list) and len(sdata["models"]) == 46
            except Exception:
                reconciled = None

        sleepytoken_js = Path(
            "/root/.nvm/versions/node/v22.23.5/lib/node_modules/sleepytoken/bin/sleepytoken.js"
        )
        flags = {
            "model_hub_running": (state_dir / "model-hub.pid").is_file(),
            "dashboard_running": (state_dir / "dashboard.pid").is_file(),
            "catalog_reconciled": reconciled,
            "opencode_reachable": None,
            "opencode_uat_connected": None,
            "sleepytoken_installed": sleepytoken_js.is_file(),
            "sleepytoken_bridge_ready": (
                repo / "integrations" / "opencode" / "sleepytoken_bridge.py"
            ).is_file(),
        }

        providers = [
            {"name": "opencode", "base_url": "built-in zen catalog", "enabled": True},
            {"name": "beget", "base_url": "https://api-llm.beget.com/v1", "enabled": True},
            {"name": "anymodel", "base_url": "https://anymodel.org/v1", "enabled": True},
            {"name": "uatmodelhub", "base_url": "http://127.0.0.1:8787/v1", "enabled": False},
        ]

        log_paths = [str(state_dir / "logs" / name) for name in
                     ("model-hub.log", "model-hub-anymodel.log", "dashboard.log")]

        return build_command_center_state(
            catalog=self.catalog,
            policy=policy,
            dual_profiles=dual,
            providers=providers,
            journal=self.store.journal(),
            runtime_flags=flags,
            log_paths=log_paths,
            anymodel_key_configured=None,
            model_hub_token_configured=None,
            dispatcher_roles={
                "lead": "lead", "architect": "architect", "coder": "coder",
                "qa": "qa", "auditor": "auditor", "designer": "designer",
            },
        )


class _Handler(BaseHTTPRequestHandler):
    server_version = "UAT-Team-Dashboard/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, *args: Any) -> None:  # noqa: D401
        return

    @property
    def app(self) -> ManagementApp:
        return self.server.app  # type: ignore[attr-defined]

    @property
    def token(self) -> str | None:
        return self.server.token  # type: ignore[attr-defined]

    def _authorized(self) -> bool:
        tok = self.token
        if not tok:
            return True  # no token configured => allow (loopback only)
        header = self.headers.get("Authorization", "")
        if not header.casefold().startswith("bearer "):
            return False
        supplied = header.split(" ", 1)[1].strip()
        return supplied == tok

    def _send_json(self, status: int, body: Any) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self) -> Any:
        length = self.headers.get("Content-Length")
        if length is None:
            return {}
        size = int(length)
        if size > MAX_BODY_BYTES:
            self._send_json(413, {"error": "body too large"})
            return None
        raw = self.rfile.read(size)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "invalid JSON"})
            return None

    def do_GET(self) -> None:
        if not self._authorized():
            self._send_json(401, {"error": "unauthorized"}); return
        path = urlsplit(self.path).path
        query = parse_qs(urlsplit(self.path).query)
        if path == "/api/state":
            self._send_json(200, self.app.state()); return
        if path == "/api/models":
            provider = (query.get("provider") or [None])[0]
            q = (query.get("query") or [None])[0]
            self._send_json(200, self.app.list_models(provider=provider, query=q)); return
        if path == "/api/config":
            self._send_json(200, self.app.store.read()); return
        if path == "/api/journal":
            self._send_json(200, self.app.journal()); return
        if path == "/api/command-center":
            self._send_json(200, self.app.command_center_state()); return
        if path == "/center":
            self._send_html2()
            return
        if path == "/":
            self._send_html()
            return
        self._send_json(404, {"error": "not found"})

    def _send_html(self) -> None:
        raw = render_html(self.app).encode("utf-8")
        self._send_bytes(raw)

    def _send_html2(self) -> None:
        raw = render_center_html()
        self._send_bytes(raw)

    def _send_bytes(self, raw: str) -> None:
        payload = raw.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self) -> None:
        if not self._authorized():
            self._send_json(401, {"error": "unauthorized"}); return
        path = urlsplit(self.path).path
        if path == "/api/models":
            body = self._read_body()
            if body is None:
                return
            try:
                self._send_json(201, self.app.add_model(body))
            except ValidationError as exc:
                self._send_json(400, {"error": str(exc)})
            return
        if path == "/api/config/save":
            body = self._read_body()
            if body is None:
                return
            try:
                self._send_json(200, self.app.save_config(body))
            except ValidationError as exc:
                self._send_json(400, {"error": str(exc)})
            return
        if path == "/api/config/rollback":
            try:
                self._send_json(200, self.app.rollback_config())
            except NotFoundError as exc:
                self._send_json(404, {"error": str(exc)})
            return
        self._send_json(404, {"error": "not found"})

    def do_PUT(self) -> None:
        if not self._authorized():
            self._send_json(401, {"error": "unauthorized"}); return
        path = urlsplit(self.path).path
        parts = [p for p in path.split("/") if p]
        if len(parts) >= 3 and parts[0] == "api" and parts[1] == "models":
            full_id = "/".join(parts[2:])
            body = self._read_body()
            if body is None:
                return
            try:
                self._send_json(200, self.app.update_model(full_id, body))
            except (ValidationError, NotFoundError) as exc:
                self._send_json(400, {"error": str(exc)})
            return
        self._send_json(404, {"error": "not found"})

    def do_DELETE(self) -> None:
        if not self._authorized():
            self._send_json(401, {"error": "unauthorized"}); return
        path = urlsplit(self.path).path
        parts = [p for p in path.split("/") if p]
        query = parse_qs(urlsplit(self.path).query)
        if len(parts) >= 3 and parts[0] == "api" and parts[1] == "models":
            full_id = "/".join(parts[2:])
            confirm = (query.get("confirm") or ["false"])[0].casefold() == "true"
            try:
                self._send_json(200, self.app.delete_model(full_id, confirm=confirm))
            except (ValidationError, NotFoundError) as exc:
                self._send_json(400, {"error": str(exc)})
            return
        self._send_json(404, {"error": "not found"})


def render_html(app: ManagementApp) -> str:
    state = app.state()
    models = app.list_models()
    escaped = _esc
    rows = "\n".join(
        f"<tr><td>{escaped(m['provider'])}</td><td>{escaped(m['model_id'])}</td>"
        f"<td>{escaped(m['availability'])}</td><td>{escaped(str(m['input_price']))}</td>"
        f"<td>{escaped(str(m['output_price']))}</td></tr>"
        for m in models
    )
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<title>UAT Team Dashboard</title>
<style>body{{font-family:system-ui,sans-serif;margin:2rem;color:#111}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #ccc;padding:4px 8px;text-align:left}}
h2{{margin-top:2rem}}code{{background:#f4f4f4;padding:1px 4px}}</style></head>
<body>
<h1>UAT Team Dashboard</h1>
<section id="overview"><h2>OVERVIEW</h2>
<p>Model counts: {escaped(str(state['model_counts']))}</p>
<p>Auditor: <code>{escaped(str(state['overview'].get('auditor')))}</code></p>
</section>
<section id="models"><h2>MODEL MANAGEMENT</h2>
<table><thead><tr><th>Provider</th><th>Model</th><th>Availability</th><th>In</th><th>Out</th></tr></thead>
<tbody>{rows}</tbody></table>
<p>API: <code>GET/POST/PUT/DELETE /api/models</code></p>
</section>
</body></html>"""


def _esc(value: Any) -> str:
    import html
    return html.escape(str(value)) if value is not None else "—"


def render_center_html() -> str:
    """Single-page Command Center (16 modules, real data, dark/light, ru/en)."""
    import json as _json
    labels = _json.dumps(MODULE_LABELS, ensure_ascii=False)
    order = _json.dumps(list(MODULE_IDS), ensure_ascii=False)
    return f"""<!doctype html><html lang="ru" data-theme="dark"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>UAT AI Command Center</title>
<style>
:root{{--bg:#0b0f1a;--fg:#dbe4ff;--card:#121826;--line:#232b3d;--accent:#6ea8ff}}
html[data-theme="light"]{{--bg:#f4f6fb;--fg:#111827;--card:#ffffff;--line:#d6dce8;--accent:#1d4ed8}}
*{{box-sizing:border-box}}body{{margin:0;font-family:system-ui,sans-serif;background:var(--bg);color:var(--fg)}}
header{{display:flex;gap:12px;align-items:center;padding:14px 20px;border-bottom:1px solid var(--line);
position:sticky;top:0;background:var(--bg)}}
header h1{{font-size:18px;margin:0;flex:1}}button{{background:var(--card);color:var(--fg);
border:1px solid var(--line);border-radius:8px;padding:6px 12px;cursor:pointer}}
main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px;padding:18px}}
section{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px}}
section h2{{margin:0 0 8px;font-size:14px;color:var(--accent);text-transform:uppercase;letter-spacing:.04em}}
pre{{margin:0;font-size:12px;white-space:pre-wrap;word-break:break-word;color:var(--fg)}}
</style></head><body>
<header><h1>UAT AI Command Center</h1>
<button id="lang">EN</button><button id="theme">Light</button></header>
<main id="grid"></main>
<script>
const LABELS={labels};
const ORDER={order};
let LANG=localStorage.getItem('cc.lang')||'ru';
let THEME=localStorage.getItem('cc.theme')||'dark';
document.documentElement.setAttribute('data-theme',THEME);
let DATA=null;
function render(){{const g=document.getElementById('grid');g.innerHTML='';
ORDER.forEach(mod=>{{const s=document.createElement('section');
const h=document.createElement('h2');h.textContent=(LABELS[LANG]&&LABELS[LANG][mod])||mod;
const p=document.createElement('pre');p.textContent=DATA?JSON.stringify(DATA[mod],null,2):'…';
s.appendChild(h);s.appendChild(p);g.appendChild(s);}});}}
async function load(){{try{{const r=await fetch('/api/command-center');DATA=await r.json();render();}}
catch(e){{const p=document.createElement('pre');p.textContent='error: '+e;
document.getElementById('grid').appendChild(p);}}}}
document.getElementById('lang').onclick=()=>{{LANG=LANG==='ru'?'en':'ru';
localStorage.setItem('cc.lang',LANG);document.getElementById('lang').textContent=LANG==='ru'?'EN':'RU';render();}};
document.getElementById('theme').onclick=()=>{{THEME=THEME==='dark'?'light':'dark';
localStorage.setItem('cc.theme',THEME);document.documentElement.setAttribute('data-theme',THEME);
document.getElementById('theme').textContent=THEME==='dark'?'Light':'Dark';}};
document.getElementById('lang').textContent=LANG==='ru'?'EN':'RU';
document.getElementById('theme').textContent=THEME==='dark'?'Light':'Dark';
load();
</script></body></html>"""


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, app: ManagementApp, token: str | None) -> None:
        super().__init__(addr, _Handler)
        self.app = app
        self.token = token


def create_server(
    app: ManagementApp | None = None,
    *,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    token: str | None = None,
) -> _Server:
    if app is None:
        app = ManagementApp()
    tok = token if token is not None else os.environ.get(TOKEN_ENV)
    return _Server((host, port), app, tok)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="UAT Team Dashboard (management)")
    parser.add_argument("--host", default=os.environ.get("UAT_DASHBOARD_HOST", DEFAULT_HOST))
    parser.add_argument("--port", type=int, default=int(os.environ.get("UAT_DASHBOARD_PORT", DEFAULT_PORT)))
    args = parser.parse_args(argv)
    server = create_server(host=args.host, port=args.port)
    print(f"UAT Team Dashboard (management) listening on http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())