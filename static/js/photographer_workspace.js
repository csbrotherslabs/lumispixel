(function () {
  const sidebar = document.querySelector('[data-workspace-sidebar]');
  const openButton = document.querySelector('[data-workspace-open]');
  const closeButton = document.querySelector('[data-workspace-close]');
  const collapseButton = document.querySelector('[data-workspace-collapse]');
  const scrim = document.querySelector('[data-workspace-scrim]');

  if (sidebar) sidebar.id = 'workspace-sidebar';

  function openDrawer() {
    sidebar.classList.add('is-open');
    scrim.hidden = false;
    closeButton.focus();
  }

  function setCollapsed(collapsed) {
    sidebar.classList.toggle('is-collapsed', collapsed);
    if (collapseButton) {
      collapseButton.setAttribute('aria-expanded', String(!collapsed));
      collapseButton.setAttribute('aria-label', collapsed ? 'Expand navigation' : 'Collapse navigation');
    }
    window.localStorage.setItem('lpw-sidebar-collapsed', String(collapsed));
  }

  function closeDrawer(restoreFocus) {
    sidebar.classList.remove('is-open');
    scrim.hidden = true;
    if (restoreFocus) openButton.focus();
  }

  if (sidebar && openButton && closeButton && scrim) {
    openButton.addEventListener('click', function () {
      if (window.matchMedia('(max-width: 860px)').matches) openDrawer();
      else setCollapsed(!sidebar.classList.contains('is-collapsed'));
    });
    closeButton.addEventListener('click', function () { closeDrawer(true); });
    scrim.addEventListener('click', function () { closeDrawer(true); });
  }

  if (sidebar) {
    const collapsed = window.localStorage.getItem('lpw-sidebar-collapsed') === 'true';
    setCollapsed(collapsed);
  }
  if (sidebar && collapseButton) {
    collapseButton.addEventListener('click', function () {
      const next = !sidebar.classList.contains('is-collapsed');
      setCollapsed(next);
    });
  }

  const searchForm = document.querySelector('[data-workspace-search]');
  const searchInput = document.querySelector('[data-workspace-search-input]');
  if (searchForm && searchInput) {
    searchForm.addEventListener('submit', function (event) {
      event.preventDefault();
      const query = searchInput.value.trim().toLowerCase();
      if (!query) return;
      const match = Array.from(document.querySelectorAll('.lpw-nav a')).find(function (link) {
        return link.textContent.trim().toLowerCase().includes(query);
      });
      if (match) window.location.assign(match.href);
    });
    document.addEventListener('keydown', function (event) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        searchInput.focus();
      }
    });
  }

  document.querySelectorAll('[data-nav-group-toggle]').forEach(function (toggle) {
    toggle.addEventListener('click', function () {
      const items = document.getElementById(toggle.getAttribute('aria-controls'));
      const expanded = toggle.getAttribute('aria-expanded') === 'true';
      const compactDesktop = sidebar.classList.contains('is-collapsed') && !window.matchMedia('(max-width: 860px)').matches;
      if (compactDesktop) {
        setCollapsed(false);
        toggle.setAttribute('aria-expanded', 'true');
        items.hidden = false;
      } else {
        toggle.setAttribute('aria-expanded', String(!expanded));
        items.hidden = expanded;
      }
    });
  });

  const profileMenu = document.querySelector('[data-profile-menu]');

  const bookingSearch = document.querySelector('[data-booking-search]');
  const bookingFilter = document.querySelector('[data-booking-filter]');
  const bookingRows = Array.from(document.querySelectorAll('[data-booking-row]'));
  const bookingFilterEmpty = document.querySelector('[data-booking-filter-empty]');
  function filterBookings() {
    const query = bookingSearch ? bookingSearch.value.trim().toLowerCase() : '';
    const status = bookingFilter ? bookingFilter.value : '';
    let visible = 0;
    bookingRows.forEach(function (row) {
      const show = (!query || row.textContent.toLowerCase().includes(query)) && (!status || row.dataset.status === status);
      row.hidden = !show;
      if (show) visible += 1;
    });
    if (bookingFilterEmpty) bookingFilterEmpty.hidden = visible !== 0;
  }
  if (bookingSearch) bookingSearch.addEventListener('input', filterBookings);
  if (bookingFilter) bookingFilter.addEventListener('change', filterBookings);
  const profileToggle = document.querySelector('[data-profile-toggle]');
  const profileDropdown = document.querySelector('[data-profile-dropdown]');
  function closeProfile() {
    if (!profileToggle || !profileDropdown) return;
    profileToggle.setAttribute('aria-expanded', 'false');
    profileDropdown.hidden = true;
  }
  if (profileMenu && profileToggle && profileDropdown) {
    profileToggle.addEventListener('click', function () {
      const open = profileToggle.getAttribute('aria-expanded') === 'true';
      profileToggle.setAttribute('aria-expanded', String(!open));
      profileDropdown.hidden = open;
    });
    document.addEventListener('click', function (event) {
      if (!profileMenu.contains(event.target)) closeProfile();
    });
  }

  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape') return;
    if (sidebar && sidebar.classList.contains('is-open')) closeDrawer(true);
    closeProfile();
  });

  const viewButtons = document.querySelectorAll('[data-lead-view]');
  const viewPanels = document.querySelectorAll('[data-lead-panel]');
  function setLeadView(view) {
    viewButtons.forEach(function (button) {
      const active = button.dataset.leadView === view;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-pressed', String(active));
    });
    viewPanels.forEach(function (panel) { panel.hidden = panel.dataset.leadPanel !== view; });
    window.localStorage.setItem('lpw-lead-view', view);
  }
  if (viewButtons.length) {
    setLeadView(window.localStorage.getItem('lpw-lead-view') || 'board');
    viewButtons.forEach(function (button) { button.addEventListener('click', function () { setLeadView(button.dataset.leadView); }); });
  }

  const filterToggle = document.querySelector('[data-filter-open]');
  const filterDrawer = document.getElementById('lead-filter-drawer');
  if (filterToggle && filterDrawer) {
    filterToggle.addEventListener('click', function () {
      const open = filterToggle.getAttribute('aria-expanded') === 'true';
      filterToggle.setAttribute('aria-expanded', String(!open));
      filterDrawer.classList.toggle('is-open', !open);
      if (!open) filterDrawer.querySelector('input, select').focus();
    });
    window.addEventListener('resize', function () {
      if (window.matchMedia('(min-width: 701px)').matches) {
        filterDrawer.classList.remove('is-open');
        filterToggle.setAttribute('aria-expanded', 'false');
      }
    });
  }

  const clientViewButtons = document.querySelectorAll('[data-client-view]');
  const clientViewPanels = document.querySelectorAll('[data-client-panel]');
  function setClientView(view) {
    clientViewButtons.forEach(function (button) {
      const active = button.dataset.clientView === view;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-pressed', String(active));
    });
    clientViewPanels.forEach(function (panel) { panel.hidden = panel.dataset.clientPanel !== view; });
    window.localStorage.setItem('lpw-client-view', view);
  }
  if (clientViewButtons.length) {
    setClientView(window.localStorage.getItem('lpw-client-view') || 'list');
    clientViewButtons.forEach(function (button) { button.addEventListener('click', function () { setClientView(button.dataset.clientView); }); });
  }

  const clientFilterToggle = document.querySelector('[data-client-filter-open]');
  const clientFilterDrawer = document.getElementById('client-filter-drawer');
  if (clientFilterToggle && clientFilterDrawer) {
    clientFilterToggle.addEventListener('click', function () {
      const open = clientFilterToggle.getAttribute('aria-expanded') === 'true';
      clientFilterToggle.setAttribute('aria-expanded', String(!open));
      clientFilterDrawer.classList.toggle('is-open', !open);
      if (!open) clientFilterDrawer.querySelector('input, select').focus();
    });
  }

  const galleryViewButtons = document.querySelectorAll('[data-gallery-view]');
  const galleryPanels = document.querySelectorAll('[data-gallery-panel]');
  function setGalleryView(view) {
    if (view === 'list' && window.matchMedia('(max-width: 620px)').matches) view = 'grid';
    galleryViewButtons.forEach(function (button) { const active = button.dataset.galleryView === view; button.classList.toggle('is-active', active); button.setAttribute('aria-pressed', String(active)); });
    galleryPanels.forEach(function (panel) { panel.hidden = panel.dataset.galleryPanel !== view; });
    window.sessionStorage.setItem('lpw-gallery-view', view);
  }
  if (galleryViewButtons.length) {
    setGalleryView(window.sessionStorage.getItem('lpw-gallery-view') || 'grid');
    galleryViewButtons.forEach(function (button) { button.addEventListener('click', function () { setGalleryView(button.dataset.galleryView); }); });
  }

  const galleryChecks = Array.from(document.querySelectorAll('[data-gallery-check]'));
  const galleryBulkBar = document.querySelector('[data-gallery-bulk-bar]');
  function syncGallerySelection(source) {
    if (source) document.querySelectorAll('[data-gallery-check][value="' + source.value + '"]').forEach(function (box) { box.checked = source.checked; });
    const selected = new Set(galleryChecks.filter(function (box) { return box.checked; }).map(function (box) { return box.value; }));
    if (galleryBulkBar) galleryBulkBar.hidden = selected.size === 0;
    document.querySelectorAll('[data-gallery-count]').forEach(function (count) { count.textContent = selected.size; });
  }
  galleryChecks.forEach(function (box) { box.addEventListener('change', function () { syncGallerySelection(box); }); });
  document.querySelectorAll('[data-gallery-select-all]').forEach(function (all) { all.addEventListener('change', function () { galleryChecks.forEach(function (box) { box.checked = all.checked; }); syncGallerySelection(); }); });
  document.querySelectorAll('[data-single-gallery]').forEach(function (button) { button.addEventListener('click', function () { galleryChecks.forEach(function (box) { box.checked = box.value === button.dataset.singleGallery; }); }); });

  const galleryModal = document.querySelector('[data-gallery-modal]');
  const galleryRecords = new Map(Array.from(document.querySelectorAll('[data-gallery-confirm-record]'))
    .map(function (record) { return [record.dataset.galleryConfirmRecord, record]; }));
  let confirmationIds = [];
  let confirmationTrigger = null;

  function openGalleryModal(action, id, trigger) {
    if (!galleryModal || galleryModal.open) return;
    const selected = id ? [id] : Array.from(new Set(galleryChecks.filter(function (box) {
      return box.checked;
    }).map(function (box) { return box.value; })));
    // A card and its corresponding list row share the same ID. Count once,
    // and never confirm an empty, unknown or partially matched selection.
    if (!selected.length || !selected.every(function (value) { return galleryRecords.has(value); })) return;
    const single = selected.length === 1;
    const copy = {
      delete: [single ? 'Delete gallery?' : 'Delete ' + selected.length + ' galleries?',
        single ? 'You are about to permanently delete this gallery and its associated photos.' :
          'You are about to permanently delete these galleries and their associated photos.',
        single ? 'Delete gallery' : 'Delete galleries', 'bi-trash3'],
      archive: [single ? 'Archive gallery?' : 'Archive ' + selected.length + ' galleries?',
        'Archived galleries leave your active workflow, but can be restored later.',
        single ? 'Archive gallery' : 'Archive galleries', 'bi-archive'],
      unpublish: ['Unpublish gallery?',
        'The gallery returns to draft and client delivery is no longer available until published again.',
        'Unpublish gallery', 'bi-eye-slash']
    }[action];
    if (!copy) return;

    const records = selected.map(function (value) { return galleryRecords.get(value); });
    const total = records.reduce(function (sum, record) { return sum + Number(record.dataset.galleryPhotos); }, 0);
    const photoLabel = Number.isSafeInteger(total) && total >= 0 ?
      total.toLocaleString() + (total === 1 ? ' photo' : ' photos') : 'Photo count unavailable';
    galleryModal.dataset.action = action;
    galleryModal.setAttribute('aria-describedby', 'gallery-confirm-copy gallery-confirm-summary' +
      (action === 'delete' ? ' gallery-confirm-warning' : ''));
    galleryModal.querySelector('[data-modal-title]').textContent = copy[0];
    galleryModal.querySelector('[data-modal-copy]').textContent = copy[1];
    galleryModal.querySelector('[data-modal-icon]').className = 'bi ' + copy[3];
    galleryModal.querySelector('[data-modal-submit-icon]').className = 'bi ' + copy[3];
    galleryModal.querySelector('[data-modal-submit-label]').textContent = copy[2];
    galleryModal.querySelector('[data-modal-warning]').hidden = action !== 'delete';
    const submit = galleryModal.querySelector('[data-modal-submit]');
    submit.value = action;
    submit.classList.toggle('lp-button--destructive', action === 'delete');
    submit.classList.toggle('lp-button--primary', action !== 'delete');

    galleryModal.querySelector('[data-modal-selection-title]').textContent =
      single ? records[0].dataset.galleryTitle : selected.length + ' galleries selected';
    galleryModal.querySelector('[data-modal-selection-meta]').textContent =
      single ? photoLabel + ' · ' + records[0].dataset.galleryStatus : photoLabel + ' in total';

    const preview = galleryModal.querySelector('[data-modal-image]');
    const placeholder = galleryModal.querySelector('[data-modal-image-placeholder]');
    preview.hidden = true;
    placeholder.hidden = false;
    preview.removeAttribute('src');
    const cover = single ? records[0].querySelector('[data-gallery-image]') : null;
    if (cover && !cover.hidden && cover.getAttribute('src')) {
      // Reuse the thumbnail already authorized for this visible card.
      preview.src = cover.currentSrc || cover.src;
    }

    confirmationIds = selected;
    const menu = trigger.closest('details');
    confirmationTrigger = menu ? menu.querySelector('summary') : trigger;
    if (menu) menu.open = false;
    galleryModal.showModal();
  }

  if (galleryModal) {
    const preview = galleryModal.querySelector('[data-modal-image]');
    const placeholder = galleryModal.querySelector('[data-modal-image-placeholder]');
    preview.addEventListener('load', function () {
      if (!preview.getAttribute('src') || !preview.naturalWidth) return;
      preview.hidden = false;
      placeholder.hidden = true;
    });
    preview.addEventListener('error', function () {
      preview.hidden = true;
      placeholder.hidden = false;
    });
    galleryModal.querySelectorAll('[data-modal-cancel]').forEach(function (button) {
      button.addEventListener('click', function () { galleryModal.close(); });
    });
    galleryModal.addEventListener('close', function () {
      confirmationIds = [];
      preview.hidden = true;
      preview.removeAttribute('src');
      if (confirmationTrigger && confirmationTrigger.isConnected) confirmationTrigger.focus();
      confirmationTrigger = null;
    });
    const bulkForm = galleryModal.closest('form');
    bulkForm.addEventListener('submit', function (event) {
      if (event.submitter !== galleryModal.querySelector('[data-modal-submit]')) return;
      if (!galleryModal.open || !confirmationIds.length) {
        event.preventDefault();
        return;
      }
      // Commit exactly the selection described by the dialog, only on confirm.
      // Cancelling a single-card action never discards an earlier bulk selection.
      const selected = new Set(confirmationIds);
      galleryChecks.forEach(function (box) { box.checked = selected.has(box.value); });
      syncGallerySelection();
    });
  }
  document.querySelectorAll('[data-gallery-confirm]').forEach(function (button) {
    button.addEventListener('click', function () { openGalleryModal(button.dataset.galleryConfirm, null, button); });
  });
  document.querySelectorAll('[data-card-confirm]').forEach(function (button) {
    button.addEventListener('click', function () { openGalleryModal(button.dataset.cardConfirm, button.dataset.galleryId, button); });
  });
  document.querySelectorAll('[data-copy-link]').forEach(function (button) {
    button.addEventListener('click', async function () {
      const original = button.innerHTML;
      try {
        await navigator.clipboard.writeText(new URL(button.dataset.copyLink, window.location.origin).href);
        button.textContent = 'Link copied';
      } catch (error) {
        button.textContent = 'Copy failed — try again';
      }
      window.setTimeout(function () { button.innerHTML = original; }, 2500);
    });
  });

  document.querySelectorAll('[data-gallery-client-avatar]').forEach(function (image) {
    function imageFailed() { image.hidden = true; }
    image.addEventListener('error', imageFailed);
    if (image.complete && !image.naturalWidth) imageFailed();
  });
  document.querySelectorAll('.lp-gallery-client-preview').forEach(function (preview) {
    preview.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && preview.open) {
        preview.open = false;
        preview.querySelector('summary').focus();
      }
    });
  });
  document.querySelectorAll('[data-gallery-image]').forEach(function (image) {
    function imageFailed() {
      // Only retry once, through the existing authorized media route.
      if (image.dataset.galleryFallbackUrl) {
        const url = image.dataset.galleryFallbackUrl;
        delete image.dataset.galleryFallbackUrl;
        image.src = url;
        return;
      }
      const fallback = image.parentElement.querySelector('.lpw-gallery-image-error');
      image.hidden = true;
      if (fallback) fallback.hidden = false;
    }
    image.addEventListener('error', imageFailed);
    if (image.complete && !image.naturalWidth && image.getAttribute('src')) imageFailed();
  });
  document.querySelectorAll('.lpw-gallery-menu').forEach(function (menu) {
    const summary = menu.querySelector('summary');
    menu.addEventListener('toggle', function () {
      summary.setAttribute('aria-expanded', String(menu.open));
      if (menu.open && menu.classList.contains('lp-gallery-card-menu')) {
        document.querySelectorAll('.lp-gallery-card-menu[open]').forEach(function (other) {
          if (other !== menu) other.open = false;
        });
      }
    });
    menu.addEventListener('keydown', function (event) {
      if (menu.classList.contains('lp-gallery-card-menu') && ['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
        event.preventDefault();
        if (!menu.open) menu.open = true;
        const items = Array.from(menu.querySelectorAll('[role="menuitem"]'));
        if (!items.length) return;
        const index = items.indexOf(document.activeElement);
        const next = event.key === 'Home' ? 0 : event.key === 'End' ? items.length - 1 :
          event.key === 'ArrowDown' ? (index + 1) % items.length : (index <= 0 ? items.length - 1 : index - 1);
        items[next].focus();
      }
      if (event.key === 'Escape') {
        menu.open = false;
        menu.querySelector('summary').focus();
      }
    });
  });
  document.addEventListener('click', function (event) {
    document.querySelectorAll('.lpw-gallery-menu[open]').forEach(function (menu) {
      if (!menu.contains(event.target)) menu.open = false;
    });
  });

  const coverDrop = document.querySelector('[data-cover-drop]');
  const coverInput = document.querySelector('[data-cover-input]');
  if (coverDrop && coverInput) {
    const preview = coverDrop.querySelector('[data-cover-preview]'); const prompt = coverDrop.querySelector('[data-cover-prompt]');
    const coverCard = coverDrop.closest('.lp-cover-editor') || coverDrop;
    const actions = coverCard.querySelector('[data-cover-actions]'); const remove = coverCard.querySelector('[data-cover-remove]');
    coverCard.querySelector('[data-cover-replace]')?.addEventListener('click', () => coverInput.click());
    const coverHeading = coverDrop.querySelector('[data-cover-heading]');
    let previewUrl = null;
    function previewCover(file) {
      if (!file || !file.type.startsWith('image/')) return;
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      previewUrl = URL.createObjectURL(file); preview.src = previewUrl; preview.hidden = false; prompt.hidden = true;
      if (actions) actions.hidden = false;
      document.dispatchEvent(new CustomEvent('gallery:cover-preview', { detail: { url: previewUrl } }));
    }
    function removeCover() {
      coverInput.value = '';
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      previewUrl = null; preview.src = ''; preview.hidden = true; prompt.hidden = false;
      if (actions) actions.hidden = true;
      document.dispatchEvent(new CustomEvent('gallery:cover-preview', { detail: { url: '' } }));
    }
    coverInput.addEventListener('change', function () { previewCover(coverInput.files[0]); });
    ['dragenter', 'dragover'].forEach(function (name) { coverDrop.addEventListener(name, function (event) { event.preventDefault(); coverDrop.classList.add('is-dragging'); if (coverHeading) coverHeading.textContent = 'Drop image to upload'; }); });
    ['dragleave', 'drop'].forEach(function (name) { coverDrop.addEventListener(name, function (event) { event.preventDefault(); coverDrop.classList.remove('is-dragging'); if (coverHeading) coverHeading.textContent = 'Add a signature image'; }); });
    coverDrop.addEventListener('drop', function (event) { if (event.dataTransfer.files.length) { coverInput.files = event.dataTransfer.files; previewCover(event.dataTransfer.files[0]); } });
    if (remove) remove.addEventListener('click', removeCover);
  }

  const galleryCreateForm = document.querySelector('[data-gallery-create-form]');
  if (galleryCreateForm) {
    const nameInput = galleryCreateForm.querySelector('[name="name"]');
    const clientInput = galleryCreateForm.querySelector('[name="client"]');
    const dateInput = galleryCreateForm.querySelector('[name="event_date"]');
    const visibilityInput = galleryCreateForm.querySelector('[name="visibility"]');
    const statusInput = galleryCreateForm.querySelector('[name="status"]');
    const previewName = document.querySelector('[data-gallery-preview-name]');
    const previewClient = document.querySelector('[data-gallery-preview-client]');
    const previewDate = document.querySelector('[data-gallery-preview-date]');
    const previewVisibility = document.querySelector('[data-gallery-preview-visibility]');
    const previewStatus = document.querySelector('[data-gallery-preview-status]');
    const previewCover = document.querySelector('[data-gallery-preview-cover]');
    function selectedLabel(select) { return select && select.selectedIndex >= 0 ? select.options[select.selectedIndex].text : ''; }
    function updateGalleryPreview() {
      previewName.textContent = nameInput.value.trim() || 'Untitled gallery';
      const client = selectedLabel(clientInput);
      previewClient.textContent = clientInput.value ? client : '';
      previewClient.hidden = !clientInput.value;
      if (dateInput.value) {
        previewDate.textContent = new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'short', day: 'numeric' }).format(new Date(dateInput.value + 'T00:00:00'));
        previewDate.setAttribute('datetime', dateInput.value); previewDate.hidden = false;
      } else { previewDate.textContent = ''; previewDate.removeAttribute('datetime'); previewDate.hidden = true; }
      previewVisibility.textContent = selectedLabel(visibilityInput);
      previewStatus.textContent = selectedLabel(statusInput);
      const statusWrap = document.querySelector('[data-gallery-preview-status-wrap]');
      if (statusWrap) statusWrap.dataset.status = statusInput.value;
      const visibilityIcon = document.querySelector('[data-gallery-preview-visibility-icon]');
      if (visibilityIcon) visibilityIcon.className = 'bi ' + ({private:'bi-lock', password:'bi-key', public:'bi-globe'}[visibilityInput.value] || 'bi-eye');
    }
    [nameInput, clientInput, dateInput, visibilityInput, statusInput].forEach(function (control) {
      if (control) { control.addEventListener('input', updateGalleryPreview); control.addEventListener('change', updateGalleryPreview); }
    });
    document.addEventListener('gallery:cover-preview', function (event) {
      previewCover.replaceChildren();
      if (event.detail.url) { const image = document.createElement('img'); image.src = event.detail.url; image.alt = ''; previewCover.appendChild(image); }
      else { const icon = document.createElement('i'); icon.className = 'bi bi-image'; icon.setAttribute('aria-hidden', 'true'); const text = document.createElement('span'); text.textContent = 'Your cover will appear here'; previewCover.append(icon, text); }
    });
    updateGalleryPreview();
    if (!galleryCreateForm.querySelector('[data-gallery-save-bar]')) galleryCreateForm.addEventListener('submit', function (event) {
      if (galleryCreateForm.dataset.submitting === 'true') { event.preventDefault(); return; }
      galleryCreateForm.dataset.submitting = 'true'; galleryCreateForm.setAttribute('aria-busy', 'true');
      document.querySelectorAll('[data-gallery-submit]').forEach(function (button) {
        button.disabled = true; button.setAttribute('aria-disabled', 'true');
        button.replaceChildren();
        const spinner = document.createElement('span'); spinner.className = 'lp-gallery-create__spinner'; spinner.setAttribute('aria-hidden', 'true');
        button.append(spinner, document.createTextNode('Creating…'));
      });
    });
  }

  document.querySelectorAll('[data-mutation-form]').forEach(function (form) {
    form.addEventListener('submit', function (event) {
      if (form.dataset.submitting === 'true') { event.preventDefault(); return; }
      if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) { event.preventDefault(); return; }
      form.dataset.submitting = 'true';
      form.setAttribute('aria-busy', 'true');
      form.querySelectorAll('button[type="submit"]').forEach(function (button) {
        button.disabled = true;
        button.dataset.originalText = button.textContent;
        button.textContent = 'Saving…';
      });
    });
  });

  let draggedLead = null;
  const leadStatus = document.querySelector('[data-lead-status]');
  document.querySelectorAll('[data-lead-id]').forEach(function (card) {
    card.addEventListener('dragstart', function () {
      draggedLead = card;
      card.classList.add('is-dragging');
      if (leadStatus) leadStatus.textContent = 'Moving lead. Choose a pipeline stage.';
    });
    card.addEventListener('dragend', function () {
      card.classList.remove('is-dragging');
      draggedLead = null;
      document.querySelectorAll('[data-lead-dropzone]').forEach(function (zone) { zone.classList.remove('is-drag-over'); });
    });
  });
  document.querySelectorAll('[data-lead-dropzone]').forEach(function (zone) {
    zone.addEventListener('dragover', function (event) { event.preventDefault(); zone.classList.add('is-drag-over'); });
    zone.addEventListener('dragleave', function () { zone.classList.remove('is-drag-over'); });
    zone.addEventListener('drop', function (event) {
      event.preventDefault(); zone.classList.remove('is-drag-over');
      if (!draggedLead) return;
      const status = zone.closest('[data-stage]').dataset.stage;
      const select = draggedLead.querySelector('[data-stage-form] select');
      if (!select) {
        if (leadStatus) leadStatus.textContent = 'This lead cannot be moved from its terminal stage.';
        return;
      }
      if (select.value === status) {
        if (leadStatus) leadStatus.textContent = 'Lead is already in this stage.';
        return;
      }
      const stageName = zone.closest('[data-stage]').querySelector('h2').textContent;
      draggedLead.setAttribute('aria-busy', 'true');
      if (leadStatus) leadStatus.textContent = 'Saving lead in ' + stageName + '…';
      select.value = status;
      select.form.requestSubmit();
    });
  });

  const selectAll = document.querySelector('[data-select-all]');
  const leadChecks = Array.from(document.querySelectorAll('[data-lead-check]'));
  const selectedCount = document.querySelector('[data-selected-count]');
  function updateSelectedCount() {
    const count = leadChecks.filter(function (check) { return check.checked; }).length;
    if (selectedCount) selectedCount.textContent = count + ' selected';
    if (selectAll) selectAll.indeterminate = count > 0 && count < leadChecks.length;
  }
  if (selectAll) selectAll.addEventListener('change', function () { leadChecks.forEach(function (check) { check.checked = selectAll.checked; }); updateSelectedCount(); });
  leadChecks.forEach(function (check) { check.addEventListener('change', updateSelectedCount); });

  const clientForm = document.querySelector('[data-crm-form]');
  if (clientForm) {
    const submitButtons = clientForm.querySelectorAll('[data-submit-button]');
    clientForm.addEventListener('submit', function (event) {
      if (Array.from(submitButtons).some(function (button) { return button.disabled; })) {
        event.preventDefault();
        return;
      }
      submitButtons.forEach(function (button) {
        button.disabled = true;
        button.setAttribute('aria-busy', 'true');
        if (clientForm.classList.contains('lp-add-lead')) {
          button.querySelector('i').className = 'lp-spinner';
        }
        button.querySelector('span').textContent = 'Saving…';
      });
    });
    const firstError = clientForm.classList.contains('lp-add-lead') && clientForm.querySelector('[aria-invalid="true"]');
    if (firstError) {
      window.requestAnimationFrame(function () { firstError.focus(); });
    }
    const notes = clientForm.querySelector('#id_notes');
    const noteCount = clientForm.querySelector('[data-note-count]');
    function updateCount() { if (notes && noteCount) noteCount.textContent = notes.value.length; }
    if (notes) { notes.addEventListener('input', updateCount); updateCount(); }

    const readiness = clientForm.querySelector('[data-lead-readiness]');
    if (readiness) {
      const summary = clientForm.querySelector('[data-lead-summary]');
      const progress = clientForm.querySelector('[data-lead-progress]');
      const readinessItems = {
        contact: readiness.querySelector('[data-readiness-contact]'),
        inquiry: readiness.querySelector('[data-readiness-inquiry]'),
        followup: readiness.querySelector('[data-readiness-followup]')
      };
      function field(selector) { return clientForm.querySelector(selector); }
      function value(selector) { const input = field(selector); return input ? input.value.trim() : ''; }
      function hasValue(selector) { return Boolean(value(selector)); }
      function selectedText(selector) {
        const select = field(selector);
        return select && select.value && select.selectedOptions.length ? select.selectedOptions[0].text.trim() : '';
      }
      function shortDate(raw) {
        if (!raw) return '';
        const parts = raw.split('-').map(Number);
        if (parts.length !== 3 || parts.some(Number.isNaN)) return raw;
        return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' }).format(new Date(parts[0], parts[1] - 1, parts[2]));
      }
      function setSummary(selector, text, fallback) {
        if (!summary) return;
        const output = summary.querySelector(selector);
        if (output) output.textContent = text || fallback;
      }
      function setReadiness(item, complete, completeText, incompleteText) {
        if (!item) return;
        item.classList.toggle('is-complete', complete);
        item.querySelector('i').className = 'bi ' + (complete ? 'bi-check-circle-fill' : 'bi-circle');
        item.querySelector('strong').textContent = complete ? completeText : incompleteText;
      }
      function updateReadiness() {
        const contactComplete = hasValue('#id_first_name') && (hasValue('#id_email') || hasValue('#id_phone'));
        const inquiryComplete = hasValue('#id_event_type') || hasValue('#id_event_date') || hasValue('#id_lead_source') || hasValue('#id_estimated_value');
        const followupComplete = hasValue('#id_next_follow_up');
        setReadiness(readinessItems.contact, contactComplete, 'Complete', 'Incomplete');
        setReadiness(readinessItems.inquiry, inquiryComplete, 'Complete', 'Incomplete');
        setReadiness(readinessItems.followup, followupComplete, 'Scheduled', 'Not scheduled');

        const firstName = value('#id_first_name');
        const lastName = value('#id_last_name');
        const eventDate = shortDate(value('#id_event_date'));
        const followupDate = shortDate(value('#id_next_follow_up'));
        const amount = value('#id_estimated_value');
        const currency = summary ? summary.dataset.currency : '';
        setSummary('[data-summary-name]', [firstName, lastName].filter(Boolean).join(' '), '\u2014');
        setSummary('[data-summary-email]', value('#id_email') || value('#id_phone'), '\u2014');
        setSummary('[data-summary-event]', value('#id_event_type'), '\u2014');
        setSummary('[data-summary-event-date]', eventDate, '');
        const eventDateOutput = summary && summary.querySelector('[data-summary-event-date]');
        if (eventDateOutput) eventDateOutput.hidden = !eventDate;
        setSummary('[data-summary-value]', amount ? [currency, amount].filter(Boolean).join(' ') : '', '\u2014');
        setSummary('[data-summary-source]', selectedText('#id_lead_source'), '\u2014');
        setSummary('[data-summary-followup]', followupDate, 'Not scheduled');
        setSummary('[data-summary-status]', selectedText('#id_status'), '\u2014');
        if (summary) summary.classList.toggle('has-details', Boolean(firstName || lastName || value('#id_email') || value('#id_phone') || inquiryComplete || followupComplete));

        if (progress) {
          const completed = [contactComplete, inquiryComplete, followupComplete];
          const count = completed.filter(Boolean).length;
          progress.querySelector('[data-progress-bar]').value = count;
          progress.querySelector('[data-progress-label]').textContent = Math.round(count / completed.length * 100) + '% complete';
          ['contact', 'inquiry', 'followup'].forEach(function (name, index) {
            progress.querySelector('[data-progress-' + name + ']').classList.toggle('is-complete', completed[index]);
          });
        }
      }
      ['#id_first_name', '#id_last_name', '#id_email', '#id_phone', '#id_event_type', '#id_event_date', '#id_lead_source', '#id_estimated_value', '#id_status', '#id_next_follow_up'].forEach(function (selector) {
        const field = clientForm.querySelector(selector);
        if (field) { field.addEventListener('input', updateReadiness); field.addEventListener('change', updateReadiness); }
      });
      updateReadiness();
    }

    const tagInput = clientForm.querySelector('#id_tags_input');
    const tagList = clientForm.querySelector('[data-tag-list]');
    let tags = tagInput ? tagInput.value.split(',').map(function (tag) { return tag.trim(); }).filter(Boolean) : [];
    function renderTags() {
      if (!tagInput || !tagList) return;
      tagInput.value = '';
      tagList.replaceChildren();
      tags.forEach(function (tag, index) {
        const chip = document.createElement('span'); chip.className = 'tag-chip'; chip.textContent = tag;
        const remove = document.createElement('button'); remove.type = 'button'; remove.setAttribute('aria-label', 'Remove ' + tag); remove.innerHTML = '&times;';
        remove.addEventListener('click', function () { tags.splice(index, 1); renderTags(); }); chip.appendChild(remove); tagList.appendChild(chip);
      });
    }
    if (tagInput) tagInput.addEventListener('keydown', function (event) {
      if (event.key !== 'Enter' && event.key !== ',') return;
      event.preventDefault(); const value = tagInput.value.trim().replace(/,$/, '');
      if (value && !tags.includes(value) && tags.length < 20) tags.push(value);
      tagInput.value = ''; renderTags();
    });
    renderTags();
    clientForm.addEventListener('formdata', function (event) { event.formData.set('tags_input', tags.join(',')); });

    const dropzone = clientForm.querySelector('[data-upload-dropzone]');
    const photoInput = clientForm.querySelector('[data-photo-input]');
    const preview = clientForm.querySelector('[data-upload-preview]');
    const uploadError = clientForm.querySelector('[data-upload-error]');
    function previewPhoto(file) {
      uploadError.textContent = '';
      if (!file.type.match(/^image\/(jpeg|png|webp)$/)) { uploadError.textContent = 'Choose a JPG, PNG, or WebP image.'; return; }
      if (file.size > 5 * 1024 * 1024) { uploadError.textContent = 'Choose an image smaller than 5 MB.'; return; }
      const image = document.createElement('img'); image.alt = 'Selected profile photo preview'; image.src = URL.createObjectURL(file); preview.replaceChildren(image);
    }
    if (dropzone && photoInput) {
      photoInput.addEventListener('change', function () { if (photoInput.files[0]) previewPhoto(photoInput.files[0]); });
      ['dragenter', 'dragover'].forEach(function (name) { dropzone.addEventListener(name, function (event) { event.preventDefault(); dropzone.classList.add('is-dragging'); }); });
      ['dragleave', 'drop'].forEach(function (name) { dropzone.addEventListener(name, function (event) { event.preventDefault(); dropzone.classList.remove('is-dragging'); }); });
      dropzone.addEventListener('drop', function (event) { if (event.dataTransfer.files[0]) previewPhoto(event.dataTransfer.files[0]); });
      dropzone.addEventListener('keydown', function (event) { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); photoInput.click(); } });
    }
  }
})();

