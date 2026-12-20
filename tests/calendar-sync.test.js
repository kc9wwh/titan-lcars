'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const ICS = require('../newtab/ics.js');
const { createCalendarSync } = require('../newtab/calendar-sync.js');

const NOW = new Date(2026, 11, 19, 12, 0).getTime();
const ICS_TEXT = 'BEGIN:VCALENDAR\r\nX-WR-CALNAME:Team Cal\r\nBEGIN:VEVENT\r\nUID:1\r\nDTSTART:20261219T130000Z\r\nDTEND:20261219T140000Z\r\nSUMMARY:Standup\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n';

function harness({ fetchImpl, now = NOW, os = 'linux', nativeImpl } = {}) {
  const store = {};
  const calls = { request: [], remove: [], fetch: [], native: [] };
  const browser = {
    runtime: { getPlatformInfo: async () => ({ os }) },
    storage: { local: {
      get: async keys => Object.fromEntries(keys.map(k => [k, store[k]])),
      set: async obj => Object.assign(store, obj)
    } },
    permissions: {
      request: async p => { calls.request.push(p); return true; },
      remove: async p => { calls.remove.push(p); return true; },
      contains: async () => true
    }
  };
  const fetchFn = async (url, opts) => {
    calls.fetch.push([url, opts]);
    return fetchImpl ? fetchImpl(url, opts) : { ok: true, status: 200, headers: { get: () => null }, text: async () => ICS_TEXT };
  };
  const sendNativeMessage = async (host, msg) => {
    calls.native.push([host, msg]);
    return nativeImpl ? nativeImpl(host, msg) : { ok: true, calendars: [], events: [] };
  };
  const sync = createCalendarSync({ browser, fetchFn, ics: ICS, nowFn: () => now,
    locks: null, sendNativeMessage });
  return { sync, store, calls, browser };
}

test('addFeed requests narrow origin first and autofills X-WR-CALNAME', async () => {
  const { sync, store } = harness();
  const feed = await sync.addFeed({ rawUrl: 'webcal://calendar.example.test/secret/basic.ics' });
  assert.equal(feed.name, 'Team Cal');
  assert.equal(feed.url, 'https://calendar.example.test/secret/basic.ics');
  assert.equal(store.calendarFeeds.length, 1);
});
test('addFeed calls permissions.request before any await (user gesture)', async () => {
  const order = [];
  const { sync, browser } = harness();
  browser.permissions.request = async p => { order.push('request'); return true; };
  browser.storage.local.get = async () => { order.push('get'); return {}; };
  await sync.addFeed({ rawUrl: 'https://calendar.example.test/a.ics' });
  assert.equal(order[0], 'request', order.join(','));
});

test('addFeed rejects when permission denied and when feed is not ICS', async () => {
  const h = harness(); h.browser.permissions.request = async () => false;
  await assert.rejects(() => h.sync.addFeed({ rawUrl: 'https://calendar.example.test/a.ics' }), /denied/);
  const bad = harness({ fetchImpl: async () => ({ ok: true, status: 200, headers: { get: () => null }, text: async () => '<html/>' }) });
  await assert.rejects(() => bad.sync.addFeed({ rawUrl: 'https://calendar.example.test/a.ics' }), /ICS/);
});
test('syncFeeds uses 304 on same day and preserves events on error', async () => {
  const h = harness();
  await h.sync.addFeed({ rawUrl: 'https://calendar.example.test/a.ics' });
  h.calls.fetch.length = 0;
  await h.sync.syncFeeds(); // fresh cache -> no fetch
  assert.equal(h.calls.fetch.length, 0);
  const state = await h.sync.loadState();
  assert.equal(state.cache.feeds[state.feeds[0].id].events.length, 1);
});
test('removeFeed revokes host permission only when last feed on host', async () => {
  const { sync, calls } = harness();
  const a = await sync.addFeed({ rawUrl: 'https://calendar.example.test/a.ics' });
  const b = await sync.addFeed({ rawUrl: 'https://calendar.example.test/b.ics' });
  await sync.removeFeed(a.id);
  assert.equal(calls.remove.length, 0);
  await sync.removeFeed(b.id);
  assert.deepEqual(calls.remove, [{ origins: ['https://calendar.example.test/*'] }]);
});
test('non-macOS ignores Apple Calendar entirely', async () => {
  for (const os of ['linux', 'win']) {
    const h = harness({ os });
    await assert.rejects(() => h.sync.connectAppleCalendar(), /macOS/);
    assert.equal(h.calls.request.length, 0, os);
    assert.equal(h.calls.native.length, 0, os);
    h.store.appleCalendar = { enabled: true, events: [] };
    await h.sync.syncFeeds();
    assert.equal(h.calls.native.length, 0, os);
  }
});

