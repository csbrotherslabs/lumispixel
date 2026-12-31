// Keep native unload protection for refresh, Back, closing and external navigation.
function protectGalleryChanges(form, discard, dirty, warn) {
  const dialog = document.querySelector('.lp-gallery-leave');
  let resume;
  dialog.querySelector('[autofocus]').onclick = () => dialog.close();
  dialog.onclose = () => { if (!dialog.open) resume = null; };
  dialog.querySelector('[data-confirm-discard]').onclick = () => {
    const action = resume;
    dialog.close();
    action?.();
  };
  document.addEventListener('click', event => {
    if (event.defaultPrevented || event.button || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey || dialog.open) return;
    const button = discard.contains(event.target);
    const link = event.target.closest('a[href]');
    if (!button) {
      if (!link || link.hasAttribute('download') || (link.target && link.target !== '_self') ||
          link.origin !== location.origin || !/^https?:$/.test(link.protocol)) return;
      if (link.pathname === location.pathname && link.search === location.search &&
          link.getAttribute('href').includes('#')) return;
    }
    if (!dirty()) return;
    event.preventDefault();
    if (button && !link) {
      resume = () => form.reset();
    } else {
      const destination = link.href;
      resume = () => {
        window.removeEventListener('beforeunload', warn);
        location.assign(destination);
        // Restore the guard if another handler cancels navigation.
        setTimeout(() => {
          if (dirty()) window.addEventListener('beforeunload', warn);
        }, 0);
      };
    }
    dialog.showModal();
  });
}

document.addEventListener('DOMContentLoaded', () => {
  'use strict';
  const bar = document.querySelector('[data-gallery-save-bar]');
  if (!bar) return;
  const form = bar.closest('form');
  const edit = form.hasAttribute('data-gallery-edit-form');
  const errors = bar.hasAttribute('data-bound-errors');
  const submit = bar.querySelector('[data-gallery-submit]');
  const label = submit.querySelector('span');
  const idle = label.textContent;
  const status = bar.querySelector('[data-save-status]');
  const secondary = bar.querySelector('a');
  let busy = false;

  // Cover movement and file drops can change submitted values without typing.
  function snapshot() {
    return JSON.stringify(Array.from(new FormData(form), ([key, value]) =>
      [key, value instanceof File ? [value.name, value.size, value.name && value.lastModified] : value]));
  }
  const initial = snapshot();
  const dirty = () => errors || snapshot() !== initial;
  function warn(event) {
    event.preventDefault();
    event.returnValue = '';
  }
  function update() {
    if (busy) return;
    const changed = dirty();
    bar.hidden = edit && !changed;
    submit.disabled = bar.hidden;
    status.textContent = changed ? 'Unsaved changes' : 'New gallery';
    if (changed) window.addEventListener('beforeunload', warn);
    else window.removeEventListener('beforeunload', warn);
  }
  function align() {
    const box = bar.parentElement.getBoundingClientRect();
    bar.style.setProperty('--save-left', box.left + 'px');
    bar.style.setProperty('--save-width', box.width + 'px');
    bar.classList.add('is-floating');
  }
  new ResizeObserver(align).observe(bar.parentElement);
  window.addEventListener('resize', align);
  for (const name of ['input','change','drop','pointerup','pointercancel']) {
    form.addEventListener(name, update);
  }
  form.addEventListener('click', event => {
    if (!bar.contains(event.target)) update();
  });
  document.addEventListener('gallery:cover-preview', () => queueMicrotask(update));

  secondary.addEventListener('click', event => {
    if (busy) { event.preventDefault(); return; }
  });
  protectGalleryChanges(form, secondary, dirty, warn);

  const links = [...form.querySelectorAll('.gallery-mobile-sections a')];
  if (links.length) {
    const sections = links.map(link => document.querySelector(link.hash));
    function highlight() {
      if (!links[0].offsetWidth) return;
      const bottom = scrollY + innerHeight >= document.documentElement.scrollHeight - 2;
      let active = 0;
      sections.forEach((section, index) => {
        if (section.getBoundingClientRect().top <= 100 || bottom) active = index;
      });
      links.forEach((link, index) => {
        if (index === active) link.setAttribute('aria-current', 'location');
        else link.removeAttribute('aria-current');
      });
    }
    window.addEventListener('scroll', highlight, {passive:true});
    window.addEventListener('resize', highlight);
    highlight();
  }

  function reveal(target) {
    if (!target) return;
    const group = target.closest('.form-field, .form-section-card');
    const field = target.matches('input,select,textarea') ? target : group?.querySelector('input:not([type=hidden]),select,textarea');
    const focus = field?.getClientRects().length ? field : target;
    if (!focus.matches('input,select,textarea,button')) focus.tabIndex = -1;
    focus.scrollIntoView({block:'center'});
    focus.focus({preventScroll:true});
  }
  form.addEventListener('submit', event => {
    if (busy || (edit && !dirty())) { event.preventDefault(); return; }
    const story = form.elements.design_template?.value === 'kimono_story';
    form.querySelectorAll('[data-story-fields] input,[data-story-fields] textarea').forEach(field => {
      field.required = story;
    });
    if (!form.checkValidity()) {
      event.preventDefault();
      const invalid = form.querySelector('input:invalid, select:invalid, textarea:invalid');
      reveal(invalid);
      invalid?.reportValidity();
      return;
    }
    if (event.defaultPrevented) return;
    busy = true;
    form.setAttribute('aria-busy','true');
    submit.disabled = true;
    secondary.setAttribute('aria-disabled','true');
    label.textContent = edit ? 'Saving…' : 'Creating…';
    status.textContent = label.textContent;
    window.removeEventListener('beforeunload', warn);
  });
  window.addEventListener('pageshow', () => {
    busy = false;
    form.removeAttribute('aria-busy');
    secondary.removeAttribute('aria-disabled');
    label.textContent = idle;
    align();
    update();
  });
  align();
  update();
  if (errors) requestAnimationFrame(() => reveal(form.querySelector(
    '[aria-invalid=true], .has-error input, .has-error select, .has-error textarea, .field-error'
  ) || form.querySelector('.form-alert')));
});
