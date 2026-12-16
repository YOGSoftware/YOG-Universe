import {freshState, restoreState, questionIndex, levels, recordResult, markInstruction, nextQuestion, dueReviews, finalIds, complete, isAssisted} from './state.mjs';
import {createPlatform} from '/shared/platform.js';
import {renderKnowledgeMap} from '/shared/map.js';
const $ = s => document.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const KEY = 'howgwartz.socratic.v1';
let map, state, index, question, result, diagnostic = [], diagnosticCursor = 0, busy = false, sequence = 0, formLocked = false;
let platform, pathway, network, requestedSkill = new URLSearchParams(location.search).get('skill');
let savedPractice = new Set(), accountId;
const list = xs => `<ul>${xs.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`;
function notify(message, error = false) { $('#notice').innerHTML = message ? `<div class="notice${error ? ' error' : ''}">${esc(message)}</div>` : ''; }
function save() { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { notify('Browser storage is unavailable. Save a progress file before leaving.'); } }
async function api(path, body) {
  const response = await fetch('/v1/socratic/' + path, {headers: {Accept:'application/json', ...(body ? {'Content-Type':'application/json'} : {})}, ...(body ? {method:'POST', body:JSON.stringify(body)} : {})});
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) throw new Error(data?.error?.message || 'The tutor service is unavailable. Reload after the local server is ready.');
  if (map && data.content_hash && data.content_hash !== map.content_hash) throw new Error('The course changed. Save your progress, then reload the tutor.');
  return data;
}
function setBusy(value) {
  busy = value;
  document.querySelectorAll('#workspace button, #skills button, #reviews button, #final, #target, #import, #reset, #export, #shared-account').forEach(b => b.disabled = value);
  $('#answer-form')?.querySelectorAll('input,textarea,button').forEach(b => b.disabled = value || formLocked);
  if (!value && state && map) renderMap();
}
function renderMap() {
  const values = levels(state, map), sum = Object.values(values).reduce((a,b) => a+b, 0);
  $('#overall').textContent = `${sum} / 40`;
  $('#skills').innerHTML = map.skills.map(s => `<button class="skill" data-skill="${s.id}" aria-pressed="${s.id === state.focus}" ${!state.diagnosticDone || busy ? 'disabled' : ''}><span class="skill-title">${esc(s.title)} <span>${values[s.id]} / 5</span></span><span class="meter" aria-hidden="true"><i style="width:${values[s.id]*20}%"></i></span></button>`).join('');
  $('#target').value = state.target;
  const ready = state.diagnosticDone && Object.values(values).every(v => v >= state.target);
  $('#final').disabled = busy || !ready;
  $('#final-note').textContent = ready ? 'Nine mixed questions: one per skill and one integrative discussion.' : `Reach practice level ${state.target} in each skill to start the nine-question mixed assessment.`;
  $('#reviews').innerHTML = dueReviews(state,map).map(r => `<button class="review-button" data-review="${r.question_id}">${esc(map.skills.find(s => s.id === r.skill_id).title)}: review due (${r.days}-day checkpoint)</button>`).join('');
  if ($('#progress-dialog').open) renderNetwork();
}
function renderNetwork() {
  if (!pathway || !platform) { $('#options-network').textContent = 'The connected map is available from the Quant workspace.'; return; }
  const nodes = pathway.nodes.filter(n => n.kind === 'socratic_skill');
  const visible = new Set(nodes.map(n => n.id));
  network?.destroy();
  network = renderKnowledgeMap($('#options-network'), {nodes, edges:pathway.edges.filter(e => visible.has(e.source) && visible.has(e.target)),
    statuses:Object.fromEntries(platform.state.progress.items.map(p => [p.node_id,p.status])), selectedId:'quant:'+state.focus,
    plannedIds:platform.state.progress.plans.quant || [], onSelect:id => chooseSkill(id.replace('quant:',''))});
}
function chooseSkill(id) {
  if (busy || !state?.diagnosticDone || !map.skills.some(s => s.id === id)) return;
  state.focus=id;state.final=null;$('#progress-dialog').close();
  openQuestion(nextQuestion(state,map,Date.now(),false));
}
function updateShared() {
  if (!platform) return;
  const nextAccount=platform.state.user?.id || null;
  $('#shared-account').textContent=platform.state.user?.display_name || 'Sign in';
  if (platform.state.connection==='ready' && accountId !== undefined && accountId !== nextAccount) {
    // A fresh document discards unsent explanations and in-flight answer callbacks.
    // The existing local state validator retains only provisional, answer-free practice.
    savedPractice.clear();location.reload();return;
  }
  if(platform.state.connection==='ready')accountId=nextAccount;
  if ($('#progress-dialog').open && state) renderNetwork();
}
async function finishPractice() {
  if (busy || !platform || !question || !result || state.final) return;
  const node=pathway?.nodes.find(n => n.id === 'quant:'+question.skill_id);
  if (!node || node.content_hash !== map.content_hash) { notify('The shared map needs to reload before this practice can be saved.',true); return; }
  setBusy(true);
  const owner=platform.state.user?.id || null;
  try {
    if (!savedPractice.has(node.id)) { await platform.recordPractice(node);savedPractice.add(node.id); }
    if(owner!==(platform.state.user?.id||null)){savedPractice.clear();notify('The account changed while saving. Check your Quant workspace before continuing.',true);return;}
    state.active=null;save();
    $('#phase').textContent='PRACTICE MILESTONE';$('#session-title').textContent='Pause. Explain what changed.';$('#step').textContent='Session saved';
    $('#question-area').innerHTML=`<p>You practiced <strong>${esc(node.title)}</strong>. Explain what you understand now, which assumptions the result depends on, and a different example that could test your explanation.</p><p class="small">This is a self-reported practice milestone, not verified mastery. No KnowledgeFi credits were issued.</p>`;
    $('#feedback').innerHTML='';$('#tools').hidden=true;$('#shared-practice').hidden=false;
    $('#shared-practice-message').textContent=platform.state.user?'Your practice is saved to your shared account. Submit an original explanation for independent review.':'Your practice is saved on this device. Sign in when you are ready to submit an explanation for review.';
    buttons([['prepare-evidence','Prepare learning evidence',true],['resume-practice','Keep practicing',false]]);
    $('#prepare-evidence').onclick=()=>platform.openEvidence(node).catch(e=>notify(e.message,true));
    $('#resume-practice').onclick=()=>openQuestion(nextQuestion(state,map));
    $('#evidence-button').hidden=true;
  } catch(e) { notify(e.message,true); }
  finally { setBusy(false); }
}
function buttons(items) {
  $('#actions').innerHTML = items.map(([id, label, primary]) => `<button id="${id}" class="${primary ? 'primary' : 'secondary'}">${label}</button>`).join('');
}
function form(q) {
  let input;
  if (q.type === 'multiple_choice') input = `<fieldset class="choices" style="border:0;padding:0;margin:0"><legend class="small">Choose one answer</legend>${q.choices.map(c => `<label class="choice"><input type="radio" name="answer" value="${esc(c.id)}" required><span>${esc(c.text)}</span></label>`).join('')}</fieldset>`;
  else if (q.type === 'numeric') input = `<label>Your answer (${esc(q.unit)})<input name="answer" type="number" step="any" required autocomplete="off" inputmode="decimal"></label>`;
  else input = `<label>Explain your reasoning<textarea name="answer" minlength="${q.minimum_characters || 20}" maxlength="10000" required placeholder="State your assumptions and build your argument."></textarea></label>`;
  return `<p class="prompt" id="question-prompt">${esc(q.prompt)}</p><form id="answer-form" aria-describedby="question-prompt">${input}<div class="actions"><button class="primary" type="submit">${state.diagnosticDone ? 'Check my response' : 'Record & continue'}</button></div></form>`;
}
function readAnswer() {
  const f = $('#answer-form');
  if (!f.reportValidity()) return undefined;
  const value = new FormData(f).get('answer');
  if (question.type === 'numeric') {
    const n = Number(value); if (!Number.isFinite(n)) throw new Error('Enter a finite number.'); return n;
  }
  return value;
}
async function openQuestion(id, resume = false) {
  const ticket = ++sequence;
  formLocked = false;
  $('#shared-practice').hidden=true;
  $('#tools').hidden = true;
  setBusy(true); $('#feedback').innerHTML = ''; $('#actions').innerHTML = ''; $('#question-area').textContent = 'Opening your next question…';
  try {
    const q = await api('questions/' + id);
    if (ticket !== sequence) return;
    question = q; result = null;
    if (!resume) state.active = {id, failed:0, helped:false, revealed:false};
    state.focus = q.skill_id;
    $('#phase').textContent = !state.diagnosticDone ? 'STARTING DIAGNOSTIC' : state.final ? 'MIXED ASSESSMENT' : 'REASON THROUGH IT';
    $('#session-title').textContent = map.skills.find(s => s.id === q.skill_id).title;
    $('#step').textContent = !state.diagnosticDone ? `${diagnosticCursor+1} of 4` : state.final ? `${state.final.cursor+1} of 9` : q.check_kind.replaceAll('_',' ');
    $('#question-area').innerHTML = form(q);
    $('#session-title').setAttribute('tabindex','-1');$('#session-title').focus({preventScroll:true});
    $('#answer-form').onsubmit = submit;
    $('#tools').hidden = !state.diagnosticDone;
    $('#reveal').hidden = false;
    if (resume && state.active.helped) $('#feedback').innerHTML = '<p class="feedback">This resumed question remains guided practice. Earlier hints or attempts are retained; written answers are not saved.</p>';
    else if (q.check_kind === 'recall' && isAssisted(state,q)) $('#feedback').innerHTML = '<p class="feedback">You recently studied this skill. This recall is guided practice; return after 24 hours for it to count as independent recall.</p>';
    save();
  } catch (e) { notify(e.message,true); $('#question-area').textContent = 'This question could not load. Reload to retry.'; }
  finally { if (ticket === sequence) setBusy(false); }
}
function lockForm() { formLocked = true; $('#answer-form')?.querySelectorAll('input,textarea,button').forEach(x => x.disabled = true); }
function unlockForm() { formLocked = false; $('#answer-form')?.querySelectorAll('input,textarea,button').forEach(x => x.disabled = busy); }
function instruction(revealed = false) {
  state.active.helped = true;
  if (revealed) state.active.revealed = true;
  markInstruction(state, question.skill_id, revealed ? question.id : null);
}
async function submit(event) {
  event.preventDefault(); if (busy) return;
  try {
    const answer = readAnswer(); if (answer === undefined) return;
    if (!state.diagnosticDone) {
      diagnostic[diagnosticCursor] = {id:question.id, answer}; diagnosticCursor++;
      if (diagnosticCursor < 4) await openQuestion(map.diagnostic_question_ids[diagnosticCursor]);
      else await finishDiagnostic();
      return;
    }
    setBusy(true);
    result = await api(`questions/${question.id}/check`, {content_hash:map.content_hash, answer, failed_attempts:state.active.failed});
    const evidence = recordResult(state,question,result);
    if (result.status === 'correct') {
      lockForm();
      $('#feedback').innerHTML = `<div class="feedback"><h3>The answer matches.</h3><p>Keep the assumptions in view. A matching number or choice does not by itself verify the explanation.</p>${evidence.helped ? '<p>This was guided practice; it does not advance independent evidence.</p>' : ''}</div>`;
      nextActions();
    } else if (result.status === 'probe') {
      state.active.failed = Math.min(3,state.active.failed+1); instruction(); lockForm();
      $('#feedback').innerHTML = `<div class="feedback warning"><h3>Examine one smaller step.</h3><p>${esc(result.next_probe)}</p><form id="probe-form"><label>Your reasoning<textarea minlength="10" maxlength="3000" required></textarea></label><div class="actions"><button class="secondary">Return to the original question</button></div></form><p class="small">This reflection is not automatically graded.</p></div>`;
      $('#probe-form').onsubmit = e => { e.preventDefault(); if (!e.currentTarget.reportValidity()) return; result=null; $('#feedback').innerHTML='<p class="feedback">Use your reflection to revise the original answer.</p>'; unlockForm(); $('#answer-form [name=answer]').focus(); };
    } else if (result.status === 'study_and_retest') {
      instruction(true); lockForm(); showSolution(result);
    } else {
      lockForm(); showRubric(result);
    }
    save(); renderMap();
  } catch (e) { notify(e.message,true); }
  finally { setBusy(false); if (result?.status === 'correct' || result?.status === 'needs_rubric_review' || result?.status === 'study_and_retest' || result?.status === 'probe') lockForm(); }
}
async function finishDiagnostic() {
  setBusy(true);
  try {
    // No teaching or feedback is shown until all four starting questions are attempted.
    const checked = await Promise.all(diagnostic.map(d => api(`questions/${d.id}/check`, {content_hash:map.content_hash, answer:d.answer, failed_attempts:0})));
    for (let i=0; i<checked.length; i++) { state.active = {id:diagnostic[i].id,failed:0,helped:false,revealed:false}; recordResult(state,index[diagnostic[i].id],checked[i]); }
    state.diagnosticDone = true; state.active = null;
    state.focus = requestedSkill || checked.find(r => r.correct !== true)?.skill_id || map.skills[0].id;
    requestedSkill=null;
    $('#phase').textContent = 'YOUR STARTING POINT'; $('#session-title').textContent = 'Begin with the gaps.'; $('#step').textContent = '4 of 4 complete';
    $('#question-area').innerHTML = `<p>You matched ${checked.filter(r => r.correct).length} of four starting answers. These are clues for practice; they do not establish a skill level.</p><p>Suggested focus: <strong>${esc(map.skills.find(s => s.id === state.focus).title)}</strong>. Choose any skill in the map to change your starting point.</p>`;
    $('#feedback').innerHTML = ''; $('#tools').hidden = true;
    buttons([['begin','Begin guided practice',true]]); $('#begin').onclick = () => openQuestion(nextQuestion(state,map));
    save();
  } catch(e) { notify(e.message,true); diagnosticCursor=0; diagnostic=[]; await openQuestion(map.diagnostic_question_ids[0]); }
  finally { setBusy(false); }
}
function showRubric(r) {
  $('#feedback').innerHTML = `<div class="feedback manual"><h3>Your reasoning needs a person’s review.</h3><p>A partner should read the response you just submitted before you revise it or open the model answer. Check only criteria that are fully met.</p><form id="review-form">${r.rubric.map((c,i) => `<label class="rubric"><input type="checkbox" name="criterion" value="${i}"><span>${esc(c.criterion)} (${c.points} points)</span></label>`).join('')}<label class="rubric"><input id="partner-confirm" type="checkbox" required><span>A person reviewed my submitted response against this rubric. This is a local, unverified review record.</span></label><div class="actions"><button class="secondary" type="submit">Record partner review</button></div></form><details id="reasoning-probe"><summary>Explore a narrower question</summary><p>${esc(r.next_probe)}</p></details></div>`;
  $('#reasoning-probe').ontoggle = e => { if(e.target.open) { instruction(); save(); } };
  $('#review-form').onsubmit = e => {
    e.preventDefault(); if(!e.currentTarget.reportValidity()) return;
    const passed = e.currentTarget.querySelectorAll('[name=criterion]:checked').length === r.rubric.length;
    recordResult(state,question,{correct:passed,answer_revealed:state.active.revealed},'partner');
    if (!passed) instruction();
    $('#feedback').innerHTML = `<div class="feedback manual"><h3>${passed ? 'Partner review recorded.' : 'Revisit the gaps in your argument.'}</h3><p>${passed ? 'This local review remains unverified. It records the partner’s judgment of the submitted response.' : 'At least one rubric criterion was not met. Study the assumptions, then try another angle.'}</p></div>`;
    save(); renderMap(); nextActions();
  };
  buttons([['skip-review','Continue; leave review pending',true],...(!state.final && platform && pathway ? [['finish-practice','Finish this practice',false]] : [])]); $('#skip-review').onclick = advance;
  $('#finish-practice')?.addEventListener('click',finishPractice);
}
function showSolution(r) {
  const s = r.solution;
  $('#feedback').innerHTML = `<div class="feedback warning"><h3>Study the gap, then change the angle.</h3>${s.expected_answer !== undefined ? `<p><strong>${esc(s.expected_answer)} ${esc(s.unit)}</strong></p>` : ''}${s.correct_choice_text ? `<p><strong>${esc(s.correct_choice_text)}</strong></p>` : ''}<p>${esc(s.explanation)}</p>${s.model_answer ? `<p>${esc(s.model_answer)}</p>` : ''}<p>${esc(s.remediation)}</p><p class="small">This solution is study material. It cannot count as independent evidence; wait 24 hours before recall counts again.</p></div>`;
  buttons([['retest','Try a different angle',true]]);
  $('#retest').onclick = () => { state.final=null; openQuestion(r.retest_question_id); };
}
function nextActions() { buttons([['continue',state.final ? 'Continue assessment' : 'Next question',true],...(!state.final && platform && pathway ? [['finish-practice','Finish this practice',false]] : [])]); $('#continue').onclick=advance;$('#finish-practice')?.addEventListener('click',finishPractice); }
async function advance() {
  if (state.final) {
    state.final.cursor++;
    if (state.final.cursor < finalIds(map).length) return openQuestion(finalIds(map)[state.final.cursor]);
    const done = complete(state,map);
    $('#phase').textContent='ASSESSMENT REVIEW'; $('#session-title').textContent=done ? 'Practice target demonstrated locally.' : 'Return to the unfinished evidence.'; $('#step').textContent='9 of 9';
    $('#question-area').innerHTML=`<p>${done ? 'Every skill has reached the selected practice target, and all nine final responses have matching checks or partner reviews without recorded assistance.' : 'One or more skills or final responses still need independent checks or a partner’s review. A completed sequence alone does not pass the assessment.'}</p><p class="small">This is browser-local practice evidence, not a credential or a verified professional assessment.</p>`;
    $('#feedback').innerHTML=''; $('#tools').hidden=true; state.active=null;
    buttons([['back-practice','Return to guided practice',true]]); $('#back-practice').onclick=()=>{state.final=null;openQuestion(nextQuestion(state,map));};save();renderMap();return;
  }
  await openQuestion(nextQuestion(state,map));
}
$('#skills').onclick=e=>{const b=e.target.closest('[data-skill]');if(b)chooseSkill(b.dataset.skill);};
$('#reviews').onclick=e=>{const b=e.target.closest('[data-review]');if(b&&!busy&&state.diagnosticDone){state.final=null;$('#progress-dialog').close();openQuestion(b.dataset.review);}};
$('#target').onchange=()=>{state.target=Number($('#target').value);state.final=null;save();renderMap();};
for(const [id,delta] of [['easier',-1],['harder',1]]) $('#'+id).onclick=()=>{if(busy)return;state.difficulty=Math.max(1,Math.min(5,state.difficulty+delta));state.final=null;save();notify(`Next questions will favor difficulty ${state.difficulty} of 5.`);openQuestion(nextQuestion(state,map));};
$('#reveal').onclick=async()=>{if(busy||!question)return;setBusy(true);try{const r=await api(`questions/${question.id}/check`,{content_hash:map.content_hash,answer:null,show_solution:true});instruction(true);recordResult(state,question,r);result=r;lockForm();showSolution(r);save();}catch(e){notify(e.message,true);}finally{setBusy(false);lockForm();}};
$('#study').onclick=async()=>{if(busy||!question)return;setBusy(true);try{const s=await api('skills/'+question.skill_id);instruction();save();$('#notes-title').textContent=s.title;$('#notes-body').innerHTML=s.concepts.map(c=>`<section class="concept"><h3>${esc(c.title)}</h3><p>${esc(c.explanation)}</p><p class="formula">${esc(c.formula)}</p><strong>Assumptions</strong>${list(c.assumptions)}<p><strong>Watch for:</strong> ${esc(c.common_mistake)}</p></section>`).join('')+`<section class="concept"><h3>Worked example</h3><p>${esc(s.worked_example.prompt)}</p><ol>${s.worked_example.steps.map(t=>`<li>${esc(t)}</li>`).join('')}</ol><p><strong>${esc(s.worked_example.answer)}</strong></p><p>${esc(s.worked_example.interpretation)}</p></section><p class="small">Notes count as guidance. Recall becomes eligible again after 24 hours.</p>`;$('#notes').showModal();}catch(e){notify(e.message,true);}finally{setBusy(false);if(result)lockForm();}};
$('#close-notes').onclick=()=>$('#notes').close();
$('#final').onclick=()=>{if(busy||Object.values(levels(state,map)).some(l=>l<state.target))return;state.final={startedAt:Date.now(),cursor:0};$('#progress-dialog').close();openQuestion(finalIds(map)[0]);};
$('#export').onclick=()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(state,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='yog-universe-options-progress.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
$('#import').onchange=async e=>{const file=e.target.files[0];if(!file||busy)return;setBusy(true);try{if(file.size>1500000)throw new Error('This progress file is too large.');const restored=restoreState(JSON.parse(await file.text()),map);state=restored;diagnostic=[];diagnosticCursor=0;save();notify('Progress restored. Local records and partner reviews are unverified.');await resume();}catch(err){notify(err.message,true);}finally{e.target.value='';setBusy(false);}};
$('#reset').onclick=()=>{if(busy||!confirm('Clear this browser’s tutor progress and begin the diagnostic again? Shared milestones and submitted evidence will remain.'))return;state=freshState(map);diagnostic=[];diagnosticCursor=0;savedPractice.clear();requestedSkill=null;save();$('#settings-dialog').close();resume();};
$('#open-progress').onclick=()=>{if(!state)return;$('#progress-dialog').showModal();renderMap();};
$('#close-progress').onclick=()=>$('#progress-dialog').close();
$('#open-settings').onclick=()=>$('#settings-dialog').showModal();
$('#close-settings').onclick=()=>$('#settings-dialog').close();
$('#shared-account').onclick=()=>platform?.openAccount();
$('#shared-rewards').onclick=()=>platform?.openRewards();
async function resume() {
  renderMap();
  if(!state.diagnosticDone){state.final=null;state.active=null;return openQuestion(map.diagnostic_question_ids[0]);}
  if(requestedSkill){state.focus=requestedSkill;requestedSkill=null;state.final=null;state.active=null;return openQuestion(nextQuestion(state,map,Date.now(),false));}
  if(state.final?.cursor===9){state.final.cursor=8;return advance();}
  if(state.active){if(state.records.some(r=>r.question_id===state.active.id))state.active.helped=true;return openQuestion(state.active.id,true);}
  await openQuestion(nextQuestion(state,map));
}
setBusy(true);
try {
  map=await api('map'); index=questionIndex(map); state=freshState(map);
  if(!map.skills.some(s=>s.id===requestedSkill))requestedSkill=null;
  try{const raw=localStorage.getItem(KEY);if(raw){if(raw.length>1500000)throw new Error('Stored progress is too large.');state=restoreState(JSON.parse(raw),map);}}catch{notify('Saved progress could not be restored for this course version. Starting a fresh diagnostic.');}
  $('#sources').innerHTML=`<ul>${map.source_references.map(s=>`<li><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.title)}</a></li>`).join('')}</ul>`;
  await resume();
}catch(e){notify(e.message,true);$('#session-title').textContent='Tutor unavailable';$('#question-area').innerHTML='<p>The learning service could not open this session. Reload to retry, or return to your <a href="/quant/">Quant workspace</a>.</p>';}
try {
  platform=await createPlatform({app:'quant',onChange:updateShared});updateShared();
  pathway=await platform.api('/v1/pathways/quant/map');
  if(result?.status==='correct')nextActions();
} catch(e) { $('#shared-account').textContent='Account unavailable';notify('Shared progress is temporarily unavailable. Your detailed tutor practice can continue in this browser.',true); }
