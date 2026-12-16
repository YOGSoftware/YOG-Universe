import { createPlatform } from '/shared/platform.js';
import { renderKnowledgeMap } from '/shared/map.js';
import { gradeWorkbook, saveText } from './materials.mjs';
import { createPractice, readAnswer, acceptFeedback, learningAward } from './flow.mjs';

const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const subjectNames = {math:'Mathematics',ela:'English language arts',science:'Science','social-studies':'Social studies'};
const subjectShort = {math:'Mathematics',ela:'Language arts',science:'Science','social-studies':'Social studies'};
const subjectOrder = ['math','ela','science','social-studies'];
const titles = {today:'Today',map:'Knowledge map',plan:'My plan',library:'Course library',focus:'Learning in focus'};
const PREFS = 'howgwartz.school.preferences.v1';
let platform = null, graph = null, guidance = null, selectedGrade = null, selectedState = '', selectedNodeId = null;
let view = 'today', gradeSequence = 0, searchSequence = 0, dialogSequence = 0, focusSequence = 0;
let mapHandle = null, focus = null, weeklyPlan = null, offset = 0, total = 0, states = [], currentGrade = null;
let planBusy = false, weeklySequence = 0, weeklyBusy = false, accountIdentity;
const gradeCache = new Map();
try {
  const raw = localStorage.getItem(PREFS);
  if (raw && raw.length < 1000) {
    const prefs = JSON.parse(raw);
    if (Number.isInteger(prefs.grade) && prefs.grade >= 0 && prefs.grade <= 12) selectedGrade = prefs.grade;
    if (typeof prefs.state === 'string' && /^[A-Z]{2}$/.test(prefs.state)) selectedState = prefs.state;
  }
} catch { /* Preferences are optional; the learner can choose a starting point again. */ }

