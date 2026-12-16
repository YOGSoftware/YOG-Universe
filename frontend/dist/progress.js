import { LESSONS, GRADE_BANDS } from './curriculum.js';
export const STORAGE_KEY = 'howgwartz.learning.v1';
export const initialProgress = () => ({ band: '3–5', goal: 15, saved: [], plan: [], completions: {}, journal: [], drafts: [] });
export function parseProgress(text) {
  const value = JSON.parse(text || '{}');
  const result = initialProgress();
  if (!value || typeof value !== 'object') return result;
  if (GRADE_BANDS.includes(value.band)) result.band = value.band;
  if ([10, 15, 20, 30].includes(value.goal)) result.goal = value.goal;
  if (Array.isArray(value.plan)) result.plan = [...new Set(value.plan.filter(id => LESSONS.some(l => l.id === id)))];
  if (Array.isArray(value.saved)) result.saved = [...new Set(value.saved.filter(id => LESSONS.some(l => l.id === id)))];
  if (value.completions && typeof value.completions === 'object') {
    for (const lesson of LESSONS) {
      const c = value.completions[lesson.id];
      if (c && typeof c.date === 'string' && Number.isFinite(Date.parse(c.date))) result.completions[lesson.id] = {date: c.date, minutes: lesson.minutes};
    }
  }
  if (Array.isArray(value.journal)) result.journal = value.journal.filter(x => x && typeof x.text === 'string' && typeof x.id === 'string' && Number.isFinite(Date.parse(x.date))).slice(-500).map(x => ({id:x.id,text:x.text.slice(0,4000),date:x.date,title:String(x.title || 'A moment of discovery').slice(0,200)}));
  if (Array.isArray(value.drafts)) result.drafts = value.drafts.filter(x => x && typeof x.title === 'string' && typeof x.description === 'string').slice(-100);
  return result;
}
export const dayKey = date => {const d=new Date(date); return `${d.getFullYear()}-${d.getMonth()+1}-${d.getDate()}`;};
export function progressStats(progress, today = new Date()) {
  const completed = Object.values(progress.completions);
  const todayMinutes = completed.filter(c => dayKey(c.date) === dayKey(today)).reduce((sum,c)=>sum+c.minutes,0);
  const count = completed.length;
  return {count, todayMinutes, minutes:completed.reduce((sum,c)=>sum+c.minutes,0), points:count*25, level:Math.floor(count/3)+1, nextLevel:3-count%3, levelPercent:count%3/3*100};
}
export function finishLesson(progress, id, date = new Date().toISOString()) {
  const lesson = LESSONS.find(l=>l.id===id);
  if (!lesson || progress.completions[id]) return false;
  progress.completions[id] = {date,minutes:lesson.minutes};
  return true;
}
