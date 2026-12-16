# Install Titan LCARS

Targets Firefox 162.0 on macOS with the Nova theme. The add-ons and the frame install separately: the add-ons are signed on AMO, the frame is a local `chrome/` folder.

## Quick install (recommended)

1. **Add-ons.** Open each link in Firefox and choose **Add**:
   * [Titan LCARS 0.2.0](https://addons.mozilla.org/firefox/downloads/file/5404855/3cbc6bbe145d46309846-0.2.0.xpi) — colour theme.
   * [Titan LCARS New Tab 0.3.0](https://addons.mozilla.org/firefox/downloads/file/5404850/b66d9234021b48bab485-0.3.0.xpi) — dashboard. Confirm the new-tab replacement if Firefox asks.

   The theme and dashboard work without the frame.
2. **Frame.** Quit Firefox, then run `./scripts/install-frame.sh` from this folder. It finds your default profile, backs up any existing `chrome/` folder as `chrome.titan-backup-<timestamp>`, copies in `profile/chrome/`, and adds `toolkit.legacyUserProfileCustomizations.stylesheets = true` to the profile's `user.js`. Restart Firefox. Pass a profile path to target a non-default profile: `./scripts/install-frame.sh /path/to/profile`. Add `--dry-run` to preview without changing anything. From a release download instead, unzip `titan-lcars-frame.zip` and double-click `Install Titan Frame.command` (right-click → **Open** if macOS blocks it); it runs the same installer.
3. **Optional:** with vertical tabs on, add the boolean pref `titan.verticalSlimRail` in `about:config` for the narrower 32 px outer column (see the README).

**Sidebar side:** the frame supports the sidebar on the left only. With the sidebar moved to the right, the frame steps aside and Firefox's native chrome shows (some Titan colours still apply).

### Manual frame install

Prefer clicking? Quit Firefox, then:

1. Type `about:supporting-information` in the address bar; click **Open Folder** beside **Profile Folder** (`about:profiles` → your default profile → **Open Folder** also works).
2. Create a folder named `chrome` in the profile folder and copy everything from `profile/chrome/` into it: `userChrome.css`, `elbow-top.svg`, `elbow-bottom.svg`, `elbow-top-narrow.svg`, `elbow-bottom-narrow.svg`, `rail.svg`, and the `fonts/` folder.
3. Open `about:config`, create the boolean preference `toolkit.legacyUserProfileCustomizations.stylesheets`, and set it to `true`.
4. Restart Firefox.

### Uninstall the frame

Quit Firefox. Delete the profile's `chrome/` folder (rename a `chrome.titan-backup-*` folder back to `chrome/` if you want your previous one), and remove the two Titan lines the installer added to `user.js`. Uninstall the add-ons from `about:addons` as usual.

## Preview without installing

From `titan-lcars-firefox/`, run `./scripts/dev.sh`. It needs Python 3 and Firefox. Both temporary add-ons load from source; no build or `about:debugging` steps. Click **Wallpaper** to set a local image, opacity and blur. Edit shortcuts in the new-tab extension's Preferences. Confirm the new-tab replacement if Firefox asks.

Quit only the Titan Firefox instance and rerun `./scripts/dev.sh` to pick up source changes. The launcher replaces its managed `chrome/` and `user.js`, but keeps your wallpaper and shortcuts. The preview uses `~/Library/Application Support/Titan LCARS Firefox/dev-profile`. It never uses your personal profile or imports data from older throwaway profiles.

## From source

* `bash scripts/package.sh` (needs `web-ext`) lints and builds the unsigned add-on packages in `dist/`.
* `bash scripts/package-frame.sh` builds `dist/titan-lcars-frame.zip`: the `chrome/` tree plus `Install Titan Frame.command`, `install-frame.sh` / `install-frame.py` and this file. Unzip it anywhere and double-click `Install Titan Frame.command` (or run `./install-frame.sh`). The ZIP deliberately contains no `user.js`; the installer adds just the one preference line.
* For color-only comparison without changing that profile, see the theme-only screenshots or use `bash scripts/capture.sh` after packaging.