(() => {
  const dialog = document.querySelector('[data-metric-dialog]');
  if (!dialog) return;
  let opener;
  document.querySelectorAll('[data-metric-open]').forEach((button) => button.addEventListener('click', () => {
    opener = button; const card = button.closest('[data-metric-card]');
    ['label', 'definition', 'value', 'previous', 'change'].forEach((key) => { dialog.querySelector(`[data-detail-${key}]`).textContent = card.dataset[key]; });
    dialog.querySelector('[data-detail-contributors]').textContent = card.dataset.contributors || 'No contributing service data is available for this period.';
    const history = card.dataset.history.split(',').map(Number); const chart = dialog.querySelector('[data-detail-history]');
    chart.replaceChildren(...history.map((value) => { const bar = document.createElement('i'); bar.style.height = value + '%'; return bar; }));
    chart.setAttribute('aria-label', `Historical trend for ${card.dataset.label}: ${history.join(', ')} relative index values.`);
    dialog.querySelector('[data-detail-source]').href = card.dataset.source;
    dialog.showModal(); dialog.querySelector('[data-metric-close]').focus();
  }));
  const close = () => { dialog.close(); opener?.focus(); };
  dialog.querySelector('[data-metric-close]').addEventListener('click', close);
  dialog.addEventListener('click', (event) => { if (event.target === dialog) close(); });
  document.querySelector('[data-print-report]')?.addEventListener('click', () => window.print());
})();

