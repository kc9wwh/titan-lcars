# Titan LCARS TODO

Current baseline: provisionally signed, unlisted theme and dashboard. The optional LCARS frame uses `userChrome.css`; it currently supports horizontal or vertical tabs on macOS with Firefox 162 Nova.

## Next builds

* [x] **Vertical tabs:** Build a vertical LCARS frame around Firefox’s native tab sidebar. Keep the existing horizontal layout intact. Check expanded and collapsed modes, pinned tabs, tab drag/reorder, sidebar controls, and narrow windows. Switch between orientations without restarting.
* [x] **Slim rail option:** Let horizontal- and vertical-tab users reclaim the 64 px outer column at any window width. Opt in with the `titan.slimRail` boolean pref in `about:config`; applies live and retains the four coloured, labelled rail panels. The legacy `titan.verticalSlimRail` pref remains supported.
* [x] **Split View tabs:** Style Firefox's `tab-split-view-wrapper`: multiselected tabs turn peach immediately, active pairs paint both panes peach, inactive pairs keep two steel pills joined by a core divider, and panes stay 28 px pills in horizontal, vertical expanded/collapsed, and grouped layouts.
* [ ] **Right-hand sidebar:** Mirror the frame when the vertical-tab launcher is placed on the right. Today that layout deliberately falls back to Firefox’s native chrome.
* [ ] **Shortcut editor:** Put **Edit** beside **Shortcuts**. Add, remove, and reorder links beyond the six defaults. Preserve existing links on upgrade and update open dashboards when you save.
* [x] **Agenda:** Read-only, opt-in ICS/WebCal sync (up to 5 feeds) with an inline popover and Preferences section; dashboard stays local when unlinked. Google/Apple/Outlook/Fastmail via their secret ICS address. Optional macOS Apple Calendar bridge (EventKit via socket-activated LaunchAgent, gated to macOS at runtime) reads Calendar.app accounts locally.

## Before inviting testers

* [x] **Package the frame separately:** `scripts/package-frame.sh` builds `dist/titan-lcars-frame.zip` with `chrome/`, its assets, `install-frame.sh` (backups, installer, rollback in the README/INSTALL), and no `user.js`. Still to document how to set Titan as the startup homepage without changing the new-tab setting.
* [ ] **Test a signed upgrade:** Use a clean, normal Firefox test profile. Check first-run prompts, restart, upgrade with the same add-on IDs, wallpaper and shortcut preservation, and disable/uninstall. Keep automated tests headless and off the personal profile. Manually check the address bar, window controls, fullscreen, and both tab layouts on macOS.

## Before a public listing

* [ ] **Review permissions, defaults, and artwork:** Decide whether the Downloads and Add-ons counters merit their permissions. Swap out work-specific default links, verify redistribution rights for artwork and branding, and document which Firefox versions and platforms we tested.
