# bandicoot_ai_loader.py -- entry points for the AI panels and Emacs bridge.
#
# Loaded by coot_load_modules.py into __main__, so the functions below can be
# typed in the scripting console:
#
#   start_ai_panels()    start the local server (panels + Emacs bridge)
#   open_ai_panels()     open the home page in the web browser
#   open_ai_chat()       open the chatbot window
#   open_ai_agent()      open the AI agent window
#   open_ai_wiring()     open the page that wires up Ollama, Claude Code,
#                        and the hosted model APIs
#   stop_ai_panels()     stop the server
#   coot_apropos("word") list Coot functions whose name contains "word"
#   coot_scheme("(...)") evaluate Scheme with the built-in mini interpreter
#
# The server starts by itself when Bandicoot is launched with bin/bcoot-ai,
# when BANDICOOT_AI=1 is set, or when "Start with Bandicoot" is ticked on the
# wiring page. Otherwise nothing listens until start_ai_panels() is called.

import os as _bcai_os
import sys as _bcai_sys

_bcai_dir = _bcai_os.getenv("COOT_PYTHON_DIR")
if _bcai_dir and _bcai_dir not in _bcai_sys.path:
    _bcai_sys.path.insert(0, _bcai_dir)


def start_ai_panels(port=None):
    """Start the AI panels server and the Emacs bridge. Return the port."""
    import bandicoot_ai
    return bandicoot_ai.start(port)


def stop_ai_panels():
    """Stop the AI panels server and the Emacs bridge."""
    import bandicoot_ai
    bandicoot_ai.stop()


def open_ai_panels(page=""):
    """Open an AI panel ("", "chat", "agent" or "wiring") in the browser."""
    import bandicoot_ai.server
    return bandicoot_ai.server.open_page(page)


def open_ai_chat():
    """Open the chatbot window."""
    return open_ai_panels("chat")


def open_ai_agent():
    """Open the AI agent window."""
    return open_ai_panels("agent")


def open_ai_wiring():
    """Open the window that wires up the model back ends."""
    return open_ai_panels("wiring")


def coot_apropos(word, limit=200):
    """Return the sorted names of Coot functions that contain WORD."""
    word = str(word).lower()
    names = set()
    for name, value in list(globals().items()):
        if word in name.lower() and callable(value) \
                and not name.startswith("_"):
            names.add(name)
    try:
        import coot as _c
        names.update(n for n in dir(_c)
                     if word in n.lower() and not n.startswith("_")
                     and callable(getattr(_c, n, None)))
    except Exception:
        pass
    return sorted(names)[:limit]


def coot_scheme(text):
    """Evaluate Scheme TEXT with the mini interpreter and return the value."""
    import bandicoot_ai.executor
    return bandicoot_ai.executor.interpreter().eval_string(text)


def _bcai_autostart():
    wanted = _bcai_os.getenv("BANDICOOT_AI", "") not in ("", "0")
    if not wanted:
        try:
            import bandicoot_ai.config
            wanted = bool(bandicoot_ai.config.load().get("autostart"))
        except Exception:
            wanted = False
    if not wanted:
        return
    try:
        import coot as _c
        if not _c.use_graphics_interface_state():
            return
    except Exception:
        pass
    try:
        start_ai_panels()
        page = _bcai_os.getenv("BANDICOOT_AI_OPEN")
        if page is not None and page != "0":
            open_ai_panels("" if page in ("1", "home") else page)
    except Exception as _exc:
        print("[bandicoot-ai] could not start: %s" % _exc)


_bcai_autostart()
