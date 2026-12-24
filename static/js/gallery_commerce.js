(() => {
  const get = id => document.getElementById('gc-' + id);
  const form = get('config');
  if (!form) return;
  const data = JSON.parse(get('data').textContent);
  const fields = form.elements;
  const picker = get('picker');
  const kind = get('kind');
  const preset = get('preset');
  let selected = new Set(data.selected);
  const layout = form.querySelector('.gc-layout');
  let pending, shown, dirty = false, docked = false;
  const actions = document.querySelector('#gallery-commerce .gc-actions');
  const heading = actions.parentElement;
  const mobile = matchMedia('(max-width:700px)');
  function positionActions() {
    if (mobile.matches) document.getElementById('gallery-commerce').append(actions);
    else heading.append(actions);
  }
  positionActions();
  mobile.addEventListener('change', positionActions);
  const group = () => data.products.filter(p => p.group === fields.price_list.value);
  const unconfirmed = () => picker?.open && pending &&
    (pending.size !== selected.size || [...pending].some(key => !selected.has(key)));
  function changed() {
    dirty = true;
    get('status').textContent = 'Unsaved changes. Preview Store uses the last saved catalog.';
  }
  const mode = fields.photo_mode;
  const photos = get('photos');
  let chosen = new Set(data.photoIds);
  mode.value = data.photoMode || 'none';
  function photoSummary() {
    fields.photo_ids.value = JSON.stringify([...chosen]);
    const manual = mode.value === 'selected';
    get('photo-count').textContent = manual ? chosen.size + ' selected' : '';
    get('photo-note').textContent = manual && !chosen.size ? 'Choose at least one photo.' :
      mode.value === 'all' ? 'New photos are included when visible and ready.' :
      manual ? 'Save a draft and preview to see your photos on products.' : 'The store will show product images only.';
    get('photo-open').textContent = manual && chosen.size ? 'Review selection' : 'Choose photos';
  }
  photoSummary();
  if (photos) {
    let draft, page, query, responseId = 0;
    const results = get('photo-results');
    function refresh() {
      get('photo-total').textContent = draft.size + ' selected';
      get('photo-done').disabled = !draft.size;
      for (const box of results.querySelectorAll('input')) box.checked = draft.has(box.value);
    }
    async function load(number) {
      const id = ++responseId;
      results.textContent = 'Loading photos…';
      get('photo-index').textContent = '';
      get('photo-prev').disabled = get('photo-next').disabled = get('photo-page').disabled = true;
      try {
        const url = new URL(location.pathname, location.origin);
        url.search = new URLSearchParams({tab:'store',catalog_photos:'1',page:number,q:query});
        const response = await fetch(url, {cache:'no-store',credentials:'same-origin'});
        if (!response.ok) throw new Error();
        const payload = await response.json();
        if (id !== responseId) return;
        page = payload.page;
        results.replaceChildren();
        for (const item of payload.items) {
          const label = document.createElement('label');
          const img = new Image();
          img.alt = '';
          img.loading = 'lazy';
          if (item.image) img.src = item.image;
          const check = document.createElement('input');
          check.type = 'checkbox';
          check.value = item.id;
          check.onchange = () => {
            if (check.checked) draft.add(item.id);
            else draft.delete(item.id);
            refresh();
          };
          label.append(img, check, item.name);
          results.append(label);
        }
        if (!payload.items.length) results.textContent = 'No visible, completed photos match.';
        results.scrollTop = 0;
        get('photo-index').textContent = page + ' / ' + payload.pages;
        get('photo-prev').disabled = page <= 1;
        get('photo-next').disabled = page >= payload.pages;
        get('photo-page').disabled = !payload.items.length;
        refresh();
      } catch {
        if (id === responseId) results.textContent = 'Unable to load photos. Try Search again.';
      }
    }
    get('photo-open').onclick = () => {
      draft = new Set(chosen);
      query = get('photo-query').value = '';
      photos.showModal();
      refresh();
      load(1);
    };
    mode.onchange = () => {
      photoSummary();
      render();
      if (mode.value === 'selected') get('photo-open').click();
    };
    get('photo-find').onclick = () => { query = get('photo-query').value; load(1); };
    get('photo-query').onkeydown = e => { if (e.key === 'Enter') get('photo-find').click(); };
    get('photo-prev').onclick = () => load(page - 1);
    get('photo-next').onclick = () => load(page + 1);
    get('photo-clear').onclick = () => { draft.clear(); refresh(); };
    get('photo-page').onclick = () => {
      for (const box of results.querySelectorAll('input')) draft.add(box.value);
      refresh();
    };
    get('photo-close').onclick = () => photos.close();
    get('photo-done').onclick = () => {
      chosen = draft;
      mode.value = 'selected';
      changed();
      photoSummary();
      render();
      photos.close();
    };
    form.addEventListener('submit', e => {
      if (mode.value === 'selected' && !chosen.size) {
        e.preventDefault();
        get('photo-open').focus();
      }
    });
  }
  function visual(p) {
    if (p.image) {
      const img = new Image();
      img.alt = '';
      img.src = p.image;
      return img;
    }
    const icon = document.createElement('i');
    const shapes = {print:'image', photo_album:'book', framed_print:'bounding-box', canvas:'easel'};
    icon.className = 'bi bi-' + (shapes[p.type] || 'image');
    icon.dataset.product = p.type;
    icon.setAttribute('aria-hidden', 'true');
    return icon;
  }
  function previewOffers(target, offers, title) {
    if (!target) return;
    target.replaceChildren();
    if (!offers.length) return;
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = title + ' · ' + offers.length + ' prices';
    details.append(summary);
    for (const p of offers) {
      const line = document.createElement('p');
      line.textContent = p.name + ' · ' + p.currency + ' ' + p.price +
        (p.previous && p.previous !== p.price ? ' (published ' + p.previous + ')' : '');
      details.append(line);
    }
    details.open = title !== 'Current selection' || offers.some(p => p.previous && p.previous !== p.price);
    target.append(details);
  }
  function previewPreset(id, target) {
    const item = data.presets.find(p => p.id === id);
    const keys = new Set(item?.products || []);
    previewOffers(target, data.products.filter(p => keys.has(p.key)), 'Preset preview');
  }
  function render() {
    const items = group().filter(p => selected.has(p.key));
    const summary = get('summary');
    summary.replaceChildren();
    get('keys').replaceChildren();
    for (const p of items) {
      const key = document.createElement('input');
      Object.assign(key, {type:'hidden', name:'products', value:p.key});
      get('keys').append(key);
      if (summary.children.length >= 3) continue;
      const card = document.createElement('div');
      const name = document.createElement('span');
      name.textContent = p.name;
      card.append(visual(p), name);
      summary.append(card);
    }
    get('count').textContent = items.length + ' selected';
    if (!items.length) {
      summary.textContent = group().length ? 'Choose products for this gallery.' :
        data.products.length ? 'Choose a price list above to load its products.' :
        'Start with a price list and print products in the studio library. Return here and refresh to see them.';
    }
    summary.classList.toggle('gc-empty', !items.length);
    const ready = get('ready');
    const tasks = [];
    if (items.some(p => p.personalized) && (mode.value === 'none' || (mode.value === 'selected' && !chosen.size))) tasks.push('choose eligible photos');
    previewOffers(get('offer-preview'), items, 'Current selection');
    if (!items.length) tasks.push('select products');
    if (!fields.allow.checked) tasks.push('include print offers');
    if (ready.dataset.access !== 'yes') tasks.push('allow client print access');
    if (ready.dataset.published !== 'yes') tasks.push('publish the gallery');
    ready.textContent = tasks.length ? 'Before publishing, ' + tasks.join(', ') + '.' : 'Print catalog settings complete. Preview saved changes before publishing.';
    const from = fields.start.value.slice(0,10);
    const to = fields.end.value.slice(0,10);
    const days = (Date.parse(to) - Date.parse(from || data.today)) / 86400000;
    get('period').textContent = to && days > 0 ? days + (days === 1 ? ' day' : ' days') :
      to ? 'Until ' + to : from ? 'From ' + from : 'No closing date';
  }
  render();
  if (!picker) return;
  function dateAfter(days) {
    const date = new Date(data.today + 'T12:00:00Z');
    date.setUTCDate(date.getUTCDate() + days);
    return date.toISOString().slice(0,10) + 'T23:59';
  }
  const sheet = get('sheet');
  get('choose').onclick = () => {
    const radios = [...sheet.querySelectorAll('input')];
    for (const radio of radios) radio.checked = radio.value === preset.value;
    if (!radios.some(r => r.checked)) radios[0].checked = true;
    const review = () => previewPreset(sheet.querySelector(':checked').value, get('sheet-preview'));
    sheet.onchange = review;
    review();
    sheet.showModal();
  };
  get('back').onclick = () => sheet.close();
  get('use').onclick = () => {
    preset.value = sheet.querySelector(':checked').value;
    sheet.close();
    apply(data.presets.find(p => p.id === preset.value), false);
  };
  function apply(item, copy) {
    if (!item) return;
    if ((dirty || unconfirmed()) && !confirm('Replace your current selection with these settings?')) return;
    fields.preset.value = copy ? '' : item.id;
    get('apply').disabled = copy;
    get('choose').textContent = copy ? 'Choose a preset' : item.name;
    fields.price_list.value = item.group;
    fields.promotion.value = item.promotion;
    selected = new Set(item.products);
    if (copy) preset.value = '';
    else {
      fields.message.value = item.message;
      fields.allow.checked = item.permission;
      fields.start.value = '';
      fields.end.value = item.days ? dateAfter(item.days) : '';
    }
    changed();
    render();
    if (docked) showPicker();
  }
  get('apply').onclick = () => apply(data.presets.find(p => p.id === preset.value), false);
  preset.onchange = () => {
    previewPreset(preset.value, get('offer-preview'));
    get('apply').disabled = !preset.value;
    get('status').textContent = preset.value ? 'Choose Apply preset to load this selection.' : '';
  };
  get('apply').disabled = !preset.value;
  if (get('copy')) get('copy').onclick = () => apply(data.copies[get('source').value], true);
  let lastGroup = fields.price_list.value;
  fields.price_list.onfocus = () => { lastGroup = fields.price_list.value; };
  fields.price_list.onchange = () => {
    if (unconfirmed() && !confirm('Replace your unconfirmed product selection?')) {
      fields.price_list.value = lastGroup;
      return;
    }
    lastGroup = fields.price_list.value;
    selected = new Set(group().map(p => p.key));
    fields.preset.value = preset.value = '';
    get('choose').textContent = 'Choose a preset';
    render();
    if (docked) showPicker();
  };
  if (preset.value) get('choose').textContent = preset.selectedOptions[0].textContent;
  fields.allow.onchange = render;
  for (const button of document.querySelectorAll('button[form="gc-config"]')) button.disabled = false;
  form.addEventListener('input', event => {
    if (!picker.contains(event.target) && event.target !== preset) {
      changed();
      if (['start','end'].includes(event.target.name)) render();
    }
  });
  const count = () => {
    const modified = unconfirmed();
    get('total').textContent = pending.size + ' selected' + (modified && docked ? ' · Choose Done to confirm' : '');
  };
  function filter() {
    const q = get('search').value.toLowerCase().trim();
    shown = group().filter(p => (!kind.value || p.kind === kind.value) && p.name.toLowerCase().includes(q));
    const list = get('items');
    list.replaceChildren();
    for (const p of shown) {
      const label = document.createElement('label');
      const info = document.createElement('span');
      const price = document.createElement('small');
      info.textContent = p.name;
      price.textContent = p.kind + ' · ' + p.currency + ' ' + p.price;
      info.append(price);
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.checked = pending.has(p.key);
      box.onchange = () => {
        if (box.checked) pending.add(p.key);
        else pending.delete(p.key);
        count();
      };
      label.append(visual(p), info, box);
      list.append(label);
    }
    if (!shown.length) list.textContent = group().length ? 'No matching products.' :
      data.products.length ? 'Choose a price list to see its products.' : 'Add print products in the studio library to begin.';
    count();
  }
  function showPicker() {
    pending = new Set(selected);
    get('search').value = '';
    kind.length = 1;
    for (const k of new Set(group().map(p => p.kind))) kind.add(new Option(k,k));
    filter();
    if (docked) {
      picker.open = true;
      layout.classList.add('gc-docked');
    } else picker.showModal();
  }
  function finish(commit) {
    if (commit) {
      selected = new Set(pending);
      render();
      changed();
    }
    picker.close();
    layout.classList.remove('gc-docked');
    get('open').focus({preventScroll:true});
  }
  get('open').onclick = () => {
    if (!picker.open) showPicker();
    get('search').focus();
  };
  picker.addEventListener('keydown', event => {
    if (event.key === 'Enter' && event.target === get('search')) event.preventDefault();
    if (event.key === 'Escape' && docked) {
      event.preventDefault();
      finish(false);
    }
  });
  // Preserve pending selections when the workspace crosses the split-view breakpoint.
  function resize(width) {
    if (docked === (width >= 890)) return;
    const wasOpen = picker.open;
    if (wasOpen) picker.close();
    docked = width >= 890;
    layout.classList.toggle('gc-docked', docked);
    if (!wasOpen) {
      if (docked) showPicker();
    } else {
      if (docked) picker.open = true;
      else picker.showModal();
      count();
    }
  }
  resize(layout.clientWidth);
  new ResizeObserver(entries => resize(entries[0].contentRect.width)).observe(layout);
  get('search').oninput = kind.onchange = filter;
  get('all').onclick = () => { shown.forEach(p => pending.add(p.key)); filter(); };
  get('clear').onclick = () => { pending.clear(); filter(); };
  get('close').onclick = () => finish(false);
  get('done').onclick = () => finish(true);
  form.addEventListener('submit', event => {
    if (unconfirmed()) {
      event.preventDefault();
      get('status').textContent = 'Choose Done to confirm your products before saving.';
      get('done').focus();
      return;
    }
    if (event.submitter?.value === 'publish' && !confirm('Publish these print products to eligible gallery clients?')) {
      event.preventDefault();
    }
  });
  document.querySelectorAll('#store-print-access form').forEach(other => {
    other.onsubmit = () => (!dirty && !unconfirmed()) || confirm('Discard unsaved changes and update the current catalog?');
  });
})();
