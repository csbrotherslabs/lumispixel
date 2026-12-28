(() => {
  const form = document.querySelector('[data-sharing-settings]');
  if (!form) return;
  const image = form.querySelector('.ss-card img');
  const title = form.querySelector('[data-name]');
  const example = form.querySelector('[data-example]');
  const fields = form.elements;
  const photo = fields.allow_photo_sharing;
  const saved = photo.dataset.saved === 'yes';
  let requested = saved;

  function expired(field) {
    return field?.value && field.value <= form.dataset.today;
  }

  function refresh() {
    const visible = form.dataset.public === 'yes' && fields.share_gallery.checked &&
      (!fields.visibility || fields.visibility.value === 'public') &&
      (!fields.view_gallery || fields.view_gallery.checked) && !expired(fields.expiration_date);
    const showCover = visible && fields.show_cover.checked;
    title.textContent = visible && fields.show_title.checked ? title.dataset.name : 'LumisPixel Gallery';
    const src = (showCover && image.dataset.cover) || image.dataset.fallback;
    if (image.getAttribute('src') !== src) image.src = src;
    if (example) example.hidden = !showCover;
    if (fields.download_images) {
      photo.disabled = !fields.download_images.checked || !!expired(fields.download_expiration);
      photo.checked = !photo.disabled && requested;
    }
    const mark = form.querySelector('[name=watermark]:checked');
    if (mark) form.querySelector('[data-sharing-watermark]').textContent = mark.parentElement.textContent.trim();
  }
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
