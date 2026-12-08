'use strict';
document.addEventListener('htmx:configRequest', e => {e.detail.headers['X-CSRF-Token']=document.querySelector('meta[name="csrf-token"]').content;});
document.addEventListener('htmx:responseError', e => {let message='Request failed';try{message=JSON.parse(e.detail.xhr.responseText).error.message;}catch{}const out=document.querySelector(e.detail.elt.closest('#upload-form')?'#upload-message':'#action-message');if(out)out.textContent=message;});
document.addEventListener('htmx:afterRequest',e=>{if(e.detail.successful&&e.detail.elt.id==='upload-form'){e.detail.elt.reset();document.querySelector('#selection').textContent='Choose an audio file';document.querySelector('#upload-message').textContent='Uploaded and queued.';}});
const chooser=document.querySelector('input[type=file]');
if(chooser){const selected=()=>{const f=chooser.files[0];document.querySelector('#selection').textContent=f?`${f.name} · ${(f.size/1048576).toFixed(1)} MiB`:'Choose an audio file';};chooser.addEventListener('change',selected);const drop=document.querySelector('#drop');drop.addEventListener('dragover',e=>e.preventDefault());drop.addEventListener('drop',e=>{e.preventDefault();if(e.dataTransfer.files.length){chooser.files=e.dataTransfer.files;selected();}});}

setInterval(()=>{document.querySelectorAll('[data-start]').forEach(el=>{el.textContent=`Processing · ${Math.max(0,Math.floor((Date.now()-Date.parse(el.dataset.start))/1000))}s elapsed`;});},1000);

document.querySelector('#sign-out')?.addEventListener('click', async () => {
  const result = await fetch('/auth/logout', {method:'POST', headers:{'X-CSRF-Token':document.querySelector('meta[name="csrf-token"]').content}});
  if (result.ok) window.location.assign('/');
  else alert('Could not sign out. Reload the page and try again.');
});