(() => {
  const form = document.querySelector('[data-analytics-form]');
  const dialog = document.querySelector('[data-analytics-filter-dialog]');
  if (!form || !dialog) return;
  const opener = form.querySelector('[data-analytics-filter-open]');
  opener?.addEventListener('click', () => { dialog.showModal(); dialog.querySelector('input, select, button')?.focus(); });
  dialog.querySelectorAll('[data-analytics-filter-close]').forEach((button) => button.addEventListener('click', () => { dialog.close(); opener?.focus(); }));
  document.querySelectorAll('[data-remove-filter]').forEach((button) => button.addEventListener('click', () => {
    const control = form.elements.namedItem(button.dataset.removeFilter);
    if (control) control.value = '';
    form.requestSubmit();
  }));
  form.elements.namedItem('range')?.addEventListener('change', (event) => {
    if (event.target.value === 'custom') dialog.showModal();
  });
})();

(() => {
  const grid = document.querySelector('[data-insight-grid]');
  if (!grid) return;
  const empty = document.querySelector('[data-insights-dismissed]');
  const storageKey = 'lumispixel.analytics.dismissed-insights';
  let dismissed = {};
  try { dismissed = JSON.parse(localStorage.getItem(storageKey) || '{}'); } catch (error) { dismissed = {}; }
  function refresh() {
    const visible = [...grid.querySelectorAll('[data-insight-card]')].some((card) => !card.hidden);
    grid.hidden = !visible;
    if (empty) empty.hidden = visible;
  }
  grid.querySelectorAll('[data-insight-card]').forEach((card) => {
    const metric = card.querySelector('.lpa-insight-metric')?.textContent.trim() || '';
    const signature = `${card.dataset.insightId}:${metric}`;
    card.hidden = dismissed[card.dataset.insightId] === signature;
    card.querySelector('[data-dismiss-insight], [data-acknowledge-insight]')?.addEventListener('click', () => {
      dismissed[card.dataset.insightId] = signature;
      localStorage.setItem(storageKey, JSON.stringify(dismissed));
      card.hidden = true;
      refresh();
    });
  });
  refresh();
})();