function gradeName(grade) { return grade === 0 ? 'Kindergarten' : `Grade ${grade}`; }
function notice(message, error = false) { $('#school-status').innerHTML = message ? `<div class="school-notice${error ? ' error' : ''}">${esc(message)}</div>` : ''; }
function persistPreferences() { try { localStorage.setItem(PREFS, JSON.stringify({grade:selectedGrade,state:selectedState})); } catch { /* Browser preferences are not required to learn. */ } }
function currentState() { return platform?.state || {user:null,guest:true,progress:{items:[],plans:{k12:[]},balance:0}}; }
function progressItems() { return Array.isArray(currentState().progress?.items) ? currentState().progress.items : []; }
function progressFor(id) { return progressItems().find(item => item.node_id === id || item.id === id); }
function plannedIds() {
  const plan = currentState().progress?.plans?.k12;
  const values = Array.isArray(plan) ? plan : Array.isArray(plan?.node_ids) ? plan.node_ids : [];
  return values.filter(id => typeof id === 'string' && graph?.nodes.some(node => node.id === id));
}
function nodeById(id) { return graph?.nodes.find(node => node.id === id); }
function sourceSubject(node) { return node?.track in subjectNames ? node.track : node?.source_id?.replace(/^g\d+-/,'') || 'math'; }
function practiceDone(id) { const item=progressFor(id); return Boolean(item && ((item.practice_count || 0)>0 || item.last_practiced_at)); }
function currentNodes() { return (graph?.nodes || []).filter(node => node.grade === selectedGrade).sort((a,b) => subjectOrder.indexOf(sourceSubject(a))-subjectOrder.indexOf(sourceSubject(b))); }
function statusLabel(status) {
  return ({practiced:'Practice recorded',planned:'In your plan',submitted:'Evidence in review',pending:'Challenge window',settled:'Credits earned',rejected:'Revision needed',challenged:'Review paused'})[status] || 'Ready to explore';
}
function nodeStatus(id) { return progressFor(id)?.work_status || progressFor(id)?.status || (plannedIds().includes(id) ? 'planned' : 'not_started'); }
function nextNode() {
  const queue = plannedIds().map(nodeById).filter(Boolean);
  return queue.find(node => !practiceDone(node.id)) || currentNodes().find(node => !practiceDone(node.id)) || currentNodes()[0] || graph?.nodes[0];
}
function dateText(value) {
  const date = new Date(typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value+'T12:00:00' : value);
  return Number.isFinite(date.getTime()) ? date.toLocaleDateString(undefined,{month:'short',day:'numeric'}) : '';
}
function list(items) { return `<ul>${items.map(item => `<li>${esc(item)}</li>`).join('')}</ul>`; }
function refreshChrome() {
  if (!platform) return;
  const state=currentState(),identity=state.user?.id||'guest';
  if(state.connection==='ready'){
    if(accountIdentity!==undefined&&accountIdentity!==identity&&view==='focus'){accountIdentity=identity;setView('today');notice('Your account changed. Start a new practice to keep learning records with the right account.');}
    accountIdentity=identity;
  }
  $('#account-button').textContent = state.user ? state.user.display_name || 'Your account' : 'Sign in';
  $('#credit-balance').textContent = state.user && Number.isFinite(state.progress?.balance) ? state.progress.balance.toLocaleString() : '—';
  $('#grade-control').hidden = selectedGrade === null || view === 'focus';
  if (selectedGrade !== null) $('#grade-select').value=String(selectedGrade);
  if (graph) {
    if (view==='today') renderToday();
    if (view==='map') renderMap();
    if (view==='plan') renderQueue();
  }
}
function setView(next, updateURL = true) {
  if (!Object.hasOwn(titles,next)) next='today';
  if (next !== 'focus') { focusSequence++; focus=null; }
  view=next;
  document.querySelectorAll('[data-screen]').forEach(section => section.hidden = section.dataset.screen !== next);
  document.querySelectorAll('#school-nav [data-view]').forEach(button => button.setAttribute('aria-current',button.dataset.view===next ? 'page' : 'false'));
  $('#view-label').textContent=titles[next];
  document.body.classList.toggle('school-focused',next==='focus');
  $('#grade-control').hidden = selectedGrade === null || next === 'focus';
  if(updateURL && next!=='focus') history.replaceState(null,'','#'+next);
  notice('');
  if(next==='today') renderToday();
  if(next==='map') renderMap();
  if(next==='plan') {renderQueue();renderWeeklyPlan();}
  if(next==='library') loadCourses();
  window.scrollTo({top:0,behavior:'instant'});
}
function onboarding() {
  return `<section class="school-card onboarding"><h2>Choose a starting grade</h2><p>Pick a grade, open your first lesson, and try three questions. You can change grades any time.</p><div class="grade-options">${Array.from({length:13},(_,grade)=>`<button class="grade-option" data-grade="${grade}"><span>${grade===0?'Start with':'Grade'}</span><strong>${grade===0?'K':grade}</strong></button>`).join('')}</div><p class="small muted">You can practice without signing in. Guest progress stays in this browser.</p></section>`;
}
function pathArt() {
  return `<svg class="path-art" viewBox="0 0 220 250" aria-hidden="true"><path d="M186 255c-66-58-43-84-84-109s-39-57-9-86" fill="none" stroke="#c7ded0" stroke-width="29" stroke-linecap="round"/><path d="M186 255c-66-58-43-84-84-109s-39-57-9-86" fill="none" stroke="#f4faf5" stroke-width="2" stroke-dasharray="7 9"/><circle cx="98" cy="152" r="19" fill="#8cba86" stroke="#e8f3ed" stroke-width="7"/><path d="m91 151 5 5 9-10" fill="none" stroke="white" stroke-width="3" stroke-linecap="round"/><circle cx="85" cy="78" r="23" fill="#f4d279" stroke="#e8f3ed" stroke-width="7"/><path d="m85 66 3 8 9 1-7 5 2 9-7-5-7 5 2-9-7-5 9-1z" fill="#fff9df"/><path d="m160 99 8-20 8 20m-8-16v36" fill="none" stroke="#86aa87" stroke-width="4" stroke-linecap="round"/><circle cx="184" cy="157" r="6" fill="#b2cba6"/></svg>`;
}
function renderToday() {
  if(!graph) return;
  if(selectedGrade===null) {$('#today-content').innerHTML=onboarding();$('#today-subtitle').textContent='Your lessons and practice questions are included on this device.';return;}
  const node=nextNode(); if(!node) {$('#today-content').innerHTML='<div class="empty-state">This grade is not available yet. Choose another starting point.</div>';return;}
  const practiced=graph.nodes.filter(item=>practiceDone(item.id));
  const gradePracticed=currentNodes().filter(item=>practiceDone(item.id));
  const seen=new Set([node.id]),ahead=[...plannedIds().map(nodeById).filter(Boolean),...currentNodes()];
  const nextQueue=[node,...ahead.filter(item=>{if(seen.has(item.id)||practiceDone(item.id))return false;seen.add(item.id);return true;})].slice(0,3);
  const state=currentState(), award=learningAward(state.policy);
  const rewardNote=award===null?'The learning award is unavailable while the reward policy loads.':'Potential learning award: '+award+' credits after approval and eligibility checks.';
  const hasToday=practiced.some(item=>{const time=progressFor(item.id)?.last_practiced_at; return time && new Date(time*1000).toDateString()===new Date().toDateString();});
  $('#today-subtitle').textContent=`${gradeName(selectedGrade)} · A suggested path through four core subjects. Your pace, one idea at a time.`;
  $('#today-content').innerHTML=`<div class="today-grid"><section class="school-card next-card"><div class="card-content"><span class="school-kicker">${practiceDone(node.id)?'REVISIT & CONNECT':'YOUR NEXT LEARNING STOP'}</span><h2>${esc(node.title)}</h2><p>${esc(node.description || 'Connect a new idea, try it in a small example, and explain what you noticed.')}</p><div class="lesson-meta"><span class="subject-badge">${subjectShort[sourceSubject(node)]} · ${gradeName(node.grade)}</span><span>3 ideas · 3 questions</span></div><button class="school-primary" data-start="${esc(node.id)}">${practiceDone(node.id)?'Revisit this idea' :'Start this lesson'}</button> <button type="button" class="school-text" data-download-grade="${selectedGrade}">Download grade materials</button></div>${pathArt()}</section><section class="school-card momentum-card"><div class="card-heading"><div><span class="school-kicker">SMALL STEPS ADD UP</span><h2>Your growing path</h2></div></div><div class="momentum-top"><div class="progress-ring" style="--percent:${Math.round(gradePracticed.length/4*100)}"><strong>${gradePracticed.length}<span class="small"> / 4</span></strong></div><div><b>${hasToday?'You made time to learn.':'One learning step today.'}</b><p>Core subject stops explored in ${gradeName(selectedGrade).toLowerCase()}.</p></div></div><div class="milestone-strip">${[[1,'First discovery','✦'],[4,'Curious explorer','✧'],[12,'Path builder','⌘']].map(([count,label,mark])=>`<div class="milestone ${practiced.length>=count?'earned':''}"><span class="badge-mark" aria-hidden="true">${mark}</span><span>${label}<br>${Math.min(practiced.length,count)} / ${count} stops</span></div>`).join('')}</div><p class="small muted" style="margin:15px 0 0">Practice milestones ${state.guest?'stay in this browser':'sync to your account'}. Credits follow a separate review.</p></section></div><div class="today-lower"><section class="school-card route-preview"><div class="card-heading"><div><span class="school-kicker">YOU ARE HERE</span><h2>A clear next few steps</h2></div><span class="small-pill">${gradeName(selectedGrade)}</span></div>${nextQueue.map((item,i)=>`<div class="route-row ${i===0?'active':practiceDone(item.id)?'complete':''}"><span class="route-mark" aria-hidden="true">${practiceDone(item.id)?'✓':i+1}</span><div><h3>${esc(item.title)}</h3><p>${subjectShort[sourceSubject(item)]} · ${gradeName(item.grade)}</p></div><span class="route-label">${i===0?'Next stop':practiceDone(item.id)?'Explored':'Ahead'}</span></div>`).join('')}<button class="school-text" data-view="map">See the connections on your map</button></section><section class="school-card earning-card"><span class="school-kicker">YOUR KNOWLEDGEFI JOURNEY</span><h2>Let your learning become evidence.</h2><p>A completed practice is the start. Explain what you understand, then follow the review.</p><div class="earning-ladder"><div class="earning-step"><span>1</span>Learn and practice</div><div class="earning-step"><span>2</span>Submit your explanation</div><div class="earning-step"><span>3</span>Independent review & challenge period</div><div class="earning-step"><span>4</span>Earn eligible learning credits</div></div><p class="reward-note">${esc(rewardNote)} Practice alone issues no credits.</p><button class="school-text" data-action="rewards">See my shared KnowledgeFi journey</button></section></div>`;
}
async function chooseGrade(grade) {
  if(!Number.isInteger(grade)||grade<0||grade>12)return;
  selectedGrade=grade; selectedNodeId=`k12:g${grade}-math`; weeklyPlan=null;weeklySequence++;weeklyBusy=false;persistPreferences();refreshChrome();renderWeeklyPlan();
  if(view==='map')renderMap(); else if(view==='plan')renderQueue(); else if(view==='today')renderToday();
  await loadGrade(grade).catch(error=>{if(selectedGrade===grade)notice(error.message,true);});
}
async function loadGrade(grade) {
  if(gradeCache.has(grade)){currentGrade=gradeCache.get(grade);return currentGrade;}
  const ticket=++gradeSequence;
  const result=await platform.api('/v1/k12/grades/'+grade);
  gradeCache.set(grade,result);
  if(ticket===gradeSequence && selectedGrade===grade)currentGrade=result;
  return result;
}
function visibleMapNodes() {
  const grade=selectedGrade??6, subject=$('#map-subject').value;
  return graph.nodes.filter(node=>Math.abs(node.grade-grade)<=1 && (subject==='all'||sourceSubject(node)===subject));
}
function renderMap() {
  if(!graph)return;
  const nodes=visibleMapNodes(), allowed=new Set(nodes.map(node=>node.id));
  if(!allowed.has(selectedNodeId))selectedNodeId=nodes.find(node=>node.grade===(selectedGrade??6))?.id||nodes[0]?.id;
  $('#map-band-title').textContent=`${gradeName(Math.max(0,(selectedGrade??6)-1))} to ${gradeName(Math.min(12,(selectedGrade??6)+1))}`;
  mapHandle?.destroy?.();
  const statuses=Object.fromEntries(graph.nodes.map(node=>[node.id,nodeStatus(node.id)]));
  mapHandle=renderKnowledgeMap($('#knowledge-map'),{nodes,edges:graph.edges.filter(edge=>allowed.has(edge.source)&&allowed.has(edge.target)),statuses,selectedId:selectedNodeId,plannedIds:plannedIds(),onSelect:id=>{selectedNodeId=typeof id==='string'?id:id.id;renderMap();}});
  renderNodeDetail();disablePlanControls();
}
function renderNodeDetail() {
  const node=nodeById(selectedNodeId);if(!node){$('#map-detail').innerHTML='<p>Choose an idea on the map.</p>';return;}
  const prerequisites=(node.prerequisites||[]).map(nodeById).filter(Boolean), planned=plannedIds().includes(node.id);
  $('#map-detail').innerHTML=`<span class="subject-badge">${subjectShort[sourceSubject(node)]} · ${gradeName(node.grade)}</span><h2>${esc(node.title)}</h2><p>${esc(node.description)}</p><span class="small-pill">${statusLabel(nodeStatus(node.id))}</span><h3>The ideas you will connect</h3>${list((node.concepts||[]).map(concept=>concept.title))}${prerequisites.length?`<h3>Builds on</h3>${prerequisites.map(p=>`<button class="connection-link" data-node="${esc(p.id)}">${esc(p.title)}</button>`).join('')}`:''}<button class="school-primary" data-start="${esc(node.id)}">Explore this learning step</button><button class="school-secondary" data-plan-node="${esc(node.id)}">${planned?'Remove from my plan':'Add to my next steps'}</button><p class="node-context">${node.ceg?.sync_status==='synced'?'This idea is linked to the shared CEG knowledge network.':'This idea has a shared knowledge identity; graph synchronization is pending.'} Your private practice and review history stay separate from the public concept map.</p>`;
}
function disablePlanControls() { document.querySelectorAll('[data-plan-node],[data-move-node]').forEach(button=>button.disabled=planBusy); }
async function togglePlanned(id) {
  if(planBusy||!nodeById(id))return;
  const ids=plannedIds(),exists=ids.includes(id);
  if(!exists && ids.length>=20){notice('Your plan already has 20 ideas. Remove a step before adding another.');return;}
  planBusy=true;disablePlanControls();
  try{await platform.setPlan(exists?ids.filter(value=>value!==id):[...ids,id]);refreshChrome();if(view==='map')renderNodeDetail();notice(exists?'Removed from your next steps.':'Added to your next steps.');}catch(error){notice(error.message,true);}finally{planBusy=false;disablePlanControls();}
}
function renderQueue() {
  if(!graph)return;
  const ids=plannedIds(),nodes=ids.map(nodeById).filter(Boolean);
  $('#plan-count').textContent=`${nodes.length} ${nodes.length===1?'idea':'ideas'}`;
  $('#plan-queue').innerHTML=nodes.length?nodes.map((node,i)=>`<article class="queue-item"><span class="queue-position">${String(i+1).padStart(2,'0')}</span><div class="queue-content"><h3>${esc(node.title)}</h3><p>${gradeName(node.grade)} · ${subjectShort[sourceSubject(node)]} · ${statusLabel(nodeStatus(node.id))}</p><div class="queue-tools"><button data-start="${esc(node.id)}">${i===0?'Begin this step':'Explore'}</button>${i?`<button data-move-node="${esc(node.id)}">Move up</button>`:''}<button data-plan-node="${esc(node.id)}">Remove</button></div></div></article>`).join(''):'<div class="empty-state"><p>Your next steps are yours to choose.</p><p>Select an idea on the knowledge map, then add it to this plan.</p><button class="school-text" data-view="map">Open the knowledge map</button></div>';
  disablePlanControls();
  $('#rhythm-form button[type=submit]').disabled=selectedGrade===null||weeklyBusy;
  if(selectedGrade===null)$('#plan-queue').insertAdjacentHTML('beforeend','<p class="small muted">Choose a starting grade on Today to create a weekly schedule.</p>');
}
async function movePlanned(id) { if(planBusy)return;const ids=plannedIds(),index=ids.indexOf(id);if(index<1)return;[ids[index-1],ids[index]]=[ids[index],ids[index-1]];planBusy=true;disablePlanControls();try{await platform.setPlan(ids);renderQueue();}catch(error){notice(error.message,true);}finally{planBusy=false;disablePlanControls();} }
function stateNote() {
  const state=states.find(item=>item.code===$('#state-select').value); selectedState=state?.code||'';persistPreferences();
  $('#state-note').innerHTML=state?`<a href="${esc(state.standards_url)}" target="_blank" rel="noopener noreferrer">${esc(state.name)} standards directory</a>. Course-by-course alignment and local offerings are not verified.`:'National baseline. Confirm your school’s courses, prerequisites and graduation requirements with a teacher or counselor.';
}
async function buildWeeklyPlan(event) {
  event.preventDefault();if(selectedGrade===null||!guidance||weeklyBusy)return;
  const button=event.currentTarget.querySelector('button[type=submit]'),subjects=[...event.currentTarget.querySelectorAll('[name=plan-subject]:checked')].map(input=>input.value);
  if(!subjects.length){notice('Choose at least one subject for your weekly plan.');return;}
  const ticket=++weeklySequence,grade=selectedGrade;weeklyBusy=true;button.disabled=true;
  try{const result=await platform.api('/v1/k12/plans',{method:'POST',body:{grade,state:selectedState||null,subjects,start_date:$('#plan-date').value,weeks:Number($('#plan-weeks').value),minutes_per_day:Number($('#plan-minutes').value),days_per_week:Number($('#plan-days').value),content_hash:guidance.content_hash}});if(ticket!==weeklySequence||selectedGrade!==grade)return;weeklyPlan=result;renderWeeklyPlan();if(view==='plan')$('#weekly-plan').scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'start'});notice('Your suggested weekly plan is ready. Download it to keep a copy.');}catch(error){if(ticket===weeklySequence)notice(error.message,true);}finally{if(ticket===weeklySequence){weeklyBusy=false;button.disabled=selectedGrade===null;}}
}
function renderWeeklyPlan() {
  if(!weeklyPlan){$('#weekly-plan').innerHTML='';return;}
  const plan=weeklyPlan,c=plan.configuration;
  const assessmentTitles={diagnostic:'Starting check',weekly_check:'Weekly check',cumulative_review:'Four-week reflection',final_review:'End-of-plan reflection'};
  $('#weekly-plan').innerHTML=`<div class="week-plan-heading"><div><h2>${gradeName(c.grade)} · ${c.weeks} weeks of steady steps</h2><p>${c.minutes_per_day} minutes · ${c.days_per_week} days per week · starting ${dateText(c.start_date)}</p></div><button class="school-secondary" id="download-weekly">Download plan</button></div><p class="small muted">These sample activities and checkpoints repeat for retrieval practice. Ask a teacher for fresh examples before judging mastery.</p>${plan.weeks.map(week=>`<details class="week" ${week.number===1?'open':''}><summary>Week ${week.number} · ${dateText(week.start_date)} – ${dateText(week.end_date)}</summary><div class="week-content"><div class="week-sessions">${week.sessions.map(session=>`<article class="week-session"><strong>${dateText(session.date)} · ${subjectShort[session.subject]}</strong><p>${esc(session.activity)}</p><small>${session.minutes} minutes · ${esc(session.title)}</small></article>`).join('')}</div>${week.assessments.map(check=>`<div class="week-check"><strong>${assessmentTitles[check.kind]} · ${dateText(check.date)}</strong><p>${esc(check.instructions)}</p>${check.unit_ids.map(id=>`<button class="school-secondary" data-start="k12:${esc(id)}">${subjectShort[sourceSubject(nodeById('k12:'+id))]} checkpoint</button>`).join('')}</div>`).join('')}</div></details>`).join('')}`;
  $('#download-weekly').onclick=()=>downloadJSON(plan,`yog-universe-school-grade-${c.grade}-plan.json`);
}
function downloadJSON(value,filename) { const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000); }
async function loadCourses() {
  if(!platform)return;
  const ticket=++searchSequence,params=new URLSearchParams({limit:'12',offset:String(offset)});
  const query=$('#course-query').value.trim(),subject=$('#course-subject').value,grade=$('#course-grade').value;
  if(query)params.set('q',query);if(subject)params.set('subject',subject);if(grade!=='')params.set('grade',grade);
  $('#course-list').innerHTML='<div class="school-loading">Finding course references…</div>';$('#course-prev').disabled=$('#course-next').disabled=true;
  try{const data=await platform.api('/v1/catalog/courses?'+params);if(ticket!==searchSequence)return;total=data.total;$('#course-count').textContent=total?`${offset+1}–${Math.min(offset+12,total)} of ${total.toLocaleString()} matching classifications`:'No course classifications match these filters.';$('#course-list').innerHTML=data.items.length?data.items.map(course=>`<article class="course-card"><span class="course-code">${esc(course.code)} · ${esc(course.subject)}</span><h2>${esc(course.title)}</h2><p>${esc(course.description.slice(0,190))}${course.description.length>190?'…':''}</p><button class="school-text" data-course="${esc(course.code)}">Explore this course reference</button></article>`).join(''):'<div class="empty-state">Try a broader topic or include courses whose source does not specify a grade.</div>';$('#course-page').textContent=total?`Page ${Math.floor(offset/12)+1} of ${Math.ceil(total/12)}`:'';$('#course-prev').disabled=offset===0;$('#course-next').disabled=offset+12>=total;}catch(error){if(ticket===searchSequence){$('#course-list').innerHTML=`<div class="school-notice error">${esc(error.message)}</div>`;$('#course-count').textContent='Course library unavailable';}}
}
function openDialog(title,body) { dialogSequence++;$('#school-dialog-title').textContent=title;$('#school-dialog-body').innerHTML=body;if(!$('#school-dialog').open)$('#school-dialog').showModal();return dialogSequence; }
async function showCourse(code) {
  const ticket=openDialog('Course reference','<p>Opening the source reference…</p>');
  try{const course=await platform.api('/v1/catalog/courses/'+encodeURIComponent(code));if(ticket!==dialogSequence||!$('#school-dialog').open)return;$('#school-dialog-title').textContent=course.title;$('#school-dialog-body').innerHTML=`<span class="school-kicker">SCED ${esc(course.code)} · ${esc(course.subject)}</span><p style="margin-top:20px">${esc(course.description)}</p><div class="source-card"><p>${course.grade_min===null?'The source does not specify a grade.':`Source grade: ${course.grade_min===-1?'pre-kindergarten':gradeName(course.grade_min)}.`} Your school decides course availability, prerequisites and credit.</p><p><a href="${esc(course.source.url)}" target="_blank" rel="noopener noreferrer">Official NCES source workbook · version ${esc(course.source.version)}</a></p><p class="small">${course.ceg?'A source reference is linked to CEG.':'A CEG source reference has not been synchronized in this installation.'} This classification is a reference, not an enrollment offer or a completed learning step.</p></div>`;}catch(error){if(ticket===dialogSequence)$('#school-dialog-body').innerHTML=`<p>${esc(error.message)}</p>`;}
}
function showCoverage() {
  openDialog('A national reference. Your own path.',`<p>The library includes all 1,791 active NCES SCED 13 course classifications across 24 subjects, including 14 pre-kindergarten classifications. It does not claim to contain every school’s actual courses.</p><p>The learning map contains 52 independently authored core guidance units and 156 sample checkpoint questions across kindergarten through grade 12. These are guided practice, not complete course syllabuses, official exams, graduation certification or placement decisions.</p><p>Directories identify official guidance for all 50 states and Washington, D.C. Individual courses have not been matched to state standards. Work with a teacher or counselor on local requirements and accommodations.</p><h3>Learning references</h3>${guidance?`<ul>${guidance.source_references.map(source=>`<li><a href="${esc(source.url)}" target="_blank" rel="noopener noreferrer">${esc(source.title)}</a></li>`).join('')}</ul>`:''}<p>Your public concept map shares CEG identities with the wider knowledge network. Private practice and review evidence are kept separate. KnowledgeFi credits are nontransferable in-app rewards, issued only through the shared review process.</p>`);
}
async function startFocus(id) {
  const node=nodeById(id);if(!node)return;
  const ticket=++focusSequence;focus=null;view='focus';document.body.classList.add('school-focused');$('#grade-control').hidden=true;
  document.querySelectorAll('[data-screen]').forEach(section=>section.hidden=section.dataset.screen!=='focus');
  document.querySelectorAll('#school-nav [data-view]').forEach(button=>button.setAttribute('aria-current','false'));
  $('#view-label').textContent=titles.focus;$('#focus-context').textContent=`${gradeName(node.grade)} · ${subjectShort[sourceSubject(node)]}`;
  $('#focus-card').innerHTML='<div class="school-loading">Opening one clear learning step…</div>';notice('');window.scrollTo({top:0,behavior:'instant'});
  try{const data=await loadGrade(node.grade);if(ticket!==focusSequence||view!=='focus')return;focus=createPractice(node,data);renderFocus();}catch(error){if(ticket===focusSequence)$('#focus-card').innerHTML=`<div class="school-notice error">${esc(error.message)}</div><div class="focus-actions"><button class="school-primary" data-reload>Reload learning content</button><button class="school-secondary" data-view="today">Return to Today</button></div>`;}
}
function setFocusStage(stage) { document.querySelectorAll('[data-stage]').forEach(item=>{item.classList.toggle('active',item.dataset.stage===stage);item.classList.toggle('done',['learn','check','reflect'].indexOf(item.dataset.stage)<['learn','check','reflect'].indexOf(stage));}); }
function renderFocus() {
  if(!focus)return;
  const {unit,phase,index}=focus;
  if(phase==='learn') {
    setFocusStage('learn');
    $('#focus-card').innerHTML=`<span class="school-kicker">UNDERSTAND THE IDEA</span><h1>${esc(unit.title)}</h1><span class="focus-count">Idea ${index+1} of ${unit.focus.length}</span><p class="idea-text">${esc(unit.focus[index])}</p><div class="try-box"><strong>MAKE IT CONCRETE</strong><p>${esc(unit.activities[index%unit.activities.length])}</p></div>${index===0?`<details class="small muted"><summary>Check your starting point</summary>${list(unit.readiness)}</details>`:''}<div class="focus-actions"><button class="school-primary" id="focus-next">${index<unit.focus.length-1?'Explore the next idea':'Try it yourself'}</button>${index?'<button class="school-text" id="focus-back">Revisit the previous idea</button>':''}</div>`;
    $('#focus-next').onclick=()=>{if(focus.index<unit.focus.length-1)focus.index++;else{focus.phase='questions';focus.index=0;}renderFocus();};
    if($('#focus-back'))$('#focus-back').onclick=()=>{focus.index--;renderFocus();};
  } else if(phase==='questions') {
    setFocusStage('check');const question=unit.questions[index];let control;
    if(question.type==='numeric')control=`<label>Your answer (${esc(question.unit)})<input type="number" name="answer" step="any" inputmode="decimal" autocomplete="off" required></label>`;
    else if(question.type==='multiple_choice')control=`<fieldset style="border:0;margin:0;padding:0"><legend class="sr-only">Choose one answer</legend>${question.choices.map(choice=>`<label class="focus-choice"><input type="radio" name="answer" value="${esc(choice.id)}" required><span>${esc(choice.text)}</span></label>`).join('')}</fieldset>`;
    else control=`<label>Explain in your own words<textarea name="answer" required minlength="${question.minimum_characters||1}" maxlength="10000"></textarea></label><p class="small muted">An adult may record a younger learner’s spoken explanation. Written reasoning needs a person’s review.</p>`;
    $('#focus-card').innerHTML=`<span class="school-kicker">ONE QUESTION AT A TIME</span><h1>${esc(unit.title)}</h1><span class="focus-count">Question ${index+1} of ${unit.questions.length}</span><p class="question-prompt">${esc(question.prompt)}</p><form id="focus-answer">${control}<div class="focus-actions"><button class="school-primary" type="submit">${index<unit.questions.length-1?'Keep going':'Check my understanding'}</button><button class="school-text" id="focus-hint" type="button">I need a hint</button></div></form><div id="focus-hint-body"></div><div id="focus-error" role="status"></div>`;
    $('#focus-hint').onclick=()=>{focus.helped=true;$('#focus-hint-body').innerHTML=`<p class="hint-box">${esc(question.hint)}</p>`;$('#focus-hint').disabled=true;};
    $('#focus-answer').onsubmit=submitFocusAnswer;
  } else if(phase==='feedback') {
    setFocusStage('reflect');const item=focus.feedback.feedback[index],question=unit.questions[index];
    const label=item.correct===null?'Discuss your reasoning':item.correct?'The answer matches':'Try another approach';
    $('#focus-card').innerHTML=`<span class="feedback-label ${item.correct===false?'needs-work':''}">${label}</span><h1>Notice what changed.</h1><span class="focus-count">Reflection ${index+1} of ${unit.questions.length}</span><p class="question-prompt">${esc(question.prompt)}</p><section class="feedback-card ${item.correct===null?'manual':item.correct?'':'retry'}">${item.expected_answer!==undefined?`<p><strong>${esc(item.expected_answer)} ${esc(item.unit)}</strong></p>`:''}${item.correct_choice_id?`<p><strong>${esc(question.choices.find(choice=>choice.id===item.correct_choice_id)?.text)}</strong></p>`:''}<p>${esc(item.explanation)}</p><p><strong>Explore next:</strong> ${esc(item.remediation)}</p>${item.correct===null?`<p>An adult or teacher should review your original explanation against these criteria.</p>${list(item.rubric.map(r=>r.criterion))}<details><summary>Compare an example response</summary><p>${esc(item.model_answer)}</p></details>`:''}</section><div class="focus-actions"><button class="school-primary" id="feedback-next">${index<unit.questions.length-1?'Reflect on the next answer':'Finish this practice step'}</button></div><div id="focus-error" role="status"></div>`;
    $('#feedback-next').onclick=async()=>{if(focus.busy)return;if(focus.index<unit.questions.length-1){focus.index++;renderFocus();}else await finishFocus();};
  } else if(phase==='complete') {
    setFocusStage('reflect');const reward=learningAward(currentState().policy);
    $('#focus-card').innerHTML=`<div class="focus-complete-mark" aria-hidden="true">✦</div><span class="school-kicker">ONE MORE STOP EXPLORED</span><h1>You made room for a new idea.</h1><p>${esc(unit.title)}</p><div class="focus-summary"><span>${focus.feedback.automated_correct} of ${focus.feedback.automated_total} automatic answers matched</span><span>Written reasoning needs review</span></div><p class="muted">Your practice is recorded${currentState().guest?' in this browser':' in your account'}. Return in 1, 7 and 21 days with a fresh example to see what stays with you.</p><div class="credit-preview"><strong>${reward===null?'Review before rewards':reward+' potential credits'}</strong><p>Explain your understanding for independent review. Credit eligibility and a challenge period still apply.</p></div><div class="focus-actions"><button class="school-primary" id="focus-evidence">Prepare my learning evidence</button><button class="school-text" id="focus-finish">Return to my next step</button></div><p class="small muted" style="margin:22px 0 0">Practice completion is a personal milestone; it does not certify mastery or issue credits.</p>`;
    $('#focus-evidence').onclick=()=>platform.openEvidence(focus.node);
    $('#focus-finish').onclick=()=>setView('today');
  }
  const heading=$('#focus-card h1');if(heading){heading.tabIndex=-1;heading.focus({preventScroll:true});}
}
async function submitFocusAnswer(event) {
  event.preventDefault();if(!focus||focus.busy||!event.currentTarget.reportValidity())return;
  const active=focus,question=active.unit.questions[active.index],form=event.currentTarget,raw=new FormData(form).get('answer');
  try{active.answers[question.id]=readAnswer(question,raw);}catch(error){$('#focus-error').innerHTML=`<p class="school-notice error">${esc(error.message)}</p>`;return;}
  if(active.index<active.unit.questions.length-1){active.index++;renderFocus();return;}
  const ticket=focusSequence;active.busy=true;form.querySelectorAll('input,textarea,button').forEach(input=>input.disabled=true);
  try{const result=await platform.api('/v1/k12/units/'+encodeURIComponent(active.unit.id)+'/check',{method:'POST',body:{content_hash:active.content_hash,answers:active.answers}});if(ticket!==focusSequence||focus!==active)return;acceptFeedback(active,result);renderFocus();}catch(error){if(ticket===focusSequence&&focus===active){$('#focus-error').innerHTML=`<p class="school-notice error">${esc(error.message)}</p>`;form.querySelectorAll('input,textarea,button').forEach(input=>input.disabled=false);}}finally{active.busy=false;}
}
async function finishFocus() {
  if(!focus||focus.busy)return;const active=focus,ticket=focusSequence;active.busy=true;$('#feedback-next').disabled=true;
  try{if(!active.recorded){await platform.recordPractice(active.node);active.recorded=true;}if(ticket!==focusSequence||focus!==active)return;active.phase='complete';renderFocus();refreshChrome();}catch(error){if(ticket===focusSequence&&focus===active){$('#focus-error').innerHTML=`<p class="school-notice error">${esc(error.message)}</p>`;$('#feedback-next').disabled=false;}}finally{active.busy=false;}
}

