"""Unit tests for scripts/watch-firefox.py (stdlib only, no network).

Run: python3 -m unittest discover -s tests -p 'test_*.py' -v
"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "watch_firefox", ROOT / "scripts" / "watch-firefox.py")
watch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(watch)

PIN_TEXT = """\
# comment stays
FIREFOX_MAJOR=162
GECKODRIVER_VERSION=0.37.1
ESR_NOVA_MIN=157
"""

FEED_162 = {
    "LATEST_FIREFOX_VERSION": "162.0.1",
    "FIREFOX_ESR": "153.9.0esr",
    "FIREFOX_ESR_NEXT": "",
}
FEED_163 = {
    "LATEST_FIREFOX_VERSION": "163.0",
    "FIREFOX_ESR": "153.9.0esr",
    "FIREFOX_ESR_NEXT": "",
}
DRIVER_0371 = {"tag_name": "v0.37.1"}
DRIVER_0380 = {"tag_name": "v0.38.0"}


class WatchFirefoxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pin_path = Path(self.tmp.name) / "firefox-pin.txt"
        self.pin_path.write_text(PIN_TEXT, encoding="utf-8")
        self.pin = watch.read_pin(self.pin_path)

    def test_repo_pin_is_present_and_valid(self):
        pin = watch.read_pin(ROOT / ".github" / "firefox-pin.txt")
        self.assertEqual(pin["FIREFOX_MAJOR"], "162")
        self.assertEqual(pin["GECKODRIVER_VERSION"], "0.37.1")
        self.assertEqual(pin["ESR_NOVA_MIN"], "157")

    def test_current_feed_and_driver_need_no_changes(self):
        result = watch.decide(self.pin, FEED_162, DRIVER_0371)
        self.assertEqual(result["bump"], "false")
        self.assertEqual(result["next_major"], "162")
        self.assertEqual(result["geckodriver_bump"], "false")
        self.assertEqual(result["esr_nova"], "false")

    def test_new_major_with_newer_driver_bumps_both(self):
        result = watch.decide(self.pin, FEED_163, DRIVER_0380)
        self.assertEqual(result["bump"], "true")
        self.assertEqual(result["current_major"], "162")
        self.assertEqual(result["next_major"], "163")
        self.assertEqual(result["geckodriver_bump"], "true")
        self.assertEqual(result["geckodriver_next"], "0.38.0")

    def test_new_major_with_same_driver_keeps_driver(self):
        result = watch.decide(self.pin, FEED_163, DRIVER_0371)
        self.assertEqual(result["bump"], "true")
        self.assertEqual(result["geckodriver_bump"], "false")
        self.assertEqual(result["geckodriver_next"], "0.37.1")

    def test_newer_driver_alone_does_not_open_a_pr(self):
        result = watch.decide(self.pin, FEED_162, DRIVER_0380)
        self.assertEqual(result["bump"], "false")
        self.assertEqual(result["geckodriver_bump"], "false")
        self.assertEqual(result["geckodriver_next"], "0.37.1")

    def test_patch_within_pinned_major_is_not_a_bump(self):
        feed = dict(FEED_162, LATEST_FIREFOX_VERSION="162.0.9")
        result = watch.decide(self.pin, feed, DRIVER_0371)
        self.assertEqual(result["bump"], "false")

    def test_esr_at_nova_threshold_flags(self):
        for version in ("157.0esr", "160.1.0esr"):
            with self.subTest(version=version):
                feed = dict(FEED_162, FIREFOX_ESR=version)
                result = watch.decide(self.pin, feed, DRIVER_0371)
                self.assertEqual(result["esr_nova"], "true")
                self.assertEqual(result["esr_version"], version)

    def test_esr_next_ahead_of_current_is_considered(self):
        feed = dict(FEED_162, FIREFOX_ESR="153.9.0esr", FIREFOX_ESR_NEXT="157.0esr")
        result = watch.decide(self.pin, feed, DRIVER_0371)
        self.assertEqual(result["esr_nova"], "true")
        self.assertEqual(result["esr_version"], "157.0esr")

    def test_apply_updates_values_and_keeps_comments(self):
        code = watch.main(["apply", "--pin", str(self.pin_path),
                           "--major", "163", "--geckodriver", "0.38.0"])
        self.assertEqual(code, 0)
        text = self.pin_path.read_text(encoding="utf-8")
        self.assertIn("# comment stays\n", text)
        values = watch.read_pin(self.pin_path)
        self.assertEqual(values["FIREFOX_MAJOR"], "163")
        self.assertEqual(values["GECKODRIVER_VERSION"], "0.38.0")
        self.assertEqual(values["ESR_NOVA_MIN"], "157")

    def test_apply_without_driver_keeps_driver(self):
        code = watch.main(["apply", "--pin", str(self.pin_path),
                           "--major", "163"])
        self.assertEqual(code, 0)
        values = watch.read_pin(self.pin_path)
        self.assertEqual(values["FIREFOX_MAJOR"], "163")
        self.assertEqual(values["GECKODRIVER_VERSION"], "0.37.1")

    def test_driver_version_ordering(self):
        self.assertLess(watch.driver_tuple("0.37.1"), watch.driver_tuple("0.38.0"))
        self.assertLess(watch.driver_tuple("0.9.0"), watch.driver_tuple("0.10.0"))
        self.assertEqual(watch.driver_tuple("v0.38.0"), (0, 38, 0))


if __name__ == "__main__":
    unittest.main()
