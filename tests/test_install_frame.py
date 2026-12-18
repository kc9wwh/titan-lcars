"""Unit tests for scripts/install-frame.py against fake Firefox profiles.

Stdlib unittest only - no test dependencies to install in CI.
Run: python3 -m unittest discover -s tests -v
"""

import fcntl
import importlib.util
import io
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "install_frame", ROOT / "scripts" / "install-frame.py")
install_frame = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(install_frame)

PREF_LINE = 'user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);'


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.profile = Path(self.tmp.name) / "xyz.default-release"
        self.profile.mkdir()
        (self.profile / "prefs.js").write_text("// fake profile\n")

    def test_fresh_install_copies_chrome_and_sets_pref_once(self):
        self.assertEqual(install_frame.main([str(self.profile)]), 0)
        self.assertTrue((self.profile / "chrome" / "userChrome.css").is_file())
        user_js = (self.profile / "user.js").read_text()
        self.assertEqual(user_js.count(PREF_LINE), 1)
        self.assertIn(install_frame.MARKER, user_js)

    def test_existing_chrome_is_backed_up_and_pref_stays_single(self):
        chrome = self.profile / "chrome"
        chrome.mkdir()
        (chrome / "keep.txt").write_text("mine")
        self.assertEqual(install_frame.main([str(self.profile)]), 0)
        backups = list(self.profile.glob("chrome.titan-backup-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / "keep.txt").read_text(), "mine")
        self.assertEqual(install_frame.main([str(self.profile)]), 0)
        self.assertEqual((self.profile / "user.js").read_text().count(PREF_LINE), 1)

    def test_dry_run_changes_nothing(self):
        chrome = self.profile / "chrome"
        chrome.mkdir()
        (chrome / "keep.txt").write_text("mine")
        (self.profile / "user.js").write_text("// existing\n")
        self.assertEqual(
            install_frame.main(["--dry-run", str(self.profile)]), 0)
        self.assertEqual((chrome / "keep.txt").read_text(), "mine")
        self.assertFalse((chrome / "userChrome.css").exists())
        self.assertEqual((self.profile / "user.js").read_text(), "// existing\n")

    def test_refuses_directory_without_prefs_js(self):
        empty = Path(self.tmp.name) / "not-a-profile"
        empty.mkdir()
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(install_frame.main([str(empty)]), 1)
        self.assertIn("not a Firefox profile folder", out.getvalue())
        self.assertFalse((empty / "chrome").exists())

    def test_refuses_profile_locked_by_running_firefox(self):
        lock = self.profile / ".parentlock"
        lock.touch()
        with lock.open("r+b") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertTrue(install_frame.firefox_running(self.profile))
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(install_frame.main([str(self.profile)]), 1)
            self.assertIn("Firefox appears to be running", out.getvalue())
            self.assertFalse((self.profile / "chrome").exists())

    def test_explicit_path_skips_profile_discovery(self):
        with mock.patch.object(
                install_frame, "discover",
                side_effect=AssertionError("discovery should not run")):
            self.assertEqual(install_frame.main([str(self.profile)]), 0)
        self.assertTrue((self.profile / "chrome" / "userChrome.css").is_file())

    def test_unreadable_profiles_folder_does_not_block_discovery(self):
        home = Path(self.tmp.name) / "home"
        app_dir = home / "Library" / "Application Support" / "Firefox"
        profile = app_dir / "Profiles" / "abc.default-release"
        profile.mkdir(parents=True)
        (profile / "prefs.js").write_text("// launched\n")
        (app_dir / "profiles.ini").write_text(
            "[Install]\nDefault=Profiles/abc.default-release\n")
        real_iterdir = Path.iterdir

        def guarded(path):
            if Path(path) == app_dir / "Profiles":
                raise PermissionError(1, "Operation not permitted", str(path))
            return real_iterdir(path)

        with mock.patch.dict(os.environ, {"HOME": str(home)}), \
                mock.patch.object(Path, "iterdir", guarded):
            found = install_frame.discover()
        self.assertEqual([entry["path"] for entry in found], [profile])

    def test_unreadable_profiles_ini_raises_permission_error(self):
        home = Path(self.tmp.name) / "home"
        app_dir = home / "Library" / "Application Support" / "Firefox"
        app_dir.mkdir(parents=True)
        ini = app_dir / "profiles.ini"
        ini.write_text("[Profile0]\nPath=Profiles/abc.default-release\n")
        real_read_text = Path.read_text

        def guarded(path, *args, **kwargs):
            if Path(path) == ini:
                raise PermissionError(1, "Operation not permitted", str(path))
            return real_read_text(path, *args, **kwargs)

        with mock.patch.dict(os.environ, {"HOME": str(home)}), \
                mock.patch.object(Path, "read_text", guarded):
            with self.assertRaises(PermissionError):
                install_frame.discover()

    def test_hidden_profiles_folder_raises_permission_error(self):
        home = Path(self.tmp.name) / "home"
        app_dir = home / "Library" / "Application Support" / "Firefox"
        (app_dir / "Profiles").mkdir(parents=True)
        real_iterdir = Path.iterdir

        def guarded(path):
            if Path(path) in (app_dir, app_dir / "Profiles"):
                raise PermissionError(1, "Operation not permitted", str(path))
            return real_iterdir(path)

        with mock.patch.dict(os.environ, {"HOME": str(home)}), \
                mock.patch.object(Path, "iterdir", guarded):
            with self.assertRaises(PermissionError):
                install_frame.discover()

    def test_no_profiles_explains_fix_instead_of_prompting(self):
        with mock.patch.object(install_frame, "discover", return_value=[]):
            with redirect_stdout(io.StringIO()) as out:
                with self.assertRaises(SystemExit) as caught:
                    install_frame.main([])
        self.assertIn("No Firefox profiles found", str(caught.exception))
        self.assertIn("Full Disk Access", str(caught.exception))
        self.assertNotIn("which profile", out.getvalue())

    def test_stale_parentlock_file_is_not_running(self):
        (self.profile / ".parentlock").touch()
        self.assertFalse(install_frame.firefox_running(self.profile))

    def test_user_js_without_trailing_newline_gets_separator(self):
        original = 'user_pref("example", 1);'
        (self.profile / "user.js").write_text(original)
        self.assertEqual(install_frame.main([str(self.profile)]), 0)
        content = (self.profile / "user.js").read_text()
        self.assertTrue(content.startswith(original + "\n" + install_frame.MARKER))

    def test_default_profile_from_profiles_ini(self):
        home = Path(self.tmp.name) / "home"
        app_dir = home / "Library" / "Application Support" / "Firefox"
        profile = app_dir / "Profiles" / "abc.default-release"
        profile.mkdir(parents=True)
        (profile / "prefs.js").write_text("// launched\n")
        (app_dir / "profiles.ini").write_text(
            "[Install]\nDefault=Profiles/abc.default-release\nLocked=1\n")
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            self.assertEqual(install_frame.default_profile(), profile)


if __name__ == "__main__":
    unittest.main()
