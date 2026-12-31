document.querySelectorAll('.lp-glass').forEach(panel => {
  const title = panel.querySelector('.glass-title');
  const dialog = panel.querySelector('dialog');
  panel.querySelectorAll('[data-preview-action]').forEach(button => {
    button.addEventListener('click', () => panel.querySelector('.glass-preview').showModal());
  });
  const measure = () => {
    title.disabled = title.scrollHeight <= title.clientHeight + 1;
  };
  measure();
  new ResizeObserver(measure).observe(title);
  document.fonts.ready.then(measure);
  title.addEventListener('click', () => dialog.showModal());
  dialog.addEventListener('click', event => {
    if (event.target === dialog) dialog.close();
  });
});
