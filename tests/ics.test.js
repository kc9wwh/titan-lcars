'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const ICS = require('../newtab/ics.js');

const W = { windowStartMs: Date.UTC(2026, 11, 1), windowEndMs: Date.UTC(2026, 11, 31), timeZone: 'UTC' };
function ics(body) { return `BEGIN:VCALENDAR\r\nVERSION:2.0\r\n${body}END:VCALENDAR\r\n`; }

test('normalizeFeedUrl rewrites webcal and rejects non-HTTPS', () => {
  assert.equal(ICS.normalizeFeedUrl('webcal://calendar.example.test/a/basic.ics').url, 'https://calendar.example.test/a/basic.ics');
  assert.equal(ICS.normalizeFeedUrl('webcals://calendar.example.test/a/basic.ics').url, 'https://calendar.example.test/a/basic.ics');
  assert.equal(ICS.normalizeFeedUrl('https://calendar.example.test:8443/a.ics').originPattern, 'https://calendar.example.test/*');
  for (const v of ['http://x.test/a.ics', 'file:///etc/passwd', 'javascript:alert(1)', 'data:text/plain,x', '']) assert.throws(() => ICS.normalizeFeedUrl(v));
});
test('maskFeedUrl hides secret path segments', () => {
  assert.equal(ICS.maskFeedUrl('https://calendar.example.test/secret-token/basic.ics'), 'calendar.example.test/basic.ics');
  assert.equal(ICS.maskFeedUrl('https://calendar.example.test/secret-token'), 'calendar.example.test/…');
});
test('parseIcs rejects HTML and unfolds, isolates VALARM', () => {
  assert.throws(() => ICS.parseIcs('<html>login</html>', W), /Not an ICS/);
  const { events } = ICS.parseIcs(ics(`X-WR-CALNAME:Team
BEGIN:VEVENT
UID:1
DTSTART:20261210T100000Z
DTEND:20261210T110000Z
SUMMARY:Long 
 title
BEGIN:VALARM
SUMMARY:Alarm summary
END:VALARM
END:VEVENT
`), W);
  assert.equal(events[0].title, 'Long title');
});
test('all-day DTEND is exclusive, timed UTC and TZID convert', () => {
  const { events } = ICS.parseIcs(ics(`BEGIN:VEVENT
UID:allday
DTSTART;VALUE=DATE:20261210
DTEND;VALUE=DATE:20261211
SUMMARY:All day
END:VEVENT
BEGIN:VEVENT
UID:ny
DTSTART;TZID=America/New_York:20261210T090000
DTEND;TZID=America/New_York:20261210T100000
SUMMARY:NY
END:VEVENT
BEGIN:VEVENT
UID:win
DTSTART;TZID=Eastern Standard Time:20261210T090000
DTEND;TZID=Eastern Standard Time:20261210T100000
SUMMARY:Win
END:VEVENT
`), W);
  const by = Object.fromEntries(events.map(e => [e.uid, e]));
  assert.equal(by.allday.allDay, true);
  assert.equal(by.allday.startMs, Date.UTC(2026, 11, 10));
  assert.equal(by.allday.endMs, Date.UTC(2026, 11, 11));
  assert.equal(by.ny.startMs, Date.UTC(2026, 11, 10, 14));
  assert.equal(by.win.startMs, Date.UTC(2026, 11, 10, 14));
});
test('RRULE DAILY/WEEKLY/MONTHLY ordinal + COUNT, EXDATE, RECURRENCE-ID', () => {
  const daily = ICS.parseIcs(ics(`BEGIN:VEVENT
UID:d
DTSTART:20261201T100000Z
DTEND:20261201T110000Z
RRULE:FREQ=DAILY;COUNT=3
EXDATE:20261202T100000Z
SUMMARY:Daily
END:VEVENT
`), { ...W, windowStartMs: Date.UTC(2026, 11, 1), windowEndMs: Date.UTC(2026, 11, 10) });
  assert.deepEqual(daily.events.map(e => new Date(e.startMs).toISOString().slice(0, 10)), ['2026-12-01', '2026-12-03']);
  const monthly = ICS.parseIcs(ics(`BEGIN:VEVENT
UID:m
DTSTART:20261210T100000Z
DTEND:20261210T110000Z
RRULE:FREQ=MONTHLY;BYDAY=2TH
SUMMARY:Second Thursday
END:VEVENT
`), W);
  assert.equal(monthly.events.length, 1);
  assert.equal(new Date(monthly.events[0].startMs).toISOString(), '2026-12-10T10:00:00.000Z');
  const override = ICS.parseIcs(ics(`BEGIN:VEVENT
UID:o
DTSTART:20261201T100000Z
DTEND:20261201T110000Z
RRULE:FREQ=DAILY;COUNT=3
SUMMARY:Base
END:VEVENT
BEGIN:VEVENT
UID:o
RECURRENCE-ID:20261202T100000Z
DTSTART:20261202T150000Z
DTEND:20261202T160000Z
SUMMARY:Moved
END:VEVENT
`), { ...W, windowStartMs: Date.UTC(2026, 11, 1), windowEndMs: Date.UTC(2026, 11, 10) });
  assert.deepEqual(override.events.map(e => [e.title, e.startMs]), [
    ['Base', Date.UTC(2026, 11, 1, 10)], ['Moved', Date.UTC(2026, 11, 2, 15)], ['Base', Date.UTC(2026, 11, 3, 10)]]);
});
test('safe URL extraction rejects javascript:', () => {
  const { events } = ICS.parseIcs(ics(`BEGIN:VEVENT
UID:u1
DTSTART:20261210T100000Z
DTEND:20261210T110000Z
SUMMARY:Bad
URL:javascript:alert(1)
END:VEVENT
BEGIN:VEVENT
UID:u2
DTSTART:20261210T100000Z
DTEND:20261210T110000Z
SUMMARY:Good
URL:https://meet.example.test/x
END:VEVENT
`), W);
  assert.equal(events.find(e => e.uid === 'u1').url, null);
  assert.equal(events.find(e => e.uid === 'u2').url, 'https://meet.example.test/x');
});
test('selectAgendaItems classifies now/allday/next/later and labels tomorrow', () => {
  const now = Date.UTC(2026, 11, 19, 12, 0); // Saturday; use local-independent checks via time only
  const mk = (title, start, end, allDay = false) => ({ title, startMs: start, endMs: end, allDay, location: '', url: null, calName: 'T' });
  const day = new Date(now); const startOfToday = new Date(day.getFullYear(), day.getMonth(), day.getDate()).getTime();
  const items = ICS.selectAgendaItems([
    mk('Now', now - 3600000, now + 3600000),
    mk('Allday', startOfToday, startOfToday + 86400000, true),
    mk('Next', now + 3600000, now + 7200000),
    mk('Tomorrow', now + 86400000, now + 90000000),
    mk('Past', now - 7200000, now - 3600000)
  ], now, { horizonDays: 7, maxEvents: 5, timeFormat: '24h' });
  assert.deepEqual(items.map(i => [i.kind, i.title]), [['now', 'Now'], ['allday', 'Allday'], ['next', 'Next'], ['later', 'Tomorrow']]);
  assert.equal(items[3].dayLabel, 'TOMORROW');
  assert.equal(items[0].pill, 'NOW');
});
