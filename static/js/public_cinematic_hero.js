/* HP3 — user-controlled story selector; no autoplay, no cloned slides. */
(() => {
  'use strict';
  const root = document.querySelector('[data-lpp-hero]');
  if (!root) return;
  const stories = [...root.querySelectorAll('[data-lpp-story]')];
  const buttons = [...root.querySelectorAll('[data-lpp-select]')];
  const prev = root.querySelector('[data-lpp-prev]');
  const next = root.querySelector('[data-lpp-next]');
  const counter = root.querySelector('[data-lpp-counter]');
  const status = root.querySelector('[data-lpp-announcement]');
  if (!stories.length || stories.length !== buttons.length || !prev || !next || !counter || !status) return;
  let active = 0;
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const clearReveal = () => stories[active].removeAttribute('data-lpp-entering');
  root.addEventListener('animationend', event => {
    if (event.animationName === 'lpp-hero-reveal' && event.target.closest('[data-lpp-story]') === stories[active]) clearReveal();
  });
  motion.addEventListener('change', () => { if (motion.matches) clearReveal(); });
  document.addEventListener('visibilitychange', () => { if (document.hidden) clearReveal(); });
  function show(index) {
    const target = (index + stories.length) % stories.length;
    if (target === active) return;
    const story = stories[target];
    const picture = story.querySelector('template[data-lpp-picture]');
    if (picture) picture.replaceWith(picture.content.cloneNode(true));
    const previous = stories[active];
    if (previous.contains(document.activeElement)) buttons[target].focus();
    previous.hidden = true;
    previous.removeAttribute('data-lpp-entering');
    story.hidden = false;
    if (!motion.matches && !document.hidden) story.setAttribute('data-lpp-entering', '');
    buttons[active].setAttribute('aria-pressed', 'false');
    buttons[target].setAttribute('aria-pressed', 'true');
    active = target;
    const number = value => String(value).padStart(2, '0');
    counter.textContent = number(active + 1) + ' / ' + number(stories.length);
    status.textContent = buttons[target].querySelector('strong').textContent + ', story ' + (target + 1) + ' of ' + stories.length;
  }
  buttons.forEach((button, i) => {
    button.addEventListener('click', () => show(i));
    button.addEventListener('keydown', event => {
      const keys = ['ArrowLeft', 'ArrowRight', 'Home', 'End'];
      if (!keys.includes(event.key)) return;
      event.preventDefault();
      const target = event.key === 'Home' ? 0 : event.key === 'End' ? stories.length - 1 :
        (i + (event.key === 'ArrowRight' ? 1 : -1) + stories.length) % stories.length;
      show(target);
      buttons[target].focus();
    });
  });
  prev.addEventListener('click', () => show(active - 1));
  next.addEventListener('click', () => show(active + 1));
  // Native touch gestures on the mobile hero only; vertical page scroll remains available.
  const mobile = window.matchMedia('(max-width: 767px)');
  const stage = root.querySelector('.lpp-hero__stage');
  let gesture = null;
  if (stage) {
    stage.addEventListener('touchstart', event => {
      gesture = null;
      if (!mobile.matches || event.touches.length !== 1 || event.target.closest('a,button,input,select,textarea')) return;
      const touch = event.touches[0];
      gesture = {x: touch.clientX, y: touch.clientY, id: touch.identifier};
    }, {passive: true});
    stage.addEventListener('touchcancel', () => { gesture = null; }, {passive: true});
    stage.addEventListener('touchend', event => {
      if (!gesture || !mobile.matches) { gesture = null; return; }
      const touch = Array.from(event.changedTouches).find(item => item.identifier === gesture.id);
      if (touch) {
        const dx = touch.clientX - gesture.x;
        const dy = touch.clientY - gesture.y;
        if (Math.abs(dx) > 55 && Math.abs(dx) > Math.abs(dy) * 1.5) show(active + (dx < 0 ? 1 : -1));
      }
      gesture = null;
    }, {passive: true});
  }
  root.querySelectorAll('[data-lpp-hero-controls]').forEach(el => { el.hidden = false; });
  root.querySelector('[data-lpp-hero-fallback]').hidden = true;
})();