(function initBusinessPerformance() {
  const root = document.querySelector('[data-business-performance]');
  const source = document.getElementById('business-performance-data');
  if (!root || !source) return;
  let data;
  try { data = JSON.parse(source.textContent); } catch (error) {
    root.querySelectorAll('[data-chart-state="error"]').forEach((state) => { state.hidden = false; }); return;
  }
  const metricDetails = Object.fromEntries(data.metric_options.map((item) => [item.key, item]));
  function formatted(value, format) {
    if (format === 'money') return new Intl.NumberFormat(undefined, { style: 'currency', currency: data.currency, maximumFractionDigits: 0 }).format(value);
    if (format === 'percent') return Number(value).toFixed(1) + '%';
    return new Intl.NumberFormat().format(value);
  }
  function render(card, metric, values, comparison) {
    const plot = card.querySelector('[data-trend-plot], [data-rolling-plot]');
    if (!plot) return;
    const detail = metricDetails[metric] || { label: 'Revenue', format: 'money' };
    const hasCurrent = values.some((point) => Number(point[metric] || 0));
    card.querySelector('[data-chart-state="empty"]')?.toggleAttribute('hidden', hasCurrent);
    plot.hidden = !hasCurrent;
    const max = Math.max(1, ...values.map((point) => Number(point[metric] || 0)), ...comparison.map((point) => Number(point[metric] || 0)));
    plot.replaceChildren(...values.map(function (point, index) {
      const group = document.createElement('span'); group.className = 'lpa-chart-point';
      const current = Number(point[metric] || 0); const previous = Number((comparison[index] || {})[metric] || 0);
      group.innerHTML = '<i class="is-current"></i><i class="is-comparison"></i><small></small><span class="lpa-chart-tooltip" role="tooltip"></span>';
      group.querySelector('.is-current').style.height = Math.max(current ? 3 : 1, current / max * 100) + '%';
      group.querySelector('.is-comparison').style.height = Math.max(previous ? 3 : 1, previous / max * 100) + '%';
      group.querySelector('small').textContent = data.labels[index] || '';
      group.querySelector('.lpa-chart-tooltip').innerHTML = '<strong>' + (data.labels[index] || '') + '</strong>Selected: ' + formatted(current, detail.format) + (data.comparison_available ? '<br>Comparison: ' + formatted(previous, detail.format) : '');
      group.tabIndex = 0; group.setAttribute('aria-label', group.querySelector('.lpa-chart-tooltip').textContent); return group;
    }));
    const total = values.reduce((sum, point) => sum + Number(point[metric] || 0), 0);
    const previousTotal = comparison.reduce((sum, point) => sum + Number(point[metric] || 0), 0);
    card.querySelector('[data-chart-total]').textContent = formatted(metric === 'conversion' ? total / Math.max(values.length, 1) : total, detail.format);
    const change = previousTotal ? (total - previousTotal) / previousTotal * 100 : null;
    const indicator = card.querySelector('[data-comparison-indicator]');
    if (indicator) indicator.textContent = change === null ? (data.comparison_available ? 'No prior value' : 'Comparison unavailable') : (change >= 0 ? '↑ ' : '↓ ') + Math.abs(change).toFixed(1) + '% vs comparison';
    const summary = detail.label + ' from ' + data.labels[0] + ' to ' + data.labels[data.labels.length - 1] + ' totals ' + formatted(total, detail.format) + (change === null ? ', with no comparable prior value.' : ', ' + Math.abs(change).toFixed(1) + '% ' + (change >= 0 ? 'higher' : 'lower') + ' than the comparison period.');
    card.querySelector('[data-chart-summary]').textContent = summary; plot.setAttribute('aria-label', summary);
  }
  root.querySelectorAll('[data-trend-card]').forEach((card) => render(card, card.dataset.metric, data.current, data.comparison));
  root.querySelectorAll('[data-trend-metric]').forEach((button) => button.addEventListener('click', function () {
    root.querySelectorAll('[data-trend-metric]').forEach((peer) => peer.setAttribute('aria-pressed', String(peer === button)));
    const card = button.closest('[data-trend-card]'); card.dataset.metric = button.dataset.trendMetric; render(card, button.dataset.trendMetric, data.current, data.comparison);
  }));
  root.querySelectorAll('[data-series-toggle]').forEach((button) => button.addEventListener('click', function () {
    const visible = button.getAttribute('aria-pressed') !== 'true'; button.setAttribute('aria-pressed', String(visible));
    button.closest('[data-trend-card]').classList.toggle('hide-' + button.dataset.seriesToggle, !visible);
  }));
  root.querySelector('[data-trend-grouping]')?.addEventListener('change', (event) => event.target.form.requestSubmit());
  const rolling = root.querySelector('[data-rolling-plot]');
  if (rolling) render(rolling.closest('[data-rolling-card]'), 'revenue', data.rolling.map((value) => ({ revenue: value })), []);
  const serviceBars = Array.from(root.querySelectorAll('.lpa-service-bars b'));
  const serviceMax = Math.max(1, ...serviceBars.map((bar) => Number(bar.style.getPropertyValue('--service-value'))));
  serviceBars.forEach((bar) => { bar.style.width = Number(bar.style.getPropertyValue('--service-value')) / serviceMax * 100 + '%'; });
}());

(function () {
  const page = document.querySelector('[data-members-page]');
  if (!page) return;
  const filterButton = page.querySelector('[data-member-filters-toggle]');
  const filters = page.querySelector('[data-member-filters]');
  if (filterButton && filters) filterButton.addEventListener('click', function () {
    const open = filters.classList.toggle('is-open');
    filterButton.setAttribute('aria-expanded', String(open));
  });
  const cards = page.querySelector('[data-member-cards]');
  const table = page.querySelector('[data-member-table]');
  page.querySelectorAll('[data-member-view]').forEach(function (button) {
    button.addEventListener('click', function () {
      const showCards = button.dataset.memberView === 'cards';
      if (cards) cards.hidden = !showCards;
      if (table) table.hidden = showCards;
      page.querySelectorAll('[data-member-view]').forEach(function (item) {
        const active = item === button; item.classList.toggle('is-active', active); item.setAttribute('aria-pressed', String(active));
      });
    });
  });
  let opener;
  function close(layer) { layer.hidden = true; document.body.classList.remove('lpw-drawer-open'); if (opener) opener.focus(); }
  document.querySelectorAll('[data-member-dialog-open]').forEach(function (button) {
    button.addEventListener('click', function () {
      const layer = document.querySelector('[data-member-layer="' + button.dataset.memberDialogOpen + '"]');
      if (!layer) return; opener = button; layer.hidden = false; document.body.classList.add('lpw-drawer-open'); layer.querySelector('[role="dialog"]').focus();
    });
  });
  document.querySelectorAll('[data-member-layer]').forEach(function (layer) {
    layer.querySelectorAll('[data-member-dialog-close]').forEach(function (button) { button.addEventListener('click', function () { close(layer); }); });
    layer.addEventListener('keydown', function (event) { if (event.key === 'Escape') close(layer); });
  });
}());

(function initCustomerIntelligence() {
  document.querySelectorAll('.lpa-ci-bars').forEach(function (chart) {
    const bars = Array.from(chart.querySelectorAll('b[style*="--value"]'));
    const values = bars.map((bar) => Number(bar.style.getPropertyValue('--value')) || 0);
    const maximum = chart.classList.contains('is-percent') ? 100 : Math.max(1, ...values);
    bars.forEach((bar, index) => bar.style.setProperty('--bar-width', Math.min(100, values[index] / maximum * 100) + '%'));
  });
}());

