(() => {
  document.querySelectorAll('[data-semantic-client]').forEach(section => {
    const form = section.querySelector('[data-semantic-client-form]');
    const input = form.elements.q;
    const status = section.querySelector('[data-semantic-status]');
    const results = section.querySelector('[data-semantic-results]');
    const submit = section.querySelector('[data-semantic-submit]');
    const clear = section.querySelector('[data-semantic-clear]');
    const preview = section.querySelector('[data-semantic-preview]');
    const previewImage = section.querySelector('[data-semantic-preview-image]');
    const caption = section.querySelector('[data-semantic-preview-caption]');
    let controller;
    let generation = 0;
    let lastTrigger;
    let returningFocus = false;

    const toggle = section.querySelector('[data-semantic-toggle]');
    const panel = section.querySelector('[data-semantic-panel]');
    const viewAll = section.querySelector('[data-semantic-view-all]');
    const heading = section.querySelector('[data-semantic-heading]');
    // Fixed controls use layout viewport coordinates. The keyboard can
    // leave only part of that viewport visible.
    const viewport = window.visualViewport;
    const bars = document.querySelectorAll('.lp-gallery-nav, [data-engagement-toolbar], .cp-browser > header');
    let frame;
    function fitSearch() {
      frame = 0;
      if (form.hidden) return;
      const top = viewport?.offsetTop ?? 0;
      const bottom = top + (viewport?.height ?? window.innerHeight);
      let edge = top;
      for (const bar of bars) {
        const style = getComputedStyle(bar);
        if (style.position !== 'sticky' && style.position !== 'fixed') continue;
        const rect = bar.getBoundingClientRect();
        if (rect.height && rect.top <= Math.max(edge, parseFloat(style.top) || 0) + 1) {
          edge = Math.max(edge, rect.bottom);
        }
      }
      section.style.setProperty('--keyboard-inset', Math.max(0, window.innerHeight - bottom) + 'px');
      section.style.setProperty('--search-room', `calc(${bottom}px - max(${edge}px, env(safe-area-inset-top, 0px)))`);
      // Let the heading scroll away when there isn't room for a result row.
      section.toggleAttribute('data-short-search', bottom - edge < 320);
    }
    const scheduleFit = () => {
      if (!form.hidden && !frame) frame = requestAnimationFrame(fitSearch);
    };
    const observer = new ResizeObserver(scheduleFit);
    bars.forEach(bar => observer.observe(bar));
    for (const target of [window, viewport]) {
      target?.addEventListener('resize', scheduleFit);
      target?.addEventListener('scroll', scheduleFit, {passive:true});
    }

    const setResultMode = () => {
      const rows = Array.from(results.children);
      rows.forEach((row, index) => { row.hidden = index >= 10; });
      heading.textContent = rows.length ? `Top ${Math.min(10, rows.length)} matches` : 'AI photo search';
      viewAll.hidden = !rows.length;
    };
    const syncControls = () => {
      clear.hidden = !input.value && !status.textContent;
      submit.disabled = results.getAttribute('aria-busy') === 'true' ||
        input.value.trim().length < input.minLength;
    };
    let hoverTimer;
    const openSearch = (focus = false) => {
      clearTimeout(hoverTimer);
      syncControls();
      section.classList.add('is-open'); form.hidden = false;
      toggle.setAttribute('aria-expanded', 'true');
      if (status.textContent || results.children.length) panel.hidden = false;
      if (focus) input.focus();
      scheduleFit();
    };
    const closeSearch = (focus = false) => {
      clearTimeout(hoverTimer);
      section.classList.remove('is-open'); form.hidden = true; panel.hidden = true;
      section.style.removeProperty('--keyboard-inset');
      toggle.setAttribute('aria-expanded', 'false');
      if (focus) { returningFocus = true; toggle.focus(); returningFocus = false; }
    };
    section.addEventListener('pointerenter', event => {
      // Keep the sparkle under the pointer through a click. Only preview an
      // empty form on hover so a click cannot resubmit a previous query.
      if (event.pointerType === 'mouse' && form.hidden && !input.value) {
        hoverTimer = setTimeout(() => openSearch(), 200);
      }
    });
    toggle.addEventListener('pointerdown', () => clearTimeout(hoverTimer));
    section.addEventListener('pointerleave', () => {
      clearTimeout(hoverTimer);
      if (!section.contains(document.activeElement) && !input.value && !status.textContent) closeSearch();
    });
    // Keep the touch target stable until click. Expanding on pointer focus
    // can move the icon between the emulated mouse down and up events.
    toggle.addEventListener('focus', () => {
      if (!returningFocus && toggle.matches(':focus-visible')) openSearch(true);
    });
    toggle.addEventListener('click', () => openSearch(true));
    form.addEventListener('click', event => {
      if (event.target === form || event.target.closest('.lp-semantic-client__input-icon')) input.focus();
    });
    section.querySelector('[data-semantic-dismiss]').addEventListener('click', () => closeSearch(true));
    section.addEventListener('keydown', event => {
      if (event.key === 'Escape' && !preview.open) { event.preventDefault(); closeSearch(true); }
    });
    document.addEventListener('pointerdown', event => {
      if (!section.contains(event.target) && !preview.open) closeSearch();
    });
    const closePreview = () => preview.close();
    section.querySelector('[data-semantic-close]').addEventListener('click', closePreview);
    preview.addEventListener('click', event => { if (event.target === preview) closePreview(); });
    preview.addEventListener('close', () => {
      previewImage.removeAttribute('src');
      lastTrigger?.focus();
    });
    const setBusy = busy => {
      results.setAttribute('aria-busy', String(busy));
      submit.setAttribute('aria-busy', String(busy));
      syncControls();
      submit.setAttribute('aria-label', busy ? 'Searching…' : 'Search photos');
      submit.title = busy ? 'Searching…' : 'Search photos';
    };
    input.addEventListener('input', syncControls);
    clear.addEventListener('click', () => {
      generation += 1;
      controller?.abort();
      form.reset();
      results.replaceChildren();
      setResultMode();
      results.hidden = true;
      status.textContent = '';
      panel.hidden = true;
      clear.hidden = true;
      setBusy(false);
      input.focus();
    });
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (submit.disabled) return;
      input.value = input.value.trim();
      if (!form.reportValidity()) return;
      openSearch(); panel.hidden = false;
      panel.scrollTop = 0;
      if (matchMedia('(pointer: coarse)').matches && document.activeElement === input) {
        panel.querySelector('[data-semantic-dismiss]').focus({preventScroll:true});
      }
      const query = input.value;
      const resultsUrl = new URL(viewAll.getAttribute('href'), window.location.href);
      resultsUrl.searchParams.set('q', query);
      viewAll.href = resultsUrl.href;
      const current = ++generation;
      controller?.abort();
      controller = new AbortController();
      results.replaceChildren();
      setResultMode();
      results.hidden = true;
      clear.hidden = false;
      status.textContent = 'Finding photos… The first search may take a little longer.';
      setBusy(true);
      try {
        const url = new URL(form.dataset.searchUrl, window.location.href);
        url.searchParams.set('q', query);
        const response = await fetch(url, {
          credentials: 'same-origin', cache: 'no-store',
          headers: {Accept: 'application/json'}, signal: controller.signal,
        });
        if (!response.ok || response.redirected) {
          throw new Error([403, 404].includes(response.status) ? 'access' : 'unavailable');
        }
        const payload = await response.json();
        if (current !== generation) return;
        if (!Array.isArray(payload.results)) throw new Error('unavailable');
        const fragment = document.createDocumentFragment();
        // Append in API order; neither photo IDs nor gallery order determine rank.
        payload.results.forEach((item, index) => {
          if (!item.thumbnail_url) return;
          const row = document.createElement('li');
          row.dataset.photoId = String(item.photo_id);
          const button = document.createElement('button');
          button.type = 'button';
          button.className = 'lp-semantic-client__result';
          button.setAttribute('aria-label', `View result ${index + 1} for ${query}`);
          const image = document.createElement('img');
          image.src = item.thumbnail_url;
          image.alt = `Search result ${index + 1}`;
          image.loading = 'lazy';
          image.decoding = 'async';
          const label = document.createElement('span');
          label.textContent = String(index + 1);
          label.className = 'lp-semantic-client__rank';
          const media = document.createElement('span');
          media.className = 'lp-gallery-watermark-media';
          media.append(image);
          const watermark = section.querySelector('[data-semantic-watermark]');
          if (watermark) media.append(watermark.content.cloneNode(true));
          button.append(media, label);
          button.addEventListener('click', () => {
            lastTrigger = button;
            previewImage.src = item.thumbnail_url;
            previewImage.alt = `Result ${index + 1} for ${query}`;
            caption.textContent = `Result ${index + 1} · ${query}`;
            preview.showModal();
          });
          row.append(button);
          fragment.append(row);
        });
        results.append(fragment);
        setResultMode();
        const count = results.children.length;
        results.hidden = !count;
        status.textContent = count
          ? `${count} photo${count === 1 ? '' : 's'} for “${query}” · Closest matches first.`
          : 'No searchable photos found. Try another description, or try again after photos finish processing.';
      } catch (error) {
        if (current !== generation || error.name === 'AbortError') return;
        status.textContent = error.message === 'access'
          ? 'Search is no longer available for this gallery. Refresh to check your access.'
          : 'We couldn’t search right now. Please try again.';
      } finally {
        if (current === generation) setBusy(false);
      }
    });
  });
})();
