(function () {
  'use strict';
  const DEFAULT_SHORTCUTS = [
    { label: 'Mail', url: 'https://mail.google.com' },
    { label: 'Calendar', url: 'https://calendar.google.com' },
    { label: 'Drive', url: 'https://drive.google.com' },
    { label: 'Issues', url: 'https://github.com/fleetdm/fleet/issues' },
    { label: 'Docs', url: 'https://docs.google.com' },
    { label: 'Chat', url: 'https://chat.google.com' }
  ];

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
      const def = DEFAULT_SHORTCUTS[index] || { label: '', url: '' };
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
      list = Array.isArray(stored.shortcuts) && stored.shortcuts.length ? stored.shortcuts : DEFAULT_SHORTCUTS;
    } catch (e) {
      list = DEFAULT_SHORTCUTS;
    }
    const rows = document.getElementById('rows');
    rows.innerHTML = '';
    list.slice(0, 6).forEach((item, i) => rows.appendChild(makeRow(item, i)));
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
})();
