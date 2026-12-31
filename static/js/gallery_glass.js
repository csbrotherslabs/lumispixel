document.querySelectorAll('.lp-glass').forEach(panel => {
  const title = panel.querySelector('.glass-title');
  const dialog = panel.querySelector('dialog');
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
