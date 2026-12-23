(() => {
  const forms = document.querySelectorAll('.gd-form');
  for (const form of forms) {
    form.addEventListener('submit', event => {
      if (form.getAttribute('aria-busy') === 'true') {
        event.preventDefault();
        return;
      }
      form.setAttribute('aria-busy', 'true');
      form.querySelector('button').disabled = true;
      form.querySelector('.gd-busy').hidden = false;
    });
  }
  window.addEventListener('pageshow', event => {
    if (event.persisted && forms.length) window.location.reload();
  });
})();

(() => {
  const cover = document.querySelector('.oa-cover img');
  if (cover) {
    cover.addEventListener('error', () => { cover.hidden = true; });
    if (cover.complete && !cover.naturalWidth) cover.hidden = true;
  }
})();
