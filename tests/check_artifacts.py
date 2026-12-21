#!/usr/bin/env python3
"""Assert the built packages in dist/ contain exactly what they should.

Run after scripts/package.sh and scripts/package-frame.sh:
    python3 tests/check_artifacts.py
Exits non-zero and lists every problem found.
"""

import json
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"

failures = []


def check(condition, message):
    print(("ok   " if condition else "FAIL ") + message)
    if not condition:
        failures.append(message)


def names(archive):
    with ZipFile(archive) as zf:
        return zf.namelist()


def read_json(archive, member):
    with ZipFile(archive) as zf:
        return json.loads(zf.read(member))


for part in ("theme", "newtab"):
    for suffix in ("xpi", "zip"):
        archive = DIST / f"titan-lcars-{part}.{suffix}"
        check(archive.is_file(), f"{archive.name} exists")
        if not archive.is_file():
            continue
        members = names(archive)
        check("manifest.json" in members, f"{archive.name} has root manifest.json")
        junk = [m for m in members if ".DS_Store" in m or "__pycache__" in m
                or m.startswith(("scripts/", "tests/", ".git/"))]
        check(not junk, f"{archive.name} contains no junk ({junk or 'clean'})")
        inside = read_json(archive, "manifest.json")
        source = json.loads((ROOT / part / "manifest.json").read_text())
        check(inside.get("version") == source.get("version"),
              f"{archive.name} version {inside.get('version')} matches source")
        check(inside.get("browser_specific_settings", {}).get("gecko", {}).get("id")
              == source.get("browser_specific_settings", {}).get("gecko", {}).get("id"),
              f"{archive.name} add-on id matches source")
        check(inside.get("browser_specific_settings", {}).get("gecko", {}).get("update_url")
              == source.get("browser_specific_settings", {}).get("gecko", {}).get("update_url"),
              f"{archive.name} update_url matches source")

frame = DIST / "titan-lcars-frame.zip"
check(frame.is_file(), "titan-lcars-frame.zip exists")
if frame.is_file():
    with ZipFile(frame) as zf:
        members = zf.namelist()
        infos = {info.filename: info for info in zf.infolist()}
    for required in ("chrome/userChrome.css", "Install Titan Frame.command",
                     "install-frame.sh", "install-frame.py", "INSTALL.md",
                     "macos/calendar-bridge/TitanCalendarBridge.swift",
                     "macos/calendar-bridge/Info.plist",
                     "Install Titan Calendar Bridge.command",
                     "install-calendar-bridge.sh", "install-calendar-bridge.py"):
        check(required in members, f"frame zip contains {required}")
    for name in ("Install Titan Frame.command", "Install Titan Calendar Bridge.command"):
        command = infos.get(name)
        if command is not None:
            executable = bool((command.external_attr >> 16) & 0o111)
            check(executable, f"{name} is executable")
    leaked = [m for m in members if Path(m).name == "user.js"]
    check(not leaked, f"frame zip ships no user.js ({leaked or 'clean'})")
    junk = [m for m in members if ".DS_Store" in m or "__pycache__" in m]
    check(not junk, f"frame zip contains no junk ({junk or 'clean'})")

if failures:
    print(f"\n{len(failures)} artifact check(s) failed")
    sys.exit(1)
print("\nAll artifact checks passed")
