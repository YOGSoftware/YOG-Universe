// Browser-local practice indicators. These are deliberately not reward or credential records.
export const DAY = 86400000;
export function questionIndex(map) {
  return Object.assign(Object.create(null), Object.fromEntries([...map.skills.flatMap(s => s.questions), map.integrative_question].map(q => [q.id, q])));
}
export function freshState(map) {
  return {version: 1, content_hash: map.content_hash, diagnosticDone: false, target: 4,
    focus: map.skills[0].id, difficulty: 3, records: [], instruction: {}, exposures: {}, active: null, final: null};
}
export function restoreState(raw, map, now = Date.now()) {
  if (!raw || raw.version !== 1 || raw.content_hash !== map.content_hash || typeof raw.diagnosticDone !== 'boolean' ||
      ![4, 5].includes(raw.target) || !map.skills.some(s => s.id === raw.focus) ||
      !Number.isInteger(raw.difficulty) || raw.difficulty < 1 || raw.difficulty > 5 ||
      !Array.isArray(raw.records) || raw.records.length > 5000) throw new Error('This progress file does not match the current course.');
  const index = questionIndex(map), result = freshState(map);
  const timestamp = t => Number.isSafeInteger(t) && t > 0 && t <= now + 60000;
  Object.assign(result, {diagnosticDone: raw.diagnosticDone, target: raw.target, focus: raw.focus, difficulty: raw.difficulty});
  result.records = raw.records.map(r => {
    if (!r || typeof r.question_id !== 'string' || !index[r.question_id] || !timestamp(r.at) || ![true, false, null].includes(r.correct) ||
        typeof r.helped !== 'boolean' || typeof r.answer_revealed !== 'boolean' || typeof r.unprompted !== 'boolean' ||
        !['automatic', 'partner', 'self'].includes(r.review_source) ||
        (r.unprompted && (index[r.question_id].check_kind !== 'recall' || r.helped || r.answer_revealed)) ||
        (index[r.question_id].type === 'short_response' && r.review_source === 'automatic' && r.correct !== null)) {
      throw new Error('The saved practice records are invalid.');
    }
    return {question_id: r.question_id, at: r.at, correct: r.correct, helped: r.helped,
      answer_revealed: r.answer_revealed, unprompted: r.unprompted, review_source: r.review_source};
  });
  for (const [field, validKey] of [['instruction', k => map.skills.some(s => s.id === k)], ['exposures', k => !!index[k]]]) {
    if (!raw[field] || Array.isArray(raw[field]) || typeof raw[field] !== 'object') throw new Error('Invalid review history.');
    for (const [key, value] of Object.entries(raw[field])) {
      if (!validKey(key) || !timestamp(value)) throw new Error('Invalid review history.');
      result[field][key] = value;
    }
  }
  if (raw.active !== null) {
    const a = raw.active;
    if (!a || typeof a.id !== 'string' || !index[a.id] || !Number.isInteger(a.failed) || a.failed < 0 || a.failed > 3 ||
        typeof a.helped !== 'boolean' || typeof a.revealed !== 'boolean' || ((a.failed > 0 || a.revealed) && !a.helped)) throw new Error('Invalid saved question.');
    result.active = {id: a.id, failed: a.failed, helped: a.helped, revealed: a.revealed};
  }
  if (raw.final !== null) {
    if (!raw.final || !timestamp(raw.final.startedAt) || !Number.isInteger(raw.final.cursor) || raw.final.cursor < 0 || raw.final.cursor > 9) throw new Error('Invalid assessment progress.');
    result.final = {startedAt: raw.final.startedAt, cursor: raw.final.cursor};
  }
  return result;
}
export function markInstruction(state, skillId, questionId = null, now = Date.now()) {
  state.instruction[skillId] = now;
  if (questionId) state.exposures[questionId] = now;
  if (state.active) state.active.helped = true;
}
export function isAssisted(state, q, now = Date.now()) {
  return !!state.active?.helped || !!state.active?.revealed || (state.active?.failed || 0) > 0 ||
    now - (state.exposures[q.id] || 0) < DAY ||
    (q.check_kind === 'recall' && now - (state.instruction[q.skill_id] || 0) < DAY);
}
export function recordResult(state, q, result, source = 'automatic', now = Date.now()) {
  const helped = isAssisted(state, q, now) || !!result.answer_revealed;
  const r = {question_id: q.id, at: now, correct: result.correct,
    helped, answer_revealed: !!result.answer_revealed,
    unprompted: q.check_kind === 'recall' && !helped, review_source: source};
  state.records.push(r);
  state.records = state.records.slice(-5000);
  return r;
}
export function eligible(r) { return r.correct === true && !r.helped && !r.answer_revealed && r.review_source !== 'self'; }
export function latestRecords(state) {
  const latest = new Map();
  for (const r of state.records) if (!latest.has(r.question_id) || latest.get(r.question_id).at <= r.at) latest.set(r.question_id, r);
  return [...latest.values()];
}
export function levels(state, map) {
  const index = questionIndex(map), latest = latestRecords(state);
  return Object.fromEntries(map.skills.map(skill => {
    const history = state.records.filter(r => index[r.question_id]?.skill_id === skill.id);
    const passed = latest.filter(r => index[r.question_id]?.skill_id === skill.id && eligible(r));
    const recalls = passed.filter(r => index[r.question_id].check_kind === 'recall' && r.unprompted);
    const lastFailure = Math.max(0, ...history.filter(r => r.correct === false).map(r => r.at));
    let level = history.length ? 1 : 0;
    if (new Set(passed.map(r => index[r.question_id].independent_group)).size >= 2 && recalls.some(r => r.at > lastFailure)) {
      level = 2;
      const has = (kind, human = false) => passed.some(r => index[r.question_id].check_kind === kind && (!human || r.review_source === 'partner'));
      if (has('application')) level = 3;
      if (level === 3 && has('reasoning', true)) level = 4;
      if (level === 4 && has('edge_case', true) && has('teach_back', true)) level = 5;
    }
    return [skill.id, level];
  }));
}
export function finalIds(map) { return [...map.skills.map(s => s.questions.find(q => q.check_kind === 'final').id), map.integrative_question_id]; }
export function complete(state, map) {
  if (!state.final || Object.values(levels(state, map)).some(l => l < state.target)) return false;
  const latest = new Map(latestRecords(state).map(r => [r.question_id, r]));
  return finalIds(map).every(id => { const r = latest.get(id); return r && r.at >= state.final.startedAt && eligible(r); });
}
export function dueReviews(state, map, now = Date.now()) {
  const index = questionIndex(map);
  return map.skills.flatMap(skill => {
    const history = state.records.filter(r => index[r.question_id]?.skill_id === skill.id);
    const first = Math.min(...history.filter(eligible).map(r => r.at));
    if (!Number.isFinite(first)) return [];
    const recalls = history.filter(r => eligible(r) && r.unprompted && index[r.question_id].check_kind === 'recall').sort((a,b) => a.at - b.at);
    let usedAt = first, next;
    for (const days of [1, 7, 21]) {
      const recall = recalls.find(r => r.at >= first + days * DAY && r.at >= usedAt + DAY);
      if (!recall) { next = days; break; }
      usedAt = recall.at;
    }
    const due = Math.max(first + (next || 0) * DAY, usedAt + DAY);
    return next && now >= due ? [{skill_id: skill.id, days: next, due,
      question_id: skill.questions.find(q => q.check_kind === 'recall').id}] : [];
  }).sort((a,b) => a.due - b.due);
}
export function nextQuestion(state, map, now = Date.now(), interleave = true) {
  const due = interleave && dueReviews(state, map, now).find(r => r.question_id !== state.active?.id);
  if (due) return due.question_id;
  const skill = map.skills.find(s => s.id === state.focus), latest = new Map(latestRecords(state).map(r => [r.question_id, r]));
  const choices = skill.questions.filter(q => q.check_kind !== 'final' && q.id !== state.active?.id);
  const unpassed = choices.filter(q => !latest.has(q.id) || !eligible(latest.get(q.id)));
  return (unpassed.length ? unpassed : choices).sort((a,b) => {
    // Delay recall after instruction; prefer fresh questions near the requested difficulty.
    const rank = q => (q.check_kind === 'recall' && now - (state.instruction[q.skill_id] || 0) < DAY ? 20 : 0) +
      (latest.has(q.id) ? 5 : 0) + Math.abs(q.difficulty - state.difficulty);
    return rank(a) - rank(b);
  })[0].id;
}