(function initBookingListView() {
  const root = document.querySelector('[data-booking-list]');
  if (!root) return;
  const checks = Array.from(root.querySelectorAll('[data-select-booking]'));
  const selectAll = root.querySelector('[data-select-all]');
  const bulk = root.querySelector('[data-booking-bulk]');
  const count = root.querySelector('[data-selected-count]');
  function syncSelection(source) {
    // Desktop rows and mobile cards represent the same bookings; mirror their state.
    if (source) {
      const index = checks.indexOf(source);
      const pairSize = checks.length / 2;
      const peer = checks[index < pairSize ? index + pairSize : index - pairSize];
      if (peer) peer.checked = source.checked;
    }
    const selected = root.querySelectorAll('.lpw-booking-table-wrap [data-select-booking]:checked').length;
    if (count) count.textContent = selected;
    if (bulk) bulk.hidden = selected === 0;
    if (selectAll) {
      const total = root.querySelectorAll('.lpw-booking-table-wrap [data-select-booking]').length;
      selectAll.checked = total > 0 && selected === total;
      selectAll.indeterminate = selected > 0 && selected < total;
    }
  }
  checks.forEach(function (check) { check.addEventListener('change', function () { syncSelection(check); }); });
  if (selectAll) selectAll.addEventListener('change', function () {
    checks.forEach(function (check) { check.checked = selectAll.checked; }); syncSelection();
  });
  const sort = root.querySelector('[data-booking-sort]');
  if (sort) sort.addEventListener('change', function () {
    const url = new URL(window.location.href); url.searchParams.set('sort', sort.value); url.searchParams.delete('page'); window.location.assign(url);
  });
  root.querySelectorAll('[data-booking-export]').forEach(function (button) { button.addEventListener('click', function () {
    const headings = Array.from(root.querySelectorAll('table thead th')).slice(1, -1).map(function (cell) { return cell.textContent.trim(); });
    const rows = Array.from(root.querySelectorAll('table tbody tr')).filter(function (row) {
      const selected = root.querySelectorAll('.lpw-booking-table-wrap [data-select-booking]:checked').length;
      return !selected || row.querySelector('[data-select-booking]').checked;
    }).map(function (row) { return Array.from(row.cells).slice(1, -1).map(function (cell) { return '"' + cell.textContent.trim().replace(/\s+/g, ' ').replace(/"/g, '""') + '"'; }).join(','); });
    const blob = new Blob([[headings.join(',')].concat(rows).join('\n')], { type: 'text/csv;charset=utf-8' });
    const link = document.createElement('a'); link.href = URL.createObjectURL(blob); link.download = 'lumispixel-bookings.csv'; link.click(); URL.revokeObjectURL(link.href);
  }); });
}());

(function () {
  const form = document.querySelector('[data-schedule-filter-form]');
  if (!form) return;
  const search = form.querySelector('input[type="search"]');
  const shortcut = form.querySelector('.lpw-schedule-search kbd');
  if (shortcut && !/Mac|iPhone|iPad/.test(window.navigator.platform)) shortcut.textContent = 'Ctrl K';
  const popovers = Array.from(form.querySelectorAll('[data-schedule-popover]'));
  popovers.forEach(function (popover) {
    popover.addEventListener('toggle', function () {
      if (!popover.open) return;
      popovers.forEach(function (other) { if (other !== popover) other.open = false; });
    });
  });
  document.addEventListener('click', function (event) {
    popovers.forEach(function (popover) { if (popover.open && !popover.contains(event.target)) popover.open = false; });
  });
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') {
      const openPopover = popovers.find(function (popover) { return popover.open; });
      if (openPopover) { openPopover.open = false; openPopover.querySelector('summary').focus(); }
    }
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k' && search) {
      event.preventDefault(); search.focus(); search.select();
    }
  });
  form.querySelectorAll('select, input[type="date"], input[type="radio"], input[type="checkbox"]').forEach(function (control) {
    control.addEventListener('change', function () { form.requestSubmit(); });
  });
  document.querySelectorAll('[data-remove-filter]').forEach(function (chip) {
    chip.addEventListener('click', function () {
      const control = form.elements[chip.dataset.removeFilter];
      if (!control) return;
      if (control instanceof RadioNodeList) Array.from(control).forEach(function (item) { item.checked = item.value === 'studio'; });
      else if (control.type === 'checkbox') control.checked = false;
      else control.value = '';
      form.requestSubmit();
    });
  });
  const save = document.querySelector('[data-save-schedule-view]');
  if (save) save.addEventListener('click', function () {
    const state = {};
    new FormData(form).forEach(function (value, key) { state[key] = value; });
    window.localStorage.setItem('lpw-schedule-saved-view', JSON.stringify(state));
    save.querySelector('span').textContent = 'View saved';
    save.querySelector('i').className = 'bi bi-bookmark-check-fill';
    const popover = save.closest('[data-schedule-popover]');
    if (popover) popover.open = false;
  });
}());

(function () {
  const layer = document.querySelector('[data-event-drawer-layer]');
  const dataNode = document.getElementById('schedule-event-data');
  if (!layer || !dataNode) return;
  const events = JSON.parse(dataNode.textContent).reduce(function (byId, event) {
    byId[event.drawer_id] = event;
    return byId;
  }, {});
  window.LumisScheduleEvents = events;
  const drawer = layer.querySelector('[data-event-drawer]');
  let opener = null;

  function escapeHtml(value) {
    const node = document.createElement('span');
    node.textContent = String(value);
    return node.innerHTML;
  }
  function detail(label, value, icon) {
    if (!value) return '';
    return '<div><dt>' + (icon ? '<i class="bi ' + icon + '" aria-hidden="true"></i>' : '') + escapeHtml(label) + '</dt><dd>' + escapeHtml(value) + '</dd></div>';
  }
  function section(title, icon, rows, className) {
    const content = rows.filter(Boolean).join('');
    if (!content) return '';
    return '<section class="lpw-event-detail-section ' + (className || '') + '"><h3><i class="bi ' + icon + '" aria-hidden="true"></i>' + escapeHtml(title) + '</h3><dl>' + content + '</dl></section>';
  }
  function readiness(label, value, icon) {
    const normalized = String(value || '').toLowerCase();
    const tone = normalized === 'paid' || normalized === 'signed' || normalized === 'complete' || normalized === 'confirmed' ? 'success' : normalized === 'not tracked' || normalized === 'not invoiced' ? 'neutral' : 'warning';
    const stateIcon = tone === 'success' ? 'bi-check-circle-fill' : tone === 'warning' ? 'bi-exclamation-circle-fill' : 'bi-dash-circle';
    return '<div class="lpw-readiness-row"><dt><i class="bi ' + icon + '" aria-hidden="true"></i>' + escapeHtml(label) + '</dt><dd class="lpw-readiness-badge is-' + tone + '"><i class="bi ' + stateIcon + '" aria-hidden="true"></i>' + escapeHtml(value) + '</dd></div>';
  }
  function closeDrawer() {
    layer.classList.remove('is-open');
    document.body.classList.remove('lpw-drawer-open');
    window.setTimeout(function () { layer.hidden = true; }, 180);
    if (opener) opener.focus();
  }
  function openDrawer(event, button) {
    opener = button;
    layer.querySelector('[data-event-kind]').textContent = event.kind === 'booking' ? 'Booking' : event.kind === 'mini' ? 'Mini session' : event.kind;
    layer.querySelector('[data-event-title]').textContent = event.display_title || event.name;
    const startsAt = new Date(event.starts_at);
    const endsAt = event.ends_at ? new Date(event.ends_at) : null;
    const statusNode = layer.querySelector('[data-event-status]');
    statusNode.textContent = event.status || '';
    statusNode.className = 'lpw-event-status is-' + String(event.status || 'neutral').toLowerCase();
    layer.querySelector('[data-event-summary]').textContent = startsAt.toLocaleDateString([], {weekday: 'long', month: 'long', day: 'numeric'}) + (event.all_day ? ' · All day' : ' · ' + startsAt.toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'}) + (endsAt ? ' – ' + endsAt.toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'}) : ''));
    const summaryLocation = layer.querySelector('[data-event-summary-location]');
    summaryLocation.hidden = !event.location;
    summaryLocation.querySelector('span').textContent = event.location || '';
    const bookingOnly = event.kind === 'booking';
    const clientEvent = bookingOnly || event.kind === 'consultation' || event.kind === 'mini';
    drawer.classList.toggle('is-booking-preview', bookingOnly);
    layer.querySelector('[data-preview-reference]').textContent = event.booking_number || '';
    layer.querySelector('[data-preview-month]').textContent = startsAt.toLocaleDateString([], {month:'short'});
    layer.querySelector('[data-preview-day]').textContent = startsAt.getDate();
    layer.querySelector('[data-preview-weekday]').textContent = startsAt.toLocaleDateString([], {weekday:'short'});
    layer.querySelector('[data-preview-session]').textContent = event.session_type || '';
    if (bookingOnly && event.duration) layer.querySelector('[data-event-summary]').textContent += ' · ' + event.duration;
    const initials = String(event.name || '').trim().split(/\s+/).slice(0,2).map(part => part.charAt(0).toUpperCase()).join('');
    const details = bookingOnly ? [
      section('Booking readiness', 'bi-clipboard-check', [readiness('Booking', event.status, 'bi-calendar-check'), readiness('Contract', event.contract_status, 'bi-file-earmark-text'), readiness('Payment', event.payment_status, 'bi-credit-card'), readiness('Location', event.location === 'Location not set' || !event.location ? 'Not set' : 'Complete', 'bi-geo-alt')], 'lpw-event-readiness'),
      '<section class="lpw-event-detail-section lpw-preview-client"><h3><i class="bi bi-person" aria-hidden="true"></i>Client</h3><div class="lpw-preview-client-row"><span class="lpw-preview-avatar">' + escapeHtml(initials) + '</span><div><strong>' + escapeHtml(event.name || 'Client') + '</strong><small>Photography client</small></div>' + (event.contact_email ? '<a aria-label="Email client" href="mailto:' + escapeHtml(encodeURIComponent(event.contact_email)) + '"><i class="bi bi-envelope"></i></a>' : '') + (event.contact_phone ? '<a aria-label="Call client" href="tel:' + escapeHtml(String(event.contact_phone).replace(/[^+0-9]/g,'')) + '"><i class="bi bi-telephone"></i></a>' : '') + '</div></section>',
      section('Session information', 'bi-camera', [detail('Session type', event.session_type), detail('Package', event.package), detail('Assigned photographer', event.photographer)])
    ].join('') : section('Event details', 'bi-calendar-event', [
      clientEvent ? detail('Client / event', event.name) : '', clientEvent ? detail('Contact', event.contact) : '',
      detail('Event type', event.session_type), detail('Date and time', startsAt.toLocaleString([], {dateStyle: 'long', timeStyle: event.all_day ? undefined : 'short'})),
      detail('Duration', event.all_day ? 'All day' : event.duration), event.kind !== 'vacation' ? detail('Location', event.location) : '',
      event.kind !== 'vacation' && event.kind !== 'blocked' ? detail('Assigned to', event.photographer) : '', detail('Status', event.status)
    ]);
    layer.querySelector('[data-event-details]').innerHTML = details;
    const warnings = layer.querySelector('[data-event-warnings]');
    warnings.innerHTML = (event.warnings || []).length ? (event.warnings || []).map(function (warning) { return '<p><i class="bi bi-exclamation-triangle-fill" aria-hidden="true"></i><span>' + escapeHtml(warning) + '</span></p>'; }).join('') : (bookingOnly ? '<p class="is-ready"><i class="bi bi-check-circle" aria-hidden="true"></i><span>No active scheduling alerts</span></p>' : '');
    warnings.hidden = !bookingOnly && (!event.warnings || !event.warnings.length);
    const notesWrap = layer.querySelector('[data-event-notes-wrap]');
    notesWrap.hidden = bookingOnly || !event.notes || event.kind === 'vacation';
    layer.querySelector('[data-event-notes]').textContent = bookingOnly ? '' : (event.notes || '');
    function actionMarkup(action, menuItem) {
      const icon = action.icon ? '<i class="bi ' + escapeHtml(action.icon) + '" aria-hidden="true"></i>' : '';
      const variant = action.priority === 'primary' ? 'primary' : action.priority === 'destructive' ? 'destructive' : 'outline';
      const classes = 'lp-button lp-button--' + variant + ' lp-button--md' + (action.priority === 'primary' ? ' lp-button--full' : '');
      const menuRole = menuItem ? ' role="menuitem"' : '';
      if (action.type === 'edit' || action.type === 'reschedule') return '<button type="button" class="' + classes + '"' + menuRole + ' data-detail-' + action.type + '="' + escapeHtml(event.drawer_id) + '">' + icon + escapeHtml(action.label) + '</button>';
      if (action.type === 'post') return '<form method="post" action="' + escapeHtml(action.url) + '"' + (action.priority === 'destructive' ? ' data-confirm-cancel' : '') + '><input type="hidden" name="csrfmiddlewaretoken" value="' + escapeHtml((document.querySelector('[data-schedule-csrf] input[name="csrfmiddlewaretoken"]')?.value || '')) + '"><input type="hidden" name="action" value="' + escapeHtml(action.value) + '"><button type="submit" class="' + classes + '"' + menuRole + '>' + icon + escapeHtml(action.label) + '</button></form>';
      return '<a class="' + classes + '" href="' + escapeHtml(action.url) + '"' + menuRole + '>' + icon + escapeHtml(action.label) + '</a>';
    }
    const primaryActions = layer.querySelector('[data-event-primary-actions]');
    const secondaryActions = layer.querySelector('[data-event-secondary-actions]');
    const moreActions = layer.querySelector('[data-event-more-actions]');
    primaryActions.innerHTML = event.actions.filter(function (action) { return action.priority === 'primary'; }).map(actionMarkup).join('');
    secondaryActions.innerHTML = event.actions.filter(function (action) { return action.priority === 'secondary'; }).map(actionMarkup).join('');
    const overflowActions = event.actions.filter(function (action) { return action.priority === 'workflow' || action.priority === 'destructive'; }).map(function (action) { return actionMarkup(action, true); }).join('');
    moreActions.innerHTML = overflowActions ? '<details class="lpw-event-overflow"><summary class="lp-button lp-button--outline lp-button--md" aria-label="More event actions"><i class="bi bi-three-dots" aria-hidden="true"></i><span>More</span></summary><div role="menu" aria-label="More event actions">' + overflowActions + '</div></details>' : '';
    const editButton = layer.querySelector('[data-detail-edit]');
    if (editButton) editButton.addEventListener('click', function () {
      closeDrawer();
      window.setTimeout(function () { if (window.LumisScheduleEventForm) window.LumisScheduleEventForm.open(event.kind, button, event); }, 190);
    });
    const rescheduleButton = layer.querySelector('[data-detail-reschedule]');
    if (rescheduleButton) rescheduleButton.addEventListener('click', function () {
      closeDrawer();
      window.setTimeout(function () { if (window.LumisScheduleEventForm) window.LumisScheduleEventForm.open(event.kind, button, event); }, 190);
    });
    const cancelForm = layer.querySelector('[data-confirm-cancel]');
    if (cancelForm) cancelForm.addEventListener('submit', function (submitEvent) {
      if (!window.confirm('Cancel this booking? This will remove it from the active schedule.')) submitEvent.preventDefault();
    });
    layer.hidden = false;
    window.requestAnimationFrame(function () { layer.classList.add('is-open'); });
    document.body.classList.add('lpw-drawer-open');
    drawer.focus();
  }
  document.querySelectorAll('[data-schedule-event]').forEach(function (button) {
    button.addEventListener('click', function () { openDrawer(events[button.dataset.scheduleEvent], button); });
  });
  document.querySelectorAll('[data-schedule-event-row]').forEach(function (row) {
    function activate(event) {
      if (event.target.closest('a, button, input, summary, details, form, select')) return;
      openDrawer(events[row.dataset.scheduleEventRow], row);
    }
    row.addEventListener('click', activate);
    row.addEventListener('keydown', function (event) {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      if (event.target.closest('a, button, input, summary, details, form, select')) return;
      event.preventDefault();
      openDrawer(events[row.dataset.scheduleEventRow], row);
    });
  });
  layer.querySelectorAll('[data-event-drawer-close]').forEach(function (button) { button.addEventListener('click', closeDrawer); });
  drawer.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') closeDrawer();
    if (event.key !== 'Tab') return;
    const focusable = Array.from(drawer.querySelectorAll('a[href], button:not([disabled])'));
    if (!focusable.length) return;
    const first = focusable[0]; const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });
}());

