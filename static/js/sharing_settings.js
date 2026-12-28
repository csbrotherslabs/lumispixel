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
    if (!controls.hidden) notes.push(mode === 'logo' ?
      'Placement example. Your studio logo will replace the label. Studio text is the fallback.' :
      'Placement example using your studio name.');
    help.textContent = notes.join(' ');
    if (controls.hidden) return;
    const sample = editor.querySelector('[data-mark-sample]');
    const opacity = fields.social_opacity.value;
    editor.querySelector('[data-mark-percent]').textContent = opacity + '%';
    const count = repeat ? Number(fields.watermark_density.value) : 1;
    sample.style.gridTemplateColumns = 'repeat(' + count + ', minmax(0,1fr))';
    sample.style.placeItems = repeat ? 'center' : ({
      bl:'end start', br:'end end', center:'center', tl:'start start', tr:'start end'
    })[fields.social_position.value];
    sample.replaceChildren();
    for (let i = 0; i < count * count; i++) {
      const text = document.createElement('span');
      text.textContent = mode === 'logo' ? 'Logo' : sample.dataset.studio;
      text.style.opacity = opacity / 100;
      text.style.fontSize = ({small:11, medium:14, large:18})[fields.social_size.value] + 'px';
      sample.append(text);
    }
  }
  form.addEventListener('input', updateMark);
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
    if (showCover && markState() !== initialMark) {
      state = 'Unsaved';
      message = 'The saved cover stays here until changes are saved and the preview is regenerated.';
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
