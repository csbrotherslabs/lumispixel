(() => {
  const disclosure = document.querySelector('.lp-financial-overview .lp-financial-more');
  if (!disclosure) return;
  const summary = disclosure.querySelector('summary');
  document.addEventListener('click', event => {
    if (disclosure.open && !disclosure.contains(event.target)) disclosure.open = false;
  }, true);
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && disclosure.open) {
      event.preventDefault();
      disclosure.open = false;
      summary.focus();
    }
  });
  disclosure.addEventListener('click', event => {
    if (event.target.closest('a[href]')) disclosure.open = false;
  });
})();
