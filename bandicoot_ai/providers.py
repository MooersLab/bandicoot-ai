"""Model back ends: Ollama, Claude Code, and hosted frontier-model APIs.

Every back end offers the same plain interface, chat(messages, system) ->
text, so that the chatbot and the agent work the same way with all of them.
MESSAGES is a list of {"role": "user" | "assistant", "content": str}.
"""

import base64
import binascii
import json
import os
import shutil
import ssl
import subprocess
import tempfile
import urllib.error
import urllib.request

from . import config


class ProviderError(Exception):
    pass


_ssl_context = None

IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg",
               "image/gif": ".gif", "image/webp": ".webp"}
MAX_IMAGES = 4
MAX_IMAGE_BYTES = 6 * 1024 * 1024


def clean_images(images):
    """Validate the attached IMAGES of one message.

    Each is {"media_type": ..., "data": base64 text}. Return a clean list
    or raise ProviderError.
    """
    out = []
    for image in list(images or [])[:MAX_IMAGES]:
        kind = str((image or {}).get("media_type", ""))
        data = str((image or {}).get("data", ""))
        if kind not in IMAGE_TYPES:
            raise ProviderError("Unsupported image type: %s" % (kind or "?"))
        try:
            raw = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError):
            raise ProviderError("An attached image is not valid base64")
        if not raw or len(raw) > MAX_IMAGE_BYTES:
            raise ProviderError("An attached image is empty or larger than "
                                "%d MB" % (MAX_IMAGE_BYTES // 1048576))
        out.append({"media_type": kind, "data": data})
    return out


def ssl_context():
    """An SSL context that can find CA certificates in a relocated Python."""
    global _ssl_context
    if _ssl_context is not None:
        return _ssl_context
    ctx = ssl.create_default_context()
    if not ctx.cert_store_stats().get("x509_ca"):
        candidates = [os.environ.get("SSL_CERT_FILE", "")]
        try:
            import certifi
            candidates.append(certifi.where())
        except Exception:
            pass
        candidates += ["/etc/ssl/cert.pem",
                       "/etc/ssl/certs/ca-certificates.crt",
                       "/etc/pki/tls/certs/ca-bundle.crt",
                       "/opt/homebrew/etc/openssl@3/cert.pem",
                       "/usr/local/etc/openssl@3/cert.pem"]
        for path in candidates:
            if path and os.path.isfile(path):
                try:
                    ctx.load_verify_locations(cafile=path)
                    break
                except Exception:
                    continue
    _ssl_context = ctx
    return ctx


def _http(url, payload=None, headers=None, timeout=300):
    data = None
    hdrs = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=hdrs)
    kwargs = {"timeout": timeout}
    if url.lower().startswith("https"):
        kwargs["context"] = ssl_context()
    try:
        with urllib.request.urlopen(req, **kwargs) as resp:
            body = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:600]
        try:
            parsed = json.loads(detail)
            err = parsed.get("error", parsed)
            if isinstance(err, dict):
                detail = err.get("message") or json.dumps(err)
            else:
                detail = str(err)
        except ValueError:
            pass
        raise ProviderError("HTTP %s from %s: %s" % (exc.code, url, detail))
    except urllib.error.URLError as exc:
        raise ProviderError("Cannot reach %s: %s" % (url, exc.reason))
    except OSError as exc:
        raise ProviderError("Cannot reach %s: %s" % (url, exc))
    try:
        return json.loads(body)
    except ValueError:
        raise ProviderError("Unexpected reply from %s: %s" % (url, body[:300]))


def _need(prov, field, what):
    value = (prov.get(field) or "").strip()
    if not value:
        raise ProviderError("%s is not set for %s. Open the wiring page."
                            % (what, prov.get("label", "this provider")))
    return value


def _key(prov):
    key = config.api_key(prov)
    if not key:
        env_name = prov.get("api_key_env") or ""
        hint = " or set %s" % env_name if env_name else ""
        raise ProviderError("No API key for %s. Enter one on the wiring page%s."
                            % (prov.get("label", "this provider"), hint))
    return key


# ------------------------------------------------------------------ Ollama