(function () {
  const summary = document.querySelector('[data-schedule-summary]');
  if (!summary) return;
  const toggle = summary.querySelector('[data-summary-toggle]');
  const panels = summary.querySelector('.lpw-summary-panels');
  const workspace = summary.closest('.lpw-schedule-workspace');
  const storageKey = 'lpw-schedule-summary-collapsed';
  function setExpanded(expanded, persist) {
    toggle.setAttribute('aria-expanded', String(expanded));
    toggle.querySelector('span').textContent = expanded ? 'Hide' : 'Show';
    toggle.querySelector('i').className = 'bi ' + (expanded ? 'bi-chevron-up' : 'bi-chevron-right');
    panels.hidden = !expanded;
    summary.classList.toggle('is-collapsed', !expanded);
    workspace.classList.toggle('has-collapsed-summary', !expanded);
    if (persist) window.localStorage.setItem(storageKey, String(!expanded));
  }
  const savedState = window.localStorage.getItem(storageKey);
  const initiallyCollapsed = savedState === null ? summary.dataset.scheduleView === 'list' : savedState === 'true';
  setExpanded(!initiallyCollapsed, false);
  toggle.addEventListener('click', function () {
    const expanded = toggle.getAttribute('aria-expanded') === 'true';
    setExpanded(!expanded, true);
  });
}());

(function () {
  const layer = document.querySelector('[data-event-form-layer]');
  if (!layer) return;
  const drawer = layer.querySelector('[data-event-form-drawer]');
  const form = layer.querySelector('[data-event-form]');
  const title = layer.querySelector('[data-event-form-title]');
  const alert = layer.querySelector('[data-form-alert]');
  const conflict = layer.querySelector('[data-conflict-warning]');
  const initialDefaults = new FormData(form);
  let dirty = false;
  let opener = null;
  let editing = false;
  let activeContractEvent = null;
  const contractSection = layer.querySelector('[data-edit-contract-section]');
  function renderEditContract() {
    if (!contractSection) return;
    const event = activeContractEvent;
    contractSection.hidden = !editing || currentType() !== 'booking' || !event || !event.contract_url;
    const card = contractSection.querySelector('[data-edit-contract-card]');
    card.replaceChildren();
    if (contractSection.hidden) return;
    const box = document.createElement('div'); box.className = 'lpw-edit-contract-card';
    const heading = document.createElement('strong'); heading.textContent = event.contract_title || 'No contract attached'; box.append(heading);
    const status = document.createElement('span'); status.className = 'lpw-edit-contract-status'; status.textContent = event.contract_status; box.append(status);
    if (event.contract_title) {
      [['Photographer', event.photographer_signed], ['Client', event.client_signed]].forEach(function (entry) {
        const row = document.createElement('div'); row.className = 'lpw-edit-signature-row';
        const label = document.createElement('span'); label.textContent = entry[0] + ' signature';
        const badge = document.createElement('strong'); badge.className = entry[1] ? 'is-complete' : 'is-pending'; badge.textContent = entry[1] ? 'Completed' : 'Pending'; row.append(label, badge); box.append(row);
      });
    }
    function link(label, url, primary) {
      if (!url) return;
      const a = document.createElement('a'); a.href = url; a.textContent = label; a.className = 'lp-button lp-button--' + (primary ? 'primary' : 'outline');
      a.addEventListener('click', function (e) { if (dirty) { if (!window.confirm('Discard unsaved booking changes and open the contract?')) { e.preventDefault(); return; } dirty = false; } }); box.append(a);
    }
    link(event.contract_action, event.contract_action_url || event.contract_url, true);
    link('Customize contract', event.contract_customize_url, false);
    if (event.contract_preview_url && event.contract_preview_url !== event.contract_action_url) link('Preview contract', event.contract_preview_url, false);
    link('Manage all contracts', event.contract_url, false);
    if (event.photographer_signed || event.client_signed) { const note = document.createElement('p'); note.textContent = 'Signed agreements are preserved. Material booking changes require a replacement agreement or amendment.'; box.append(note); }
    card.append(box);
  }

  if (!window.LumisScheduleEvents) {
    const dataNode = document.getElementById('schedule-event-data');
    if (dataNode) {
      window.LumisScheduleEvents = JSON.parse(dataNode.textContent).reduce(function (byId, event) {
        byId[event.drawer_id] = event;
        return byId;
      }, {});
    }
  }

    function updatePaymentSummary() {
    const total = Number(form.elements.price.value || 0);
    const raw = Number(form.elements.deposit_input.value || 0);
    const deposit = form.elements.deposit_required.checked ? (form.elements.deposit_type.value === 'percentage' ? Math.round(total * raw) / 100 : raw) : 0;
    const summary = layer.querySelector('[data-payment-summary]');
    const currency = form.elements.payment_currency.value || 'USD';
    const format = value => new Intl.NumberFormat(undefined, {style:'currency', currency, currencyDisplay:'code'}).format(value);
    layer.querySelectorAll('[data-deposit-field]').forEach(el => { el.hidden = !form.elements.deposit_required.checked; });
    const label = layer.querySelector('[data-deposit-label]');
    if (label) label.textContent = form.elements.deposit_type.value === 'percentage' ? 'Down payment (%)' : 'Down payment (' + currency + ')';
    if (summary) summary.textContent = deposit > total ? 'Down payment cannot exceed agreed fee.' : 'Down payment: ' + format(deposit) + ' · Remaining balance: ' + format(total - deposit);
  }
  form.addEventListener('input', updatePaymentSummary);
  form.addEventListener('change', updatePaymentSummary);
  function currentType() { return form.elements.event_type.value; }
  function syncSessionType() {
    const custom = form.elements.custom_session_type;
    const visible = currentType() === 'booking' && form.elements.session_type.value === '__custom__';
    custom.closest('[data-custom-session]').hidden = !visible;
    custom.disabled = !visible;
    custom.required = visible;
  }
  form.elements.session_type.addEventListener('change', syncSessionType);
  function loadSessionType(value) {
    const select = form.elements.session_type;
    const existing = Array.from(select.options).find(option => option.value === value && option.value !== '__custom__');
    select.value = existing ? existing.value : value ? '__custom__' : '';
    form.elements.custom_session_type.value = existing ? '' : (value || '');
    syncSessionType();
  }

  function syncType() {
    const type = currentType();
    layer.querySelectorAll('[data-type-fields]').forEach(function (section) {
      const visible = section.dataset.typeFields.split(' ').includes(type);
      section.hidden = !visible;
      section.querySelectorAll('[data-required-for]').forEach(function (field) {
        field.required = visible && field.dataset.requiredFor.split(' ').includes(type);
      });
    });
    syncSessionType();
    const selectedType = form.querySelector('input[name="event_type"]:checked');
    renderEditContract();

    if (!editing && selectedType) title.textContent = 'Create ' + selectedType.nextElementSibling.textContent.trim();
    checkConflict();
  }
  function syncAllDay() {
    const allDay = form.elements.all_day.checked;
    layer.querySelectorAll('[data-time-field]').forEach(function (label) {
      label.hidden = allDay;
      label.querySelector('input').required = !allDay;
    });
  }
  function checkConflict() {
    if (!form.elements.start_date.value) return;
    const type = currentType();
    const start = form.elements.start_time.value;
    conflict.hidden = form.elements.all_day.checked || !['booking', 'consultation', 'mini'].includes(type) || !(start >= '09:30' && start <= '10:30');
  }
  function resetForm() {
    form.reset();
    initialDefaults.forEach(function (value, key) {
      const field = form.elements[key];
      if (field && field.type !== 'radio' && field.type !== 'checkbox') field.value = value;
    });
    form.querySelectorAll('.has-error').forEach(function (field) { field.classList.remove('has-error'); });
    form.querySelectorAll('.lpw-field-error').forEach(function (error) { error.textContent = ''; });
    alert.hidden = true;
  }
  function close(force) {
    if (!force && dirty && !window.confirm('Discard your unsaved changes?')) return;
    layer.classList.remove('is-open');
    document.body.classList.remove('lpw-drawer-open');
    window.setTimeout(function () { layer.hidden = true; }, 220);
    dirty = false;
    if (opener) opener.focus();
  }
  function setValue(name, value) { if (form.elements[name] && value != null) form.elements[name].value = value; }
  function open(type, button, event) {
    opener = button;
    resetForm();
    editing = Boolean(event);
    activeContractEvent = event || null;
    const radio = form.querySelector('input[name="event_type"][value="' + type + '"]');
    if (radio) radio.checked = true;
    if (event) {
      form.elements.action.value = 'edit_booking';
      setValue('booking_id', event.id);
      setValue('constraint_id', event.constraint_id);
      setValue('mini_id', event.mini_id);
      title.textContent = 'Edit ' + (type === 'mini' ? 'Mini Session' : type.charAt(0).toUpperCase() + type.slice(1));
      setValue('title', event.event_title || event.display_title || event.name);
      setValue('location', event.location === 'Away' ? '' : event.location);
      setValue('notes', event.notes);
      loadSessionType(event.session_type);
      setValue('client', event.client_id);
      setValue('booking_status', event.status_key);
      setValue('price', event.booking_value);
      setValue('payment_currency', event.payment_currency || 'USD');
      form.elements.complimentary.checked = Boolean(event.pricing_confirmed && Number(event.booking_value) === 0);
      form.elements.deposit_required.checked = Number(event.deposit_amount) > 0;
      setValue('deposit_type', 'fixed');
      setValue('deposit_input', event.deposit_amount);
      setValue('deposit_due_date', event.deposit_due_date);
      setValue('balance_due_date', event.balance_due_date);
      Array.from(form.elements.team.options).forEach(function (option) {
        option.selected = (event.member_ids || []).includes(Number(option.value));
      });
      setValue('contact', event.client_id);
      setValue('related_work', event.name);
      setValue('reason', event.reason || event.name);
      setValue('mini_name', event.name);
      setValue('mini_location', event.location);
      setValue('slot_duration', event.slot_duration);
      setValue('slot_count', event.slot_count);
      setValue('buffer', event.buffer);
      setValue('capacity', event.capacity);
      const start = new Date(event.starts_at); const end = new Date(event.ends_at);
      if (event.all_day) end.setDate(end.getDate() - 1);
      setValue('start_date', start.toISOString().slice(0, 10)); setValue('end_date', end.toISOString().slice(0, 10));
      setValue('start_time', start.toTimeString().slice(0, 5)); setValue('end_time', end.toTimeString().slice(0, 5));
      form.elements.all_day.checked = event.all_day;
    }
    else {
      form.elements.action.value = type === 'booking' ? 'create_booking'
        : type === 'consultation' ? 'create_consultation'
        : type === 'mini' ? 'create_mini' : 'create_constraint';
      setValue('booking_id', '');
      setValue('constraint_id', '');
      setValue('mini_id', '');
    }
    syncType(); syncAllDay(); updatePaymentSummary();
    layer.hidden = false;
    window.requestAnimationFrame(function () { layer.classList.add('is-open'); });
    document.body.classList.add('lpw-drawer-open');
    drawer.focus();
    window.setTimeout(function () { form.elements.title.focus(); }, 230);
  }
  function validate() {
    let first = null;
    form.querySelectorAll(':invalid').forEach(function (field) {
      if (field.closest('[hidden]')) return;
      field.classList.add('has-error');
      const error = field.parentElement.querySelector('.lpw-field-error');
      if (error) error.textContent = field.validity.valueMissing ? 'This field is required.' : 'Enter a valid value.';
      if (!first) first = field;
    });
    if (form.elements.end_date.value && form.elements.start_date.value) {
      const start = form.elements.start_date.value + 'T' + (form.elements.start_time.value || '00:00');
      const end = form.elements.end_date.value + 'T' + (form.elements.end_time.value || '23:59');
      if (end <= start) { form.elements.end_date.classList.add('has-error'); first = first || form.elements.end_date; }
    }
    alert.hidden = !first;
    if (first) first.focus();
    return !first;
  }
  function toast(message) {
    const node = document.createElement('div'); node.className = 'lpw-event-form-saved'; node.setAttribute('role', 'status'); node.textContent = message;
    document.body.appendChild(node); window.setTimeout(function () { node.remove(); }, 10000);
  }

  document.querySelectorAll('[data-event-form-open]').forEach(function (button) { button.addEventListener('click', function () {
    const existing = button.dataset.eventEdit && window.LumisScheduleEvents
      ? window.LumisScheduleEvents[button.dataset.eventEdit] : null;
    open(button.dataset.eventFormOpen, button, existing);
  }); });
  form.addEventListener('input', function (event) { dirty = true; event.target.classList.remove('has-error'); checkConflict(); });
  form.addEventListener('change', function (event) { dirty = true; if (event.target.name === 'event_type') syncType(); if (event.target.name === 'all_day') syncAllDay(); checkConflict(); });
  form.addEventListener('submit', async function (event) {
    event.preventDefault();
    if (!(activeContractEvent && activeContractEvent.marketplace_booking) && !validate()) return;
    const another = event.submitter && event.submitter.value === 'another';
    const type = currentType();
    form.elements.action.value = type === 'booking'
      ? (editing ? 'edit_booking' : 'create_booking')
      : type === 'consultation'
        ? (editing ? 'edit_consultation' : 'create_consultation')
        : type === 'mini'
          ? (editing ? 'edit_mini' : 'create_mini')
          : (editing ? 'edit_constraint' : 'create_constraint');
    const submitters = form.querySelectorAll('button[type="submit"]');
    submitters.forEach(function (button) { button.disabled = true; });
    let response;
    try {
      // `action` is also the hidden operation field's name. HTML form named
      // access can therefore resolve `form.action` to that input element rather
      // than to the form's URL, producing a request for "[object HTMLInputElement]".
      response = await fetch(form.getAttribute('action'), {
        method: 'POST', body: (() => { const data = new FormData(form); if (activeContractEvent && activeContractEvent.marketplace_booking) data.set('pricing_only','1'); return data; })(),
        headers: { 'X-Requested-With': 'XMLHttpRequest' }
      });
      const contentType = response.headers.get('content-type') || '';
      const result = contentType.includes('application/json') ? await response.json() : {};
      if (!response.ok) {
        Object.keys(result.errors || {}).forEach(function (name) {
          const field = form.elements[name];
          if (!field) return;
          field.classList.add('has-error');
          const error = field.parentElement.querySelector('.lpw-field-error');
          if (error) error.textContent = result.errors[name];
        });
        alert.querySelector('span').textContent = Object.keys(result.errors || {}).length
          ? 'Please review the highlighted fields.'
          : (result.error || (response.status === 403
            ? 'You do not have permission to create this schedule event.'
            : 'The schedule event could not be saved. Try again.'));
        alert.hidden = false;
        return;
      }
      if (!contentType.includes('application/json')) throw new Error('Expected a JSON response.');
    } catch (error) {
      alert.querySelector('span').textContent = 'The schedule event could not be saved. Try again.';
      alert.hidden = false;
      return;
    } finally {
      submitters.forEach(function (button) { button.disabled = false; });
    }
    toast(editing ? 'Schedule event updated.' : 'Event saved to your schedule.');
    dirty = false;
    if (another && !editing) { const type = currentType(); open(type, opener); }
    else {
      close(false);
      window.location.reload();
    }
  });
  layer.querySelectorAll('[data-event-form-close]').forEach(function (button) { button.addEventListener('click', function () { close(false); }); });
  drawer.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') { event.preventDefault(); close(false); }
    if (event.key !== 'Tab') return;
    const focusable = Array.from(drawer.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled])')).filter(function (el) { return !el.closest('[hidden]'); });
    const first = focusable[0]; const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });
  window.addEventListener('beforeunload', function (event) { if (dirty) { event.preventDefault(); event.returnValue = ''; } });
  window.LumisScheduleEventForm = { open: open };
}());

