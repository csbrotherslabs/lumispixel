"use strict";
document.querySelectorAll("[data-assignee-picker]").forEach(function(picker){
    const form=picker.closest("form"), queue=form.querySelector('[name="queue"]'), select=picker.querySelector('[name="assignee"]');
    const search=picker.querySelector('input[type="search"]'), button=picker.querySelector("[data-assignee-search]"), status=picker.querySelector("[data-assignee-status]");
    let generation=0, queueChanged=false;
    async function load(changed){
        const version=++generation, selected=changed?"":select.value, previous=select.selectedOptions[0];
        if(changed){queueChanged=true;select.replaceChildren(new Option("Unassigned",""));search.value="";}
        status.textContent="Loading eligible employees…";
        select.disabled=true;
        const save=form.querySelector('button[type="submit"]');
        if(save)save.disabled=true;
        try{
            const url=new URL(picker.dataset.url,window.location.origin);
            url.searchParams.set("queue",queue.value);url.searchParams.set("q",search.value);
            const response=await fetch(url,{credentials:"same-origin",headers:{"Accept":"application/json"}});
            if(!response.ok)throw Error("request failed");
            const data=await response.json();
            if(version!==generation)return;
            select.replaceChildren(new Option("Unassigned",""));
            data.results.forEach(function(row){select.add(new Option(row.label,row.id));});
            if(selected&&!data.results.some(row=>row.id===selected)&&previous)select.add(new Option(previous.textContent,selected));
            select.value=selected;
            queueChanged=false;
            status.textContent=data.more?"Showing 50 employees. Refine your search.":data.results.length+" eligible employees found.";
        }catch(error){if(version===generation)status.textContent="Search unavailable. Try again before saving.";}
        finally{if(version===generation){select.disabled=false;if(save)save.disabled=queueChanged;}}
    }
    queue.addEventListener("change",()=>load(true));
    button.addEventListener("click",()=>load(false));
    search.addEventListener("keydown",event=>{if(event.key==="Enter"){event.preventDefault();load(false);}});
});
