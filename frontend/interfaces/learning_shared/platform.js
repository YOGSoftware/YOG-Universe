import {GUEST_KEY,emptyGuest,restoreGuest,recordGuest,planGuest,validNodeId} from './guest-state.mjs';
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const label={submitted:'Awaiting independent review',pending:'Review window',challenged:'Challenge being reviewed',rejected:'Revision requested',settled:'Credits issued'};
const formatDate=t=>t?new Date(t*1000).toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'}):'Not scheduled';
export async function createPlatform({app,onChange=()=>{}}) {
  if(!['k12','quant'].includes(app))throw new Error('Unknown learning app.');
  let guest=emptyGuest(),refreshId=0,closedResolver=null,noticeTimer,ready=false;
  const pendingKeys=new Map();
  try{const raw=localStorage.getItem(GUEST_KEY);if(raw&&raw.length<150000)guest=restoreGuest(JSON.parse(raw));}catch{ /* Storage is optional for anonymous practice. */ }
  let state={user:null,guest:true,policy:null,progress:{...guest,balance:null},connection:'loading'};
  let registrationOpen=false;
  let channel;try{channel=new BroadcastChannel('howgwartz-account');channel.onmessage=()=>refresh().catch(()=>announce('The shared account could not be refreshed. Try again when connected.',true));}catch{ /* Shared cookies still apply on the next navigation. */ }
  const dialog=document.createElement('dialog');dialog.className='platform-dialog';dialog.dataset.app=app;dialog.setAttribute('aria-labelledby','platform-title');document.body.append(dialog);
  const toast=document.createElement('div');toast.className='platform-toast';toast.setAttribute('role','status');toast.setAttribute('aria-live','polite');document.body.append(toast);
  const emit=()=>{if(!ready)return;onChange(state);document.dispatchEvent(new CustomEvent('howgwartz:platform',{detail:{app,user:state.user,progress:state.progress}}));};
  const announce=(text,error=false)=>{toast.textContent=text;toast.classList.toggle('error',error);toast.hidden=false;clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>toast.hidden=true,6500);};toast.hidden=true;
  window.addEventListener('storage',event=>{if(event.key!==GUEST_KEY)return;try{guest=event.newValue&&event.newValue.length<150000?restoreGuest(JSON.parse(event.newValue)):emptyGuest();if(!state.user){state={...state,progress:{...guest,balance:null}};emit();}}catch{ /* Ignore invalid browser data. */ }});
  const persistGuest=()=>{try{localStorage.setItem(GUEST_KEY,JSON.stringify(guest));}catch{announce('Practice is available for this visit. Browser storage is unavailable.',true);}};
  async function api(path,options={}) {
    if(typeof path!=='string'||!path.startsWith('/v1/')||path.includes('://'))throw new Error('Use the connected learning service.');
    const method=(options.method||'GET').toUpperCase(),body=options.body===undefined?undefined:typeof options.body==='string'?options.body:JSON.stringify(options.body);
    const identity=method+' '+path+' '+(body||''),mutation=!['GET','HEAD'].includes(method);
    const headers={Accept:'application/json','X-Howgwartz-Client':'learning',...options.headers};
    if(body!==undefined)headers['Content-Type']='application/json';
    if(mutation&&!path.startsWith('/v1/auth/')&&!headers['Idempotency-Key']){
      if(!pendingKeys.has(identity))pendingKeys.set(identity,crypto.randomUUID());
      headers['Idempotency-Key']=pendingKeys.get(identity);
    }
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),20000);
    try {
      const response=await fetch(path,{...options,method,body,headers,credentials:'same-origin',redirect:'error',referrerPolicy:'no-referrer',signal:controller.signal});
      const data=response.status===204?null:await response.json().catch(()=>null);
      if(response.status<500&&response.status!==429)pendingKeys.delete(identity);
      if(response.status===401 && state.user && !['/v1/auth/login','/v1/auth/register'].includes(path)){clearPrivatePanel(null);state={...state,user:null,guest:true,progress:{...guest,balance:null},connection:'ready'};emit();announce('Your session has ended. Sign in to reconnect your learning account.',true);}
      if(!response.ok){const error=new Error(data?.error?.message||data?.detail||'The learning service could not complete this request.');error.status=response.status;error.code=data?.error?.code;throw error;}
      return data;
    }catch(error){if(error.name==='AbortError')throw new Error('The service took too long. Retry safely; the same submission key will be reused.');if(error instanceof TypeError)throw new Error('The learning service is unavailable. Your current screen is still here; try again.');throw error;}
    finally{clearTimeout(timer);}
  }
  async function refresh() {
    const ticket=++refreshId;
    let user=null,progress;
    try {
      try{user=await api('/v1/auth/me');}catch(e){if(e.status!==401)throw e;}
      if(user)progress=await api('/v1/pathways/progress');
      if(ticket!==refreshId)return state;
      clearPrivatePanel(user);
      state={...state,user,guest:!user,progress:user?progress:{...guest,balance:null},connection:'ready'};
      emit();return state;
    }catch(error){if(ticket===refreshId){clearPrivatePanel(null);state={...state,user:null,guest:true,progress:{...guest,balance:null},connection:'unavailable'};emit();}throw error;}
  }
  function clearPrivatePanel(nextUser) {
    if(state.user?.id && state.user.id!==nextUser?.id){if(dialog.open)dialog.close();dialog.replaceChildren();pendingKeys.clear();}
  }
  async function syncSaved(message) {
    try{await refresh();}catch{announce(message+' Reconnect to refresh your account view.',true);}
    channel?.postMessage({type:'progress'});
  }
  function show(title,body) {
    if(closedResolver){closedResolver(false);closedResolver=null;}
    dialog.innerHTML=`<div class="platform-dialog-head"><div><p class="platform-eyebrow">ONE ACCOUNT · BOTH LEARNING APPS</p><h2 id="platform-title">${esc(title)}</h2></div><button class="platform-close" aria-label="Close panel">×</button></div><div class="platform-body">${body}</div>`;
    dialog.querySelector('.platform-close').onclick=()=>dialog.close();
    if(!dialog.open)dialog.showModal();
    return dialog.querySelector('.platform-body');
  }
  dialog.addEventListener('close',()=>{if(closedResolver){closedResolver(false);closedResolver=null;}});
  const showError=(element,error)=>{if(!element){announce(error.message||String(error),true);return;}element.textContent=error.message||String(error);element.hidden=false;};
  async function openAccount() {
    if(state.user) {
      show('Your shared account',`<div class="platform-profile"><span class="platform-avatar">${esc(state.user.display_name?.slice(0,1)||'H')}</span><div><h3>${esc(state.user.display_name)}</h3><p>${esc(state.user.email)}</p></div></div><p>Your School and Quant learning records share this account and the same KnowledgeFi balance.</p><p class="platform-callout">${state.user.organization?'Identity organization: '+esc(state.user.organization):'You can save learning now. An operator must verify your identity before reward credits can be issued.'}</p><div class="platform-actions"><button class="platform-primary" data-action="account-rewards">View KnowledgeFi</button><button class="platform-secondary" data-action="logout">Sign out of both apps</button></div><p class="platform-error" role="alert" hidden></p>`);
      dialog.querySelector('[data-action=account-rewards]').onclick=openRewards;
      dialog.querySelector('[data-action=logout]').onclick=async e=>{e.target.disabled=true;try{await api('/v1/auth/logout',{method:'POST'});refreshId++;pendingKeys.clear();state={...state,user:null,guest:true,progress:{...guest,balance:null}};emit();channel?.postMessage({type:'account'});dialog.close();announce('Signed out of both learning apps.');}catch(error){showError(dialog.querySelector('.platform-error'),error);e.target.disabled=false;}};
      return true;
    }
    let mode='login';
    const body=show('Save your learning journey','');
    function render() {
      body.innerHTML=`<p>Guest progress is saved in this browser. Practice answers are checked by the installation you opened. Your school or household manages signed-in records. <a href="/privacy" target="_blank" rel="noopener noreferrer">Read about privacy</a>.</p>${registrationOpen?`<div class="platform-tabs" role="group" aria-label="Account action"><button data-mode="login" aria-pressed="${mode==='login'}">Sign in</button><button data-mode="register" aria-pressed="${mode==='register'}">Create account</button></div>`:'<p>Sign in with an existing account, or close this panel to keep studying as a guest.</p>'}<form class="platform-form">${mode==='register'?'<label>Display name<input name="display_name" maxlength="100" required autocomplete="nickname"></label>':''}<label>Email<input name="email" type="email" maxlength="254" required autocomplete="username"></label><label>Password<input name="password" type="password" ${mode==='register'?'minlength="15"':''} maxlength="128" required autocomplete="${mode==='register'?'new-password':'current-password'}"></label>${mode==='register'?'<p class="platform-small">Use the account identifier and display name agreed with your school or family. Use a password of at least 15 characters.</p>':''}<p class="platform-error" role="alert" hidden></p><button class="platform-primary" type="submit">${mode==='login'?'Sign in to both apps':'Create shared account'}</button></form><p class="platform-small">Practice milestones are separate from issued credits. Signing in does not turn guest practice into reviewed evidence.</p>`;
      body.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>{mode=b.dataset.mode;render();});
      body.querySelector('form').onsubmit=async e=>{
        e.preventDefault();const form=e.currentTarget;if(!form.reportValidity())return;
        const payload=Object.fromEntries(new FormData(form));
        form.querySelectorAll('input,button').forEach(el=>el.disabled=true);body.querySelectorAll('[data-mode]').forEach(el=>el.disabled=true);
        try{await api('/v1/auth/'+mode,{method:'POST',body:payload});await refresh();channel?.postMessage({type:'account'});const resolve=closedResolver;closedResolver=null;dialog.close();resolve?.(true);announce('Your shared learning account is connected.');}
        catch(error){showError(form.querySelector('.platform-error'),error);form.querySelectorAll('input,button').forEach(el=>el.disabled=false);body.querySelectorAll('[data-mode]').forEach(el=>el.disabled=false);}
      };
    }
    render();return new Promise(resolve=>closedResolver=resolve);
  }
  const pipeline=(active=0)=>`<ol class="platform-pipeline" aria-label="Path to KnowledgeFi credits">${[['Learn','Explore one concept'],['Explain','Submit your own evidence'],['Review','Two independent reviewers'],['Wait','24-hour challenge window'],['Earn','Credits enter your ledger']].map(([title,desc],i)=>`<li class="${i<active?'done':i===active?'current':''}"><span>${i<active?'✓':i+1}</span><div><strong>${title}</strong><small>${desc}</small></div></li>`).join('')}</ol>`;
  const amount=kind=>state.policy?.rewards?.[kind];
  const amountLabel=kind=>Number.isSafeInteger(amount(kind))?`${amount(kind)} credits`:'Policy unavailable';
  async function openRewards() {
    const body=show('Your KnowledgeFi journey','<p>Loading your shared credit record…</p>');
    try{
      const [wallet,history,journey]=state.user?await Promise.all([api('/v1/wallet'),api('/v1/wallet/transactions?limit=50'),api('/v1/journey?limit=50')]):[null,{items:[]},{items:[]}];
      if(!dialog.open)return;
      const pending=journey.items.filter(w=>w.status!=='settled'&&w.status!=='rejected');
      body.innerHTML=`<div class="platform-wallet"><div><span class="platform-eyebrow">SHARED KNOWLEDGEFI BALANCE</span><strong>${wallet?wallet.balance.toLocaleString():'—'}</strong><span>in-app reward credits</span></div><div class="platform-wallet-apps"><span>School</span><span>Quant</span><p>One evidence system.<br>One credit ledger.</p></div></div><p class="platform-small">Credits are issued after review. Practice milestones are immediate; they are not credits. Credits cannot be transferred or redeemed.</p>${pipeline(pending.length?2:0)}<div class="platform-reward-types"><article><strong>${amountLabel('learning')}</strong><span>Learn & explain</span></article><article><strong>${amountLabel('teaching')}</strong><span>Teach a published lesson</span></article><article><strong>${amountLabel('contribution')}</strong><span>Contribute reviewed knowledge</span></article></div>${state.user?`${!state.user.organization?'<p class="platform-callout">Your account can save evidence. Identity verification by an operator is still required before credit settlement.</p>':''}<h3>Your evidence</h3><div class="platform-work-list">${journey.items.length?journey.items.map(w=>`<article><div><strong>${esc(w.title)}</strong><span class="platform-status">${esc(label[w.status]||w.status)}</span></div><p>${w.review_count} review${w.review_count===1?'':'s'}${w.eligible_at?' · Review window ends '+esc(formatDate(w.eligible_at)):''}</p><button class="platform-secondary" data-work="${esc(w.id)}">${w.status==='pending'&&w.eligible_at*1000<=Date.now()?'Review & claim':'View evidence'}</button></article>`).join(''):'<p class="platform-empty">Finish a learning step and explain it in your own words to start your first evidence review.</p>'}</div><details class="platform-history"><summary>Credit activity (${history.items.length}${history.items.length===50?'+':''})</summary>${history.items.length?history.items.map(t=>`<div class="platform-ledger-row"><span>${esc(t.kind)}<small>${esc(formatDate(t.created_at))}</small></span><strong>+${t.amount}</strong></div>`).join(''):'<p>No credits have been issued yet.</p>'}</details><p class="platform-small">Learning evidence from both apps refers to the same CEG concepts. Learner responses stay private; public concept records do not include your answers.</p>`:'<p class="platform-callout">Your guest practice is saved on this device. Sign in to submit evidence and see the same wallet from either app.</p><button class="platform-primary" data-signin>Sign in to connect KnowledgeFi</button>'}`;
      body.querySelector('[data-signin]')?.addEventListener('click',async()=>{if(await openAccount())openRewards();});
      body.querySelectorAll('[data-work]').forEach(b=>b.onclick=()=>openWork(b.dataset.work));
    }catch(error){body.innerHTML=`<p class="platform-error">${esc(error.message)}</p><button class="platform-secondary" data-retry>Retry</button>`;body.querySelector('[data-retry]').onclick=openRewards;}
  }
  async function openWork(id) {
    const body=show('Your evidence review','<p>Opening your evidence…</p>');
    try {
      const work=await api('/v1/works/'+encodeURIComponent(id));if(!dialog.open)return;
      const stage=work.status==='settled'?4:work.status==='pending'?3:2;
      body.innerHTML=`<h3>${esc(work.title)}</h3><p class="platform-status">${esc(label[work.status]||work.status)}</p>${pipeline(stage)}<details><summary>Your submitted explanation</summary><p class="platform-response">${esc(work.body)}</p></details><h3>Review trail</h3>${work.reviews.length?work.reviews.map(r=>`<article class="platform-review"><strong>${esc(r.verdict)} · ${esc(r.organization)}</strong><p>${esc(r.rationale)}</p></article>`).join(''):'<p>Your evidence is waiting for two reviewers from independent, verified organizations.</p>'}${work.eligible_at?`<p>Review window ends ${esc(formatDate(work.eligible_at))}.</p>`:''}${work.challenges?.length?'<p class="platform-callout">A challenge is recorded. Its resolution and current eligibility determine whether settlement can proceed.</p>':''}<p class="platform-error" role="alert" hidden></p><div class="platform-actions">${work.status==='pending'?`<button class="platform-primary" data-claim ${work.eligible_at*1000>Date.now()?'disabled':''}>Claim approved credits</button>`:''}<button class="platform-secondary" data-back>Back to KnowledgeFi</button></div><p class="platform-small">The server checks the review window, reviewer independence, identity verification and available policy budget before issuing any credits.</p>`;
      body.querySelector('[data-back]').onclick=openRewards;
      body.querySelector('[data-claim]')?.addEventListener('click',async e=>{e.target.disabled=true;try{await api(`/v1/works/${encodeURIComponent(id)}/settle`,{method:'POST'});await refresh();channel?.postMessage({type:'progress'});announce('Approved credits are recorded in your shared ledger.');openWork(id);}catch(error){showError(body.querySelector('.platform-error'),error);e.target.disabled=false;}});
    }catch(error){body.innerHTML=`<p class="platform-error">${esc(error.message)}</p>`;}
  }
  async function openEvidence(node) {
    if(!validNodeId(node?.id,app))throw new Error('Choose a concept from this app.');
    if(!state.user&&!(await openAccount()))return;
    const existing=state.progress.items.find(i=>i.node_id===node.id&&i.work_id&&i.work_status!=='rejected');
    if(existing)return openWork(existing.work_id);
    const body=show('Turn understanding into evidence',`<p class="platform-eyebrow">${esc(app==='k12'?'SCHOOL':'QUANT')} · ${esc(node.title)}</p><p>Explain the idea in your own words. Show an example, the assumptions you used, and how you checked your reasoning.</p><p class="platform-callout"><strong>Potential reward: ${amountLabel('learning')}.</strong> Submission starts review; it does not issue credits. Two independent approvals, the challenge window, and verified identity are required.</p><form class="platform-form"><label>Your explanation<textarea name="response" minlength="80" maxlength="10000" rows="8" required placeholder="I understand this concept as… Here is my example and how I checked it…"></textarea></label><p class="platform-small">At least 80 characters. Administrators and reviewers on this installation can read your submission. Leave out names, contact information and details about other people.</p><label class="platform-check"><input type="checkbox" required>I am submitting my own explanation for private review.</label><p class="platform-error" role="alert" hidden></p><button class="platform-primary" type="submit">Submit evidence for review</button></form><details><summary>How this connects to CEG</summary><p>This evidence links to “${esc(node.title)}” in the shared concept graph. Your explanation stays in the private review system. Public graph synchronization records educational concepts and their suggested relationships.</p><p class="platform-small">${node.ceg?.sync_status==='synced'?'The public concept reference is synchronized.':'The concept reference is ready for the shared graph; public synchronization is managed by the operator.'}</p></details>`);
    body.querySelector('form').onsubmit=async e=>{
      e.preventDefault();const form=e.currentTarget;if(!form.reportValidity())return;
      const response=new FormData(form).get('response');form.querySelectorAll('input,textarea,button').forEach(el=>el.disabled=true);
      try{const work=await api(`/v1/pathways/${app}/evidence`,{method:'POST',body:{node_id:node.id,content_hash:node.content_hash,response}});announce('Evidence submitted. Your review journey has started.');await syncSaved('Your evidence was saved.');await openWork(work.id);}
      catch(error){showError(form.querySelector('.platform-error'),error);form.querySelectorAll('input,textarea,button').forEach(el=>el.disabled=false);}
    };
  }
  async function recordPractice(node) {
    if(!validNodeId(node?.id,app))throw new Error('Choose a concept from this app.');
    if(state.user){const saved=await api(`/v1/pathways/${app}/practice`,{method:'POST',body:{node_id:node.id,content_hash:node.content_hash}});await syncSaved('Your practice was saved.');return saved.item;}
    else{recordGuest(guest,{...node,app});persistGuest();state={...state,progress:{...guest,balance:null}};emit();}
    return state.progress.items.find(i=>i.node_id===node.id);
  }
  async function setPlan(nodeIds) {
    if(state.user){const saved=await api(`/v1/pathways/${app}/plan`,{method:'POST',body:{node_ids:nodeIds}});await syncSaved('Your route was saved.');return saved.node_ids;}
    else{planGuest(guest,app,nodeIds);persistGuest();state={...state,progress:{...guest,balance:null}};emit();}
    return state.progress.plans[app];
  }
  const policyResult=api('/v1/policy').then(policy=>{state={...state,policy};}).catch(()=>{});
  const optionsResult=api('/v1/auth/options').then(options=>{registrationOpen=options?.self_registration===true;}).catch(()=>{});
  await Promise.all([policyResult,optionsResult,refresh().catch(()=>{})]);ready=true;
  return {api,get state(){return state;},refresh,recordPractice,setPlan,openAccount,openRewards,openEvidence,announce};
}