(function () {
  const layer = document.querySelector('[data-availability-layer]');
  const opener = document.querySelector('[data-availability-open]');
  if (!layer || !opener) return;
  const drawer = layer.querySelector('.lpw-availability-drawer');
  const form = layer.querySelector('[data-availability-form]');
  if (!form) {
    function openReadonly() { layer.hidden = false; window.requestAnimationFrame(function () { layer.classList.add('is-open'); }); opener.setAttribute('aria-expanded', 'true'); document.body.classList.add('lpw-drawer-open'); layer.querySelector('.lpw-availability-drawer').focus(); }
    function closeReadonly() { layer.classList.remove('is-open'); opener.setAttribute('aria-expanded', 'false'); document.body.classList.remove('lpw-drawer-open'); window.setTimeout(function () { layer.hidden = true; opener.focus(); }, 220); }
    opener.addEventListener('click', openReadonly);
    layer.querySelectorAll('[data-availability-close]').forEach(function (button) { button.addEventListener('click', closeReadonly); });
    return;
  }
  const editor = layer.querySelector('[data-exception-editor]');
  const type = form.elements.exception_type;
  const status = layer.querySelector('[data-availability-status]');
  const saveButton = layer.querySelector('[data-availability-save]');
  let dirty = false;

  function setDirty(value) {
    dirty = value;
    saveButton.disabled = !value;
    if (value) status.textContent = 'Unsaved changes.';
  }

  function open() {
    layer.hidden = false;
    window.requestAnimationFrame(function () { layer.classList.add('is-open'); });
    opener.setAttribute('aria-expanded', 'true');
    document.body.classList.add('lpw-drawer-open');
    drawer.focus();
  }
  function close() {
    layer.classList.remove('is-open');
    opener.setAttribute('aria-expanded', 'false');
    document.body.classList.remove('lpw-drawer-open');
    window.setTimeout(function () { layer.hidden = true; opener.focus(); }, 220);
  }
  function syncException() {
    editor.querySelector('.lpw-exception-repeat').hidden = type.value !== 'recurring';
    const timed = type.value !== 'unavailable';
    form.elements.exception_start.closest('label').hidden = !timed;
    form.elements.exception_end.closest('label').hidden = !timed;
  }
  function flash(message) {
    status.textContent = message;
    status.classList.add('lpw-availability-saved');
    window.setTimeout(function () { status.classList.remove('lpw-availability-saved'); }, 1800);
  }

  opener.addEventListener('click', open);
  layer.querySelectorAll('[data-availability-close]').forEach(function (button) { button.addEventListener('click', close); });
  layer.querySelectorAll('[data-add-exception]').forEach(function (button) {
    button.addEventListener('click', function () { editor.hidden = false; type.value = button.dataset.addException; syncException(); form.elements.exception_date.focus(); });
  });
  type.addEventListener('change', syncException);
  layer.querySelector('[data-apply-days]').addEventListener('click', function () {
    const count = form.querySelectorAll('input[name="days"]:checked').length;
    flash('Working hours applied to ' + count + ' selected day' + (count === 1 ? '.' : 's.'));
  });
  layer.querySelector('[data-copy-schedule]').addEventListener('click', function () {
    form.querySelectorAll('input[name="days"]').forEach(function (day) { day.checked = day.value !== 'Sun'; });
    setDirty(true);
    flash('Monday’s schedule copied. Review selected days before saving.');
  });
  layer.querySelector('[data-save-exception]').addEventListener('click', function () {
    if (!form.elements.exception_date.value) {
      status.textContent = 'Choose a date before adding this exception.';
      status.setAttribute('role', 'alert');
      form.elements.exception_date.focus();
      return;
    }
    status.removeAttribute('role');
    const labels = { override: 'Date-specific hours', unavailable: 'Temporarily unavailable', recurring: 'Recurring blocked time' };
    const item = document.createElement('li');
    item.innerHTML = '<i class="bi bi-calendar2-x" aria-hidden="true"></i><span><small>' + labels[type.value] + '</small><strong>' + labels[type.value] + '</strong><time>' + form.elements.exception_date.value + (type.value === 'unavailable' ? ' · All day' : ' · ' + form.elements.exception_start.value + '–' + form.elements.exception_end.value) + '</time></span><button type="button" aria-label="Remove ' + labels[type.value] + '"><i class="bi bi-trash" aria-hidden="true"></i></button>';
    layer.querySelector('[data-exception-list]').appendChild(item);
    editor.hidden = true; setDirty(true); flash('Exception added. Save to publish this change.');
  });
  layer.querySelector('[data-exception-list]').addEventListener('click', function (event) {
    const button = event.target.closest('button');
    if (button) { button.closest('li').remove(); setDirty(true); flash('Exception removed. Save to publish this change.'); }
  });
  form.addEventListener('input', function () { setDirty(true); });
  form.addEventListener('change', function () { setDirty(true); });
  form.addEventListener('submit', function (event) {
    event.preventDefault();
    if (!form.reportValidity()) return;
    saveButton.disabled = true;
    saveButton.setAttribute('aria-busy', 'true');
    saveButton.textContent = 'Saving…';
    status.textContent = 'Saving availability…';
    const member = form.elements.member.value;
    window.localStorage.setItem('lpw-availability-' + member, JSON.stringify(Object.fromEntries(new FormData(form).entries())));
    setDirty(false);
    saveButton.removeAttribute('aria-busy');
    saveButton.textContent = 'Save Availability';
    flash('Availability saved. Client booking rules are now up to date.');
    window.setTimeout(close, 650);
  });
  drawer.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') close();
    if (event.key !== 'Tab') return;
    const focusable = Array.from(drawer.querySelectorAll('button:not([hidden]),input:not([hidden]),select:not([hidden])')).filter(function (node) { return !node.closest('[hidden]'); });
    if (event.shiftKey && document.activeElement === focusable[0]) { event.preventDefault(); focusable[focusable.length - 1].focus(); }
    else if (!event.shiftKey && document.activeElement === focusable[focusable.length - 1]) { event.preventDefault(); focusable[0].focus(); }
  });
  window.addEventListener('beforeunload', function (event) { if (dirty && !layer.hidden) { event.preventDefault(); event.returnValue = ''; } });
}());

