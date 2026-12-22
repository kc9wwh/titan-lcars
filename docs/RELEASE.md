# Releasing Titan LCARS

Releases are tag-driven and published by `.github/workflows/release.yml` when a `vX.Y.Z` tag is pushed. Both add-ons share one version number; the first combined release is `v0.4.0`.

## One-time setup: AMO signing secrets

The AMO API credentials live in the GitHub `release` environment so only the signing job can read them.

1. Sign in at [addons.mozilla.org](https://addons.mozilla.org/) and open Developer Hub → **API Keys** (`https://addons.mozilla.org/developers/addon/api/key/`).
2. Generate a new key pair (or reuse the existing listing owner key) and copy the **JWT issuer** and **JWT secret**.
3. In the GitHub repository: **Settings → Environments → New environment**, name it `release`, and add two environment secrets:
   * `AMO_JWT_ISSUER` — the JWT issuer.
   * `AMO_JWT_SECRET` — the JWT secret.

Listed AMO submission stays manual; this workflow only signs unlisted builds (`web-ext sign --channel unlisted`). Add-on IDs never change, so AMO treats each release as an upgrade of the existing listing.

## Cutting a release

1. Bump `version` in both `theme/manifest.json` and `newtab/manifest.json` — and `CFBundleShortVersionString` in `macos/calendar-bridge/Info.plist` — to the same `X.Y.Z` in a PR and let CI pass. The release workflow refuses a tag that does not match both manifests. Both manifests also include `browser_specific_settings.gecko.update_url` for unlisted self-hosted updates; strip `update_url` if ever moving to AMO's listed channel.
2. Tag the merged commit and push the tag:
   ```sh
   git tag v0.4.0
   git push origin v0.4.0
   ```
3. Watch the **Release** workflow:
   * **Verify and build** (`ubuntu-latest`): verifies the tag against both manifests, builds the add-on packages and `dist/titan-lcars-frame.zip` (with `Install Titan Frame.command`), and runs artifact checks and the unit tests.
   * **Smoke test (pinned Firefox)** (macOS, `macos-15-intel` by default via the `MACOS_RUNNER` repository variable): the release workflow's only macOS job — calendar bridge compile plus the pinned-Firefox smoke test. Kept separate and short because macOS hosted runners are capacity constrained; `.github/workflows/macos-retry.yml` automatically re-runs jobs that never acquired a runner (a few attempts at most).
   * **Sign add-ons on AMO (unlisted)** (`ubuntu-latest`, environment `release`): runs `web-ext sign` for the theme and newtab from the tag, renames the signed XPIs to release asset names, and uploads them. Fails with a clear error if the AMO secrets are missing.
   * **Publish GitHub Release** (`ubuntu-latest`): downloads the frame ZIP and signed XPIs, writes `SHA256SUMS.txt`, checks every staged asset with `tests/check_release_assets.py`, creates GitHub build provenance attestations, and publishes the GitHub Release.

If a step fails, fix the cause and re-run the failed job(s) from the Actions run (for example add the AMO secrets, or bump the manifests and re-tag after deleting the bad tag). No partial release is published because publishing only runs after signing and build both succeed. Note that AMO rejects a second upload of the same version, so if signing already succeeded, re-run only the failed **Publish GitHub Release** job rather than the whole workflow.

## Release assets

Stable download URLs (`<version>` is the current release version, for example `0.4.0`):

* `https://github.com/kc9wwh/titan-lcars/releases/latest/download/titan-lcars-frame.zip`
* `https://github.com/kc9wwh/titan-lcars/releases/latest/download/titan-lcars-theme.xpi`
* `https://github.com/kc9wwh/titan-lcars/releases/latest/download/titan-lcars-newtab.xpi`
* `https://github.com/kc9wwh/titan-lcars/releases/latest/download/titan-lcars-theme-<version>.xpi`
* `https://github.com/kc9wwh/titan-lcars/releases/latest/download/titan-lcars-newtab-<version>.xpi`
* `https://github.com/kc9wwh/titan-lcars/releases/latest/download/updates.json`
* `SHA256SUMS.txt`

Verify a download:

```sh
shasum -a 256 -c SHA256SUMS.txt
gh attestation verify titan-lcars-frame.zip --repo kc9wwh/titan-lcars
```

## Local checks before tagging

```sh
python3 tests/check_release_version.py --tag v0.4.0
export PATH="$PWD/node_modules/.bin:$PATH"
bash scripts/package.sh && bash scripts/package-frame.sh
python3 tests/check_artifacts.py
```

To exercise the asset checker without AMO, stage copies of the built XPIs under the signed names and add a checksum file:

```sh
mkdir -p /tmp/titan-release-check
cp dist/titan-lcars-frame.zip /tmp/titan-release-check/
cp dist/titan-lcars-theme.xpi /tmp/titan-release-check/titan-lcars-theme.xpi
cp dist/titan-lcars-newtab.xpi /tmp/titan-release-check/titan-lcars-newtab.xpi
cp dist/titan-lcars-theme.xpi /tmp/titan-release-check/titan-lcars-theme-0.5.2.xpi
cp dist/titan-lcars-newtab.xpi /tmp/titan-release-check/titan-lcars-newtab-0.5.2.xpi
python3 scripts/generate-updates-json.py --version 0.5.2 /tmp/titan-release-check
(cd /tmp/titan-release-check && shasum -a 256 titan-lcars-frame.zip titan-lcars-theme.xpi titan-lcars-newtab.xpi titan-lcars-theme-0.5.2.xpi titan-lcars-newtab-0.5.2.xpi updates.json > SHA256SUMS.txt)
python3 tests/check_release_assets.py --version 0.5.2 /tmp/titan-release-check
```
