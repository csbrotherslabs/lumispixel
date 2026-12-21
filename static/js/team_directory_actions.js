(() => {
 const menus = [...document.querySelectorAll('.lpm-row-actions')];
 function closeAll(except) { menus.forEach(m => { if(m !== except) m.open = false; }); }
 function position(m) { const r=m.querySelector('summary').getBoundingClientRect(), p=m.querySelector('.lpm-row-menu'); p.style.left=Math.max(8,Math.min(r.right-p.offsetWidth,innerWidth-p.offsetWidth-8))+'px'; p.style.top=Math.max(8,r.bottom+p.offsetHeight+8>innerHeight?r.top-p.offsetHeight-5:r.bottom+5)+'px'; }
 menus.forEach(m=>m.addEventListener('toggle',()=>{if(m.open){closeAll(m);position(m);}}));
 document.addEventListener('click',e=>{const b=e.target.closest('[data-directory-preview]');if(b){closeAll();document.getElementById(b.dataset.directoryPreview)?.showModal();}else if(!e.target.closest('.lpm-row-actions'))closeAll();});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'){const m=menus.find(m=>m.open);closeAll();m?.querySelector('summary').focus();}});
 window.addEventListener('resize',()=>closeAll());window.addEventListener('scroll',()=>closeAll(),true);
})();