(() => {
 const menus = [...document.querySelectorAll('.lpt-page .lpt-more-actions')];
 document.addEventListener('click', event => {
   menus.forEach(menu => { if (menu.open && (!menu.contains(event.target) || event.target.closest('a, [data-schedule-event], [data-event-form-open]'))) menu.open = false; });
 });
 document.addEventListener('keydown', event => {
   if (event.key === 'Escape') menus.forEach(menu => { if (menu.open) { menu.open = false; menu.querySelector('summary').focus(); } });
 });
})();
