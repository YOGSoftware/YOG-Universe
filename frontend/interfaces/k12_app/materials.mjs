const MAX_BYTES = 512 * 1024;
export const LIBRARY_KEY = 'yog-universe.community-library.v1';

export function peerOrigin(value) {
  if (typeof value !== 'string' || !/^https?:\/\/[^\s/\\?#@]+\/?$/.test(value)) {
    throw new Error('Enter the installation address without a path, password, or query.');
  }
  const url = new URL(value);
  if (url.protocol !== 'https:' && !['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)) {
    throw new Error('An internet installation needs an HTTPS address.');
  }
  return url.origin;
}

export function readInvite(value) {
  if (typeof value !== 'string' || value.length > 4096) throw new Error('Paste the complete invitation.');
  let invite;
  try { invite = JSON.parse(value); } catch { throw new Error('Paste the complete invitation supplied by the sender.'); }
  if (!/^yog_share_[A-Za-z0-9_-]{43}$/.test(invite?.token || '')) throw new Error('The invitation has an invalid access key.');
  return {origin: peerOrigin(invite.origin), token: invite.token};
}

function readText(value, max) {
  if (typeof value !== 'string' || !value.trim() || value.length > max) throw new Error('A shared lesson contains invalid text.');
  return value;
}

export function readMaterials(data) {
  if (data?.format !== 'yog-universe.materials.v1' || !Array.isArray(data.materials)
      || !data.materials.length || data.materials.length > 13) throw new Error('The response is not a supported lesson pack.');
  const ids = new Set();
  let lessonCount = 0;
  return data.materials.map(item => {
    if (!/^grade-(?:[0-9]|1[0-2])$/.test(item?.id) || ids.has(item.id)
        || !Array.isArray(item.lessons) || !item.lessons.length || item.lessons.length > 5) throw new Error('The lesson pack contains an invalid grade.');
    ids.add(item.id);
    lessonCount += item.lessons.length;
    if (lessonCount > 53) throw new Error('The lesson pack has too many entries.');
    return {
      id: item.id, title: readText(item.title, 200),
      lessons: item.lessons.map(lesson => ({title: readText(lesson?.title, 200), body: readText(lesson?.body, 8000)})),
    };
  });
}

export async function downloadMaterials(invite, fetchPeer = fetch) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 20000);
  try {
    const response = await fetchPeer(invite.origin + '/v1/community/materials', {
      headers: {Authorization: 'Bearer ' + invite.token, Accept: 'application/json'},
      mode: 'cors', credentials: 'omit', redirect: 'error', cache: 'no-store',
      referrerPolicy: 'no-referrer', signal: controller.signal,
    });
    if ([401, 403, 404, 410].includes(response.status)) throw new Error('Access was declined. Ask the sender for a current invitation.');
    if (!response.ok) throw new Error('The other installation is unavailable. Try again when it is online.');
    if (!response.headers.get('content-type')?.startsWith('application/json')) throw new Error('The other installation did not send a lesson pack.');
    if (Number(response.headers.get('content-length')) > MAX_BYTES) throw new Error('The download is too large.');
    const reader = response.body.getReader(), decoder = new TextDecoder('utf-8', {fatal:true});
    let size = 0, raw = '';
    while (true) {
      const {done, value} = await reader.read();
      if (done) break;
      size += value.length;
      if (size > MAX_BYTES) { await reader.cancel(); throw new Error('The download is too large.'); }
      raw += decoder.decode(value, {stream:true});
    }
    return readMaterials(JSON.parse(raw + decoder.decode()));
  } catch (error) {
    if (error.name === 'AbortError' || error instanceof TypeError) throw new Error('Could not reach the sender. Check the address and that their installation is online.');
    throw error;
  } finally { clearTimeout(timer); }
}

export function restoreLibrary(raw) {
  if (raw == null) return [];
  if (raw.length > 2_000_000) throw new Error('Saved library exceeds the storage limit.');
  const records = JSON.parse(raw);
  if (!Array.isArray(records) || records.length > 32) throw new Error('Saved library could not be read.');
  return records.map(record => ({
    origin:peerOrigin(record.origin),
    materials:readMaterials({format:'yog-universe.materials.v1', materials:record.materials}),
  }));
}

export function saveText(text, name) {
  const url = URL.createObjectURL(new Blob([text], {type:'text/plain;charset=utf-8'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function gradeWorkbook(pack) {
  const lines = ['YOG Universe · ' + pack.grade.label, pack.grade.summary, ''];
  for (const unit of pack.units) {
    lines.push(unit.title, '', 'Understand', ...unit.focus, '', 'Try it', ...unit.activities, '', 'Check your understanding');
    for (const [index, question] of unit.questions.entries()) {
      lines.push((index + 1) + '. ' + question.prompt);
      for (const choice of question.choices || []) lines.push('   ' + choice.id + '. ' + choice.text);
      if (question.hint) lines.push('   Hint: ' + question.hint);
    }
    lines.push('', unit.next_step, '', '');
  }
  lines.push('Sources', ...pack.source_references.map(source => source.title + ' — ' + source.url), '', 'Material version ' + pack.version);
  return lines.join('\n');
}
