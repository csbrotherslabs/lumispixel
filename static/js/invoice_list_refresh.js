(() => {
 const menus = [...document.querySelectorAll('.lpw-invoice-row-menu')];
 function closeAll(except) { menus.forEach(menu => { if(menu !== except) menu.open = false; }); }
 menus.forEach(menu => menu.addEventListener('toggle', () => {
   if (!menu.open) return;
   closeAll(menu);
   const trigger = menu.querySelector('summary'), panel = menu.querySelector('div');
   const rect = trigger.getBoundingClientRect();
   panel.style.left = Math.max(8, Math.min(rect.right - panel.offsetWidth, innerWidth - panel.offsetWidth - 8)) + 'px';
   panel.style.top = Math.max(8, rect.bottom + panel.offsetHeight + 8 > innerHeight ? rect.top - panel.offsetHeight - 6 : rect.bottom + 6) + 'px';
 }));
 document.addEventListener('click', e => { if (!e.target.closest('.lpw-invoice-row-menu')) closeAll(); });
 document.addEventListener('keydown', e => { if(e.key === 'Escape') { const open = menus.find(m=>m.open); closeAll(); if(open) open.querySelector('summary').focus(); } });
 window.addEventListener('resize', () => closeAll());
 window.addEventListener('scroll', e => { if(!e.target.closest?.('.lpw-invoice-row-menu')) closeAll(); }, true);
})();