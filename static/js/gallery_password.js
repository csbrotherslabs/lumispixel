(() => {
  'use strict';
  const panel = document.querySelector('.gp-panel');
  if (!panel) return;
  const field = panel.querySelector('.gp-field input');
  const show = panel.querySelector('[data-gp-show]');
  const mask = hidden => {
    field.type = hidden ? 'password' : 'text';
    show.textContent = hidden ? 'Show' : 'Hide';
  };
  show.hidden = false;
  show.addEventListener('click', () => mask(field.type !== 'password'));
  if (!panel.hasAttribute('data-password-editor')) return;

  const form = field.form;
  const saved = panel.dataset.saved === 'yes';
  const status = panel.querySelector('[data-gp-status]');
  const copy = panel.querySelector('[data-gp-copy]');
  const changed = () => {
    copy.disabled = !field.value;
    status.textContent = saved && !field.value ? 'Password set. Leave blank to keep it.' : '';
  };
  function replace(value) {
    field.value = value;
    mask(true);
    field.dispatchEvent(new Event('input', {bubbles: true}));
  }
  function generate() {
    const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789';
    const limit = 256 - 256 % alphabet.length;
    let value = '';
    while (value.length < 20) {
      for (const byte of crypto.getRandomValues(new Uint8Array(32))) {
        if (byte < limit) value += alphabet[byte % alphabet.length];
        if (value.length === 20) break;
      }
    }
    replace(value);
    status.textContent = 'New password generated. Save changes to activate it.';
  }
  function sync() {
    const active = form.elements.visibility.value === 'password';
    panel.hidden = field.disabled = !active;
    field.required = active && !saved;
    if (!active) {
      field.value = '';
      mask(true);
    } else if (!saved && !field.value) {
      generate();
      return;
    }
    changed();
  }
  field.addEventListener('input', changed);
  panel.querySelector('[data-gp-generate]').addEventListener('click', generate);
  panel.querySelector('[data-gp-custom]').addEventListener('click', () => {
    replace('');
    field.focus();
  });
  copy.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(field.value);
      status.textContent = 'Password copied.';
    } catch {
      mask(false);
      field.select();
      status.textContent = 'Copy the selected password manually.';
    }
  });
  for (const radio of form.elements.visibility) radio.addEventListener('change', sync);
  form.addEventListener('reset', () => requestAnimationFrame(() => { mask(true); sync(); }));
  window.addEventListener('pagehide', () => { field.value = ''; mask(true); });
  window.addEventListener('pageshow', event => { if (event.persisted) sync(); });
  sync();
})();
