// Guest practice is separate from account records and can never contain a credit balance.
export const GUEST_KEY = 'howgwartz.pathways.guest.v1';
const apps = ['k12', 'quant'];
export function validNodeId(id, app) {
  return typeof id === 'string' && id.length <= 80 &&
    (app === 'k12' ? /^k12:g(?:[0-9]|1[0-2])-(?:math|ela|science|social-studies)$/.test(id)
      : app === 'quant' && /^quant:(?:(?:stats|cfa|cqf)-(?:0[1-9]|1[0-2])|ov-0[1-8])$/.test(id));
}
export function emptyGuest() { return {version:1,items:[],plans:{k12:[],quant:[]}}; }
export function restoreGuest(raw, now = Date.now()/1000) {
  if (!raw || raw.version !== 1 || !Array.isArray(raw.items) || raw.items.length > 300) return emptyGuest();
  const result = emptyGuest(), seen = new Set();
  for (const item of raw.items) {
    if (!item || !apps.includes(item.app) || !validNodeId(item.node_id,item.app) || seen.has(item.node_id) ||
        !Number.isSafeInteger(item.practice_count) || item.practice_count < 1 || item.practice_count > 100000 ||
        !Number.isSafeInteger(item.last_practiced_at) || item.last_practiced_at < 1 || item.last_practiced_at > now+60) continue;
    seen.add(item.node_id);
    result.items.push({node_id:item.node_id,app:item.app,status:'practiced',practice_count:item.practice_count,
      last_practiced_at:item.last_practiced_at,work_id:null,work_status:null});
  }
  for (const app of apps) {
    const plan = raw.plans?.[app];
    if (Array.isArray(plan)) result.plans[app] = [...new Set(plan.filter(id => validNodeId(id,app)))].slice(0,20);
  }
  return result;
}
export function recordGuest(guest, node, now = Math.floor(Date.now()/1000)) {
  if (!validNodeId(node.id,node.app)) throw new Error('Choose a learning step from the knowledge map.');
  let item = guest.items.find(i=>i.node_id===node.id);
  if (!item) { item={node_id:node.id,app:node.app,status:'practiced',practice_count:0,last_practiced_at:now,work_id:null,work_status:null};guest.items.push(item); }
  item.practice_count=Math.min(100000,item.practice_count+1);item.last_practiced_at=now;
  return item;
}
export function planGuest(guest, app, ids) {
  if (!apps.includes(app) || !Array.isArray(ids) || ids.length > 20 || ids.some(id=>!validNodeId(id,app))) throw new Error('Choose up to 20 steps within this app.');
  guest.plans[app]=[...new Set(ids)];
  return guest.plans[app];
}
