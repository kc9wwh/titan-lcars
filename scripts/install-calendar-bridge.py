#!/usr/bin/env python3
"""Install the Titan Calendar Bridge (macOS Calendar.app -> Firefox).

Builds TitanCalendarBridge.swift into a tiny LSUIElement .app, registers a
launchd socket-activated agent and a Firefox Native Messaging manifest, then
triggers the one-time Calendar permission prompt. ICS feeds work on every OS;
this bridge is macOS-only.

Usage:
  install-calendar-bridge.py [--dry-run] [--skip-auth] [--uninstall]
"""
import argparse
import json
import plistlib
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

APP_ID = "me.roskos.titan-lcars.calendar-bridge"
HOST_NAME = "titan_lcars_calendar"
EXTENSION_ID = "titan-lcars-newtab@roskos.me"


def paths(home):
    support = Path(home) / "Library/Application Support/TitanLCARS"
    app = support / "TitanCalendarBridge.app"
    return {
        "support": support,
        "app": app,
        "binary": app / "Contents/MacOS/TitanCalendarBridge",
        "shim": support / "titan-calendar-host",
        "manifest": Path(home) / "Library/Application Support/Mozilla/NativeMessagingHosts" / f"{HOST_NAME}.json",
        "agent": Path(home) / "Library/LaunchAgents" / f"{APP_ID}.plist",
        "socket": Path(home) / "Library/Caches/titan-cal.sock",
    }


def launch_agent_plist(home):
    p = paths(home)
    return {
        "Label": APP_ID,
        "ProgramArguments": [str(p["binary"]), "--socket"],
        "AssociatedBundleIdentifiers": [APP_ID],
        "Sockets": {"Listeners": {
            "SockPathName": str(p["socket"]),
            "SockPathMode": 384,  # octal 0600, decimal in XML plists
        }},
        "RunAtLoad": False,
    }


def native_manifest(home):
    p = paths(home)
    return {
        "name": HOST_NAME,
        "description": "Titan LCARS Calendar Bridge",
        "type": "stdio",
        "path": str(p["shim"]),
        "allowed_extensions": [EXTENSION_ID],
    }


def bridge_source():
    here = Path(__file__).resolve().parent
    for base in (here, here.parent):
        cand = base / "macos" / "calendar-bridge" / "TitanCalendarBridge.swift"
        if cand.is_file():
            return cand
    raise SystemExit("TitanCalendarBridge.swift not found (expected macos/calendar-bridge/).")


def _run(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def install(home, dry_run=False, skip_auth=False, uninstall=False):
    p = paths(home)
    if dry_run:
        print(f"{'Uninstall' if uninstall else 'Install'} plan for {home}:")
        print(f"  app:     {p['app']}")
        print(f"  agent:   {p['agent']}")
        print(f"  host:    {p['manifest']} -> {p['shim']}")
        print(f"  socket:  {p['socket']}")
        return 0
    if sys.platform != "darwin":
        print("Titan Calendar Bridge is macOS only. ICS feeds work on every OS.", file=sys.stderr)
        return 1
    if uninstall:
        subprocess.run(["launchctl", "bootout", f"gui/{subprocess.run(['id', '-u'], capture_output=True, text=True).stdout.strip()}",
                        str(p["agent"])], capture_output=True)
        for target in (p["agent"], p["manifest"], p["shim"], p["app"], p["socket"]):
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
            else:
                target.unlink(missing_ok=True)
        print("Titan Calendar Bridge removed.")
        return 0
    if shutil.which("swiftc") is None:
        print("swiftc not found — run: xcode-select --install", file=sys.stderr)
        return 1
    p["binary"].parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(bridge_source().parent, p["app"] / "Contents", dirs_exist_ok=True)
    _run(["swiftc", "-O", "-framework", "EventKit", "-framework", "Foundation",
          str(bridge_source()), "-o", str(p["binary"])])
    _run(["codesign", "--force", "--deep", "--sign", "-", str(p["app"])])
    p["shim"].write_text(f'#!/bin/sh\nexec "{p["binary"]}" --native-host "$@"\n')
    p["shim"].chmod(0o755)
    p["manifest"].parent.mkdir(parents=True, exist_ok=True)
    p["manifest"].write_text(json.dumps(native_manifest(home), indent=2) + "\n")
    p["agent"].parent.mkdir(parents=True, exist_ok=True)
    with p["agent"].open("wb") as f:
        plistlib.dump(launch_agent_plist(home), f)
    uid = subprocess.run(["id", "-u"], capture_output=True, text=True).stdout.strip()
    subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(p["agent"])], capture_output=True)
    _run(["launchctl", "bootstrap", f"gui/{uid}", str(p["agent"])])
    # launchd creates the socket asynchronously after bootstrap.
    for _ in range(50):
        if p["socket"].exists():
            break
        time.sleep(0.1)
    if not p["socket"].exists():
        print("Warning: launchd has not created the calendar socket yet.", file=sys.stderr)
    if not skip_auth:
        _run(["open", "-W", "-a", str(p["app"]), "--args", "--authorize"])
    print("Titan Calendar Bridge installed. Connect it from the Agenda popover.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-auth", action="store_true")
    parser.add_argument("--uninstall", action="store_true")
    parser.add_argument("--home", type=Path, default=Path.home())
    args = parser.parse_args(argv)
    return install(args.home, dry_run=args.dry_run, skip_auth=args.skip_auth, uninstall=args.uninstall)


if __name__ == "__main__":
    raise SystemExit(main())
