# Titan LCARS for Firefox

The optional, unsupported LCARS frame targets Firefox 162.0 on macOS and Linux (KDE/GNOME CSD and system title bars) with Nova and horizontal or vertical tabs (sidebar on the left). The color theme and dashboard work without the frame. Local builds produce unsigned packages; signed beta builds are unlisted.

[Comparisons and results](docs/comparison/README.md) · [Preview](docs/INSTALL.md) · [Maintenance](docs/FRAGILITY.md) · [TODO](TODO.md)

## Install

Two minutes, two parts. The add-ons work on their own; the frame is the optional top layer.

1. **Install the add-ons** — open each link in Firefox and choose **Add**:
   * [Titan LCARS](https://github.com/kc9wwh/titan-lcars/releases/latest/download/titan-lcars-theme.xpi) — the colour theme (AMO-signed).
   * [Titan LCARS New Tab](https://github.com/kc9wwh/titan-lcars/releases/latest/download/titan-lcars-newtab.xpi) — the dashboard (AMO-signed). Confirm the new-tab replacement if Firefox asks.

   Starting with `0.5.1`, both add-ons auto-update in Firefox from GitHub Releases (earlier installs need one manual install of `0.5.1` or newer).
2. **Add the frame** (same LCARS surround as the screenshots):
   * Easiest: quit Firefox, then in a terminal in this folder run `./scripts/install-frame.sh`. It lists your Firefox profiles by name and asks which one to install into (copying `profile/chrome/`, backing up any existing `chrome/` folder, and switching on the one preference the frame needs). Restart Firefox. Add `--profile "Personal"` to skip the prompt, or `--all` to install into every profile.
   * From a release download: get [titan-lcars-frame.zip](https://github.com/kc9wwh/titan-lcars/releases/latest/download/titan-lcars-frame.zip), unzip it, quit Firefox, and double-click `Install Titan Frame.command` (or run `./install-frame.sh` in the unzipped folder). If macOS blocks the double-click, right-click the file and choose **Open**.
   * By hand: quit Firefox. Type `about:supporting-information` in the address bar and click **Open Folder** beside **Profile Folder**. Create a folder named `chrome` inside it and copy everything from `profile/chrome/` into it (`userChrome.css`, the six `elbow`/`rail` SVGs, and the `fonts/` folder). Then open `about:config`, create the boolean preference `toolkit.legacyUserProfileCustomizations.stylesheets` and set it to `true`. Restart Firefox.

To uninstall the frame: quit Firefox, delete the profile's `chrome/` folder (or rename your `chrome.titan-backup-*` folder back to `chrome/`), and remove the two Titan lines the installer added to `user.js`. The add-ons uninstall normally from `about:addons`. Full details, including the developer preview, are in [docs/INSTALL.md](docs/INSTALL.md).

**Known limitation:** vertical tabs are supported with the sidebar on the **left** only. If you move the sidebar to the right (`sidebar.position_start` off), the frame deliberately steps aside and Firefox's native chrome shows through — a few Titan colours (nav buttons, URL field) still apply, but the elbows, rails and tab pills do not. On Linux, window controls stay in Firefox's toolbar flow (following the desktop's button layout); Windows title bars remain unsupported.

## Slim rail option

With vertical tabs turned on (sidebar on the left), the outer column automatically drops from 96 px to 32 px below 860 px wide. To use the slim frame at any window size, with either horizontal or vertical tabs, create a boolean preference in `about:config`:

`titan.slimRail` = `true`

The elbows narrow to a 20 px bar, and the page gains 64 px. All four coloured rail panels and their labels remain, compressed into the narrower column. It takes effect immediately, with no restart; set it to `false` to restore the full frame. The previous `titan.verticalSlimRail` preference still works for existing profiles.

## Glass and wallpaper

[Glass preview](docs/comparison/main-glass.png) · [Wallpaper settings](docs/comparison/wallpaper-settings.png)

Use **Wallpaper** at the top right of a new tab (the picture icon on narrow screens). Choose a JPG, PNG or WebP up to 25 MiB. Firefox saves a local JPEG copy, up to 3,200 px on the long side, not the file path. Opacity (0–100%) and blur (0–32 px) preview live. Open dashboards in the same profile update when you commit a change. **Restore Titan** removes the saved image and resets both sliders to 70% and 6 px. It leaves shortcuts alone.

This is a CSS glass effect, not desktop transparency. The image appears only inside the dashboard. A dark tint keeps labels legible even at full opacity. The frame has its own matching slate backdrop. The outer elbow fill extends to the edge so the OS controls the window radius.

## Build and test

* `bash scripts/package.sh` builds with the pinned `web-ext`: run `npm ci --ignore-scripts` once, then `export PATH="$PWD/node_modules/.bin:$PATH"`. Lint both extensions and build unsigned `dist/titan-lcars-{theme,newtab}.xpi` and matching ZIPs. The frame is not an extension. `dist/` is git-ignored; packages ship attached to GitHub Releases.
* `bash scripts/package-frame.sh` builds `dist/titan-lcars-frame.zip` with the `chrome/` tree, the installer and the double-clickable `Install Titan Frame.command`; no `web-ext` needed.
* `python3 -m unittest discover -s tests -v` tests the frame installer against fake profiles and the release-watcher logic; `node --test tests/*.test.js` (or `npm test`) tests the pure dashboard helpers in `newtab/helpers.js` — wallpaper sizing/clamping and shortcut URL/default rules — with Node's built-in runner and no extra npm packages; `python3 tests/check_artifacts.py` verifies the built packages. GitHub Actions runs this on every PR: `.github/workflows/ci.yml` (lint, static checks, secret scanning, tests, builds) and `.github/workflows/browser.yml` (one macOS Firefox smoke + capture job per PR against the pinned major in `.github/firefox-pin.txt`, which gates; latest stable runs only as a weekly advisory canary — macOS hosted runners are capacity constrained, so pushes to main do not re-run browser tests that already passed on the PR). A daily watcher (`.github/workflows/watch.yml`) compares Mozilla's release feed with that pin and, through the Titan LCARS Ops GitHub App (`TITAN_APP_CLIENT_ID` variable, `TITAN_APP_PRIVATE_KEY` secret), opens one draft PR per new Firefox major bumping the pin and GeckoDriver together; it also opens one issue when ESR reaches the Nova threshold. Nothing is auto-merged. Pushing a `vX.Y.Z` tag runs `.github/workflows/release.yml`: verifies both manifests match the tag, builds + smoke tests the pinned Firefox, signs both add-ons on AMO (unlisted, from the `release` environment's `AMO_JWT_ISSUER` / `AMO_JWT_SECRET` secrets), and publishes the GitHub Release with versioned XPIs, the frame ZIP, `SHA256SUMS.txt` and build provenance attestations — see [docs/RELEASE.md](docs/RELEASE.md).
* `bash scripts/capture.sh` runs headlessly in disposable profiles with the built XPIs. Requires Python 3, Pillow, recent Selenium with `install_web_extension` support, and GeckoDriver (the version in `.github/firefox-pin.txt`) on PATH or in `GECKODRIVER`. The local driver needs browser chrome access for geometry and screenshot tests. No desktop capture or personal profile.
* `./scripts/dev.sh` opens an **interactive** Titan Firefox preview. It refreshes the frame and temporarily loads both add-ons from source on every launch. The dedicated profile keeps wallpaper and shortcuts between runs. Requires Python 3; no Python packages, build, or manual add-on installation needed.
* `python3 scripts/check-dev.py` tests the launcher headlessly across two launches under a disposable home. It uses the same Selenium, Pillow, and GeckoDriver dependencies as the capture script.
* `python3 scripts/rail.py` requires FontTools only to regenerate the included artwork. The rail uses outlines from bundled OFL Antonio fonts so labels do not stretch or require system fonts.

## Dashboard permissions

* `search` submits queries to Firefox's default search engine in the current tab.
* `storage` saves the wallpaper, appearance settings and six editable shortcuts locally: Mail, Calendar, Drive, Issues, Docs and Chat. Edit them in extension Preferences.
* `downloads` counts entries returned by Firefox download history, not just active transfers.
* `management` counts enabled extensions, including this dashboard. Neither extension details nor downloads are stored.
* `nativeMessaging` is **optional** and requested only when you click **Connect Apple Calendar** on macOS. It talks to the local Titan Calendar Bridge (Calendar.app via EventKit); on other systems it is never requested. Remove the bridge with `./scripts/install-calendar-bridge.sh --uninstall`.

Counting tabs in the current window via `tabs.query` needs no `tabs` permission. The dashboard loads only local assets. Searches and link navigation happen on user action.

## Calendar (Agenda)

**Connect** beside Agenda (or Preferences → Calendar Integration) adds a read-only ICS/WebCal feed — up to five, fetched directly, cookies omitted, cached locally for 8 days. Adding a feed asks Firefox for that host only (`https://<host>/*`); removing the last feed on a host revokes it. Recurring events (RRULE/EXDATE/RDATE/`RECURRENCE-ID`), all-day events, and IANA/Windows time zones are expanded locally. With no feed linked, no network permission is granted and no request is made.

**Apple Calendar (macOS only):** the dashboard also offers a one-click **Connect Apple Calendar** option that reads macOS Calendar.app via EventKit — covering iCloud, Google/Workspace, Exchange, and CalDAV accounts locally without an ICS URL. On other operating systems this section stays hidden and the optional `nativeMessaging` permission is never requested; ICS feeds remain the cross-platform path. Install the small bridge with `./scripts/install-calendar-bridge.sh` (or double-click `Install Titan Calendar Bridge.command` from `titan-lcars-frame.zip`) — it compiles a tiny `LSUIElement` `.app`, registers a socket-activated LaunchAgent, and triggers the one-time Calendar permission prompt. Uninstall with `./scripts/install-calendar-bridge.sh --uninstall`. Nothing leaves the Mac.
