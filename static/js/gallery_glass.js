document.querySelectorAll('.lp-glass').forEach(panel => {
  const title = panel.querySelector('.glass-title');
  const dialog = panel.querySelector('dialog');
  if (!title || !dialog) return;
  const measure = () => {
    title.disabled = title.scrollWidth <= title.clientWidth + 1 && title.scrollHeight <= title.clientHeight + 1;
  };
  measure();
  new ResizeObserver(measure).observe(title);
  document.fonts.ready.then(measure);
  title.addEventListener('click', () => dialog.showModal());
  dialog.addEventListener('click', event => {
    if (event.target === dialog) dialog.close();
  });
});

document.querySelectorAll('.lp-glass .glass-description').forEach(box => {
  const copy = box.querySelector('#gallery-description');
  const toggle = box.querySelector('button');
  if (!copy || !toggle) return;
  const full = copy.textContent.trim();
  const characters = Array.from(full);
  let expanded = false;
  let lastWidth;

  function render() {
    const style = getComputedStyle(box);
    const limit = parseFloat(style.lineHeight) * Number(style.getPropertyValue('--description-lines'));
    if (!limit || !box.clientWidth) return;
    copy.textContent = full;
    toggle.hidden = true;
    const needed = box.offsetHeight > limit + 1;
    if (!needed) expanded = false;
    toggle.hidden = !needed;
    toggle.setAttribute('aria-expanded', String(expanded));
    toggle.textContent = expanded ? 'View less' : 'View more';
    if (!needed || expanded) return;

    // Fit the inline control into the final line, including at narrow widths.
    let low = 0;
    let high = characters.length;
    while (low < high) {
      const mid = Math.ceil((low + high) / 2);
      copy.textContent = characters.slice(0, mid).join('').trimEnd() + '…';
      if (box.offsetHeight <= limit + 1) low = mid;
      else high = mid - 1;
    }
    const prefix = characters.slice(0, low).join('');
    const whole = /\s/.test(characters[low]) ? prefix : prefix.replace(/\s+\S*$/, '');
    copy.textContent = (whole && prefix.length - whole.length < 24 ? whole : prefix).trimEnd() + '…';
  }

  toggle.addEventListener('click', () => {
    expanded = !expanded;
    render();
    toggle.focus({preventScroll:true});
    if (!expanded) box.scrollIntoView({block:'nearest'});
  });
  new ResizeObserver(([entry]) => {
    if (entry.contentRect.width === lastWidth) return;
    lastWidth = entry.contentRect.width;
    render();
  }).observe(box);
  matchMedia('(max-width: 767px)').addEventListener('change', render);
  document.fonts.ready.then(render);
});

