"""Shared test support: a stand-in for Coot and a scratch home folder.

Import this module before bandicoot_ai. It points HOME at a temporary folder
(so that no test touches the real ~/.bandicoot-ai), installs a small fake
coot module, and offers a Bridge that plays the part of Bandicoot's main
thread while the server runs.
"""

import atexit
import json
import os
import shutil
import struct
import sys
import tempfile
import threading
import time
import types
import urllib.error
import urllib.request
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRATCH = tempfile.mkdtemp(prefix="bandicoot-ai-test-")
atexit.register(shutil.rmtree, SCRATCH, True)
os.environ["HOME"] = SCRATCH
os.environ.pop("BANDICOOT_AI", None)
os.environ["COOT_PYTHON_DIR"] = ROOT
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def tiny_png():
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data)))
    return (b"\x89PNG\r\n\x1a\n" +
            chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00")) +
            chunk(b"IEND", b""))


def _write_png(path):
    with open(path, "wb") as fh:
        fh.write(tiny_png())


def make_fake_coot():
    coot = types.ModuleType("coot")
    coot.timers, coot.log, coot.status = [], [], []
    names = ["model.pdb", "map.mtz"]
    coot.bandicoot_python_timeout_add = \
        lambda ms, fn: coot.timers.append(fn) or 1
    coot.use_graphics_interface_state = lambda: 1
    coot.graphics_n_molecules = lambda: len(names)
    coot.is_valid_model_molecule = lambda i: 1 if i == 0 else 0
    coot.is_valid_map_molecule = lambda i: 1 if i == 1 else 0
    coot.valid_model_molecule_qm = lambda i: i == 0
    coot.molecule_name = lambda i: names[i]
    coot.rotation_centre_position = lambda axis: [1.0, 2.0, 3.0][axis]
    coot.set_rotation_centre = \
        lambda x, y, z: coot.log.append(("centre", x, y, z))
    coot.active_residue_py = lambda: [0, "A", 12, "", " CA ", ""]
    coot.chain_ids = lambda imol: ["A", "B"]
    coot.delete_residue = lambda imol, chain_id, resno, ins_code: \
        coot.log.append(("delete", imol, chain_id, resno)) or 1
    coot.add_nucleotide = lambda imol, chain_id, res_no: 1
    coot.mutate_base = lambda imol, chain_id, res_no, ins_code, res_type: 1
    coot.refine_zone = lambda imol, chain_id, resno1, resno2, altconf: 1
    coot.set_imol_refinement_map = lambda imol: imol
    coot.add_status_bar_text = lambda text: coot.status.append(text)
    coot.screendump_image = _write_png
    return coot


coot = make_fake_coot()
sys.modules["coot"] = coot

import __main__  # noqa: E402

for _name in dir(coot):
    if not _name.startswith("_") and _name not in ("timers", "log", "status"):
        setattr(__main__, _name, getattr(coot, _name))
__main__.coot = coot


class FakeOllama(object):
    """A local HTTP server that answers like Ollama from a script."""

    def __init__(self):
        self.script, self.seen = [], []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _reply(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._reply({"models": [{"name": "llama-test:latest"}]})

            def do_POST(self):
                length = int(self.headers["Content-Length"])
                owner.seen.append(json.loads(self.rfile.read(length)))
                text = owner.script.pop(0) if owner.script else "ready"
                self._reply({"message": {"role": "assistant",
                                         "content": text}})

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.server.server_port
        threading.Thread(target=self.server.serve_forever,
                         daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Bridge(object):
    """Run the bandicoot_ai server with a thread acting as the main thread."""

    def __init__(self, port=18790):
        import bandicoot_ai
        self._module = bandicoot_ai
        self._stop = threading.Event()
        ready = threading.Event()
        box = {}

        def main_thread():
            box["port"] = bandicoot_ai.start(port)
            ready.set()
            while not self._stop.is_set():
                for fn in list(coot.timers):
                    fn()
                time.sleep(0.01)
            bandicoot_ai.stop()

        self._thread = threading.Thread(target=main_thread, daemon=True)
        self._thread.start()
        ready.wait(10)
        self.port = box["port"]
        with open(os.path.join(SCRATCH, ".bandicoot-ai", "bridge.json")) as fh:
            self.token = json.load(fh)["token"]

    def call(self, path, body=None, token=None, host=None,
             ctype="application/json"):
        """Return (HTTP status, decoded JSON or text)."""
        headers = {"X-Bandicoot-Token": self.token if token is None
                   else token}
        if body is not None:
            headers["Content-Type"] = ctype
        if host:
            headers["Host"] = host
        req = urllib.request.Request(
            "http://127.0.0.1:%d%s" % (self.port, path),
            data=None if body is None else json.dumps(body).encode(),
            headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode()

    def close(self):
        self._stop.set()
        self._thread.join(10)
