// A practice must keep its map, lesson, and feedback on the same content revision.
export function createPractice(node, grade) {
  const unit = grade?.units?.find(item => item.id === node?.source_id);
  if (!unit) throw new Error('This learning unit is unavailable. Reload the learning content.');
  if (!/^[a-f0-9]{64}$/.test(grade.content_hash || '') || grade.content_hash !== node.content_hash) throw new Error('This lesson has changed since the map loaded. Reload the learning content before starting.');
  return {node, unit, content_hash:grade.content_hash, phase:'learn', index:0, answers:{}, feedback:null, recorded:false, helped:false, busy:false};
}

export function readAnswer(question, raw) {
  const text = typeof raw === 'string' ? raw.trim() : '';
  if (question.type === 'numeric') {
    const number = Number(text);
    if (!text || !Number.isFinite(number)) throw new Error('Enter a finite number in the requested unit.');
    return number;
  }
  if (question.type === 'multiple_choice') {
    if (!question.choices.some(choice => choice.id === text)) throw new Error('Choose one of the listed answers.');
    return text;
  }
  const minimum = question.minimum_characters || 1;
  if (text.length < minimum || text.length > 10000) throw new Error(`Record an explanation of ${minimum}–10,000 characters.`);
  return text;
}

export function acceptFeedback(practice, result) {
  const questions = practice.unit.questions;
  if (result?.unit_id !== practice.unit.id || result.content_hash !== practice.content_hash ||
      !Array.isArray(result.feedback) || result.feedback.length !== questions.length ||
      result.feedback.some((item, index) => item?.id !== questions[index].id || item?.type !== questions[index].type)) {
    throw new Error('The feedback does not match this practice. Please retry the check.');
  }
  practice.feedback = result;
  practice.phase = 'feedback';
  practice.index = 0;
}

export function learningAward(policy) {
  const amount = policy?.rewards?.learning;
  return Number.isSafeInteger(amount) && amount >= 0 ? amount : null;
}
