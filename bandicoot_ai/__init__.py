"""bandicoot_ai -- browser-based chatbot and AI agent panels for Bandicoot.

Bandicoot has no Python GUI toolkit, so the panels are web pages served by a
small HTTP server that lives inside Bandicoot's embedded Python. The same
server is the bridge that Emacs (bandi-coot.el) uses to send Scheme forms.

Everything here uses the Python standard library only.
"""

__version__ = "0.2.0"

from .server import start, stop, url_for, is_running  # noqa: F401
