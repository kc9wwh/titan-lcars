"""Firefox release watcher logic for .github/workflows/watch.yml.

Compares Mozilla's release feed and the newest GeckoDriver release against
.github/firefox-pin.txt. Stdlib only; no packages to install on the runner.

Usage:
  python3 scripts/watch-firefox.py check
  python3 scripts/watch-firefox.py apply --major 163 [--geckodriver 0.38.0]
"""

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PIN = ROOT / ".github" / "firefox-pin.txt"
FEED_URL = "https://product-details.mozilla.org/1.0/firefox_versions.json"
DRIVER_URL = "https://api.github.com/repos/mozilla/geckodriver/releases/latest"
USER_AGENT = "titan-lcars-watch"


def major(version):
    match = re.match(r"^v?(\d+)", str(version).strip())
    if not match:
        raise ValueError(f"not a version: {version!r}")
    return int(match.group(1))


def driver_tuple(version):
    parts = re.findall(r"\d+", str(version).lstrip("v"))
    if not parts:
        raise ValueError(f"not a GeckoDriver version: {version!r}")
    numbers = [int(part) for part in parts]
    return tuple((numbers + [0, 0, 0])[:3])


def read_pin(path=DEFAULT_PIN):
    values = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep:
            raise ValueError(f"malformed pin line: {line!r}")
        values[key.strip()] = value.strip()
    for key in ("FIREFOX_MAJOR", "GECKODRIVER_VERSION", "ESR_NOVA_MIN"):
        if not values.get(key):
            raise ValueError(f"missing {key} in {path}")
    major(values["FIREFOX_MAJOR"])
    driver_tuple(values["GECKODRIVER_VERSION"])
    int(values["ESR_NOVA_MIN"])
    return values


def write_pin(path=DEFAULT_PIN, firefox_major=None, geckodriver=None):
    updates = {}
    if firefox_major is not None:
        major(firefox_major)
        updates["FIREFOX_MAJOR"] = str(firefox_major)
    if geckodriver is not None:
        driver_tuple(geckodriver)
        updates["GECKODRIVER_VERSION"] = str(geckodriver).lstrip("v")
    if not updates:
        raise ValueError("nothing to update")
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    seen = set()
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, sep, _ = stripped.partition("=")
        key = key.strip()
        if sep and key in updates:
            lines[index] = f"{key}={updates[key]}"
            seen.add(key)
    missing = sorted(set(updates) - seen)
    if missing:
        raise ValueError(f"missing keys in {path}: {', '.join(missing)}")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def decide(pin, feed, driver_release):
    pin_major = major(pin["FIREFOX_MAJOR"])
    latest_version = str(feed["LATEST_FIREFOX_VERSION"]).strip()
    latest_major = major(latest_version)
    bump = latest_major > pin_major

    pinned_driver = str(pin["GECKODRIVER_VERSION"]).lstrip("v")
    latest_driver = str(driver_release.get("tag_name") or "").lstrip("v")
    if not latest_driver:
        latest_driver = pinned_driver
    newer_driver = driver_tuple(latest_driver) > driver_tuple(pinned_driver)
    driver_bump = bump and newer_driver

    esr_nova_min = int(pin["ESR_NOVA_MIN"])
    esr = [
        (major(value), str(value).strip())
        for key in ("FIREFOX_ESR", "FIREFOX_ESR_NEXT")
        if (value := feed.get(key)) and re.match(r"^\d", str(value).strip())
    ]
    esr_major, esr_version = max(esr) if esr else (0, "")
    esr_nova = esr_major >= esr_nova_min

    return {
        "bump": "true" if bump else "false",
        "current_major": str(pin_major),
        "next_major": str(latest_major if bump else pin_major),
        "latest_version": latest_version,
        "geckodriver_current": pinned_driver,
        "geckodriver_next": latest_driver if driver_bump else pinned_driver,
        "geckodriver_bump": "true" if driver_bump else "false",
        "geckodriver_latest": latest_driver,
        "esr_nova": "true" if esr_nova else "false",
        "esr_version": esr_version,
        "esr_nova_min": str(esr_nova_min),
    }


def fetch_json(url):
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def append_line(path, text):
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(text + "\n")


def cmd_check(args):
    result = decide(read_pin(args.pin), fetch_json(FEED_URL), fetch_json(DRIVER_URL))
    if result["bump"] == "true":
        print(f"Firefox bump available: {result['current_major']} -> "
              f"{result['next_major']} (latest stable {result['latest_version']})")
        if result["geckodriver_bump"] == "true":
            print(f"GeckoDriver bump available: {result['geckodriver_current']} -> "
                  f"{result['geckodriver_next']}")
    else:
        print(f"Firefox {result['latest_version']} matches pin major "
              f"{result['current_major']}; no bump.")
    if result["esr_nova"] == "true":
        print(f"ESR {result['esr_version']} reaches Nova threshold "
              f"{result['esr_nova_min']}.")
    else:
        print(f"ESR {result['esr_version'] or 'unknown'} is below Nova threshold "
              f"{result['esr_nova_min']}.")

    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        for key, value in result.items():
            append_line(output, f"{key}={value}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        append_line(summary, "| Check | Result |")
        append_line(summary, "| --- | --- |")
        append_line(summary, f"| Latest stable vs pin | {result['latest_version']} vs "
                             f"{result['current_major']} |")
        append_line(summary, f"| Bump needed | {result['bump']} |")
        append_line(summary, f"| GeckoDriver | {result['geckodriver_current']} -> "
                             f"{result['geckodriver_next']} |")
        append_line(summary, f"| ESR Nova | {result['esr_version']} "
                             f"(>= {result['esr_nova_min']}: {result['esr_nova']}) |")
    return 0


def cmd_apply(args):
    write_pin(args.pin, firefox_major=args.major, geckodriver=args.geckodriver)
    values = read_pin(args.pin)
    print(f"FIREFOX_MAJOR={values['FIREFOX_MAJOR']}")
    print(f"GECKODRIVER_VERSION={values['GECKODRIVER_VERSION']}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--pin", type=Path, default=DEFAULT_PIN,
                        help="path to firefox-pin.txt")
    sub.add_parser("check", parents=[common], help="compare the feed to the pin")
    apply_parser = sub.add_parser("apply", parents=[common],
                                  help="rewrite the pin file")
    apply_parser.add_argument("--major", type=int, required=True)
    apply_parser.add_argument("--geckodriver", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            return cmd_check(args)
        return cmd_apply(args)
    except Exception as error:  # keep CI failures to a short line
        print(f"watch-firefox: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
