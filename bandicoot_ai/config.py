"""Settings for the AI panels, stored in ~/.bandicoot-ai/config.json.

The file is created with mode 0600 because it can hold API keys. A key can
instead be left out of the file and read from an environment variable.
"""

import copy
import json
import os
import secrets
import threading

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".bandicoot-ai")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
BRIDGE_FILE = os.path.join(CONFIG_DIR, "bridge.json")

DEFAULTS = {
    "port": 8765,
    "autostart": False,
    "chat_provider": "ollama",
    "agent_provider": "ollama",
    "approvals": "edits",          # "edits", "all" or "none"
    "max_steps": 12,
    "request_timeout": 300,
    "providers": {
        "ollama": {
            "kind": "ollama", "label": "Ollama (local models)",
            "base_url": "http://127.0.0.1:11434", "model": "",
        },
        "claude_code": {
            "kind": "claude_code", "label": "Claude Code (command line)",
            "binary": "", "model": "",
        },
        "anthropic": {
            "kind": "anthropic", "label": "Anthropic API",
            "base_url": "https://api.anthropic.com",
            "api_key": "", "api_key_env": "ANTHROPIC_API_KEY",
            "model": "claude-sonnet-5-5", "max_tokens": 4096,
        },
        "openai": {
            "kind": "openai", "label": "OpenAI API",
            "base_url": "https://api.openai.com/v1",
            "api_key": "", "api_key_env": "OPENAI_API_KEY", "model": "",
        },
        "gemini": {
            "kind": "openai", "label": "Google Gemini API",
            "base_url":
                "https://generativelanguage.googleapis.com/v1beta/openai",
            "api_key": "", "api_key_env": "GEMINI_API_KEY", "model": "",
        },
        "custom": {
            "kind": "openai",
            "label": "Custom OpenAI-compatible server",
            "base_url": "", "api_key": "", "api_key_env": "", "model": "",
        },
    },
}

APPROVAL_MODES = ("edits", "all", "none")
_lock = threading.RLock()
_cache = None


def _merge(base, extra):
    out = copy.deepcopy(base)
    for key, val in (extra or {}).items():
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], val)
        else:
            out[key] = val
    return out


def load(force=False):
    global _cache
    with _lock:
        if _cache is not None and not force:
            return _cache
        data = {}
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = {}
        _cache = _merge(DEFAULTS, data)
        if _cache.get("approvals") not in APPROVAL_MODES:
            _cache["approvals"] = "edits"
        return _cache


def _write_private(path, data):
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)


def save(cfg=None):
    global _cache
    with _lock:
        if cfg is not None:
            _cache = cfg
        _write_private(CONFIG_FILE, load())


def public_view():
    """The settings with API keys replaced by a has-key flag."""
    cfg = copy.deepcopy(load())
    for prov in cfg["providers"].values():
        if "api_key" in prov:
            env_name = prov.get("api_key_env") or ""
            prov["has_key"] = bool(prov["api_key"])
            prov["env_key_present"] = bool(env_name and
                                           os.environ.get(env_name))
            prov["api_key"] = ""
    return cfg


def update(changes):
    """Apply CHANGES from the wiring page. An empty api_key keeps the old one;
    the special value "__clear__" removes it."""
    with _lock:
        cfg = load()
        for key in ("chat_provider", "agent_provider"):
            if changes.get(key) in cfg["providers"]:
                cfg[key] = changes[key]
        if changes.get("approvals") in APPROVAL_MODES:
            cfg["approvals"] = changes["approvals"]
        if "autostart" in changes:
            cfg["autostart"] = bool(changes["autostart"])
        for key, low, high in (("max_steps", 1, 100),
                               ("request_timeout", 5, 3600),
                               ("port", 1024, 65535)):
            if key in changes:
                try:
                    cfg[key] = max(low, min(high, int(changes[key])))
                except (TypeError, ValueError):
                    pass
        for name, new in (changes.get("providers") or {}).items():
            prov = cfg["providers"].get(name)
            if prov is None or not isinstance(new, dict):
                continue
            for field in ("base_url", "model", "binary", "api_key_env"):
                if field in new and field in prov:
                    prov[field] = str(new[field]).strip()
            if "max_tokens" in new and "max_tokens" in prov:
                try:
                    prov["max_tokens"] = max(64, int(new["max_tokens"]))
                except (TypeError, ValueError):
                    pass
            if "api_key" in prov and new.get("api_key"):
                key = str(new["api_key"]).strip()
                prov["api_key"] = "" if key == "__clear__" else key
        save(cfg)
        return cfg


def api_key(prov):
    if prov.get("api_key"):
        return prov["api_key"]
    env_name = prov.get("api_key_env") or ""
    return os.environ.get(env_name, "") if env_name else ""


def new_token():
    return secrets.token_urlsafe(32)


def write_bridge_file(port, token):
    """Tell local clients (Emacs) where the bridge is and how to log in."""
    _write_private(BRIDGE_FILE, {"host": "127.0.0.1", "port": port,
                                 "token": token, "pid": os.getpid()})


def remove_bridge_file():
    try:
        os.remove(BRIDGE_FILE)
    except OSError:
        pass
