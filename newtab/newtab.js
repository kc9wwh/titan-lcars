/* Titan LCARS new tab page. Local only. */
(function () {
  'use strict';
  const H = window.TitanHelpers;

  function updateClock() {
    const now = new Date();
    const timeEl = document.getElementById('clock-time');
    const dayEl = document.getElementById('clock-day');
    const dateEl = document.getElementById('clock-date');
    if (!timeEl || !dayEl || !dateEl) return;

    const hours = String(now.getHours()).padStart(2, '0');
    const minutes = String(now.getMinutes()).padStart(2, '0');
    timeEl.textContent = `${hours}:${minutes}`;
    timeEl.setAttribute('datetime', now.toISOString());

    const days = ['SUNDAY','MONDAY','TUESDAY','WEDNESDAY','THURSDAY','FRIDAY','SATURDAY'];
    const months = ['JANUARY','FEBRUARY','MARCH','APRIL','MAY','JUNE','JULY','AUGUST','SEPTEMBER','OCTOBER','NOVEMBER','DECEMBER'];
    dayEl.textContent = days[now.getDay()];
    dateEl.textContent = `${String(now.getDate()).padStart(2,'0')} ${months[now.getMonth()]} ${now.getFullYear()}`;
  }

  async function loadShortcuts() {
    let list;
    try {
      const stored = await browser.storage.local.get('shortcuts');
      list = stored.shortcuts;
    } catch (e) {
      list = null;
    }
    if (!Array.isArray(list) || list.length === 0) {
      list = H.defaultShortcuts();
      try {
        await browser.storage.local.set({ shortcuts: list });
      } catch (e) { /* ignore */ }
    }
    const grid = document.getElementById('shortcuts-grid');
    if (!grid) return;
    grid.replaceChildren();
    H.resolveShortcuts(list).forEach(item => {
      const a = document.createElement('a');
      const url = H.webURL(item.url || '');
      if (url) a.href = url;
      else a.setAttribute('aria-disabled', 'true');
      a.textContent = item.label || 'Link';
      a.title = a.textContent;
      grid.appendChild(a);
    });
  }

  async function updateReadouts() {
    try {
      const tabs = await browser.tabs.query({ currentWindow: true });
      document.getElementById('readout-tabs').textContent = String(tabs.length).padStart(2, '0');
    } catch (e) {
      document.getElementById('readout-tabs').textContent = '—';
    }
    try {
      const downloads = await browser.downloads.search({});
      document.getElementById('readout-downloads').textContent = String(downloads.length).padStart(2, '0');
    } catch (e) {
      document.getElementById('readout-downloads').textContent = '—';
    }
    try {
      const addons = await browser.management.getAll();
      const enabled = addons.filter(a => a.enabled && a.type === 'extension').length;
      document.getElementById('readout-addons').textContent = String(enabled).padStart(2, '0');
    } catch (e) {
      document.getElementById('readout-addons').textContent = '—';
    }
  }

  function setupSearch() {
    const form = document.getElementById('search-form');
    const input = document.getElementById('search-input');
    if (!form || !input) return;
    form.addEventListener('submit', (ev) => {
      ev.preventDefault();
      const query = input.value.trim();
      if (!query) return;
      const url = H.webURL(query);
      if (url) {
        location.assign(url);
      } else {
        browser.search.search({ query, disposition: 'CURRENT_TAB' });
      }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    updateClock();
    setInterval(updateClock, 1000);
    loadShortcuts();
    updateReadouts();
    setupSearch();
  });
})();
