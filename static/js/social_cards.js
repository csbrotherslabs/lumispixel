/* Compose locally from one server-approved rendition. Never fetch a gallery original. */
(() => {
  'use strict';
  const dialog = document.getElementById('lp-social');
  if (!dialog) return;
  const form = document.getElementById('client-access-settings');
  const device = !form && document.getElementById('ss1-device');
  const open = device || form.querySelector('[data-native-share]');
  let url = device ? '' : form.querySelector('#stable-gallery-url').value;
  const find = selector => dialog.querySelector(selector);
  const all = selector => dialog.querySelectorAll(selector);
  const large = document.getElementById('lp-social-large');
  const proof = find('[data-enlarge-card]');
  const canvas = proof.querySelector('canvas');
  const download = find('[data-download-card]');
  const send = find('[data-send-card]');
  const result = find('[data-result]');
  const empty = find('[data-empty]');
  const protection = find('[data-protection]');
  const manual = find('[data-manual]');
  const endpoint = device ? '/_ss1/device/card' : '?tab=client-access&social_card=1';
  const options = {mode:'same-origin', credentials:'same-origin', redirect:'error', cache:'no-store'};
  if (device) {
    const key = location.hash.slice(1);
    history.replaceState(null, '', location.pathname);
    if (!/^[A-Za-z0-9_-]{43}$/.test(key)) {
      device.disabled = true;
      device.textContent = 'Scan the private QR code to continue';
      return;
    }
    options.headers = {'X-SS1-Device':key};
    options.credentials = 'omit';
  }
  const dirty = () => document.querySelector('#gallery-access .ca-save')?.hidden === false;
  let mode, data, file, generation = 0, drawing = 0;
  let design = 'Editorial', format = 'square';

  function compose(target, theme, story) {
    const H = story ? 1920 : 1080;
    const dark = theme === 'Cinema', gold = theme === 'Editorial';
    target.height = target.width * H / 1080;
    const c = target.getContext('2d');
    c.scale(target.width/1080, target.width/1080);
    c.fillStyle = dark ? '#151417' : gold ? '#fffaf1' : '#ffffff';
    c.fillRect(0,0,1080,H);
    const ink = dark ? '#fffaf5' : '#261910';
    const accent = dark ? '#d0b88d' : '#b78a48';
    const top = story ? 260 : 0;
    const bottom = story ? 595 : 0;
    function label(value, y, size, family, spacing, color = ink) {
      c.fillStyle = color;
      c.textAlign = 'center';
      c.textBaseline = 'middle';
      c.letterSpacing = spacing + 'px';
      const text = value.trim().replace(/\s+/g, ' ');
      do {
        c.font = size + 'px ' + family;
        size -= 2;
      } while (size >= 32 && c.measureText(text).width > 920);
      c.fillText(text, 540, y, 920);
    }
    if (gold) {
      c.strokeStyle = accent;
      c.lineWidth = 2;
      for (const pad of [26,43]) c.strokeRect(pad,pad,1080-2*pad,H-2*pad);
      c.save();
      c.translate(540, top + 111);
      for (let i=0; i<24; i++) {
        c.rotate(Math.PI/12);
        c.fillStyle = accent;
        c.fillRect(-1, 9, 2, i%2 ? 17 : 25);
      }
      c.fillRect(-136,0,80,2);
      c.fillRect(56,0,80,2);
      c.restore();
    }
    const serif = 'Georgia, "Times New Roman", serif';
    label(data.brand.toUpperCase(), top + (gold ? 188 : 145), 30, gold ? serif : 'sans-serif', 6, dark ? accent : ink);
    const width = gold ? 930 : 1000;
    const height = width * 630/1200;
    c.imageSmoothingQuality = 'high';
    c.drawImage(data.cover, (1080-width)/2, H/2-height/2-31, width, height);
    label(data.title, bottom+861, story ? 104 : 91, theme === 'Classic' ? 'sans-serif' : serif, 0);
    // Keep the clickable caption separate. Only print a public gallery short path,
    // never a device session URL, invitation, fragment or tracking parameters.
    const link = /^https?:\/\/[^/?#@]+\/g\/[a-zA-Z0-9_-]{22}\/?$/.test(url) ? url : '';
    if (link) label(link, bottom+945, 34, 'sans-serif', 0);
    label('LUMISPIXEL', bottom+(link ? 996 : 963), story ? 30 : 24, 'sans-serif', 4, dark ? accent : ink);
  }

  function select(key, value) {
    all('[data-' + key + ']').forEach(el => el.setAttribute('aria-pressed', String(el.dataset[key] === value)));
  }

  function clear() {
    generation++;
    drawing++;
    file = data = null;
    proof.hidden = download.hidden = send.hidden = true;
    protection.textContent = result.textContent = manual.value = '';
    manual.hidden = true;
    find('[data-instructions]').hidden = true;
    for (const el of [...all('canvas'), large.querySelector('canvas')]) el.width = el.width;
  }

  // Send exactly one plain-text caption. Never use the device session URL.
  function cardPayload(item) {
    return {files:[item], text:url};
  }

  function supported(payload) {
    try {
      return Boolean(navigator.share && navigator.canShare?.(payload));
    } catch {
      return false;
    }
  }

  let withCaption = false;
  function draw() {
    select('design', design);
    select('format', format);
    if (!data) return;
    const id = ++drawing;
    file = null;
    download.hidden = send.hidden = true;
    result.textContent = '';
    compose(canvas, design, format === 'story');
    proof.hidden = false;
    empty.hidden = true;
    if (!data.version) return;
    canvas.toBlob(blob => {
      if (id !== drawing) return;
      if (!blob || blob.type !== 'image/jpeg') {
        result.textContent = 'This browser cannot export JPEG cards.';
        return;
      }
      file = new File([blob], 'LumisPixel-' + design + '-' + format + '.jpg', {type:'image/jpeg'});
      download.hidden = false;
      withCaption = supported(cardPayload(file));
      send.hidden = !withCaption && !supported({files:[file]});
      send.textContent = withCaption ? 'Share card' : 'Share image only';
      const help = find('[data-instructions]');
      help.textContent = withCaption ?
        'The gallery link is included as a caption. If the app omits it, use Copy link.' :
        send.hidden ? 'Download the JPG and use Copy link to add the gallery link.' :
          'This device can share only the image. Use Copy link to add the gallery link.';
      help.hidden = false;
    }, 'image/jpeg', .94);
  }

  function ready(value, token) {
    if (token !== generation || !dialog.open || dirty()) return;
    data = value;
    find('[data-instructions]').hidden = true;
    protection.textContent = !data.version ? 'Studio preview only. Card sharing and download are disabled.' :
      data.marked ? '✓ Gallery watermark applied' : 'Saved cover · No watermark';
    all('[data-design]').forEach(el => compose(el.querySelector('canvas'), el.dataset.design, false));
    draw();
  }

  async function loadCard() {
    const token = generation;
    empty.hidden = false;
    draw();
    if (dirty()) {
      empty.textContent = 'Save or discard your access changes before creating a card.';
      return;
    }
    if (!device && (form.dataset.public !== 'yes' || !form.elements.share_gallery.checked ||
        !form.elements.show_cover.checked || form.elements.social_style.matches(':disabled'))) {
      empty.textContent = 'Cards require editing access and an active public gallery with sharing and cover enabled.';
      return;
    }
    empty.textContent = 'Preparing your card…';
    try {
      if (!device && form.querySelector('.ss-card').dataset.enabled !== 'yes') {
        empty.textContent = 'Preparing a studio example…';
        form.dispatchEvent(new CustomEvent('lp:card-example', {detail:(cover, title) => {
          if (token !== generation) return;
          if (cover) ready({cover, title, brand:dialog.dataset.studio}, token);
          else empty.textContent = 'Studio example unavailable. Check your saved cover.';
        }}));
        return;
      }
      const response = await fetch(endpoint, options);
      if (!response.ok) throw new Error();
      const {jpeg, version, title, brand, marked, path} = await response.json();
      if (device && token === generation) {
        if (!/^\/g\/[a-zA-Z0-9_-]{22}$/.test(path)) throw new Error();
        url = location.origin + path;
        find('.lp-sc-url').value = url;
        find('[data-mode=link]').disabled = false;
        find('[data-copy-card]').disabled = false;
      }
      const cover = new Image();
      cover.src = 'data:image/jpeg;base64,' + jpeg;
      await cover.decode();
      if (cover.naturalWidth !== 1200 || cover.naturalHeight !== 630 || !version) throw new Error();
      ready({cover, version, title, brand, marked}, token);
    } catch {
      if (token === generation) empty.textContent = 'Saved cover unavailable. Check sharing permissions and regenerate the preview.';
    }
  }

  function show(next) {
    clear();
    dialog.scrollTop = 0;
    mode = next;
    select('mode', mode);
    all('[data-panel]').forEach(el => el.hidden = el.dataset.panel !== mode);
    find('footer').hidden = mode === 'photo';
    send.textContent = mode === 'link' ? 'Share link' : 'Share card';
    if (mode === 'link') send.hidden = !navigator.share;
    if (mode === 'card') loadCard();
  }

  async function deliver(native) {
    if (!file || !data?.version || dirty() || !dialog.open || mode !== 'card') return;
    const token = generation, item = file;
    const check = endpoint + '&version=' + encodeURIComponent(data.version);
    download.disabled = send.disabled = true;
    try {
      const response = device ? await fetch(endpoint, {...options,
        headers:{...options.headers, 'X-SS1-Version':data.version}}) : await fetch(check, options);
      if (token !== generation || file !== item || !dialog.open) return;
      if (response.status !== 204 || dirty()) throw new Error();
      if (native) {
        try {
          await navigator.share(withCaption ? cardPayload(item) : {files:[item]});
        } catch (error) {
          if (error.name === 'AbortError' || token !== generation || item !== file) return;
          // A second attempt must be an explicit gesture with a new permission check.
          if (withCaption && supported({files:[item]})) {
            withCaption = false;
            send.textContent = 'Share image only';
            find('[data-instructions]').textContent =
              'Sharing with a caption failed. Copy the link and paste it with the image.';
          } else {
            result.textContent = 'Use Download JPG and Copy link to share manually.';
          }
        }
      } else {
        const link = document.createElement('a');
        link.href = URL.createObjectURL(item);
        link.download = item.name;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 30000);
      }
    } catch {
      if (token === generation && item === file) {
        clear();
        empty.hidden = false;
        empty.textContent = 'Could not verify this card. Reopen sharing to refresh it.';
      }
    } finally {
      download.disabled = send.disabled = false;
    }
  }

  open.hidden = false;
  open.onclick = () => {
    dialog.showModal();
    if (device) { show('card'); return; }
    show(form.dataset.public === 'yes' && form.elements.share_gallery.checked &&
      form.elements.show_cover.checked && !form.elements.social_style.matches(':disabled') ? 'card' : 'link');
  };
  dialog.addEventListener('close', clear);
  find('[data-close-card]').onclick = () => dialog.close();
  all('[data-mode]').forEach(el => el.onclick = () => show(el.dataset.mode));
  all('[data-design]').forEach(el => el.onclick = () => { design = el.dataset.design; draw(); });
  all('[data-format]').forEach(el => el.onclick = () => { format = el.dataset.format; draw(); });
  proof.onclick = () => {
    const target = large.querySelector('canvas');
    target.width = canvas.width;
    target.height = canvas.height;
    target.getContext('2d').drawImage(canvas, 0, 0);
    large.showModal();
  };
  large.querySelector('button').onclick = () => large.close();
  download.onclick = () => deliver(false);
  send.onclick = async () => {
    if (mode === 'card') return deliver(true);
    try { await navigator.share({url}); }
    catch (error) { if (error.name !== 'AbortError') result.textContent = 'Use Copy link instead.'; }
  };
  find('[data-copy-card]').onclick = async () => {
    try {
      await navigator.clipboard.writeText(url);
      result.textContent = 'Link copied';
    } catch {
      const field = mode === 'link' ? find('.lp-sc-url') : manual;
      field.value = url;
      field.hidden = false;
      field.focus();
      field.select();
      result.textContent = 'Select and copy the gallery link.';
    }
  };
  if (device) {
    find('[data-mode=link]').disabled = true;
    find('[data-copy-card]').disabled = true;
    open.click();
  }
  window.addEventListener('pagehide', () => { large.close(); dialog.close(); clear(); });
})();
