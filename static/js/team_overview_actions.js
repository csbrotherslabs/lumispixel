(() => {
 const menus = [...document.querySelectorAll('.lpt-page .lpt-more-actions')];
 document.addEventListener('click', event => {
   menus.forEach(menu => { if (menu.open && (!menu.contains(event.target) || event.target.closest('a, [data-team-preview]'))) menu.open = false; });
   const button = event.target.closest('[data-team-preview]');
   if (button) { const dialog = document.getElementById(button.dataset.teamPreview); if (dialog && !dialog.open) dialog.showModal(); }
 });
 document.addEventListener('keydown', event => {
   if (event.key === 'Escape') menus.forEach(menu => { if (menu.open) { menu.open = false; menu.querySelector('summary').focus(); } });
 });
})();
