let viewer;
const postAccess=(route,params)=>api('/access/'+route+'?'+new URLSearchParams(params),{method:'POST'});
function action(label, fn) {
 const button=make('button',label);
 button.onclick=async()=>{button.disabled=true;try{await fn()}catch(e){$('#notice').textContent=e.message}finally{button.disabled=false}};
 return button;
}
function collectionSelect(selected){
 const el=document.createElement('select');el.setAttribute('aria-label','Collection');
 for(const [id,name] of [['annual','Annual reports'],['manuals','HR & MM manuals'],['research','Research papers']])el.add(new Option(name,id,false,id===selected));
 return el;
}
function documentControls(doc,remove){
 const box=make('div','');
 if(viewer.role==='Admin'){
 const corpus=collectionSelect(doc.corpus);
 const shared=document.createElement('input'); shared.type='checkbox';shared.checked=doc.shared;
 const label=make('label','Share with students and employees ');label.append(shared);
 box.append(corpus,label,action('Save',async()=>{await postAccess('classify',{doc:doc.document_id,corpus:corpus.value,shared:shared.checked});await refresh()}),remove);
 }else if(!doc.allowed){
 box.append(make('span','Not available','access-state'));
 if(doc.status_request==='pending') box.append(make('span','Request pending','pending'));
 else {
   if(doc.status_request==='rejected') box.append(make('span','Declined'));
   box.append(action(doc.status_request==='rejected'?'Request again':'Request access',async()=>{
     await postAccess('request',{doc:doc.document_id});
     doc.status_request='pending';
     displayFiles();
   }));
 }
 }else if(!selectable(doc)){
   box.append(make('span','Not available','access-state'),make('span',doc.status||'Indexing'));
 }else {
   box.append(make('span','Available','access-state granted'),action('Ask about this',()=>{
     $('#fresh').click();
     $('#corpus').value=doc.corpus;
     setSources([doc.document_id]);
     $('textarea').focus();
   }));
 }
 return box;
}
let requestVersion=0, lastQueue='', loadingQueue=false;
function leaveRequests(){
 $('#requestPage').hidden=true;
 $('#openRequests')?.classList.remove('active');
 if(location.hash==='#requests') history.replaceState(null,'',location.pathname);
}
async function loadRequests(force=false){
 if(loadingQueue && !force)return;
 loadingQueue=true;
 const version=++requestVersion;
 try {
   const queue=await api('/access/requests');
   if(version!==requestVersion)return;
   $('#requestCount').textContent=queue.length;
   $('#queueStatus').textContent='Live · Updated '+new Date().toLocaleTimeString();
   if(!force && lastQueue===JSON.stringify(queue))return;
   lastQueue=JSON.stringify(queue);
   const panel=$('#requests');panel.replaceChildren();
   if(!queue.length)panel.append(make('p','No pending requests.'));
   for(const item of queue){
     const doc=library.find(d=>d.document_id===item.doc);
     const row=make('article','');
     const info=make('div',doc?.filename||item.doc);
     info.append(make('p',item.name+' · '+item.role));
     const controls=make('div','');
     for(const approve of [true,false]){
       controls.append(action(approve?'Approve':'Reject',async()=>{
         await postAccess('decision',{name:item.name,doc:item.doc,approve});
         await loadRequests(true);
       }));
     }
     row.append(info,controls);
     panel.append(row);
   }
 } catch(e){
   if(version===requestVersion)$('#queueStatus').textContent='Update failed. Retrying…';
 } finally {
   if(version===requestVersion)loadingQueue=false;
 }
}
function showRequests(){
 $('#docs').hidden=true;
 $('#chat').hidden=true;
 $('#requestPage').hidden=false;
 $('#heading').textContent='Access requests';
 $('#openRequests').classList.add('active');
 history.replaceState(null,'','#requests');
 loadRequests(true);
}
async function checkAccess(){
 if(document.hidden)return;
 if(viewer.role==='Admin')return loadRequests();
 if(libraryState || !library.some(d=>d.status_request==='pending'))return;
 try {
   const grants=await api('/access/grants');
   if(library.some(d=>d.status_request==='pending' && grants[d.document_id]!=='pending')){
     await refresh();
   }
 }catch(e){$('#notice').textContent=e.message;}
}
(async()=>{
 try{viewer=await api('/access/me')}catch{location.replace('/ui/login.html'+(['#devices','#requests'].includes(location.hash)?location.hash:''));return}
 const corp=collectionSelect('manuals');corp.id='corpus';$('#pipeline').replaceWith(corp);
 corp.addEventListener('change', () => { $('#sourceFilter').value = ''; drawSources(); });
 $('#upload').hidden=viewer.role!=='Admin';
 if(viewer.role==='Admin'){
 $('#openRequests').hidden=false;
 $('#openRequests').onclick=showRequests;
 window.addEventListener('hashchange',()=>{
   if(location.hash==='#requests')showRequests();
 });
 $('#reloadRequests').onclick=()=>loadRequests(true);
 if(viewer.manage_devices) setupDevices();
 const pipeline = document.createElement('select');
 pipeline.id = 'pipeline';
 pipeline.setAttribute('aria-label', 'Chat pipeline');
 pipeline.hidden = true;
 corp.after(pipeline);
 const dest=collectionSelect('manuals');dest.id='uploadCorpus';dest.title='Upload destination';dest.setAttribute('aria-label','Upload destination');
 const label=make('label','Upload to ');label.append(dest);$('#upload').before(label);
 }
 $('aside').append(make('span',viewer.name+' · '+viewer.role),action('Sign out',async()=>{await postAccess('logout',{});location.replace('/ui/login.html')}));
 if(viewer.role==='Admin'){
   $('#library').firstChild.textContent='Admin dashboard ';
   if(location.hash==='#requests'){showRequests();refresh();}else $('#library').click();
 }else refresh();
 if(viewer.role==='Admin'){
   setInterval(()=>{if(!$('#requestPage').hidden)checkAccess();},2000);
   setInterval(()=>{if($('#requestPage').hidden)checkAccess();},30000);
 }else setInterval(checkAccess,30000);
 document.addEventListener('visibilitychange',checkAccess);
 document.body.style.visibility='visible';
})();
