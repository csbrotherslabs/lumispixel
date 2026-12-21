document.querySelectorAll('[data-inv-open]').forEach(button=>button.addEventListener('click',()=>{const dialog=document.getElementById('inv-'+button.dataset.invOpen);if(!dialog)return;const select=dialog.querySelector('[name=payment_id]');if(select&&button.dataset.payment)select.value=button.dataset.payment;dialog.showModal()}));document.querySelectorAll('[data-inv-close]').forEach(button=>button.addEventListener('click',()=>button.closest('dialog').close()));

(function () {
  const menu = document.querySelector('.inv-hero-actions details');
  if (!menu) return;
  document.addEventListener('click', function (event) {
    if (menu.open && !menu.contains(event.target)) menu.open = false;
  });
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && menu.open) {
      menu.open = false;
      menu.querySelector('summary').focus();
    }
  });
}());
