/* Pure ICS (RFC 5545) parsing, recurrence expansion and agenda selection.
   Shared by the page scripts and node:test. No DOM, no fetch, no browser APIs
   beyond Intl. */
(function (root, factory) {
  'use strict';
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.TitanICS = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const MAX_CACHED_EVENTS_PER_FEED = 150;
  const MAX_RRULE_PERIODS = 20000;

  const WINDOWS_TZ = {
    'Central Standard Time': 'America/Chicago',
    'Eastern Standard Time': 'America/New_York',
    'Mountain Standard Time': 'America/Denver',
    'Pacific Standard Time': 'America/Los_Angeles',
    'Alaskan Standard Time': 'America/Anchorage',
    'Hawaiian Standard Time': 'Pacific/Honolulu',
    'Atlantic Standard Time': 'America/Halifax',
    'UTC': 'UTC', 'GMT Standard Time': 'UTC', 'Greenwich Standard Time': 'UTC',
    'W. Europe Standard Time': 'Europe/Berlin',
    'Central European Standard Time': 'Europe/Warsaw',
    'Central European Standard Time (Customized)': 'Europe/Warsaw',
    'E. Europe Standard Time': 'Europe/Bucharest',
    'UK Standard Time': 'Europe/London',
    'Eastern Standard Time (Customized)': 'America/New_York',
    'Pacific Standard Time (Customized)': 'America/Los_Angeles',
    'GMT+1': 'Etc/GMT-1', 'GMT+2': 'Etc/GMT-2', 'GMT-1': 'Etc/GMT+1',
    'GMT-2': 'Etc/GMT+2', 'GMT-3': 'Etc/GMT+3', 'GMT-4': 'Etc/GMT+4',
    'GMT-5': 'Etc/GMT+5', 'GMT-6': 'Etc/GMT+6', 'GMT-7': 'Etc/GMT+7',
    'GMT-8': 'Etc/GMT+8', 'GMT-9': 'Etc/GMT+9', 'GMT-10': 'Etc/GMT+10',
    'GMT-11': 'Etc/GMT+11', 'GMT-12': 'Etc/GMT+12',
    'GMT+11': 'Etc/GMT-11', 'GMT+12': 'Etc/GMT-12', 'GMT+13': 'Etc/GMT-13',
    'GMT+14': 'Etc/GMT-14', 'GMT+10': 'Etc/GMT-10', 'GMT+9': 'Etc/GMT-9',
    'GMT+8': 'Etc/GMT-8', 'GMT+7': 'Etc/GMT-7', 'GMT+6': 'Etc/GMT-6',
    'GMT+5': 'Etc/GMT-5', 'GMT+4': 'Etc/GMT-4', 'GMT+3': 'Etc/GMT-3'
  };

  function normalizeFeedUrl(raw) {
    let text = String(raw || '').trim();
    if (!text) throw new Error('Enter a calendar address.');
    if (/^webcal:\/\//i.test(text)) text = 'https://' + text.slice('webcal://'.length);
    else if (/^webcals:\/\//i.test(text)) text = 'https://' + text.slice('webcals://'.length);
    let url;
    try { url = new URL(text); } catch { throw new Error('Enter a valid calendar address.'); }
    if (url.protocol !== 'https:') throw new Error('Calendar address must use HTTPS.');
    if (!url.hostname) throw new Error('Calendar address must have a host.');
    return { url: url.href, host: url.hostname, originPattern: `https://${url.hostname}/*` };
  }

  function maskFeedUrl(rawUrl) {
    try {
      const u = new URL(String(rawUrl || ''));
      const host = u.hostname || '';
      const parts = u.pathname.split('/').filter(Boolean);
      const tail = parts.length ? parts[parts.length - 1] : '';
      const safeTail = tail && /\.(ics|ifb)$/i.test(tail) ? tail : '…';
      return host ? `${host}/${safeTail}` : 'calendar';
    } catch { return 'calendar'; }
  }

  function unescapeText(s) {
    return String(s || '').replace(/\\([\\nN,;])/g, (_, c) =>
      c === 'n' || c === 'N' ? '\n' : c);
  }

  function parseContentLine(line) {
    let inQuote = false, colon = -1;
    for (let i = 0; i < line.length; i++) {
      const ch = line[i];
      if (ch === '"') inQuote = !inQuote;
      else if (ch === ':' && !inQuote) { colon = i; break; }
    }
    if (colon < 0) return null;
    const left = line.slice(0, colon), value = line.slice(colon + 1);
    const tokens = []; let cur = '', q = false;
    for (const ch of left) {
      if (ch === '"') { q = !q; cur += ch; }
      else if (ch === ';' && !q) { tokens.push(cur); cur = ''; }
      else cur += ch;
    }
    tokens.push(cur);
    const name = (tokens[0] || '').trim().toUpperCase();
    const params = {};
    for (const tok of tokens.slice(1)) {
      const eq = tok.indexOf('=');
      if (eq < 0) continue;
      const k = tok.slice(0, eq).trim().toUpperCase();
      let v = tok.slice(eq + 1).trim();
      if (v.length >= 2 && v.startsWith('"') && v.endsWith('"')) v = v.slice(1, -1);
      params[k] = v;
    }
    return { name, params, value };
  }

  function parseDateTimeValue(raw, params) {
    const v = String(raw || '').trim();
    const isDate = params.VALUE === 'DATE' || /^\d{8}$/.test(v);
    const m = /^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})(?:\.\d+)?(Z)?)?$/.exec(v);
    if (!m) return null;
    const d = { year: +m[1], month: +m[2], day: +m[3], hour: +(m[4] || 0),
      minute: +(m[5] || 0), second: +(m[6] || 0), isDate, isUTC: !!m[7],
      tzid: params.TZID || null };
    if (d.month < 1 || d.month > 12 || d.day < 1 || d.day > 31) return null;
    return d;
  }

  function tzidResolve(tzid) {
    if (!tzid) return null;
    let t = String(tzid).trim();
    if (t.startsWith('/')) t = t.slice(1);
    // Strip vendor prefixes like mozilla.org/...
    const slash = t.indexOf('/');
    if (slash >= 0 && !t.includes('.') === false) { /* keep */ }
    if (/^[^/]+\.org\//.test(t)) t = t.slice(t.indexOf('/') + 1);
    if (WINDOWS_TZ[t]) return WINDOWS_TZ[t];
    if (WINDOWS_TZ[t.replace(/_/g, ' ')]) return WINDOWS_TZ[t.replace(/_/g, ' ')];
    try { new Intl.DateTimeFormat('en-US', { timeZone: t }); return t; } catch { return null; }
  }

  function tzOffsetMs(ms, tz) {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: tz, hour12: false, year: 'numeric', month: '2-digit',
      day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit'
    }).formatToParts(new Date(ms));
    const p = {};
    for (const part of parts) if (part.type !== 'literal') p[part.type] = part.value;
    let hour = +p.hour; if (hour === 24) hour = 0;
    const wallAsUtc = Date.UTC(+p.year, +p.month - 1, +p.day, hour, +p.minute, +p.second);
    return wallAsUtc - Math.floor(ms / 1000) * 1000;
  }

  function wallToMs(d, opts) {
    // opts: { tzid, fixedOffsetMin, floatingTz }
    if (d.isUTC) return Date.UTC(d.year, d.month - 1, d.day, d.hour, d.minute, d.second);
    let tz = null, fixed = null;
    if (d.tzid) {
      tz = tzidResolve(d.tzid);
      if (!tz && opts.vtimezones && opts.vtimezones[d.tzid] !== undefined) fixed = opts.vtimezones[d.tzid];
      if (!tz && opts.vtimezones) {
        for (const k of Object.keys(opts.vtimezones)) if (tzidResolve(k) === tzidResolve(d.tzid)) fixed = opts.vtimezones[k];
      }
    }
    if (fixed !== null && fixed !== undefined) {
      return Date.UTC(d.year, d.month - 1, d.day, d.hour, d.minute, d.second) - fixed * 60000;
    }
    if (!tz && opts.floatingTz) tz = tzidResolve(opts.floatingTz);
    const wall = Date.UTC(d.year, d.month - 1, d.day, d.hour, d.minute, d.second);
    if (!tz) return new Date(d.year, d.month - 1, d.day, d.hour, d.minute, d.second).getTime();
    let guess = wall;
    for (let i = 0; i < 3; i++) {
      const next = wall - tzOffsetMs(guess, tz);
      if (next === guess) break;
      guess = next;
    }
    return guess;
  }

  function parseDuration(raw) {
    const m = /^([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$/.exec(String(raw || '').trim());
    if (!m || (!m[2] && !m[3] && !m[4] && !m[5] && !m[6])) return null;
    const sign = m[1] === '-' ? -1 : 1;
    return sign * (((+m[2] || 0) * 7 + (+m[3] || 0)) * 86400000 +
      (+m[4] || 0) * 3600000 + (+m[5] || 0) * 60000 + (+m[6] || 0) * 1000);
  }

  function parseOffset(raw) {
    const m = /^([+-])(\d{2})(\d{2})(\d{2})?$/.exec(String(raw || '').trim());
    if (!m) return null;
    const sign = m[1] === '-' ? -1 : 1;
    return sign * ((+m[2]) * 60 + (+m[3]) + (+(m[4] || 0)) / 60);
  }

  const WEEKDAYS = { MO: 1, TU: 2, WE: 3, TH: 4, FR: 5, SA: 6, SU: 0 };

  function parseRRule(raw) {
    const out = {};
    for (const part of String(raw || '').split(';')) {
      const eq = part.indexOf('=');
      if (eq < 0) continue;
      const k = part.slice(0, eq).trim().toUpperCase(), v = part.slice(eq + 1).trim();
      if (k === 'FREQ') out.freq = v.toUpperCase();
      else if (k === 'INTERVAL') { const n = parseInt(v, 10); if (Number.isFinite(n) && n > 0) out.interval = n; }
      else if (k === 'COUNT') { const n = parseInt(v, 10); if (Number.isFinite(n) && n > 0) out.count = n; }
      else if (k === 'UNTIL') out.untilRaw = v;
      else if (k === 'BYDAY') out.byday = v.split(',').map(s => {
        const m = /^([+-]?\d+)?(MO|TU|WE|TH|FR|SA|SU)$/.exec(s.trim().toUpperCase());
        return m ? { ordinal: m[1] ? parseInt(m[1], 10) : null, weekday: WEEKDAYS[m[2]] } : null;
      }).filter(Boolean);
      else if (k === 'BYMONTHDAY') out.bymonthday = v.split(',').map(s => parseInt(s, 10)).filter(Number.isFinite);
      else if (k === 'BYMONTH') out.bymonth = v.split(',').map(s => parseInt(s, 10)).filter(Number.isFinite);
      else if (k === 'WKST') out.wkst = WEEKDAYS[v.toUpperCase()] ?? 1;
      else if (k === 'BYHOUR') out.byhour = v.split(',').map(s => parseInt(s, 10)).filter(Number.isFinite);
    }
    out.interval = out.interval || 1;
    out.wkst = out.wkst ?? 1;
    return out;
  }

  function daysInMonth(y, m) { return new Date(Date.UTC(y, m, 0)).getUTCDate(); }

  function expandRRule(master, rule, opts, windowEndMs) {
    const start = master.dtstart;
    const hours = rule.byhour && rule.byhour.length ? rule.byhour : [start.hour];
    const until = rule.untilRaw ? parseDateTimeValue(rule.untilRaw, {}) : null;
    const untilMs = until ? wallToMs(until, opts) : null;
    const untilWall = until ? Date.UTC(until.year, until.month - 1, until.day, until.hour, until.minute, until.second) : null;
    const candidates = [];
    let produced = 0;

    function accept(wall) {
      if (rule.count && produced >= rule.count) return false;
      if (until && until.isDate) {
        if (wall.year > until.year || (wall.year === until.year && wall.month > until.month) ||
            (wall.year === until.year && wall.month === until.month && wall.day > until.day)) return false;
      } else if (untilMs !== null) {
        // Compare in wall space for floating, real ms for UTC/TZID.
        if (until.isUTC || until.tzid) {
          const ms = wallToMs(wall, opts);
          if (ms > untilMs) return false;
        } else if (Date.UTC(wall.year, wall.month - 1, wall.day, wall.hour, wall.minute, wall.second) > untilWall) return false;
      }
      const wallMs = Date.UTC(wall.year, wall.month - 1, wall.day, wall.hour, wall.minute, wall.second);
      if (wallMs > windowEndMs + 172800000) return false; // +2 days DST margin
      candidates.push(wall);
      produced++;
      return !(rule.count && produced >= rule.count);
    }

    function mkWall(y, m, d, hour) {
      return { year: y, month: m, day: d, hour, minute: start.minute, second: start.second,
        isDate: start.isDate, isUTC: false, tzid: start.tzid };
    }

    // Period iteration starting at dtstart's period; chronological order.
    if (rule.freq === 'DAILY') {
      const base = Date.UTC(start.year, start.month - 1, start.day);
      for (let i = 0; i < MAX_RRULE_PERIODS; i++) {
        const dateMs = base + i * rule.interval * 86400000;
        const dt = new Date(dateMs);
        for (const h of hours) if (!accept(mkWall(dt.getUTCFullYear(), dt.getUTCMonth() + 1, dt.getUTCDate(), h))) return candidates;
      }
    } else if (rule.freq === 'WEEKLY') {
      // Week start (WKST) on or before dtstart.
      const startDow = new Date(Date.UTC(start.year, start.month - 1, start.day)).getUTCDay();
      const offsetToWkst = ((startDow - rule.wkst) % 7 + 7) % 7;
      const weekStart = Date.UTC(start.year, start.month - 1, start.day) - offsetToWkst * 86400000;
      const wanted = rule.byday && rule.byday.length
        ? rule.byday.map(b => b.weekday) : [startDow];
      const ordered = [...new Set(wanted)].sort((a, b) =>
        ((a - rule.wkst + 7) % 7) - ((b - rule.wkst + 7) % 7));
      for (let w = 0; w < MAX_RRULE_PERIODS; w++) {
        const ws = weekStart + w * rule.interval * 7 * 86400000;
        for (const dow of ordered) {
          const dayMs = ws + ((dow - rule.wkst + 7) % 7) * 86400000;
          const dt = new Date(dayMs);
          if (rule.bymonth && !rule.bymonth.includes(dt.getUTCMonth() + 1)) continue;
          if (rule.bymonthday && !rule.bymonthday.includes(dt.getUTCDate())) continue;
          for (const h of hours) if (!accept(mkWall(dt.getUTCFullYear(), dt.getUTCMonth() + 1, dt.getUTCDate(), h))) return candidates;
        }
      }
    } else if (rule.freq === 'MONTHLY' || rule.freq === 'YEARLY') {
      const months = rule.freq === 'YEARLY'
        ? (rule.bymonth && rule.bymonth.length ? [...rule.bymonth].sort((a, b) => a - b) : null)
        : null;
      const startPeriod = rule.freq === 'YEARLY' ? start.year : start.year * 12 + (start.month - 1);
      const periodCount = rule.freq === 'YEARLY' ? 1 : 1; // months per step handled below
      for (let step = 0; step < MAX_RRULE_PERIODS; step++) {
        const y = rule.freq === 'YEARLY' ? start.year + step * rule.interval : null;
        const monthList = rule.freq === 'YEARLY'
          ? (months || [start.month]) : [null];
        let done = false;
        for (const m of monthList) {
          const year = rule.freq === 'YEARLY' ? y : Math.floor((startPeriod + step * rule.interval) / 12);
          const month = rule.freq === 'YEARLY' ? m : ((startPeriod + step * rule.interval) % 12) + 1;
          if (rule.freq === 'MONTHLY' && rule.bymonth && !rule.bymonth.includes(month)) continue;
          const dim = daysInMonth(year, month);
          const days = new Set();
          if (rule.bymonthday && rule.bymonthday.length) {
            for (const md of rule.bymonthday) {
              const d = md > 0 ? md : dim + md + 1;
              if (d >= 1 && d <= dim) days.add(d);
            }
          } else if (rule.byday && rule.byday.length) {
            for (const b of rule.byday) {
              if (b.ordinal) {
                let d = b.ordinal > 0
                  ? (b.ordinal - 1) * 7 + 1
                  : dim - ((-b.ordinal - 1) * 7 + 1) + 1;
                // Find first such weekday
                const firstDow = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
                const shift = ((b.weekday - firstDow) % 7 + 7) % 7;
                d = 1 + shift + (b.ordinal > 0 ? (b.ordinal - 1) * 7 : (b.ordinal + 1) * 7 + dim - (dim % 7) * 0 + (dim - (dim - shift - 1) % 7 - 1 - shift + 1));
                // Simpler ordinal calc:
                if (b.ordinal > 0) d = 1 + shift + (b.ordinal - 1) * 7;
                else {
                  const lastDow = new Date(Date.UTC(year, month - 1, dim)).getUTCDay();
                  const shiftBack = ((lastDow - b.weekday) % 7 + 7) % 7;
                  d = dim - shiftBack + (b.ordinal + 1) * 7;
                }
                if (d >= 1 && d <= dim) days.add(d);
              } else {
                for (let d = 1; d <= dim; d++) {
                  if (new Date(Date.UTC(year, month - 1, d)).getUTCDay() === b.weekday) days.add(d);
                }
              }
            }
          } else if (start.day <= dim) {
            days.add(start.day);
          }
          for (const d of [...days].sort((a, b) => a - b)) {
            for (const h of hours) if (!accept(mkWall(year, month, d, h))) { done = true; break; }
            if (done) break;
          }
          if (done) return candidates;
        }
        if (rule.freq === 'MONTHLY' && (startPeriod + step * rule.interval) > startPeriod + MAX_RRULE_PERIODS) break;
      }
    }
    return candidates;
  }

  function safeUrl(raw) {
    try {
      const u = new URL(String(raw || '').trim());
      return (u.protocol === 'http:' || u.protocol === 'https:') ? u.href : null;
    } catch { return null; }
  }

  function extractUrl(props) {
    for (const k of ['URL', 'X-GOOGLE-CONFERENCE', 'CONFERENCE']) {
      if (props[k]) { const u = safeUrl(props[k].value); if (u) return u; }
    }
    if (props.LOCATION) {
      const m = /https?:\/\/[^\s]+/.exec(props.LOCATION.value);
      if (m) return safeUrl(m[0].replace(/[),.;]+$/, ''));
    }
    return null;
  }

  function parseIcs(text, options = {}) {
    const windowStartMs = options.windowStartMs ?? (Date.now() - 86400000);
    const windowEndMs = options.windowEndMs ?? (windowStartMs + 8 * 86400000);
    const opts = { vtimezones: {}, floatingTz: options.timeZone || null };
    const unfolded = String(text || '').replace(/\r?\n[ \t]/g, '');
    const lines = unfolded.split(/\r?\n/).filter(l => l.trim() !== '');
    if (!lines.some(l => /^BEGIN:VCALENDAR/i.test(l.trim()))) {
      throw new Error('Not an ICS calendar.');
    }
    let calName = null;
    const rawEvents = [];
    const stack = [];
    let current = null;
    let currentTzid = null;
    for (const line of lines) {
      const parsed = parseContentLine(line);
      if (!parsed) continue;
      if (parsed.name === 'BEGIN') {
        const comp = parsed.value.trim().toUpperCase();
        stack.push(comp);
        if (comp === 'VEVENT') current = { props: {}, exdates: [], rdates: [], recurrenceId: null };
        if (comp === 'VTIMEZONE') currentTzid = parsed.value.trim();
        continue;
      }
      if (parsed.name === 'END') {
        const comp = parsed.value.trim().toUpperCase();
        if (comp === 'VEVENT' && current) { rawEvents.push(current); current = null; }
        if (comp === 'VTIMEZONE') currentTzid = null;
        if (stack.length) stack.pop();
        continue;
      }
      const top = stack[stack.length - 1];
      if (top === 'VCALENDAR') {
        if (parsed.name === 'X-WR-CALNAME') calName = unescapeText(parsed.value).trim() || calName;
        continue;
      }
      if (top === 'VTIMEZONE' && currentTzid) {
        if (parsed.name === 'TZOFFSETTO' && opts.vtimezones[currentTzid] === undefined) {
          const off = parseOffset(parsed.value);
          if (off !== null) opts.vtimezones[currentTzid] = off;
        }
        continue;
      }
      if (top !== 'VEVENT' || !current) continue; // VALARM etc. isolated
      if (parsed.name === 'EXDATE') {
        for (const v of parsed.value.split(',')) {
          const d = parseDateTimeValue(v.trim(), parsed.params);
          if (d) current.exdates.push(d);
        }
      } else if (parsed.name === 'RDATE') {
        for (const v of parsed.value.split(',')) {
          const d = parseDateTimeValue(v.trim(), parsed.params);
          if (d) current.rdates.push(d);
        }
      } else if (parsed.name === 'RECURRENCE-ID') {
        current.recurrenceId = parseDateTimeValue(parsed.value, parsed.params);
      } else if (!current.props[parsed.name]) {
        current.props[parsed.name] = parsed;
      }
    }

    function durationOf(ev) {
      const p = ev.props;
      if (p.DURATION) { const d = parseDuration(p.DURATION.value); if (d !== null) return d; }
      if (p.DTEND) {
        const end = parseDateTimeValue(p.DTEND.value, p.DTEND.params);
        const start = parseDateTimeValue(p.DTSTART.value, p.DTSTART.params);
        if (end && start) return wallToMs(end, opts) - wallToMs(start, opts);
      }
      return ev.dtstart.isDate ? 86400000 : 3600000;
    }

    function buildEvent(ev, startD, durationMs, override) {
      const startMs = wallToMs(startD, opts);
      const endMs = startMs + durationMs;
      if (!(startMs < windowEndMs && endMs > windowStartMs)) return null;
      const p = ev.props;
      return {
        uid: p.UID ? unescapeText(p.UID.value) : '',
        title: p.SUMMARY ? unescapeText(p.SUMMARY.value) : '(No title)',
        startMs, endMs, allDay: !!startD.isDate,
        location: p.LOCATION ? unescapeText(p.LOCATION.value) : '',
        url: extractUrl(p), calName: calName || '',
        feedId: null
      };
    }

    const events = [];
    const byUid = new Map();
    for (const ev of rawEvents) {
      const p = ev.props;
      if (!p.DTSTART) continue;
      const dtstart = parseDateTimeValue(p.DTSTART.value, p.DTSTART.params);
      if (!dtstart) continue;
      if (p.STATUS && p.STATUS.value.trim().toUpperCase() === 'CANCELLED' && !ev.recurrenceId) {
        // Cancelled master: still record for override handling below.
        ev.dtstart = dtstart; ev.durationMs = durationOf(ev);
        const key = p.UID ? unescapeText(p.UID.value) : null;
        if (key) byUid.set(key, ev);
        continue;
      }
      ev.dtstart = dtstart; ev.durationMs = durationOf(ev);
      const key = p.UID ? unescapeText(p.UID.value) : null;
      if (ev.recurrenceId && key) {
        const existing = byUid.get(key);
        if (existing) existing.overrides = existing.overrides || [];
        else byUid.set(key, { dtstart, durationMs: ev.durationMs, props: {}, overrides: [] });
        byUid.get(key).overrides.push(ev);
      } else if (key && !byUid.has(key)) byUid.set(key, ev);
      else if (!key) { // No UID: single occurrence
        const built = buildEvent(ev, dtstart, ev.durationMs);
        if (built) events.push(built);
      }
    }

    for (const [, master] of byUid) {
      if (master.props.STATUS && master.props.STATUS.value.trim().toUpperCase() === 'CANCELLED' && !master.overrides) continue;
      const overrides = master.overrides || [];
      const overrideKeys = new Set(overrides.map(o => o.recurrenceId ? wallToMs(o.recurrenceId, opts) : null));
      if (master.props.RRULE) {
        const rule = parseRRule(master.props.RRULE.value);
        const walls = expandRRule(master, rule, opts, windowEndMs);
        const exReal = new Set(master.exdates.map(d => wallToMs(d, opts)));
        for (const wall of walls) {
          const ms = wallToMs(wall, opts);
          if (exReal.has(ms) || overrideKeys.has(ms)) continue;
          const built = buildEvent(master, wall, master.durationMs);
          if (built) events.push(built);
        }
        for (const d of master.rdates) {
          const ms = wallToMs(d, opts);
          if (exReal.has(ms) || overrideKeys.has(ms)) continue;
          const built = buildEvent(master, d, master.durationMs);
          if (built) events.push(built);
        }
      } else if (!master.overrides || master === rawEvents.find(e => e === master)) {
        if (!master.overrides) {
          const built = buildEvent(master, master.dtstart, master.durationMs);
          if (built) events.push(built);
        }
      }
      for (const o of overrides) {
        if (o.props.STATUS && o.props.STATUS.value.trim().toUpperCase() === 'CANCELLED') continue;
        const built = buildEvent(o, o.dtstart, o.durationMs);
        if (built) events.push(built);
      }
      if (master.props.STATUS && master.props.STATUS.value.trim().toUpperCase() === 'CANCELLED') {
        events.splice(0, events.length, ...events.filter(e => e.uid !== (master.props.UID ? unescapeText(master.props.UID.value) : '')));
      }
    }

    events.sort((a, b) => a.startMs - b.startMs || String(a.title).localeCompare(String(b.title)));
    return { calName: calName || '', events: events.slice(0, MAX_CACHED_EVENTS_PER_FEED) };
  }

  function startOfDayMs(ms) {
    const d = new Date(ms);
    return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  }
  function dayKey(ms) {
    const d = new Date(ms);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }
  function formatTime(ms, timeFormat) {
    const d = new Date(ms);
    if (timeFormat === '12h') {
      const h = d.getHours(), ap = h < 12 ? 'AM' : 'PM';
      const hh = h % 12 || 12;
      return `${hh}:${String(d.getMinutes()).padStart(2, '0')} ${ap}`;
    }
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  }

  function selectAgendaItems(allEvents, nowMs, settings = {}) {
    const horizonDays = [1, 3, 7].includes(settings.horizonDays) ? settings.horizonDays : 7;
    const maxEvents = [3, 5, 8].includes(settings.maxEvents) ? settings.maxEvents : 5;
    const timeFormat = settings.timeFormat === '12h' ? '12h' : '24h';
    const horizonEnd = startOfDayMs(nowMs) + horizonDays * 86400000;
    const todayKey = dayKey(nowMs);
    const live = (allEvents || []).filter(e =>
      e && e.endMs > nowMs && e.startMs < horizonEnd && e.feedEnabled !== false);

    const nowItems = live.filter(e => !e.allDay && e.startMs <= nowMs && nowMs < e.endMs);
    const todayAllDay = live.filter(e => e.allDay && dayKey(e.startMs) === todayKey);
    const todayTimed = live.filter(e => !e.allDay && dayKey(e.startMs) === todayKey && !(e.startMs <= nowMs && nowMs < e.endMs));
    const future = live.filter(e => dayKey(e.startMs) !== todayKey && !(e.startMs <= nowMs && nowMs < e.endMs))
      .sort((a, b) => a.startMs - b.startMs);

    function toItem(e, kind, dayLabel) {
      const pill = kind === 'now' ? 'NOW' : kind === 'allday' ? 'ALL DAY' : formatTime(e.startMs, timeFormat);
      return { kind, title: e.title, pill, startMs: e.startMs, endMs: e.endMs,
        allDay: !!e.allDay, location: e.location || '', url: e.url || null,
        calName: e.calName || '', dayLabel: dayLabel || null };
    }
    const out = [];
    nowItems.sort((a, b) => a.startMs - b.startMs).forEach(e => out.push(toItem(e, 'now')));
    todayAllDay.sort((a, b) => a.startMs - b.startMs).forEach(e => out.push(toItem(e, 'allday')));
    todayTimed.sort((a, b) => a.startMs - b.startMs).forEach((e, i) => out.push(toItem(e, i === 0 ? 'next' : 'later')));
    let lastDay = null;
    for (const e of future) {
      const dk = dayKey(e.startMs);
      let label = null;
      if (dk !== lastDay) {
        lastDay = dk;
        const d = new Date(e.startMs);
        const tomorrow = dayKey(nowMs + 86400000) === dk;
        const days = ['SUNDAY', 'MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY', 'SATURDAY'];
        const months = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];
        label = tomorrow ? 'TOMORROW'
          : `${days[d.getDay()]} ${String(d.getDate()).padStart(2, '0')} ${months[d.getMonth()]}`;
      }
      out.push(toItem(e, 'later', label));
    }
    return out.slice(0, maxEvents);
  }

  return {
    MAX_CACHED_EVENTS_PER_FEED, normalizeFeedUrl, maskFeedUrl, parseIcs,
    selectAgendaItems, formatTime, startOfDayMs, dayKey, safeUrl
  };
});
