#!/usr/bin/env python3
"""Install the Titan LCARS frame into one or more Firefox profiles.

With no arguments and a terminal, lists the Firefox profiles on this Mac and
asks which one (or which ones) to install into. Friendly names come from
Firefox's profile store (Profile Groups/<store>.sqlite); paths come from
profiles.ini.

Copies the chrome/ tree (userChrome.css, artwork, fonts) into the target
profile, backs up any existing chrome/ folder, and enables the legacy
stylesheet pref in the profile's user.js. Restart Firefox afterwards.

Usage:
  install-frame.py                       # ask which profile
  install-frame.py [profile-dir]         # install into a specific profile
  install-frame.py --profile NAME        # pick a profile by friendly name
  install-frame.py --all                 # every launched profile
  install-frame.py --dry-run             # preview without changing anything
"""
import configparser
import fcntl
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path

PREF = "toolkit.legacyUserProfileCustomizations.stylesheets"
MARKER = "// Titan LCARS frame installer"
THEME_ID = "titan-lcars-theme@roskos.me"


def app_dir():
    return Path.home() / "Library/Application Support/Firefox"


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


def resolve_profile(base, raw):
    """First existing candidate for a profiles.ini path, else the first."""
    candidates = _resolve(base, raw)
    for cand in candidates:
        if cand.is_dir():
            return cand
    return candidates[0]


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


def read_ini(base):
    """Profiles declared in profiles.ini, with their legacy names.

    Returns (entries, install_default). The Install section carries the
    profile Firefox itself uses; a legacy Default=1 can point at a stub
    folder that was never launched (no prefs.js).
    """
    ini = base / "profiles.ini"
    entries = {}
    install_default = None
    if not ini.is_file():
        return entries, install_default
    # Read explicitly: configparser.read() silently skips files it cannot
    # open, which would hide macOS's permission error and make Firefox look
    # like it has no profiles at all.
    try:
        text = ini.read_text(encoding="utf-8")
    except FileNotFoundError:
        return entries, install_default
    except UnicodeDecodeError:
        return entries, install_default
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(text)
    except configparser.Error:
        return entries, install_default
    for section in parser.sections():
        if section.startswith("Install"):
            raw = parser.get(section, "Default", fallback="")
            if raw:
                install_default = resolve_profile(base, raw)
            continue
        if not section.startswith("Profile"):
            continue
        raw = parser.get(section, "Path", fallback="")
        if not raw:
            continue
        path = resolve_profile(base, raw)
        entries[path] = {
            "name": parser.get(section, "Name", fallback=""),
            "legacy_default": parser.get(section, "Default", fallback="") == "1",
        }
    return entries, install_default


def _store_rows(db):
    """Read the Profiles table, snapshotting the db if Firefox holds it."""
    try:
        conn = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=1)
    except sqlite3.Error:
        conn = None
    if conn is not None:
        try:
            return conn.execute(
                "select path, name, avatar, themeId from Profiles"
            ).fetchall()
        except sqlite3.Error:
            pass
        finally:
            conn.close()
    # Fall back to a snapshot copy so a running Firefox cannot block us.
    with tempfile.TemporaryDirectory(prefix="titan-store-") as folder:
        copy = Path(folder) / db.name
        for suffix in ("", "-wal", "-shm"):
            side = Path(str(db) + suffix)
            if side.is_file():
                shutil.copy2(side, Path(str(copy) + suffix))
        try:
            conn = sqlite3.connect(copy)
        except sqlite3.Error:
            return []
        try:
            return conn.execute(
                "select path, name, avatar, themeId from Profiles"
            ).fetchall()
        except sqlite3.Error:
            return []
        finally:
            conn.close()


def read_store(base):
    """Friendly names, avatars and themes from Firefox's profile store.

    Firefox 140+ keeps the profile picker names in a SQLite store beside
    profiles.ini; older builds only have profiles.ini.
    """
    groups = base / "Profile Groups"
    entries = {}
    if not groups.is_dir():
        return entries
    try:
        databases = sorted(groups.glob("*.sqlite"))
    except PermissionError:
        return entries
    for db in databases:
        try:
            rows = _store_rows(db)
        except (OSError, sqlite3.Error):
            # Friendly names are optional; profiles.ini still has the paths.
            continue
        for path, name, avatar, theme in rows:
            resolved = resolve_profile(base, path)
            entries[resolved] = {
                "name": name or "",
                "avatar": avatar or "",
                "theme": theme or "",
            }
    return entries


