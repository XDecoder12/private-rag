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
 const label=make('label','Student access ');label.append(shared);
 box.append(corpus,label,action('Save',async()=>{await postAccess('classify',{doc:doc.document_id,corpus:corpus.value,shared:shared.checked});await refresh()}),remove);
 }else if(!doc.allowed){
 box.append(doc.status_request==='pending'?make('span','Request pending'):action(doc.status_request==='rejected'?'Request again':'Request access',async()=>{await postAccess('request',{doc:doc.document_id});await refresh()}));
 }else box.textContent='Available';
 return box;
}
async function dashboard(){
 const requests=await api('/access/requests');
 const panel=$('#requests');panel.replaceChildren(make('h2','Access requests'));
 if(!requests.length)panel.append(make('p','No pending requests.'));
 for(const item of requests){
 const row=make('article',item.name+' · '+(library.find(d=>d.document_id===item.doc)?.filename||item.doc));
 for(const approve of [true,false])row.append(action(approve?'Approve':'Reject',async()=>{await postAccess('decision',{name:item.name,doc:item.doc,approve});await dashboard()}));
 panel.append(row);
 }
}
(async()=>{
 try{viewer=await api('/access/me')}catch{location.replace('/ui/login.html');return}
 const corp=collectionSelect('manuals');corp.id='corpus';$('#pipeline').replaceWith(corp);
 corp.addEventListener('change', () => { $('#sourceFilter').value = ''; drawSources(); });
 $('#upload').hidden=viewer.role!=='Admin';
 if(viewer.role==='Admin'){
 const pipeline = document.createElement('select');
 pipeline.id = 'pipeline';
 pipeline.setAttribute('aria-label', 'Chat pipeline');
 pipeline.add(new Option('Default pipeline', ''));
 corp.after(pipeline);
 pipeline.disabled = true;
 api('/chat/pipelines').then(({ choices, unavailable }) => {
   const labels = {hardcoded: 'Standard', langchain_v2: 'LangChain v2', langchain_bge_m3: 'LangChain BGE-M3', shared: 'Shared retriever'};
   function showPipelines() {
     pipeline.replaceChildren(new Option('Default pipeline', ''));
     for (const name of choices[corp.value] ?? []) {
       const disabled = unavailable.includes(name);
       const option = new Option((labels[name] ?? name) + (disabled ? ' (index unavailable)' : ''), name);
       option.disabled = disabled;
       pipeline.add(option);
     }
     pipeline.disabled = false;
   }
   corp.addEventListener('change', showPipelines);
   showPipelines();
 }).catch(error => { $('#notice').textContent = error.message; });
 const dest=collectionSelect('manuals');dest.id='uploadCorpus';dest.title='Upload destination';dest.setAttribute('aria-label','Upload destination');
 const label=make('label','Upload to ');label.append(dest);$('#upload').before(label);
 }
 $('aside').append(make('span',viewer.name+' · '+viewer.role),action('Sign out',async()=>{await postAccess('logout',{});location.replace('/ui/login.html')}));
 if(viewer.role==='Admin'){ $('#library').firstChild.textContent='Admin dashboard ';$('#library').click();}else refresh();
 document.body.style.visibility='visible';
})();