def _ollama_chat(prov, messages, system, timeout):
    base = _need(prov, "base_url", "The server address").rstrip("/")
    msgs = [{"role": "system", "content": system}] if system else []
    for m in messages:
        msg = {"role": m["role"], "content": m["content"]}
        if m.get("images"):
            msg["images"] = [i["data"] for i in m["images"]]
        msgs.append(msg)
    reply = _http(base + "/api/chat",
                  {"model": _need(prov, "model", "A model"),
                   "messages": msgs, "stream": False}, timeout=timeout)
    return (reply.get("message") or {}).get("content", "")


def _ollama_models(prov, timeout):
    base = _need(prov, "base_url", "The server address").rstrip("/")
    reply = _http(base + "/api/tags", timeout=timeout)
    return sorted(m.get("name", "") for m in reply.get("models", []))


# --------------------------------------------------------------- Anthropic

def _anthropic_headers(prov):
    return {"x-api-key": _key(prov), "anthropic-version": "2023-06-01"}


def _anthropic_chat(prov, messages, system, timeout):
    base = _need(prov, "base_url", "The API address").rstrip("/")
    payload = {"model": _need(prov, "model", "A model"),
               "max_tokens": int(prov.get("max_tokens") or 4096),
               "messages": []}
    for m in messages:
        content = m["content"]
        if m.get("images"):
            content = [{"type": "image",
                        "source": {"type": "base64",
                                   "media_type": i["media_type"],
                                   "data": i["data"]}}
                       for i in m["images"]]
            content.append({"type": "text", "text": m["content"]})
        payload["messages"].append({"role": m["role"], "content": content})
    if system:
        payload["system"] = system
    reply = _http(base + "/v1/messages", payload, _anthropic_headers(prov),
                  timeout)
    return "".join(block.get("text", "") for block in reply.get("content", [])
                   if block.get("type") == "text")


def _anthropic_models(prov, timeout):
    base = _need(prov, "base_url", "The API address").rstrip("/")
    reply = _http(base + "/v1/models?limit=100",
                  headers=_anthropic_headers(prov), timeout=timeout)
    return [m.get("id", "") for m in reply.get("data", [])]


# ------------------------------------------- OpenAI and compatible servers

def _openai_headers(prov):
    key = config.api_key(prov)
    if not key and "api.openai.com" in prov.get("base_url", ""):
        _key(prov)
    if not key and "googleapis.com" in prov.get("base_url", ""):
        _key(prov)
    return {"Authorization": "Bearer " + key} if key else {}


def _openai_chat(prov, messages, system, timeout):
    base = _need(prov, "base_url", "The API address").rstrip("/")
    msgs = [{"role": "system", "content": system}] if system else []
    for m in messages:
        content = m["content"]
        if m.get("images"):
            content = [{"type": "text", "text": m["content"]}]
            content += [{"type": "image_url", "image_url": {
                "url": "data:%s;base64,%s" % (i["media_type"], i["data"])}}
                for i in m["images"]]
        msgs.append({"role": m["role"], "content": content})
    reply = _http(base + "/chat/completions",
                  {"model": _need(prov, "model", "A model"),
                   "messages": msgs}, _openai_headers(prov), timeout)
    choices = reply.get("choices") or [{}]
    content = (choices[0].get("message") or {}).get("content", "")
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content
                          if isinstance(part, dict))
    return content or ""


def _openai_models(prov, timeout):
    base = _need(prov, "base_url", "The API address").rstrip("/")
    reply = _http(base + "/models", headers=_openai_headers(prov),
                  timeout=timeout)
    names = [m.get("id", "") for m in reply.get("data", [])]
    return sorted(n.split("/", 1)[1] if n.startswith("models/") else n
                  for n in names)


# -------------------------------------------------------------- Claude Code

def find_claude(prov=None):
    explicit = ((prov or {}).get("binary") or "").strip()
    if explicit:
        path = os.path.expanduser(explicit)
        return path if os.path.isfile(path) else None
    found = shutil.which("claude")
    if found:
        return found
    home = os.path.expanduser("~")
    for path in (home + "/.claude/local/claude", home + "/.local/bin/claude",
                 "/opt/homebrew/bin/claude", "/usr/local/bin/claude",
                 home + "/.npm-global/bin/claude"):
        if os.path.isfile(path):
            return path
    return None


