#!/usr/bin/env python3
"""Generate Firefox self-hosted updates.json for the signed release XPIs.

Usage:
    python3 scripts/generate-updates-json.py --version 0.5.1 [--repo owner/repo] [--output path] ASSET_DIR
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile

DEFAULT_REPO = "kc9wwh/titan-lcars"
PARTS = ("theme", "newtab")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def generate(directory, version, repo=DEFAULT_REPO):
    directory = Path(directory)
    addons = {}
    for part in PARTS:
        filename = f"titan-lcars-{part}-{version}.xpi"
        xpi_path = directory / filename
        if not xpi_path.is_file() or xpi_path.stat().st_size == 0:
            raise ValueError(f"{filename} is missing or empty in {directory}")
        with ZipFile(xpi_path) as zf:
            if "manifest.json" not in zf.namelist():
                raise ValueError(f"{filename} has no root manifest.json")
            manifest = json.loads(zf.read("manifest.json"))
        found_version = manifest.get("version")
        if found_version != version:
            raise ValueError(
                f"{filename} manifest version is {found_version!r}, expected {version!r}"
            )
        addon_id = (
            manifest.get("browser_specific_settings", {})
            .get("gecko", {})
            .get("id")
        )
        if not addon_id or not isinstance(addon_id, str):
            raise ValueError(f"{filename} manifest has no gecko add-on id")
        addons[addon_id] = {
            "updates": [
                {
                    "version": version,
                    "update_link": f"https://github.com/{repo}/releases/download/v{version}/{filename}",
                    "update_hash": f"sha256:{sha256(xpi_path)}",
                }
            ]
        }
    return {"addons": addons}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="release version, e.g. 0.5.1")
    parser.add_argument(
        "--repo",
        default=DEFAULT_REPO,
        help=f"GitHub owner/repo (default: {DEFAULT_REPO})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="output path (defaults to ASSET_DIR/updates.json)",
    )
    parser.add_argument("directory", type=Path, help="directory containing signed XPIs")
    args = parser.parse_args(argv)
    try:
        data = generate(args.directory, args.version, repo=args.repo)
    except Exception as error:
        print(f"generate-updates-json: {error}", file=sys.stderr)
        return 1
    output_path = args.output if args.output is not None else args.directory / "updates.json"
    output_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