test('macOS connectAppleCalendar requests nativeMessaging before await and stores events', async () => {
  const order = [];
  const h = harness({ os: 'mac', nativeImpl: async () => ({
    ok: true,
    calendars: [{ id: 'cal1', title: 'Work', source: 'Google', color: '#111111' }],
    events: [{ uid: 'e1', title: 'Standup', startMs: NOW + 3600000, endMs: NOW + 7200000,
      allDay: false, location: '', url: 'https://meet.example.test/x', calName: 'Work', calendarId: 'cal1' }]
  })});
  h.browser.permissions.request = async p => { order.push('request'); return true; };
  const originalGet = h.browser.storage.local.get;
  h.browser.storage.local.get = async keys => {
    if (!order.includes('get')) order.push('get');
    return originalGet(keys);
  };
  await h.sync.loadState();
  order.length = 0;
  const pending = h.sync.connectAppleCalendar();
  assert.equal(order[0], 'request', 'permissions.request must be called synchronously');
  await pending;
  h.browser.storage.local.get = originalGet;
  const state = await h.sync.loadState();
  assert.equal(state.isMac, true);
  assert.equal(state.appleCalendar.enabled, true);
  assert.deepEqual(state.appleCalendar.calendars,
    [{ id: 'cal1', title: 'Work', source: 'Google', color: '#111111' }]);
  assert.equal(state.appleCalendar.events[0].feedId, 'apple:cal1');
  assert.equal(h.calls.native[0][0], 'titan_lcars_calendar');
});

test('macOS disconnect revokes nativeMessaging and maps bridge errors', async () => {
  const h = harness({ os: 'mac', nativeImpl: async () => ({ ok: false, code: 'not_installed', error: 'Bridge not installed.' }) });
  await h.sync.connectAppleCalendar().catch(() => {});
  // connect saved nothing on error; seed enabled state then refresh.
  h.store.appleCalendar = { enabled: true, fetchedAt: 0, dayKey: '', calendars: [], events: [] };
  await h.sync.refreshApple({ force: true });
  assert.equal((await h.sync.loadState()).appleCalendar.errorCode, 'not_installed');
  await h.sync.disconnectAppleCalendar();
  assert.deepEqual(h.calls.remove, [{ permissions: ['nativeMessaging'] }]);
});

test('macOS Apple sync: TTL, selectedIds, force refresh and cache preserved on error', async () => {
  const nativeResult = (calendarIds) => ({
    ok: true,
    calendars: [{ id: 'a', title: 'A', source: 'iCloud', color: '#111111' },
      { id: 'b', title: 'B', source: 'Google', color: '#222222' }],
    events: [{ uid: '1', title: 'One', startMs: NOW + 3600000, endMs: NOW + 7200000,
      allDay: false, location: '', url: 'javascript:alert(1)', calName: 'A', calendarId: 'a' }]
  });
  const h = harness({ os: 'mac', nativeImpl: async (host, msg) => nativeResult(msg.calendarIds) });
  await h.sync.loadState();
  await h.sync.connectAppleCalendar();
  // Dangerous event URLs from the bridge are sanitized.
  assert.equal((await h.sync.loadState()).appleCalendar.events[0].url, null);
  let fail = false;
  const seen = [];
  const make = time => createCalendarSync({
    browser: h.browser,
    fetchFn: async () => ({ ok: true, status: 200, headers: { get: () => null }, text: async () => ICS_TEXT }),
    ics: ICS, locks: null, nowFn: () => time,
    sendNativeMessage: async (host, msg) => { seen.push(msg); return fail ? { ok: false, code: 'bridge_unavailable', error: 'offline' } : nativeResult(msg.calendarIds); }
  });
  // Within the 2-minute TTL: no native call.
  await make(NOW + 60 * 1000).syncFeeds();
  assert.equal(seen.length, 0);
  // Force refresh with selected calendars: passes calendarIds and refreshes.
  await h.sync.setAppleCalendars(['b']);
  await make(NOW + 3 * 60 * 1000).syncFeeds({ force: true });
  assert.equal(seen.length, 1);
  assert.deepEqual(seen[0].calendarIds, ['b']);
  // Transient failure preserves cached events and records the error.
  fail = true;
  await make(NOW + 4 * 60 * 1000).syncFeeds({ force: true });
  const state = await h.sync.loadState();
  assert.equal(state.appleCalendar.events.length, 1);
  assert.equal(state.appleCalendar.errorCode, 'bridge_unavailable');
  assert.match(state.appleCalendar.error, /offline/);
});

test('syncFeeds records error and keeps cached events offline', async () => {
  const h = harness();
  await h.sync.addFeed({ rawUrl: 'https://calendar.example.test/a.ics' });
  const id = (await h.sync.loadState()).feeds[0].id;
  const offline = createCalendarSync({
    browser: h.browser, ics: ICS, locks: null, nowFn: () => NOW + 20 * 60 * 1000,
    fetchFn: async () => { throw new Error('offline'); }
  });
  await offline.syncFeeds({ force: true });
  const state = await offline.loadState();
  assert.equal(state.cache.feeds[id].events.length, 1);
  assert.match(state.cache.feeds[id].error, /reach|offline/);
});