(function () {
  const layer = document.querySelector('[data-move-layer]');
  const dataNode = document.getElementById('schedule-event-data');
  if (!layer || !dataNode) return;
  const events = JSON.parse(dataNode.textContent);
  const byDrawer = Object.fromEntries(events.map(function (item) { return [item.drawer_id, item]; }));
  const checks = layer.querySelector('[data-move-checks]');
  const error = layer.querySelector('[data-move-error]');
  const save = layer.querySelector('[data-move-save]');
  let pending = null; let opener = null;

  function csrf() {
    return document.querySelector('[data-schedule-csrf] input[name="csrfmiddlewaretoken"]')?.value || '';
  }
  function request(url, body) {
    return fetch(url, {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf()}, body: JSON.stringify(body)})
      .then(function (response) { return response.json().then(function (json) { if (!response.ok) throw json; return json; }); });
  }
  function formatRange(start, end) {
    const options = {weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'};
    return new Intl.DateTimeFormat(undefined, options).format(start) + ' – ' + new Intl.DateTimeFormat(undefined, {hour: 'numeric', minute: '2-digit'}).format(end);
  }
  function close() { layer.hidden = true; document.body.classList.remove('lpw-drawer-open'); if (opener) opener.focus(); }
  function render(result) {
    const start = new Date(result.starts_at); const end = new Date(result.ends_at);
    layer.querySelector('[data-move-time]').textContent = formatRange(start, end);
    checks.innerHTML = result.checks.map(function (item) {
      return '<div class="lpw-move-check' + (item.ok ? '' : ' is-warning') + '"><i class="bi ' + (item.ok ? 'bi-check-circle-fill' : 'bi-exclamation-triangle-fill') + '"></i><strong>' + item.label + '</strong><small>' + item.detail + '</small></div>';
    }).join('');
    save.disabled = result.blocking;
  }
  function preview(button, start, duration) {
    const item = byDrawer[button.dataset.movableEvent];
    if (!item || !item.persisted) return;
    opener = button; pending = {url: button.dataset.moveUrl, starts_at: start.toISOString(), duration_minutes: duration, previous: {starts_at: item.starts_at, duration_minutes: Math.round((new Date(item.ends_at) - new Date(item.starts_at)) / 60000)}};
    error.hidden = true; checks.innerHTML = '<div class="lpw-schedule-loading">Checking conflicts, availability, blocked time, buffers, and travel…</div>';
    save.disabled = true; layer.hidden = false; document.body.classList.add('lpw-drawer-open'); layer.querySelector('.lpw-move-dialog').focus();
    request(pending.url, {starts_at: pending.starts_at, duration_minutes: duration, preview: true}).then(render).catch(function (problem) { error.textContent = problem.error || 'The schedule check could not be completed. Try again.'; error.hidden = false; });
  }
  function toast(previous) {
    const node = document.createElement('div'); node.className = 'lpw-event-form-saved lpw-undo-toast'; node.setAttribute('role', 'status');
    node.innerHTML = '<span>Schedule updated.</span><button type="button">Undo</button>';
    document.body.appendChild(node);
    const timer = window.setTimeout(function () { node.remove(); }, 10000);
    node.querySelector('button').addEventListener('click', function () {
      clearTimeout(timer); request(pending.url, {starts_at: previous.starts_at, duration_minutes: previous.duration_minutes, preview: false}).then(function () { window.location.reload(); }).catch(function () { node.querySelector('span').textContent = 'Undo failed. Refresh and try again.'; });
    });
  }
  document.querySelectorAll('[data-movable-event]').forEach(function (button) {
    button.setAttribute('aria-describedby', 'schedule-move-help');
    button.addEventListener('dragstart', function (event) { event.dataTransfer.setData('text/plain', button.dataset.movableEvent); button.classList.add('is-dragging'); });
    button.addEventListener('dragend', function () { button.classList.remove('is-dragging'); });
    button.addEventListener('keydown', function (event) {
      if (!event.altKey || !['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(event.key)) return;
      event.preventDefault(); const item = byDrawer[button.dataset.movableEvent]; const start = new Date(item.starts_at); let duration = Math.round((new Date(item.ends_at) - start) / 60000);
      if (event.key === 'ArrowUp' || event.key === 'ArrowDown') duration = Math.max(30, duration + (event.key === 'ArrowDown' ? 15 : -15));
      else start.setDate(start.getDate() + (event.key === 'ArrowRight' ? 1 : -1));
      preview(button, start, duration);
    });
  });
  document.querySelectorAll('[data-drop-date]').forEach(function (cell) {
    cell.addEventListener('dragover', function (event) { event.preventDefault(); cell.classList.add('is-drop-target'); });
    cell.addEventListener('dragleave', function () { cell.classList.remove('is-drop-target'); });
    cell.addEventListener('drop', function (event) {
      event.preventDefault(); cell.classList.remove('is-drop-target'); const button = document.querySelector('[data-movable-event="' + event.dataTransfer.getData('text/plain') + '"]'); if (!button) return;
      const item = byDrawer[button.dataset.movableEvent]; const start = new Date(item.starts_at); const parts = cell.dataset.dropDate.split('-'); start.setFullYear(+parts[0], +parts[1] - 1, +parts[2]); preview(button, start, Math.round((new Date(item.ends_at) - new Date(item.starts_at)) / 60000));
    });
  });
  layer.querySelectorAll('[data-move-close]').forEach(function (button) { button.addEventListener('click', close); });
  save.addEventListener('click', function () {
    save.disabled = true; error.hidden = true;
    request(pending.url, {starts_at: pending.starts_at, duration_minutes: pending.duration_minutes, preview: false}).then(function () { const previous = pending.previous; close(); toast(previous); window.setTimeout(function () { window.location.reload(); }, 10200); }).catch(function (problem) { save.disabled = false; error.textContent = problem.error || 'This change could not be saved.'; error.hidden = false; if (problem.checks) render(problem); });
  });
  layer.querySelector('.lpw-move-dialog').addEventListener('keydown', function (event) { if (event.key === 'Escape') close(); });
}());

document.addEventListener('click', async (event) => {
  const button = event.target.closest('[data-copy-text]');
  if (!button) return;
  await navigator.clipboard.writeText(button.dataset.copyText);
  const label = button.textContent;
  button.textContent = 'Copied';
  window.setTimeout(() => { button.textContent = label; }, 1500);
});

(function () {
  const button = document.querySelector('[data-team-filter-open]');
  const filters = document.querySelector('[data-team-filters]');
  if (!button || !filters) return;
  button.addEventListener('click', function () {
    const open = filters.classList.toggle('is-open');
    button.setAttribute('aria-expanded', String(open));
  });
})();
(function () {
  const form = document.querySelector('[data-invitation-form]');
  if (!form) return;
  const role = form.querySelector('[data-invitation-role]');
  const summary = form.querySelector('[data-role-summary]');
  const submit = form.querySelector('[data-invitation-submit]');
  const descriptions = {
    studio_manager: ['Studio Manager access', 'Operational access to clients, galleries, bookings, scheduling, assignments, operational analytics, and permitted AI tools.'],
    photographer: ['Photographer access', 'Access only to assigned bookings, clients, galleries, schedule, AI tools, and personal performance.']
  };
  role.addEventListener('change', function () {
    const copy = descriptions[role.value]; summary.querySelector('strong').textContent = copy[0]; summary.querySelector('p').textContent = copy[1];
  });
  form.addEventListener('submit', function () {
    submit.disabled = true; submit.classList.add('is-sending'); submit.querySelector('span').textContent = 'Sending…';
  });
}());

(function () {
  const form = document.querySelector('[data-dirty-form]');
  if (!form) return;
  let dirty = false;
  const status = form.querySelector('[data-save-status]');
  form.addEventListener('change', function () { dirty = true; if (status) status.textContent = 'Unsaved changes'; });
  form.addEventListener('input', function () { dirty = true; if (status) status.textContent = 'Unsaved changes'; });
  form.addEventListener('submit', function () { dirty = false; });
  window.addEventListener('beforeunload', function (event) { if (dirty) { event.preventDefault(); event.returnValue = ''; } });
  form.querySelectorAll('[data-confirm-access]').forEach(function (access) {
    access.addEventListener('click', function (event) {
      if (!window.confirm(access.textContent.trim() + ' this member’s studio access?')) event.preventDefault();
    });
  });
})();
/* Team-performance metric methodology drawer. */
(() => {
  const layer = document.querySelector('[data-definition-layer]');
  if (!layer) return;
  const drawer = layer.querySelector('[role="dialog"]');
  let returnFocus = null;
  const open = (key, trigger) => {
    returnFocus = trigger;
    layer.hidden = false;
    document.body.style.overflow = 'hidden';
    drawer.focus();
    if (key) layer.querySelector(`[data-definition="${key}"]`)?.scrollIntoView({ block: 'start' });
  };
  const close = () => {
    layer.hidden = true;
    document.body.style.overflow = '';
    returnFocus?.focus();
  };
  document.querySelectorAll('[data-definitions-open]').forEach(button => button.addEventListener('click', () => open(null, button)));
  document.querySelectorAll('[data-definition-key]').forEach(button => button.addEventListener('click', () => open(button.dataset.definitionKey, button)));
  layer.querySelectorAll('[data-definitions-close]').forEach(button => button.addEventListener('click', close));
  document.addEventListener('keydown', event => { if (event.key === 'Escape' && !layer.hidden) close(); });
})();

/* Lightweight contract editor controls. */
(() => {
  const editor = document.querySelector('#id_content');
  if (!editor) return;
  const replaceSelection = (replacement) => {
    const start = editor.selectionStart;
    const end = editor.selectionEnd;
    editor.setRangeText(replacement, start, end, 'end');
    editor.focus();
    editor.dispatchEvent(new Event('input', { bubbles: true }));
  };
  document.querySelectorAll('[data-contract-merge]').forEach(button => {
    button.addEventListener('click', () => replaceSelection(`{{ ${button.dataset.contractMerge} }}`));
  });
  document.querySelectorAll('[data-contract-format]').forEach(button => {
    button.addEventListener('click', () => {
      const tag = button.dataset.contractFormat;
      const start = editor.selectionStart;
      const selected = editor.value.slice(start, editor.selectionEnd);
      const content = selected || 'Text';
      replaceSelection(`<${tag}>${content}</${tag}>`);
      if (!selected) editor.setSelectionRange(start + tag.length + 2, start + tag.length + 2 + content.length);
    });
  });
  document.querySelectorAll('[data-contract-list]').forEach(button => {
    button.addEventListener('click', () => {
      const tag = button.dataset.contractList;
      const selected = editor.value.slice(editor.selectionStart, editor.selectionEnd) || 'List item';
      const items = selected.split(/\r?\n/).filter(Boolean).map(item => `<li>${item}</li>`).join('');
      replaceSelection(`<${tag}>${items}</${tag}>`);
    });
  });
  document.querySelector('[data-contract-clear]')?.addEventListener('click', () => {
    const selected = editor.value.slice(editor.selectionStart, editor.selectionEnd);
    if (selected) replaceSelection(selected.replace(/<\/?(?:strong|em|u|ul|ol|li)>/g, ''));
  });
})();


/* Gallery action dropdown: dismiss on outside click without swallowing page actions. */
(() => {
  const selector = '.lp-gw-actions-menu, .lp-album-title .lpw-gallery-menu';
  document.addEventListener('click', event => {
    document.querySelectorAll(selector).forEach(menu => {
      if (!menu.open || menu.contains(event.target)) return;
      // Keep nested confirmation dialogs visible until they are resolved.
      if (menu.querySelector('dialog[open]')) return;
      menu.open = false;
    });
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || event.defaultPrevented) return;
    const menu = event.target.closest?.(selector);
    if (!menu?.open || menu.querySelector('dialog[open]')) return;
    menu.open = false;
    menu.querySelector('summary')?.focus();
    event.preventDefault();
  });
})();

/* Album cover preview: delegated listeners also support the AJAX details drawer. */
(() => {
  const urls = new WeakMap();
  function update(editor) {
    const input = editor.querySelector('input[type=file]');
    const preview = editor.querySelector('[data-cover-preview]');
    const original = editor.querySelector('[data-cover-original]');
    const empty = editor.querySelector('[data-cover-empty]');
    const reset = editor.querySelector('[data-cover-reset]');
    const status = editor.querySelector('[data-cover-status]');
    const stage = editor.querySelector('[data-cover-drop]');
    if (!input || !preview || !status) return;
    const previous = urls.get(editor);
    if (previous) URL.revokeObjectURL(previous);
    urls.delete(editor);
    preview.removeAttribute('src');
    const file = input.files?.[0];
    const image = file && (!file.type || file.type.startsWith('image/'));
    if (image) {
      const url = URL.createObjectURL(file);
      urls.set(editor, url);
      preview.src = url;
    }
    preview.hidden = !image;
    if (original) original.hidden = !!image;
    empty.hidden = !!original || !!image;
    reset.hidden = !file;
    stage.classList.toggle('has-cover', !!original || !!image);
    status.textContent = file ? (image ? 'New cover: ' + file.name : 'Selected file is not an image. Choose an image file.') : (original ? 'Current cover · choose a file to replace' : 'No cover selected');
  }
  document.addEventListener('change', event => {
    const input = event.target.closest?.('[data-album-cover-editor] input[type=file]');
    if (input) update(input.closest('[data-album-cover-editor]'));
  });
  document.addEventListener('click', event => {
    const reset = event.target.closest?.('[data-cover-reset]');
    if (!reset) return;
    const editor = reset.closest('[data-album-cover-editor]');
    const input = editor.querySelector('input[type=file]');
    input.value = '';
    update(editor);
    input.focus();
  });
  for (const type of ['dragover','dragleave','drop']) {
    document.addEventListener(type, event => {
      const stage = event.target.closest?.('[data-cover-drop]');
      if (!stage) return;
      event.preventDefault();
      stage.classList.toggle('is-dragover', type === 'dragover');
      if (type !== 'drop') return;
      const editor = stage.closest('[data-album-cover-editor]');
      const input = editor.querySelector('input[type=file]');
      const file = event.dataTransfer?.files?.[0];
      if (!file) return;
      if (file.type && !file.type.startsWith('image/')) {
        editor.querySelector('[data-cover-status]').textContent = 'Choose an image file.';
        return;
      }
      try {
        const transfer = new DataTransfer();
        transfer.items.add(file);
        input.files = transfer.files;
        update(editor);
      } catch {
        editor.querySelector('[data-cover-status]').textContent = 'Use the file chooser to select your cover.';
      }
    });
  }
  // Release object URLs before a dynamically loaded drawer is discarded.
  document.addEventListener('close', event => {
    event.target.querySelectorAll?.('[data-album-cover-editor]').forEach(editor => {
      const url = urls.get(editor);
      if (url) URL.revokeObjectURL(url);
      urls.delete(editor);
    });
  }, true);
})();
