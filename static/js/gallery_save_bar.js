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
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    if (dirty() && !window.confirm('Discard your unsaved gallery changes?')) {
      event.preventDefault();
      return;
    }
    // A fresh GET also restores server values after a rejected POST.
    window.removeEventListener('beforeunload', warn);
  });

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
