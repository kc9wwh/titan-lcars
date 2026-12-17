# Titan LCARS — Firefox 162 / Nova

Left: supplied mock. Right: headless macOS Firefox with both local XPIs installed temporarily. Older `raw` and `v2` files predate the current runner and are not verification evidence.

## Glass revision

[Settings](wallpaper-settings.png) · [Compact frame](frame-narrow-glass.png) · [Menu button active](menu-glass.png)

| View | Original mock vs. glass | Glass only |
| --- | --- | --- |
| Frame | [Compare](main-glass-comparison.png) | [Firefox](main-glass.png) |
| Theme only | [Compare](theme-only-glass-comparison.png) | [Firefox](theme-only-glass.png) |
| Wide | [Compare](newtab-wide-glass-comparison.png) | [Firefox](newtab-wide-glass.png) |
| Narrow | [Compare](newtab-narrow-glass-comparison.png) | [Firefox](newtab-narrow-glass.png) |

The slate frame fills the previously exposed corners. The rounded dashboard adds its own local wallpaper and glass controls. Headless tests check the elbow fill, not the final macOS window mask. The black-frame captures below are preserved for comparison.

## Vertical tabs

The same frame wraps Firefox's native vertical-tab launcher on the left. Switching `sidebar.verticalTabs` restyles live, with no restart.

[Expanded](vertical-expanded-glass.png) · [Collapsed](vertical-collapsed-glass.png) · [Hover](vertical-hover-glass.png) · [History panel](vertical-history-glass.png) · [Narrow, 640 × 720](vertical-narrow-glass.png) · [Vertical slim rail, 1040 × 820](vertical-slim-glass.png) · [Horizontal slim rail, 1040 × 820](horizontal-slim-glass.png)

In vertical mode the tab row is gone, so the nav bar moves up to y = 32 and the page starts at y = 76. The launcher is ink with a 6 px LCARS edge bar (peach 56, core, blue 90, steel 28) painted on the launcher itself. Tabs are 28 px pills with a 2 px gap; pinned tabs are steel chips in Firefox's own grid (a single pinned tab fills the row); the new-tab button is a core pill, and a 28 px chip with a page-side cap when collapsed. The sidebar toggle turns peach while the launcher is expanded. Tab-group labels keep the user's colour and use Antonio when expanded. Below 860 px in vertical mode the outer column becomes 32 px with curved 20 px elbows (`elbow-{top,bottom}-narrow.svg`), all four coloured rail panels and labels remain in a narrow 20px rail, the nav bar and bookmarks keep an 80 px inset for the window buttons, and at 800 px or less the decorative URL label drops out as in horizontal mode. The same slim column is available at any width in either orientation through the `titan.slimRail` boolean pref (`about:config`); it applies live with no restart, and the page gains 64 px. The legacy `titan.verticalSlimRail` pref remains a fallback. With the sidebar on the right the frame deliberately steps aside entirely (native Firefox chrome, no elbows or pills); only the left sidebar is supported.

### Not checked

These need a real macOS window:

* Dragging tabs to reorder, dragging to pin, and dragging a tab out of the window, in both launcher states.
* The macOS window buttons and dragging the window by the nav bar.
* Expand and collapse with animations enabled.
* Right-click → **Turn off vertical tabs**, and back.
* The sidebar's customize panel.
* Native macOS fullscreen.
* A tab strip long enough to overflow, where Firefox's scrollbar could overlap the edge bar.
* The drag-to-pin promo card, which covers the top of the edge bar while shown.


## Original black revision

| View | Side by side | Render only |
| --- | --- | --- |
| Frame, 1040 × 820 | [Compare](main-comparison.png) | [Firefox](main-v3.png) |
| Theme only, 1040 × 820 | [Compare](theme-only-comparison.png) | [Firefox](theme-only-v3.png) |
| Wide dashboard, 920 × 668 | [Compare](newtab-wide-comparison.png) | [Firefox](newtab-wide-v3.png) |
| Narrow dashboard, 560 × 720 | [Compare](newtab-narrow-comparison.png) | [Firefox](newtab-narrow-v3.png) |

[Compact frame](frame-narrow-v3.png) · [App menu button active](menu-v3.png) (popup surface is separate).

## Differences and checks

* The mock invents titles, counts and a five-item menu. The native menu measured 327 px rather than 232 px to preserve shortcuts and localized items. Its open state and Antonio styling were checked in the DOM.
* macOS traffic lights do not render headlessly. Sidebar, account, identity and page actions remain. The robot and diagnostic tint are WebDriver indicators. Nova owns the suggestions panel; the decorative URL label drops out on narrow windows and while suggestions are open.
* The four rail panels are decorative. The native sidebar controls remain separate. Panels disappear below 485 px window height. Smaller windows compress status segments.
* A normal new tab used the extension and focused the URL input. A private window used `about:privatebrowsing` with URL focus. Later WebDriver tab switches can change focus.
* With bookmarks and sidebar closed the content starts at (96, 112) and measures 920 × 668. Bookmarks shifted the top to 145 and back. History reduced width to 576 and restored it to 920. Tests included 560, 859, 860, 920, 1280 and 2560 px widths, headless fullscreen entry/exit and light/dark preferences. A native test confirmation had no root artwork or Titan variable on `chrome://global/content/commonDialog.xhtml`.
* Not checked: actual quit sheet, traffic lights, macOS window dragging, tab drag-reordering, OS appearance changes and native fullscreen animation.
