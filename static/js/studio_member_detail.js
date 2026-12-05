(() => {
 const root=document.querySelector('[data-member-profile]'); if(!root)return;
 const tabs=[...root.querySelectorAll('.lpm-profile-tabs a')];
 const groups={profile:['profile'],access:['access'],availability:['availability','exceptions'],assignments:['assignments','assign-booking'],activity:['activity']};
 const form=root.querySelector('.lpm-profile-form');
 const show=()=>{const hash=location.hash.slice(1);const key=Object.keys(groups).find(k=>groups[k].includes(hash))||'profile';
 Object.entries(groups).forEach(([k,ids])=>ids.forEach(id=>{const el=document.getElementById(id);if(el)el.hidden=k!==key;}));
 tabs.forEach(a=>{if(a.hash==='#'+key)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');});
 const bar=form?.querySelector('.lpm-savebar');if(bar)bar.hidden=!['profile','access','availability'].includes(key);
 };
 tabs.forEach(a=>a.addEventListener('click',e=>{e.preventDefault();history.replaceState(null,'',a.hash);show();}));
 window.addEventListener('hashchange',show);
 form?.addEventListener('input',()=>{form.querySelector('[data-save-status]').textContent='Unsaved changes';});
 form?.addEventListener('invalid',e=>{const section=e.target.closest('section[id]');if(section&&section.hidden){history.replaceState(null,'','#'+section.id);show();}},true);
 show();
})();