"""The local web server behind the AI panels and the Emacs bridge.

It listens on 127.0.0.1 only. Every request to /api/ must carry the session
token, either in the cookie that the pages set or in the X-Bandicoot-Token
header that Emacs sends. The token is written to ~/.bandicoot-ai/bridge.json
(mode 0600) each time the server starts.
"""

import hmac
import json
import mimetypes
import os
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import agent, config, executor, providers

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
PAGES = {"/": "index.html", "/chat": "chat.html", "/agent": "agent.html",
         "/wiring": "wiring.html"}
MAX_BODY = 48 * 1024 * 1024        # room for a few attached screenshots

_server = None
_thread = None
_token = None
_port = None


class Handler(BaseHTTPRequestHandler):
    server_version = "BandicootAI/0.1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):       # keep Bandicoot's terminal quiet
        if os.environ.get("BANDICOOT_AI_VERBOSE"):
            sys.__stderr__.write("[bandicoot-ai] " + fmt % args + "\n")

    # -- helpers
    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for key, val in (extra or {}).items():
            self.send_header(key, val)
        self.end_headers()
        self.wfile.write(body)

    def _host_ok(self):
        host = (self.headers.get("Host") or "").lower()
        return host in ("127.0.0.1:%d" % _port, "localhost:%d" % _port)

    def _cookie_token(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == "bcai":
                return value
        return ""

    def _authorised(self):
        given = self.headers.get("X-Bandicoot-Token") or self._cookie_token()
        return bool(given) and hmac.compare_digest(given, _token)

    def _json_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("request too large")
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip()
        if ctype != "application/json":
            raise ValueError("Content-Type must be application/json")
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("a JSON object is required")
        return data

    # -- GET
    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "bad Host header"})
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        if url.path in PAGES:
            given = (query.get("token") or [""])[0]
            if given:
                if not hmac.compare_digest(given, _token):
                    return self._send(403, "Wrong token.", "text/plain")
                cookie = "bcai=%s; Path=/; HttpOnly; SameSite=Strict" % _token
                return self._send(302, "", "text/plain",
                                  {"Location": url.path, "Set-Cookie": cookie})
            if not self._authorised():
                return self._send(
                    403, "This page needs the session token. Open it from "
                    "Bandicoot with open_ai_panels(), open_ai_chat(), "
                    "open_ai_agent() or open_ai_wiring().", "text/plain")
            return self._static(PAGES[url.path])
        if url.path.startswith("/static/"):
            return self._static(url.path[len("/static/"):])
        if url.path.startswith("/api/"):
            if not self._authorised():
                return self._send(401, {"error": "missing or wrong token"})
            return self._api_get(url.path, query)
        return self._send(404, {"error": "not found"})

    def _static(self, name):
        name = os.path.basename(name)
        path = os.path.join(WEB_DIR, name)
        if not os.path.isfile(path):
            return self._send(404, "Not found", "text/plain")
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        with open(path, "rb") as fh:
            self._send(200, fh.read(), ctype, {
                "Content-Security-Policy":
                    "default-src 'self'; img-src 'self' data: blob:; "
                    "frame-ancestors 'none'"})

    def _api_get(self, path, query):
        if path == "/api/status":
            from . import __version__
            cfg = config.load()
            return self._send(200, {
                "version": __version__, "state": executor.coot_state(),
                "main_thread_pump": executor._pump_installed,
                "chat_provider": cfg["chat_provider"],
                "agent_provider": cfg["agent_provider"],
                "approvals": cfg["approvals"]})
        if path == "/api/config":
            view = config.public_view()
            view["claude_found"] = providers.find_claude(
                view["providers"].get("claude_code")) or ""
            return self._send(200, view)
        if path == "/api/agent/state":
            sess = agent.session((query.get("id") or [""])[0])
            if sess is None:
                return self._send(404, {"error": "no such session"})
            since = int((query.get("since") or ["0"])[0])
            return self._send(200, sess.snapshot(since))
        return self._send(404, {"error": "not found"})

    # -- POST
    def do_POST(self):
        if not self._host_ok():
            return self._send(403, {"error": "bad Host header"})
        if not self._authorised():
            return self._send(401, {"error": "missing or wrong token"})
        try:
            data = self._json_body()
        except ValueError as exc:
            return self._send(400, {"error": str(exc)})
        path = urlsplit(self.path).path
        try:
            handler = getattr(self, "_post_" + path[len("/api/"):]
                              .replace("/", "_"), None) \
                if path.startswith("/api/") else None
            if handler is None:
                return self._send(404, {"error": "not found"})
            return self._send(200, handler(data))
        except providers.ProviderError as exc:
            return self._send(200, {"ok": False, "error": str(exc)})
        except Exception as exc:
            return self._send(500, {"ok": False, "error": "%s: %s"
                                    % (type(exc).__name__, exc)})

    def _post_eval(self, data):
        code = data.get("code")
        if not isinstance(code, str) or not code.strip():
            return {"ok": False, "error": "no code given", "value": None,
                    "repr": "", "output": ""}
        return executor.evaluate(data.get("lang", "scheme"), code)

    def _post_config(self, data):
        config.update(data)
        return {"ok": True, "config": config.public_view()}

    def _post_models(self, data):
        return {"ok": True,
                "models": providers.list_models(data.get("provider", ""))}

    def _post_test(self, data):
        return {"ok": True, "reply": providers.test(data.get("provider", ""))}

    def _post_chat(self, data):
        messages = data.get("messages") or []
        reply = agent.chat_reply(messages, bool(data.get("include_state",
                                                         True)))
        return {"ok": True, "reply": reply}

    def _post_snapshot(self, data):
        try:
            image = executor.snapshot()
        except Exception as exc:
            return {"ok": False, "error": "No snapshot: %s" % exc}
        return {"ok": True, "image": image}

    def _post_classify(self, data):
        needs, reason = agent.classify(str(data.get("code", "")))
        return {"ok": True, "needs_approval": needs, "reason": reason}

    def _post_agent_send(self, data):
        text = str(data.get("text", "")).strip()
        images = data.get("images") or []
        if not text and not images:
            return {"ok": False, "error": "empty message"}
        if not text:
            text = "See the attached image."
        sess = agent.session(data.get("id"), create=True)
        try:
            sess.send(text, images)
        except RuntimeError as exc:
            return {"ok": False, "error": str(exc), "id": sess.id}
        return {"ok": True, "id": sess.id}

    def _post_agent_approve(self, data):
        sess = agent.session(data.get("id"))
        if sess is None:
            return {"ok": False, "error": "no such session"}
        sess.answer(bool(data.get("approve")))
        return {"ok": True}

    def _post_agent_stop(self, data):
        sess = agent.session(data.get("id"))
        if sess is not None:
            sess.stop()
        return {"ok": True}


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def is_running():
    return _server is not None


