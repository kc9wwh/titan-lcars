/* Pure dashboard helpers shared by the page scripts and node:test. */
(function (root, factory) {
  'use strict';
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  } else {
    root.TitanHelpers = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const MAX_SHORTCUTS = 6;
  const MAX_WALLPAPER_EDGE = 3200;
  const MAX_WALLPAPER_BYTES = 25 * 1024 * 1024;
  const WALLPAPER_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
  const WALLPAPER_LIMITS = {
    opacity: { min: 0, max: 100, fallback: 70, unit: '%' },
    blur: { min: 0, max: 32, fallback: 6, unit: 'px' }
  };

  const DEFAULT_SHORTCUTS = [
    { label: 'Mail', url: 'https://mail.google.com' },
    { label: 'Calendar', url: 'https://calendar.google.com' },
    { label: 'Drive', url: 'https://drive.google.com' },
    { label: 'Issues', url: 'https://github.com/fleetdm/fleet/issues' },
    { label: 'Docs', url: 'https://docs.google.com' },
    { label: 'Chat', url: 'https://chat.google.com' }
  ];

  function defaultShortcuts() {
    return DEFAULT_SHORTCUTS.map(item => ({ label: item.label, url: item.url }));
  }

  // Stored shortcuts win when present; otherwise fall back to the defaults,
  // and the grid/settings never grow past six rows.
  function resolveShortcuts(list) {
    if (!Array.isArray(list) || list.length === 0) return defaultShortcuts();
    return list.slice(0, MAX_SHORTCUTS);
  }

  // Turn obvious addresses into a navigable URL; return null so callers can
  // fall back to search instead.
  function webURL(str) {
    const text = String(str || '');
    const explicit = /^https?:\/\//i.test(text);
    if (!explicit && !/^(?:localhost|\[[\da-f:]+\]|[\w-]+(?:\.[\w-]+)+)(?::\d+)?(?:[/?#]|$)/i.test(text)) return null;
    try {
      return new URL(explicit ? text : 'https://' + text).href;
    } catch {
      return null;
    }
  }

  function wallpaperFileError(type, size) {
    if (!WALLPAPER_TYPES.includes(type)) return 'Choose a JPG, PNG or WebP image.';
    if (size > MAX_WALLPAPER_BYTES) return 'Choose an image under 25 MB.';
    return null;
  }

  // Scale a bitmap down to fit maxEdge on its longer side; never upscale.
  function fitWallpaper(width, height, maxEdge = MAX_WALLPAPER_EDGE) {
    if (!(width > 0) || !(height > 0)) {
      throw new Error('Image dimensions must be positive.');
    }
    const scale = Math.min(1, maxEdge / Math.max(width, height));
    return {
      width: Math.max(1, Math.round(width * scale)),
      height: Math.max(1, Math.round(height * scale))
    };
  }

  function normalizeSetting(key, value) {
    const limit = WALLPAPER_LIMITS[key];
    if (!limit) throw new Error('Unknown wallpaper setting: ' + key);
    if (!Number.isFinite(value)) return limit.fallback;
    return Math.min(limit.max, Math.max(limit.min, value));
  }

  function wallpaperUnit(key) {
    const limit = WALLPAPER_LIMITS[key];
    if (!limit) throw new Error('Unknown wallpaper setting: ' + key);
    return limit.unit;
  }

  return {
    MAX_SHORTCUTS,
    MAX_WALLPAPER_EDGE,
    MAX_WALLPAPER_BYTES,
    WALLPAPER_TYPES,
    defaultShortcuts,
    resolveShortcuts,
    webURL,
    wallpaperFileError,
    fitWallpaper,
    normalizeSetting,
    wallpaperUnit
  };
});
