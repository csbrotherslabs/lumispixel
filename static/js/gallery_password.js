(() => {
  'use strict';
  const panel = document.querySelector('.gp-panel');
  if (!panel) return;
  const field = panel.querySelector('.gp-field input');
  const show = panel.querySelector('[data-gp-show]');
  const mask = hidden => {
    field.type = hidden ? 'password' : 'text';
    const action = hidden ? 'Show' : 'Hide';
    if (show.querySelector('svg')) show.setAttribute('aria-label', action + ' password');
    else show.textContent = action;
  };
  show.hidden = false;
  show.addEventListener('click', () => mask(field.type !== 'password'));
  if (!panel.hasAttribute('data-password-editor')) return;

  const form = field.form;
  const saved = panel.dataset.saved === 'yes';
  const status = panel.querySelector('[data-gp-status]');
  const copy = panel.querySelector('[data-gp-copy]');
  const edit = panel.querySelector('[data-gp-editor]');
  const change = panel.querySelector('[data-gp-change]');
  const auto = panel.querySelector('[data-gp-auto]');
  const custom = panel.querySelector('[data-gp-custom]');
  const regenerate = panel.querySelector('[data-gp-generate]');
  const help = panel.querySelector('#gp-help');
  const bar = panel.closest('.ca')?.querySelector('.ca-save');
  if (bar && 'IntersectionObserver' in window) {
    new IntersectionObserver(([entry]) => {
      bar.classList.toggle('gp-inline-visible', entry.isIntersecting && entry.intersectionRatio >= .95);
    }, {threshold: .95}).observe(panel.querySelector('.gp-buttons'));
  }

  function changed() {
    const required = !field.disabled && (field.value.trim() !== field.value || field.value.length < 15);
    field.setCustomValidity(required ? 'Use 15–128 characters without leading or trailing spaces.' : '');
    copy.disabled = !field.value;
    status.dataset.state = field.disabled ? 'active' : required ? 'required' : 'pending';
    status.textContent = field.disabled ? 'Password active' : required ? 'Password required' : 'Pending save';
    help.textContent = (required ? 'Use 15–128 characters. ' : '') +
      'Copy the password before saving. Share it separately.' +
      (saved ? ' Saving a new password ends previous access.' : '');
  }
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
  }
  function mode(generated) {
    auto.setAttribute('aria-pressed', String(generated));
    custom.setAttribute('aria-pressed', String(!generated));
    regenerate.hidden = !generated;
    field.readOnly = generated;
    field.required = !generated;
    if (generated) generate();
    else {
      replace('');
      field.focus();
    }
  }
  function sync(editing = false) {
    panel.hidden = form.elements.visibility.value !== 'password';
    field.disabled = edit.hidden = panel.hidden || (saved && !editing);
    change.hidden = !edit.hidden;
    field.required = false;
    if (field.disabled) {
      field.value = '';
      mask(true);
      changed();
    } else mode(true);
  }
  field.addEventListener('input', changed);
  regenerate.addEventListener('click', generate);
  change.addEventListener('click', () => { sync(true); auto.focus(); });
  auto.addEventListener('click', () => { if (!field.readOnly) mode(true); });
  custom.addEventListener('click', () => { if (field.readOnly) mode(false); });
  copy.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(field.value);
      help.textContent = 'Password copied. Share it separately.';
    } catch {
      mask(false);
      field.select();
      help.textContent = 'Copy the selected password manually.';
    }
  });
  for (const radio of form.elements.visibility) radio.addEventListener('change', () => sync());
  form.addEventListener('reset', () => requestAnimationFrame(() => { mask(true); sync(); }));
  window.addEventListener('pagehide', () => { field.value = ''; mask(true); });
  window.addEventListener('pageshow', event => { if (event.persisted) sync(); });
  sync();
})();
