"""Calendar bridge installer tests (stdlib only, cross-platform)."""
import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "install_calendar_bridge", ROOT / "scripts/install-calendar-bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class CalendarBridgeTests(unittest.TestCase):
    def test_launch_agent_plist(self):
        plist = bridge.launch_agent_plist(Path("/tmp/titan-test-home"))
        listeners = plist["Sockets"]["Listeners"]
        self.assertEqual(listeners["SockPathMode"], 384)  # 0600 decimal
        self.assertFalse(plist["RunAtLoad"])
        self.assertEqual(plist["AssociatedBundleIdentifiers"],
                         ["me.roskos.titan-lcars.calendar-bridge"])
        self.assertEqual(plist["ProgramArguments"][1], "--socket")
        self.assertLess(len(listeners["SockPathName"].encode()), 104)

    def test_native_manifest(self):
        manifest = bridge.native_manifest(Path("/tmp/titan-test-home"))
        self.assertEqual(manifest["name"], "titan_lcars_calendar")
        self.assertEqual(manifest["type"], "stdio")
        self.assertEqual(manifest["allowed_extensions"],
                         ["titan-lcars-newtab@roskos.me"])
        self.assertTrue(manifest["path"].endswith("titan-calendar-host"))

    def test_dry_run(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/install-calendar-bridge.py"),
             "--dry-run", "--home", "/tmp/titan-test-home"],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("TitanCalendarBridge", result.stdout)

    def test_non_macos_rejected(self):
        if sys.platform == "darwin":
            self.skipTest("on macOS")
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/install-calendar-bridge.py"),
             "--home", "/tmp/titan-test-home"],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("macOS only", result.stderr)

    def test_uninstall_removes_artifacts(self):
        if sys.platform != "darwin":
            self.skipTest("macOS only")
        import tempfile
        with tempfile.TemporaryDirectory() as home:
            p = bridge.paths(Path(home))
            for target in (p["app"], p["manifest"], p["agent"]):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("stale")
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/install-calendar-bridge.py"),
                 "--uninstall", "--home", home],
                capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            for target in (p["app"], p["manifest"], p["agent"]):
                self.assertFalse(target.exists(), target)


if __name__ == "__main__":
    unittest.main()
