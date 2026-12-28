(() => {
  const form = document.querySelector('[data-sharing-settings]');
  if (!form) return;
  const image = form.querySelector('.ss-card img');
  const title = form.querySelector('[data-name]');
  const example = form.querySelector('[data-example]');
  function refresh() {
    const fields = form.elements;
    const visible = form.dataset.public === 'yes' && fields.share_gallery.checked;
    const showCover = visible && fields.show_cover.checked;
    title.textContent = visible && fields.show_title.checked ? title.dataset.name : 'LumisPixel Gallery';
    const src = (showCover && image.dataset.cover) || image.dataset.fallback;
    if (image.getAttribute('src') !== src) image.src = src;
    if (example) example.hidden = !showCover;
  }
  image.addEventListener('error', () => {
    image.dataset.cover = '';
    refresh();
  });
  form.addEventListener('change', refresh);
  window.addEventListener('pageshow', refresh);
  refresh();
})();
