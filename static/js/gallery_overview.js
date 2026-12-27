(() => {
  const image = document.querySelector('[data-gallery-cover]');
  if (image) {
    const {x, y, zoom, fit} = image.dataset;
    image.style.objectFit = fit === 'contain' ? 'contain' : 'cover';
    image.style.objectPosition = image.style.transformOrigin = x + '% ' + y + '%';
    if (fit !== 'contain') image.style.transform = 'scale(' + Number(zoom) / 100 + ')';
    const unavailable = () => {
      image.hidden = true;
      image.parentElement.querySelector('[data-cover-placeholder]').textContent = 'Cover preview unavailable';
    };
    image.addEventListener('error', unavailable);
    if (image.complete && !image.naturalWidth) unavailable();
  }

  const toggle = document.querySelector('[data-gallery-sections]');
  if (toggle) {
    const nav = toggle.parentElement;
    toggle.hidden = false;
    nav.classList.add('is-ready');
    const setOpen = open => {
      toggle.setAttribute('aria-expanded', String(open));
      nav.classList.toggle('is-open', open);
    };
    toggle.addEventListener('click', () => setOpen(!nav.classList.contains('is-open')));
    nav.addEventListener('keydown', event => {
      if (event.key === 'Escape' && nav.classList.contains('is-open')) {
        setOpen(false);
        toggle.focus();
      }
    });
    document.addEventListener('click', event => {
      if (!nav.contains(event.target)) setOpen(false);
    });
    nav.addEventListener('focusout', event => {
      if (event.relatedTarget && !nav.contains(event.relatedTarget)) setOpen(false);
    });
  }

  const team = document.getElementById('gallery-team-assignments');
  const opener = document.querySelector('[data-team-open]');
  if (!team || !opener || !window.HTMLDialogElement) return;
  const drawer = document.createElement('dialog');
  drawer.className = 'lp-go-drawer';
  drawer.setAttribute('aria-labelledby', 'gallery-team-title');
  team.before(drawer);
  drawer.append(team);
  const cancel = team.querySelector('[data-team-close]');
  cancel.hidden = false;
  cancel.addEventListener('click', () => drawer.close());
  drawer.addEventListener('close', () => {
    team.querySelector('form').reset();
    opener.focus();
  });
  opener.setAttribute('aria-haspopup', 'dialog');
  opener.addEventListener('click', event => {
    event.preventDefault();
    drawer.showModal();
  });
  if (location.hash === opener.hash) drawer.showModal();
})();

// Keep the initial gallery request independent of settings and activity reads.
(() => {
  const downloads = document.querySelector('[data-overview-downloads]');
  const activity = document.querySelector('[data-overview-activity]');
  if (!downloads || !activity) return;
  async function loadDetails() {
    try {
      const response = await fetch('?tab=overview&detail=delivery-activity', {
        mode: 'same-origin', redirect: 'error', cache: 'no-store'
      });
      if (!response.ok) return;
      const data = await response.json();
      const rows = data.activity.map(event => {
        const row = document.createElement('li');
        const date = document.createElement('small');
        date.textContent = event.date;
        row.append(event.label, ' ', date);
        return row;
      });
      downloads.textContent = data.downloads == null ? 'Not configured' : data.downloads ? 'Enabled' : 'Disabled';
      if (rows.length) activity.replaceChildren(...rows);
    } catch {
      // Keep the settings link and gallery timestamps available offline.
    }
  }
  if (!('IntersectionObserver' in window)) return void loadDetails();
  const observer = new IntersectionObserver(entries => {
    if (!entries.some(entry => entry.isIntersecting)) return;
    observer.disconnect();
    loadDetails();
  });
  observer.observe(downloads);
  observer.observe(activity);
})();
