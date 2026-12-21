#!/usr/bin/env python3
"""Verify a release tag matches both extension manifests.

Usage:
    python3 tests/check_release_version.py --tag v0.4.0

On success prints the bare version (0.4.0). Exits non-zero and lists every
problem found otherwise.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG_RE = re.compile(r"^v(\d+\.\d+\.\d+)$")


def check(tag, root=ROOT):
    match = TAG_RE.fullmatch(tag)
    if not match:
        return None, [f"tag {tag!r} must look like vX.Y.Z (for example v0.4.0)"]
    version = match.group(1)
    problems = []
    for part in ("theme", "newtab"):
        manifest_path = Path(root) / part / "manifest.json"
        if not manifest_path.is_file():
            problems.append(f"missing {manifest_path}")
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        found = manifest.get("version")
        if found != version:
            problems.append(
                f"{part}/manifest.json version is {found!r}, tag {tag} expects {version!r}"
            )
        gecko = manifest.get("browser_specific_settings", {}).get("gecko", {})
        addon_id = gecko.get("id")
        if not addon_id:
            problems.append(f"{part}/manifest.json has no gecko add-on id")
        update_url = gecko.get("update_url")
        if not isinstance(update_url, str) or not update_url.startswith("https://"):
            problems.append(f"{part}/manifest.json must have an https:// gecko update_url")
    return version, problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True, help="release tag, e.g. v0.4.0")
    parser.add_argument("--root", type=Path, default=ROOT,
                        help="repository root (defaults to this checkout)")
    args = parser.parse_args(argv)
    try:
        version, problems = check(args.tag, args.root)
    except Exception as error:
        print(f"check_release_version: {error}", file=sys.stderr)
        return 1
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print(version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
