#!/usr/bin/env python3
"""Protocol tests for the local bridge.

No Figma needed: the tests start the bridge, connect tools/fake_plugin.py
(a simulated Figma plugin) and exercise the HTTP API + CLI.

Run from the repository root:

    python3 -m unittest discover -s tests -v
"""
import json
import os
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
BRIDGE = os.path.join(ROOT, "bridge", "figma_bridge.py")
FAKE = os.path.join(ROOT, "tools", "fake_plugin.py")


def free_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def http_json(url, payload=None, timeout=10):
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        url, data=data, headers=headers, method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_until(predicate, timeout=15, interval=0.1, label="condition"):
    deadline = time.time() + timeout
    last_error = None
    while time.time() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except Exception as exc:  # noqa: BLE001 - polling helper
            last_error = exc
        time.sleep(interval)
    raise AssertionError("%s not met within %ss (%s)" % (label, timeout, last_error))


class BridgeProcess:
    def __init__(self, port):
        self.port = port
        self.proc = None

    def url(self, path):
        return "http://127.0.0.1:%d%s" % (self.port, path)

    def start(self):
        self.proc = subprocess.Popen(
            [PY, BRIDGE, "serve", "--port", str(self.port)],
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_until(lambda: http_json(self.url("/health"), timeout=2).get("status") == "ok",
                   label="bridge /health")

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


class FakePluginProcess:
    def __init__(self, port):
        self.port = port
        self.proc = None

    def start(self):
        self.proc = subprocess.Popen(
            [PY, FAKE, "--port", str(self.port)],
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


class HealthAndErrors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.bridge = BridgeProcess(cls.port)
        cls.bridge.start()

    @classmethod
    def tearDownClass(cls):
        cls.bridge.stop()

    def test_health_shape(self):
        data = http_json(self.bridge.url("/health"))
        self.assertEqual(data["status"], "ok")
        self.assertIsInstance(data["version"], str)
        self.assertIsInstance(data["clients"], int)
        self.assertFalse(data["pluginConnected"])

    def test_status_no_plugin(self):
        data = http_json(self.bridge.url("/status"))
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["port"], self.port)
        self.assertEqual(data["plugins"], [])

    def test_exec_without_plugin_returns_error(self):
        data = http_json(self.bridge.url("/exec"), {"code": "return 1"})
        self.assertFalse(data["ok"])
        self.assertIn("No Figma plugin connected", data["error"])

    def test_missing_code_is_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            http_json(self.bridge.url("/exec"), {})
        self.assertEqual(ctx.exception.code, 400)
        payload = json.loads(ctx.exception.read().decode("utf-8"))
        self.assertFalse(payload["ok"])
        self.assertIn("code", payload["error"])

    def test_unknown_route_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            http_json(self.bridge.url("/nope"))
        self.assertEqual(ctx.exception.code, 404)


class PluginWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.bridge = BridgeProcess(cls.port)
        cls.bridge.start()
        cls.fake = FakePluginProcess(cls.port)
        cls.fake.start()
        wait_until(lambda: http_json(cls.bridge.url("/health")).get("clients") == 1,
                   label="fake plugin connect")

    @classmethod
    def tearDownClass(cls):
        cls.fake.stop()
        cls.bridge.stop()

    def test_01_status_shows_file(self):
        data = http_json(self.bridge.url("/status"))
        self.assertTrue(data["pluginConnected"])
        self.assertEqual(data["clients"], 1)
        self.assertEqual(data["plugins"][0]["file"]["fileName"], "fake-file")

    def test_02_exec_roundtrip(self):
        code = "return figma.root.name"
        data = http_json(self.bridge.url("/exec"), {"code": code, "timeout": 5000})
        self.assertTrue(data["ok"])
        self.assertTrue(data["result"]["fake"])
        self.assertEqual(data["result"]["codeLength"], len(code))
        self.assertEqual(data["fileContext"]["fileName"], "fake-file")

    def test_03_export_returns_png(self):
        data = http_json(self.bridge.url("/export"),
                         {"nodeId": "1:2", "format": "PNG", "scale": 1})
        self.assertTrue(data["ok"])
        self.assertEqual(data["mime"], "image/png")
        import base64
        raw = base64.b64decode(data["base64"])
        self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_04_cli_status(self):
        result = subprocess.run(
            [PY, BRIDGE, "status", "--port", str(self.port)],
            cwd=ROOT, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["pluginConnected"])

    def test_05_plugin_disconnect_is_cleaned_up(self):
        self.fake.stop()
        wait_until(lambda: http_json(self.bridge.url("/health")).get("clients") == 0,
                   label="plugin disconnect")
        data = http_json(self.bridge.url("/exec"), {"code": "return 1"})
        self.assertFalse(data["ok"])
        self.assertIn("No Figma plugin connected", data["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
