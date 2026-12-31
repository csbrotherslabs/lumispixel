/* Private preview has no export URLs, invitation token or persistent activity. */
(() => {
  'use strict';
  const viewer = document.querySelector('[data-preview-viewer]');
  if (!viewer) return;
  const cards = [...document.querySelectorAll('[data-client-photo]')];
  const current = () => document.getElementById('photo-' + viewer.dataset.selectedPhoto);
  const mine = new Map();
  const filters = [...document.querySelectorAll('#le-activities a')];
  let filter = '';
  function notice(message) {
    document.querySelectorAll('[data-preview-message]').forEach(node => {
      node.textContent = 'Preview mode · ' + message;
    });
  }
  function applyFilter() {
    let visible = 0;
    for (const card of cards) {
      card.hidden = !!filter && !mine.get(filter)?.has(card);
      if (!card.hidden) visible++;
    }
    notice(visible || !filter ? 'Actions are simulated and reset on navigation.' :
      'No matches on this page. Choose Clear to see all photos.');
  }
  for (const link of filters) {
    link.addEventListener('click', event => {
      event.preventDefault();
      filter = link.querySelector('[data-mine]')?.dataset.mine || '';
      filters.forEach(item => item.removeAttribute('aria-current'));
      if (filter) link.setAttribute('aria-current', 'page');
      applyFilter();
    });
  }
  function record(card, kind, add = true) {
    if (!card) return;
    if (!mine.has(kind)) mine.set(kind, new Set());
    const set = mine.get(kind);
    if (add) set.add(card);
    else set.delete(card);
    const counter = document.querySelector('[data-mine="' + kind + '"]');
    if (counter) counter.textContent = set.size;
    if (filter === kind) applyFilter();
  }
  function favorite(card, force) {
    const form = card.querySelector('[data-preview-favorite]');
    if (!form) return;
    const on = force || card.dataset.favorite !== 'true';
    const button = form.querySelector('button');
    const count = form.querySelector('[data-favorite-count]');
    count.dataset.base ??= count.textContent;
    count.textContent = Number(count.dataset.base) + Number(on);
    card.dataset.favorite = String(on);
    card.classList.toggle('is-favorite', on);
    button.setAttribute('aria-pressed', String(on));
    button.setAttribute('aria-label', on ? 'Remove favorite' : 'Favorite photo');
    form.querySelector('svg').classList.toggle('is-filled', on);
    record(card, 'favorites', on);
    document.dispatchEvent(new CustomEvent('lumispixel:favorite-changed', {detail:{photo:card, favorited:on}}));
  }
  for (const card of cards) {
    if (!card.querySelector('[data-comment-toggle]')) continue;
    const panel = document.createElement('div');
    panel.hidden = true;
    panel.dataset.commentPanel = '';
    panel.innerHTML = '<div data-comment-thread><p>Preview comments are private to this page.</p></div>' +
      '<form method="dialog" data-comment-form data-preview-comment><textarea aria-label="Preview comment" required maxlength="2000"></textarea><button type="submit">Send</button></form>';
    card.append(panel);
  }
  window.addEventListener('submit', event => {
    const form = event.target;
    if (!form.matches('[data-preview-favorite],[data-preview-comment]')) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (form.hasAttribute('data-preview-favorite')) return favorite(form.closest('[data-client-photo]'));
    const card = current();
    const input = form.querySelector('textarea');
    if (!card || !input.value.trim()) return;
    const text = document.createElement('p');
    text.textContent = 'You · ' + input.value.trim();
    form.previousElementSibling.append(text);
    input.value = '';
    const count = card.querySelector('[data-comment-count]');
    count.textContent = Number(count.textContent) + 1;
    record(card, 'comments');
    document.dispatchEvent(new CustomEvent('lumispixel:comment-submitted', {detail:{photo:card}}));
  }, true);
  viewer.addEventListener('lp:photo-selection', () => record(current(), 'views'));
  viewer.addEventListener('lp:preview-batch', ({detail:{kind, cards}}) => {
    for (const card of cards) {
      if (kind === 'favorites') favorite(card, true);
      else record(card, kind);
    }
  });
  const sheet = document.querySelector('[data-preview-sheet]');
  let sharedCard;
  sheet.addEventListener('close', () => {
    if (sheet.returnValue !== 'cancel') {
      if (sharedCard) record(sharedCard, 'shares');
      notice(sheet.returnValue === 'copy' ? 'Copy simulated. Clipboard unchanged.' : 'Share simulated. Nothing sent.');
    }
    sharedCard = null;
  });
  window.addEventListener('click', event => {
    const action = event.target.closest('[data-preview-action],[data-viewer-share],[data-photo-download],[data-viewer-download],[data-viewer-original]');
    if (!action) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const extra = action.dataset.previewAction;
    const share = action.hasAttribute('data-viewer-share');
    if (share || extra === 'Share gallery') {
      sharedCard = share ? current() : null;
      const title = share ? 'Share photo' : 'Share gallery';
      sheet.querySelector('h2').textContent = title;
      sheet.querySelector('[value=share]').textContent = title;
      sheet.returnValue = 'cancel';
      sheet.showModal();
      return;
    }
    if (!extra) record(action.closest('[data-client-photo]') || current(), 'downloads');
    const menu = action.closest('details');
    if (menu) menu.open = false;
    notice((extra || 'Download') + ' simulated. No changes saved.');
  }, true);
})();
