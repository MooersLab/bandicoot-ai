import base64
import os
import stat
import tempfile
import unittest

import harness
from bandicoot_ai import config, providers

IMAGE = {"media_type": "image/png",
         "data": base64.b64encode(harness.tiny_png()).decode()}
REPLY = {"message": {"content": "o"},
         "content": [{"type": "text", "text": "a"}],
         "choices": [{"message": {"content": "p"}}]}


class PayloadTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self._http = providers._http
        providers._http = lambda url, payload=None, headers=None, \
            timeout=300: (self.sent.append((url, payload, headers)) or REPLY)
        cfg = config.load()["providers"]
        cfg["ollama"]["model"] = "llava"
        cfg["anthropic"]["api_key"] = "k-anthropic"
        cfg["openai"].update(api_key="k-openai", model="m")

    def tearDown(self):
        providers._http = self._http

    def test_each_back_end_gets_images_in_its_own_format(self):
        msgs = [{"role": "user", "content": "what is this?",
                 "images": [IMAGE]}]
        for name in ("ollama", "anthropic", "openai"):
            providers.chat(name, msgs, "sys")
        ollama, anthropic, openai = [s[1] for s in self.sent]
        self.assertEqual(ollama["messages"][1]["images"], [IMAGE["data"]])
        content = anthropic["messages"][0]["content"]
        self.assertEqual(content[0]["source"]["data"], IMAGE["data"])
        self.assertEqual(content[1], {"type": "text",
                                      "text": "what is this?"})
        self.assertEqual(anthropic["system"], "sys")
        self.assertTrue(openai["messages"][1]["content"][1]["image_url"]
                        ["url"].startswith("data:image/png;base64,"))
        self.assertEqual(self.sent[1][2]["x-api-key"], "k-anthropic")
        self.assertEqual(self.sent[2][2]["Authorization"], "Bearer k-openai")

    def test_plain_text_stays_plain(self):
        providers.chat("anthropic", [{"role": "user", "content": "hi"}])
        self.assertEqual(self.sent[0][1]["messages"],
                         [{"role": "user", "content": "hi"}])

    def test_bad_images_are_refused(self):
        for bad in ([{"media_type": "image/svg+xml", "data": "AAAA"}],
                    [{"media_type": "image/png", "data": "!!"}],
                    [{"media_type": "image/png", "data": ""}]):
            with self.assertRaises(providers.ProviderError):
                providers.clean_images(bad)
        self.assertEqual(len(providers.clean_images([IMAGE] * 9)),
                         providers.MAX_IMAGES)

    def test_missing_settings_give_clear_errors(self):
        config.load()["providers"]["gemini"]["model"] = ""
        with self.assertRaisesRegex(providers.ProviderError, "model"):
            providers.chat("gemini", [{"role": "user", "content": "x"}])
        with self.assertRaisesRegex(providers.ProviderError, "Unknown"):
            providers.chat("nope", [{"role": "user", "content": "x"}])


class ClaudeCodeTest(unittest.TestCase):
    """Run a stand-in claude command under LANG=C, as Bandicoot does."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(dir=harness.SCRATCH)
        self.binary = os.path.join(self.folder, "claude")
        with open(self.binary, "w") as fh:
            fh.write('#!/bin/bash\necho "args: $*"\n'
                     'echo "files: $(ls | tr \'\\n\' \' \')"\ncat\n')
        os.chmod(self.binary, os.stat(self.binary).st_mode | stat.S_IXUSR)
        prov = config.load()["providers"]["claude_code"]
        prov["binary"], prov["model"] = self.binary, "opus"
        self.saved = {k: os.environ.get(k) for k in ("LANG", "LC_ALL")}
        os.environ["LANG"] = os.environ["LC_ALL"] = "C"

    def tearDown(self):
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        config.load()["providers"]["claude_code"]["binary"] = ""

    def test_unicode_and_images_reach_the_command(self):
        reply = providers.chat("claude_code", [
            {"role": "user", "content": "first"},
            {"role": "assistant", "content": "answer"},
            {"role": "user", "content": "fit the \u201comit\u201d density, "
             "2.1 \u00c5", "images": [IMAGE]}], "SYSTEM TEXT")
        self.assertIn("args: -p --output-format text --model opus", reply)
        self.assertIn("files: attached-image-1.png", reply)
        self.assertIn("\u201comit\u201d density, 2.1 \u00c5", reply)
        self.assertIn("./attached-image-1.png", reply)
        self.assertIn("SYSTEM TEXT", reply)
        self.assertIn("Assistant: answer", reply)

    def test_missing_binary(self):
        config.load()["providers"]["claude_code"]["binary"] = "/no/such/claude"
        with self.assertRaisesRegex(providers.ProviderError, "not found"):
            providers.chat("claude_code", [{"role": "user", "content": "x"}])


class ConfigTest(unittest.TestCase):
    def test_keys_are_private(self):
        config.update({"providers": {"anthropic": {"api_key": "sk-secret"}}})
        view = config.public_view()["providers"]["anthropic"]
        self.assertEqual((view["api_key"], view["has_key"]), ("", True))
        mode = stat.S_IMODE(os.stat(config.CONFIG_FILE).st_mode)
        self.assertEqual(mode, 0o600)
        config.update({"providers": {"anthropic": {"api_key": ""}}})
        self.assertEqual(config.load()["providers"]["anthropic"]["api_key"],
                         "sk-secret")
        config.update({"approvals": "bogus", "max_steps": 999})
        self.assertEqual(config.load()["approvals"], "edits")
        self.assertEqual(config.load()["max_steps"], 100)


if __name__ == "__main__":
    unittest.main()
