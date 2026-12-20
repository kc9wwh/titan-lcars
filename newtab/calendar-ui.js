/* Dashboard agenda + inline calendar popover. Zero innerHTML. */
(function () {
  'use strict';
  const sync = window.TitanCalendarSync;
  const ics = window.TitanICS;
  const el = id => document.getElementById(id);

  function tooltip(item) {
    const parts = [item.title];
    if (item.allDay) parts.push('All day');
    else parts.push(`${ics.formatTime(item.startMs, currentSettings.timeFormat)} – ${ics.formatTime(item.endMs, currentSettings.timeFormat)}`);
    if (item.location) parts.push(item.location);
    if (item.calName) parts.push(item.calName);
    return parts.join(' · ');
  }

  let currentSettings = { horizonDays: 7, maxEvents: 5, timeFormat: '24h', hideWhenUnlinked: false };
  let currentState = { feeds: [], settings: currentSettings, cache: { feeds: {} },
    appleCalendar: { enabled: false, selectedIds: null, calendars: [], events: [] }, isMac: false };
  const appleLinked = () => currentState.isMac && currentState.appleCalendar?.enabled;

  function renderAgenda() {
    const container = el('agenda');
    const panel = container?.closest('.panel');
    if (!container) return;
    const feeds = currentState.feeds || [];
    const linked = feeds.length > 0 || appleLinked();
    if (!linked && currentState.settings.hideWhenUnlinked) {
      if (panel) panel.hidden = true;
      return;
    }
    if (panel) panel.hidden = false;
    container.replaceChildren();
    if (!linked) {
      const empty = document.createElement('div'); empty.className = 'agenda-empty';
      const pill = document.createElement('span'); pill.className = 'pill'; pill.textContent = 'NONE';
      const text = document.createElement('span'); text.className = 'agenda-text'; text.textContent = 'No calendar linked';
      empty.append(pill, text); container.appendChild(empty);
      updateTrigger(); return;
    }
    const all = [];
    for (const feed of feeds) {
      const entry = currentState.cache.feeds?.[feed.id];
      if (entry?.events) for (const e of entry.events) all.push({ ...e, feedEnabled: feed.enabled, feedId: feed.id });
    }
    if (appleLinked()) {
      const selected = currentState.appleCalendar.selectedIds;
      for (const e of currentState.appleCalendar.events || []) {
        if (selected && !selected.includes(String(e.calendarId))) continue;
        all.push({ ...e, feedEnabled: true });
      }
    }
    const items = ics.selectAgendaItems(all, Date.now(), currentState.settings);
    if (!items.length) {
      const empty = document.createElement('div'); empty.className = 'agenda-empty';
      const pill = document.createElement('span'); pill.className = 'pill'; pill.textContent = 'NONE';
      const text = document.createElement('span'); text.className = 'agenda-text'; text.textContent = 'No events';
      empty.append(pill, text); container.appendChild(empty);
    } else {
      for (const item of items) {
        if (item.dayLabel) {
          const label = document.createElement('div');
          label.className = 'agenda-day-label'; label.textContent = item.dayLabel;
          container.appendChild(label);
        }
        const row = document.createElement('div'); row.className = 'agenda-item';
        const pill = document.createElement('span');
        pill.className = `pill pill-${item.kind}`; pill.textContent = item.pill;
        row.appendChild(pill);
        const titleEl = item.url ? document.createElement('a') : document.createElement('span');
        titleEl.className = 'agenda-title'; titleEl.textContent = item.title;
        titleEl.title = tooltip(item);
        if (item.url) { titleEl.href = item.url; titleEl.target = '_blank'; titleEl.rel = 'noopener noreferrer'; }
        row.appendChild(titleEl);
        container.appendChild(row);
      }
    }
    const hasError = feeds.some(f => f.enabled && currentState.cache.feeds?.[f.id]?.error);
    if (hasError && all.length) {
      const notice = document.createElement('div');
      notice.className = 'agenda-notice'; notice.textContent = 'Showing cached events — sync failed';
      container.appendChild(notice);
    }
    updateTrigger();
  }

  function updateTrigger() {
    const trigger = el('calendar-trigger');
    if (!trigger) return;
    trigger.textContent = (currentState.feeds?.length || appleLinked()) ? 'Calendars' : 'Connect';
  }

  function renderApple() {
    const section = el('apple-calendar-section');
    if (!section) return;
    section.hidden = !currentState.isMac;
    if (!currentState.isMac) return;
    section.replaceChildren();
    const apple = currentState.appleCalendar || {};
    const heading = document.createElement('h2'); heading.className = 'section-title';
    heading.textContent = 'Apple Calendar (macOS)'; section.appendChild(heading);
    const desc = document.createElement('p'); desc.className = 'apple-calendar-desc';
    desc.textContent = 'Reads iCloud, Google, Exchange & CalDAV accounts from Calendar.app locally.';
    section.appendChild(desc);
    if (!apple.enabled) {
      const connect = document.createElement('button'); connect.type = 'button'; connect.textContent = 'Connect Apple Calendar';
      connect.addEventListener('click', async () => {
        setStatus('');
        try { await sync.connectAppleCalendar(); setStatus('Apple Calendar connected'); await refresh(); }
        catch (e) { setStatus(e.message); }
      });
      section.appendChild(connect);
      if (apple.errorCode === 'not_installed') {
        const note = document.createElement('p'); note.className = 'apple-calendar-desc';
        note.textContent = 'Bridge not installed — run Install Titan Calendar Bridge.command first.';
        section.appendChild(note);
      }
      return;
    }
    const status = document.createElement('p'); status.className = 'apple-calendar-desc';
    status.textContent = `Connected · ${(apple.calendars || []).length} calendars` + (apple.error ? ` · ${apple.error}` : '');
    section.appendChild(status);
    // The full calendar picker lives in Preferences; the popover only
    // links there so it stays compact.
    const actions = document.createElement('div'); actions.className = 'apple-calendar-actions';
    const manage = document.createElement('button'); manage.type = 'button'; manage.textContent = 'Choose calendars…';
    manage.addEventListener('click', () => browser.runtime.openOptionsPage());
    const reconnect = document.createElement('button'); reconnect.type = 'button'; reconnect.textContent = 'Reconnect';
    reconnect.addEventListener('click', async () => { try { await sync.connectAppleCalendar(); await refresh(); } catch (e) { setStatus(e.message); } });
    const disconnect = document.createElement('button'); disconnect.type = 'button'; disconnect.textContent = 'Disconnect';
    disconnect.addEventListener('click', async () => { await sync.disconnectAppleCalendar(); await refresh(); });
    actions.append(manage, reconnect, disconnect); section.appendChild(actions);
  }

  function renderFeeds() {
    const list = el('calendar-feeds');
    if (!list) return;
    list.replaceChildren();
    for (const feed of currentState.feeds || []) {
      const entry = currentState.cache.feeds?.[feed.id];
      const row = document.createElement('div'); row.className = 'calendar-feed';
      const check = document.createElement('input');
      check.type = 'checkbox'; check.checked = feed.enabled !== false;
      check.setAttribute('aria-label', `Enable ${feed.name}`);
      check.addEventListener('change', async () => { await sync.toggleFeed(feed.id, check.checked); });
      const info = document.createElement('div'); info.className = 'calendar-feed-info';
      const name = document.createElement('div'); name.className = 'calendar-feed-name'; name.textContent = feed.name || 'Calendar';
      const meta = document.createElement('div'); meta.className = 'calendar-feed-meta';
      meta.textContent = ics.maskFeedUrl(feed.url) + (entry?.error ? ` · ${entry.error}` : entry?.fetchedAt ? ` · ${new Date(entry.fetchedAt).toLocaleTimeString()}` : '');
      info.append(name, meta);
      const actions = document.createElement('div'); actions.className = 'calendar-feed-actions';
      if (entry?.error) {
        const reconnect = document.createElement('button'); reconnect.type = 'button'; reconnect.textContent = 'Reconnect';
        reconnect.addEventListener('click', async () => { await sync.reauthorizeFeed(feed.id); refresh(); });
        actions.appendChild(reconnect);
      }
      const remove = document.createElement('button'); remove.type = 'button'; remove.textContent = 'Remove';
      remove.addEventListener('click', async () => { await sync.removeFeed(feed.id); refresh(); });
      actions.appendChild(remove);
      row.append(check, info, actions);
      list.appendChild(row);
    }
    const last = el('calendar-last-synced');
    if (last) {
      const updated = currentState.cache?.updatedAt;
      last.textContent = updated ? `Last synced ${new Date(updated).toLocaleString()}` : 'Not synced yet';
    }
  }

  function setStatus(msg) { const s = el('calendar-status'); if (s) s.textContent = msg || ''; }

  async function refresh() {
    try {
      currentState = await sync.loadState();
      currentSettings = currentState.settings || currentSettings;
      renderAgenda(); renderFeeds(); renderApple();
    } catch { /* keep last render */ }
  }

  // Wire the trigger immediately (this script loads after the markup),
  // so the first click works. Position before showPopover() returns,
  // in the same task, so the popover never paints at the fallback spot.
  function positionPanel(panel, trigger) {
    const margin = 8, gap = 8;
    const t = trigger.getBoundingClientRect();
    panel.style.maxHeight = '';
    const width = panel.offsetWidth, height = panel.offsetHeight;
    const below = innerHeight - t.bottom - gap - margin;
    const above = t.top - gap - margin;
    let top = t.bottom + gap;
    let maxHeight = below;
    // Flip above only when it fits there; otherwise stay below, clamp the
    // height to the viewport and let the panel scroll.
    if (height > below && above >= height) {
      top = t.top - height - gap;
      maxHeight = above;
    }
    const left = Math.max(margin, Math.min(t.right - width, innerWidth - width - margin));
    panel.style.left = `${left}px`;
    panel.style.top = `${Math.max(margin, top)}px`;
    panel.style.right = 'auto';
    panel.style.maxHeight = `${Math.max(120, Math.min(height, maxHeight, innerHeight - 2 * margin))}px`;
  }
  const triggerEl = el('calendar-trigger');
  const panelEl = el('calendar-panel');
  if (triggerEl && panelEl) {
    // Track open state here: light-dismiss closes the popover on mousedown,
    // before click fires, so matches(':popover-open') is unreliable in click.
    let panelOpen = false;
    triggerEl.addEventListener('click', () => {
      const wp = el('wallpaper-panel');
      if (wp?.matches(':popover-open')) wp.hidePopover();
      if (panelOpen) {
        panelEl.hidePopover();
      } else {
        panelEl.showPopover();
        positionPanel(panelEl, triggerEl);
      }
    });
    panelEl.addEventListener('toggle', () => {
      panelOpen = panelEl.matches(':popover-open');
      triggerEl.setAttribute('aria-expanded', String(panelOpen));
      if (panelOpen) positionPanel(panelEl, triggerEl);
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    const form = el('calendar-add-form');
    if (form) form.addEventListener('submit', async ev => {
      ev.preventDefault();
      setStatus('');
      try {
        await sync.addFeed({ name: el('calendar-name').value, rawUrl: el('calendar-url').value });
        el('calendar-name').value = ''; el('calendar-url').value = '';
        setStatus('Calendar added');
        await refresh();
      } catch (e) { setStatus(e.message); }
    });
    const refreshBtn = el('calendar-refresh');
    if (refreshBtn) refreshBtn.addEventListener('click', async () => {
      setStatus('Syncing…');
      try { await sync.syncFeeds({ force: true }); setStatus('Synced'); await refresh(); }
      catch (e) { setStatus(e.message); }
    });
    const prefsBtn = el('calendar-preferences');
    if (prefsBtn) prefsBtn.addEventListener('click', () => browser.runtime.openOptionsPage());
    try {
      browser.storage.onChanged.addListener((changes, area) => {
        if (area === 'local' && (changes.calendarFeeds || changes.calendarSettings || changes.calendarCache || changes.appleCalendar)) refresh();
      });
    } catch { /* ignore */ }
    refresh().then(async () => { try { await sync.syncFeeds(); await refresh(); } catch { /* ignore */ } });
    setInterval(async () => { try { await sync.syncFeeds(); await refresh(); } catch { /* ignore */ } }, 30000);
    document.addEventListener('visibilitychange', async () => {
      if (!document.hidden) { try { await sync.syncFeeds(); await refresh(); } catch { /* ignore */ } }
    });
  });
})();