def _clean_env():
    """Drop the variables Bandicoot sets for its own embedded Python."""
    env = dict(os.environ)
    for name in ("PYTHONHOME", "PYTHONPATH", "DYLD_FALLBACK_LIBRARY_PATH",
                 "LTDL_LIBRARY_PATH", "LD_LIBRARY_PATH", "GTK_PATH",
                 "GTK_IM_MODULE_FILE", "GTK_EXE_PREFIX", "GTK_DATA_PREFIX",
                 "GIO_MODULE_DIR", "GDK_PIXBUF_MODULEDIR",
                 "GDK_PIXBUF_MODULE_FILE", "LANG", "LC_ALL"):
        env.pop(name, None)
    return env


def _claude_code_chat(prov, messages, system, timeout):
    binary = find_claude(prov)
    if not binary:
        raise ProviderError("The claude command was not found. Install Claude "
                            "Code or give its full path on the wiring page.")
    # Run in an otherwise empty folder so that Claude Code sees no project
    # files. Attached images are written there for it to read.
    workdir = tempfile.mkdtemp(prefix="bandicoot-ai-")
    counter = [0]

    def text_of(msg):
        text = msg["content"]
        names = []
        for image in msg.get("images") or []:
            counter[0] += 1
            name = "attached-image-%d%s" % (counter[0],
                                            IMAGE_TYPES[image["media_type"]])
            with open(os.path.join(workdir, name), "wb") as fh:
                fh.write(base64.b64decode(image["data"]))
            names.append("./" + name)
        if names:
            text += ("\n[The user attached image file(s): %s. Look at them "
                     "with the Read tool before you answer.]"
                     % ", ".join(names))
        return text

    parts = []
    if system:
        parts.append(system)
    if len(messages) > 1:
        parts.append("Conversation so far:")
        for msg in messages[:-1]:
            who = "User" if msg["role"] == "user" else "Assistant"
            parts.append("%s: %s" % (who, text_of(msg)))
        parts.append("Reply to the last user message below.")
    parts.append("User: " + (text_of(messages[-1]) if messages else ""))
    cmd = [binary, "-p", "--output-format", "text"]
    if (prov.get("model") or "").strip():
        cmd += ["--model", prov["model"].strip()]
    try:
        # Bandicoot runs under LANG=C, where the default text encoding is
        # ASCII; talk to the child process in UTF-8 explicitly.
        env = _clean_env()
        env["LANG"] = env["LC_CTYPE"] = "en_US.UTF-8"
        proc = subprocess.run(cmd, input="\n\n".join(parts),
                              capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              timeout=timeout, cwd=workdir, env=env)
    except subprocess.TimeoutExpired:
        raise ProviderError("Claude Code did not answer within %d s" % timeout)
    except OSError as exc:
        raise ProviderError("Cannot run %s: %s" % (binary, exc))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    if proc.returncode != 0:
        raise ProviderError("Claude Code failed: %s"
                            % ((proc.stderr or proc.stdout).strip()[:600]))
    return proc.stdout.strip()


def _claude_code_models(prov, timeout):
    return ["", "sonnet", "opus", "haiku"]


# ------------------------------------------------------------------ dispatch

_CHAT = {"ollama": _ollama_chat, "anthropic": _anthropic_chat,
         "openai": _openai_chat, "claude_code": _claude_code_chat}
_MODELS = {"ollama": _ollama_models, "anthropic": _anthropic_models,
           "openai": _openai_models, "claude_code": _claude_code_models}


def get(name):
    prov = config.load()["providers"].get(name)
    if prov is None:
        raise ProviderError("Unknown provider: %s" % name)
    return prov


def chat(name, messages, system="", timeout=None):
    prov = get(name)
    timeout = timeout or config.load().get("request_timeout", 300)
    clean = []
    for m in messages:
        if m.get("role") not in ("user", "assistant"):
            continue
        msg = {"role": m["role"], "content": str(m.get("content", ""))}
        images = clean_images(m.get("images")) if m["role"] == "user" else []
        if images:
            msg["images"] = images
            if not msg["content"].strip():
                msg["content"] = "See the attached image."
        clean.append(msg)
    text = _CHAT[prov["kind"]](prov, clean, system, timeout)
    if not text:
        raise ProviderError("%s returned an empty reply" % prov["label"])
    return text


def list_models(name, timeout=20):
    prov = get(name)
    return [m for m in _MODELS[prov["kind"]](prov, timeout)
            if m or prov["kind"] == "claude_code"]


def test(name):
    """Send a one-line prompt and report what came back."""
    reply = chat(name, [{"role": "user",
                         "content": "Reply with the single word: ready"}],
                 timeout=60)
    return reply.strip()[:200]
