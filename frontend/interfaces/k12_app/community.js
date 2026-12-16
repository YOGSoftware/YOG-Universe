import {createPlatform} from '/shared/platform.js';
import {LIBRARY_KEY, downloadMaterials, peerOrigin, readInvite, restoreLibrary, saveText} from './materials.mjs';

const $ = id => document.getElementById(id);
const receiveButton = $('receive-button');
let platform, ownerId, ownerGeneration = 0, issuedId = null;
let downloading = false;

function message(id, text, error = false) {
  const el = $(id);
  el.classList.toggle('error', error);
  el.textContent = text;
}
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function button(text, action) {
  const node = el('button', text, 'school-secondary');
  node.type = 'button';
  node.onclick = action;
  return node;
}
function packText(record) {
  const lines = ['YOG Universe · Community materials', record.origin, ''];
  for (const pack of record.materials) {
    lines.push(pack.title, '');
    for (const lesson of pack.lessons) lines.push(lesson.title, lesson.body, '');
  }
  return lines.join('\n');
}
function readSaved() {
  return restoreLibrary(localStorage.getItem(LIBRARY_KEY));
}
async function updateSaved(change) {
  const update = () => {
    const next = change(readSaved());
    const raw = JSON.stringify(next);
    if (raw.length > 2_000_000 || next.length > 32) throw new Error('The library is full. Download text copies and remove an older pack.');
    localStorage.setItem(LIBRARY_KEY, raw);
  };
  if (navigator.locks) await navigator.locks.request(LIBRARY_KEY, update);
  else update();
  renderLibrary();
}
function renderLibrary() {
  const list = $('packs');
  list.replaceChildren();
  try {
    const saved = readSaved();
    if (!saved.length) list.append(el('p', 'Downloaded lessons will appear here.'));
    for (const record of saved) {
      const pack = el('details', undefined, 'pack');
      const titles = record.materials.map(pack => pack.title).join(', ');
      pack.append(el('summary', titles), el('p', 'From ' + record.origin, 'source'));
      for (const material of record.materials) {
        pack.append(el('h3', material.title));
        for (const lesson of material.lessons) pack.append(el('h4', lesson.title), el('p', lesson.body, 'lesson-body'));
      }
      const key = JSON.stringify(record);
      pack.append(button('Download text copy', () => saveText(packText(record), 'yog-universe-shared-lessons.txt')),
        button('Remove from this browser', async () => {
          try {
            await updateSaved(items => items.filter(item => JSON.stringify(item) !== key));
            message('library-status', 'Lesson pack removed from this browser.');
          } catch (error) { message('library-status', error.message, true); }
        }));
      list.append(pack);
    }
  } catch {
    message('library-status', 'Saved materials are unavailable in this browser. You can still download a text copy of a new pack.', true);
  }
}
function previewInvite() {
  receiveButton.disabled = true;
  const value = $('invite').value.trim();
  if (!value) {
    message('peer-preview', 'Paste an invitation to see which installation you will contact.');
    return;
  }
  try {
    const {origin} = readInvite(value);
    message('peer-preview', 'Downloading will contact ' + origin + ' and save the shared lessons in this browser.');
    receiveButton.disabled = downloading;
  } catch (error) { message('peer-preview', error.message, true); }
}
$('invite').oninput = previewInvite;
$('receive').onsubmit = async event => {
  event.preventDefault();
  if (downloading) return;
  downloading = true;
  receiveButton.disabled = true;
  $('invite').disabled = true;
  message('receive-status', 'Downloading lessons…');
  try {
    const invite = readInvite($('invite').value.trim());
    const materials = await downloadMaterials(invite);
    const record = {origin:invite.origin, materials};
    try {
      await updateSaved(items => [record, ...items.filter(item => JSON.stringify(item) !== JSON.stringify(record))]);
      message('receive-status', 'Lessons saved. Open a pack below to read it.');
    } catch {
      saveText(packText(record), 'yog-universe-shared-lessons.txt');
      message('receive-status', 'Browser storage is full or unavailable. Your lessons were downloaded as a text file.');
    }
    $('invite').value = '';
  } catch (error) { message('receive-status', error.message, true); }
  finally {
    downloading = false;
    $('invite').disabled = false;
    previewInvite();
  }
};
window.addEventListener('storage', event => { if (event.key === LIBRARY_KEY || event.key === null) renderLibrary(); });
renderLibrary();

