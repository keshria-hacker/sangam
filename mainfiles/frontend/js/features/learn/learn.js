/**
 * Learning mode UI — interactive classroom (the classroom pattern).
 *
 * Flow: topic -> teacher lesson -> learner answers the check question ->
 * tutor gives Socratic feedback -> repeat. Shown only when the backend
 * `learning` feature flag is on.
 */

import { apiPost } from '../../shared/http.js';
import { getFeatures } from '../../shared/features.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { renderRichMarkdown } from '../../shared/markdown.js';
import { trapFocus } from '../../shared/focus_trap.js';
import { mountLessonNarration } from './lesson_narration.js';
import { lessonDisplay, splitLessonScenes } from './lesson_text.js';
console.log('[Module] learn.js loaded');

const studyStates = new WeakMap();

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
        <input id="learnTopic" class="provider-key-input" maxlength="500" placeholder="What do you want to learn?" aria-label="Topic">
        <button class="btn-primary" id="learnStart" type="button" data-study-action>Start lesson</button>
        <button class="btn-secondary" id="learnOutline" type="button" data-study-action title="Generate editable outline">
          <i class="fa-solid fa-list"></i> Outline
        </button>
        <button class="btn-secondary" id="learnImportSkill" type="button" title="Import a SKILL.md">
          <i class="fa-solid fa-file-import"></i> Import skill
        </button>
      </div>
      <p class="settings-hint" data-study-status role="status"></p>
      <div class="learn-outline hidden" id="learnOutlineWrap"></div>
      <div class="learn-lesson hidden" id="learnLesson"></div>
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
  });
  root.addEventListener('input', () => syncStudyDraft(root));
  root.querySelector('#learnStart').addEventListener('click', () => startLesson(root));
  root.querySelector('#learnTopic').addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.isComposing) {
      event.preventDefault();
      startLesson(root);
    }
  });
  root.querySelector('#learnCheck').addEventListener('click', () => checkAnswer(root));
  root.querySelector('#learnOutline').addEventListener('click', () => generateOutline(root));
  root.querySelector('#learnQuiz').addEventListener('click', () => generateQuiz(root));
  root.querySelector('#learnImportSkill').addEventListener('click', () => openSkillImporter(bodyEl));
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

function syncStudyDraft(root) {
  const state = studyStates.get(root);
  const topic = root.querySelector('#learnTopic').value.trim();
  setWorkspaceDraftStatus(root, (Boolean(topic) && topic !== state.submittedTopic)
    || hasAnswerDraft(root, state)
    || JSON.stringify(outlineSections(root)) !== state.outlineBaseline);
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
  lessonEl.innerHTML = '<div class="study-markdown" data-lesson-content role="region" aria-label="Lesson text"></div>'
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
  if (state.pending || !topic) return;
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
      const data = await (await apiPost('/learn/lesson', outline ? { topic, outline } : { topic })).json();
      if (!root.isConnected) return;
      state.topic = data.topic || topic;
      state.submittedTopic = topic;
      state.fullLesson = data.lesson || '';
      // SG-0139 (D-SN-13): the lesson response names its provider
      // recipient; showLesson renders it from state so scene
      // navigation keeps the same attribution.
      state.recipient = data.recipient || null;
      if (outline) state.outlineBaseline = JSON.stringify(outline);
      root.querySelector('#learnScenes').classList.add('hidden');
      root.querySelector('#learnScenes').replaceChildren();
      showLesson(root, state.fullLesson);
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
  if (!answer || !lesson) return;
  const feedbackEl = root.querySelector('#learnFeedback');
  await runStudyRequest(root, 'Checking your answer…', 'Feedback failed', async (state) => {
    const data = await (await apiPost('/learn/feedback', { topic, lesson, answer })).json();
    if (!root.isConnected) return;
    state.submittedAnswer = answer;
    feedbackEl.innerHTML = '<h4>Tutor</h4><div class="study-markdown"></div>';
    renderRichMarkdown(feedbackEl.querySelector('.study-markdown'), data.feedback || '');
    feedbackEl.classList.remove('hidden');
    return 'Tutor feedback ready.';
  });
}