def discover(base=None):
    """Every profile we can find: profiles.ini, the profile store, and disk."""
    base = base or app_dir()
    ini, install_default = read_ini(base)
    store = read_store(base)
    profiles = {}

    def slot(path):
        return profiles.setdefault(
            path,
            {
                "path": path,
                "name": "",
                "avatar": "",
                "theme": "",
                "legacy_default": False,
                "install_default": False,
            },
        )

    for path, info in ini.items():
        entry = slot(path)
        entry["name"] = info["name"]
        entry["legacy_default"] = info["legacy_default"]
    for path, info in store.items():
        entry = slot(path)
        entry["name"] = info["name"] or entry["name"]
        entry["avatar"] = info["avatar"]
        entry["theme"] = info["theme"]
    if install_default:
        slot(install_default)["install_default"] = True
    disk = base / "Profiles"
    denied = False
    try:
        children = sorted(disk.iterdir()) if disk.is_dir() else []
    except PermissionError:
        # macOS can protect Firefox's folder from the terminal. Discovery from
        # profiles.ini / the profile store does not require listing this folder.
        denied = True
        children = []
    for child in children:
        if child.is_dir() and not child.name.startswith("."):
            slot(child)
    if not profiles and base.is_dir():
        # An empty result when macOS is hiding the folder is a permission
        # problem, not an empty Firefox install. Tell the user how to fix it.
        try:
            next(base.iterdir(), None)
        except PermissionError:
            denied = True
        if denied:
            raise PermissionError(1, "Operation not permitted", str(base))
    for entry in profiles.values():
        if not entry["name"]:
            entry["name"] = entry["path"].name
        entry["launched"] = _launched(entry["path"])
        entry["in_use"] = firefox_running(entry["path"])
        try:
            entry["frame"] = (entry["path"] / "chrome").is_dir() or any(
                entry["path"].glob("chrome.titan-backup-*")
            )
        except PermissionError:
            entry["frame"] = False
    return sorted(profiles.values(), key=lambda e: e["name"].lower())


def short_path(path):
    home = str(Path.home())
    text = str(path)
    return "~" + text[len(home):] if text.startswith(home) else text


def describe(entry):
    flags = []
    if entry["install_default"]:
        flags.append("default")
    if entry["legacy_default"] and not entry["install_default"]:
        flags.append("default (legacy)")
    if entry["theme"] == THEME_ID:
        flags.append("Titan theme active")
    if entry["frame"]:
        flags.append("frame installed")
    if not entry["launched"]:
        flags.append("never launched")
    if entry["in_use"]:
        flags.append("Firefox is running here")
    return ", ".join(flags)


def match_profile(profiles, wanted):
    """Resolve a friendly name, a folder name, or a path to one profile."""
    target = Path(wanted).expanduser()
    if target.is_dir():
        for entry in profiles:
            if entry["path"] == target:
                return entry["path"]
        return target
    wanted_lower = wanted.lower()
    hits = [
        entry["path"]
        for entry in profiles
        if entry["name"].lower() == wanted_lower
        or entry["path"].name.lower() == wanted_lower
    ]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise SystemExit(
            f"No profile named {wanted!r}. Known profiles: "
            + ", ".join(entry["name"] for entry in profiles)
        )
    raise SystemExit(
        f"Profile name {wanted!r} is ambiguous: " + ", ".join(str(hit) for hit in hits)
    )


def choose(profiles):
    """Ask which profile(s) to install into. Returns a list of paths."""
    print("Firefox profiles on this Mac:\n")
    for index, entry in enumerate(profiles, 1):
        flags = describe(entry)
        print(f"  {index}) {entry['name']}")
        print(f"     {short_path(entry['path'])}")
        if flags:
            print(f"     {flags}")
    print()
    default = next(
        (entry for entry in profiles if entry["install_default"]),
        next((entry for entry in profiles if entry["legacy_default"]), None),
    )
    while True:
        prompt = "Install the frame into which profile? "
        if default:
            prompt += f"[{default['name']}] "
        prompt += "(number, 'a' for all, 'q' to quit): "
        try:
            raw = input(prompt).strip()
        except EOFError:
            print()
            return []
        if not raw:
            if default:
                return [default["path"]]
            continue
        if raw.lower() in ("q", "quit", "n", "no"):
            return []
        if raw.lower() in ("a", "all"):
            return [entry["path"] for entry in profiles if entry["launched"]]
        picked = []
        for token in raw.replace(",", " ").split():
            if token.isdigit() and 1 <= int(token) <= len(profiles):
                path = profiles[int(token) - 1]["path"]
                if path not in picked:
                    picked.append(path)
            else:
                path = match_profile(profiles, token)
                if path not in picked:
                    picked.append(path)
        if picked:
            return picked
        print("  No match. Try a number from the list.")