function hideIssued() {
  issuedId = null;
  $('issued').hidden = true;
  $('issued-invite').value = '';
}
function renderGrants(grants) {
  const list = $('grants');
  list.replaceChildren();
  if (!grants.length) list.append(el('p', 'You have no invitations yet.'));
  for (const grant of grants) {
    const row = el('div', undefined, 'grant');
    const expiration = new Date(grant.expires_at * 1000);
    const expired = expiration <= new Date();
    const status = grant.revoked ? 'Revoked' : expired ? 'Expired' : 'Expires ' + expiration.toLocaleString();
    row.append(el('strong', grant.label), el('p', status + ' · ' + grant.material_ids.join(', '), 'source'));
    if (!grant.revoked && !expired) {
      const revoke = button('Revoke access', async () => {
        const ticket = ownerGeneration;
        revoke.disabled = true;
        try {
          await platform.api('/v1/community/grants/' + encodeURIComponent(grant.id) + '/revoke', {method:'POST'});
          if (ticket !== ownerGeneration) return;
          if (issuedId === grant.id) hideIssued();
          message('owner-status', 'Access revoked.');
          await loadOwner(ticket);
        } catch (error) { if (ticket === ownerGeneration) message('owner-status', error.message, true); }
        finally { revoke.disabled = false; }
      });
      row.append(revoke);
    }
    list.append(row);
  }
}
async function loadOwner(ticket) {
  try {
    const data = await platform.api('/v1/community');
    if (ticket !== ownerGeneration) return;
    const grades = $('available-grades');
    if (!grades.children.length) {
      for (const item of data.materials) {
        const label = el('label'), box = el('input');
        box.type = 'checkbox';
        box.name = 'material';
        box.value = item.id;
        label.append(box, document.createTextNode(item.title));
        grades.append(label);
      }
    }
    renderGrants(data.grants);
    $('owner-tools').hidden = false;
  } catch (error) {
    if (ticket === ownerGeneration) {
      message('owner-status', error.message, true);
      $('owner-signin').textContent = 'Retry administrator connection';
    }
  }
}
function accountChanged() {
  if (!platform) return;
  const user = platform.state.user;
  const admin = user?.roles?.includes('admin');
  $('owner-signin').textContent = user ? admin ? 'Administrator account' : 'Switch to an administrator account' : 'Sign in as administrator';
  $('owner-signin').disabled = false;
  if ((admin ? user.id : null) === ownerId) return;
  ownerId = admin ? user.id : null;
  const ticket = ++ownerGeneration;
  hideIssued();
  $('owner-tools').hidden = true;
  $('grant').reset();
  $('host-origin').value = location.protocol === 'https:' ? location.origin : '';
  $('available-grades').replaceChildren();
  $('grants').replaceChildren();
  message('owner-status', '');
  if (ownerId) loadOwner(ticket);
}
$('owner-signin').onclick = async () => {
  if (ownerId && $('owner-tools').hidden) await loadOwner(ownerGeneration);
  else await platform?.openAccount();
};
$('grant').onsubmit = async event => {
  event.preventDefault();
  const submit = event.submitter;
  if (!ownerId || submit.disabled) return;
  const ticket = ownerGeneration;
  const materialIds = new FormData($('grant')).getAll('material');
  if (!materialIds.length) { message('owner-status', 'Choose at least one grade to share.', true); return; }
  submit.disabled = true;
  const title = $('activity-title').value.trim(), body = $('activity-body').value.trim();
  try {
    const origin = peerOrigin($('host-origin').value.trim());
    const label = $('grant-name').value.trim();
    if (!label) throw new Error('Give this invitation a name.');
    if (Boolean(title) !== Boolean(body)) throw new Error('Enter both a title and instructions for your activity.');
    const payload = {label, material_ids:materialIds};
    if (title) payload.activity = {title, body};
    const grant = await platform.api('/v1/community/grants', {method:'POST', body:payload});
    if (ticket !== ownerGeneration) return;
    const invite = JSON.stringify({origin,token:grant.token});
    readInvite(invite);
    issuedId = grant.id;
    $('issued-invite').value = invite;
    $('issued').hidden = false;
    $('issued-invite').focus();
    message('owner-status', 'Invitation created. Copy it before leaving this page.');
    await loadOwner(ticket);
  } catch (error) { if (ticket === ownerGeneration) message('owner-status', error.message, true); }
  finally { submit.disabled = false; }
};
$('copy-invite').onclick = async () => {
  try { await navigator.clipboard.writeText($('issued-invite').value); message('owner-status', 'Invitation copied.'); }
  catch { $('issued-invite').select(); message('owner-status', 'Invitation selected. Use your browser’s Copy command.'); }
};
window.addEventListener('pageshow', event => { if (event.persisted) location.reload(); });
platform = await createPlatform({app:'k12', onChange:accountChanged});
accountChanged();