/** Phase 7: Generate an editable outline from the backend. */
async function generateOutline(root) {
  const state = studyStates.get(root);
  const topic = root.querySelector('#learnTopic').value.trim();
  if (!topic) {
    showToast({ type: 'info', title: 'Enter a topic first' });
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
    const data = await (await apiPost('/learn/outline', { topic })).json();
    if (!root.isConnected) return;
    if (JSON.stringify(outlineSections(root)) !== previous) return 'Your newer outline edits were kept.';
    if (!Array.isArray(data.outline) || !data.outline.length) return 'No outline was generated.';
    const outline = data.outline.slice(0, 12);
    wrap.classList.remove('hidden');
    wrap.innerHTML = `
      <h4>Outline for ${escapeHtml(topic)}</h4>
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
      if (!sections.length || sections.some((section) => !section.title)) {
        showToast({ type: 'info', title: 'Add at least one section and give each section a title' });
      } else if (sections.some((section) => section.points.length > 6 || section.points.some((point) => point.length > 250)
        || !Number.isInteger(section.duration_min) || section.duration_min < 1 || section.duration_min > 60)) {
        showToast({ type: 'info', title: 'Use 1–60 minutes and up to 6 points of 250 characters per section' });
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
      <button class="icon-btn" type="button" data-del aria-label="Remove section"><i class="fa-solid fa-trash"></i></button>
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
    const data = await (await apiPost('/learn/quiz', { topic, lesson, num_questions: 5 })).json();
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
          ${result.results.map((r, i) => `
            <div class="learn-quiz-r ${r.correct ? 'correct' : 'wrong'}">
              <p><strong>Q${i + 1}.</strong> ${escapeHtml(r.question)}</p>
              <p>Your answer: ${escapeHtml(r.your_answer)} ${r.correct ? '✓' : '✗'}</p>
              ${!r.correct ? `<p>Correct: ${escapeHtml(r.correct_answer)}</p>` : ''}
              ${r.explanation ? `<p class="settings-hint">${escapeHtml(r.explanation)}</p>` : ''}
            </div>`).join('')}`;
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
        <h3><i class="fa-solid fa-file-import"></i> Import skill</h3>
        <button class="icon-btn" data-close aria-label="Close"><i class="fa-solid fa-xmark"></i></button>
      </div>
      <div class="modal-body">
        <label class="settings-label">From URL <span class="settings-hint">(best effort — some sites block cross-origin fetch)</span></label>
        <div class="skill-import-urlrow">
          <input id="skillUrl" type="url" class="provider-key-input" placeholder="https://…/SKILL.md" aria-label="Skill URL">
          <button class="btn-secondary" id="skillFetch" type="button">Fetch</button>
        </div>
        <label class="settings-label">Or pick a file</label>
        <input type="file" id="skillFile" accept=".md,.markdown,text/markdown" class="skill-file-input" aria-label="Skill file">
        <label class="settings-label">Or pick a skill folder <span class="settings-hint">(looks for SKILL.md inside)</span></label>
        <input type="file" id="skillFolder" webkitdirectory directory class="skill-file-input" aria-label="Skill folder">
        <label class="settings-label">Or paste SKILL.md content</label>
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
        <button class="btn-primary" id="skillInstall" type="button" disabled>Save draft</button>
      </div>
    </div>`;
  host.appendChild(modal);
  const releaseTrap = trapFocus(modal);
  const contentEl = modal.querySelector('#skillContent');
  const previewEl = modal.querySelector('#skillPreview');
  const installBtn = modal.querySelector('#skillInstall');
  const urlInput = modal.querySelector('#skillUrl');
  const fetchButton = modal.querySelector('#skillFetch');
  const status = modal.querySelector('[data-import-status]');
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
  };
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
      return;
    }
    const name = parseSkillName(content) || '(unnamed skill)';
    const lines = content.split('\n').length;
    previewEl.innerHTML = `<i class="fa-solid fa-wand-magic-sparkles"></i>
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
      riskEl.innerHTML = `<i class="fa-solid fa-triangle-exclamation"></i>
        <strong>Security risks detected:</strong>
        <ul>${risks.map((r) => `<li>${escapeHtml(r)}</li>`).join('')}</ul>`;
      riskEl.classList.remove('hidden');
    } else {
      riskEl.classList.add('hidden');
    }

    const verEl = modal.querySelector('#skillVersion');
    const version = content.length >= 20 ? parseVersion(content) : null;
    if (version) {
      verEl.innerHTML = `<i class="fa-solid fa-tag"></i> Version <strong>${escapeHtml(version)}</strong> detected — will be pinned.`;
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
  urlInput.addEventListener('input', syncDraft);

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
    if (!value || fetchButton.disabled) return;
    let url;
    try {
      url = new URL(value, window.location.href);
      if (!['http:', 'https:'].includes(url.protocol)) throw new Error();
    } catch {
      status.textContent = 'Enter an HTTP or HTTPS address.';
      return;
    }
    loadContent(async (signal) => {
      const response = await fetch(url, { signal });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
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