$('#grade-select').innerHTML=Array.from({length:13},(_,grade)=>`<option value="${grade}">${gradeName(grade)}</option>`).join('');
$('#course-grade').insertAdjacentHTML('beforeend',Array.from({length:13},(_,grade)=>`<option value="${grade}">${gradeName(grade)}</option>`).join(''));
const today=new Date();$('#today-date').textContent=today.toLocaleDateString(undefined,{weekday:'short',month:'short',day:'numeric'});$('#plan-date').value=[today.getFullYear(),String(today.getMonth()+1).padStart(2,'0'),String(today.getDate()).padStart(2,'0')].join('-');
$('#grade-select').onchange=()=>chooseGrade(Number($('#grade-select').value));
$('#map-subject').onchange=renderMap;
$('#state-select').onchange=stateNote;
$('#rhythm-form').onsubmit=buildWeeklyPlan;
$('#catalog-search').onsubmit=event=>{event.preventDefault();offset=0;loadCourses();};
$('#course-prev').onclick=()=>{offset=Math.max(0,offset-12);loadCourses();};$('#course-next').onclick=()=>{if(offset+12<total){offset+=12;loadCourses();}};
$('#school-dialog-close').onclick=()=>$('#school-dialog').close();$('#school-dialog').addEventListener('close',()=>{dialogSequence++;});
$('#coverage-button').onclick=$('#footer-coverage').onclick=showCoverage;
$('#leave-focus').onclick=()=>setView('today');$('#focus-map').onclick=()=>{const node=focus?.node;if(node){selectedNodeId=node.id;selectedGrade=node.grade;persistPreferences();}setView('map');refreshChrome();};
$('#account-button').onclick=()=>platform?.openAccount();$('#rail-rewards').onclick=$('#rewards-button').onclick=()=>platform?.openRewards();
document.addEventListener('click',event=>{
  const target=event.target.closest('button');if(!target||target.disabled)return;
  if(target.hasAttribute('data-reload'))location.reload();
  else if(target.dataset.view)setView(target.dataset.view);
  else if(target.dataset.grade!==undefined)chooseGrade(Number(target.dataset.grade));
  else if(target.hasAttribute('data-download-grade')){
    const grade=Number(target.dataset.downloadGrade);
    target.disabled=true;
    loadGrade(grade).then(pack=>saveText(gradeWorkbook(pack), `yog-universe-grade-${grade}.txt`))
      .catch(error=>notice(error.message,true)).finally(()=>{target.disabled=false;});
  }
  else if(target.dataset.start)startFocus(target.dataset.start);
  else if(target.dataset.node){const node=nodeById(target.dataset.node);if(node){selectedGrade=node.grade;selectedNodeId=node.id;persistPreferences();refreshChrome();renderMap();}}
  else if(target.dataset.planNode)togglePlanned(target.dataset.planNode);
  else if(target.dataset.moveNode)movePlanned(target.dataset.moveNode);
  else if(target.dataset.course)showCourse(target.dataset.course);
  else if(target.dataset.action==='rewards')platform?.openRewards();
});
window.addEventListener('hashchange',()=>{const requested=location.hash.slice(1);if(Object.hasOwn(titles,requested)&&requested!=='focus')setView(requested,false);});

