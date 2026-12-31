# Install Titan LCARS

Targets Firefox 162.0 on macOS and Linux with the Nova theme. The add-ons and the frame install separately: the add-ons are signed on AMO, the frame is a local `chrome/` folder.

## Quick install (recommended)

1. **Add-ons.** Open each link in Firefox and choose **Add**:
   * [Titan LCARS](https://github.com/kc9wwh/titan-lcars/releases/latest/download/titan-lcars-theme.xpi) — colour theme (AMO-signed).
   * [Titan LCARS New Tab](https://github.com/kc9wwh/titan-lcars/releases/latest/download/titan-lcars-newtab.xpi) — dashboard (AMO-signed). Confirm the new-tab replacement if Firefox asks.

   The theme and dashboard work without the frame. Starting with `0.5.1`, both add-ons auto-update in Firefox from GitHub Releases; earlier versions need one manual install.
2. **Frame.** Quit Firefox, then run `./scripts/install-frame.sh` from this folder. It lists the Firefox profiles on this Mac — friendly name, path, and whether the frame or Titan theme is already there — and asks which one to install into. It backs up any existing `chrome/` folder as `chrome.titan-backup-<timestamp>`, copies in `profile/chrome/`, and adds `toolkit.legacyUserProfileCustomizations.stylesheets = true` to that profile's `user.js`. Restart Firefox. From a release download instead, unzip `titan-lcars-frame.zip` and double-click `Install Titan Frame.command` (right-click → **Open** if macOS blocks it); it runs the same installer.
   * `./scripts/install-frame.sh --profile "Personal"` installs into one profile by name, without the prompt.
   * `./scripts/install-frame.sh /path/to/profile` targets a profile folder directly.
   * `./scripts/install-frame.sh --all` installs into every launched profile.
   * `./scripts/install-frame.sh --dry-run` previews without changing anything.
   * Automatic profile discovery targets macOS. On Linux (including Flatpak profiles), pass the profile folder directly (`./scripts/install-frame.sh /path/to/profile`) or follow the manual steps below.
3. **Optional:** add the boolean pref `titan.slimRail` in `about:config` for the narrower 32 px outer column with horizontal or vertical tabs (see the README).

**Sidebar side:** the frame supports the sidebar on the left only. With the sidebar moved to the right, the frame steps aside and Firefox's native chrome shows (some Titan colours still apply).

### Second profile

Firefox keeps extensions, the `chrome/` folder and the dashboard's wallpaper and shortcuts per profile, so a second profile needs its own copy of everything:

1. **Frame.** Run `./scripts/install-frame.sh` and pick the second profile from the list. The names are the ones Firefox shows in its profile picker ("Personal", "Work"), read from the profile store in `~/Library/Application Support/Firefox/Profile Groups/<store>.sqlite`; the paths come from `profiles.ini`.
2. **Add-ons.** Open the two AMO download links from a window running the second profile and choose **Add**. Extensions install into the profile that opened the link.
3. **Settings.** In the second profile's `about:config`, set `sidebar.verticalTabs` and `sidebar.position_start` to `true` for the vertical-tab frame, and optionally `titan.slimRail` (see the README).

### Manual frame install

Prefer clicking? Quit Firefox, then:

1. Type `about:supporting-information` in the address bar; click **Open Folder** beside **Profile Folder** (`about:profiles` → your default profile → **Open Folder** also works).
2. Create a folder named `chrome` in the profile folder and copy everything from `profile/chrome/` into it: `userChrome.css`, `elbow-top.svg`, `elbow-bottom.svg`, `elbow-top-narrow.svg`, `elbow-bottom-narrow.svg`, `rail.svg`, `rail-narrow.svg`, and the `fonts/` folder.
3. Open `about:config`, create the boolean preference `toolkit.legacyUserProfileCustomizations.stylesheets`, and set it to `true`.
4. Restart Firefox.

### Uninstall the frame

Quit Firefox. Delete the profile's `chrome/` folder (rename a `chrome.titan-backup-*` folder back to `chrome/` if you want your previous one), and remove the two Titan lines the installer added to `user.js`. Uninstall the add-ons from `about:addons` as usual.

## Preview without installing

From `titan-lcars-firefox/`, run `./scripts/dev.sh`. It needs Python 3 and Firefox. Both temporary add-ons load from source; no build or `about:debugging` steps. Click **Wallpaper** to set a local image, opacity and blur. Edit shortcuts in the new-tab extension's Preferences. Confirm the new-tab replacement if Firefox asks.

Quit only the Titan Firefox instance and rerun `./scripts/dev.sh` to pick up source changes. The launcher replaces its managed `chrome/` and `user.js`, but keeps your wallpaper and shortcuts. The preview uses `~/Library/Application Support/Titan LCARS Firefox/dev-profile`. It never uses your personal profile or imports data from older throwaway profiles.

## From source

* `bash scripts/package.sh` (needs `web-ext`) lints and builds the unsigned add-on packages in `dist/`.
* `bash scripts/package-frame.sh` builds `dist/titan-lcars-frame.zip`: the `chrome/` tree plus `Install Titan Frame.command`, `install-frame.sh` / `install-frame.py`, the optional macOS Apple Calendar bridge (`Install Titan Calendar Bridge.command`, `install-calendar-bridge.sh` / `install-calendar-bridge.py`, `macos/calendar-bridge/`) and this file. Unzip it anywhere and double-click `Install Titan Frame.command` (or run `./install-frame.sh`). The ZIP deliberately contains no `user.js`; the installer adds just the one preference line.
* **Apple Calendar (macOS, optional):** run `./scripts/install-calendar-bridge.sh` (or `Install Titan Calendar Bridge.command`) after the add-ons. It compiles `TitanCalendarBridge.app` locally with `swiftc`, writes the Firefox Native Messaging manifest and socket-activated LaunchAgent, and asks for Calendar access once. Then click **Connect Apple Calendar** beside Agenda. `--dry-run`, `--skip-auth`, and `--uninstall` are supported. On Windows/Linux the bridge is never used and ICS feeds cover all calendars.
* For color-only comparison without changing that profile, see the theme-only screenshots or use `bash scripts/capture.sh` after packaging.