def default_profile(profiles=None):
    """The profile Firefox itself uses, preferring the Install section."""
    if profiles is None:
        profiles = discover()
    for entry in profiles:
        if entry["install_default"] and entry["launched"]:
            return entry["path"]
    for entry in profiles:
        if entry["legacy_default"] and entry["launched"]:
            return entry["path"]
    for entry in profiles:
        if entry["launched"]:
            return entry["path"]
    hint = ""
    stub = next((entry for entry in profiles if not entry["launched"]), None)
    if stub:
        hint = f" Pointed at a stub that Firefox has never launched: {stub['path']}."
    raise SystemExit(
        "No launched default Firefox profile found." + hint + "\n"
        "Pass the profile folder explicitly (about:supporting-information > Profile Folder):\n"
        "  install-frame.py /path/to/profile"
    )


def install(profile, source, dry_run):
    """Install the frame into one profile. Returns True on success."""
    if not profile.is_dir() or not (profile / "prefs.js").is_file():
        print(f"Skip {short_path(profile)}: not a Firefox profile folder (no prefs.js).")
        return False
    running = firefox_running(profile)
    if running and not dry_run:
        print(f"Skip {short_path(profile)}: Firefox appears to be running with this profile.")
        print("Quit Firefox first, then run the installer again.")
        return False
    if running:
        print(f"Note {short_path(profile)} appears running; a real install waits until it quits.")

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

    print(f"Profile: {short_path(profile)}")
    print(f"Chrome:  {source} -> {dest}")
    if backup:
        print(f"Backup:  existing chrome/ moves to {backup.name}")
    print(f"user.js: {'append Titan pref' if add_pref else 'pref already present, untouched'}")
    if dry_run:
        print("Dry run: nothing changed.")
        return True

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
    return True


def parse_args(argv):
    """Parse --dry-run, --all, --profile NAME, a profile path, or --help."""
    options = {"dry_run": False, "all": False, "name": None, "path": None, "help": False}
    rest = []
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--dry-run":
            options["dry_run"] = True
        elif arg == "--all":
            options["all"] = True
        elif arg in ("-h", "--help"):
            options["help"] = True
        elif arg == "--profile":
            index += 1
            if index >= len(argv):
                raise SystemExit("install-frame: --profile needs a name or path")
            options["name"] = argv[index]
        else:
            rest.append(arg)
        index += 1
    if len(rest) > 1:
        raise SystemExit(
            "install-frame: too many arguments\n" + __doc__.strip()
        )
    if rest:
        options["path"] = rest[0]
    return options


def main(argv):
    options = parse_args(argv)
    if options["help"]:
        print(__doc__.strip())
        return 0

    if options["path"]:
        # An explicit profile does not need access to the parent Profiles folder.
        targets = [Path(options["path"]).expanduser()]
    else:
        profiles = discover()
        if not profiles:
            raise SystemExit(
                f"No Firefox profiles found under {short_path(app_dir())}.\n"
                "If Firefox has profiles there, allow your terminal under "
                "System Settings > Privacy & Security > Full Disk Access, then "
                "reopen the terminal and try again.\n"
                "Or pass the profile folder explicitly: install-frame.py /path/to/profile"
            )
        if options["name"]:
            targets = [match_profile(profiles, options["name"])]
        elif options["all"]:
            targets = [entry["path"] for entry in profiles if entry["launched"]]
            if not targets:
                raise SystemExit("No launched Firefox profile found.")
        elif sys.stdin.isatty():
            targets = choose(profiles)
            if not targets:
                print("Nothing installed.")
                return 0
        else:
            targets = [default_profile(profiles)]

    source = chrome_source()
    failed = 0
    for target in targets:
        print()
        if not install(target, source, options["dry_run"]):
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except PermissionError as error:
        sys.exit(
            f"install-frame: {error}\n"
            "macOS blocked access to Firefox's files. Allow your terminal under "
            "System Settings > Privacy & Security > Full Disk Access, then "
            "reopen the terminal and try again."
        )
    except (OSError, RuntimeError) as error:
        sys.exit(f"install-frame: {error}")
