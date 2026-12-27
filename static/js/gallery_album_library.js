(() => {
  const library = document.querySelector('.lp-album-library');
  if (!library) return;
  const chooser = library.querySelector('.lp-library-switch');
  const buttons = chooser.querySelectorAll('[data-layout-choice]');
  const user = library.dataset.albumUser;
  const key = 'lumispixel:albums:layout:' + user;
  function show(layout) {
    library.dataset.layout = layout;
    buttons.forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.layoutChoice === layout));
    });
  }
  try {
    if (user && localStorage.getItem(key) === 'list') show('list');
  } catch { /* Storage is optional. Keep the default grid. */ }
  buttons.forEach(button => button.addEventListener('click', () => {
    show(button.dataset.layoutChoice);
    try {
      if (user) localStorage.setItem(key, library.dataset.layout);
    } catch { /* The current page still supports switching views. */ }
  }));
  chooser.hidden = false;
})();
