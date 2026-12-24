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
  let pending, shown, dirty = false;
  const group = () => data.products.filter(p => p.group === fields.price_list.value);
  function changed() {
    dirty = true;
    get('status').textContent = 'Unsaved changes. Preview Store uses the last saved catalog.';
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
    icon.setAttribute('aria-hidden', 'true');
    return icon;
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
    get('count').textContent = items.length + ' selected · ' + group().length + ' available';
    if (!items.length) summary.textContent = group().length ? 'Choose products for this gallery.' : 'No print products in this list.';
    const ready = get('ready');
    const tasks = [];
    if (!items.length) tasks.push('select products');
    if (!fields.allow.checked) tasks.push('include print offers');
    if (ready.dataset.access !== 'yes') tasks.push('allow client print access');
    if (ready.dataset.published !== 'yes') tasks.push('publish the gallery');
    ready.textContent = tasks.length ? 'Before publishing, ' + tasks.join(', ') + '.' : 'Print catalog settings complete. Preview saved changes before publishing.';
    get('period').textContent = (fields.start.value ? 'From ' + fields.start.value.slice(0,10) : 'On publication') +
      (fields.end.value ? ' through ' + fields.end.value.slice(0,10) : ' · No closing date');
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
    if (dirty && !confirm('Replace your current selection with these settings?')) return;
    fields.preset.value = copy ? '' : item.id;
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
  }
  get('apply').onclick = () => apply(data.presets.find(p => p.id === preset.value), false);
  preset.onchange = () => {
    get('apply').disabled = !preset.value;
    get('status').textContent = preset.value ? 'Choose Apply preset to load this selection.' : '';
  };
  get('apply').disabled = !preset.value;
  if (get('copy')) get('copy').onclick = () => apply(data.copies[get('source').value], true);
  fields.price_list.onchange = () => {
    selected = new Set(group().map(p => p.key));
    fields.preset.value = preset.value = '';
    get('choose').textContent = 'Choose a preset';
    render();
  };
  if (preset.value) get('choose').textContent = preset.selectedOptions[0].textContent;
  fields.allow.onchange = render;
  for (const button of document.querySelectorAll('button[form="gc-config"]')) button.disabled = false;
  form.addEventListener('input', event => {
    if (event.target !== preset) {
      changed();
      if (['start','end'].includes(event.target.name)) render();
    }
  });
  const count = () => get('total').textContent = pending.size + ' selected';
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
    if (!shown.length) list.textContent = 'No matching products.';
    count();
  }
  get('open').onclick = () => {
    pending = new Set(selected);
    get('search').value = '';
    kind.length = 1;
    for (const k of new Set(group().map(p => p.kind))) kind.add(new Option(k,k));
    filter();
    picker.showModal();
  };
  get('search').oninput = kind.onchange = filter;
  get('all').onclick = () => { shown.forEach(p => pending.add(p.key)); filter(); };
  get('clear').onclick = () => { pending.clear(); filter(); };
  get('close').onclick = () => picker.close();
  get('done').onclick = () => {
    selected = pending;
    render();
    changed();
    picker.close();
  };
  form.addEventListener('submit', event => {
    if (event.submitter?.value === 'publish' && !confirm('Publish these print products to eligible gallery clients?')) {
      event.preventDefault();
    }
  });
  document.querySelectorAll('#store-print-access form').forEach(other => {
    other.onsubmit = () => !dirty || confirm('Discard unsaved changes and update the current catalog?');
  });
})();