document.querySelectorAll('.lp-glass .glass-controls').forEach(controls => {
  const panel = controls.parentElement;
  const hero = panel.parentElement;
  const handle = controls.querySelector('.glass-move');
  const toggle = controls.querySelector('.glass-toggle');
  const key = controls.dataset.glassKey && 'lp:glass:v1:' + controls.dataset.glassKey;
  const clamp = n => Math.max(0, Math.min(1, n));
  // Fractions of available travel survive orientation, text and viewport changes.
  let x = 0, y = 1, folded = false;
  let dx = 0, dy = 0, drag = null, moved = false;
  try {
    const saved = key && JSON.parse(localStorage.getItem(key));
    if (saved && Number.isFinite(saved.x) && Number.isFinite(saved.y)) {
      x = clamp(saved.x);
      y = clamp(saved.y);
      folded = saved.folded === true;
    }
  } catch { /* Storage is optional, including in embedded previews. */ }

  function save() {
    try {
      if (key) localStorage.setItem(key, JSON.stringify({x, y, folded}));
    } catch { /* Continue in memory. */ }
  }

  // Keep normal flow so long descriptions grow the hero and never cover the gallery.
  // Measure against the unshifted box, reserving navigation and chapter controls.
  const nav = hero.querySelector('.cp-nav');
  const topInset = hero.classList.contains('lp-sample-cover') ? 70 : 12;
  function bounds() {
    const cover = hero.getBoundingClientRect();
    const rect = panel.getBoundingClientRect();
    const left = rect.left - dx;
    const bottom = rect.bottom - dy;
    const top = nav ? nav.getBoundingClientRect().bottom + 12 :
      cover.top + topInset;
    return {
      width: Math.max(0, cover.width - 2 * (left - cover.left) - rect.width),
      height: Math.max(0, bottom - rect.height - top)
    };
  }

  function position(space = bounds()) {
    if (drag) drag.space = space;
    dx = space.width * x;
    dy = space.height * (y - 1);
    panel.style.translate = dx + 'px ' + dy + 'px';
  }

  function render() {
    panel.classList.toggle('is-folded', folded);
    toggle.setAttribute('aria-expanded', String(!folded));
    toggle.setAttribute('aria-label', (folded ? 'Expand' : 'Collapse') + ' gallery information');
    position();
  }

  controls.hidden = false;
  render();
  const observer = new ResizeObserver(() => position());
  for (const item of [hero, panel, ...hero.querySelectorAll('.cp-nav,.cp-albums')]) observer.observe(item);
  window.addEventListener('resize', () => position());

  toggle.addEventListener('click', () => {
    folded = !folded;
    render();
    // Re-expanding a tall panel can move its toggle above the sticky navigation.
    const bar = document.querySelector('.lp-gallery-nav');
    const top = bar ? Math.max(0, bar.getBoundingClientRect().bottom) : 0;
    const button = toggle.getBoundingClientRect();
    if (button.top < top || button.bottom > window.innerHeight) {
      toggle.scrollIntoView({block:'center', behavior:'instant'});
    }
    save();
  });

  handle.addEventListener('pointerdown', event => {
    if (!event.isPrimary || event.button !== 0 || drag) return;
    handle.setPointerCapture(event.pointerId);
    moved = false;
    drag = {id:event.pointerId, startX:event.clientX, startY:event.clientY, space:bounds(), x, y};
  });
  handle.addEventListener('pointermove', event => {
    if (!drag || event.pointerId !== drag.id) return;
    const across = event.clientX - drag.startX;
    const down = event.clientY - drag.startY;
    if (!moved && Math.hypot(across, down) < 4) return;
    moved = true;
    const space = drag.space;
    if (space.width) x = clamp(drag.x + across / space.width);
    if (space.height) y = clamp(drag.y + down / space.height);
    position(space);
  });
  function finish(event) {
    if (!drag || event.pointerId !== drag.id) return;
    if (event.type === 'pointerup') {
      if (moved) save();
    } else {
      x = drag.x;
      y = drag.y;
      position();
    }
    drag = null;
  }
  for (const type of ['pointerup','pointercancel','lostpointercapture']) handle.addEventListener(type, finish);

  // Single-tap alternative to dragging, including full-width phone panels.
  handle.addEventListener('click', event => {
    if (moved && event.detail) return;
    const space = bounds();
    if (space.width < 1) y = y < .5 ? 1 : 0;
    else if (space.height < 1) x = x < .5 ? 1 : 0;
    else [x, y] = [y >= .5 ? 1 : 0, x >= .5 ? 0 : 1];
    position(space);
    save();
  });
  handle.addEventListener('keydown', event => {
    if (drag || event.altKey || event.ctrlKey || event.metaKey) return;
    const space = bounds();
    const step = event.shiftKey ? 40 : 12;
    switch (event.key) {
      case 'ArrowLeft': if (space.width) x = clamp(x - step / space.width); break;
      case 'ArrowRight': if (space.width) x = clamp(x + step / space.width); break;
      case 'ArrowUp': if (space.height) y = clamp(y - step / space.height); break;
      case 'ArrowDown': if (space.height) y = clamp(y + step / space.height); break;
      case 'Home': x = 0; y = 1; break;
      default: return;
    }
    event.preventDefault();
    position(space);
    save();
  });
});
