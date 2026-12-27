(() => {
  const root = document.getElementById('gallery-preferences');
  if (!root) return;
  const form = root.querySelector('#gallery-settings-form');
  const field = name => form.elements.namedItem('settings-' + name);
  const bar = root.querySelector('.gs-save');
  const retry = !!form.querySelector('.gs-errors');
  const snapshot = () => JSON.stringify([...new FormData(form)].map(([key,value]) =>
    [key, value instanceof File ? [value.name, value.size] : value]));
  const initial = snapshot();
  const preview = root.querySelector('.gs-preview');
  const mark = preview.querySelector('.gs-mark');
  const logo = mark.querySelector('img');
  const original = logo.getAttribute('src');
  const date = form.elements.namedItem('general-expiration_date');
  const title = root.querySelector('.gs-meta h4');
  let localURL;
  function updateLogo() {
    if (localURL) URL.revokeObjectURL(localURL);
    const file = field('studio_logo').files[0];
    localURL = file && ['image/png','image/jpeg','image/webp'].includes(file.type)
      ? URL.createObjectURL(file) : null;
    const src = localURL || original;
    if (src) logo.src = src;
    else logo.removeAttribute('src');
    logo.hidden = !src;
    mark.querySelector('span').hidden = !!src;
  }
  logo.addEventListener('error', () => {
    logo.hidden = true;
    mark.querySelector('span').hidden = false;
  });
  function guard(event) {
    event.preventDefault();
    event.returnValue = true;
  }
  function refresh() {
    const dirty = retry || initial !== snapshot();
    bar.hidden = !dirty;
    if (dirty) window.addEventListener('beforeunload', guard);
    else window.removeEventListener('beforeunload', guard);
    const color = field('accent_color').value;
    preview.style.setProperty('--gs-accent', color);
    preview.dataset.theme = field('theme').value;
    mark.dataset.position = field('watermark_position').value;
    root.querySelector('#gs-hex').value = color.toUpperCase();
    title.textContent = field('meta_title').value.trim() || title.dataset.default;
    root.querySelector('.gs-meta p').textContent = field('meta_description').value;
    root.querySelector('.gs-date span').hidden = !!date.value;
  }
  root.querySelectorAll('[data-confirm]').forEach(button => {
    button.addEventListener('click', () => root.querySelector('#' + button.dataset.confirm).showModal());
  });
  root.querySelectorAll('[data-dialog-cancel]').forEach(button => {
    button.addEventListener('click', () => button.closest('dialog').close());
  });
  const copy = root.querySelector('[data-copy]');
  const link = root.querySelector('#gs-url');
  copy.hidden = !link.value;
  copy.addEventListener('click', async () => {
    const status = copy.parentElement.nextElementSibling;
    try {
      await navigator.clipboard.writeText(link.value);
      status.textContent = 'Link copied.';
    } catch {
      link.select();
      status.textContent = 'Link selected. Use your device’s copy command.';
    }
  });
  field('studio_logo').addEventListener('change', updateLogo);
  form.addEventListener('input', refresh);
  form.addEventListener('change', refresh);
  form.addEventListener('reset', () => {
    window.removeEventListener('beforeunload', guard);
    if (retry) location.assign('?tab=settings');
    else requestAnimationFrame(() => { updateLogo(); refresh(); });
  });
  form.addEventListener('submit', () => {
    window.removeEventListener('beforeunload', guard);
    bar.querySelector('[data-settings-save]').setAttribute('aria-busy', 'true');
    bar.querySelector('button[type=submit] span').textContent = 'Saving…';
  });
  window.addEventListener('pageshow', () => {
    bar.querySelector('[data-settings-save]').removeAttribute('aria-busy');
    bar.querySelector('button[type=submit] span').textContent = 'Save changes';
    refresh();
  });
  bar.querySelector('[role=status]').hidden = false;
  bar.querySelector('[type=reset]').hidden = false;
  refresh();
})();
