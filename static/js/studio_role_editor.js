(() => {
  const form = document.querySelector('[data-role-editor]');
  if (!form) return;
  const selects = Array.from(form.querySelectorAll('[data-permission]'));
  const count = form.querySelector('[data-permission-count]');
  const refresh = () => {
    count.textContent = selects.filter(select => select.value !== 'none').length + ' of ' + selects.length + ' enabled';
  };
  selects.forEach(select => select.addEventListener('change', refresh));
  form.querySelector('[data-permission-reset]').addEventListener('click', () => {
    selects.forEach(select => { select.value = 'none'; });
    refresh();
  });
  refresh();
})();
