#!/usr/bin/env python3
"""Install the Titan LCARS frame into a Firefox profile.

Copies the chrome/ tree (userChrome.css, artwork, fonts) into the target
profile, backs up any existing chrome/ folder, and enables the legacy
stylesheet pref in the profile's user.js. Restart Firefox afterwards.
Usage: install-frame.py [--dry-run] [profile-dir]
With no profile-dir, the default profile from profiles.ini is used (macOS).
"""
import configparser
import fcntl
import shutil
import sys
from datetime import datetime
from pathlib import Path

PREF = "toolkit.legacyUserProfileCustomizations.stylesheets"
MARKER = "// Titan LCARS frame installer"


def chrome_source():
    here = Path(__file__).resolve().parent
    for base in (here, here.parent):
        for cand in (base / "profile" / "chrome", base / "chrome"):
            if (cand / "userChrome.css").is_file():
                return cand
    raise SystemExit(
        "Titan chrome files not found (expected profile/chrome/userChrome.css)."
    )


def _resolve(app_dir, raw):
    path = Path(raw)
    if path.is_absolute():
        return [path]
    return [app_dir / path, app_dir / "Profiles" / path.name]


def _launched(path):
    return path.is_dir() and (path / "prefs.js").is_file()


def firefox_running(profile):
    # Firefox leaves an empty .parentlock behind after quitting; only an
    # actually-held flock means the profile is in use.
    lock = profile / ".parentlock"
    if not lock.is_file():
        return False
    try:
        with lock.open("r+b") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        return False
    return False


def default_profile():
    app_dir = Path.home() / "Library/Application Support/Firefox"
    candidates = []
    ini = app_dir / "profiles.ini"
    if ini.is_file():
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(ini, encoding="utf-8")
        # Modern profiles.ini (v2): the install's own section carries the
        # Default path Firefox actually uses. Legacy Profile Default=1 can
        # point at a stub folder that was never launched (no prefs.js).
        for section in parser.sections():
            if section.startswith("Install"):
                raw = parser.get(section, "Default", fallback="")
                if raw:
                    candidates.extend(_resolve(app_dir, raw))
        for section in parser.sections():
            if section.startswith("Profile") and parser.get(section, "Default", fallback="") == "1":
                raw = parser.get(section, "Path", fallback="")
                if raw:
                    candidates.extend(_resolve(app_dir, raw))
    for cand in candidates:
        if _launched(cand):
            return cand
    profiles = app_dir / "Profiles"
    found = sorted(profiles.glob("*.default*")) if profiles.is_dir() else []
    for cand in found:
        if _launched(cand) and cand not in candidates:
            return cand
    hint = f" Pointed at a stub that Firefox has never launched: {candidates[0]}." if candidates else ""
    raise SystemExit(
        "No launched default Firefox profile found." + hint + "\n"
        "Pass the profile folder explicitly (about:supporting-information > Profile Folder):\n"
        "  install-frame.py /path/to/profile"
    )


def main(argv):
    dry_run = "--dry-run" in argv
    args = [a for a in argv if a != "--dry-run"]
    if len(args) > 1 or (args and args[0] in ("-h", "--help")):
        print(__doc__.strip())
        return 2 if len(args) > 1 else 0
    profile = Path(args[0]).expanduser() if args else default_profile()
    if not profile.is_dir() or not (profile / "prefs.js").is_file():
        raise SystemExit(f"Not a Firefox profile folder (no prefs.js): {profile}")
    running = firefox_running(profile)
    if running and not dry_run:
        raise SystemExit("Firefox appears to be running with this profile. Quit Firefox first.")
    if running:
        print("Note: Firefox appears running; a real install waits until it quits.")

    source = chrome_source()
    dest = profile / "chrome"
    backup = None
    if dest.exists() or dest.is_symlink():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = profile / f"chrome.titan-backup-{stamp}"
        # A reinstall within the same second must not collide with the
        # backup just made; suffix until the name is free.
        counter = 1
        while backup.exists() or backup.is_symlink():
            counter += 1
            backup = profile / f"chrome.titan-backup-{stamp}-{counter}"
    user_js = profile / "user.js"
    pref_line = f'user_pref("{PREF}", true);'
    existing = user_js.read_text(encoding="utf-8") if user_js.is_file() else ""
    add_pref = pref_line.split(",")[0] not in existing

    print(f"Profile: {profile}")
    print(f"Chrome:  {source} -> {dest}")
    if backup:
        print(f"Backup:  existing chrome/ moves to {backup.name}")
    print(f"user.js: {'append Titan pref' if add_pref else 'pref already present, untouched'}")
    if dry_run:
        print("Dry run: nothing changed.")
        return 0

    if backup:
        dest.rename(backup)
    shutil.copytree(source, dest, ignore=shutil.ignore_patterns(".DS_Store"))
    if add_pref:
        prefix = "" if not existing or existing.endswith("\n") else "\n"
        with user_js.open("a", encoding="utf-8") as handle:
            handle.write(f"{prefix}{MARKER}\n{pref_line}\n")
    print("Installed. Restart Firefox to see the frame.")
    print("Uninstall: quit Firefox, delete the profile's chrome/ folder (restore its")
    print("chrome.titan-backup-* if you want the old one), and remove the two Titan")
    print("lines from user.js.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (OSError, RuntimeError) as error:
        sys.exit(f"install-frame: {error}")
