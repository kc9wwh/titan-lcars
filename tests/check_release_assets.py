#!/usr/bin/env python3
"""Verify staged release assets before publishing them.

Usage:
    python3 tests/check_release_assets.py --version 0.5.1 [--repo owner/repo] ASSET_DIR

Asserts the expected seven assets exist and are non-empty:
    titan-lcars-frame.zip
    titan-lcars-theme.xpi
    titan-lcars-newtab.xpi
    titan-lcars-theme-<version>.xpi
    titan-lcars-newtab-<version>.xpi
    updates.json
    SHA256SUMS.txt
XPIs must contain manifest.json with the release version, gecko add-on id,
and expected self-hosted update_url; the frame ZIP must contain the chrome
tree, installer files and the .command launcher; updates.json must contain
valid self-hosted update entries matching both versioned XPIs and their
SHA-256 hashes; and SHA256SUMS.txt must list all five archives and
updates.json with matching digests.
Exits non-zero and lists every problem found.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile

DEFAULT_REPO = "kc9wwh/titan-lcars"
PARTS = ("theme", "newtab")

FRAME_REQUIRED = (
    "chrome/userChrome.css",
    "Install Titan Frame.command",
    "install-frame.sh",
    "install-frame.py",
    "INSTALL.md",
)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def expected_names(version):
    return [
        "titan-lcars-frame.zip",
        "titan-lcars-theme.xpi",
        "titan-lcars-newtab.xpi",
        f"titan-lcars-theme-{version}.xpi",
        f"titan-lcars-newtab-{version}.xpi",
    ]


def check(directory, version, repo=DEFAULT_REPO):
    directory = Path(directory)
    problems = []
    archives = expected_names(version)
    expected_update_url = f"https://github.com/{repo}/releases/latest/download/updates.json"
    addon_ids = {}
    for name in archives:
        path = directory / name
        if not path.is_file() or path.stat().st_size == 0:
            problems.append(f"{name} is missing or empty")
            continue
        try:
            with ZipFile(path) as zf:
                members = zf.namelist()
                if name == "titan-lcars-frame.zip":
                    for required in FRAME_REQUIRED:
                        if required not in members:
                            problems.append(f"{name} is missing {required}")
                    command = zf.getinfo("Install Titan Frame.command") \
                        if "Install Titan Frame.command" in members else None
                    if command is not None:
                        mode = (command.external_attr >> 16) & 0o111
                        if not mode:
                            problems.append(f"{name} Install Titan Frame.command is not executable")
                else:
                    if "manifest.json" not in members:
                        problems.append(f"{name} has no root manifest.json")
                    else:
                        manifest = json.loads(zf.read("manifest.json"))
                        found = manifest.get("version")
                        if found != version:
                            problems.append(
                                f"{name} manifest version is {found!r}, expected {version!r}"
                            )
                        gecko = manifest.get("browser_specific_settings", {}).get("gecko", {})
                        addon_id = gecko.get("id")
                        if not addon_id or not isinstance(addon_id, str):
                            problems.append(f"{name} manifest has no gecko add-on id")
                        else:
                            for part in PARTS:
                                if name == f"titan-lcars-{part}-{version}.xpi":
                                    addon_ids[part] = addon_id
                        update_url = gecko.get("update_url")
                        if update_url != expected_update_url:
                            problems.append(
                                f"{name} manifest update_url is {update_url!r}, expected {expected_update_url!r}"
                            )
        except Exception as error:
            problems.append(f"{name} is not a readable zip: {error}")

    updates_path = directory / "updates.json"
    if not updates_path.is_file() or updates_path.stat().st_size == 0:
        problems.append("updates.json is missing or empty")
    else:
        try:
            updates_data = json.loads(updates_path.read_text(encoding="utf-8"))
        except Exception as error:
            problems.append(f"updates.json is not valid JSON: {error}")
            updates_data = None
        if updates_data is not None:
            addons = updates_data.get("addons") if isinstance(updates_data, dict) else None
            if not isinstance(addons, dict):
                problems.append("updates.json must contain a top-level 'addons' object")
            else:
                for part in PARTS:
                    addon_id = addon_ids.get(part)
                    if not addon_id:
                        continue
                    entry_obj = addons.get(addon_id)
                    updates_list = entry_obj.get("updates") if isinstance(entry_obj, dict) else None
                    if not isinstance(updates_list, list) or not updates_list:
                        problems.append(f"updates.json is missing non-empty updates for {addon_id}")
                        continue
                    versioned_name = f"titan-lcars-{part}-{version}.xpi"
                    expected_link = f"https://github.com/{repo}/releases/download/v{version}/{versioned_name}"
                    versioned_path = directory / versioned_name
                    expected_hash = (
                        f"sha256:{sha256(versioned_path)}"
                        if versioned_path.is_file()
                        else None
                    )
                    matched = [
                        item for item in updates_list
                        if isinstance(item, dict) and item.get("version") == version
                    ]
                    if not matched:
                        problems.append(f"updates.json has no version {version!r} entry for {addon_id}")
                        continue
                    update_item = matched[0]
                    if update_item.get("update_link") != expected_link:
                        problems.append(
                            f"updates.json update_link for {addon_id} is {update_item.get('update_link')!r}, expected {expected_link!r}"
                        )
                    if expected_hash is not None and update_item.get("update_hash") != expected_hash:
                        problems.append(
                            f"updates.json update_hash for {addon_id} is {update_item.get('update_hash')!r}, expected {expected_hash!r}"
                        )

    checksum_targets = archives + ["updates.json"]
    sums_path = directory / "SHA256SUMS.txt"
    if not sums_path.is_file():
        problems.append("SHA256SUMS.txt is missing")
        return problems
    listed = {}
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            problems.append(f"SHA256SUMS.txt has a malformed line: {line!r}")
            continue
        digest, name = parts
        name = name.lstrip("*")
        listed[name] = digest.lower()
    for name in checksum_targets:
        if name not in listed:
            problems.append(f"SHA256SUMS.txt does not list {name}")
            continue
        path = directory / name
        if path.is_file() and listed[name] != sha256(path):
            problems.append(f"SHA256SUMS.txt digest does not match {name}")
    extra = sorted(set(listed) - set(checksum_targets))
    if extra:
        problems.append(f"SHA256SUMS.txt lists unexpected files: {extra}")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument(
        "--repo",
        default=DEFAULT_REPO,
        help=f"GitHub owner/repo (default: {DEFAULT_REPO})",
    )
    parser.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        problems = check(args.directory, args.version, repo=args.repo)
    except Exception as error:
        print(f"check_release_assets: {error}", file=sys.stderr)
        return 1
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print(f"All release asset checks passed for {args.version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
