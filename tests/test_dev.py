"""Unit tests for scripts/dev.py (stdlib only, no Firefox).

Run: python3 -m unittest discover -s tests -p 'test_*.py' -v
"""

import importlib.util
import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("dev", ROOT / "scripts" / "dev.py")
dev = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dev)

ADDON_ID = "titan-lcars-newtab@roskos.me"


def frame(payload):
    data = json.dumps(payload).encode("utf-8")
    return str(len(data)).encode("ascii") + b":" + data


class FakeConnection:
    def __init__(self):
        self.requests = []

    def sendall(self, data):
        header, body = data.split(b":", 1)
        assert int(header) == len(body)
        self.requests.append(json.loads(body))


class FakeStream:
    def __init__(self, packets=(), error=None):
        self.buffer = b"".join(frame(packet) for packet in packets)
        self.error = error

    def read(self, size):
        if self.error is not None:
            raise self.error
        if not self.buffer:
            raise AssertionError("unexpected read past the fake replies")
        chunk, self.buffer = self.buffer[:size], self.buffer[size:]
        return chunk


class DashboardTests(unittest.TestCase):
    def test_dashboard_navigates_the_startup_tab(self):
        connection = FakeConnection()
        stream = FakeStream([
            {"from": "root", "addons": [{
                "id": ADDON_ID,
                "manifestURL": "moz-extension://uuid/manifest.json",
            }]},
            {"from": "root", "tabs": [
                {"url": "about:blank", "selected": False, "actor": "other"},
                {"url": dev.STARTUP_TAB, "selected": True, "actor": "tab1"},
            ]},
            {"from": "tab1"},
        ])
        with redirect_stdout(StringIO()):
            dev.open_dashboard(connection, stream, ADDON_ID)
        self.assertEqual([request["type"] for request in connection.requests],
                         ["listAddons", "listTabs", "navigateTo"])
        navigation = connection.requests[-1]
        self.assertEqual(navigation["to"], "tab1")
        self.assertEqual(navigation["url"], "moz-extension://uuid/newtab.html")
        self.assertFalse(navigation["waitForLoad"])

    def test_dashboard_timeout_does_not_fail_launch(self):
        connection = FakeConnection()
        stream = FakeStream(error=TimeoutError("timed out"))
        output = StringIO()
        with redirect_stdout(output):
            dev.open_dashboard(connection, stream, ADDON_ID)
        self.assertIn("Titan development: dashboard not opened", output.getvalue())
        self.assertIn("listAddons: no DevTools reply", output.getvalue())


if __name__ == "__main__":
    unittest.main()
