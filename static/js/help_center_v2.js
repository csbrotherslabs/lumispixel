(() => {
  const form = document.querySelector('[data-hc2-form]');
  if (!form) return;
  const drop = form.querySelector('[data-hc2-drop]');
  const input = drop.querySelector('input[type=file]');
  const filename = drop.querySelector('[data-hc2-filename]');
  const remove = drop.querySelector('[data-hc2-remove]');
  const preview = drop.querySelector('[data-hc4-preview]');
  let previewUrl;
  function clearPreview() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = undefined;
    if (preview) { preview.hidden = true; preview.removeAttribute('src'); }
  }
  function sync() {
    clearPreview();
    const file = input.files[0];
    filename.textContent = file ? file.name + (file.size > 10 * 1024 * 1024 ? ' — exceeds the 10 MB limit' : '') : '';
    if (preview && file && file.size <= 10 * 1024 * 1024 &&
        /^(image\/jpeg|image\/png|image\/webp|image\/gif)$/.test(file.type)) {
      previewUrl = URL.createObjectURL(file);
      preview.src = previewUrl;
      preview.hidden = false;
    }
    filename.hidden = !file;
    remove.hidden = !file;
    input.setCustomValidity(file && file.size > 10 * 1024 * 1024 ? 'Choose a file no larger than 10 MB.' : '');
  }
  input.addEventListener('change', sync);
  remove.addEventListener('click', () => { input.value = ''; sync(); input.focus(); });
  for (const type of ['dragover','dragleave','drop']) drop.addEventListener(type, event => {
    event.preventDefault();
    drop.classList.toggle('is-dragover', type === 'dragover');
    if (type !== 'drop') return;
    const files = event.dataTransfer?.files;
    if (!files?.length) return;
    if (files.length > 1) {
      filename.hidden = false;
      filename.textContent = 'Choose one attachment at a time.';
      return;
    }
    try { const transfer = new DataTransfer(); transfer.items.add(files[0]); input.files = transfer.files; sync(); }
    catch { filename.hidden = false; filename.textContent = 'Use the file chooser to add your attachment.'; }
  });
  const submit = form.querySelector('button[type=submit]');
  const idleContent = submit.innerHTML;
  form.addEventListener('submit', () => { submit.disabled = true; submit.textContent = submit.dataset.idleLabel ? 'Sending…' : 'Submitting…'; });
  window.addEventListener('pagehide', clearPreview);
  window.addEventListener('pageshow', () => { submit.disabled = false; submit.innerHTML = idleContent; sync(); });
})();