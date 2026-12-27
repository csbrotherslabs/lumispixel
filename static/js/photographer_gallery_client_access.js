(function(){
  const root=document.querySelector('.lp-access-modern');
  if(!root||root.dataset.inviteActionsReady==='true')return;
  root.dataset.inviteActionsReady='true';

  // Refresh only activity cells. Leave any in-progress review or confirmation intact.
  const invitations=root.querySelector('[data-activity-url]');
  const finder=root.querySelector('.gw-find');
  const rowsByClient=Array.from(root.querySelectorAll('[data-invite-row]'));
  // Detail rows belong to their client. Measure the next client boundary so
  // wrapped names, expanded reviews and the sticky header all fit.
  const list=root.querySelector('.lp-access-table');
  const table=list?.querySelector('table');
  const desktop=window.matchMedia('(min-width:901px)');
  const pageSize=20;
  function sizeClientList(){
    if(!table)return;
    const next=desktop.matches && table.querySelectorAll('[data-invite-row]:not([hidden])')[pageSize];
    if(!next){
      list.style.removeProperty('--client-list-height');
      return;
    }
    const height=next.getBoundingClientRect().top-table.getBoundingClientRect().top;
    list.style.setProperty('--client-list-height',Math.ceil(height+2*list.clientTop)+'px');
  }
  if(table && rowsByClient.length>pageSize){
    if(window.ResizeObserver)new ResizeObserver(sizeClientList).observe(table);
    else window.addEventListener('resize',sizeClientList);
    desktop.addEventListener('change',sizeClientList);
    sizeClientList();
  }
  function filterInvitations(){
    if(!finder)return;
    const query=finder.querySelector('[data-find-client]').value.trim().toLowerCase();
    const status=finder.querySelector('[data-find-status]').value;
    let visible=0;
    for(const row of rowsByClient){
      const identity=(row.dataset.clientName+' '+row.cells[0].textContent).toLowerCase();
      const badge=row.querySelector('.lp-invite-status');
      const show=identity.includes(query) && (!status || badge.classList.contains('is-'+status));
      const detail=document.getElementById('invite-actions-'+row.dataset.inviteRow);
      if(!show && detail?.contains(document.activeElement))continue;
      row.hidden=!show;
      if(detail)detail.hidden=!show || row.querySelector('[data-invite-actions-toggle]').getAttribute('aria-expanded')!=='true';
      if(show)visible++;
    }
    if(rowsByClient.length>pageSize)sizeClientList();
    finder.querySelector('output').textContent=visible ? visible+' of '+rowsByClient.length : 'No matching clients';
  }
  if(finder){
    finder.hidden=false;
    finder.addEventListener('input',filterInvitations);
    finder.querySelector('[data-find-reset]').addEventListener('click',()=>{
      finder.querySelector('[data-find-client]').value='';
      finder.querySelector('[data-find-status]').value='';
      filterInvitations();
      finder.querySelector('[data-find-client]').focus();
    });
    filterInvitations();
  }
  const activityRows=new Map(Array.from(root.querySelectorAll('[data-invite-row]'))
    .filter(row=>row.querySelector('.lp-invite-status.is-pending, .lp-invite-status.is-active'))
    .map(row=>[row.dataset.inviteRow,row]));
  if(invitations && activityRows.size){
    let busy=false, last=0;
    const refresh=async()=>{
      if(document.hidden || busy || Date.now()-last<2000)return;
      busy=true;
      last=Date.now();
      try{
        const ids=Array.from(activityRows.keys());
        for(let i=0;i<ids.length && !document.hidden;i+=100){
          const url=new URL(invitations.dataset.activityUrl,location.origin);
          ids.slice(i,i+100).forEach(id=>url.searchParams.append('id',id));
          const response=await fetch(url,{mode:'same-origin',cache:'no-store',redirect:'error'});
          if(!response.ok)return;
          const {rows}=await response.json();
          for(const item of rows){
            const row=activityRows.get(item.id);
            if(!row || !['pending','active'].includes(item.status))continue;
            const badge=row.querySelector('.lp-invite-status');
            const access=row.querySelector('[data-invite-access]');
            if(access.textContent!==item.access)access.textContent=item.access;
            if(!badge.classList.contains('is-'+item.status)){
              badge.classList.remove('is-pending','is-active');
              badge.classList.add('is-'+item.status);
              badge.replaceChildren(document.createElement('i'),item.label);
              if(finder?.querySelector('[data-find-status]').value)filterInvitations();
            }
          }
        }
      }catch{ /* Keep the last known values during network interruptions. */ }
      finally{busy=false;}
    };
    document.addEventListener('visibilitychange',refresh);
    window.addEventListener('focus',refresh);
    window.addEventListener('pageshow',event=>{if(event.persisted)refresh();});
    window.setInterval(refresh,15000);
  }

  const modal=document.getElementById('lp-invite-confirm-modal');
  const modalDialog=modal?.querySelector('.lp-invite-confirm-modal__dialog');
  const confirmForm=document.getElementById('lp-invite-confirm-form');
  const idInput=document.getElementById('lp-invite-confirm-id');
  const actionInput=document.getElementById('lp-invite-confirm-action');
  const title=document.getElementById('lp-invite-confirm-title');
  const copy=document.getElementById('lp-invite-confirm-copy');
  const submit=document.getElementById('lp-invite-confirm-submit');
  const defaultConfirmAction=`${window.location.pathname}${window.location.search}`;
  let lastTrigger=null;

  const galleryMatch=window.location.pathname.match(/\/photographer\/workspace\/(?:studios\/\d+\/)?galleries\/(\d+)\//);
  const galleryId=galleryMatch?.[1];
  const csrf=confirmForm?.querySelector('input[name="csrfmiddlewaretoken"]')?.value;
  if(galleryId&&csrf){
    root.querySelectorAll('[data-invite-confirm][data-invitation-id]').forEach((button)=>{
      const panel=button.closest('.lp-invite-action-buttons');
      const invitationId=button.dataset.invitationId;
      if(!panel||!invitationId||panel.querySelector('[data-gallery-share-link]'))return;
      const form=document.createElement('form');
      form.method='post';
      const studioRoot=window.location.pathname.match(/^(.*\/photographer\/workspace\/studios\/\d+\/)/)?.[1];
      form.action=studioRoot?`${studioRoot}external/galleries/share-link/${galleryId}/${invitationId}/`:`/galleries/share-link/${galleryId}/${invitationId}/`;
      form.dataset.galleryShareLink='true';
      form.style.display='inline-flex';
      const token=document.createElement('input');
      token.type='hidden';token.name='csrfmiddlewaretoken';token.value=csrf;
      const share=document.createElement('button');
      share.type='submit';share.className='lpw-btn lpw-btn-primary';share.textContent='Create secure link';
      form.append(token,share);
      panel.prepend(form);
    });
  }

  const closeExpandedRows=(exceptId)=>{
    root.querySelectorAll('[data-invite-actions-toggle]').forEach((toggle)=>{
      const rowId=toggle.dataset.inviteActionsToggle;
      if(rowId===exceptId)return;
      const row=document.getElementById(rowId);
      toggle.setAttribute('aria-expanded','false');
      toggle.parentElement.querySelector('.lp-review-light')?.setAttribute('aria-expanded','false');
      if(row)row.hidden=true;
    });
  };

  root.addEventListener('click',(event)=>{
    const toggle=event.target.closest('[data-invite-actions-toggle],.lp-review-light')?.closest('.lp-invite-controls')?.querySelector('[data-invite-actions-toggle]');
    if(toggle){
      const rowId=toggle.dataset.inviteActionsToggle;
      const row=document.getElementById(rowId);
      const willOpen=toggle.getAttribute('aria-expanded')!=='true';
      closeExpandedRows(willOpen?rowId:null);
      toggle.setAttribute('aria-expanded',String(willOpen));
      toggle.parentElement.querySelector('.lp-review-light')?.setAttribute('aria-expanded',String(willOpen));
      if(row)row.hidden=!willOpen;
      if(willOpen && event.target.closest('.lp-review-light')) (row?.querySelector('.gd-panel[data-priority]') || row?.querySelector('article, .gd-panel'))?.focus();
      return;
    }

    const actionButton=event.target.closest('[data-invite-confirm]');
    if(!actionButton||!modal||!confirmForm)return;
    lastTrigger=actionButton;
    const action=actionButton.dataset.action;
    const actionLabel=actionButton.dataset.actionLabel||'Confirm action';
    const clientName=actionButton.dataset.clientName||'this client';
    const invitationId=actionButton.dataset.invitationId;

    confirmForm.action=action==='resend'&&actionButton.dataset.resendUrl?actionButton.dataset.resendUrl:defaultConfirmAction;
    idInput.value=invitationId||'';
    actionInput.value=action||'';
    title.textContent=actionLabel;
    copy.textContent=`Are you sure you want to ${actionLabel.toLowerCase()} for ${clientName}?`;
    submit.textContent=actionButton.dataset.submitLabel||(action==='remove'?'Remove':action==='disable'?'Disable':'Resend');
    modal.classList.toggle('is-danger',action==='remove');
    modal.hidden=false;
    document.body.classList.add('lp-invite-modal-open');
    requestAnimationFrame(()=>modalDialog?.focus());
  });

  const closeModal=()=>{
    if(!modal||modal.hidden)return;
    modal.hidden=true;
    modal.classList.remove('is-danger');
    document.body.classList.remove('lp-invite-modal-open');
    lastTrigger?.focus();
  };

  root.querySelector('[data-review-focus]')?.click();
  const target=document.getElementById(location.hash.slice(1));
  if(target && root.contains(target) && target.matches('.lp-owner-review article, .lp-removal-review .gd-panel') && !target.closest('[hidden]')){
    target.focus();
    target.scrollIntoView({block:'center'});
  }
  const success=root.querySelector('[data-selection-removed]');
  if(success){
    const url=new URL(location.href);
    url.searchParams.delete('removal');
    if(url.hash==='#gallery-deletion') url.hash='';
    history.replaceState(history.state,'',url);
    setTimeout(()=>{
      const row=success.closest('.lp-invite-actions-row');
      if(row && document.activeElement===success){
        root.querySelector('[data-invite-actions-toggle="'+row.id+'"]')?.focus({preventScroll:true});
      }
      success.closest('[data-removal-complete]')?.remove();
    },4500);
  }
  root.querySelectorAll('.lp-review-light.is-complete').forEach(light=>{
    setTimeout(()=>{
      const panel=document.getElementById(light.getAttribute('aria-controls'));
      panel?.querySelector('[data-removal-complete]')?.remove();
      const idle = document.createElement('span');
      idle.className = 'ca-idle';
      idle.setAttribute('role', 'img');
      idle.title = 'No request alert';
      idle.setAttribute('aria-label', idle.title);
      light.replaceWith(idle);
    },4500);
  });

  modal?.addEventListener('click',(event)=>{
    if(event.target.closest('[data-invite-modal-close]'))closeModal();
  });

  document.addEventListener('keydown',(event)=>{
    if(event.key==='Escape'&&modal&&!modal.hidden){
      event.preventDefault();
      closeModal();
      return;
    }
    if(event.key!=='Tab'||!modal||modal.hidden||!modalDialog)return;
    const focusable=[...modalDialog.querySelectorAll('button:not([disabled]),[href],input:not([type="hidden"]),select,textarea,[tabindex]:not([tabindex="-1"])')];
    if(!focusable.length)return;
    const first=focusable[0];
    const last=focusable[focusable.length-1];
    if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}
    else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}
  });
})();


// Stable gallery link and QR actions.
(() => {
  const copyButton = document.querySelector('[data-copy-stable-gallery]');
  const input = document.querySelector('#stable-gallery-url');
  copyButton?.addEventListener('click', async () => {
    if (!input) return;
    try { await navigator.clipboard.writeText(input.value); copyButton.innerHTML = '<i class="bi bi-check2"></i>Copied'; setTimeout(() => { copyButton.innerHTML = '<i class="bi bi-copy"></i>Copy Link'; }, 1600); }
    catch (_) { input.select(); document.execCommand('copy'); }
  });
  document.querySelector('[data-print-stable-qr]')?.addEventListener('click', () => {
    const image = document.querySelector('.lp-gallery-qr-card__preview img');
    if (!image) return;
    const win = window.open('', '_blank', 'width=640,height=760');
    if (!win) return;
    win.document.write('<!doctype html><title>Gallery QR</title><body style="font-family:system-ui;text-align:center;padding:48px"><h1>'+document.title.replace(/</g,'&lt;')+'</h1><img src="'+image.src+'" style="width:360px;max-width:80vw"><p>Scan to open this LumisPixel gallery</p></body>');
    win.document.close(); win.focus(); win.print();
  });
})();
