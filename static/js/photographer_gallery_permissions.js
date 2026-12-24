(() => {
  const form = document.getElementById('client-access-settings');
  if (!form) return;
  const density = form.querySelector('[name=watermark_density]');
  const overlay = form.querySelector('[data-permission-watermark]');
  const output = form.querySelector('[data-density-value]');
  const labels = ['Light', 'Light–balanced', 'Balanced', 'Balanced–dense', 'Dense'];
  function refresh() {
    const none = form.querySelector('[name=watermark]:checked')?.value === 'none';
    density.disabled = none;
    overlay.hidden = none;
    overlay.dataset.watermarkDensity = density.value;
    output.textContent = none ? 'Off' : labels[Number(density.value) - 1];
    density.setAttribute('aria-valuetext', labels[Number(density.value) - 1]);
  }
  form.addEventListener('input', refresh);
  form.addEventListener('change', refresh);
  form.querySelector('[data-permissions-reset]').addEventListener('click', () => {
    if (!confirm('Reset permissions, expiration dates and watermark settings? Save changes to apply.')) return;
    const defaults = {view_gallery:true, download_images:true, download_originals:false, favorite_photos:true, comment:false, share_gallery:true, automatic_gallery_lock:false};
    Object.entries(defaults).forEach(([name, value]) => { form.elements[name].checked = value; });
    form.elements.expiration_date.value = '';
    form.elements.download_expiration.value = '';
    form.querySelector('[name=watermark][value=preview]').checked = true;
    density.value = 3;
    refresh();
    update();
  });
  refresh();
  const root = form.closest('.ca');
  if (!root) return;
  const bar = root.querySelector('.ca-save');
  const dates = root.querySelector('[data-access-dates]');
  const state = () => new URLSearchParams(new FormData(form)).toString();
  const initial = state();
  const guard = event => {
    event.preventDefault();
    event.returnValue = true;
  };
  function update() {
    const ends = name => form.elements[name].valueAsDate?.toLocaleDateString(undefined, {
      dateStyle:'medium', timeZone:'UTC'
    }) || 'No expiration';
    dates.textContent = 'Gallery · ' + ends('expiration_date') + '   /   Downloads · ' + ends('download_expiration');
    const dirty = initial !== state();
    bar.hidden = !dirty;
    bar.querySelector('[data-permissions-status]').textContent = dirty ? 'Unsaved changes' : '';
    if (dirty) window.addEventListener('beforeunload', guard);
    else window.removeEventListener('beforeunload', guard);
    root.querySelector('.ca-warning').hidden = form.elements.visibility.value !== 'public';
  }
  root.addEventListener('input', update);
  root.addEventListener('change', update);
  // Wait for the browser to restore default values before comparing the form.
  form.addEventListener('reset', () => requestAnimationFrame(() => {
    refresh();
    update();
    form.querySelector('summary').focus({preventScroll:true});
  }));
  form.addEventListener('submit', () => window.removeEventListener('beforeunload', guard));
  window.addEventListener('pageshow', update);
  form.addEventListener('invalid', () => { panel.open = true; }, true);
  const panel = root.querySelector('#ca-permissions');
  function reveal() {
    if (['#client-permissions', '#client-protection', '#client-access-settings'].includes(location.hash)) {
      panel.open = true;
      document.getElementById(location.hash.slice(1)).scrollIntoView();
    }
  }
  window.addEventListener('hashchange', reveal);
  reveal();
  update();

  const dialog = root.querySelector('#ca-dialog');
  const invite = root.querySelector('#ca-invite');
  if (dialog.showModal) {
    dialog.addEventListener('close', () => dialog.after(invite));
    root.querySelector('[data-open-invite]').addEventListener('click', event => {
      event.preventDefault();
      dialog.append(invite);
      dialog.showModal();
      invite.elements.client_name.focus();
    });
    dialog.querySelector('[data-close]').onclick = () => dialog.close();
  }

  for (const field of form.querySelectorAll('input[type=date]')) {
    const shortcuts = document.createElement('div');
    shortcuts.className = 'ca-presets';
    for (const days of [7,14,30,60,90,0]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = days ? days + 'd' : 'Clear';
      button.setAttribute('aria-label', (field.name === 'expiration_date' ? 'Gallery' : 'Download') +
        (days ? ' expiration in ' + days + ' days' : ' expiration clear'));
      button.onclick = () => {
        const today = new Date();
        field.value = days ? new Date(Date.UTC(today.getFullYear(), today.getMonth(), today.getDate()+days)).toISOString().slice(0,10) : '';
        field.dispatchEvent(new Event('change',{bubbles:true}));
      };
      shortcuts.append(button);
    }
    const label = field.closest('label');
    label.before(shortcuts);
    shortcuts.prepend(label);
  }
  const photo = root.querySelector('[data-fallback]');
  photo.addEventListener('error', () => { photo.src = photo.dataset.fallback; }, {once:true});
  const share = root.querySelector('[data-native-share]');
  if (navigator.share) {
    share.hidden = false;
    share.onclick = async () => {
      try { await navigator.share({url:document.getElementById('stable-gallery-url').value}); }
      catch (error) { if (error.name !== 'AbortError') share.textContent = 'Use Copy Link'; }
    };
  }
  for (const image of root.querySelectorAll('.lp-gallery-qr-card__preview, .lp-permission-watermark-preview')) {
    const zoom = document.createElement('button');
    zoom.type = 'button';
    zoom.className = 'ca-text';
    zoom.textContent = 'Enlarge preview';
    zoom.onclick = () => {
      const expanded = image.classList.toggle('ca-large');
      zoom.textContent = expanded ? 'Reduce preview' : 'Enlarge preview';
      zoom.setAttribute('aria-expanded', String(expanded));
    };
    image.parentElement.append(zoom);
  }
})();
