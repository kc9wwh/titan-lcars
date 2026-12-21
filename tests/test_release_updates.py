import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import check_release_assets
import check_release_version

ROOT = Path(__file__).resolve().parents[1]
GENERATOR_PATH = ROOT / "scripts" / "generate-updates-json.py"
SPEC = importlib.util.spec_from_file_location("generate_updates_json", GENERATOR_PATH)
GENERATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GENERATOR)

REPO = "kc9wwh/titan-lcars"
VERSION = "0.5.1"
UPDATE_URL = f"https://github.com/{REPO}/releases/latest/download/updates.json"


def _write_frame_zip(path):
    with ZipFile(path, "w") as zf:
        for member in check_release_assets.FRAME_REQUIRED:
            info = ZipInfo(member)
            if member == "Install Titan Frame.command":
                info.external_attr = 0o755 << 16
            zf.writestr(info, "stub\n")


def _write_xpi(path, addon_id, version, update_url=UPDATE_URL):
    gecko = {"id": addon_id}
    if update_url is not None:
        gecko["update_url"] = update_url
    manifest = {
        "manifest_version": 2,
        "name": addon_id,
        "version": version,
        "browser_specific_settings": {"gecko": gecko},
    }
    with ZipFile(path, "w") as zf:
        zf.writestr("manifest.json", json.dumps(manifest))


def _write_checksums(directory, version):
    names = check_release_assets.expected_names(version) + ["updates.json"]
    lines = [
        f"{check_release_assets.sha256(directory / name)}  {name}"
        for name in names
    ]
    (directory / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _stage_valid_release(directory, version=VERSION, repo=REPO, update_url=UPDATE_URL):
    _write_frame_zip(directory / "titan-lcars-frame.zip")
    for part, addon_id in (
        ("theme", "titan-lcars-theme@roskos.me"),
        ("newtab", "titan-lcars-newtab@roskos.me"),
    ):
        versioned = directory / f"titan-lcars-{part}-{version}.xpi"
        _write_xpi(versioned, addon_id, version, update_url=update_url)
        (directory / f"titan-lcars-{part}.xpi").write_bytes(versioned.read_bytes())
    data = GENERATOR.generate(directory, version, repo=repo)
    (directory / "updates.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    _write_checksums(directory, version)


class ReleaseUpdatesTests(unittest.TestCase):
    def test_valid_release_assets_with_updates_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _stage_valid_release(directory)
            problems = check_release_assets.check(directory, VERSION, repo=REPO)
            self.assertEqual(problems, [])

    def test_fails_when_update_hash_is_wrong(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _stage_valid_release(directory)
            updates_path = directory / "updates.json"
            data = json.loads(updates_path.read_text(encoding="utf-8"))
            data["addons"]["titan-lcars-theme@roskos.me"]["updates"][0]["update_hash"] = "sha256:bad"
            updates_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            _write_checksums(directory, VERSION)
            problems = check_release_assets.check(directory, VERSION, repo=REPO)
            self.assertTrue(any("update_hash" in p for p in problems), problems)

    def test_fails_when_update_link_is_wrong(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _stage_valid_release(directory)
            updates_path = directory / "updates.json"
            data = json.loads(updates_path.read_text(encoding="utf-8"))
            data["addons"]["titan-lcars-newtab@roskos.me"]["updates"][0]["update_link"] = (
                "https://github.com/kc9wwh/titan-lcars/releases/latest/download/titan-lcars-newtab.xpi"
            )
            updates_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            _write_checksums(directory, VERSION)
            problems = check_release_assets.check(directory, VERSION, repo=REPO)
            self.assertTrue(any("update_link" in p for p in problems), problems)

    def test_fails_when_addon_id_missing_from_updates_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _stage_valid_release(directory)
            updates_path = directory / "updates.json"
            data = json.loads(updates_path.read_text(encoding="utf-8"))
            del data["addons"]["titan-lcars-theme@roskos.me"]
            updates_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            _write_checksums(directory, VERSION)
            problems = check_release_assets.check(directory, VERSION, repo=REPO)
            self.assertTrue(
                any("missing non-empty updates" in p and "titan-lcars-theme@roskos.me" in p for p in problems),
                problems,
            )

    def test_fails_when_xpi_update_url_missing_or_wrong(self):
        for bad_url in (None, "https://example.com/updates.json"):
            with self.subTest(bad_url=bad_url):
                with tempfile.TemporaryDirectory() as tmp:
                    directory = Path(tmp)
                    _stage_valid_release(directory, update_url=bad_url)
                    problems = check_release_assets.check(directory, VERSION, repo=REPO)
                    self.assertTrue(any("update_url" in p for p in problems), problems)

    def test_check_release_version_matches_repo_and_rejects_mismatch(self):
        version, problems = check_release_version.check("v0.5.1", ROOT)
        self.assertEqual(version, "0.5.1")
        self.assertEqual(problems, [])

        _, bad_problems = check_release_version.check("v0.5.0", ROOT)
        self.assertTrue(any("0.5.1" in p and "0.5.0" in p for p in bad_problems), bad_problems)


if __name__ == "__main__":
    unittest.main()
