(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const image = byId('wallpaper');
  const picker = byId('photo');
  const choose = byId('choose');
  const restore = byId('restore');
  const status = byId('wallpaper-status');
  const defaults = { opacity: 70, blur: 6 };
  const keys = ['photo', 'opacity', 'blur'];
  const controls = [choose, restore, byId('opacity'), byId('blur')];
  const storage = browser.storage.local;

  function render(key, value) {
    if (key === 'photo') {
      const custom = typeof value === 'string' && value.startsWith('data:image/jpeg;base64,');
      image.src = custom ? value : 'titan.svg';
      document.body.classList.toggle('custom-wallpaper', custom);
      return;
    }
    const slider = byId(key);
    slider.value = Number.isFinite(value) ? value : defaults[key];
    const n = slider.valueAsNumber;
    const unit = key === 'blur' ? 'px' : '%';
    byId(key + '-value').value = n + unit;
    document.documentElement.style.setProperty('--' + key, n + unit);
  }

  async function load() {
    const saved = await storage.get(keys);
    for (const key of keys) render(key, saved[key]);
  }

  // A still, bounded-size copy keeps the dashboard independent of the file
  // path. Drawing to canvas also strips location and other photo metadata.
  async function prepare(file) {
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
      throw new Error('Choose a JPG, PNG or WebP image.');
    }
    if (file.size > 25 * 1024 * 1024) throw new Error('Choose an image under 25 MB.');
    const bitmap = await createImageBitmap(file).catch(() => null);
    if (!bitmap) throw new Error('Could not read this image. Try another file.');
    const canvas = document.createElement('canvas');
    try {
      const scale = Math.min(1, 3200 / Math.max(bitmap.width, bitmap.height));
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#101725';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    } finally {
      bitmap.close();
    }
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', .88));
    if (!blob) throw new Error('Could not resize this image. Try a smaller file.');
    const reader = new FileReader();
    return new Promise((resolve, reject) => {
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error('Could not save this image.'));
      reader.readAsDataURL(blob);
    });
  }

  function busy(on) {
    for (const control of controls) control.disabled = on;
  }

  async function save(action, message) {
    status.textContent = '';
    try {
      await action();
      status.textContent = message;
    } catch {
      status.textContent = 'Could not save. Check available storage and try again.';
      try { await load(); } catch { status.textContent = 'Local storage is unavailable.'; }
    }
  }

  for (const key of Object.keys(defaults)) {
    const slider = byId(key);
    slider.addEventListener('input', () => {
      status.textContent = '';
      render(key, slider.valueAsNumber);
    });
    slider.addEventListener('change', () => {
      const value = slider.valueAsNumber;
      save(() => storage.set({ [key]: value }), 'Saved');
    });
  }
  choose.addEventListener('click', () => picker.click());
  picker.addEventListener('change', async () => {
    const file = picker.files[0];
    picker.value = '';
    if (!file) return;
    busy(true);
    status.textContent = 'Preparing image…';
    try {
      const photo = await prepare(file);
      await save(() => storage.set({ photo }), 'Wallpaper saved');
    } catch (err) {
      status.textContent = err.message;
    } finally {
      busy(false);
    }
  });
  restore.addEventListener('click', async () => {
    busy(true);
    await save(() => storage.remove(keys), 'Titan restored');
    busy(false);
  });
  // Save only the changed value. Existing tabs update without reloading or
  // copying the full image each time a slider moves.
  storage.onChanged.addListener(changes => {
    for (const key of keys) {
      if (Object.hasOwn(changes, key)) render(key, changes[key].newValue);
    }
  });
  load().then(() => busy(false)).catch(() => {
    status.textContent = 'Local storage is unavailable. Reload to try again.';
  });
})();
