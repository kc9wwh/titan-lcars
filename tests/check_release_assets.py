#!/usr/bin/env python3
"""Verify staged release assets before publishing them.

Usage:
    python3 tests/check_release_assets.py --version 0.4.0 ASSET_DIR

Asserts the expected six assets exist and are non-empty:
    titan-lcars-frame.zip
    titan-lcars-theme.xpi
    titan-lcars-newtab.xpi
    titan-lcars-theme-<version>.xpi
    titan-lcars-newtab-<version>.xpi
    SHA256SUMS.txt
XPIs must contain manifest.json with the release version; the frame ZIP must
contain the chrome tree, installer files and the .command launcher; and
SHA256SUMS.txt must list all five archives with matching digests.
Exits non-zero and lists every problem found.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile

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


def check(directory, version):
    directory = Path(directory)
    problems = []
    archives = expected_names(version)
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
        except Exception as error:
            problems.append(f"{name} is not a readable zip: {error}")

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
    for name in archives:
        if name not in listed:
            problems.append(f"SHA256SUMS.txt does not list {name}")
            continue
        path = directory / name
        if path.is_file() and listed[name] != sha256(path):
            problems.append(f"SHA256SUMS.txt digest does not match {name}")
    extra = sorted(set(listed) - set(archives))
    if extra:
        problems.append(f"SHA256SUMS.txt lists unexpected files: {extra}")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        problems = check(args.directory, args.version)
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
