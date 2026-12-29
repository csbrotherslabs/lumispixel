(() => {
  const form = document.querySelector('[data-sharing-settings]');
  if (!form) return;
  const image = form.querySelector('.ss-card img');
  const title = form.querySelector('[data-name]');
  const card = image.closest('.ss-card');
  const status = form.querySelector('[data-preview-state]');
  const note = form.querySelector('[data-note]');
  const dialog = form.querySelector('.ss-dialog');
  form.querySelectorAll('.ss-thumb, [data-open-qr]').forEach(button =>
    button.addEventListener('click', () => dialog.showModal()));
  dialog.querySelector('[data-close-qr]').addEventListener('click', () => dialog.close());
  const fields = form.elements;
  const photo = fields.allow_photo_sharing;
  const saved = photo.dataset.saved === 'yes';
  let requested = saved;

  function expired(field) {
    return field?.value && field.value <= form.dataset.today;
  }

  const editor = form.querySelector('[data-social-mark]');
  const style = fields.social_style;
  function updateMark() {
    if (!editor || !style.options.length) return;
    const policy = form.querySelector('[name=watermark]:checked')?.value || 'none';
    const hasLogo = editor.dataset.logo === 'yes';
    for (const option of style.options) {
      option.disabled = (policy === 'all' && option.value !== 'inherit') ||
        (policy !== 'none' && option.value === 'none') || (!hasLogo && option.value === 'logo');
    }
    if (style.selectedOptions[0]?.disabled) style.value = 'inherit';
    const mode = style.value;
    const repeat = mode === 'repeat';
    const controls = editor.querySelector('[data-mark-controls]');
    controls.hidden = mode === 'inherit' || mode === 'none';
    editor.querySelector('[data-placement]').hidden = repeat;
    const help = editor.querySelector('#ss-mark-help');
    const notes = [];
    if (policy === 'all') notes.push('All images requires the gallery watermark.');
    if (policy === 'preview') notes.push('The gallery cover must remain watermarked.');
    if (!hasLogo && policy !== 'all') notes.push('Add a studio logo in your profile to use logo mode.');
    if (repeat) notes.push('Density follows Protection & expiration.');
    help.textContent = notes.join(' ');
    const slider = fields.social_opacity;
    editor.querySelector('[data-mark-percent]').textContent = slider.value + '%';
    slider.style.setProperty('--fill', (slider.value - 25) / .75 + '%');
  }

  const canvas = card.querySelector('canvas');
  const ctx = canvas.getContext('2d');
  const expand = card.querySelector('[data-expand]');
  const zoom = form.querySelector('.ss-zoom');
  const large = zoom.querySelector('canvas').getContext('2d');
  const W = canvas.width, H = canvas.height;
  let assets, loading = false, failed = false, pendingAssets;

  async function decode(url) {
    const img = new Image();
    img.referrerPolicy = 'no-referrer';
    img.src = url;
    await img.decode();
    return img;
  }

  async function loadAssets() {
    loading = true;
    try {
      const response = await fetch('?tab=client-access&social_editor=1', {
        mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error'
      });
      if (!response.ok) throw new Error();
      const {cover, crop, layers} = await response.json();
      const decoded = await Promise.all(Object.entries({...layers, cover}).map(
        async ([key, url]) => [key, await decode(url)]));
      assets = {...Object.fromEntries(decoded), crop};
    } catch {
      failed = true;
    }
    loading = false;
    refresh();
  }

  // A design-only example uses the same scoped studio artwork as the editor.
  form.addEventListener('lp:card-example', async event => {
    if (card.dataset.enabled === 'yes' || !editor || style.matches(':disabled') ||
        form.dataset.public !== 'yes' || !fields.share_gallery.checked || !fields.show_cover.checked) return;
    if (!assets && !failed) await (pendingAssets ??= loadAssets());
    if (!assets || markState() !== initialMark) {
      event.detail(null);
      return;
    }
    drawCover();
    drawMark();
    event.detail(canvas, title.textContent);
  });

  function drawCover() {
    const {cover, crop} = assets;
    const w = cover.naturalWidth, h = cover.naturalHeight;
    const x = Math.max(0, Math.min(1, crop.x / 100));
    const y = Math.max(0, Math.min(1, crop.y / 100));
    const scale = crop.fit === 'contain' ? Math.min(W/w, H/h) :
      Math.max(W/w, H/h) * Math.max(1, Math.min(3, crop.zoom / 100));
    ctx.globalAlpha = 1;
    ctx.fillStyle = '#181818';
    ctx.fillRect(0, 0, W, H);
    ctx.drawImage(cover, (W-w*scale)*x, (H-h*scale)*y, w*scale, h*scale);
  }

  function drawMark() {
    const mode = style.value;
    const density = Number(fields.watermark_density.value);
    if (mode === 'none') return;
    if (mode === 'inherit') {
      if (fields.watermark.value !== 'none') ctx.drawImage(assets[density], 0, 0);
      return;
    }
    const size = fields.social_size.value;
    const logo = mode === 'logo' && assets.logo;
    const layer = logo || assets[size];
    const rows = mode === 'repeat' ? density : 1;
    const cols = Math.min(rows, Math.max(1, Math.floor(W / (layer.width + 12))));
    const bound = logo ? ({small:.75, medium:1, large:1.4})[size] / 1.4 : 1;
    const scale = Math.min(bound, W*.93/cols/layer.width, H*.93/rows/layer.height);
    const w = Math.round(layer.width*scale), h = Math.round(layer.height*scale);
    const pos = fields.social_position.value;
    ctx.globalAlpha = fields.social_opacity.value / 100;
    if (mode !== 'repeat' && pos !== 'center') {
      const margin = Math.min(Math.round(H*.035), Math.floor((W-w)/2), Math.floor((H-h)/2));
      ctx.drawImage(layer, pos.endsWith('l') ? margin : W-w-margin,
        pos.startsWith('t') ? margin : H-h-margin, w, h);
      return;
    }
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        ctx.drawImage(layer, Math.round((c+.5)*W/cols-w/2), Math.round((r+.5)*H/rows-h/2), w, h);
      }
    }
  }

  function enlarge() {
    large.drawImage(canvas.hidden ? image : canvas, 0, 0, W, H);
  }
  expand.addEventListener('click', () => {
    enlarge();
    zoom.showModal();
  });
  zoom.querySelector('button').addEventListener('click', () => zoom.close());
  editor?.addEventListener('toggle', refresh);
  form.addEventListener('input', event => {
    if (event.target === fields.social_opacity || event.target === fields.watermark_density) refresh();
  });
  let initialMark;
  const markState = () => ['watermark', 'watermark_density', 'social_style', 'social_size',
    'social_position', 'social_opacity'].map(key => fields[key]?.value).join('|');

  function refresh() {
    updateMark();
    initialMark ??= markState();
    const sharing = fields.share_gallery.checked;
    fields.show_title.disabled = fields.show_cover.disabled = !sharing;
    const visible = form.dataset.public === 'yes' && sharing &&
      (!fields.visibility || fields.visibility.value === 'public') && !expired(fields.expiration_date);
    const showCover = visible && fields.show_cover.checked;
    title.textContent = visible && fields.show_title.checked ? title.dataset.name : 'LumisPixel Gallery';
    if (showCover && image.dataset.cover && !image.hasAttribute('src')) image.src = image.dataset.cover;
    image.hidden = !(showCover && image.dataset.cover && image.complete && image.naturalWidth);
    const example = card.dataset.enabled !== 'yes' || (showCover && card.dataset.example === 'yes');
    let state = 'Ready';
    let message = 'Preview appearance varies by app.';
    if (!sharing) {
      state = 'Off';
      message = 'Gallery sharing is turned off.';
    } else if (!visible) {
      state = 'Restricted';
      message = 'Only active public galleries can show custom previews.';
    } else if (showCover && !image.dataset.cover) {
      state = 'Fallback';
      message = 'Cover unavailable. Showing LumisPixel artwork.';
    } else if (example) {
      state = 'Example';
      message = 'This is a studio preview. Shared links may use LumisPixel artwork.';
    } else if (showCover && image.hidden) {
      state = 'Loading';
      message = 'Loading the gallery cover…';
    } else if (Array.from([fields.share_gallery, fields.show_title, fields.show_cover])
      .some(field => field.checked !== field.defaultChecked)) {
      state = 'Unsaved';
      message = 'Save changes to apply these settings.';
    }
    const changed = markState() !== initialMark;
    const editing = showCover && editor && !style.matches(":disabled") && (editor.open || changed);
    if (editing && !assets && !loading && !failed) pendingAssets ??= loadAssets();
    canvas.hidden = !(editing && assets);
    if (!canvas.hidden) {
      drawCover();
      drawMark();
      state = changed || state === 'Unsaved' ? 'Unsaved' : 'Live preview';
      message = style.value === 'logo' && !assets.logo ?
        'Logo unavailable. Showing studio text.' : 'Studio preview. Shared covers update after saving and regeneration.';
    } else if (editing) {
      state = failed ? 'Unavailable' : 'Loading';
      message = failed ? 'Live preview unavailable. Showing the saved preview.' : 'Preparing live preview…';
    }
    expand.hidden = canvas.hidden && image.hidden;
    if (zoom.open) {
      if (expand.hidden) zoom.close();
      else enlarge();
    }
    status.dataset.ready = String(state === 'Ready');
    status.textContent = state;
    note.textContent = message;
    if (fields.download_images) {
      photo.disabled = !fields.download_images.checked || !!expired(fields.download_expiration);
      photo.checked = !photo.disabled && requested;
    }
    const mark = form.querySelector('[name=watermark]:checked');
    if (mark) form.querySelector('[data-sharing-watermark]').textContent = mark.parentElement.textContent.trim();
  }
  image.addEventListener('load', refresh);
  image.addEventListener('error', () => {
    image.dataset.cover = '';
    refresh();
  });
  form.addEventListener('change', event => {
    if (event.target === photo) requested = photo.checked;
    refresh();
  });
  form.addEventListener('reset', () => {
    requested = saved;
    requestAnimationFrame(refresh);
  });
  document.querySelectorAll('[name=visibility][form=client-access-settings]')
    .forEach(field => field.addEventListener('change', refresh));
  window.addEventListener('pageshow', refresh);
  refresh();
})();
