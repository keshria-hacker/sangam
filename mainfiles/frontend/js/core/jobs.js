/**
 * Job store — tracks all long-running work (Sangam-native).
 *
 * Jobs outlive views: a code-agent run keeps going when you switch tabs.
 * Each job: { id, kind, title, status, startedAt, endedAt, tokens, cost,
 *   model, progress, error, abort }
 * Status: running | needs-you | done | failed | stopped | paused
 *
 * UI: the Activity Tray renders from this store.
 */
import { getSetting } from '../shared/settings_store.js';


const jobs = new Map(); // id -> job
const listeners = new Set();
let seq = 0;

// FIX43-D: finished jobs were kept for the whole session (the
// prune below was a comment with no code) — a long day of agent/
// code/media runs accumulated job objects and their abort
// closures forever, and every emit re-sorted all of them. Keep
// the newest 100 finished jobs and drop finished jobs older
// than 24 h; running/needs-you/paused jobs are never pruned.
const MAX_FINISHED_JOBS = 100;
const FINISHED_JOB_TTL_MS = 24 * 60 * 60 * 1000;

function pruneFinishedJobs(now = Date.now()) {
  const finished = [...jobs.values()]
    .filter((j) => j.endedAt != null)
    .sort((a, b) => b.endedAt - a.endedAt);
  finished.forEach((job, index) => {
    if (index >= MAX_FINISHED_JOBS
        || now - job.endedAt > FINISHED_JOB_TTL_MS) {
      jobs.delete(job.id);
    }
  });
}

function emit() {
  const list = [...jobs.values()].sort((a, b) => b.startedAt - a.startedAt);
  for (const fn of listeners) { try { fn(list); } catch {} }
  document.dispatchEvent(new CustomEvent('sangam:jobs-changed', { detail: { jobs: list } }));
}

export function onJobsChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function getJobs() {
  return [...jobs.values()].sort((a, b) => b.startedAt - a.startedAt);
}

export function getActiveJobs() {
  return getJobs().filter((j) => j.status === 'running' || j.status === 'needs-you' || j.status === 'paused');
}

/** Start a job. Returns the job id. */
export function startJob({ kind, title, model = '', abort = null, workspaceId = '' }) {
  const id = `job-${Date.now().toString(36)}-${++seq}`;
  const job = {
    id, kind, title, model, workspaceId,
    status: 'running',
    startedAt: Date.now(),
    endedAt: null,
    tokens: 0,
    cost: 0,
    progress: 0,
    error: null,
    abort,
    seen: false,
  };
  jobs.set(id, job);
  pruneFinishedJobs();
  emit();
  maybeNotify(`Started: ${title}`);
  return id;
}

/** Update a job's fields. */
export function updateJob(id, patch) {
  const job = jobs.get(id);
  if (!job) return;
  Object.assign(job, patch);
  emit();
}

/** Mark a job done/failed. */
export function finishJob(id, status = 'done', error = null) {
  const job = jobs.get(id);
  if (!job) return;
  job.status = status;
  job.endedAt = Date.now();
  job.error = error;
  job.progress = status === 'done' ? 1 : job.progress;
  job.abort = null; // release the closure; stop only acts on live jobs
  pruneFinishedJobs();
  emit();
  if (status === 'done') maybeNotify(`Done: ${job.title}`);
  else if (status === 'failed') maybeNotify(`Failed: ${job.title}`);
  else if (status === 'needs-you') maybeNotify(`Needs you: ${job.title}`, true);
}

/** Stop a job via its abort handle. */
export function stopJob(id) {
  const job = jobs.get(id);
  if (!job || !['running', 'needs-you', 'paused'].includes(job.status)) return;
  try { job.abort?.(); } catch {}
  finishJob(id, 'stopped');
}


function maybeNotify(message, urgent = false) {
  try {
    const enabled = getSetting('notifyOnDone');
    if (!enabled && !urgent) return;
    if ('Notification' in window && Notification.permission === 'granted') {
      new Notification('Sangam', { body: message });
    }
  } catch {}
}