def start(port=None):
    """Start the server (from the main thread) and return its port."""
    global _server, _thread, _token, _port
    if _server is not None:
        return _port
    cfg = config.load()
    wanted = int(port or os.environ.get("BANDICOOT_AI_PORT") or cfg["port"])
    last_error = None
    for candidate in [wanted] + list(range(wanted + 1, wanted + 20)):
        try:
            _server = _Server(("127.0.0.1", candidate), Handler)
            break
        except OSError as exc:
            last_error = exc
    if _server is None:
        raise RuntimeError("bandicoot-ai: no free port near %d (%s)"
                           % (wanted, last_error))
    _port = _server.server_address[1]
    _token = config.new_token()
    config.write_bridge_file(_port, _token)
    if not executor.install():
        print("[bandicoot-ai] warning: no main-thread timer in this build; "
              "commands will run on the server thread")
    _thread = threading.Thread(target=_server.serve_forever, daemon=True,
                               name="bandicoot-ai-server")
    _thread.start()
    print("[bandicoot-ai] panels and Emacs bridge at http://127.0.0.1:%d "
          "(open with open_ai_panels())" % _port)
    return _port


def stop():
    global _server, _thread, _token, _port
    if _server is None:
        return
    server = _server
    _server = None
    server.shutdown()
    server.server_close()
    config.remove_bridge_file()
    _thread = _token = _port = None
    print("[bandicoot-ai] stopped")


def url_for(page=""):
    if _server is None:
        start()
    return "http://127.0.0.1:%d/%s?token=%s" % (_port, page.strip("/"),
                                                _token)


def open_page(page=""):
    """Open a panel in the default web browser."""
    url = url_for(page)
    try:
        if sys.platform == "darwin":
            from .providers import _clean_env
            subprocess.Popen(["open", url], env=_clean_env())
        elif not webbrowser.open(url):
            raise RuntimeError("no browser")
    except Exception:
        print("[bandicoot-ai] open this address in a browser:\n  " + url)
    return url
