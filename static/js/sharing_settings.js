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

  function refresh() {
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
