'use strict';

// Unit tests for newtab/helpers.js using Node's built-in test runner.
// Run: node --test tests/*.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const H = require('../newtab/helpers.js');

test('defaultShortcuts returns six fresh copies', () => {
  const first = H.defaultShortcuts();
  assert.equal(first.length, 6);
  assert.deepEqual(first.map(item => item.label),
    ['Mail', 'Calendar', 'Drive', 'Issues', 'Docs', 'Chat']);
  first[0].label = 'Changed';
  assert.equal(H.defaultShortcuts()[0].label, 'Mail');
});

test('resolveShortcuts falls back to defaults for missing or empty lists', () => {
  for (const value of [undefined, null, [], 'nope', {}]) {
    assert.deepEqual(H.resolveShortcuts(value), H.defaultShortcuts());
  }
});

test('resolveShortcuts keeps custom shortcuts and caps at six', () => {
  const seven = Array.from({ length: 7 }, (_, i) => ({
    label: `Link ${i}`,
    url: `https://example${i}.test`
  }));
  const resolved = H.resolveShortcuts(seven);
  assert.equal(resolved.length, 6);
  assert.deepEqual(resolved.map(item => item.label),
    ['Link 0', 'Link 1', 'Link 2', 'Link 3', 'Link 4', 'Link 5']);
  assert.equal(H.MAX_SHORTCUTS, 6);
});

test('webURL accepts explicit schemes and bare domains', () => {
  assert.equal(H.webURL('https://mail.google.com'), 'https://mail.google.com/');
  assert.equal(H.webURL('http://example.com/a'), 'http://example.com/a');
  assert.equal(H.webURL('example.com/path?x=1#top'), 'https://example.com/path?x=1#top');
  assert.equal(H.webURL('mail.google.com'), 'https://mail.google.com/');
  assert.equal(H.webURL('localhost:8080'), 'https://localhost:8080/');
  assert.equal(H.webURL('localhost'), 'https://localhost/');
  assert.equal(H.webURL('[::1]:8080/x'), 'https://[::1]:8080/x');
});

test('webURL rejects search terms and non-web schemes', () => {
  for (const value of ['hello world', 'how to build a dashboard', '', 'javascript:alert(1)',
    'ftp://example.com', 'file:///etc/passwd', 'https://']) {
    assert.equal(H.webURL(value), null, `expected ${JSON.stringify(value)} to be rejected`);
  }
});

test('wallpaperFileError checks image type and 25 MiB limit', () => {
  for (const type of ['image/jpeg', 'image/png', 'image/webp']) {
    assert.equal(H.wallpaperFileError(type, 1024), null);
    assert.equal(H.wallpaperFileError(type, H.MAX_WALLPAPER_BYTES), null);
  }
  assert.match(H.wallpaperFileError('image/gif', 1024), /JPG, PNG or WebP/);
  assert.match(H.wallpaperFileError('', 1024), /JPG, PNG or WebP/);
  assert.match(H.wallpaperFileError('image/jpeg', H.MAX_WALLPAPER_BYTES + 1), /under 25 MB/);
});

test('fitWallpaper never upscales and bounds the long edge to 3200', () => {
  assert.equal(H.MAX_WALLPAPER_EDGE, 3200);
  assert.deepEqual(H.fitWallpaper(1920, 1080), { width: 1920, height: 1080 });
  assert.deepEqual(H.fitWallpaper(3200, 1800), { width: 3200, height: 1800 });
  assert.deepEqual(H.fitWallpaper(6400, 3200), { width: 3200, height: 1600 });
  assert.deepEqual(H.fitWallpaper(2000, 8000), { width: 800, height: 3200 });
  assert.deepEqual(H.fitWallpaper(6000, 4000), { width: 3200, height: 2133 });
  assert.deepEqual(H.fitWallpaper(10000, 1), { width: 3200, height: 1 });
  assert.throws(() => H.fitWallpaper(0, 100), /positive/);
  assert.throws(() => H.fitWallpaper(100, -1), /positive/);
});

test('normalizeSetting clamps to range and falls back for bad values', () => {
  assert.equal(H.normalizeSetting('opacity', 42), 42);
  assert.equal(H.normalizeSetting('opacity', -5), 0);
  assert.equal(H.normalizeSetting('opacity', 999), 100);
  assert.equal(H.normalizeSetting('opacity', NaN), 70);
  assert.equal(H.normalizeSetting('opacity', 'bad'), 70);
  assert.equal(H.normalizeSetting('opacity', undefined), 70);
  assert.equal(H.normalizeSetting('blur', 17), 17);
  assert.equal(H.normalizeSetting('blur', -1), 0);
  assert.equal(H.normalizeSetting('blur', 80), 32);
  assert.equal(H.normalizeSetting('blur', Infinity), 6);
  assert.throws(() => H.normalizeSetting('photo', 1), /Unknown/);
});

test('wallpaperUnit returns percent for opacity and pixels for blur', () => {
  assert.equal(H.wallpaperUnit('opacity'), '%');
  assert.equal(H.wallpaperUnit('blur'), 'px');
  assert.throws(() => H.wallpaperUnit('photo'), /Unknown/);
});