try {
  platform=await createPlatform({app:'k12',onChange:refreshChrome});
  const values=await Promise.all([platform.api('/v1/pathways/k12/map'),platform.api('/v1/k12/map')]);
  graph=values[0];guidance=values[1];
  if(!Array.isArray(graph.nodes)||!graph.nodes.length||!Array.isArray(graph.edges))throw new Error('The learning map is unavailable. Please reload when the service is ready.');
  const extras=await Promise.allSettled([platform.api('/v1/catalog/states'),platform.api('/v1/catalog/subjects')]);
  if(extras[0].status==='fulfilled'){states=extras[0].value.items;$('#state-select').insertAdjacentHTML('beforeend',states.map(state=>`<option value="${esc(state.code)}">${esc(state.name)}</option>`).join(''));if(states.some(state=>state.code===selectedState))$('#state-select').value=selectedState;}
  if(extras[1].status==='fulfilled')$('#course-subject').insertAdjacentHTML('beforeend',extras[1].value.items.map(subject=>`<option value="${esc(subject.code)}">${esc(subject.title)}</option>`).join(''));
  stateNote();
  const query=new URLSearchParams(location.search);$('#course-query').value=(query.get('q')||'').slice(0,200);
  if(/^\d{2}$/.test(query.get('subject')||''))$('#course-subject').value=query.get('subject');
  if(/^(?:[0-9]|1[0-2])$/.test(query.get('grade')||''))$('#course-grade').value=query.get('grade');
  refreshChrome();
  const requested=query.get('view')||location.hash.slice(1)||'today';setView(Object.hasOwn(titles,requested)&&requested!=='focus'?requested:'today');
  if(selectedGrade!==null)loadGrade(selectedGrade).catch(error=>notice(error.message,true));
}catch(error){notice(error.message||'The School learning space could not load. Please reload after the service is ready.',true);$('#today-content').innerHTML='<div class="empty-state"><h2>Your learning space is temporarily unavailable.</h2><p>Reload once the local education service is running. Your saved account progress stays on the server.</p><button class="school-secondary" id="retry-school">Reload this page</button></div>';$('#retry-school').onclick=()=>location.reload();}
