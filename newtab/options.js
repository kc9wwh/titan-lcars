(function () {
  'use strict';
  const H = window.TitanHelpers;

  function escapeAttr(s) {
    return String(s || '').replace(/&/g,'&amp;').replace(/"/g,'&quot;');
  }

  function makeRow(item, index) {
    const row = document.createElement('div');
    row.className = 'shortcut-row';

    const label = document.createElement('input');
    label.type = 'text';
    label.dataset.idx = String(index);
    label.dataset.field = 'label';
    label.value = item.label || '';
    label.placeholder = 'Label';
    label.setAttribute('aria-label', `Shortcut ${index + 1} label`);

    const url = document.createElement('input');
    url.type = 'text';
    url.dataset.idx = String(index);
    url.dataset.field = 'url';
    url.value = item.url || '';
    url.placeholder = 'https://…';
    url.setAttribute('aria-label', `Shortcut ${index + 1} URL`);

    const reset = document.createElement('button');
    reset.type = 'button';
    reset.dataset.reset = String(index);
    reset.textContent = 'Reset';
    reset.addEventListener('click', () => {
      const def = H.defaultShortcuts()[index] || { label: '', url: '' };
      label.value = def.label;
      url.value = def.url;
    });

    row.appendChild(label);
    row.appendChild(url);
    row.appendChild(reset);
    return row;
  }

  async function load() {
    let list;
    try {
      const stored = await browser.storage.local.get('shortcuts');
      list = stored.shortcuts;
    } catch (e) {
      list = null;
    }
    const rows = document.getElementById('rows');
    rows.innerHTML = '';
    H.resolveShortcuts(list).forEach((item, i) => rows.appendChild(makeRow(item, i)));
  }

  document.getElementById('shortcuts-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const out = [];
    document.querySelectorAll('[data-idx]').forEach(el => {
      const i = Number(el.dataset.idx);
      out[i] = out[i] || {};
      out[i][el.dataset.field] = el.value.trim();
    });
    await browser.storage.local.set({ shortcuts: out });
    const status = document.getElementById('save-status');
    status.textContent = 'Saved';
    setTimeout(() => { status.textContent = ''; }, 2000);
  });

  load();

  // Calendar integration (only when the section exists).
  const calForm = document.getElementById('calendar-add-form');
  if (calForm && window.TitanCalendarSync) {
    const sync = window.TitanCalendarSync;
    const status = document.getElementById('calendar-status');
    const setStatus = msg => { if (status) status.textContent = msg || ''; };
    async function renderApple() {
      const section = document.getElementById('apple-calendar-section');
      if (!section) return;
      const { appleCalendar, isMac } = await sync.loadState();
      section.hidden = !isMac;
      if (!isMac) return;
      section.replaceChildren();
      const heading = document.createElement('h2'); heading.className = 'section-title';
      heading.textContent = 'Apple Calendar (macOS)'; section.appendChild(heading);
      if (!appleCalendar.enabled) {
        const desc = document.createElement('p'); desc.className = 'calendar-note';
        desc.textContent = 'Reads iCloud, Google, Exchange & CalDAV accounts from Calendar.app locally.';
        section.appendChild(desc);
        if (appleCalendar.errorCode === 'not_installed') {
          const note = document.createElement('p'); note.className = 'calendar-note';
          note.textContent = 'Bridge not installed — run Install Titan Calendar Bridge.command (in the frame zip) first.';
          section.appendChild(note);
        }
        const connect = document.createElement('button'); connect.type = 'button'; connect.textContent = 'Connect Apple Calendar';
        connect.addEventListener('click', async () => {
          try { await sync.connectAppleCalendar(); setStatus('Apple Calendar connected'); renderCalendar(); }
          catch (e) { setStatus(e.message); }
        });
        section.appendChild(connect);
        return;
      }
      const status = document.createElement('p'); status.className = 'apple-calendar-status';
      status.textContent = `Connected · ${(appleCalendar.calendars || []).length} calendars` + (appleCalendar.error ? ` · ${appleCalendar.error}` : '');
      section.appendChild(status);
      const hint = document.createElement('p'); hint.className = 'calendar-note';
      hint.textContent = 'Choose calendars to show in Agenda:';
      section.appendChild(hint);
      const list = document.createElement('div'); list.className = 'apple-calendar-list';
      const selected = appleCalendar.selectedIds;
      for (const cal of appleCalendar.calendars || []) {
        const label = document.createElement('label');
        const check = document.createElement('input'); check.type = 'checkbox';
        check.checked = !selected || selected.includes(String(cal.id));
        check.setAttribute('aria-label', `Show ${cal.title}`);
        check.addEventListener('change', async () => {
          const current = new Set(selected || (appleCalendar.calendars || []).map(c => String(c.id)));
          if (check.checked) current.add(String(cal.id)); else current.delete(String(cal.id));
          await sync.setAppleCalendars([...current]); renderCalendar();
        });
        const text = document.createElement('span');
        text.textContent = cal.title + (cal.source ? ` · ${cal.source}` : '');
        label.append(check, text); list.appendChild(label);
      }
      section.appendChild(list);
      const actions = document.createElement('div');
      const syncBtn = document.createElement('button'); syncBtn.type = 'button'; syncBtn.textContent = 'Sync now';
      syncBtn.addEventListener('click', async () => { await sync.refreshApple({ force: true }); renderCalendar(); });
      const disconnect = document.createElement('button'); disconnect.type = 'button'; disconnect.textContent = 'Disconnect';
      disconnect.addEventListener('click', async () => { await sync.disconnectAppleCalendar(); renderCalendar(); });
      actions.append(syncBtn, disconnect); section.appendChild(actions);
    }
    async function renderCalendar() {
      const { feeds, settings, cache } = await sync.loadState();
      renderApple();
      const list = document.getElementById('calendar-list');
      list.replaceChildren();
      for (const feed of feeds) {
        const entry = cache.feeds?.[feed.id];
        const row = document.createElement('div'); row.className = 'calendar-row';
        const check = document.createElement('input'); check.type = 'checkbox'; check.checked = feed.enabled !== false;
        check.setAttribute('aria-label', `Enable ${feed.name}`);
        check.addEventListener('change', () => sync.toggleFeed(feed.id, check.checked).then(renderCalendar));
        const name = document.createElement('input'); name.type = 'text'; name.value = feed.name || '';
        name.setAttribute('aria-label', `Rename ${feed.name}`);
        name.addEventListener('change', () => sync.renameFeed(feed.id, name.value).then(renderCalendar));
        const meta = document.createElement('span'); meta.textContent = window.TitanICS.maskFeedUrl(feed.url) + (entry?.error ? ` · ${entry.error}` : '');
        const syncBtn = document.createElement('button'); syncBtn.type = 'button'; syncBtn.textContent = 'Sync now';
        syncBtn.addEventListener('click', async () => { await sync.syncFeeds({ force: true, feedIds: [feed.id] }); renderCalendar(); });
        const remove = document.createElement('button'); remove.type = 'button'; remove.textContent = 'Remove';
        remove.addEventListener('click', () => sync.removeFeed(feed.id).then(renderCalendar));
        row.append(check, name, meta, syncBtn, remove);
        list.appendChild(row);
      }
      const set = (id, val) => { const e = document.getElementById(id); if (e) e.value = String(val); };
      set('calendar-horizon', settings.horizonDays); set('calendar-max', settings.maxEvents);
      set('calendar-time-format', settings.timeFormat);
      const hide = document.getElementById('calendar-hide-unlinked');
      if (hide) hide.checked = !!settings.hideWhenUnlinked;
    }
    calForm.addEventListener('submit', async ev => {
      ev.preventDefault(); setStatus('');
      try {
        await sync.addFeed({ name: document.getElementById('calendar-name').value,
          rawUrl: document.getElementById('calendar-url').value });
        document.getElementById('calendar-name').value = '';
        document.getElementById('calendar-url').value = '';
        setStatus('Calendar added'); renderCalendar();
      } catch (e) { setStatus(e.message); }
    });
    const saveSetting = patch => sync.saveSettings(patch).then(renderCalendar);
    document.getElementById('calendar-horizon')?.addEventListener('change', e => saveSetting({ horizonDays: Number(e.target.value) }));
    document.getElementById('calendar-max')?.addEventListener('change', e => saveSetting({ maxEvents: Number(e.target.value) }));
    document.getElementById('calendar-time-format')?.addEventListener('change', e => saveSetting({ timeFormat: e.target.value }));
    document.getElementById('calendar-hide-unlinked')?.addEventListener('change', e => saveSetting({ hideWhenUnlinked: e.target.checked }));
    document.getElementById('calendar-sync-now')?.addEventListener('click', async () => {
      setStatus('Syncing…'); await sync.syncFeeds({ force: true }); setStatus('Synced'); renderCalendar();
    });
    try { browser.storage.onChanged.addListener((changes, area) => {
      if (area === 'local' && (changes.calendarFeeds || changes.calendarSettings || changes.calendarCache || changes.appleCalendar)) renderCalendar();
    }); } catch { /* ignore */ }
    renderCalendar();
  }
})();
