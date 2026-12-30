/**
 * Learning mode UI — interactive classroom (the classroom pattern).
 *
 * Flow: topic -> teacher lesson -> learner answers the check question ->
 * tutor gives Socratic feedback -> repeat. Shown only when the backend
 * `learning` feature flag is on.
 */

import { apiGet, apiPost, plainApiMessage } from '../../shared/http.js';
import { getFeatures } from '../../shared/features.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { renderRichMarkdown } from '../../shared/markdown.js';
import { popOverlayHistory, pushOverlayHistory, trapFocus } from '../../shared/focus_trap.js';
import { mountLessonNarration } from './lesson_narration.js';
import { lessonDisplay, splitLessonScenes } from './lesson_text.js';

// P24-UI17: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking a file clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

const studyStates = new WeakMap();

// P37-AUTO-AGENT: one idempotency key per user intent, scoped to
// the exact form content, kept only while the outcome is unknown
// (network failure, 409 still running) and rotated after a
// definitive answer — a deliberate re-run still runs, a lost
// response retried by hand re-shows the original instead of
// spending again. Module-level so slots survive re-renders.
const learnIntents = new Map();
async function learnPost(slot, path, body) {
  const scope = JSON.stringify(body);
  const current = learnIntents.get(slot);
  if (!current || current.scope !== scope) {
    learnIntents.set(slot, { scope, key: globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` });
  }
  try {
    const data = await (await apiPost(path, {
      ...body, idempotency_key: learnIntents.get(slot).key })).json();
    learnIntents.delete(slot);
    if (data?.deduplicated && data.detail) {
      showToast({ type: 'info', title: data.detail });
    }
    return data;
  } catch (err) {
    if (err?.status && err.status !== 409) learnIntents.delete(slot);
    throw err;
  }
}

export async function initLearn() {
  // Navigation via studio rail (core/nav.js) — no per-button wiring needed.
  // OPT-8: shared getter — one /features request for the whole startup.
  const enabled = !!(await getFeatures()).learning;
  if (!enabled) return false;
  // Navigation via studio rail — nothing to unhide.
  return true;
}

/**
 * Render the Learn UI into a tab body (replaces the old modal).
 */
export function renderLearnTab(bodyEl) {
  const previous = bodyEl.querySelector('.learn-tab');
  if (previous) studyStates.get(previous)?.releaseNarration?.();
  bodyEl.innerHTML = `
    <div class="learn-tab">
      <div class="learn-controls">
        <input id="learnTopic" class="provider-key-input" maxlength="500" placeholder="What do you want to learn? Type @ to scope the lesson to a folder or file." aria-label="Topic" autocomplete="off">
        <button class="btn-primary" id="learnStart" type="button" data-study-action>Start lesson</button>
        <button class="btn-secondary" id="learnOutline" type="button" data-study-action title="Generate editable outline">
          <i class="fa-solid fa-list" aria-hidden="true"></i> Outline
        </button>
        <button class="btn-secondary" id="learnImportSkill" type="button" title="Import a SKILL.md">
          <i class="fa-solid fa-file-import" aria-hidden="true"></i> Import skill
        </button>
      </div>
      <p class="settings-hint">Type what you want to learn — for example
        “photosynthesis” or “how loans work” — then press Start lesson.
        Outline plans the lesson first; type @ to learn from your own files.</p>
      <div class="learn-mention-list hidden" id="learnMentionList" role="listbox" aria-label="Knowledge scopes"></div>
      <p class="learn-scope-chip hidden" id="learnScopeChip"></p>
      <p class="settings-hint" data-study-status role="status"></p>
      <p class="settings-hint" data-learner-progress aria-live="polite"></p>
      <div class="learn-outline hidden" id="learnOutlineWrap"></div>
      <div class="learn-lesson hidden" id="learnLesson"></div>
      <div class="learn-classroom hidden" id="learnClassroom">
        <div class="learn-classroom-actions">
          <button class="btn-secondary btn-sm" id="learnRoundtableBtn" type="button" data-study-action>Classmates roundtable</button>
          <button class="btn-secondary btn-sm" id="learnSlidesBtn" type="button" data-study-action>Slides</button>
          <button class="btn-secondary btn-sm" id="learnPblBtn" type="button" data-study-action>Project</button>
          <button class="btn-secondary btn-sm" id="learnScenarioBtn" type="button" data-study-action>Guided scenario</button>
        </div>
      </div>
      <div class="learn-roundtable hidden" id="learnRoundtable"></div>
      <div class="learn-deck hidden" id="learnSlides" tabindex="-1" role="group" aria-label="Slide deck"></div>
      <div class="learn-pbl hidden" id="learnPbl"></div>
      <div class="learn-scenario hidden" id="learnScenario"></div>
      <div class="learn-scenes hidden" id="learnScenes"></div>
      <div class="learn-answer hidden" id="learnAnswerWrap">
        <textarea id="learnAnswer" rows="3" maxlength="5000" placeholder="Your answer to the check question…" aria-label="Your answer"></textarea>
        <button class="btn-secondary" id="learnCheck" type="button" data-study-action>Check my answer</button>
        <button class="btn-secondary" id="learnQuiz" type="button" data-study-action>Take quiz</button>
      </div>
      <div class="learn-feedback hidden" id="learnFeedback"></div>
      <div class="learn-quiz hidden" id="learnQuizWrap"></div>
    </div>`;
  const root = bodyEl.querySelector('.learn-tab');
  studyStates.set(root, {
    topic: '', lesson: '', fullLesson: '', submittedTopic: '', submittedAnswer: '',
    outlineTopic: '', outlineBaseline: '[]', gradedAnswers: '', pending: false,
    scope: '', scopeLabel: '', scopes: null, deck: null, deckIndex: 0, progressSeq: 0, pblDrafts: {},
    pbl: null, scenario: null, scenarioState: {},
  });
  root.addEventListener('input', () => syncStudyDraft(root));
  root.querySelector('#learnStart').addEventListener('click', () => startLesson(root));
  root.querySelector('#learnTopic').addEventListener('input', () => onTopicInput(root));
  // RS-E: a tap elsewhere (incl. switching destination) closes the
  // @ list and unregisters it, so Back never meets an invisible list.
  document.addEventListener('pointerdown', (event) => {
    const list = root.querySelector('#learnMentionList');
    if (!list || list.classList.contains('hidden')) return;
    if (!list.contains(event.target)
        && event.target !== root.querySelector('#learnTopic')) {
      hideMentionList(root);
    }
  }, true);
  root.querySelector('#learnTopic').addEventListener('keydown', (event) => {
    if (event.key === 'Escape'
        && !root.querySelector('#learnMentionList').classList.contains('hidden')) {
      event.preventDefault();
      hideMentionList(root);
    } else if (event.key === 'Enter' && !event.isComposing) {
      event.preventDefault();
      hideMentionList(root);
      startLesson(root);
    }
  });
  root.querySelector('#learnRoundtableBtn').addEventListener('click', () => runRoundtable(root));
  root.querySelector('#learnSlidesBtn').addEventListener('click', () => generateSlides(root));
  root.querySelector('#learnPblBtn').addEventListener('click', () => startPbl(root));
  root.querySelector('#learnScenarioBtn').addEventListener('click', () => startScenario(root));
  root.querySelector('#learnSlides').addEventListener('keydown', (event) => {
    if (event.key === 'ArrowLeft') { event.preventDefault(); showDeckSlide(root, -1); }
    if (event.key === 'ArrowRight') { event.preventDefault(); showDeckSlide(root, 1); }
  });
  root.querySelector('#learnCheck').addEventListener('click', () => checkAnswer(root));
  root.querySelector('#learnOutline').addEventListener('click', () => generateOutline(root));
  root.querySelector('#learnQuiz').addEventListener('click', () => generateQuiz(root));
  root.querySelector('#learnImportSkill').addEventListener('click', () => openSkillImporter(bodyEl));
  loadLearnerProgress(root);
}

async function loadLearnerProgress(root) {
  const line = root.querySelector('[data-learner-progress]');
  if (!line) return;
  const state = studyStates.get(root);
  const seq = ++state.progressSeq;
  try {
    const data = await (await apiGet('/learn/progress')).json();
    if (!root.isConnected || seq !== state.progressSeq) return;
    const sum = data.summary || {};
    if (!sum.total) { line.textContent = ''; return; }
    const resume = sum.resume?.[0];
    line.textContent = `Your progress: ${sum.completed} of ${sum.total} finished`
      + (resume ? ` · resume: ${resume.topic}${resume.position_label ? ` (${resume.position_label})` : ''}` : '')
      + '. ';
    // RI-C: "resume: …" was dead text — on return the topic box was
    // empty and continuing meant retyping it from memory. One tap
    // picks the lesson back up; a different typed topic is never
    // silently overwritten (typed words are never lost).
    if (resume?.topic) {
      const cont = document.createElement('button');
      cont.type = 'button';
      cont.className = 'btn-secondary btn-sm';
      cont.setAttribute('data-progress-continue', '');
      cont.textContent = `Continue ${resume.topic}`;
      cont.addEventListener('click', async () => {
        const input = root.querySelector('#learnTopic');
        const draft = input.value.trim();
        if (draft && draft !== resume.topic) {
          const approved = await showConfirmDialog({
            title: 'Replace the topic you typed?',
            message: `Your typed topic “${draft}” will be replaced by “${resume.topic}” so you can continue that lesson.`,
            confirmLabel: 'Continue lesson',
            danger: false,
          });
          if (!approved) return;
        }
        input.value = resume.topic;
        startLesson(root);
      });
      line.append(cont);
    }
  } catch {
    if (!root.isConnected || seq !== state.progressSeq) return;
    // P42-UI35: a failed progress load is named, never fake-empty;
    // shown progress stays, labelled, with retry in place.
    const shown = [...line.childNodes]
      .filter((node) => node.nodeType === Node.TEXT_NODE)
      .map((node) => node.textContent).join('').trim();
    line.textContent = shown && !shown.startsWith('Could not')
      ? `${shown.replace(/ \(may be out of date\)\.?$/, '')} (may be out of date). `
      : 'Could not load your learning progress. ';
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'btn-secondary btn-sm';
    retry.setAttribute('data-progress-retry', '');
    retry.textContent = 'Try again';
    retry.addEventListener('click', () => loadLearnerProgress(root));
    line.append(retry);
  }
}

export async function recordLearnerProgress(root, payload) {
  try {
    await apiPost('/learn/progress', payload);
    await loadLearnerProgress(root);
  } catch { /* progress sync is best-effort; never blocks learning */ }
}

function outlineSections(root) {
  return [...root.querySelectorAll('.learn-outline-sec')].map((section) => ({
    title: section.querySelector('[data-title]').value.trim(),
    points: section.querySelector('[data-points]').value.split('\n').map((point) => point.trim()).filter(Boolean),
    duration_min: section.querySelector('[data-duration]').valueAsNumber || 5,
  }));
}

function quizAnswers(root) {
  return [...root.querySelectorAll('.learn-quiz-q')].map((row) => row.querySelector(':checked')?.value || '');
}

function hasAnswerDraft(root, state) {
  const answer = root.querySelector('#learnAnswer').value.trim();
  const answers = quizAnswers(root);
  return (Boolean(answer) && answer !== state.submittedAnswer)
    || (answers.some(Boolean) && JSON.stringify(answers) !== state.gradedAnswers);
}

function pblDraftWords(root) {
  const state = studyStates.get(root);
  return [...root.querySelectorAll('#learnPbl [data-ms]')].some((row) => {
    const text = row.querySelector('[data-submission]')?.value.trim() || '';
    const saved = state.pbl?.milestones?.find((ms) => ms.id === row.dataset.ms)?.submission || '';
    return Boolean(text) && text !== saved.trim();
  });
}

function syncStudyDraft(root) {
  const state = studyStates.get(root);
  const topic = root.querySelector('#learnTopic').value.trim();
  setWorkspaceDraftStatus(root, (Boolean(topic) && topic !== state.submittedTopic)
    || hasAnswerDraft(root, state)
    || pblDraftWords(root)
    || JSON.stringify(outlineSections(root)) !== state.outlineBaseline);
  // P42-UI35: feedback/score for earlier words says so once edited.
  const feedbackNote = root.querySelector('[data-feedback-stale]');
  if (feedbackNote) {
    feedbackNote.classList.toggle('hidden',
      root.querySelector('#learnAnswer').value.trim() === state.submittedAnswer);
  }
  const quizNote = root.querySelector('[data-quiz-stale]');
  if (quizNote && state.gradedAnswers) {
    quizNote.classList.toggle('hidden',
      JSON.stringify(quizAnswers(root)) === state.gradedAnswers);
  }
}

async function runStudyRequest(root, pending, failure, action) {
  const state = studyStates.get(root);
  if (state.pending || !root.isConnected) return;
  const status = root.querySelector('[data-study-status]');
  state.pending = true;
  root.setAttribute('data-workspace-pending-action', '');
  root.querySelectorAll('[data-study-action]').forEach((button) => { button.disabled = true; });
  status.textContent = pending;
  try {
    status.textContent = await action(state) || '';
  } catch (err) {
    if (root.isConnected) status.textContent = `${failure}. ${err?.message || String(err)}`;
  } finally {
    state.pending = false;
    root.removeAttribute('data-workspace-pending-action');
    root.querySelectorAll('[data-study-action]').forEach((button) => { button.disabled = false; });
    if (root.isConnected) syncStudyDraft(root);
  }
}

function showLesson(root, lesson, { scene = false } = {}) {
  const state = studyStates.get(root);
  const lessonEl = root.querySelector('#learnLesson');
  state.releaseNarration?.();
  state.lesson = lesson;
  state.submittedAnswer = '';
  state.gradedAnswers = '';
  const { content, answer } = lessonDisplay(lesson);
  const recipient = state.recipient;
  const scopeLine = state.scopeLabel
    ? `<p class="learn-scope-line">Scoped to ${escapeHtml(state.scopeLabel)} — grounded in that material only.</p>`
    : '';
  lessonEl.innerHTML = scopeLine
    + '<div class="study-markdown" data-lesson-content role="region" aria-label="Lesson text"></div>'
    + (recipient?.model
      ? `<p class="learn-recipient" data-learn-recipient>Generated by ${escapeHtml(recipient.provider || 'unknown provider')} · ${escapeHtml(recipient.model)}</p>`
      : '')
    + (answer ? '<details class="advanced-section"><summary>Show suggested answer</summary><div class="study-markdown" data-suggested-answer></div></details>' : '')
    + `<div class="learn-lesson-actions">
    ${scene
      ? '<button class="btn-secondary btn-sm" id="learnWholeLesson" type="button">Back to full lesson</button>'
      : '<button class="btn-secondary btn-sm" id="learnScenesBtn" type="button">Break into scenes</button>'}
  </div>`;
  renderRichMarkdown(lessonEl.querySelector('[data-lesson-content]'), content);
  if (answer) renderRichMarkdown(lessonEl.querySelector('[data-suggested-answer]'), answer);
  state.releaseNarration = mountLessonNarration(lessonEl, content);
  lessonEl.querySelector('#learnScenesBtn')?.addEventListener('click', () => breakIntoScenes(root));
  lessonEl.querySelector('#learnWholeLesson')?.addEventListener('click', () => openLessonPassage(root, state.fullLesson));
  lessonEl.classList.remove('hidden');
  root.querySelector('#learnClassroom').classList.remove('hidden');
  root.querySelector('#learnAnswerWrap').classList.remove('hidden');
  root.querySelector('#learnAnswer').value = '';
  for (const id of ['learnFeedback', 'learnQuizWrap']) {
    const panel = root.querySelector(`#${id}`);
    panel.replaceChildren();
    panel.classList.add('hidden');
  }
  syncStudyDraft(root);
}

async function startLesson(root, outline) {
  const state = studyStates.get(root);
  const topic = outline ? state.outlineTopic : root.querySelector('#learnTopic').value.trim();
  if (state.pending) return;
  if (!topic) {
    showToast({ type: 'info', title: 'Enter a topic first' });
    markInvalid(root.querySelector('#learnTopic'));
    return;
  }
  if (hasAnswerDraft(root, state)) {
    const approvedDiscard = await showConfirmDialog({
      title: 'Discard your unfinished answers?',
      message: 'Your unfinished answers will be permanently removed and another lesson started.',
      confirmLabel: 'Discard answers',
    });
    if (!approvedDiscard) return;
  }
  const answer = root.querySelector('#learnAnswer');
  const quiz = [...root.querySelectorAll('#learnQuizWrap input')];
  answer.readOnly = true;
  quiz.forEach((input) => { input.disabled = true; });
  try {
    await runStudyRequest(root, 'Teaching…', 'Lesson failed', async () => {
      const body = outline ? { topic, outline } : { topic };
      if (state.scope) body.scope = state.scope;
      const data = await learnPost('lesson', '/learn/lesson', body);
      if (!root.isConnected) return;
      state.topic = data.topic || topic;
      state.submittedTopic = topic;
      state.fullLesson = data.lesson || '';
      // P3-61: the lesson names its scope; keep the chip in sync even
      // when the scope came from an @-mention typed in the topic.
      if (data.scope) {
        state.scope = data.scope;
        state.scopeLabel = `@${data.scope}`;
        renderScopeChip(root);
      }
      // SG-0139 (D-SN-13): the lesson response names its provider
      // recipient; showLesson renders it from state so scene
      // navigation keeps the same attribution.
      state.recipient = data.recipient || null;
      if (outline) state.outlineBaseline = JSON.stringify(outline);
      root.querySelector('#learnScenes').classList.add('hidden');
      root.querySelector('#learnScenes').replaceChildren();
      showLesson(root, state.fullLesson);
      recordLearnerProgress(root, { kind: 'lesson', topic: state.topic,
        position: 0, position_label: 'started' });
      return 'Lesson ready.';
    });
  } finally {
    answer.readOnly = false;
    quiz.forEach((input) => { input.disabled = false; });
  }
}

async function checkAnswer(root) {
  const { topic, lesson } = studyStates.get(root);
  const answer = root.querySelector('#learnAnswer').value.trim();
  if (!lesson) { showToast({ type: 'info', title: 'Start a lesson first' }); return; }
  if (!answer) {
    showToast({ type: 'info', title: 'Write your answer first' });
    markInvalid(root.querySelector('#learnAnswer'));
    return;
  }
  const feedbackEl = root.querySelector('#learnFeedback');
  await runStudyRequest(root, 'Checking your answer…', 'Feedback failed', async (state) => {
    const data = await learnPost('feedback', '/learn/feedback', { topic, lesson, answer });
    if (!root.isConnected) return;
    state.submittedAnswer = answer;
    feedbackEl.innerHTML = '<h4>Tutor</h4><p class="settings-hint hidden" data-feedback-stale>This feedback is for your earlier answer.</p><div class="study-markdown"></div>';
    renderRichMarkdown(feedbackEl.querySelector('.study-markdown'), data.feedback || '');
    feedbackEl.classList.remove('hidden');
    // RI-C: progress only ever said "started" — answering the check
    // question is real progress and the resume line should say so.
    recordLearnerProgress(root, { kind: 'lesson', topic,
      position: 0.5, position_label: 'answered the check question' });
    return 'Tutor feedback ready.';
  });
}

// --- P3-61: multi-agent classroom ------------------------------------------
// Classmates + roundtable, slide decks, PBL milestones, guided scenarios,
// and @-mention knowledge scoping (adapted from THU-MAIC/OpenMAIC, MIT).

async function loadScopes(root) {
  const state = studyStates.get(root);
  if (state.scopes) return state.scopes;
  try {
    const data = await (await apiGet('/learn/scopes')).json();
    state.scopes = Array.isArray(data.scopes) ? data.scopes : [];
  } catch {
    // P42-UI35: failure is not an empty list — do not cache it, so
    // typing @ again retries instead of hiding scopes forever.
    return null;
  }
  return state.scopes;
}

function mentionQuery(input) {
  const before = input.value.slice(0, input.selectionStart || 0);
  const match = /(?:^|\s)@([A-Za-z0-9_-]*)$/.exec(before);
  return match ? match[1] : null;
}

// RS-E: phone Back closes the @ list only (Escape twin), topic draft
// kept, focus back in the topic box; every hide unregisters so no
// dead Back entry remains.
function mentionBackClose(root) {
  const state = studyStates.get(root);
  state.mentionBackClose ??= () => {
    hideMentionList(root);
    root.querySelector('#learnTopic')?.focus();
  };
  return state.mentionBackClose;
}

function showMentionList(root) {
  root.querySelector('#learnMentionList').classList.remove('hidden');
  pushOverlayHistory(mentionBackClose(root));
}

function hideMentionList(root) {
  root.querySelector('#learnMentionList').classList.add('hidden');
  popOverlayHistory(mentionBackClose(root));
}

async function onTopicInput(root) {
  const state = studyStates.get(root);
  const input = root.querySelector('#learnTopic');
  const list = root.querySelector('#learnMentionList');
  const query = mentionQuery(input);
  if (query === null) {
    hideMentionList(root);
    return;
  }
  const scopes = await loadScopes(root);
  if (mentionQuery(input) !== query || !root.isConnected) return;
  if (scopes === null) {
    list.innerHTML = '<p class="settings-hint learn-mention-item">Could not load folders and files just now. Keep typing @ to try again.</p>';
    showMentionList(root);
    return;
  }
  const needle = query.toLowerCase();
  const matches = scopes.filter((item) => item.name.toLowerCase().includes(needle)
    || item.scope.toLowerCase().includes(needle)).slice(0, 8);
  if (!matches.length || !root.isConnected) {
    hideMentionList(root);
    return;
  }
  list.innerHTML = matches.map((item) => `<button type="button" class="learn-mention-item" role="option"
      data-scope="${escapeHtml(item.scope)}" data-label="${escapeHtml(item.label)}">
    <strong>${escapeHtml(item.label)}</strong> ${escapeHtml(item.name)}
    <span class="settings-hint">${escapeHtml(item.kind)}</span></button>`).join('');
  showMentionList(root);
  list.querySelectorAll('[data-scope]').forEach((button) => {
    button.addEventListener('click', () => {
      const before = input.value.slice(0, input.selectionStart || 0);
      const after = input.value.slice(input.selectionStart || 0);
      input.value = before.replace(/(?:^|\s)@[A-Za-z0-9_-]*$/,
        (m) => `${m.startsWith(' ') ? ' ' : ''}${button.dataset.label} `) + after;
      state.scope = button.dataset.scope;
      state.scopeLabel = button.dataset.label;
      renderScopeChip(root);
      hideMentionList(root);
      input.focus();
    });
  });
}

function renderScopeChip(root) {
  const state = studyStates.get(root);
  const chip = root.querySelector('#learnScopeChip');
  if (!state.scope) {
    chip.classList.add('hidden');
    chip.replaceChildren();
    return;
  }
  chip.classList.remove('hidden');
  chip.innerHTML = `Scoped to <strong>${escapeHtml(state.scopeLabel || `@${state.scope}`)}</strong>
    <button class="icon-btn" type="button" data-clear-scope aria-label="Clear scope"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>`;
  chip.querySelector('[data-clear-scope]').addEventListener('click', () => {
    state.scope = '';
    state.scopeLabel = '';
    const input = root.querySelector('#learnTopic');
    input.value = input.value.replace(/@[A-Za-z0-9_-]+:[A-Za-z0-9_-]+/g, '').replace(/\s{2,}/g, ' ').trim();
    renderScopeChip(root);
  });
}

async function runRoundtable(root) {
  const state = studyStates.get(root);
  if (!state.topic) {
    showToast({ type: 'info', title: 'Start a lesson first' });
    return;
  }
  const wrap = root.querySelector('#learnRoundtable');
  await runStudyRequest(root, 'Starting the roundtable…', 'Roundtable failed', async () => {
    const data = await learnPost('roundtable', '/learn/roundtable', { topic: state.topic, rounds: 1 });
    if (!root.isConnected) return;
    wrap.classList.remove('hidden');
    wrap.innerHTML = `
      <h4>Roundtable on ${escapeHtml(data.topic)}</h4>
      <p class="settings-hint">${escapeHtml(data.question)}</p>
      <div class="learn-roundtable-turns">
        ${data.turns.map((turn) => `
          <div class="learn-roundtable-turn">
            <strong>${escapeHtml(turn.name)}</strong>
            <div class="study-markdown" data-turn></div>
          </div>`).join('')}
      </div>
      <div class="learn-roundtable-summary"><strong>Teacher summary.</strong> <span data-summary></span></div>`;
    wrap.querySelectorAll('[data-turn]').forEach((el, i) => {
      renderRichMarkdown(el, data.turns[i].text || '');
    });
    renderRichMarkdown(wrap.querySelector('[data-summary]'), data.summary || '');
    wrap.scrollIntoView({ block: 'nearest' });
    return 'Roundtable ready.';
  });
}

async function generateSlides(root) {
  const state = studyStates.get(root);
  if (!state.lesson) {
    showToast({ type: 'info', title: 'Start a lesson first' });
    return;
  }
  const wrap = root.querySelector('#learnSlides');
  await runStudyRequest(root, 'Building slides…', 'Slides failed', async () => {
    const data = await learnPost('slides', '/learn/slides', { topic: state.topic, lesson: state.lesson });
    if (!root.isConnected) return;
    if (!Array.isArray(data.slides) || !data.slides.length) return 'No slides were generated.';
    state.deck = data;
    state.deckIndex = 0;
    wrap.classList.remove('hidden');
    renderDeckSlide(root);
    wrap.focus();
    return 'Slides ready.';
  });
}

function renderDeckSlide(root) {
  const state = studyStates.get(root);
  const wrap = root.querySelector('#learnSlides');
  const deck = state.deck;
  if (!deck) return;
  const index = Math.min(Math.max(state.deckIndex, 0), deck.slides.length - 1);
  state.deckIndex = index;
  const slide = deck.slides[index];
  wrap.innerHTML = `
    <h4>${escapeHtml(deck.title)}</h4>
    <p class="settings-hint">Slide ${index + 1} of ${deck.slides.length} — use ← → keys or the buttons</p>
    <div class="learn-deck-slide">
      <h5>${escapeHtml(slide.heading)}</h5>
      <div class="study-markdown" data-slide-bullets></div>
      ${slide.figure_note ? `<p class="settings-hint">Figure: ${escapeHtml(slide.figure_note)}</p>` : ''}
    </div>
    <div class="learn-deck-nav">
      <button class="btn-secondary btn-sm" type="button" data-deck-prev ${index === 0 ? 'disabled' : ''}>← Previous</button>
      <button class="btn-secondary btn-sm" type="button" data-deck-next ${index === deck.slides.length - 1 ? 'disabled' : ''}>Next →</button>
    </div>`;
  renderRichMarkdown(
    wrap.querySelector('[data-slide-bullets]'),
    slide.bullets.map((bullet) => `- ${bullet}`).join('\n'),
  );
  wrap.querySelector('[data-deck-prev]').addEventListener('click', () => showDeckSlide(root, -1));
  wrap.querySelector('[data-deck-next]').addEventListener('click', () => showDeckSlide(root, 1));
}

function showDeckSlide(root, delta) {
  const state = studyStates.get(root);
  if (!state.deck) return;
  state.deckIndex += delta;
  renderDeckSlide(root);
}

async function startPbl(root) {
  const state = studyStates.get(root);
  if (!state.topic) {
    showToast({ type: 'info', title: 'Start a lesson first' });
    return;
  }
  if (state.pending) return;
  if (pblDraftWords(root)) {
    const approvedDiscard = await showConfirmDialog({
      title: 'Discard your typed milestone words?',
      message: 'Your typed milestone words will be permanently removed and a new project designed.',
      confirmLabel: 'Discard words',
    });
    if (!approvedDiscard) return;
    state.pblDrafts = {};
  }
  const wrap = root.querySelector('#learnPbl');
  await runStudyRequest(root, 'Designing your project…', 'Project failed', async () => {
    const data = await learnPost('pbl', '/learn/pbl', { topic: state.topic });
    if (!root.isConnected) return;
    state.pbl = data;
    state.pblDrafts = {};
    wrap.classList.remove('hidden');
    renderPbl(root, { keepDrafts: false });
    wrap.scrollIntoView({ block: 'nearest' });
    return 'Project ready.';
  });
}

function renderPbl(root, { keepDrafts = true } = {}) {
  const state = studyStates.get(root);
  const wrap = root.querySelector('#learnPbl');
  const session = state.pbl;
  if (!session) return;
  // P42-UI35: typed words in any milestone survive a re-render
  // (submit/review of another milestone must not wipe them).
  if (keepDrafts) wrap.querySelectorAll('[data-ms]').forEach((row) => {
    const text = row.querySelector('[data-submission]')?.value;
    if (text !== undefined) state.pblDrafts[row.dataset.ms] = text;
  });
  wrap.innerHTML = `
    <h4>Project: ${escapeHtml(session.topic)}</h4>
    <p>${escapeHtml(session.goal)}</p>
    <p class="settings-hint">Deliverables: ${session.deliverables.map((d) => escapeHtml(d)).join(' · ')}</p>
    <div class="learn-pbl-list">
      ${session.milestones.map((ms) => `
        <div class="learn-pbl-ms" data-ms="${escapeHtml(ms.id)}">
          <div class="learn-pbl-ms-head">
            <strong>${escapeHtml(ms.title)}</strong>
            <span class="learn-pbl-status" data-status="${escapeHtml(ms.status)}">${escapeHtml(ms.status)}</span>
          </div>
          <p class="settings-hint">Check: ${escapeHtml(ms.check)}</p>
          ${ms.tutor_note ? `<p class="learn-pbl-note">Tutor: ${escapeHtml(ms.tutor_note)}</p>` : ''}
          ${ms.submission ? `<p class="settings-hint">Your submission: ${escapeHtml(ms.submission)}</p>` : ''}
          ${ms.status === 'todo' || ms.status === 'needs-work' ? `
            <textarea rows="2" maxlength="5000" data-submission aria-label="Submission for ${escapeHtml(ms.title)}"
              placeholder="Write what you did for this milestone…">${escapeHtml(state.pblDrafts[ms.id] ?? ms.submission ?? '')}</textarea>
            <button class="btn-secondary btn-sm" type="button" data-submit data-study-action>Submit milestone</button>` : ''}
          ${ms.status === 'submitted' ? `
            <button class="btn-secondary btn-sm" type="button" data-review data-study-action>Ask the tutor to review</button>` : ''}
        </div>`).join('')}
    </div>`;
  wrap.querySelectorAll('[data-ms]').forEach((row) => {
    const milestoneId = row.dataset.ms;
    row.querySelector('[data-submit]')?.addEventListener('click', async () => {
      const text = row.querySelector('[data-submission]').value.trim();
      if (!text) {
        showToast({ type: 'info', title: 'Write your submission first' });
        markInvalid(row.querySelector('[data-submission]'));
        return;
      }
      await runStudyRequest(root, 'Submitting milestone…', 'Submit failed', async () => {
        const data = await learnPost(`pbl-submit-${state.pbl.id}-${milestoneId}`, `/learn/pbl/${state.pbl.id}/milestones/${milestoneId}/submit`, { text });
        if (!root.isConnected) return;
        const newer = row.querySelector('[data-submission]')?.value.trim();
        state.pbl = data;
        renderPbl(root);
        return newer && newer !== text
          ? 'Milestone submitted. Your newer milestone words are kept in the box, unsaved.'
          : 'Milestone submitted.';
      });
    });
    row.querySelector('[data-review]')?.addEventListener('click', async () => {
      await runStudyRequest(root, 'Tutor is reviewing…', 'Review failed', async () => {
        const data = await learnPost(`pbl-review-${state.pbl.id}-${milestoneId}`, `/learn/pbl/${state.pbl.id}/milestones/${milestoneId}/review`, {});
        if (!root.isConnected) return;
        state.pbl = data;
        renderPbl(root);
        return 'Tutor review ready.';
      });
    });
  });
}

async function startScenario(root) {
  const state = studyStates.get(root);
  if (!state.topic) {
    showToast({ type: 'info', title: 'Start a lesson first' });
    return;
  }
  const wrap = root.querySelector('#learnScenario');
  await runStudyRequest(root, 'Building your scenario…', 'Scenario failed', async () => {
    const data = await learnPost('scenario', '/learn/scenario', { topic: state.topic });
    if (!root.isConnected) return;
    state.scenario = data;
    state.scenarioState = {};
    wrap.classList.remove('hidden');
    renderScenarioStep(root, data.steps.find((step) => step.id === data.start));
    wrap.scrollIntoView({ block: 'nearest' });
    return 'Scenario ready.';
  });
}

function renderScenarioStep(root, step) {
  const state = studyStates.get(root);
  const wrap = root.querySelector('#learnScenario');
  const scenario = state.scenario;
  if (!scenario || !step) return;
  wrap.innerHTML = `
    <h4>${escapeHtml(scenario.title)}</h4>
    <p class="settings-hint">${escapeHtml(scenario.intro)}</p>
    <div class="learn-scenario-step">
      <p>${escapeHtml(step.text)}</p>
      ${step.outcome ? `<p class="learn-scenario-outcome"><strong>Outcome:</strong> ${escapeHtml(step.outcome)}</p>` : ''}
      ${step.choices?.length ? `<div class="learn-scenario-choices">
        ${step.choices.map((choice) => `
          <button class="btn-secondary btn-sm" type="button" data-choice="${escapeHtml(choice.label)}" data-study-action>
            ${escapeHtml(choice.label)}</button>`).join('')}
      </div>` : ''}
    </div>`;
  wrap.querySelectorAll('[data-choice]').forEach((button) => {
    button.addEventListener('click', async () => {
      await runStudyRequest(root, 'Choosing…', 'Choice failed', async () => {
        const data = await (await apiPost('/learn/scenario/advance', {
          scenario, state: state.scenarioState, step_id: step.id, choice: button.dataset.choice,
        })).json();
        if (!root.isConnected) return;
        state.scenarioState = data.state || {};
        renderScenarioStep(root, data.step);
        return data.outcome ? 'Scenario complete.' : '';
      });
    });
  });
}

/** Phase 7: Generate an editable outline from the backend. */
async function generateOutline(root) {
  const state = studyStates.get(root);
  const topic = root.querySelector('#learnTopic').value.trim();
  if (!topic) {
    showToast({ type: 'info', title: 'Enter a topic first' });
    markInvalid(root.querySelector('#learnTopic'));
    return;
  }
  const wrap = root.querySelector('#learnOutlineWrap');
  const previous = JSON.stringify(outlineSections(root));
  if (state.pending) return;
  if (previous !== state.outlineBaseline) {
    const approvedReplace = await showConfirmDialog({
      title: 'Replace your edited outline?',
      message: 'Your edited outline will be permanently removed.',
      confirmLabel: 'Replace',
      danger: false,
    });
    if (!approvedReplace) return;
  }
  await runStudyRequest(root, 'Generating outline…', 'Outline failed', async () => {
    const data = await learnPost('outline', '/learn/outline', { topic });
    if (!root.isConnected) return;
    if (JSON.stringify(outlineSections(root)) !== previous) return 'Your newer outline edits were kept.';
    if (!Array.isArray(data.outline) || !data.outline.length) return 'No outline was generated.';
    const outline = data.outline.slice(0, 12);
    wrap.classList.remove('hidden');
    wrap.innerHTML = `
      <h4>Outline for ${escapeHtml(topic)}</h4>
      ${data.outline.length > 12 ? `<p class="settings-hint">The model suggested ${data.outline.length} sections; an outline can have up to 12, so Sangam kept the first 12. Edit or remove sections before using it.</p>` : ''}
      <div class="learn-outline-list">
        ${outline.map((section) => outlineRow(section)).join('')}
      </div>
      <div class="learn-outline-actions">
        <button class="btn-secondary btn-sm" id="learnOutlineAdd" type="button">+ Add section</button>
        <button class="btn-primary btn-sm" id="learnOutlineUse" type="button" data-study-action>Use this outline</button>
      </div>`;
    const list = wrap.querySelector('.learn-outline-list');
    list.addEventListener('click', (event) => {
      const button = event.target.closest('[data-del]');
      if (!button) return;
      button.closest('.learn-outline-sec').remove();
      syncStudyDraft(root);
      wrap.querySelector('#learnOutlineAdd').focus();
    });
    wrap.querySelector('#learnOutlineAdd').addEventListener('click', () => {
      if (list.children.length >= 12) {
        showToast({ type: 'info', title: 'An outline can have up to 12 sections' });
        return;
      }
      list.insertAdjacentHTML('beforeend', outlineRow());
      syncStudyDraft(root);
      list.lastElementChild.querySelector('[data-title]').focus();
    });
    wrap.querySelector('#learnOutlineUse').addEventListener('click', () => {
      const sections = outlineSections(root);
      const rows = [...wrap.querySelectorAll('.learn-outline-sec')];
      let badField = null;
      sections.forEach((section, i) => {
        if (badField || !rows[i]) return;
        if (!section.title) badField = rows[i].querySelector('[data-title]');
        else if (section.points.length > 6 || section.points.some((point) => point.length > 250)) {
          badField = rows[i].querySelector('[data-points]');
        } else if (!Number.isInteger(section.duration_min)
          || section.duration_min < 1 || section.duration_min > 60) {
          badField = rows[i].querySelector('[data-duration]');
        }
      });
      if (!sections.length || sections.some((section) => !section.title)) {
        showToast({ type: 'info', title: 'Add at least one section and give each section a title' });
        if (badField) markInvalid(badField);
      } else if (badField) {
        showToast({ type: 'info', title: 'Use 1–60 minutes and up to 6 points of 250 characters per section' });
        markInvalid(badField);
      } else {
        startLesson(root, sections);
      }
    });
    state.submittedTopic = topic;
    state.outlineTopic = topic;
    state.outlineBaseline = JSON.stringify(outlineSections(root));
    return 'Outline ready.';
  });
}

function outlineRow(section = {}) {
  const title = String(section?.title || '').slice(0, 160);
  const points = Array.isArray(section?.points) ? section.points.slice(0, 6).map((point) => String(point).slice(0, 250)) : [];
  const minutes = Math.min(60, Math.max(1, Math.round(Number(section?.duration_min) || 5)));
  return `<div class="learn-outline-sec">
    <input class="provider-key-input" data-title maxlength="160" value="${escapeHtml(title)}" aria-label="Section title">
    <textarea rows="3" data-points aria-label="Key points">${escapeHtml(points.join('\n'))}</textarea>
    <div class="learn-outline-meta">
      <label>Minutes <input type="number" data-duration value="${minutes}" min="1" max="60" class="learn-duration-input"></label>
      <button class="icon-btn" type="button" data-del aria-label="Remove section"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
    </div>
  </div>`;
}

/** Phase 7: Generate a quiz and grade answers. */
async function generateQuiz(root) {
  const state = studyStates.get(root);
  const { topic, lesson } = state;
  if (!lesson) {
    showToast({ type: 'info', title: 'Start a lesson first' });
    return;
  }
  const previousAnswers = quizAnswers(root);
  if (state.pending) return;
  if (previousAnswers.some(Boolean) && JSON.stringify(previousAnswers) !== state.gradedAnswers) {
    const approvedDiscard = await showConfirmDialog({
      title: 'Discard your unfinished quiz?',
      message: 'Your unfinished quiz will be permanently removed and another generated.',
      confirmLabel: 'Discard quiz',
    });
    if (!approvedDiscard) return;
  }
  const wrap = root.querySelector('#learnQuizWrap');
  await runStudyRequest(root, 'Generating quiz…', 'Quiz failed', async () => {
    const data = await learnPost('quiz', '/learn/quiz', { topic, lesson, num_questions: 5 });
    if (!root.isConnected) return;
    if (JSON.stringify(quizAnswers(root)) !== JSON.stringify(previousAnswers)) return 'Your newer quiz answers were kept.';
    const questions = data.questions || [];
    if (!questions.length) return 'No questions generated.';
    state.gradedAnswers = '';
    wrap.classList.remove('hidden');
    wrap.innerHTML = `
      <h4>Quiz on ${escapeHtml(topic)}</h4>
      <form>
      <div class="learn-quiz-list">
        ${questions.map((q, i) => `
          <fieldset class="learn-quiz-q">
            <legend>${escapeHtml(q.question)}</legend>
            <div class="learn-quiz-opts">
              ${(q.options || []).map((opt) => `
                <label><input type="radio" name="q${i}" value="${escapeHtml(opt)}"> ${escapeHtml(opt)}</label>
              `).join('')}
            </div>
          </fieldset>`).join('')}
      </div>
      <button class="btn-primary" id="learnQuizSubmit" type="submit" data-study-action>Submit answers</button>
      </form>
      <div id="learnQuizResult" class="hidden"></div>`;
    wrap.querySelector('form').addEventListener('submit', async (event) => {
      event.preventDefault();
      if (state.pending) return;
      const answers = quizAnswers(root);
      if (answers.some((a) => !a)) {
        showToast({ type: 'info', title: 'Answer all questions first' });
        return;
      }
      await runStudyRequest(root, 'Grading quiz…', 'Grading failed', async () => {
        const result = await (await apiPost('/learn/grade', { topic, questions, answers })).json();
        if (!root.isConnected) return;
        state.gradedAnswers = JSON.stringify(answers);
        const resEl = wrap.querySelector('#learnQuizResult');
        resEl.classList.remove('hidden');
        resEl.innerHTML = `
          <h4>Score: ${result.score}/${result.total} (${result.percentage}%)</h4>
          <p class="settings-hint ${JSON.stringify(quizAnswers(root)) === state.gradedAnswers ? 'hidden' : ''}" data-quiz-stale>This score is for your earlier answers.</p>
          ${result.results.map((r, i) => `
            <div class="learn-quiz-r ${r.correct ? 'correct' : 'wrong'}">
              <p><strong>Q${i + 1}.</strong> ${escapeHtml(r.question)}</p>
              <p>Your answer: ${escapeHtml(r.your_answer)} — <strong>${r.correct ? 'correct ✓' : 'not correct ✗'}</strong></p>
              ${!r.correct ? `<p>Correct: ${escapeHtml(r.correct_answer)}</p>` : ''}
              ${r.explanation ? `<p class="settings-hint">${escapeHtml(r.explanation)}</p>` : ''}
            </div>`).join('')}`;
        // RI-C: a graded quiz finishes the lesson — before this,
        // progress stayed "0 of 1 finished · resume: … (started)"
        // forever, however much the learner actually did.
        recordLearnerProgress(root, { kind: 'lesson', topic,
          position: 1, position_label: `quiz ${result.score}/${result.total}`,
          completed: true,
          score: result.total ? result.score / result.total : null });
        return 'Quiz graded.';
      });
    });
    return 'Quiz ready.';
  });
}

function breakIntoScenes(root) {
  const wrap = root.querySelector('#learnScenes');
  const scenes = splitLessonScenes(studyStates.get(root).fullLesson);
  if (!scenes.length) {
    showToast({ type: 'info', title: 'No scenes found', message: 'The lesson has no clear sections to split.' });
    return;
  }
  wrap.innerHTML = `<h4 class="learn-scenes-title">${scenes.length} scenes</h4>
    <div class="learn-scene-grid">` + scenes.map((scene, index) => {
      const passage = lessonDisplay(scene.markdown).content
        .replace(/^ {0,3}#{1,6}[ \t]+[^\n]*(?:\r?\n|$)/, '')
        .replace(/\s+/g, ' ').trim();
      const excerpt = passage.length > 180 ? passage.slice(0, 180).trimEnd() + '\u2026' : passage;
      return `<div class="learn-scene-card">
        <div class="learn-scene-title">${escapeHtml(scene.title)}</div>
        <div class="learn-scene-excerpt">${escapeHtml(excerpt)}</div>
        <button class="btn-secondary btn-sm" type="button" data-teach="${index}" aria-label="Open scene: ${escapeHtml(scene.title)}">
          Open scene
        </button>
      </div>`;
    }).join('') + '</div>';
  wrap.classList.remove('hidden');
  wrap.querySelectorAll('[data-teach]').forEach((button) => {
    button.addEventListener('click', () => {
      const scene = scenes[Number(button.dataset.teach)];
      openLessonPassage(root, scene.markdown, { scene: true });
    });
  });
  wrap.scrollIntoView({ block: 'nearest' });
}

async function openLessonPassage(root, markdown, { scene = false } = {}) {
  const state = studyStates.get(root);
  if (state.pending) return;
  if (hasAnswerDraft(root, state)) {
    const approvedDiscard = await showConfirmDialog({
      title: 'Discard your unfinished answers?',
      message: 'Your unfinished answers will be permanently removed and another lesson started.',
      confirmLabel: 'Discard answers',
    });
    if (!approvedDiscard) return;
  }
  showLesson(root, markdown, { scene });
  const passage = root.querySelector('[data-lesson-content]');
  passage.tabIndex = -1;
  passage.scrollIntoView({ block: 'start' });
  passage.focus({ preventScroll: true });
}

// --- Skill importer ----------------------------------------------------------
// No /api/skills/import or POST /api/skills endpoint exists (frontend-only
// task), so imported skills are validated + previewed, then saved as local
// drafts until a backend install endpoint lands.

const SKILL_DRAFTS_KEY = 'sangam:skill-drafts';

export function getSkillDrafts() {
  try {
    const drafts = JSON.parse(localStorage.getItem(SKILL_DRAFTS_KEY) || '[]');
    return Array.isArray(drafts) ? drafts.filter((draft) => typeof draft?.name === 'string'
      && typeof draft?.content === 'string') : [];
  }
  catch { return []; }
}

function saveSkillDraft(draft) {
  const drafts = getSkillDrafts().filter((d) => d.name !== draft.name);
  drafts.unshift({ ...draft, savedAt: new Date().toISOString() });
  localStorage.setItem(SKILL_DRAFTS_KEY, JSON.stringify(drafts.slice(0, 50)));
}

function parseSkillName(content) {
  const fm = (content || '').match(/^---\s*\n([\s\S]*?)\n---/);
  if (fm) {
    const nameLine = fm[1].split('\n').find((l) => /^\s*name\s*:/i.test(l));
    if (nameLine) return nameLine.split(':').slice(1).join(':').trim().replace(/^['"]|['"]$/g, '');
  }
  const h1 = (content || '').match(/^#\s+(.+)$/m);
  if (h1) return h1[1].trim();
  return '';
}

export function openSkillImporter(hostEl) {
  const host = hostEl || document.body;
  const existing = host.querySelector(':scope > #skillImportModal');
  if (existing) {
    existing.querySelector('#skillContent').focus();
    return;
  }
  const modal = document.createElement('div');
  modal.id = 'skillImportModal';
  modal.className = 'modal-overlay';
  modal.innerHTML = `
    <div class="modal skill-import-modal" role="dialog" aria-label="Import skill" aria-modal="true">
      <div class="modal-header">
        <h3><i class="fa-solid fa-file-import" aria-hidden="true"></i> Import skill</h3>
        <button class="icon-btn" data-close aria-label="Close"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>
      </div>
      <div class="modal-body">
        <label class="settings-label" for="skillUrl">From URL <span class="settings-hint">(best effort — some sites block cross-origin fetch)</span></label>
        <div class="skill-import-urlrow">
          <input id="skillUrl" type="url" class="provider-key-input" placeholder="https://…/SKILL.md" aria-label="Skill URL">
          <button class="btn-secondary" id="skillFetch" type="button">Fetch</button>
        </div>
        <label class="settings-label" for="skillFile">Or pick a file</label>
        <input type="file" id="skillFile" accept=".md,.markdown,text/markdown" class="skill-file-input" aria-label="Skill file">
        <label class="settings-label" for="skillFolder">Or pick a skill folder <span class="settings-hint">(looks for SKILL.md inside)</span></label>
        <input type="file" id="skillFolder" webkitdirectory directory class="skill-file-input" aria-label="Skill folder">
        <label class="settings-label" for="skillContent">Or paste SKILL.md content</label>
        <textarea id="skillContent" rows="10" class="provider-key-input skill-textarea" aria-label="Skill content"
          placeholder="# my-skill&#10;&#10;Instructions for the agent…"></textarea>
        <div class="skill-preview hidden" id="skillPreview"></div>
        <div class="skill-risk hidden" id="skillRisk"></div>
        <div class="skill-version hidden" id="skillVersion"></div>
        <p class="settings-hint">Saved drafts appear under Imported drafts in Library → Skills.</p>
        <p class="settings-hint" data-import-status role="status"></p>
      </div>
      <div class="modal-footer">
        <button class="btn-secondary" data-close type="button">Cancel</button>
        <span class="settings-hint" id="skillSaveHint" style="margin-right:auto">Add at least 20 characters of skill text to save a draft.</span>
        <button class="btn-primary" id="skillInstall" type="button" disabled aria-describedby="skillSaveHint">Save draft</button>
      </div>
    </div>`;
  host.appendChild(modal);
  // Open on the first field, not the Close cross (trap's first control).
  const releaseTrap = trapFocus(modal, { focusOnOpen: false });
  const contentEl = modal.querySelector('#skillContent');
  const previewEl = modal.querySelector('#skillPreview');
  const installBtn = modal.querySelector('#skillInstall');
  const urlInput = modal.querySelector('#skillUrl');
  const fetchButton = modal.querySelector('#skillFetch');
  const status = modal.querySelector('[data-import-status]');
  const saveHint = modal.querySelector('#skillSaveHint');
  urlInput.focus();
  let pending;
  let edits = 0;
  const syncDraft = () => setWorkspaceDraftStatus(modal,
    Boolean(contentEl.value.trim() || urlInput.value.trim() || pending));
  const close = async (saved = false) => {
    if (!saved && modal.dataset.workspaceDraft === 'true') {
      const approvedDiscard = await showConfirmDialog({
        title: 'Discard this skill draft?',
        message: 'Your skill draft will be permanently removed.',
        confirmLabel: 'Discard draft',
      });
      if (!approvedDiscard) return;
    }
    pending?.abort();
    releaseTrap();
    modal.remove();
    popOverlayHistory(backClose);
  };
  const backClose = () => {
    void close().then(() => {
      if (modal.isConnected) pushOverlayHistory(backClose);
    });
  };
  pushOverlayHistory(backClose);
  modal.querySelectorAll('[data-close]').forEach((button) => button.addEventListener('click', () => close()));
  modal.addEventListener('click', (event) => { if (event.target === modal) close(); });
  modal.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    event.preventDefault();
    event.stopPropagation();
    close();
  });

  const refreshPreview = () => {
    const content = contentEl.value.trim();
    if (content.length < 20) {
      previewEl.classList.add('hidden');
      installBtn.disabled = true;
      saveHint.textContent = 'Add at least 20 characters of skill text to save a draft.';
      return;
    }
    saveHint.textContent = '';
    const name = parseSkillName(content) || '(unnamed skill)';
    const lines = content.split('\n').length;
    previewEl.innerHTML = `<i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i>
      <strong>${escapeHtml(name)}</strong>
      <span class="settings-hint">${lines} lines · ${content.length} chars</span>`;
    previewEl.classList.remove('hidden');
    installBtn.disabled = false;
  };
  // Risk scan: check for dangerous patterns
  const scanRisks = (content) => {
    const risks = [];
    const patterns = [
      [/rm\s+-rf\s+\//i, 'Deletes files recursively from root'],
      [/curl.*\|\s*bash/i, 'Downloads and executes remote script'],
      [/wget.*\|\s*sh/i, 'Downloads and executes remote script'],
      [/eval\s*\(/i, 'Uses eval() — arbitrary code execution'],
      [/exec\s*\(/i, 'Uses exec() — arbitrary code execution'],
      [/\bpassword\b.*[:=]/i, 'May contain hardcoded password'],
      [/\bapi[_-]?key\b.*[:=]\s*['"][^'"]+['"]/i, 'May contain hardcoded API key'],
    ];
    for (const [pattern, desc] of patterns) {
      if (pattern.test(content)) risks.push(desc);
    }
    return risks;
  };

  // Version pin: extract from frontmatter
  const parseVersion = (content) => {
    const fm = (content || '').match(/^---\s*\n([\s\S]*?)\n---/);
    if (fm) {
      const verLine = fm[1].split('\n').find((l) => /^\s*version\s*:/i.test(l));
      if (verLine) return verLine.split(':').slice(1).join(':').trim().replace(/^['"]|['"]$/g, '');
    }
    return null;
  };

  const updatePreview = () => {
    refreshPreview();
    const content = contentEl.value.trim();
    const riskEl = modal.querySelector('#skillRisk');
    const risks = content.length >= 20 ? scanRisks(content) : [];
    if (risks.length) {
      riskEl.innerHTML = `<i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i>
        <strong>Security risks detected:</strong>
        <ul>${risks.map((r) => `<li>${escapeHtml(r)}</li>`).join('')}</ul>`;
      riskEl.classList.remove('hidden');
    } else {
      riskEl.classList.add('hidden');
    }

    const verEl = modal.querySelector('#skillVersion');
    const version = content.length >= 20 ? parseVersion(content) : null;
    if (version) {
      verEl.innerHTML = `<i class="fa-solid fa-tag" aria-hidden="true"></i> Version <strong>${escapeHtml(version)}</strong> detected — will be pinned.`;
      verEl.classList.remove('hidden');
    } else {
      verEl.classList.add('hidden');
    }
  };
  contentEl.addEventListener('input', () => {
    ++edits;
    updatePreview();
    syncDraft();
  });
  urlInput.addEventListener('input', () => { urlInput.removeAttribute('aria-invalid'); syncDraft(); });

  async function loadContent(read, loadedMessage, stillSelected = () => true) {
    pending?.abort();
    const request = new AbortController();
    pending = request;
    const startEdits = edits;
    const isCurrent = () => modal.isConnected && pending === request;
    fetchButton.disabled = true;
    status.textContent = 'Reading skill…';
    syncDraft();
    try {
      const text = await read(request.signal);
      if (!isCurrent()) return;
      if (edits !== startEdits || !stillSelected()) {
        status.textContent = 'Your newer input was kept.';
        return;
      }
      contentEl.value = text;
      updatePreview();
      status.textContent = loadedMessage;
    } catch (err) {
      if (isCurrent()) status.textContent = `Could not read skill. ${err?.message || String(err)}`;
    } finally {
      if (isCurrent()) {
        pending = null;
        fetchButton.disabled = false;
        syncDraft();
      }
    }
  }

  fetchButton.addEventListener('click', () => {
    const value = urlInput.value.trim();
    if (fetchButton.disabled) return;
    if (!value) {
      status.textContent = 'Paste a skill address first.';
      urlInput.setAttribute('aria-invalid', 'true');
      urlInput.focus();
      return;
    }
    let url;
    try {
      url = new URL(value, window.location.href);
      if (!['http:', 'https:'].includes(url.protocol)) throw new Error();
    } catch {
      status.textContent = 'Enter an HTTP or HTTPS address.';
      urlInput.setAttribute('aria-invalid', 'true');
      urlInput.focus();
      return;
    }
    loadContent(async (signal) => {
      const response = await fetch(url, { signal });
      if (!response.ok) throw new Error(plainApiMessage(response.status));
      return response.text();
    }, 'Skill loaded from URL.', () => urlInput.value.trim() === value);
  });
  modal.querySelector('#skillFile').addEventListener('change', (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (file) loadContent(() => file.text(), `Loaded ${file.name}.`);
  });
  modal.querySelector('#skillFolder').addEventListener('change', (event) => {
    const file = [...(event.target.files || [])].find((item) => item.name.toLowerCase() === 'skill.md');
    event.target.value = '';
    if (file) loadContent(() => file.text(), `Loaded ${file.name}.`);
    else status.textContent = 'The selected folder does not contain a SKILL.md file.';
  });

  installBtn.addEventListener('click', () => {
    const content = contentEl.value.trim();
    if (content.length < 20) return;
    const name = parseSkillName(content) || `skill-${Date.now().toString(36)}`;
    const version = parseVersion(content);
    const risks = scanRisks(content);
    try {
      saveSkillDraft({ name, content, version, risks, pinnedAt: new Date().toISOString() });
      showToast({ type: 'success', title: 'Skill draft saved', message: name });
      close(true);
    } catch {
      status.textContent = 'Could not save the draft in this browser. Your text is still here.';
    }
  });
}
