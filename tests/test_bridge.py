"""End-to-end tests: the web server, the Emacs bridge, and the agent loop."""

import http.cookiejar
import json
import os
import time
import unittest
import urllib.error
import urllib.request

import harness
from bandicoot_ai import config


class BridgeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ollama = harness.FakeOllama()
        cls.bridge = harness.Bridge()
        cls.call = staticmethod(cls.bridge.call)
        cls.call("/api/config", {
            "chat_provider": "ollama", "agent_provider": "ollama",
            "approvals": "edits",
            "providers": {"ollama": {"base_url": cls.ollama.url,
                                     "model": "llama-test:latest"}}})

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        cls.ollama.close()

    def wait(self, session_id, done):
        for _ in range(400):
            state = self.call("/api/agent/state?id=%s&since=0"
                              % session_id)[1]
            if done(state):
                return state
            time.sleep(0.03)
        self.fail("timed out: " + json.dumps(state)[:600])

    # -- access control
    def test_requests_need_the_token_and_the_right_host(self):
        self.assertEqual(self.call("/api/status", token="wrong")[0], 401)
        self.assertEqual(self.call("/api/status",
                                   host="evil.example:%d" % self.bridge.port)[0],
                         403)
        self.assertEqual(self.call("/api/eval", {"code": "1"},
                                   ctype="text/plain")[0], 400)
        bridge_file = os.path.join(harness.SCRATCH, ".bandicoot-ai",
                                   "bridge.json")
        self.assertEqual(oct(os.stat(bridge_file).st_mode)[-3:], "600")

    def test_pages_need_the_token_then_use_a_cookie(self):
        base = "http://127.0.0.1:%d" % self.bridge.port
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(base + "/chat")
        self.assertEqual(caught.exception.code, 403)
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        for page in ("", "chat", "agent", "wiring"):
            html = opener.open("%s/%s?token=%s" % (base, page,
                                                   self.bridge.token)).read()
            self.assertIn(b"Bandicoot AI", html)
        self.assertIn(b"makeAttachments",
                      opener.open(base + "/static/common.js").read())
        status = json.loads(opener.open(base + "/api/status").read())
        self.assertIn("approvals", status)

    # -- the bridge that Emacs uses
    def test_eval_runs_on_the_main_thread(self):
        status = self.call("/api/status")[1]
        self.assertTrue(status["main_thread_pump"])
        self.assertEqual(len(status["state"]["molecules"]), 2)
        self.assertEqual(status["state"]["centre"], [1.0, 2.0, 3.0])
        reply = self.call("/api/eval", {
            "lang": "scheme", "code": '(display "hi") (molecule-name 1)'})[1]
        self.assertEqual(reply, {"ok": True, "value": "map.mtz",
                                 "repr": '"map.mtz"', "output": "hi",
                                 "error": ""})
        reply = self.call("/api/eval", {"lang": "python", "code": "1/0"})[1]
        self.assertIn("ZeroDivisionError", reply["error"])
        import threading
        ident = self.call("/api/eval", {
            "lang": "python",
            "code": "__import__('threading').get_ident()"})[1]["value"]
        self.assertEqual(ident, self.bridge._thread.ident)
        self.assertNotEqual(ident, threading.get_ident())

    # -- wiring
    def test_wiring_endpoints(self):
        self.assertEqual(self.call("/api/models",
                                   {"provider": "ollama"})[1]["models"],
                         ["llama-test:latest"])
        self.assertEqual(self.call("/api/test",
                                   {"provider": "ollama"})[1]["reply"],
                         "ready")
        self.call("/api/config",
                  {"providers": {"openai": {"api_key": "sk-secret"}}})
        self.assertNotIn("sk-secret", json.dumps(self.call("/api/config")[1]))

    def test_chat_sends_state_and_snapshot_works(self):
        self.ollama.script[:] = ["Use ```python\nprint(1)\n```"]
        reply = self.call("/api/chat", {
            "messages": [{"role": "user", "content": "hello"}]})[1]
        self.assertIn("print(1)", reply["reply"])
        self.assertIn("model.pdb",
                      self.ollama.seen[-1]["messages"][0]["content"])
        shot = self.call("/api/snapshot", {})[1]
        self.assertTrue(shot["ok"])
        self.assertEqual(shot["image"]["media_type"], "image/png")

    # -- the agent
    def test_agent_approvals_progress_and_images(self):
        coot = harness.coot
        del coot.log[:], coot.status[:]
        self.call("/api/config", {"approvals": "edits"})
        self.ollama.script[:] = [
            "Looking.\n```coot\nprint(chain_ids(0))\n```",
            "Trying.\n```coot\nadd_residue_from_library(0, 'A', 5)\n```",
            "Deleting.\n```coot\ndelete_residue(0, 'A', 12, '')\n```",
            "OK, I will not delete it. What next?"]
        shot = self.call("/api/snapshot", {})[1]["image"]
        sid = self.call("/api/agent/send", {"text": "delete residue 12",
                                            "images": [shot]})[1]["id"]
        state = self.wait(sid, lambda s: s["pending"])
        self.assertEqual([e["type"] for e in state["events"]],
                         ["user", "assistant", "command", "result",
                          "assistant", "info", "assistant", "pending"])
        self.assertEqual(state["events"][0]["images"], 1)
        self.assertEqual(self.ollama.seen[-1]["messages"][1]["images"],
                         [shot["data"]])
        self.assertIn("['A', 'B']", state["events"][3]["text"])
        self.assertIn("do not exist", state["events"][5]["text"])
        self.assertTrue(state["running"])
        self.assertEqual((state["phase"], state["step"]), ("approval", 3))
        self.assertFalse([e for e in coot.log if e[0] == "delete"])

        self.call("/api/agent/approve", {"id": sid, "approve": False})
        state = self.wait(sid, lambda s: not s["running"])
        self.assertEqual([e["type"] for e in state["events"][-3:]],
                         ["declined", "assistant", "done"])
        self.assertEqual((state["outcome"], state["phase"]),
                         ("Finished", "idle"))
        self.assertFalse([e for e in coot.log if e[0] == "delete"])
        self.assertTrue(any("waiting for your approval" in s
                            for s in coot.status))
        self.assertIn("finished after 4 step(s)", coot.status[-1])

        self.ollama.script[:] = [
            "```coot\ndelete_residue(0, 'A', 12, '')\n```", "Done."]
        self.call("/api/agent/send", {"id": sid, "text": "go ahead"})
        self.wait(sid, lambda s: s["pending"])
        self.call("/api/agent/approve", {"id": sid, "approve": True})
        state = self.wait(sid, lambda s: not s["running"])
        self.assertIn(("delete", 0, "A", 12), coot.log)
        self.assertEqual(state["events"][-2]["text"], "Done.")

    def test_agent_with_approvals_off_and_stop(self):
        coot = harness.coot
        del coot.log[:]
        self.call("/api/config", {"approvals": "none"})
        self.ollama.script[:] = [
            "```coot\ndelete_residue(0, 'B', 1, '')\n```", "Done."]
        sid = self.call("/api/agent/send", {"text": "again"})[1]["id"]
        self.wait(sid, lambda s: not s["running"] and len(s["events"]) > 2)
        self.assertIn(("delete", 0, "B", 1), coot.log)

        self.call("/api/config", {"approvals": "all"})
        self.ollama.script[:] = ["```coot\nprint(1)\n```"]
        sid = self.call("/api/agent/send", {"text": "print"})[1]["id"]
        self.wait(sid, lambda s: s["pending"])
        self.call("/api/agent/stop", {"id": sid})
        state = self.wait(sid, lambda s: not s["running"])
        self.assertEqual(state["outcome"], "Stopped by you")
        self.call("/api/config", {"approvals": "edits"})
        self.assertEqual(config.load()["approvals"], "edits")


if __name__ == "__main__":
    unittest.main()
