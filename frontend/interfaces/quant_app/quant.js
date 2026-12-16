import {createPlatform} from '/shared/platform.js';
import {renderKnowledgeMap} from '/shared/map.js';

const $ = s => document.querySelector(s);
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const TRACKS = {statistics:'Statistics',cfa:'CFA foundations',cqf:'CQF bridges',options:'Options & volatility'};
const VIEW_LABELS = {today:'Today',map:'Knowledge map',plan:'My route',library:'Library',focus:'Focused learning'};
const PREF_KEY = 'howgwartz.quant.preferences.v1';
let platform, graph, graphView, view='today', selectedId, focusTrack='statistics', session=null, loadingSequence=0, actionBusy=false, accountId;
let preferences={track:'statistics'};
try { const raw=JSON.parse(localStorage.getItem(PREF_KEY)||'null'); if(raw && Object.hasOwn(TRACKS,raw.track)) preferences.track=raw.track; } catch { /* Preferences are optional. */ }
focusTrack=preferences.track;
const trackFor = n => n.source_id?.startsWith('ov-') ? 'options' : n.source_id?.startsWith('stats-') ? 'statistics' : n.source_id?.startsWith('cfa-') ? 'cfa' : n.source_id?.startsWith('cqf-') ? 'cqf' : n.track;
const nodeById = id => graph?.nodes.find(n=>n.id===id);
const progress = () => new Map((platform?.state.progress?.items||[]).map(p=>[p.node_id,p]));
const planned = () => { const plan=platform?.state.progress?.plans?.quant; return Array.isArray(plan)?plan:plan?.node_ids||[]; };
const hasPracticed = (node,p=progress()) => (p.get(node.id)?.practice_count||0)>0 || !!p.get(node.id)?.work_id;
const statusTitle = status => ({settled:'Credits earned',pending:'Challenge window',submitted:'Evidence in review',challenged:'Review paused',rejected:'Revise evidence',practiced:'Practiced',planned:'On your route'}[status]||'Not practiced yet');
const list = items => `<ul>${items.map(item=>`<li>${escapeHTML(item)}</li>`).join('')}</ul>`;
function notice(message,error=false) { $('#app-notice').innerHTML=message?`<div class="q-notice${error?' error':''}">${escapeHTML(message)}</div>`:''; }
function savePreferences(){try{localStorage.setItem(PREF_KEY,JSON.stringify({track:focusTrack}));}catch{}}
function sortedNodes(track='all'){return (graph?.nodes||[]).filter(n=>track==='all'||trackFor(n)===track).sort((a,b)=>Object.keys(TRACKS).indexOf(trackFor(a))-Object.keys(TRACKS).indexOf(trackFor(b)) || a.order-b.order || a.id.localeCompare(b.id));}
function nextNode(){const p=progress(), queue=planned().map(nodeById).filter(Boolean);return queue.find(n=>!hasPracticed(n,p)) || sortedNodes(focusTrack).find(n=>!hasPracticed(n,p)) || sortedNodes(focusTrack)[0] || graph.nodes[0];}
function updateHeader(){if(!platform)return;const state=platform.state;$('#account-button').textContent=state.user?.display_name||'Sign in';$('#wallet-amount').textContent=state.user&&Number.isSafeInteger(state.progress?.balance)?`${state.progress.balance.toLocaleString()} credits`:'KnowledgeFi';}
function changeView(next,{updateURL=true}={}){
  if(!Object.hasOwn(VIEW_LABELS,next))return;
  if(actionBusy && next!==view)return;
  if(view==='focus' && session && !session.finished && next!=='focus' && !confirm('Leave this session? Answers you have not submitted are not saved.'))return;
  if(view==='focus' && next!=='focus')loadingSequence++;
  view=next;document.body.classList.toggle('q-focus-mode',next==='focus');
  document.querySelectorAll('.q-view').forEach(el=>el.hidden=el.id!==next+'-view');
  document.querySelectorAll('[data-view]').forEach(button=>{if(button.closest('nav')){if(button.dataset.view===next || next==='focus'&&button.dataset.view==='today')button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');}});
  $('#view-name').textContent=VIEW_LABELS[next];
  if(updateURL)history.replaceState(null,'','#'+(next==='focus'?'today':next));
  if(next!=='focus'){session=null;renderCurrent();}
  $('#main').scrollIntoView({block:'start',behavior:'auto'});
}
function renderCurrent(){if(!graph||!platform)return;updateHeader();if(view==='today')renderToday();else if(view==='map')renderMap();else if(view==='plan')renderPlan();else if(view==='library')renderLibrary();}
function renderToday(){
  const node=nextNode(), p=progress(), nodes=sortedNodes(focusTrack), done=graph.nodes.filter(n=>hasPracticed(n,p)).length;
  $('#today-track').value=focusTrack;
  if(!node){$('#next-session').innerHTML='<p>No published learning nodes are available yet.</p>';return;}
  const sourceNodes=sortedNodes(trackFor(node)), current=sourceNodes.findIndex(n=>n.id===node.id);
  const route=[node,...sourceNodes.slice(current+1,current+3)];
  $('#next-session').innerHTML=`<div class="q-session-top"><span class="q-pill">${escapeHTML(TRACKS[trackFor(node)]||node.track)}</span><span class="q-caption">${node.kind==='socratic_skill'?'One question at a time':'One focused learning session'}</span></div><h2>${escapeHTML(node.title)}</h2><p>${escapeHTML(node.description||'Build the idea, work an example, and test your reasoning.')}</p><button id="start-next" class="q-primary">${hasPracticed(node,p)?'Revisit this idea':'Start my next step'}</button>`;
  $('#start-next').onclick=()=>startNode(node.id);
  $('#route-preview').innerHTML=route.map((n,i)=>`<div class="q-route-step"><span class="q-route-dot">${i+1}</span><div><strong>${escapeHTML(n.title)}</strong><small>${i===0?'Your next step':statusTitle(p.get(n.id)?.status)}</small></div></div>`).join('');
  const inReview=[...p.values()].filter(x=>['submitted','pending','challenged'].includes(x.work_status||x.status)).length;
  const balance=platform.state.user&&Number.isSafeInteger(platform.state.progress?.balance)?platform.state.progress.balance.toLocaleString():'—';
  $('#milestones').innerHTML=`<article class="q-milestone"><span>Practice milestones</span><strong>${done}<small style="font-size:14px;color:#8a95a8"> / ${graph.nodes.length}</small></strong><p>Distinct ideas you have practiced</p><div class="q-progress-line"><i style="width:${Math.round(done/Math.max(1,graph.nodes.length)*100)}%"></i></div></article><article class="q-milestone"><span>Evidence in review</span><strong>${inReview}</strong><p>${platform.state.user?'Across your connected pathways':'Sign in to submit an explanation'}</p></article><article class="q-milestone"><span>KnowledgeFi earned</span><strong>${balance}</strong><p>${platform.state.user?'Settled credits in your shared wallet':'One account for School and Quant'}</p></article>`;
}
function renderMap(){
  const filter=$('#map-track').value, nodes=sortedNodes(filter);
  if(!nodes.some(n=>n.id===selectedId))selectedId=nodes[0]?.id;
  const visible=new Set(nodes.map(n=>n.id)), edges=(graph.edges||[]).filter(e=>visible.has(e.source)&&visible.has(e.target));
  const statuses=Object.fromEntries((platform.state.progress?.items||[]).map(p=>[p.node_id,p.status]));
  $('#map-count').textContent=`${nodes.length} learning nodes · ${edges.length} connections`;
  graphView?.destroy?.();
  graphView=renderKnowledgeMap($('#knowledge-map'),{nodes,edges,statuses,selectedId,plannedIds:planned(),onSelect:selection=>{selectedId=typeof selection==='string'?selection:selection.id;renderMap();}});
  renderNodeDetail(nodeById(selectedId));
}
function renderNodeDetail(node){
  if(!node){$('#node-detail').innerHTML='<p>Choose a node to explore its concepts and connections.</p>';return;}
  const prereqs=(node.prerequisites||[]).map(nodeById).filter(Boolean), next=(graph.edges||[]).filter(e=>e.source===node.id).map(e=>nodeById(e.target)).filter(Boolean);
  const p=progress().get(node.id), isPlanned=planned().includes(node.id);
  $('#node-detail').innerHTML=`<span class="q-pill">${escapeHTML(TRACKS[trackFor(node)]||node.track)}</span><h2>${escapeHTML(node.title)}</h2><p>${escapeHTML(node.description)}</p><p class="q-caption">${escapeHTML(statusTitle(p?.status))}</p><h3>Ideas you will connect</h3>${list((node.concepts||[]).map(c=>c.title))}<h3>Builds on</h3>${prereqs.length?`<div class="q-connections">${prereqs.map(n=>`<button data-map-node="${escapeHTML(n.id)}">${escapeHTML(n.title)}</button>`).join('')}</div>`:'<p>A starting point in this pathway.</p>'}${next.length?`<h3>Possible next steps</h3><div class="q-connections">${next.slice(0,3).map(n=>`<button data-map-node="${escapeHTML(n.id)}">${escapeHTML(n.title)}</button>`).join('')}</div>`:''}<button id="detail-start" class="q-primary">Work on this idea</button><button id="detail-plan" class="q-secondary" ${isPlanned?'disabled':''}>${isPlanned?'Added to my route':'Add to my route'}</button><details><summary class="q-caption">CEG connection</summary><p>This idea shares a stable reference with the wider knowledge graph.</p><p class="q-caption">${node.ceg?.sync_status==='synced'?'Public concept reference synchronized.':'Public concept synchronization is pending.'} Your practice and submitted explanations remain private.</p></details>`;
  $('#detail-start').onclick=()=>startNode(node.id);$('#detail-plan').onclick=()=>addToPlan(node.id);
}
async function addToPlan(id){if(actionBusy)return;const ids=planned();if(ids.includes(id))return;if(ids.length>=20){notice('Keep your route to 20 ideas. Remove one before adding another.',true);return;}actionBusy=true;try{await platform.setPlan([...ids,id]);notice('Added to your route. You can change the order in My route.');renderCurrent();}catch(e){notice(e.message,true);}finally{actionBusy=false;}}
function renderPlan(){
  const ids=planned(), nodes=ids.map(nodeById).filter(Boolean), p=progress();
  if(!nodes.length){$('#planned-route').innerHTML='<div class="q-empty"><h2>Begin with a small route.</h2><p>Choose a concept on the map and add it here. A few connected steps are easier to follow than a long list.</p><button id="plan-empty-map" class="q-primary">Choose my first step</button></div>';$('#plan-empty-map').onclick=()=>changeView('map');return;}
  $('#planned-route').innerHTML=`<ol class="q-plan-list">${nodes.map((node,i)=>`<li class="q-plan-item"><span class="q-plan-number">${i+1}</span><div><span class="q-caption">${escapeHTML(TRACKS[trackFor(node)])}</span><h2>${escapeHTML(node.title)}</h2><p class="q-caption">${escapeHTML(statusTitle(p.get(node.id)?.status))}</p></div><div class="q-plan-tools"><button class="${i===0?'q-primary':'q-secondary'}" data-start="${escapeHTML(node.id)}">${i===0?'Start this step':'Practice'}</button><button class="q-reorder" data-move="${escapeHTML(node.id)}" data-direction="-1" ${i===0?'disabled':''} aria-label="Move ${escapeHTML(node.title)} earlier">Earlier</button><button class="q-reorder" data-move="${escapeHTML(node.id)}" data-direction="1" ${i===nodes.length-1?'disabled':''} aria-label="Move ${escapeHTML(node.title)} later">Later</button><button class="q-link" data-remove="${escapeHTML(node.id)}" aria-label="Remove ${escapeHTML(node.title)} from route">Remove</button></div></li>`).join('')}</ol><aside class="q-plan-guide"><p>After each session, recall the idea again after 1, 7 and 21 days. Ask a mentor for a changed assumption or a new example before judging your understanding.</p></aside>`;
}
async function changePlan(id,direction){if(actionBusy)return;const ids=[...planned()], i=ids.indexOf(id);if(i<0)return;if(direction===null)ids.splice(i,1);else{const target=i+direction;if(target<0||target>=ids.length)return;[ids[i],ids[target]]=[ids[target],ids[i]];}actionBusy=true;try{await platform.setPlan(ids);renderPlan();}catch(e){notice(e.message,true);}finally{actionBusy=false;}}
function renderLibrary(){
  const search=$('#library-search').value.trim().toLowerCase(), filter=$('#library-track').value;
  const nodes=sortedNodes(filter).filter(n=>[n.title,n.description,...(n.concepts||[]).map(c=>c.title)].join(' ').toLowerCase().includes(search));
  $('#library-count').textContent=`${nodes.length} learning nodes${filter==='all'?' across four pathways':''}`;
  $('#library-results').innerHTML=nodes.length?nodes.map(node=>`<article class="q-library-card"><span class="q-pill">${escapeHTML(TRACKS[trackFor(node)])}</span><h2>${escapeHTML(node.title)}</h2><p>${escapeHTML(node.description)}</p><button class="q-link" data-explore="${escapeHTML(node.id)}">Explore this concept</button></article>`).join(''):'<div class="q-empty">No ideas match these filters. Try a broader term or another pathway.</div>';
}
async function startNode(id){
  const node=nodeById(id);if(!node||actionBusy)return;
  if(node.kind==='socratic_skill'){location.href='/tutor/?skill='+encodeURIComponent(node.source_id);return;}
  if(view==='focus'&&session&&!session.finished&&!confirm('Open another lesson? Your current unsent answers are not saved.'))return;
  const ticket=++loadingSequence;session=null;changeView('focus');
  $('#focus-stage').textContent='PREPARING YOUR SESSION';$('#focus-title').textContent=node.title;$('#focus-body').innerHTML='<p>Loading the first idea…</p>';$('#focus-actions').innerHTML='';$('#focus-notice').textContent='';
  try{const lesson=await platform.api('/v1/mentor/lessons/'+encodeURIComponent(node.source_id));if(ticket!==loadingSequence)return;
    if(lesson.content_hash!==node.content_hash)throw new Error('This lesson has changed. Reload the Quant workspace before starting.');
    if(view!=='focus')return;
    session={node,lesson,stage:'concept',index:0,answers:{},feedback:null,finished:false,practiceSaved:false};renderSession();
  }catch(e){if(ticket===loadingSequence){$('#focus-body').innerHTML=`<div class="q-notice error">${escapeHTML(e.message)}</div>`;$('#focus-actions').innerHTML='<button id="retry-lesson" class="q-primary">Try loading again</button>';$('#retry-lesson').onclick=()=>startNode(id);}}
}
function focusAction(label,action,secondary=null){$('#focus-actions').innerHTML=`<button id="focus-next" class="q-primary">${label}</button>${secondary?`<button id="focus-secondary" class="q-link">${secondary.label}</button>`:''}`;$('#focus-next').onclick=action;if(secondary)$('#focus-secondary').onclick=secondary.action;}
function renderSession(){
  if(!session)return;const s=session,l=s.lesson,total=l.knowledge_points.length+1+l.questions.length+l.questions.length+1;
  let position=0;$('#focus-notice').textContent='';
  if(s.stage==='concept'){
    const point=l.knowledge_points[s.index];position=s.index;
    $('#focus-stage').textContent=`BUILD THE IDEA · CONCEPT ${s.index+1} OF ${l.knowledge_points.length}`;$('#focus-title').textContent=point.title;
    $('#focus-body').innerHTML=`<p>${escapeHTML(point.explanation)}</p>${point.formula?`<p class="q-formula">${escapeHTML(point.formula)}</p>`:''}<details><summary>Assumptions and common pitfalls</summary>${list(point.assumptions)}<p><strong>Watch for:</strong> ${escapeHTML(point.common_mistake)}</p></details><div class="q-reflection"><strong>PAUSE & EXPLAIN</strong><p>${escapeHTML(point.check_yourself)}</p></div>`;
    focusAction(s.index+1<l.knowledge_points.length?'Continue to the next concept':'Work through an example',()=>{if(s.index+1<l.knowledge_points.length)s.index++;else{s.stage='example';s.index=0;}renderSession();},s.index>0?{label:'Previous concept',action:()=>{s.index--;renderSession();}}:null);
  }else if(s.stage==='example'){
    position=l.knowledge_points.length;$('#focus-stage').textContent='APPLY THE IDEA · WORKED EXAMPLE';$('#focus-title').textContent='Predict the result first.';
    $('#focus-body').innerHTML=`<p>${escapeHTML(l.worked_example.prompt)}</p><details><summary>Show the worked reasoning</summary><ol>${l.worked_example.steps.map(step=>`<li>${escapeHTML(step)}</li>`).join('')}</ol><p><strong>${escapeHTML(l.worked_example.answer)}</strong></p><p>${escapeHTML(l.worked_example.interpretation)}</p></details><p class="q-caption">Try the example on paper before opening the worked reasoning. Next, answer three independent practice questions.</p>`;
    focusAction('Start the practice check',()=>{s.stage='question';s.index=0;renderSession();});
  }else if(s.stage==='question'){
    position=l.knowledge_points.length+1+s.index;const q=l.questions[s.index];
    $('#focus-stage').textContent=`CHECK YOUR UNDERSTANDING · QUESTION ${s.index+1} OF ${l.questions.length}`;$('#focus-title').textContent=q.type==='short_response'?'Build your explanation.':'Make your reasoning concrete.';
    let input=q.type==='numeric'?`<label>Your answer (${escapeHTML(q.unit)})<input type="number" step="any" name="answer" required autocomplete="off"></label>`:q.type==='multiple_choice'?`<fieldset style="border:0;padding:0;margin:0"><legend class="q-caption">Choose one answer</legend>${q.choices.map(c=>`<label class="q-choice"><input type="radio" name="answer" value="${escapeHTML(c.id)}" required><span>${escapeHTML(c.text)}</span></label>`).join('')}</fieldset>`:'<label>Your explanation<textarea name="answer" minlength="20" maxlength="10000" required placeholder="State your assumptions, then explain each step."></textarea></label>';
    $('#focus-body').innerHTML=`<p>${escapeHTML(q.prompt)}</p><form id="quant-answer-form">${input}<div class="q-actions"><button type="submit" class="q-primary">${s.index+1<l.questions.length?'Record & continue':'Check these responses'}</button></div></form><p class="q-caption">Feedback appears after all three responses. Written reasoning still needs a person’s review.</p>`;$('#focus-actions').innerHTML='';
    $('#quant-answer-form').onsubmit=async e=>{e.preventDefault();if(actionBusy||!e.currentTarget.reportValidity())return;const form=e.currentTarget;let answer=new FormData(form).get('answer');if(q.type==='numeric'){answer=Number(answer);if(!Number.isFinite(answer)){$('#focus-notice').textContent='Enter a finite number.';return;}}s.answers[q.id]=answer;
      if(s.index+1<l.questions.length){s.index++;renderSession();return;}
      actionBusy=true;form.querySelectorAll('button,input,textarea').forEach(el=>el.disabled=true);$('#leave-focus').disabled=true;
      try{const feedback=await platform.api('/v1/mentor/lessons/'+encodeURIComponent(l.id)+'/check',{method:'POST',body:{content_hash:l.content_hash,answers:s.answers}});if(session!==s)return;s.feedback=feedback;s.stage='feedback';s.index=0;renderSession();}
      catch(error){if(session===s){$('#focus-notice').innerHTML=`<p class="q-notice error">${escapeHTML(error.message)}</p>`;form.querySelectorAll('button,input,textarea').forEach(el=>el.disabled=false);}}
      finally{actionBusy=false;$('#leave-focus').disabled=false;}
    };
  }else if(s.stage==='feedback'){
    position=l.knowledge_points.length+1+l.questions.length+s.index;const f=s.feedback.feedback[s.index], q=l.questions[s.index];
    $('#focus-stage').textContent=`REFLECT ON THE EVIDENCE · CHECK ${s.index+1} OF ${l.questions.length}`;$('#focus-title').textContent=f.correct===null?'Discuss the reasoning.':f.correct?'The answer matches.':'Revisit this step.';
    $('#focus-body').innerHTML=`<p>${escapeHTML(q.prompt)}</p><section class="q-result ${f.correct===null?'needs-review':f.correct?'':'retry'}">${f.expected_answer!==undefined?`<p><strong>${escapeHTML(f.expected_answer)} ${escapeHTML(f.unit)}</strong></p>`:''}${f.correct_choice_id?`<p><strong>${escapeHTML(q.choices.find(c=>c.id===f.correct_choice_id)?.text)}</strong></p>`:''}<p>${escapeHTML(f.explanation)}</p><p><strong>Next step:</strong> ${escapeHTML(f.remediation)}</p></section>${f.correct===null?`<p>A person should review the response you submitted against these criteria. The app has not judged its correctness.</p><blockquote>${escapeHTML(s.answers[q.id])}</blockquote>${list(f.rubric.map(r=>r.criterion))}<details><summary>Compare a model response</summary><p>${escapeHTML(f.model_answer)}</p></details>`:'<p class="q-caption">A correct result is one check, not proof of mastery. Explain why the assumptions matter.</p>'}`;
    focusAction(s.index+1<l.questions.length?'Review the next response':'Finish this practice session',async()=>{if(s.index+1<l.questions.length){s.index++;renderSession();}else await finishSession();});
  }else if(s.stage==='complete'){
    position=total;$('#focus-stage').textContent='PRACTICE MILESTONE';$('#focus-title').textContent='An idea practiced. Evidence next.';
    $('#focus-body').innerHTML=`<div class="q-result"><p><strong>${s.feedback.automated_correct} of ${s.feedback.automated_total} automatic answers matched.</strong></p><p>Your written explanation remains unreviewed. This session is a practice milestone; no KnowledgeFi credits have been issued.</p></div><p>${escapeHTML(l.mentor_prompt)}</p><p>Write an original explanation of what you learned, including assumptions and a new example. Independent review is the next step toward earning credits.</p><p class="q-caption">Review again after 1, 7 and 21 days. Your submitted evidence uses the shared account and CEG knowledge system used by the School app.</p>`;
    focusAction(s.feedback.status==='ready_for_mentor_review'?'Prepare my learning evidence':'Practice this idea again',()=>s.feedback.status==='ready_for_mentor_review'?platform.openEvidence(s.node):startNode(s.node.id),{label:'Return to Today',action:()=>changeView('today')});
  }
  $('#focus-position').textContent=`${TRACKS[trackFor(s.node)]} · ${s.stage==='complete'?'Session complete':s.lesson.title}`;
  $('#focus-progress').style.width=Math.round(position/Math.max(1,total)*100)+'%';
  $('#focus-title').setAttribute('tabindex','-1');$('#focus-title').focus({preventScroll:true});
}
async function finishSession(){if(actionBusy||!session)return;actionBusy=true;const s=session;$('#focus-next').disabled=true;try{if(!s.practiceSaved){await platform.recordPractice(s.node);if(session!==s)return;s.practiceSaved=true;}s.stage='complete';s.finished=true;renderSession();updateHeader();}catch(e){if(session===s){$('#focus-notice').innerHTML=`<p class="q-notice error">${escapeHTML(e.message)} Your feedback is still available; try saving the practice milestone again.</p>`;$('#focus-next').disabled=false;}}finally{actionBusy=false;}}

$('#today-track').onchange=()=>{focusTrack=$('#today-track').value;savePreferences();renderToday();};
$('#map-track').onchange=()=>{selectedId=null;renderMap();};
$('#library-filter').onsubmit=e=>{e.preventDefault();renderLibrary();};
$('#library-track').onchange=renderLibrary;
$('#account-button').onclick=()=>platform?.openAccount();
for(const id of ['rewards-button','rewards-nav','earning-details'])$('#'+id).onclick=()=>platform?.openRewards();
$('#leave-focus').onclick=()=>changeView('today');
document.addEventListener('click',e=>{
  const nav=e.target.closest('[data-view]');if(nav&&graph){changeView(nav.dataset.view);return;}
  const start=e.target.closest('[data-start]');if(start){startNode(start.dataset.start);return;}
  const explore=e.target.closest('[data-explore]');if(explore){selectedId=explore.dataset.explore;$('#map-track').value=trackFor(nodeById(selectedId));changeView('map');return;}
  const mapNode=e.target.closest('[data-map-node]');if(mapNode){selectedId=mapNode.dataset.mapNode;const node=nodeById(selectedId);if(node){$('#map-track').value=trackFor(node);renderMap();}return;}
  const move=e.target.closest('[data-move]');if(move){changePlan(move.dataset.move,Number(move.dataset.direction));return;}
  const remove=e.target.closest('[data-remove]');if(remove)changePlan(remove.dataset.remove,null);
});
try{
  platform=await createPlatform({app:'quant',onChange:()=>{
    if(!platform)return;
    const current=platform.state.user?.id||null;
    if(platform.state.connection==='ready' && accountId!==undefined && current!==accountId && session){session=null;loadingSequence++;actionBusy=false;changeView('today');notice('Account changed. Start a new session to keep each learner’s responses separate.');}
    if(platform.state.connection==='ready')accountId=current;if(graph)renderCurrent();
  }});
  accountId=platform.state.user?.id||null;
  graph=await platform.api('/v1/pathways/quant/map');
  const requestedTrack=new URLSearchParams(location.search).get('track');if(Object.hasOwn(TRACKS,requestedTrack))focusTrack=requestedTrack;
  $('#today-track').value=$('#map-track').value=focusTrack;
  selectedId=new URLSearchParams(location.search).get('node');
  const requestedView=new URLSearchParams(location.search).get('view')||location.hash.slice(1);
  changeView(Object.hasOwn(VIEW_LABELS,requestedView)&&requestedView!=='focus'?requestedView:'today');
}catch(e){notice(e.message,true);$('#next-session').innerHTML='<h2>Your Quant workspace could not load.</h2><p>The learning service may be starting. Reload this page when it is ready.</p>';}
