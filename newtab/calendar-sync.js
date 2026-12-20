/* Shared calendar sync: permissions, fetch, cache. UMD factory for node:test. */
(function (root, factory) {
  'use strict';
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.TitanCalendarSync = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const MAX_CALENDAR_FEEDS = 5;
  const NATIVE_HOST = 'titan_lcars_calendar';
  const APPLE_REFRESH_MS = 2 * 60 * 1000;
  const REFRESH_INTERVAL_MS = 15 * 60 * 1000;
  const FETCH_TIMEOUT_MS = 15000;
  const MAX_ICS_BYTES = 10 * 1024 * 1024;
  const CACHE_VERSION = 1;
  const DEFAULT_SETTINGS = { horizonDays: 7, maxEvents: 5, timeFormat: '24h', hideWhenUnlinked: false };

  function dayKey(ms) {
    const d = new Date(ms);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }
  function startOfDayMs(ms) {
    const d = new Date(ms);
    return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  }
  function normalizeSettings(s) {
    const out = { ...DEFAULT_SETTINGS };
    if (!s || typeof s !== 'object') return out;
    if ([1, 3, 7].includes(s.horizonDays)) out.horizonDays = s.horizonDays;
    if ([3, 5, 8].includes(s.maxEvents)) out.maxEvents = s.maxEvents;
    if (s.timeFormat === '12h' || s.timeFormat === '24h') out.timeFormat = s.timeFormat;
    if (typeof s.hideWhenUnlinked === 'boolean') out.hideWhenUnlinked = s.hideWhenUnlinked;
    return out;
  }
  function normalizeFeeds(list) {
    if (!Array.isArray(list)) return [];
    return list.slice(0, MAX_CALENDAR_FEEDS).filter(f => f && typeof f === 'object' && f.url)
      .map(f => ({ id: String(f.id || ''), name: String(f.name || ''),
        url: String(f.url), enabled: f.enabled !== false }));
  }
  function normalizeCache(c) {
    if (!c || typeof c !== 'object') return { version: CACHE_VERSION, updatedAt: 0, dayKey: '', feeds: {} };
    return { version: CACHE_VERSION, updatedAt: Number(c.updatedAt) || 0,
      dayKey: String(c.dayKey || ''), feeds: (c.feeds && typeof c.feeds === 'object') ? c.feeds : {} };
  }
  const DEFAULT_APPLE = { enabled: false, selectedIds: null, calendars: [],
    fetchedAt: 0, dayKey: '', error: null, errorCode: null, events: [] };
  function normalizeAppleCalendar(c) {
    if (!c || typeof c !== 'object') return { ...DEFAULT_APPLE };
    return {
      enabled: !!c.enabled,
      selectedIds: Array.isArray(c.selectedIds) ? c.selectedIds.map(String) : null,
      calendars: Array.isArray(c.calendars) ? c.calendars : [],
      fetchedAt: Number(c.fetchedAt) || 0,
      dayKey: String(c.dayKey || ''),
      error: c.error || null, errorCode: c.errorCode || null,
      events: Array.isArray(c.events) ? c.events : []
    };
  }
  function originPatternFor(url) {
    try { return `https://${new URL(url).hostname}/*`; } catch { return null; }
  }
  function newId() {
    if (globalThis.crypto && crypto.randomUUID) return crypto.randomUUID();
    return `feed-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  }

  function createCalendarSync(deps = {}) {
    const browser = deps.browser || globalThis.browser;
    const fetchFn = deps.fetchFn || globalThis.fetch;
    const locks = deps.locks || globalThis.navigator?.locks;
    const nowFn = deps.nowFn || (() => Date.now());
    const ics = deps.ics || globalThis.TitanICS;
    const platformInfo = deps.platformInfo || (() => browser.runtime.getPlatformInfo());
    const sendNativeMessage = deps.sendNativeMessage
      || ((host, msg) => browser.runtime.sendNativeMessage(host, msg));

    let knownFeeds = [];
    let macCached;
    async function isMacOS() {
      if (macCached !== undefined) return macCached;
      try { macCached = (await platformInfo())?.os === 'mac'; }
      catch { macCached = false; }
      return macCached;
    }
    async function loadState() {
      const stored = await browser.storage.local.get(
        ['calendarFeeds', 'calendarSettings', 'calendarCache', 'appleCalendar']);
      const feeds = normalizeFeeds(stored.calendarFeeds);
      knownFeeds = feeds;
      return {
        feeds,
        settings: normalizeSettings(stored.calendarSettings),
        cache: normalizeCache(stored.calendarCache),
        appleCalendar: normalizeAppleCalendar(stored.appleCalendar),
        isMac: await isMacOS()
      };
    }

    async function fetchFeed(feed, { force = false, cached = null, now = nowFn() } = {}) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
      const headers = {};
      const today = dayKey(now);
      if (!force && cached && cached.dayKey === today) {
        if (cached.etag) headers['If-None-Match'] = cached.etag;
        if (cached.lastModified) headers['If-Modified-Since'] = cached.lastModified;
      }
      let response;
      try {
        response = await fetchFn(feed.url, { credentials: 'omit', headers, signal: controller.signal });
      } catch (e) {
        throw new Error(e.name === 'AbortError' ? 'Calendar fetch timed out.' : 'Could not reach calendar.');
      } finally { clearTimeout(timer); }
      if (response.status === 304) return { notModified: true };
      if (!response.ok) throw new Error(`Calendar returned HTTP ${response.status}.`);
      const len = Number(response.headers?.get?.('content-length'));
      if (Number.isFinite(len) && len > MAX_ICS_BYTES) throw new Error('Calendar file is too large.');
      const text = await response.text();
      if (new TextEncoder().encode(text).length > MAX_ICS_BYTES) throw new Error('Calendar file is too large.');
      const parsed = ics.parseIcs(text, {
        windowStartMs: now - 86400000,
        windowEndMs: startOfDayMs(now) + 8 * 86400000
      });
      return {
        fetchedAt: now, etag: response.headers?.get?.('etag') || null,
        lastModified: response.headers?.get?.('last-modified') || null,
        calName: parsed.calName || '', error: null,
        events: parsed.events.map(e => ({ ...e, feedId: feed.id }))
      };
    }

    // --- Apple Calendar (macOS only) ---
    function normalizeAppleEvent(e) {
      if (!e || typeof e !== 'object' || !Number.isFinite(e.startMs) || !Number.isFinite(e.endMs)) return null;
      const url = ics.safeUrl ? ics.safeUrl(e.url) : null;
      return { uid: String(e.uid || ''), title: String(e.title || '(No title)'),
        startMs: e.startMs, endMs: e.endMs, allDay: !!e.allDay,
        location: String(e.location || ''), url, calName: String(e.calName || ''),
        calendarId: String(e.calendarId || ''), feedId: 'apple:' + String(e.calendarId || '') };
    }
    async function fetchApple(state) {
      const now = nowFn();
      const resp = await sendNativeMessage(NATIVE_HOST, {
        v: 1, cmd: 'events', startMs: now - 86400000,
        endMs: startOfDayMs(now) + 8 * 86400000,
        calendarIds: state.selectedIds ?? null
      });
      if (!resp || !resp.ok) {
        const err = new Error(resp?.error || 'Calendar bridge unavailable.');
        err.code = resp?.code || 'bridge_unavailable';
        throw err;
      }
      return {
        calendars: Array.isArray(resp.calendars) ? resp.calendars : state.calendars,
        events: (resp.events || []).map(normalizeAppleEvent).filter(Boolean).slice(0, 150)
      };
    }
    async function saveApple(patch) {
      const { appleCalendar } = await loadState();
      const next = { ...normalizeAppleCalendar(appleCalendar), ...patch };
      await browser.storage.local.set({ appleCalendar: next });
      return next;
    }
    async function refreshApple({ force = false, now = nowFn() } = {}) {
      const { appleCalendar } = await loadState();
      if (!appleCalendar.enabled || !(await isMacOS())) return appleCalendar;
      if (!force && appleCalendar.fetchedAt && now - appleCalendar.fetchedAt < APPLE_REFRESH_MS
          && appleCalendar.dayKey === dayKey(now)) return appleCalendar;
      try {
        const granted = await browser.permissions.contains({ permissions: ['nativeMessaging'] });
        if (!granted) {
          return saveApple({ error: 'Native messaging permission revoked.', errorCode: 'permission_denied' });
        }
        const { calendars, events } = await fetchApple(appleCalendar);
        return saveApple({ calendars, events, fetchedAt: now, dayKey: dayKey(now), error: null, errorCode: null });
      } catch (e) {
        return saveApple({ error: e.message || 'Apple Calendar sync failed.',
          errorCode: e.code || 'bridge_unavailable' });
      }
    }
    async function connectAppleCalendar() {
      if (macCached === false) throw new Error('Apple Calendar only works on macOS.');
      // Call permissions.request synchronously before any await when the
      // platform is already known (the UI only renders the button after
      // loadState() confirmed isMac), preserving Firefox's user gesture.
      let permPromise = macCached === true
        ? browser.permissions.request({ permissions: ['nativeMessaging'] })
        : null;
      if (!(await isMacOS())) throw new Error('Apple Calendar only works on macOS.');
      if (!permPromise) permPromise = browser.permissions.request({ permissions: ['nativeMessaging'] });
      if (!await permPromise) throw new Error('Calendar permission denied.');
      let fetched;
      try { fetched = await fetchApple(normalizeAppleCalendar(null)); }
      catch (e) {
        if (e.code === 'permission_denied') {
          throw new Error('Calendar access not granted — re-run Install Titan Calendar Bridge and click Allow.');
        }
        throw e;
      }
      const { events, calendars } = fetched;
      return saveApple({ enabled: true, selectedIds: null, calendars, events,
        fetchedAt: nowFn(), dayKey: dayKey(nowFn()), error: null, errorCode: null });
    }
    async function disconnectAppleCalendar() {
      await browser.storage.local.set({ appleCalendar: { ...DEFAULT_APPLE } });
      try { await browser.permissions.remove({ permissions: ['nativeMessaging'] }); } catch { /* ignore */ }
    }
    async function setAppleCalendars(selectedIds) {
      return saveApple({ selectedIds: Array.isArray(selectedIds) ? selectedIds.map(String) : null });
    }

    async function doSync({ force = false, feedIds = null, now = nowFn() } = {}) {
      const { feeds, cache, appleCalendar } = await loadState();
      const targets = feeds.filter(f => f.enabled && (!feedIds || feedIds.includes(f.id)));
      const appleOn = appleCalendar.enabled && (await isMacOS());
      const wantApple = appleOn && !feedIds;
      if (!targets.length && !wantApple) return loadState();
      if (wantApple) await refreshApple({ force, now });
      if (!targets.length) return loadState();
      if (!force && !feedIds && cache.updatedAt && now - cache.updatedAt < REFRESH_INTERVAL_MS && cache.dayKey === dayKey(now)) {
        return loadState();
      }
      const nextCache = normalizeCache(cache);
      for (const feed of targets) {
        const cached = nextCache.feeds[feed.id] || null;
        try {
          const result = await fetchFeed(feed, { force, cached });
          if (result.notModified && cached) continue;
          nextCache.feeds[feed.id] = result;
        } catch (e) {
          nextCache.feeds[feed.id] = { ...(cached || { fetchedAt: 0, etag: null, lastModified: null, calName: '', events: [] }),
            error: e.message || 'Sync failed.' };
        }
      }
      nextCache.updatedAt = now;
      nextCache.dayKey = dayKey(now);
      await browser.storage.local.set({ calendarCache: nextCache });
      return loadState();
    }

    async function syncFeeds(opts = {}) {
      if (locks && typeof locks.request === 'function') {
        return locks.request('titan-calendar-sync', { ifAvailable: true }, async lock => {
          if (!lock) return loadState();
          return doSync(opts);
        });
      }
      return doSync(opts);
    }

    async function addFeed({ name = '', rawUrl } = {}) {
      const norm = ics.normalizeFeedUrl(rawUrl);
      // Call permissions.request synchronously, before the first await:
      // Firefox requires it inside the user input handler. Await the
      // promise only after loadState().
      const permPromise = browser.permissions.request({ origins: [norm.originPattern] });
      const { feeds } = await loadState();
      if (feeds.length >= MAX_CALENDAR_FEEDS) throw new Error('Maximum 5 calendars.');
      if (!await permPromise) throw new Error('Calendar permission denied.');
      const temp = { id: newId(), name: String(name || '').trim(), url: norm.url, enabled: true };
      let fetched;
      try { fetched = await fetchFeed(temp, { force: true }); }
      catch (e) { throw new Error(e.message || 'Could not load calendar.'); }
      if (fetched.notModified) throw new Error('Could not load calendar.');
      temp.name = temp.name || fetched.calName || norm.host;
      const { cache } = await loadState();
      const nextCache = normalizeCache(cache);
      nextCache.feeds[temp.id] = fetched;
      nextCache.updatedAt = nowFn(); nextCache.dayKey = dayKey(nowFn());
      await browser.storage.local.set({ calendarFeeds: [...feeds, temp], calendarCache: nextCache });
      return temp;
    }

    async function removeFeed(feedId) {
      const { feeds, cache } = await loadState();
      const target = feeds.find(f => f.id === feedId);
      const remaining = feeds.filter(f => f.id !== feedId);
      const nextCache = normalizeCache(cache);
      delete nextCache.feeds[feedId];
      await browser.storage.local.set({ calendarFeeds: remaining, calendarCache: nextCache });
      if (target) {
        const pattern = originPatternFor(target.url);
        if (pattern && !remaining.some(f => originPatternFor(f.url) === pattern)) {
          try { await browser.permissions.remove({ origins: [pattern] }); } catch { /* ignore */ }
        }
      }
      return remaining;
    }

    async function toggleFeed(feedId, enabled) {
      const { feeds } = await loadState();
      const next = feeds.map(f => f.id === feedId ? { ...f, enabled: !!enabled } : f);
      await browser.storage.local.set({ calendarFeeds: next });
      return next;
    }
    async function renameFeed(feedId, name) {
      const { feeds } = await loadState();
      const next = feeds.map(f => f.id === feedId ? { ...f, name: String(name || '').trim() } : f);
      await browser.storage.local.set({ calendarFeeds: next });
      return next;
    }
    async function saveSettings(patch) {
      const { settings } = await loadState();
      const next = normalizeSettings({ ...settings, ...patch });
      await browser.storage.local.set({ calendarSettings: next });
      return next;
    }
    async function reauthorizeFeed(feedId) {
      // Request from the last known feeds, synchronously, before any await.
      const known = knownFeeds.find(f => f.id === feedId);
      const permPromise = known
        ? browser.permissions.request({ origins: [originPatternFor(known.url)] }) : null;
      const { feeds } = await loadState();
      const feed = feeds.find(f => f.id === feedId);
      if (!feed) throw new Error('Calendar not found.');
      const granted = permPromise
        ? await permPromise
        : await browser.permissions.request({ origins: [originPatternFor(feed.url)] });
      if (!granted) throw new Error('Calendar permission denied.');
      return syncFeeds({ force: true, feedIds: [feedId] });
    }

    return { loadState, addFeed, removeFeed, toggleFeed, renameFeed, saveSettings,
      reauthorizeFeed, syncFeeds, fetchFeed, isMacOS, connectAppleCalendar,
      disconnectAppleCalendar, setAppleCalendars, refreshApple, normalizeAppleCalendar,
      normalizeSettings, normalizeFeeds, dayKey, startOfDayMs };
  }

  const instance = (typeof globalThis.browser === 'object' && globalThis.browser)
    ? createCalendarSync({}) : null;
  const api = { createCalendarSync, MAX_CALENDAR_FEEDS, NATIVE_HOST, APPLE_REFRESH_MS,
    REFRESH_INTERVAL_MS, FETCH_TIMEOUT_MS, MAX_ICS_BYTES, CACHE_VERSION, DEFAULT_SETTINGS,
    dayKey, startOfDayMs };
  if (instance) Object.assign(api, instance);
  return api;
});
