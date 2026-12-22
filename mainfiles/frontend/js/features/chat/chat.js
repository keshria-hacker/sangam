/**
 * Chat feature - Message handling, streaming, and chat management.
 */

import { apiFetch, apiPost, streamChatCompletion, parseSSE, ApiError, plainApiMessage } from '../../shared/http.js';
import { showToast, showError } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { copyTextToClipboard, debounce, escapeHtml, nowTime, formatBytes, extOf, replaceTextareaRange, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { ensureKnownWorkspaceFiles, renderMarkdown, updateStreamMarkdown, clearStreamCache } from '../../shared/markdown.js';
import { createResponseController } from './response_controller.js';
import { clearPendingSubmittedDraft, clearPendingSubmittedDraftsForChat, getDraftRecoveryPreference,
  readInterruptedReply, readPendingSubmittedDraft, readWorkspaceDrafts, saveInterruptedReply,
  savePendingSubmittedDraft, clearInterruptedReply, saveRecoverableDrafts, readRecoverableDrafts,
  serialiseInterruptedRecovery } from './draft_recovery.js';
import {
  createChatWorkspaceState, pinnedChatWorkspaceState, getSelectedModel, selectModel, getModels, subscribeModels, getProviders, subscribeProviders,
  subscribeSelectedModel, getMaxTokens, subscribeMaxTokens, getReasoningEffort, subscribeReasoningEffort, getTemperature, getThinkingDisplay,
  getChats,
} from '../../core/state.js';
import { startJob, finishJob } from '../../core/jobs.js';
import { FILE_ICON_MAP } from '../../shared/constants.js';
import { getSetting, getSettingsAccount } from '../../shared/settings_store.js';
import { applyI18n, t } from '../../shared/i18n.js';
import {
  CHAT_CONTEXT_SAFETY_MARGIN, canAdjustTemperature, getAgentPlanFirst, getMode, getModelToolSelection, getModelToolsSkipped,
  getPinnedSampling, getSearchDepth, isChatPreset, isToolEnabled, modeUnavailableReason, replyLimitForModel, resetMessageTools,
  samplingForModel, setMode, setModelToolSelection, setToolEnabled, syncPinnedToolControl, wireWorkspaceTune,
} from '../composer/popovers.js';
import { readModelToolSelection, wireModelToolSelection } from '../composer/model_tool_selection.js';
import { getProviderInfo as getProviderDisplayInfo, getModelReasoningEfforts,
  getProviderReachabilityState,
  closeModelDropdown, getModelCatalogState, modelSupportsChatTools, selectModel as chooseChatModel, warmLocalModel, wireWorkspaceModelPicker } from '../models/models.js';
import { getActiveTabId, openToolTab, switchTab } from '../tabs/tabs.js';
import {
  createMessageRenderer,
  loadChatImage,
  getProviderInfo,
  setThinkingPhase,
  addThinkingStatus, toolActivityLabel, // P51B10-A
  showReasoningInNode,
  showToolCallInNode,
  showCitationInNode,
  showArtifactInNode,
  replaceLiveReply,
  releaseInlineChatAudio, wireChatAttachments,
} from './message_view.js';
import { createAutoscroll } from './autoscroll.js';
import { orderedProjectSources, SOURCE_PRIORITY } from '../knowledge/project_sources.js';

const PREVIEW_BYTES = 4096;
export function connectingStep(model) {
  if (['auto', 'combo', 'alias'].includes(model?.provider)) {
    return 'Asking Sangam to pick a model for this reply…';
  }
  const local = model?.provider === 'ollama'
    || getProviderDisplayInfo(model?.provider).state === 'local';
  // P51B6-A
  // "Connecting to undefined online…" in Thinking.
  const name = model?.name || model?.id || 'the model';
  return local
    ? `Connecting to ${name} on this computer…`
    : `Connecting to ${name} online…`;
}

export function plainChatTitle(content) {
  const plain = String(content || '')
    .replace(/```[\w-]*\n?/g, ' ')
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/^[ \t]{0,3}#{1,6}[ \t]+/gm, '')
    .replace(/^[ \t]*>[ \t]?/gm, '')
    .replace(/^[ \t]*(?:[-*+]|\d+[.)])[ \t]+/gm, '')
    .replace(/[`*_~]/g, '')
    .replace(/\|/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  return plain.slice(0, 60).trim() || 'New chat';
}

const TEXT_PREVIEW_TYPES = new Set(['txt', 'md', 'csv', 'json', 'html', 'xml', 'py', 'java', 'js', 'c', 'cpp', 'cs', 'go', 'rs', 'php', 'sql', 'r']);
const CHAT_IMAGE_EXTENSIONS = new Set(['png', 'jpg', 'jpeg', 'webp', 'gif']);
const CHAT_AUDIO_EXTENSIONS = new Set(['wav', 'mp3', 'webm', 'ogg', 'm4a']);
const CHAT_AUDIO_CONTENT_TYPE = 'application/vnd.sangam.chat-audio+json';
const CHAT_WAV_MIMES = new Set(['', 'audio/wav', 'audio/x-wav', 'audio/wave', 'audio/vnd.wave']);
const MAX_CHAT_WAV_BYTES = 2 * 1024 * 1024;
const MAX_CHAT_FILES = 10;
const MAX_CHAT_PROMPT_LENGTH = 100_000;
// P34-AUTO-AGENT: one idempotency key per council intent (scoped
// to question+model), kept while the outcome is unknown (network
// failure, abort, or the 409 still-running answer) so resending
// the restored draft replays the original deliberation instead of
// spending and ledger-appending again; rotated after a definitive
// answer, so a deliberate re-ask really deliberates.
let councilIntent = null;
let detailCache = []; // P50-PERF: last 2 chats + ETag
let branchIntent = null;
const tokenEncoder = new TextEncoder();
const historyTokenEstimates = new WeakMap();
const CHAT_AUDIO_CLIPBOARD_NAMES = new Map([
  ['audio/wav', 'pasted.wav'], ['audio/mpeg', 'pasted.mp3'], ['audio/webm', 'pasted.webm'],
  ['audio/ogg', 'pasted.ogg'], ['audio/mp4', 'pasted.m4a'],
]);
const CHAT_IMAGE_CLIPBOARD_NAMES = new Map([
  ['image/png', 'pasted.png'], ['image/jpeg', 'pasted.jpg'], ['image/webp', 'pasted.webp'], ['image/gif', 'pasted.gif'],
]);

// P3-28 (#31 open-notebook, ADAPT): notebook source picker state.
// Module-level on purpose: creating a chat (or switching chats)
// re-initialises the chat workspace closure, and closure-level state
// would be lost — the picker would forget its notebook mid-conversation
// (found by the P3-28 probe: the reopen rendered no sources). The
// selection is therefore shared across chat tabs in the same page
// session and resets on reload; the panel element itself stays
// closure-local because it is DOM-bound.
let chatNotebookPicker = { notebookId: null, excludedSourceIds: [] };

// P4-G1 (G-08, D-P4G1-1/2): per-question watched-folder scope.
// null = unscoped (today's behaviour, nothing sent); a non-empty
// array = the ticked folders are the only watched folders this
// question may use. Same module-level lifetime as the notebook
// picker above; resets on reload, never persisted per chat.
let chatWatchedScope = null;

let chatAttachedNoteIds = []; // P7-11 attached notes (max 5)

// FIX42-B
// the screen used to glue prefix+continuation raw while the
// server saved the cleaned join, so a reopened code fence /
// repeated tail showed (and Run used) broken code until reload,
// and prose cut mid-word was saved with a blank line inside it.
// Display must equal saved text.
// P51B3-A
// lines called a complete ````markdown example wrapping a
// ```python block "incomplete" (odd count) — Continue offered
// and suggestion chips hidden for finished code. A fence only
// closes on the same character, at least as long, no language.
export function hasUnclosedCodeFence(text) {
  let open = '';
  for (const line of String(text || '').split('\n')) {
    const match = /^\s*(`{3,}|~{3,})\s*(.*?)\s*$/.exec(line); // P51B76-G info string
    if (!match || match[2].includes(match[1][0])) continue;
    if (!open) open = match[1];
    else if (match[1][0] === open[0] && match[1].length >= open.length
        && !match[2]) open = '';
  }
  return Boolean(open);
}

export function joinContinuation(prefix, continuation) { // P51B9-A P51B11-A
  if (!prefix) return continuation;
  if (!continuation) return prefix;
  let fragment = /(?:[A-Za-z]{3,}|[\u0900-\u097f]{2,}|(?<=\s)[\u0900-\u097f])$/.exec(prefix);
  if (!fragment) {
    const stem = /[A-Za-z]{2}$/.exec(prefix);
    if (stem && (new RegExp(`^${stem[0]}['’][A-Za-z]`, 'i')
        .test(continuation)
      || /(?:\*\*|__|[*_`])$/.test(prefix.slice(0, stem.index)))) {
      fragment = stem;
    }
  }
  const firstWord = /^(?:[A-Za-z]+(?:['’][A-Za-z]+)?|[\u0900-\u097f]+)/
    .exec(continuation);
  const beforeFragment = fragment && fragment.index > 0
    ? prefix[fragment.index - 1] : '';
  const identifierTail = /[A-Za-z0-9]/.test(beforeFragment)
    || (beforeFragment === '_'
      && prefix[fragment.index - 2] !== '_');
  if (fragment && firstWord
      && firstWord[0].length > fragment[0].length
      && firstWord[0].toLowerCase()
        .startsWith(fragment[0].toLowerCase())
      && !identifierTail) {
    return prefix.slice(0, fragment.index) + continuation;
  }
  // P51B7-B
  const decimal = /(?<![\d.])(\d+(?:\.\d+)+)$/.exec(prefix);
  const dnum = /^\d+(?:\.\d+)+/.exec(continuation);
  if (decimal && dnum && dnum[0].length > decimal[1].length
      && dnum[0].startsWith(decimal[1])) {
    return prefix.slice(0, decimal.index) + continuation;
  }
  // P51B6-A
  const digits = /(?<![\d.,])(\d{2,})$/.exec(prefix);
  const num = /^\d+/.exec(continuation);
  if (digits && num && num[0].length > digits[1].length
      && num[0].startsWith(digits[1])) {
    return prefix.slice(0, digits.index) + continuation;
  }
  const fenceLine = /^\s*(`{3,}|~{3,})\s*(.*?)\s*$/; // P51B76-G
  let openLang = null;
  let openFence = '';
  for (const line of prefix.split('\n')) {
    const match = fenceLine.exec(line);
    if (!match || match[2].includes(match[1][0])) continue;
    // FIX43-B/FIX44-B
    if (openLang === null) {
      openLang = match[2] || '';
      openFence = match[1];
    } else if (match[1][0] === openFence[0]
        && match[1].length >= openFence.length && !match[2]) {
      openLang = null;
      openFence = '';
    }
  }
  const dropRepeatedTail = (text) => { if (/^\[\^[^\]]+\]:/.test(text)) return text; // P51B14-A footnote def
    if (prefix.endsWith('\n')) {
      const prefixLines = prefix.replace(/\n+$/, '').split('\n');
      const contLines = text.split('\n');
      const last = prefixLines.at(-1);
      const [first, ...rest] = contLines;
      // FIX44-B
      if (rest.length && last.trim() && first === last) {
        return rest.join('\n');
      }
      for (let size = Math.min(prefixLines.length,
          contLines.length - 1); size > 0; size -= 1) {
        if (prefixLines.slice(-size).join('\n')
            === contLines.slice(0, size).join('\n')
            && contLines.slice(0, size).some((l) => l.trim())) {
          return contLines.slice(size).join('\n');
        }
      }
    }
    const limit = Math.min(prefix.length, text.length, 2000);
    for (let size = limit; size > 11; size -= 1) {
      const overlap = text.slice(0, size);
      if (prefix.endsWith(overlap)
          && (overlap.includes('\n') || size >= 24)) {
        return text.slice(size);
      }
    }
    // FIX47-B
    if (prefix.endsWith('...') && text.startsWith('...')) {
      return text.slice(3);
    }
    if (prefix.endsWith('…') && text.startsWith('…')) {
      return text.slice(1);
    }
    if (prefix.endsWith('-') && !prefix.endsWith('--')
        && /^-[A-Za-z]/.test(text)) {
      return text.slice(1);
    }
    const punct = /^\s*([,;:])(\s)/.exec(text);
    if (punct && prefix.endsWith(punct[1])) {
      return punct[2] + text.slice(punct[0].length);
    }
    // FIX48-B
    if (prefix && '?!.;:—–'.includes(prefix.at(-1))
        && text.startsWith(prefix.at(-1))
        && text[1] && /[\sA-Za-z0-9]/.test(text[1])) {
      return text.slice(1);
    }
    const spacePunct = /^\s+([,.;:!?])(\s|$)/.exec(text);
    if (spacePunct && prefix
        && /[A-Za-z0-9"']/.test(prefix.at(-1))) {
      return spacePunct[1]
        + text.slice(spacePunct[0].length - spacePunct[2].length);
    }
    const single = /(?:^|\s)([A-Za-z])$/.exec(prefix);
    if (single && new RegExp(`^${single[1]}\\s`).test(text)) {
      return ` ${text.slice(2)}`;
    }
    // FIX49-B
    const digit = /(?:^|\s)(\d)$/.exec(prefix);
    if (digit && new RegExp(`^${digit[1]}\\s`).test(text)) {
      return ` ${text.slice(2)}`;
    }
    // FIX50-B
    const seq = /(?:^|[\s,])(\d{1,9}|[A-Za-z])\s*(?:,\s*|\s+)(\d{1,9}|[A-Za-z])$/.exec(prefix);
    if (seq && new RegExp(`^${seq[2]}(?:\\s|,)`).test(text)) {
      return text.slice(seq[2].length);
    }
    if (prefix.trimEnd().endsWith('...')
        && text.startsWith('...')) {
      return text.slice(3);
    }
    if (prefix.endsWith('..') && !prefix.endsWith('...')
        && text.startsWith('..') && !text.startsWith('...')) {
      return text.slice(2);
    }
    if (prefix.endsWith('--') && text.startsWith('--')) {
      return text.slice(2);
    }
    // FIX45-B/FIX47-B
    for (let size = Math.min(limit, 120); size > 1; size -= 1) {
      const overlap = text.slice(0, size);
      if (size === 3 && !/[ ']/.test(overlap)) continue;
      if (size === 2 && !(overlap.includes("'")
          && /[ .,!]/.test(text[2] || ''))) continue;
      if (prefix.endsWith(overlap)
          && /[^A-Za-z0-9]/.test(overlap) && overlap.trim()) {
        return text.slice(size);
      }
    }
    // FIX46-B
    for (let size = Math.min(limit, 60); size > 2; size -= 1) {
      const overlap = text.slice(0, size);
      if (!/^[A-Za-z]+$/.test(overlap)
          || !prefix.endsWith(overlap)) continue;
      const before = prefix.slice(0, prefix.length - size);
      if (before && /[A-Za-z0-9_]$/.test(before)) continue;
      if (/[A-Za-z]/.test(text[size] || '')) {
        return text.slice(size);
      }
    }
    return text;
  };
  if (openLang !== null) {
    let text = continuation;
    const stripped = text.replace(/^\n+/, '');
    const [first, ...rest] = stripped.split('\n');
    const match = fenceLine.exec(first);
    if (match && match[2] && !match[2].includes(match[1][0])) text = rest.join('\n');
    text = dropRepeatedTail(text);
    if (fenceLine.test(text.trim()) && !prefix.endsWith('\n')) return `${prefix}\n${text.trim()}`;
    if (/^\s{2,}\S/.test(text) && !prefix.endsWith('\n')) return `${prefix}\n${text}`;
    const opener = /(?:^|\n)([ \t]*)(?:def|class|if|elif|else|for|while|try|except|finally|with)\b[^\n]*:\s*$/.exec(prefix); if (opener && /^(?!(?:else|elif|except|finally)\b)[A-Za-z_#'"]/.test(text)) return `${prefix.trimEnd()}\n${opener[1]}    ${text}`; // P51B18-A colon block
    if (text && !/[\n \t]$/.test(prefix) && ((/[)\]};]$/.test(prefix) && /^[A-Za-z_#]/.test(text)) || (/\d$/.test(prefix) && /^(?:[A-Za-z_]\w*\s*=(?!=)|return\b|if\b|for\b|while\b|def\b|class\b|import\b|from\b|print\b)/.test(text)) || (/[A-Za-z0-9_'\"]$/.test(prefix) && /^(?:import|from|let|var|const)\s+\w/.test(text)) || /(?:^|\n)\s*(?:return\b.*|pass|break|continue)$/.test(prefix) && /^(?:[A-Za-z_]\w*\s*=(?!=)|return\b|if\b|for\b|while\b|def\b|class\b|import\b|from\b|print\b|let\b|var\b|const\b)/.test(text))) return `${prefix}\n${text}`; // P51B16-A complete statement, P51B17-A
    return prefix + text;
  }
  const text = dropRepeatedTail(continuation);
  if (!text) return prefix;
  if (prefix.endsWith('\n') || text.startsWith('\n')) {
    if (/[.!?।]$/.test(prefix.trimEnd())) {
      return `${prefix.replace(/\n+$/, '')}\n\n${text.replace(/^\n+/, '')}`;
    }
    return prefix.endsWith('\n')
      ? prefix + text.replace(/^\n+/, '') : prefix + text;
  }
  const tail = prefix.trimEnd();
  const head = text.trimStart();
  // P51B8-A
  const token = tail.split(/\s+/).at(-1) || tail;
  if (/^(?:[A-Z]\.){2,}$/.test(token) && /^[A-Z]\./.test(head)) {
    return `${tail}${head}`;
  }
  if (/^[\p{Lu}\d]/u.test(head) && (/^(?:[A-Z]\.)+$/.test(token)
      || /^(?:Dr|Mr|Mrs|Ms|Prof|St|Sr|Jr|vs|approx|fig|no|etc|Rs|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.$/i.test(token))) {
    return `${tail} ${head}`;
  }
  if (tail.endsWith('.') && /^[\p{L}\p{N}]/u.test(head)
      && (token.includes('://') || token.includes('@')
        || /^www\./i.test(token))) return `${tail}${head}`;
  if (/^\d+\.$/.test(tail) && /^\d/.test(head)) return `${tail}${head}`;
  if (/(?:^|\n)\d{1,3}[.)]$/.test(tail) && /^[\p{L}\p{N}]/u.test(head)) return `${tail} ${head}`;
  if (tail.endsWith(' /') && /^\w/.test(head)) return `${tail} ${head}`;
  if (/^(?:[-*+•]|\w+[.)]|[\u0900-\u097f][.)]|\(\w+\))\s/.test(head) && /(?:^|\n)\s*(?:[-*+•]|\w+[.)]|[\u0900-\u097f][.)]|\(\w+\))\s/.test(tail)) return `${tail}\n${text.replace(/^\n/, '')}`; // P51B14-A
  // P51B15-A mirror: labelled sections.
  if (!/^\s/.test(text)) { let c, d; const L='(?:Step|Part|Chapter|Question|Example|Case|Method|Day|Level|Rule|Note|Figure|Table|Unit|Lesson|Section|Topic|Week|Option|Phase|Round|Match|Game|Set|Act|Scene|Verse|Line|Point|Tip|Stanza|Couplet|Hymn|Psalm|Module|Lecture|Session|चरण|प्रश्न|भाग|अध्याय|उदाहरण)'; const N='(?:\\d+|[A-Za-z]|one|two|three|four|five|six|seven|eight|nine|ten)'; const S='(Note|Warning|Tip|Example|Caution|Important|Summary|Conclusion|Introduction|Problem|Solution|Cause|Effect|Before|After|Input|Output|Question|Answer|Pros|Cons|Advantages|Disadvantages|सारांश|निष्कर्ष|प्रश्न|उत्तर|लाभ|हानि|Advantage|Disadvantage|Definition|Formula|Given|Find|Theorem|Proof|Statement|Reason|Claim|Evidence|Hypothesis|Observation|Inference|Do|Don\'t|Avoid|True|False|Morning|Evening|फायदा|नुकसान|कारण|परिणाम|उदाहरण|व्याख्या|Result|Benefits|Drawbacks|Old|New|To find|Known|Unknown|Start|End|Trick|Myth|Fact|Right|Wrong|Correct|Incorrect|Yes|No|For|Against|Day|Night|Summer|Winter|Theory|Practice|Explanation|Hindi|English|Singular|Plural|Present|Past|Active|Passive|Direct|Indirect|समस्या|समाधान|सही|गलत|सत्य|असत्य|दिन|रात|Good|Bad|Hot|Cold|Fast|Slow|High|Low|Big|Small|Easy|Hard|Simple|Complex|Safe|Unsafe|Legal|Illegal|Public|Private|Local|Global|Online|Offline|Digital|Analog|Manual|Automatic|Free|Paid|Open|Closed|Full|Empty|First|Last|Top|Bottom|Left|Right|North|South|East|West|Urban|Rural|Modern|Traditional|Natural|Artificial|Positive|Negative|Strength|Weakness|Strengths|Weaknesses|Opportunity|Threat|Opportunities|Threats|Demand|Supply|Income|Expense|Revenue|Cost|Profit|Loss|Assets|Liabilities|Debit|Credit|Import|Export|Buyer|Seller|Teacher|Student|Doctor|Patient|Father|Mother|Brother|Sister|Husband|Wife|King|Queen|अच्छा|बुरा|गर्म|ठंडा|तेज़|धीमा)'; const a=new RegExp(`(?:^|\\n)\\s*(?:\\*\\*)?(${L})\\s+${N}(?:\\s*[:.)]|\\s+[-–—])`,'i').exec(tail); const b=new RegExp(`^(?:\\*\\*)?(${L})\\s+${N}(?:\\s*[:.)]|\\s+[-–—])`,'i').exec(head); if ((a&&b&&a[1].toLowerCase()===b[1].toLowerCase())||(/(?:^|\n)\s*Q\.?\d+[.)]\s/.test(tail)&&/^Q\.?\d+[.)]\s/.test(head))||(/(?:^|\n)\s*\*\*[^*\n]{1,40}:\*\*/.test(tail)&&/^\*\*[^*\n]{1,40}:\*\*/.test(head))||(/(?:^|\n)\s*(?:Pros|Advantages):/.test(tail)&&/^(?:Cons|Disadvantages):/.test(head))||(/(?:^|\n)\s*(?:Q|Question):/.test(tail)&&/^(?:A|Answer):/.test(head))||(/(?:^|\n)\s*Note:/.test(tail)&&/^Warning:/.test(head))||(/(?:^|\n)\s*Ans:/.test(tail)&&/^Ans:/.test(head))||(/(?:^|\n)\s*\d{1,3}:\s/.test(tail)&&/^\d{1,3}:\s/.test(head))||(/(?:^|\n)\s*(?:First|Firstly)[,:]?\s/.test(tail)&&/^(?:Second|Secondly)[,:]?\s/.test(head))||((c=new RegExp(`(?:^|\\n)\\s*${S}:`).exec(tail))&&(d=new RegExp(`^${S}:`).exec(head)))||(/(?:^|\n)\s*(?:Laabh|लाभ):/.test(tail)&&/^(?:Haani|हानि):/.test(head))||(/(?:^|\n)\s*Finally[,:]?\s/.test(tail)&&/^In conclusion[,:]?\s/.test(head))||(/(?:^|\n)\s*(?:पहला|पहली|Pehla)[\s:]/.test(tail)&&/^(?:दूसरा|दूसरी|Doosra|Dusra)[\s:]/.test(head))) return `${tail}\n${head}`; } // P51B17-A labels P51B18-A P51B19-A P51B20-A P51B21-A P51B22-A
  if (/^\s{2,}\S/.test(text) && (tail.endsWith(':') || /^(?:return|pass|print)\b/.test(head))) return `${tail}\n${text}`;
  if (tail.endsWith(':') && /^(?:mailto|tel):$/i.test(token)) return `${tail}${head}`;
  if (/^[A-Za-z0-9_-]+\.$/.test(token) && /^(?:txt|pdf|py|js|html|css|json|csv|md|docx|xlsx|png|jpg|jpeg|zip)(?:\s|$|[.,;:!?])/i.test(head)) return `${tail}${head}`;
  if (!/^\s/.test(text) && /^[\p{L}\p{N}]/u.test(head)
      && (/%$|[)\]}”’]$/.test(tail) || /\s(?:==|!=|<=|>=|\+=|-=|\*=|\/=|\*\*|\/\/|&&|\|\||<<|>>|[=+<>&|^])$/.test(tail)
        || (/\d$/.test(tail) && /^[A-Za-z]+/.test(head)
          && (head.match(/^[A-Za-z]+/)[0].length >= 3
            || token.includes('.'))))) return `${tail} ${head}`;
  if (/ [—–]$/.test(tail) && /^[\p{L}\p{N}]/u.test(head) && !/^\s/.test(text)) return `${tail} ${head}`;
  if (/(?:^|\n)\s*(?:[-*+]|\d+[.)])\s+\S/.test(tail) && /^(?:[-*+]\s|\d+[.)]\s)/.test(head) && !/^\s/.test(text)) return `${tail}\n${head}`;
  if (/(?:^|\n)\s*[-*+]$/.test(tail) && /^[\p{L}\p{N}]/u.test(head) && !/^\s/.test(text)) return `${tail} ${head}`;
  if (/\.(?:txt|pdf|py|js|html|css|json|csv|md|docx|xlsx|png|jpg|jpeg|zip)$/i.test(token) && /^[A-Za-z]{3,}/.test(head) && !/^\s/.test(text)) return `${tail} ${head}`;
  if (tail.endsWith(',') && tail.split('\n').at(-1).includes(', ') && /^\d/.test(head) && !/^\s/.test(text)) return `${tail} ${head}`;
  const lastLine = tail.split('\n').at(-1).trim();
  if (lastLine.startsWith('|') && lastLine.endsWith('|') && head.startsWith('|') && !/^\s/.test(text)) return `${tail}\n${head}`;
  if (lastLine.startsWith('>') && head.startsWith('>') && !/^\s/.test(text)) return `${tail}\n${head}`;
  if (/^#{1,6}\s+\S/.test(lastLine) && (/^[\p{Lu}\d]/u.test(head) || /^(?:[-*+]\s|\d+[.)]\s|#{1,6}\s|>)/.test(head)) && !/^\s/.test(text)) return `${tail}\n\n${head}`;
  if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(lastLine) && /^[\p{L}\p{N}#]/u.test(head) && !/^\s/.test(text)) return `${tail}\n\n${head}`;
  if (/^={3,}$/.test(lastLine) && /^[\p{L}\p{N}]/u.test(head) && !/^\s/.test(text)) return `${tail}\n\n${head}`; // P51B14-A setext
  if (/^\[\^[^\]]+\]:/.test(head) && !/^\s/.test(text)) return `${tail}\n\n${head}`;
  if (/^[\p{L}]/u.test(head) && !/^\s/.test(text) && (/°[CF]?$/.test(tail) || /[\u2080-\u2089][A-Za-z]$/.test(tail))) return `${tail} ${head}`;
  if ((/^[\p{L}\p{N}]/u.test(head) || head.startsWith('**')) && !/^\s/.test(text) && (/\*\*[^*]+\*\*$/.test(tail) || /(?<!\*)\*[^*]+\*$/.test(tail) || /`[^`]+`$/.test(tail) || /(?:~~[^~]+~~|\$\$?[^$]+\$\$?|"[^"]+"|'[^']+')$/.test(tail) || /\p{Extended_Pictographic}$/u.test(tail))) return `${tail} ${head}`;
  if (tail.endsWith(':')
      && /^(?:[-*+]\s|\d+[.)]\s|#{1,6}\s)/.test(head)) {
    return `${tail}\n${head}`;
  }
  const digitCut = tail.length >= 2 && /\d/.test(tail.at(-2))
    && /\d/.test(head[0] || '');
  // FIX43-B/FIX44-B mirror: terminator spacing.
  if (/[.!?।:;,]$/.test(tail) && head && /[\p{L}\p{N}]/u.test(head[0])
      && !/^\s/.test(text) && !digitCut) {
    if (/[.!?।]$/.test(tail)
        && (/\p{Lu}/u.test(head[0])
          || '#>-*0123456789'.includes(head[0]))) {
      return `${tail}\n\n${head}`;
    }
    return `${tail} ${head}`;
  }
  if (/[.!?।:;]$/.test(tail) && head
      && (/\p{Lu}/u.test(head[0]) || '#>-*0123456789'.includes(head[0]))
      && !digitCut) {
    if (/[.!?।]$/.test(tail)) return `${tail}\n\n${head}`;
    return /^\s/.test(text) ? prefix + text : `${tail} ${head}`;
  }
  // P51B6-A mirror: spacing.
  if (prefix.endsWith(' ') && text.startsWith(' ')) {
    return prefix + text.replace(/^ +/, '');
  }
  if (tail.endsWith('…') && /^[A-Za-z\u0900-\u097f]/.test(head)
      && !/^\s/.test(text)) {
    return `${tail} ${head}`;
  }
  return prefix + text;
}

export function offlineBoundaryText(configured, reachable, models) {
  const reachableIds = new Set((reachable || []).map((p) => p?.id).filter(Boolean));
  const unavailable = (configured || [])
    .filter((p) => p?.linked && !p?.legacy && !reachableIds.has(p.provider_id))
    .map((p) => p.label || p.provider_id);
  if (!unavailable.length) return null;
  const names = unavailable.length === 1
    ? unavailable[0]
    : `${unavailable.slice(0, -1).join(', ')} and ${unavailable.at(-1)}`;
  const verb = unavailable.length === 1 ? 'is' : 'are';
  const stillWorks = [];
  if (reachableIds.has('ollama')) stillWorks.push('local Ollama chat');
  if ((models || []).some((m) => m?.provider === 'mock')) {
    stillWorks.push('the local test model');
  }
  if (!stillWorks.length) {
    return `${names} ${verb} unreachable right now, and no local model is available either. Check the connection, or start Ollama for local chat.`;
  }
  const works = stillWorks.length === 1
    ? stillWorks[0]
    : `${stillWorks[0]} and ${stillWorks[1]}`;
  return `${names} ${verb} unreachable right now. ${works[0].toUpperCase()}${works.slice(1)} still works.`;
}

function readStreamCitation(event) {
  const metadata = event.metadata?.citation ?? event.metadata;
  if (metadata && typeof metadata === 'object' && !Array.isArray(metadata) && Object.keys(metadata).length) {
    return { ...metadata, text: metadata.text ?? event.content };
  }
  try {
    const legacy = JSON.parse(event.content);
    return legacy && typeof legacy === 'object' && !Array.isArray(legacy) && Object.keys(legacy).length ? legacy : null;
  } catch {
    return null;
  }
}

function encodeChatWav(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.addEventListener('load', () => resolve(reader.result.split(',', 2)[1]));
    reader.addEventListener('error', () => reject(reader.error));
    reader.readAsDataURL(file);
  });
}

function estimateTextTokens(text) {
  const length = /[^\u0000-\u007f]/.test(text) ? tokenEncoder.encode(text).length : text.length;
  return Math.ceil(length / 4);
}

function estimateMessageTokens(message) {
  const text = message.content || '';
  const cached = historyTokenEstimates.get(message);
  if (cached?.text === text) return cached.tokens;
  const tokens = estimateTextTokens(text) + 4;
  historyTokenEstimates.set(message, { text, tokens });
  return tokens;
}

export function createChatWorkspace(state, findRoot, tabId = 'main', {
  canRecover = () => false, initialModelId = '', onModelChange = () => {},
  initialTune, onTuneChange, initialTaskMode, onTaskModeChange,
} = {}) {
  const isPinned = tabId === 'main';
  const {
    getMessages, setMessages, subscribeMessages, getActiveChatId, setActiveChatId, subscribeActiveChatId, getChatHistoryLoad,
    beginChatHistoryLoad,
    getAttachedFiles, setAttachedFiles, getLastUserText, setLastUserText, getIsGenerating, setIsGenerating,
    getAbortController, setAbortController, getAgentModeEnabled, resetChatState,
    getWebSearchEnabled, setWebSearchEnabled, subscribeWebSearchEnabled,
  } = state;

  let workspaceModelId = initialModelId;
  let requestedTaskMode = isChatPreset(initialTaskMode) ? initialTaskMode : 'chat';
  let effectiveTaskMode = 'chat';
  function getWorkspaceModel() {
    const selected = getSelectedModel();
    if (isPinned) return selected;
    const models = getModels();
    if (workspaceModelId) return models.find(({ id }) => id === workspaceModelId);
    return models.find(({ id }) => id === selected?.id) || models[0];
  }
  const buildMessageNode = createMessageRenderer({
    getMessages, subscribeMessages, getSelectedModel: getWorkspaceModel, getActiveChatId,
    getIsGenerating, regenerate, continueResponse, branchWithModel,
    resolveMessageModel: (id) => getModels().find((model) => model.id === id),
    quoteMessage, openMessageLabels, copyMessageLink, exportMessage,
    editMessage, branchMessage,
    getProjectId: () => activeProjectId,
    saveProjectReply,
  });


  let elements = {};
  let autoscroll;
  let chatListeners;
  let workspaceTune;
  let workspaceToolSelection = null;
  let syncWorkspaceToolSelection;
  let syncComposerMoreDot;
  let composerMoreOpen = false;
  let syncModelPicker;
  let knownHistoryRevision;
  let knownProjectContext;
  // Stabilisation batch 5 (D-STAB5-4): the history read is paged (latest
  // 200 first). These track the page state for the "Load older messages"
  // button; they reset on every openConversation.
  let historyHasMore = false;
  let historyTotalCount = 0;
  let historyLoadingOlder = false;
  let loadOlderButton;
  let instructionsDialog;
  let findDialog;
  let modelBranchDialog;
  let messageLabelsDialog;
  let projectSourceDialog;
  let budgetDialog;
  let sendAttempt = 0;
  let budgetNotes = [];
  let activeProjectId;
  let projectAllowsModelTools = true;
  let projectUsesMemory = false;
  let chatUsesSavedMemory = true;
  let projectSource;
  // P3-28: the picker panel is DOM-bound (closure-local); the picker
  // *state* lives at module scope (see above) so it survives chat
  // creation/switching.
  let chatNotebookPickerPanel = null;
  let notebookPickerSeq = 0;
  let offlineBoundarySeq = 0;
  // FIX7-SCREENS: providers-ready and models-ready both refresh the
  // boundary at boot, each fetching /settings/providers. Share one
  // answer for a short window; a key saved later still shows up.
  let configuredProvidersCache = null;
  let replyMediaChoice;
  let attachmentPreviewDialog;
  let displayedChatId;
  let failedTurnRead;
  let failedTurnView;
  const conversationScrollPositions = new Map();
  const composerDrafts = new Map();
  const interruptedReplies = new WeakMap();
  // P4-G6: the submitted-but-not-yet-successful prompt for this view.
  // localStorage is the reload copy; this is the in-memory copy if storage
  // is unavailable or full.
  let pendingSubmittedDraft = null;
  let restoredPendingDraft = null;
  // P7-1: temporary (no-save) chat + follow-up queue. Both live only
  // in this workspace's memory: temporary turns go to the no-save
  // endpoint and never touch draft recovery; queued follow-ups send
  // in order when the current reply finishes and can be cancelled.
  let temporaryMode = false;
  let backgroundPollTimer = null;
  let backgroundKnownStatus = new Map();
  let backgroundEtag = null; // P40-PERF: conditional 3 s poll
  let backgroundPollInFlightFor = null; // P43-PERF: one check per chat
  let backgroundPollGeneration = 0; // P43-PERF: stale answers never apply
  let queuedMessages = [];
  // P38-COMPOSER
  // upload wait, confirm dialog). A second click/Enter in that
  // window used to bump sendAttempt and silently cancel the first
  // send — or, from a suggestion card, send the same words twice.
  // The guard releases the moment generation starts, so queueing a
  // follow-up while a reply streams still works.
  let sendStarting = false;
  let chipsFor = null;
  let queueDrainTimer = null;

  // Monotonic generation counter — prevents a stale minimum-duration
  // pause in one runGeneration() from resetting the button while a
  // newer generation is already in progress.
  let _genCounter = 0;

  /**
   * Initialize DOM references.
   */
  function initElements() {
    const root = findRoot();
    const find = (id) => root.querySelector(`[data-chat-field="${id}"], #${id}`);
    elements = {
      chatScroll: find('chatScroll'),
      chatColumn: find('chatColumn'),
      welcomeScreen: find('welcomeScreen'),
      messages: find('messages'),
      skeletonWrap: find('skeletonWrap'),
      errorState: find('errorState'),
      retryBtn: find('retryBtn'),
      failedTurnBtn: find('chatFailedTurnBtn'),
      scrollBottomBtn: find('scrollBottomBtn'),
      backendDownState: find('backendDownState'),
      fileChips: find('fileChips'),
      attachBtn: find('attachBtn'),
      sourcesBtn: find('sourcesBtn'),
      fileInput: find('fileInput'),
      messageInput: find('messageInput'),
      sendBtn: find('sendBtn'),
      stopBtn: find('stopBtn'),
      composer: find('composer'),
      tokenCounter: find('tokenCounter'),
      composerMoreBtn: find('composerMoreBtn'),
      composerMore: find('composerMore'),
      providerNotice: find('chatProviderNotice'),
      offlineBoundaryLine: find('offlineBoundaryLine'),
      replyMediaControl: find('chatReplyMediaControl'),
      replyMedia: find('chatReplyMedia'),
      projectSource: find('chatProjectSource'),
      compareBar: find('chatCompareBar'),
      toolsBtn: find('chatToolsBtn'),
      compareBtn: find('chatCompareBtn'),
      instructionsBtn: find('chatInstructionsBtn'),
      findBtn: find('chatFindBtn'),
      modelPicker: find('chatWorkspaceModel'),
      webSearch: find('chatWorkspaceWebSearch'),
      answerQuery: find('chatAnswerQuery'),
      toolControl: find('chatWorkspaceToolControl'),
      disableTools: find('chatWorkspaceDisableTools'),
      toolSelection: find('chatWorkspaceToolSelection'),
      taskMode: find('chatWorkspaceMode'),
      taskModeStatus: find('chatWorkspaceModeStatus'),
      temporaryBtn: find('chatTemporaryBtn'),
      backgroundBtn: find('chatBackgroundBtn'),
      backgroundBar: find('chatBackgroundBar'),
      followups: find('chatFollowups'),
      branchesBtn: find('chatBranchesBtn'),
      temporaryBanner: find('chatTemporaryBanner'),
      chatQueue: find('chatQueue'),
      tune: find('chatWorkspaceTune'),
      suggestionCards: root.querySelectorAll('.suggestion-card'),
    };
  }

  function showFailedTurn(attempt) {
    failedTurnRead?.abort();
    failedTurnView?.controller.abort();
    failedTurnView = attempt && /^[a-f0-9]{12}$/.test(attempt.id)
      ? { attempt, controller: new AbortController() } : undefined;
    if (elements.failedTurnBtn) elements.failedTurnBtn.hidden = !failedTurnView;
  }

  async function loadFailedTurn(chatId) {
    showFailedTurn(null);
    if (!elements.failedTurnBtn) return;
    const controller = new AbortController();
    failedTurnRead = controller;
    try {
      const query = chatId ? `?${new URLSearchParams({ chat_id: chatId })}` : '';
      const response = await apiFetch(`/chat/last-failed-turn${query}`, { signal: controller.signal }, false);
      if (!response.ok) return;
      const { attempt } = await response.json();
      if (!controller.signal.aborted && getActiveChatId() === chatId) showFailedTurn(attempt);
    } catch {
    } finally {
      if (failedTurnRead === controller) failedTurnRead = undefined;
    }
  }

  // FIX34 seam: council/agent runs already isolate late results
  // across a switch (verified behaviour); only a plain chat reply
  // is lost by leaving, so only that is refused.
  function plainReplyInFlight() {
    return getIsGenerating() && !getAgentModeEnabled()
      && !(isPinned && getMode() === 'council');
  }

  async function openConversation(chatId, load, { preserveModel = false } = {}) {
    // FIX34-A: leaving mid-reply aborted the generation silently
    // and the turn was never saved (the chat row is only created
    // when the first reply lands) — the conversation simply
    // vanished. Refuse plainly, like Temporary/Regenerate do;
    // Stop first if leaving is really wanted. The history load
    // begins only after this check: beginning it aborts the reply.
    // P51B80-A: reopening THIS chat mid-reply aborted it too (the
    // same-id click fell through both guards, the history load
    // aborted generation and the unsaved turn vanished) — refuse
    // any reopen while a plain reply is in flight.
    if (plainReplyInFlight()) {
      showToast({ type: 'info', title: 'Wait for this reply to finish',
        message: chatId === getActiveChatId()
          ? 'This reply is still coming in. Press Stop first if you want to reload this chat.'
          : 'Opening another chat now would lose this reply. Press Stop first if you want to leave.' });
      return false;
    }
    load = load ?? beginChatHistoryLoad();
    if (getChatHistoryLoad() !== load) return;
    // SG-0249: populate the file-link registry (once per page
    // session, fire-and-forget) so generated file mentions in this
    // chat's replies render as links; streaming re-renders pick
    // links up as tokens arrive.
    ensureKnownWorkspaceFiles();
    releaseInlineChatAudio(findRoot());
    showFailedTurn(null);
    rememberConversationScroll();
    displayedChatId = undefined;
    instructionsDialog?.close();
    findDialog?.close();
    messageLabelsDialog?.close();
    projectSourceDialog?.close();
    budgetDialog?.close();
    attachmentPreviewDialog?.close();
    activeProjectId = undefined;
    projectAllowsModelTools = true;
    projectUsesMemory = false;
    chatUsesSavedMemory = true;
    replyMediaChoice = undefined;
    temporaryMode = false; // P7-1: opening a saved chat leaves temporary mode
    // FIX4-CHAT-VOICE: queued follow-ups are typed words — switching
    // chats returns them to the composer (remembered as this chat's
    // draft by switchComposerDraft below), never discards them.
    clearQueue({ restore: true });
    syncTemporaryUi();
    updateProjectSourceButton();
    const { welcomeScreen, messages, errorState, skeletonWrap } = elements;
    knownHistoryRevision = undefined;
    knownProjectContext = undefined;
    historyHasMore = false;
    historyTotalCount = 0;
    historyLoadingOlder = false;
    renderLoadOlderButton();
    clearHistoryConflictAction();
    setSendButtonState(false);
    if (elements.modelPicker) elements.modelPicker.disabled = true;
    welcomeScreen?.classList.add('hidden');
    messages?.classList.add('hidden');
    errorState?.classList.add('hidden');
    skeletonWrap?.classList.remove('hidden');
    switchComposerDraft(chatId);
    if (elements.findBtn) elements.findBtn.disabled = true;
    setActiveChatId(chatId);
    // SG-0369: opening a saved conversation abandons any unsaved
    // first-turn interruption in this tab (in-session parity: the
    // in-memory interrupted state is dropped on the view switch).
    clearInterruptedReply(null, tabId);
    setMessages([]);
    setLastUserText('');
    if (isPinned) {
      import('../sidebar/sidebar.js').then((sidebar) =>
        sidebar.renderChatHistory(document.getElementById('searchChats')?.value || ''));
    }

    try {
      const account = getSettingsAccount()?.signal;
      const cached = detailCache.find((e) => e.id === chatId && e.account === account);
      const res = await apiFetch(`/chats/${encodeURIComponent(chatId)}`, {
        signal: load.controller.signal,
        headers: cached ? { 'X-Sangam-If-None-Match': cached.etag } : {},
      });
      const chat = res.status === 304 && cached ? cached.chat : await res.json();
      if (getChatHistoryLoad() !== load) return;
      if (res.status !== 304 && res.headers.get('etag') && Array.isArray(chat.messages)) {
        detailCache = [{ id: chatId, account, etag: res.headers.get('etag'),
          chat: { ...chat, messages: chat.messages.slice() } },
          ...detailCache.filter((e) => e.id !== chatId)].slice(0, 2);
      }
      activeProjectId = chat.project_id;
      projectAllowsModelTools = chat.project_allows_model_tools !== false;
      projectUsesMemory = chat.project_uses_memory === true;
      chatUsesSavedMemory = chat.use_saved_memory !== false;
      if (projectSource?.project_id !== activeProjectId) projectSource = undefined;
      if (chat.history_revision !== undefined) knownHistoryRevision = { chatId, revision: chat.history_revision };
      if (chat.project_context_revision !== undefined) {
        knownProjectContext = { chatId, revision: chat.project_context_revision };
      }
      const model = getModels()?.find((item) => item.id === chat.model);
      if (isPinned && model) selectModel(model, { silent: true });
      if (!isPinned && !preserveModel && chat.model) setWorkspaceModelId(chat.model);
      setMessages(chat.messages);
      setLastUserText(chat.messages.findLast((message) => message.role === 'user')?.content || '');
      // Stabilisation batch 5 (D-STAB5-4): the first page is the latest
      // 200; older pages load on demand. Responses without pagination
      // fields (stubs, older servers) are treated as the whole history.
      historyTotalCount = Number.isInteger(chat.message_count) ? chat.message_count : chat.messages.length;
      historyHasMore = chat.has_more === true;
      renderMessages();
      renderLoadOlderButton();
      load.status = 'ready';
      // SG-0369: a snapshot for this chat restores its interrupted turn
      // (unsaved user prompt + partial reply) with a Continue button.
      recoverInterruptedReply(chatId);
      // P4-G6: even when a partial reply restores for Continue, the exact
      // typed prompt also returns to the composer after a reload.
      restorePendingSubmittedDraft(chatId);
      displayedChatId = chatId;
      updateTokenCounter();
      if (elements.findBtn) elements.findBtn.disabled = false;
      renderWorkspaceModels();
      updateSendAvailability();
      skeletonWrap?.classList.add('hidden');
      messages?.classList.remove('hidden');
      autoscroll?.restore(conversationScrollPositions.get(chatId));
      void loadFailedTurn(chatId);
      void refreshChatDepth(chatId);
    } catch (error) {
      if (getChatHistoryLoad() !== load) return;
      load.status = 'failed';
      renderWorkspaceModels();
      skeletonWrap?.classList.add('hidden');
      restorePendingSubmittedDraft(chatId);
      errorState?.classList.remove('hidden');
      const title = errorState?.querySelector('strong');
      const detail = errorState?.querySelector('p');
      if (title) title.textContent = 'Could not load this conversation.';
      if (detail) detail.textContent = error.message;
    }
  }

  function updateProjectSourceButton() {
    const button = elements.projectSource;
    if (!button) return;
    const selected = projectSource?.project_id === activeProjectId ? projectSource : undefined;
    button.hidden = !activeProjectId || getChatHistoryLoad().status !== 'ready'
      || getAgentModeEnabled() || (isPinned && getMode() === 'council');
    button.textContent = selected ? `Source: ${selected.title}` : 'Project source';
    button.title = button.textContent;
  }

  async function openProjectSource(button) {
    if (button.hidden || projectSourceDialog?.open) return;
    const history = getChatHistoryLoad();
    const projectId = activeProjectId;
    const dialog = document.createElement('dialog');
    projectSourceDialog = dialog;
    dialog.className = 'file-preview-dialog chat-instructions-dialog';
    dialog.setAttribute('aria-label', 'Project source');
    dialog.innerHTML = `
      <h2>Project source</h2>
      <p class="settings-hint">The selected provider may receive up to 2,000 characters from one source with your next message.</p>
      <form>
        <label>Source<select class="provider-key-input" disabled><option value="">No project source</option></select></label>
        <p role="status">Loading project sources…</p>
        <div class="dialog-actions">
          <button type="button" class="btn-secondary" autofocus>Cancel</button>
          <button type="submit" class="btn-primary" disabled>Apply source</button>
        </div>
      </form>`;
    const select = dialog.querySelector('select');
    const status = dialog.querySelector('[role="status"]');
    const apply = dialog.querySelector('[type="submit"]');
    const controller = new AbortController();
    const sources = [];
    const isCurrent = () => dialog.open && getChatHistoryLoad() === history && activeProjectId === projectId;
    dialog.querySelector('[type="button"]').addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () => {
      controller.abort();
      if (projectSourceDialog === dialog) projectSourceDialog = undefined;
      dialog.remove();
      if (!button.hidden && button.isConnected && getChatHistoryLoad() === history) button.focus();
    });
    dialog.querySelector('form').addEventListener('submit', (event) => {
      event.preventDefault();
      if (!isCurrent() || apply.disabled) return;
      projectSource = select.value === '' ? undefined : sources[Number(select.value)];
      updateTokenCounter();
      dialog.close();
    });
    document.body.appendChild(dialog);
    dialog.showModal();

    try {
      const project = await (await apiFetch(`/projects/${encodeURIComponent(projectId)}`, { signal: controller.signal })).json();
      if (!isCurrent()) return;
      const types = [
        ['documents', 'Document', 'title'],
        ['notes', 'Notebook note', 'title'],
        ['files', 'File', 'filename'],
        ['webpages', 'Saved webpage', 'url'],
      ];
      const items = orderedProjectSources(types.flatMap(([kind, type, field]) =>
        (project[kind] || []).map(({ id, [field]: title }) => ({
          project_id: projectId, kind, id, title, type,
          ...project.source_settings?.[kind]?.[id],
        }))));
      for (const [priority, label] of SOURCE_PRIORITY) {
        const groupItems = items.filter((item) => (item.source_priority || 'normal') === priority);
        if (!groupItems.length) continue;
        const group = document.createElement('optgroup');
        group.label = `${label} priority`;
        for (const item of groupItems) {
          const value = String(sources.length);
          sources.push(item);
          const trust = item.source_trusted ? ' · Trusted' : '';
          group.append(new Option(`${item.title} · ${item.type}${trust}`, value));
        }
        select.append(group);
      }
      const selected = sources.findIndex(({ id, kind }) => projectSource?.id === id && projectSource.kind === kind);
      select.value = selected === -1 ? '' : String(selected);
      select.disabled = !sources.length;
      apply.disabled = !sources.length && !projectSource;
      status.textContent = sources.length ? '' : 'Link a source from Projects to use it here.';
    } catch (error) {
      if (!isCurrent()) return;
      status.textContent = error.message || 'Could not load project sources.';
      apply.disabled = !projectSource;
    }
  }

  function openChatFind(button) {
    if (getChatHistoryLoad().status !== 'ready' || findDialog?.open) return;
    const dialog = document.createElement('dialog');
    findDialog = dialog;
    dialog.className = 'file-preview-dialog chat-find-dialog';
    dialog.setAttribute('aria-labelledby', 'chatFindTitle');
    dialog.innerHTML = `
      <h2 id="chatFindTitle">Find in chat</h2>
      <label>Search messages <input type="search" maxlength="200" autofocus></label>
      <label>Show <select>
        <option value="all">All messages</option>
        <option value="pinned">Pinned messages</option>
        <option value="favorite">Favorite messages</option>
      </select></label>
      <p role="status"></p>
      <ol></ol>
      <form method="dialog"><button class="btn-secondary">Close</button></form>`;
    const input = dialog.querySelector('input');
    const filter = dialog.querySelector('select');
    const status = dialog.querySelector('[role="status"]');
    const results = dialog.querySelector('ol');
    let selected;
    function renderMatches() {
      const query = input.value.trim().toLowerCase();
      const label = filter.value;
      results.replaceChildren();
      if (!query && label === 'all') {
        status.textContent = 'Enter text or choose a message filter.';
        return;
      }
      let count = 0;
      for (const [index, message] of getMessages().entries()) {
        if (label !== 'all' && !message.labels?.[label]) continue;
        const text = message.content || '';
        const position = text.toLowerCase().indexOf(query);
        if (position < 0) continue;
        count++;
        if (count > 50) continue;
        const item = document.createElement('li');
        const jump = document.createElement('button');
        jump.type = 'button';
        jump.className = 'btn-secondary';
        const snippet = text.slice(Math.max(0, position - 32), position + query.length + 64).replace(/\s+/g, ' ');
        jump.textContent = `${message.role === 'user' ? 'You' : 'Assistant'} · ${snippet}`;
        jump.addEventListener('click', () => { selected = { id: message.id, index }; dialog.close(); });
        item.append(jump);
        results.append(item);
      }
      // Stabilisation batch 5 (D-STAB5-4): Find searches the loaded
      // messages only — on a long chat, older unloaded pages are not
      // searched. Say so instead of silently narrowing the search.
      const loadedNote = historyTotalCount > getMessages().length
        ? ` Searching the ${getMessages().length} loaded messages — load older messages to search the rest.`
        : '';
      status.textContent = (count > 50 ? `Showing 50 of ${count} matching messages.`
        : `${count} matching message${count === 1 ? '' : 's'}.`) + loadedNote;
    }
    dialog.addEventListener('close', () => {
      if (findDialog === dialog) findDialog = undefined;
      dialog.remove();
      const nodes = [...(elements.messages?.querySelectorAll(':scope > .msg') || [])];
      const target = selected && (selected.id
        ? nodes.find((node) => node.dataset.id === selected.id) : nodes[selected.index]);
      if (target?.isConnected) {
        target.tabIndex = -1;
        target.focus({ preventScroll: true });
        target.scrollIntoView({ block: 'center' });
      } else if (button.isConnected) button.focus();
    });
    input.addEventListener('input', renderMatches);
    filter.addEventListener('change', renderMatches);
    renderMatches();
    document.body.appendChild(dialog);
    dialog.showModal();
  }

  async function openChatInstructions(button) {
    const chatId = getActiveChatId();
    const history = getChatHistoryLoad();
    if (!chatId || history.status !== 'ready' || button.disabled) return;
    const path = `/chats/${encodeURIComponent(chatId)}/instructions`;
    button.disabled = true;
    let saved;
    try {
      saved = await (await apiFetch(path)).json();
    } catch (error) {
      showToast({ type: 'error', title: 'Could not load Chat instructions', message: error.message });
      return;
    } finally {
      button.disabled = false;
    }
    if (!button.isConnected || getChatHistoryLoad() !== history || getActiveChatId() !== chatId) return;

    const dialog = document.createElement('dialog');
    instructionsDialog = dialog;
    dialog.className = 'file-preview-dialog chat-instructions-dialog';
    dialog.setAttribute('aria-labelledby', 'chatInstructionsTitle');
    dialog.innerHTML = `
      <h2 id="chatInstructionsTitle">Chat instructions</h2>
      <p class="settings-hint">Set preferences for future Chat replies in this conversation. Application rules and tool permissions still apply.</p>
      <form>
        <label>Instructions<textarea maxlength="2000" rows="5" autofocus></textarea></label>
        <fieldset data-chat-memory>
          <legend>Saved memory</legend>
          <label><input type="checkbox" name="useSavedMemory" aria-describedby="chatSavedMemoryHelp"> Use saved memory in this conversation</label>
          <p id="chatSavedMemoryHelp" class="settings-hint">Turn this off to keep future Chat replies out of shared memory and skip saved memory or summaries linked to this conversation elsewhere. Your history and saved memories stay stored.</p>
        </fieldset>
        <fieldset data-chat-retention>
          <legend>Archive retention</legend>
          <label>Days before archive review
            <input class="provider-key-input" type="number" name="archiveRetention" min="0" max="3650" step="1"
                   aria-describedby="chatArchiveRetentionHelp">
          </label>
          <p id="chatArchiveRetentionHelp" class="settings-hint">Blank uses the project setting if one exists. Enter 0 to keep this conversation off the review list.</p>
        </fieldset>
        <p role="status"></p>
        <div class="dialog-actions">
          <button type="button" data-reload class="btn-secondary" hidden>Load latest instructions</button>
          <button type="button" data-close class="btn-secondary">Cancel</button>
          <button type="submit" class="btn-primary">Save instructions</button>
        </div>
      </form>`;
    const input = dialog.querySelector('textarea');
    const memorySection = dialog.querySelector('[data-chat-memory]');
    const memory = dialog.querySelector('[name="useSavedMemory"]');
    const retentionSection = dialog.querySelector('[data-chat-retention]');
    const retention = dialog.querySelector('[name="archiveRetention"]');
    const readRetention = () => retention.value === '' ? null : Number(retention.value);
    const status = dialog.querySelector('[role="status"]');
    const save = dialog.querySelector('[type="submit"]');
    const reload = dialog.querySelector('[data-reload]');
    const close = dialog.querySelector('[data-close]');
    input.value = saved.instructions ?? '';
    memorySection.hidden = typeof saved.use_saved_memory !== 'boolean';
    memory.checked = saved.use_saved_memory !== false;
    retentionSection.hidden = !Object.hasOwn(saved, 'archive_retention_days');
    retention.value = saved.archive_retention_days ?? '';
    let pending = false;
    const setPending = (value) => {
      pending = value;
      for (const control of [input, memory, retention, save, reload, close]) control.disabled = value;
    };
    close.addEventListener('click', () => dialog.close());
    dialog.addEventListener('cancel', (event) => { if (pending) event.preventDefault(); });
    dialog.addEventListener('close', () => {
      if (instructionsDialog === dialog) instructionsDialog = undefined;
      dialog.remove();
      if (button.isConnected) button.focus();
    });
    reload.addEventListener('click', async () => {
      const instructionsEdited = input.value !== (saved.instructions ?? '');
      const memoryEdited = !memorySection.hidden && memory.checked !== saved.use_saved_memory;
      const retentionEdited = !retentionSection.hidden && readRetention() !== saved.archive_retention_days;
      setPending(true);
      try {
        saved = await (await apiFetch(path)).json();
        if (!instructionsEdited) input.value = saved.instructions ?? '';
        memorySection.hidden = typeof saved.use_saved_memory !== 'boolean';
        if (!memoryEdited) memory.checked = saved.use_saved_memory !== false;
        retentionSection.hidden = !Object.hasOwn(saved, 'archive_retention_days');
        if (!retentionEdited) retention.value = saved.archive_retention_days ?? '';
        reload.hidden = true;
        status.textContent = 'Loaded the current revision. Your edits are still here.';
      } catch (error) {
        status.textContent = error.message;
      } finally {
        setPending(false);
        input.focus();
      }
    });
    dialog.querySelector('form').addEventListener('submit', async (event) => {
      event.preventDefault();
      if (pending || !reload.hidden) return;
      const changeMemory = !memorySection.hidden && memory.checked !== saved.use_saved_memory;
      const changeRetention = !retentionSection.hidden && readRetention() !== saved.archive_retention_days;
      setPending(true);
      try {
        const response = await apiFetch(path, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            instructions: input.value, expected_instructions: saved.instructions ?? null,
            ...(changeMemory ? {
              use_saved_memory: memory.checked, expected_use_saved_memory: saved.use_saved_memory,
            } : {}),
            ...(changeRetention ? {
              archive_retention_days: readRetention(), expected_archive_retention_days: saved.archive_retention_days,
            } : {}),
          }),
        });
        const preferences = await response.json();
        if (typeof preferences.use_saved_memory === 'boolean' && getActiveChatId() === chatId
            && getChatHistoryLoad() === history) {
          chatUsesSavedMemory = preferences.use_saved_memory;
          updateTokenCounter();
        }
        dialog.close();
        showToast({ type: 'success', title: 'Chat instructions saved' });
      } catch (error) {
        status.textContent = error.message;
        reload.hidden = error.status !== 409;
      } finally {
        setPending(false);
        save.disabled = !reload.hidden;
      }
    });
    document.body.appendChild(dialog);
    dialog.showModal();
  }

  function historyGuardFor(chatId) {
    return chatId && knownHistoryRevision?.chatId === chatId
      ? { expected_history_revision: knownHistoryRevision.revision } : {};
  }

  function openMessageLabels(message, trigger) {
    if (!message.id || !getMessages().includes(message) || messageLabelsDialog?.open) return;
    const dialog = document.createElement('dialog');
    messageLabelsDialog = dialog;
    dialog.className = 'file-preview-dialog chat-history-filter-dialog';
    dialog.setAttribute('aria-labelledby', 'messageLabelsTitle');
    dialog.innerHTML = `
      <h2 id="messageLabelsTitle">Message labels</h2>
      <form>
        <label><input type="checkbox" name="pinned"> Pin message</label>
        <label><input type="checkbox" name="favorite"> Favorite message</label>
        <label>Tags <input name="tags" maxlength="500" placeholder="Separate tags with commas" autofocus></label>
        <p role="status"></p>
        <div>
          <button type="button" data-cancel class="btn-secondary">Cancel</button>
          <button type="submit" class="btn-primary">Save labels</button>
        </div>
      </form>`;
    const form = dialog.querySelector('form');
    const pinned = form.elements.namedItem('pinned');
    const favorite = form.elements.namedItem('favorite');
    const tags = form.elements.namedItem('tags');
    const status = dialog.querySelector('[role="status"]');
    const submit = form.querySelector('[type="submit"]');
    pinned.checked = Boolean(message.labels?.pinned);
    favorite.checked = Boolean(message.labels?.favorite);
    tags.value = (message.labels?.tags || []).join(', ');
    dialog.querySelector('[data-cancel]').addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () => {
      if (messageLabelsDialog === dialog) messageLabelsDialog = undefined;
      dialog.remove();
      if (trigger.isConnected) trigger.focus();
    });
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (submit.disabled) return;
      const values = tags.value.split(',').map((tag) => tag.trim()).filter(Boolean);
      if (values.length > 12 || values.some((tag) => tag.length > 40)) {
        status.textContent = 'Use up to 12 tags, each no longer than 40 characters.';
        return;
      }
      submit.disabled = true;
      try {
        const response = await apiFetch(`/messages/${encodeURIComponent(message.id)}/labels`, {
          method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ pinned: pinned.checked, favorite: favorite.checked, tags: values }),
        });
        message.labels = await response.json();
        if (!dialog.open) return;
        const node = trigger.closest('.msg');
        if (node?.isConnected && getMessages().includes(message)) {
          const replacement = buildMessageNode(message);
          node.replaceWith(replacement);
          dialog.close();
          replacement.querySelector('.msg-more-btn, .labels-msg-btn')?.focus();
        } else dialog.close();
      } catch (error) {
        status.textContent = error.message;
      } finally {
        submit.disabled = false;
      }
    });
    document.body.appendChild(dialog);
    dialog.showModal();
  }

  // P49-UI42: a typed draft is never silently replaced. Suggestion
  // cards, follow-up chips and floating quick actions used to
  // overwrite the composer (and a follow-up chip then sent itself,
  // taking the draft with it). Returns true when the replacement
  // must not happen; the draft stays and the user is told plainly.
  function draftBlocksReplacement(nextText) {
    const input = elements.messageInput;
    if (!input?.value.trim() || input.value === nextText) return false;
    showToast({ type: 'info', title: 'Your draft was kept',
      message: 'Send or clear your draft first, then pick this.' });
    input.focus();
    return true;
  }

  function quoteMessage(message, override) {
    const input = elements.messageInput;
    if (!input || !getMessages().includes(message)) return;
    const text = (override ?? message.content)?.trim();
    if (!text) { showToast({ type: 'info', title: 'Nothing to quote' }); return; }
    const quote = getSetting('quoteStyle') === 'plain' ? text
      : text.split('\n').map((line) => `> ${line}`).join('\n');
    const separator = input.value ? '\n\n' : '';
    if (input.value.length + separator.length + quote.length + 2 > 100_000) {
      showToast({ type: 'info', title: 'The quote would exceed the message limit' });
      return;
    }
    // FIX36-A: undoable append — Ctrl+Z removes the quote and
    // keeps the draft that was there before it.
    replaceTextareaRange(input, input.value.length, input.value.length,
      `${separator}${quote}\n\n`);
    autoResizeTextarea();
  }

  async function copyMessageLink(message) {
    const chatId = getActiveChatId();
    if (!/^[a-f0-9]{12}$/.test(chatId) || !/^[a-f0-9]{12}$/.test(message.id)) {
      showToast({ type: 'info', title: 'This message has no link yet', message: 'Saved messages get links.' });
      return;
    }
    const url = new URL(window.location.pathname, window.location.origin);
    url.hash = `chat=${chatId}&message=${message.id}`;
    try {
      await copyTextToClipboard(url.href);
      showToast({ type: 'success', title: 'Message link copied', message: 'Opening the link requires access to this Sangam backend.' });
    } catch {
      showToast({ type: 'error', title: 'Could not copy the message link' });
    }
  }

  function exportMessage(message, override) {
    const text = override ?? message.content ?? '';
    if (!text.trim()) { showToast({ type: 'info', title: 'Nothing to download' }); return; }
    const url = URL.createObjectURL(new Blob([text], { type: 'text/markdown;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `sangam-message-${/^[a-f0-9]{12}$/.test(message.id) ? message.id : 'draft'}.md`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function focusMessage(messageId) {
    if (!/^[a-f0-9]{12}$/.test(messageId)) return false;
    const node = elements.messages?.querySelector(`[data-id="${messageId}"]`);
    if (!node) return false;
    node.tabIndex = -1;
    node.focus({ preventScroll: true });
    node.scrollIntoView({ block: 'center' });
    return true;
  }

  function promptOptions(prompt) {
    const mediaIds = prompt?.media_ids || prompt?.media?.map(({ id }) => id) || [];
    return {
      fileIds: prompt?.file_ids?.slice(0, 10) || [],
      mediaIds: mediaIds.slice(0, 10),
      requireImageInput: Boolean(prompt?.media?.some(({ requires_vision }) => requires_vision)),
      webSearch: prompt?.webSearch,
      allowTools: prompt?.allowTools,
      toolNames: readModelToolSelection(prompt?.toolNames),
    };
  }

  function clearHistoryConflictAction() {
    const retry = elements.retryBtn;
    if (!retry?.hasAttribute('data-load-latest')) return;
    retry.removeAttribute('data-load-latest');
    retry.textContent = 'Retry';
  }

  function needsLatestHistory() {
    return Boolean(elements.retryBtn?.hasAttribute('data-load-latest'));
  }

  function showHistoryConflict(message, prompt, files, toolPolicy) {
    const error = elements.errorState;
    if (error) {
      error.querySelector('strong').textContent = 'Conversation changed';
      error.querySelector('p').textContent = message;
      const detail = error.querySelector('.error-detail');
      if (detail) detail.textContent = '';
      error.classList.remove('hidden');
    }
    const retry = elements.retryBtn;
    if (retry) {
      retry.setAttribute('data-load-latest', '');
      retry.textContent = 'Load latest conversation';
    }
    const input = elements.messageInput;
    if ((prompt || files?.length) && input && !input.value && !getAttachedFiles().length) {
      input.value = prompt || '';
      if (toolPolicy) restoreDraftReplyOptions(toolPolicy);
      setAttachedFiles(files || []);
      renderFileChips();
      autoResizeTextarea();
    }
    scrollToBottom(true);
  }

  function renderWorkspaceModels() {
    const picker = elements.modelPicker;
    if (!picker) return;
    const model = getWorkspaceModel();
    if (!workspaceModelId && model && getChatHistoryLoad().status === 'ready') setWorkspaceModelId(model.id);
    picker.disabled = getChatHistoryLoad().status === 'loading';
    syncModelPicker?.();
    updateSendAvailability();
    workspaceTune?.syncModel();
    syncWorkspaceTaskMode();
    updateTokenCounter();
  }

  function setWorkspaceModelId(modelId) {
    if (workspaceModelId === modelId) return;
    workspaceModelId = modelId;
    // FIX2-CHAT: a local model picked in a chat tab warms like the
    // pinned picker — the first message must not pay its cold load.
    warmLocalModel(getModels().find((item) => item.id === modelId));
    onModelChange(modelId);
    syncModelPicker?.();
    updateSendAvailability();
    workspaceTune?.syncModel();
    syncWorkspaceTaskMode();
    updateTokenCounter();
  }

  function updateWebSearchControl() {
    if (!elements.webSearch) return;
    elements.webSearch.disabled = getSetting('webSearchEnabled') === false;
    elements.webSearch.checked = !elements.webSearch.disabled && getWebSearchEnabled();
  }

  function syncWorkspaceTaskMode() {
    const select = elements.taskMode;
    if (!select) return;
    const model = getWorkspaceModel();
    const previous = effectiveTaskMode;
    for (const option of select.options) {
      const reason = modeUnavailableReason(option.value, model ?? null);
      option.disabled = Boolean(reason);
      option.title = reason;
    }
    const requestedModeUnavailable = modeUnavailableReason(requestedTaskMode, model ?? null);
    effectiveTaskMode = requestedModeUnavailable ? 'chat' : requestedTaskMode;
    select.value = effectiveTaskMode;
    if (elements.taskModeStatus) {
      elements.taskModeStatus.hidden = !requestedModeUnavailable;
      elements.taskModeStatus.textContent = requestedModeUnavailable ? `Using Chat. ${requestedModeUnavailable}` : '';
    }
    workspaceTune?.applyModePreset?.(select.value);
    if (effectiveTaskMode !== previous) setWebSearchEnabled(effectiveTaskMode === 'research');
  }

  function setWorkspaceTaskMode(mode) {
    if (!isChatPreset(mode) || !elements.taskMode) return;
    requestedTaskMode = mode;
    syncWorkspaceTaskMode();
    onTaskModeChange?.(mode);
  }

  function updateWorkspaceToolControl() {
    if (isPinned) return syncPinnedToolControl();
    if (!elements.toolControl) return;
    const available = workspaceToolsAvailable();
    if (!available && document.activeElement === elements.disableTools) elements.modelPicker?.focus();
    elements.toolControl.hidden = !available;
    elements.disableTools.disabled = !available;
    syncWorkspaceToolSelection?.();
  }

  function workspaceToolsAvailable() {
    return projectAllowsModelTools && modelSupportsChatTools(getWorkspaceModel(), composerReasoningEffort());
  }

  function composerReasoningEffort() {
    return workspaceTune?.read().effort ?? getReasoningEffort();
  }

  function skipModelToolsForDraft() {
    return isPinned ? getModelToolsSkipped() : Boolean(elements.disableTools?.checked);
  }

  function toolNamesForDraft() {
    return isPinned ? getModelToolSelection() : workspaceToolSelection;
  }

  function draftReplyOptions() {
    return {
      webSearch: isPinned ? isToolEnabled('web_search') : getWebSearchEnabled(),
      skipModelTools: skipModelToolsForDraft(),
      toolNames: toolNamesForDraft(),
    };
  }

  function restoreDraftReplyOptions(draft) {
    const selection = draft?.toolNames ?? null;
    if (isPinned) {
      if (typeof draft?.webSearch === 'boolean') setToolEnabled('web_search', draft.webSearch);
      setToolEnabled('skip_model_tools', draft?.skipModelTools);
      setModelToolSelection(selection);
    } else {
      setWebSearchEnabled(draft?.webSearch ?? elements.taskMode?.value === 'research');
      if (elements.disableTools) elements.disableTools.checked = Boolean(draft?.skipModelTools);
      workspaceToolSelection = selection;
      syncWorkspaceToolSelection?.();
    }
    // P39-CHATFIX
    // inside More after init — resync the dot/aria so an active
    // option is never hidden silently.
    syncComposerMoreDot?.();
  }

  function toggleWebSearch() {
    if (getSetting('webSearchEnabled') === false) return null;
    const enabled = !getWebSearchEnabled();
    setWebSearchEnabled(enabled);
    return enabled;
  }

  // P50-UI43: message-row prefs, CSS-applied.
  function syncMessageActionPrefs(container) {
    container.dataset.messageActions =
      ['always', 'hover'].includes(getSetting('messageActionsVisibility'))
        ? getSetting('messageActionsVisibility') : 'latest';
    container.dataset.messageActionLabels =
      getSetting('messageActionLabels') === 'icons' ? 'icons' : 'words';
  }

  /**
   * Set unified send/stop button visual state.
   * - idle:       accent bg, ▲ send-arrow (sendBtn visible, stopBtn hidden)
   * - generating: red bg, ⏹ stop icon   (stopBtn visible, sendBtn hidden)
   *
   * Uses TWO separate buttons and toggles visibility — eliminates all
   * CSS-cascade issues, transition blending, and class-toggling bugs.
   */
  function setSendButtonState(generating) {
    const { sendBtn, stopBtn } = elements;
    // P51B98-C: generation hides Continue/Regenerate (CSS), so a
    // keyboard activation dropped focus to <body> for the whole
    // reply. Hand it to the box first, like Retry (FIX35-A).
    const active = document.activeElement;
    if (generating && active && elements.messages?.contains(active)
        && active.matches('.continue-reply-btn, .regenerate-btn')
        && (window.matchMedia('(pointer: fine)').matches
          || active.matches(':focus-visible'))) {
      elements.messageInput?.focus({ preventScroll: true });
    }
    elements.messages?.toggleAttribute('data-generating', generating);
    // P47-UI40: append-path sends never re-render the list, so keep
    // the quiet-actions mode synced here too.
    if (elements.messages) syncMessageActionPrefs(elements.messages);
    if (elements.retryBtn) {
      // FIX35-A: disabling the focused Retry dropped focus to
      // <body> for the whole reply; hand it to the box first.
      if (generating && document.activeElement === elements.retryBtn
          && window.matchMedia('(pointer: fine)').matches) {
        elements.messageInput?.focus({ preventScroll: true });
      }
      elements.retryBtn.disabled = generating;
    }
    syncReplyMediaControl(getWorkspaceModel());
    updateSendAvailability();
    if (!sendBtn || !stopBtn) return;
    stopBtn.disabled = false;
    stopBtn.setAttribute('aria-label', 'Stop generating');
    stopBtn.title = 'Stop generating';

    if (generating) {
      hideFollowupChips();
      sendStarting = false;
      // P38-COMPOSER
      // page body; hand it to the message box so typing continues.
      const refocus = document.activeElement === sendBtn;
      stopBtn.classList.remove('hidden');
      // FIX34-A: sync decides Send visibility — hidden while the
      // box is empty, shown as Queue beside Stop once words exist.
      syncComposerSendState();
      if (refocus && sendBtn.classList.contains('hidden')) {
        elements.messageInput?.focus({ preventScroll: true });
      }
      if (isPinned) document.title = 'Generating… — Sangam';
    } else {
      const refocus = document.activeElement === stopBtn;
      stopBtn.classList.add('hidden');
      syncComposerSendState();
      if (refocus) elements.messageInput?.focus({ preventScroll: true });
      // P51-UI44: follow-up chips after the reply, not only on reopen.
      if (getActiveChatId()) void loadFollowupChips(getActiveChatId());
      if (isPinned) {
        const chat = getChats?.().find((c) => c.id === getActiveChatId());
        document.title = getSetting('displayChatTitleInTab') !== false && chat?.title
          ? `${chat.title} — Sangam` : 'Sangam — your all-in-one AI workspace';
        onReplyFinished();
      }
    }
  }

  // Q1-CALM: no model connected is ONE calm message (the setup panel,
  // its banner, or — once setup is dismissed — the welcome card), not
  // the same refusal repeated in the banner, hero card, model chip,
  // placeholder, offline line and a toast. The composer stays fully
  // usable: a beginner can type and their draft is saved before any
  // provider exists (the long refusal placeholder also wrapped and
  // grew the composer past its 131px desktop height). Send stays
  // clickable and explains plainly, keeping the draft (handleSend).
  function updateSendAvailability() {
    if (!elements.sendBtn) return;
    elements.sendBtn.disabled = getChatHistoryLoad().status !== 'ready' || needsLatestHistory();
    syncComposerSendState();
  }

  // P38-COMPOSER
  // empty and nothing is attached, lit when there is something to
  // send. It stays clickable: a click on the
  // quiet button puts the cursor in the box, and with words typed
  // but no model connected it still explains plainly (Q1-CALM).
  function syncComposerSendState() {
    const btn = elements.sendBtn;
    if (!btn) return;
    const hasText = Boolean(elements.messageInput?.value.trim());
    const empty = !hasText && getAttachedFiles().length === 0;
    btn.dataset.empty = String(empty);
    // FIX34-A: while a reply streams, Send used to vanish and only
    // Stop remained — queueing a follow-up needed Enter (desktop)
    // or Shift+Enter (phone, where Enter is a new line), with no
    // tappable control at all. Once words exist, Send sits beside
    // Stop as Queue; the meta flex absorbs its width, so no other
    // control moves and the composer height is unchanged.
    const generating = getIsGenerating();
    const queueing = generating && hasText;
    // FIX35-A: with a chip/source attached, Enter/click cannot queue
    // (attachments belong to the next turn) — the button used to
    // promise "Queue message" and then refuse. Name the truth.
    const attachmentsWait = queueing
      && (getAttachedFiles().length > 0 || Boolean(projectSource));
    // FIX35-A: send-start (lazy chunks, routing, upload wait) can
    // take seconds on a cold laptop; the button looked idle, so a
    // second Enter/typing merged into the sent words. Say Sending.
    const sending = sendStarting && !generating;
    btn.dataset.sending = String(sending);
    btn.classList.toggle('hidden', generating && !hasText);
    if (btn.classList.contains('hidden') && document.activeElement === btn) {
      elements.messageInput?.focus({ preventScroll: true });
    }
    // Not aria-disabled: that reads as unclickable to automation and
    // some assistive tech, but the quiet button must stay clickable
    // to move focus into the box. The name says the truth instead.
    const label = sending ? 'Sending…'
      : attachmentsWait ? 'Wait for this reply to send attachments'
      : queueing ? 'Queue message — sends after this reply'
      : empty ? 'Send message — type something first' : t('send');
    btn.setAttribute('aria-label', label);
    btn.title = label;
  }

  // P38-COMPOSER
  // reach — your own placeholder words and a send-key hint that
  // matches the real setting and screen width (the old title always
  // claimed Ctrl+Enter, and workspace chats had no hint at all).
  // Size/tint/density/radius/buttons ride body[data-pref-*] CSS.
  function syncComposerPrefs() {
    const input = elements.messageInput;
    if (!input) return;
    const custom = String(getSetting('composerPlaceholder') || '').trim().slice(0, 80);
    if (custom) input.placeholder = custom;
    else input.placeholder = t('message_sangam');
    const pref = getSetting('composerSendKey');
    const narrow = window.innerWidth <= 900;
    const hint = pref === 'modifier'
      ? 'Ctrl+Enter or Command+Enter to send. Enter makes a new line.'
      : pref === 'enter' || !narrow
        ? 'Enter to send. Shift+Enter makes a new line.'
        : 'Shift+Enter to send. Enter makes a new line.';
    input.title = hint;
    input.setAttribute('enterkeyhint',
      pref === 'modifier' || (pref === 'auto' && narrow) ? 'enter' : 'send');
    resizeComposerInput();
    syncComposerSendState();
  }

  /**
   * Phase-aware response status helper.
   * Updates the assistant message node with the current response phase.
   * (Implementation lives in message_view.js: setThinkingPhase et al.)
   */
  // Stabilisation batch 5 (D-STAB5-4): the history read is paged, so the
  // chat opens on the latest 200 messages and older pages load only when
  // the user asks. The button appears only when the server says older
  // messages exist; stubbed responses without pagination fields never
  // show it. No auto-paging: loading every page on open would re-fetch
  // the whole history in 200-row slices and defeat the fix.
  function renderLoadOlderButton() {
    if (!elements.messages) return;
    if (!historyHasMore || !getActiveChatId()) {
      loadOlderButton?.remove();
      loadOlderButton = undefined;
      return;
    }
    if (!loadOlderButton) {
      loadOlderButton = document.createElement('button');
      loadOlderButton.type = 'button';
      loadOlderButton.className = 'btn-secondary load-older-btn';
      loadOlderButton.addEventListener('click', () => void loadOlderMessages());
      elements.messages.before(loadOlderButton);
    }
    const loaded = getMessages().length;
    const remaining = historyTotalCount > loaded ? historyTotalCount - loaded : null;
    loadOlderButton.disabled = historyLoadingOlder;
    loadOlderButton.textContent = historyLoadingOlder
      ? 'Loading older messages…'
      : remaining === null ? 'Load older messages' : `Load older messages (${remaining} more)`;
  }

  async function loadOlderMessages() {
    const chatId = getActiveChatId();
    const history = getChatHistoryLoad();
    if (!chatId || history.status !== 'ready' || !historyHasMore || historyLoadingOlder) return;
    const oldest = getMessages()[0];
    if (!oldest?.id) return;
    const scrollEl = elements.chatScroll;
    const oldHeight = scrollEl?.scrollHeight || 0;
    const oldTop = scrollEl?.scrollTop || 0;
    historyLoadingOlder = true;
    renderLoadOlderButton();
    try {
      const res = await apiFetch(
        `/chats/${encodeURIComponent(chatId)}?limit=200&before=${encodeURIComponent(oldest.id)}`,
      );
      const page = await res.json();
      if (getActiveChatId() !== chatId || getChatHistoryLoad() !== history) return;
      const older = Array.isArray(page.messages) ? page.messages : [];
      // The page's history_revision is the FULL-history revision, so it
      // keeps the send guard fresh exactly as the first page does.
      if (page.history_revision !== undefined) knownHistoryRevision = { chatId, revision: page.history_revision };
      setMessages([...older, ...getMessages()]);
      historyTotalCount = Number.isInteger(page.message_count) ? page.message_count : historyTotalCount;
      historyHasMore = page.has_more === true;
      renderMessages();
      renderLoadOlderButton();
      if (scrollEl) scrollEl.scrollTop = oldTop + (scrollEl.scrollHeight - oldHeight);
    } catch (error) {
      if (getActiveChatId() === chatId && getChatHistoryLoad() === history) {
        showToast({ type: 'error', title: 'Could not load older messages',
          message: error?.message || 'Try again in a moment.' });
      }
    } finally {
      historyLoadingOlder = false;
      renderLoadOlderButton();
    }
  }

  function renderMessages() {
    releaseInlineChatAudio(findRoot());
    const messages = getMessages();
    const container = elements.messages;
    if (!container) return;
    syncMessageActionPrefs(container);

    const history = document.createDocumentFragment();
    for (const message of messages) history.append(buildMessageNode(message));
    container.replaceChildren(history);

    autoscroll?.resetFollow();
  }

  async function showAttachmentPreview(file, trigger) {
    if (document.getElementById('attachmentPreview')) return;
    const dialog = document.createElement('dialog');
    const editing = Boolean(file.transcript);
    const history = getChatHistoryLoad();
    dialog.id = 'attachmentPreview';
    dialog.className = 'file-preview-dialog';
    dialog.setAttribute('aria-labelledby', 'attachmentPreviewTitle');
    dialog.innerHTML = `
      <h2 id="attachmentPreviewTitle"></h2>
      ${editing ? `
        <p class="settings-hint" id="attachmentTranscriptHint">The edited transcript is included as message text when you send.</p>
        <form data-transcript-form>
          <label for="attachmentTranscript">Transcript</label>
          <textarea id="attachmentTranscript" class="provider-key-input" aria-describedby="attachmentTranscriptHint" rows="8" required autofocus></textarea>
          <div class="transcript-actions">
            <button type="button" class="btn-secondary" data-cancel-transcript>Cancel</button>
            <button type="submit" class="btn">Apply edits</button>
          </div>
        </form>` : `
        <p class="settings-hint" data-preview-status role="status">Reading preview…</p>
        <pre data-preview-content hidden></pre>
        <form method="dialog"><button class="btn-secondary" autofocus>Close preview</button></form>`}`;
    dialog.querySelector('h2').textContent = file.name;
    attachmentPreviewDialog = dialog;
    dialog.addEventListener('close', () => {
      if (attachmentPreviewDialog === dialog) attachmentPreviewDialog = undefined;
      dialog.remove();
      if (getChatHistoryLoad() !== history) return;
      // FIX34-A: an upload finishing while the preview is open
      // rebuilds the chips, disconnecting the trigger; the
      // replacement lookup was editing-only, so a plain preview
      // dropped focus to the composer instead of its chip.
      const replacement = elements.fileChips?.querySelector(
        `[data-file-draft-id="${CSS.escape(file.localId)}"] .file-chip-preview`,
      );
      (trigger.isConnected ? trigger : replacement || elements.messageInput)?.focus();
    }, { once: true });
    if (editing) {
      const form = dialog.querySelector('form');
      const input = form.querySelector('textarea');
      input.maxLength = MAX_CHAT_PROMPT_LENGTH;
      input.value = file.transcript;
      form.querySelector('[data-cancel-transcript]').addEventListener('click', () => dialog.close());
      input.addEventListener('input', () => input.setCustomValidity(''));
      form.addEventListener('submit', (event) => {
        event.preventDefault();
        const files = getAttachedFiles();
        if (getChatHistoryLoad() !== history || !files.includes(file)) {
          dialog.close();
          return;
        }
        const transcript = input.value.trim();
        const updated = files.map((item) => item === file ? { ...file, transcript } : item);
        const combined = composePrompt(elements.messageInput.value.trim(), updated);
        const error = !transcript ? 'Enter transcript text or remove the attachment from Chat.'
          : combined.length > MAX_CHAT_PROMPT_LENGTH ? 'Shorten the transcript to fit the message limit.' : '';
        if (error) {
          input.setCustomValidity(error);
          input.reportValidity();
          return;
        }
        setAttachedFiles(updated);
        renderFileChips();
        dialog.close();
      });
    }
    document.body.appendChild(dialog);
    dialog.showModal();
    if (editing) return;
    const status = dialog.querySelector('[data-preview-status]');
    try {
      const text = file.previewBlob ? await file.previewBlob.text() : file.previewText;
      if (!dialog.open) return;
      const content = dialog.querySelector('[data-preview-content]');
      content.textContent = text;
      content.hidden = !text;
      status.textContent = file.previewText ? 'Excerpt from extracted document text.'
        : text ? (file.previewTruncated ? 'Showing the first 4 KB.' : 'Text preview.') : 'This file is empty.';
    } catch {
      if (dialog.open) status.textContent = 'The local file preview could not be read.';
    }
  }

  /**
   * Render attached-file chips above the composer.
   */
  function renderFileChips() {
    syncWorkspaceDraft();
    syncComposerSendState();
    updateTokenCounter();
    const container = elements.fileChips;
    if (!container) return;

    const files = getAttachedFiles();
    // FIX30-A: re-rendering chips on upload state changes dropped
    // focused chip buttons to <body>; restore focus after rebuild.
    const focusedChip = container.contains(document.activeElement)
      ? document.activeElement.closest?.('.file-chip') : null;
    const focusedChipId = focusedChip?.dataset.fileDraftId;
    const focusedChipBtn = focusedChip
      ? [...document.activeElement.classList].find((c) => c.startsWith('file-chip-')) : null;
    container.innerHTML = '';

    files.forEach((f, index) => {
      const info = FILE_ICON_MAP[f.ext] || { icon: f.isAudio ? 'fa-file-audio' : 'fa-file', color: '#9AA1AC' };
      const chip = document.createElement('div');
      chip.className = 'file-chip';
      chip.dataset.fileDraftId = f.localId;
      const storedImageId = f.uploadedImage?.id || (f.imageUrl && /^[a-f0-9]{12}$/.test(f.mediaId) ? f.mediaId : null);
      const thumb = storedImageId
        ? '<img class="file-chip-thumb" alt="">'
        : f.imageUrl
        ? `<img class="file-chip-thumb" src="${escapeHtml(f.imageUrl)}" alt="">`
        : `<span class="file-chip-icon" style="background:${info.color}">${f.uploading && f.queued ? '<i class="fa-solid fa-clock" aria-hidden="true"></i>' : f.uploading ? '<span class="sg-inline-loader" aria-hidden="true"></span>' : `<i class="fa-solid ${info.icon}" aria-hidden="true"></i>`}</span>`;
      chip.innerHTML = `
        ${thumb}
        <span class="file-chip-info">
          <span class="file-chip-name">${escapeHtml(f.name)}</span>
          <span class="file-chip-size">${f.uploading ? (f.isAudio ? 'Transcribing…' : f.queued ? 'Waiting to upload…' : 'Uploading…') : formatBytes(f.size)}</span>
        </span>
        <button type="button" class="file-chip-remove" aria-label="Remove ${escapeHtml(f.name)}" title="Remove ${escapeHtml(f.name)}"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>
      `;

      const removeButton = chip.querySelector('.file-chip-remove');
      if (f.audioFile && !f.uploading) {
        const transcribe = document.createElement('button');
        transcribe.type = 'button';
        transcribe.className = 'btn-secondary btn-sm';
        transcribe.textContent = 'Transcribe';
        transcribe.setAttribute('aria-label', `Transcribe ${f.name}`);
        transcribe.title = 'Use the configured speech-to-text service';
        transcribe.addEventListener('click', () => transcribeAttachment(f));
        chip.insertBefore(transcribe, removeButton);
      }
      if (f.previewBlob || f.previewText || f.transcript) {
        const previewButton = document.createElement('button');
        previewButton.type = 'button';
        previewButton.className = 'file-chip-name file-chip-preview';
        previewButton.textContent = f.name;
        previewButton.setAttribute('aria-label', f.transcript ? `Edit transcript for ${f.name}` : `Preview ${f.name}`);
        previewButton.setAttribute('aria-haspopup', 'dialog');
        previewButton.addEventListener('click', () => showAttachmentPreview(f, previewButton));
        chip.querySelector('.file-chip-name').replaceWith(previewButton);
      }
      removeButton.setAttribute('aria-label', `Remove ${f.name}`);
      removeButton.addEventListener('click', () => {
        const updated = getAttachedFiles().filter((x) => x.localId !== f.localId);
        setAttachedFiles(updated);
        renderFileChips();
        const buttons = container.querySelectorAll('.file-chip-remove');
        (buttons[Math.min(index, buttons.length - 1)] || elements.messageInput)?.focus();
      });

      container.appendChild(chip);
      if (storedImageId) loadChatImage(chip.querySelector('.file-chip-thumb'), storedImageId);
    });
    if (focusedChipId) {
      const chip = container.querySelector(
        `[data-file-draft-id="${CSS.escape(focusedChipId)}"]`);
      const target = (focusedChipBtn && chip?.querySelector(`.${focusedChipBtn}`))
        || chip?.querySelector('.file-chip-remove');
      (target || elements.messageInput)?.focus();
    }
    // FIX30-A: arrows walk the chip strip (FIX29-A pattern).
    if (!container.dataset.arrowWalk) {
      container.dataset.arrowWalk = '1';
      container.addEventListener('keydown', (event) => {
        if (!['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(event.key)) return;
        const buttons = [...container.querySelectorAll('button')]
          .filter((el) => el.offsetParent);
        const index = buttons.indexOf(event.target.closest?.('button'));
        if (index < 0 || !buttons.length) return;
        event.preventDefault();
        const next = event.key === 'Home' ? 0
          : event.key === 'End' ? buttons.length - 1
          : (index + (event.key === 'ArrowRight' ? 1 : -1) + buttons.length)
            % buttons.length;
        buttons[next].focus();
        buttons[next].scrollIntoView({ block: 'nearest', inline: 'nearest' });
      });
    }
  }

  /**
   * P3-28 (#31 open-notebook, ADAPT): notebook source picker.
   * A small panel above the composer: pick a notebook, then check
   * exactly which of its sources this chat may use. Unchecked sources
   * (and sources already `excluded` in the notebook) are dropped from
   * the turn's RAG before retrieval. The panel is created lazily and
   * reuses existing control classes; state lives in
   * `chatNotebookPicker` and is read when the stream body is built.
   */
  function updateSourcesButton() {
    const btn = elements.sourcesBtn;
    if (!btn) return;
    const { notebookId, excludedSourceIds } = chatNotebookPicker;
    btn.setAttribute('aria-expanded', String(Boolean(chatNotebookPickerPanel && !chatNotebookPickerPanel.hidden)));
    const scopedFolders = chatWatchedScope?.length || 0;
    btn.title = chatAttachedNoteIds.length
      ? `Knowledge sources — ${chatAttachedNoteIds.length} ${chatAttachedNoteIds.length === 1 ? 'note' : 'notes'} attached to the next message`
      : scopedFolders
      ? `Knowledge sources — this question may use ${scopedFolders} watched ${scopedFolders === 1 ? 'folder' : 'folders'}${notebookId ? ' plus the picked notebook' : ''}`
      : notebookId
        ? `Notebook sources — ${excludedSourceIds.length} ${excludedSourceIds.length === 1 ? 'source' : 'sources'} excluded from this chat`
        : 'Knowledge sources — choose which notebook and watched-folder sources this question may use';
    // FIX18-CONTENT: the count/scope was title-only; the name says it.
    btn.setAttribute('aria-label', btn.title);
    btn.style.setProperty('--sources-excluded',
      excludedSourceIds.length || scopedFolders ? '#D97757' : 'transparent');
  }

  // P4-G1 (G-17, D-P4G1-6): offline boundary line. Renders only
  // from a resolved reachability probe (the providers signal, fed by
  // GET /providers) plus the configured-provider list; any failure
  // hides the line instead of guessing an offline state.
  async function refreshOfflineBoundary(reachable) {
    const line = elements.offlineBoundaryLine;
    if (!line) return;
    const seq = ++offlineBoundarySeq;
    try {
      if (!configuredProvidersCache
          || Date.now() - configuredProvidersCache.at > 15000) {
        const promise = apiFetch('/settings/providers').then((r) => r.json());
        configuredProvidersCache = { at: Date.now(), promise };
        promise.catch(() => {
          if (configuredProvidersCache?.promise === promise) {
            configuredProvidersCache = null;
          }
        });
      }
      const configured = await configuredProvidersCache.promise;
      if (seq !== offlineBoundarySeq || !line.isConnected) return;
      // Q1-CALM: with zero models the setup/welcome message already
      // says it once — this line would repeat it inside the composer
      // and grow it past 131px. It still speaks when models exist
      // but a configured provider is unreachable (different news).
      const text = getModels().length === 0 ? null : offlineBoundaryText(
        Array.isArray(configured) ? configured : [], reachable, getModels());
      line.textContent = text || '';
      line.hidden = !text;
    } catch {
      if (seq === offlineBoundarySeq && line.isConnected) line.hidden = true;
    }
  }

  async function reprobeOfflineBoundary() {
    const line = elements.offlineBoundaryLine;
    if (!line) return;
    try {
      const reachable = await (await apiFetch('/providers')).json();
      if (Array.isArray(reachable)) await refreshOfflineBoundary(reachable);
    } catch {
      // Backend itself unreachable: the backend-down state owns that
      // message; naming providers here would be a guess.
      line.hidden = true;
    }
  }

  function closeNotebookSourcePicker() {
    notebookPickerSeq += 1;
    if (chatNotebookPickerPanel) chatNotebookPickerPanel.hidden = true;
    updateSourcesButton();
  }

  // FIX23-UI: one composer surface at a time. Sources, More and the
  // model menu each floated independently, so all three could stack
  // over the chat (measured 1440px: sources 462,483 786x300 under
  // More 736,389 320x393 under model 474,342 360x440) and Escape
  // closed only Sources, stealing focus under the remaining menus.
  function closeComposerMore() {
    composerMoreOpen = false;
    if (elements.composerMore) elements.composerMore.hidden = true;
    elements.composerMoreBtn?.setAttribute('aria-expanded', 'false');
  }

  async function renderNotebookPickerSources(panel, notebookId) {
    const box = panel.querySelector('[data-nb-picker-sources]');
    if (!box) return;
    box.innerHTML = '<p class="settings-hint">Loading sources…</p>';
    try {
      const data = await (await apiFetch(`/notebooks/${encodeURIComponent(notebookId)}/sources`)).json();
      const sources = data.sources || [];
      if (!panel.isConnected) return;
      if (!sources.length) {
        box.innerHTML = '<p class="settings-hint">This notebook has no sources yet — add some in Knowledge → Notebooks.</p>';
        return;
      }
      box.innerHTML = sources.map((s) => {
        const alreadyExcluded = s.context_mode === 'excluded';
        const unchecked = chatNotebookPicker.excludedSourceIds.includes(s.id);
        return `<label class="settings-hint" style="display:flex;gap:var(--space-4);align-items:center;">
          <input type="checkbox" data-nb-picker-source="${escapeHtml(s.id)}"
            ${alreadyExcluded || unchecked ? '' : 'checked'}
            ${alreadyExcluded ? 'disabled' : ''}
            aria-label="Include source ${escapeHtml(s.ref)}">
          <span class="kn-chip">${escapeHtml(s.kind)}</span>
          <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(s.ref)}</span>
          ${alreadyExcluded ? '<span>(excluded in notebook)</span>' : ''}
        </label>`;
      }).join('');
      box.querySelectorAll('[data-nb-picker-source]').forEach((checkbox) => {
        checkbox.addEventListener('change', () => {
          const id = checkbox.dataset.nbPickerSource;
          const excluded = new Set(chatNotebookPicker.excludedSourceIds);
          if (checkbox.checked) excluded.delete(id);
          else excluded.add(id);
          chatNotebookPicker.excludedSourceIds = [...excluded];
          updateSourcesButton();
        });
      });
    } catch {
      if (panel.isConnected) box.innerHTML = '<p class="settings-hint">Could not load sources.</p>';
    }
  }

  // P4-G1 (G-08): watched-folder checkboxes in the same Sources
  // panel. Ticking is the allow-list (D-P4G1-1); unticking the last
  // folder returns to unscoped.
  async function renderWatchedPickerSources(panel) {
    const box = panel.querySelector('[data-watched-picker-sources]');
    if (!box) return;
    box.innerHTML = '<p class="settings-hint">Loading watched folders…</p>';
    try {
      const data = await (await apiFetch('/knowledge/watched-folders')).json();
      const folders = data.sources || [];
      if (!panel.isConnected) return;
      if (!folders.length) {
        box.innerHTML = '<p class="settings-hint">No watched folders yet — add one in Knowledge → Watched folders.</p>';
        return;
      }
      box.innerHTML = folders.map((folder) => {
        const name = folder.name || folder.path || folder.id;
        const ticked = chatWatchedScope?.includes(folder.id);
        const count = Number.isSafeInteger(folder.files_count)
          ? ` (${folder.files_count} file${folder.files_count === 1 ? '' : 's'})` : '';
        return `<label class="settings-hint" style="display:flex;gap:var(--space-4);align-items:center;">
          <input type="checkbox" data-watched-picker-source="${escapeHtml(folder.id)}"
            ${ticked ? 'checked' : ''}
            aria-label="Use watched folder ${escapeHtml(name)} for this question">
          <span class="kn-chip">watched</span>
          <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(name)}${escapeHtml(count)}</span>
          ${folder.enabled === false ? '<span>(sync off)</span>' : ''}
        </label>`;
      }).join('');
      box.querySelectorAll('[data-watched-picker-source]').forEach((checkbox) => {
        checkbox.addEventListener('change', () => {
          const ticked = new Set(chatWatchedScope || []);
          if (checkbox.checked) ticked.add(checkbox.dataset.watchedPickerSource);
          else ticked.delete(checkbox.dataset.watchedPickerSource);
          chatWatchedScope = ticked.size ? [...ticked] : null;
          updateSourcesButton();
        });
      });
    } catch {
      if (panel.isConnected) {
        box.innerHTML = '<p class="settings-hint">Could not load watched folders.</p>';
      }
    }
  }

  // P7-11: attach-note checkboxes in the Sources panel.
  // P15-CAPABILITY
  // the 100 most recent notes with no way to older ones. Ticked
  // notes stay ticked across searches/pages (ids are the state).
  async function renderNotePickerNotes(panel) {
    const box = panel.querySelector('[data-note-picker-notes]');
    if (!box) return;
    box.innerHTML = `
      <input type="search" class="provider-key-input" data-note-picker-search
        placeholder="Search notes by title or words inside…"
        aria-label="Search notes" maxlength="200">
      <div data-note-picker-list><p class="settings-hint">Loading notes…</p></div>
      <button type="button" class="btn-secondary btn-sm" data-note-picker-more hidden>Load more notes</button>
      <span class="settings-hint" data-note-picker-status role="status"></span>`;
    const searchInput = box.querySelector('[data-note-picker-search]');
    const list = box.querySelector('[data-note-picker-list]');
    const moreBtn = box.querySelector('[data-note-picker-more]');
    const statusEl = box.querySelector('[data-note-picker-status]');
    let offset = 0;
    let request = 0;
    let timer = null;
    const noteRow = (note) => `
        <label class="settings-hint" style="display:flex;gap:var(--space-4);align-items:center;">
          <input type="checkbox" data-note-picker-note="${escapeHtml(note.id)}"
            ${chatAttachedNoteIds.includes(note.id) ? 'checked' : ''}
            aria-label="Attach note ${escapeHtml(note.title)} to the next message">
          <span class="kn-chip">note</span>
          <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(note.title)}${note.notebook_name ? ` · ${escapeHtml(note.notebook_name)}` : ''}</span>
        </label>`;
    const wire = (root) => root.querySelectorAll('[data-note-picker-note]')
      .forEach((checkbox) => {
        checkbox.addEventListener('change', () => {
          const id = checkbox.dataset.notePickerNote;
          if (checkbox.checked) {
            if (chatAttachedNoteIds.length >= 5) {
              checkbox.checked = false;
              showToast({ type: 'info', title: 'Up to 5 notes per message' });
              return;
            }
            if (!chatAttachedNoteIds.includes(id)) {
              chatAttachedNoteIds = [...chatAttachedNoteIds, id];
            }
          } else {
            chatAttachedNoteIds = chatAttachedNoteIds.filter((x) => x !== id);
          }
          updateSourcesButton();
        });
      });
    async function load(append = false) {
      const current = ++request;
      const needle = searchInput.value.trim();
      if (!append) offset = 0;
      const params = new URLSearchParams({
        limit: '50', offset: String(offset),
      });
      if (needle) params.set('q', needle);
      try {
        const data = await (await apiFetch(`/notes?${params}`)).json();
        if (!panel.isConnected || current !== request) return;
        const notes = data.notes || [];
        if (append) {
          list.insertAdjacentHTML('beforeend', notes.map(noteRow).join(''));
        } else if (!notes.length) {
          list.innerHTML = `<p class="settings-hint">${needle
            ? 'No notes match that search.'
            : 'No notes yet — add some in Knowledge → Notebooks.'}</p>`;
        } else {
          list.innerHTML = notes.map(noteRow).join('');
        }
        wire(list);
        offset += notes.length;
        moreBtn.hidden = !data.has_more;
        statusEl.textContent = data.total
          ? `Showing ${offset} of ${data.total}.` : '';
      } catch {
        if (panel.isConnected && current === request) {
          list.innerHTML = '<p class="settings-hint">Could not load notes.</p>';
          moreBtn.hidden = true;
          statusEl.textContent = '';
        }
      }
    }
    searchInput.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(() => { void load(); }, 250);
    });
    moreBtn.addEventListener('click', () => { void load(true); });
    await load();
  }

  async function openNotebookSourcePicker() {
    const composer = elements.composer;
    if (!composer) return;
    if (!chatNotebookPickerPanel) {
      // Reuse the static hidden panel so the button's aria-controls
      // resolves even before the first open (FIX10-UI).
      const panel = document.getElementById('notebookSourcePicker')
        || document.createElement('div');
      panel.id = 'notebookSourcePicker';
      panel.className = 'nb-source-picker';
      panel.hidden = true;
      panel.innerHTML = `
        <div class="kn-mem-controls">
          <select id="nbPickerSelect" class="provider-key-input flex-1" aria-label="Notebook for this chat">
            <option value="">No notebook — use attached files only</option>
          </select>
          <button type="button" class="btn-secondary btn-sm" id="nbPickerClear">Clear</button>
          <button type="button" class="btn-secondary btn-sm" id="nbPickerDone">Done</button>
        </div>
        <p class="settings-hint">Checked sources are shared with the AI for this chat; unchecked ones are excluded from retrieval. Sources already excluded in the notebook stay excluded.</p>
        <div data-nb-picker-sources></div>
        <p class="settings-hint">Watched folders: tick the folders this question may use. Once any folder is ticked, only ticked folders are used — files from unticked watched folders are left out, even if attached earlier. Nothing ticked means no folder scoping.</p>
        <div data-watched-picker-sources></div>
        <p class="settings-hint">Attach notes: tick up to 5 notes to include their full text with your next message.</p>
        <div data-note-picker-notes></div>`;
      elements.fileChips?.after(panel);
      chatNotebookPickerPanel = panel;
      const select = panel.querySelector('#nbPickerSelect');
      select.addEventListener('change', async () => {
        const id = select.value || null;
        chatNotebookPicker = { notebookId: id, excludedSourceIds: [] };
        updateSourcesButton();
        if (id) await renderNotebookPickerSources(panel, id);
        else panel.querySelector('[data-nb-picker-sources]').innerHTML = '';
      });
      panel.querySelector('#nbPickerClear').addEventListener('click', () => {
        chatNotebookPicker = { notebookId: null, excludedSourceIds: [] };
        chatWatchedScope = null;
        chatAttachedNoteIds = [];
        panel.querySelectorAll('[data-note-picker-note]').forEach((box) => {
          box.checked = false;
        });
        select.value = '';
        panel.querySelector('[data-nb-picker-sources]').innerHTML = '';
        panel.querySelectorAll('[data-watched-picker-source]').forEach((box) => {
          box.checked = false;
        });
        updateSourcesButton();
      });
      // FIX29-A: Done hid the panel under its own focus (focus fell
      // to <body>); close like Escape — focus returns to Sources.
      panel.querySelector('#nbPickerDone').addEventListener('click', () => {
        closeNotebookSourcePicker();
        elements.sourcesBtn?.focus();
      });
      // FIX13-CHATBOX: the Sources panel closes like every other
      // composer menu — Escape closes it and focus returns to the
      // Sources button, instead of staying open over the chat (and
      // growing the composer) until Done is found. Capture phase so
      // it wins over the composer's Escape-stops-generation.
      document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && !event.isComposing
            && chatNotebookPickerPanel
            && !chatNotebookPickerPanel.hidden) {
          event.preventDefault();
          event.stopPropagation();
          closeNotebookSourcePicker();
          elements.sourcesBtn?.focus();
        }
      }, true);
    }
    const panel = chatNotebookPickerPanel;
    if (!panel.hidden) { closeNotebookSourcePicker(); return; }
    // FIX23-UI: show the panel on the click, not after three
    // sequential fetches (measured 141ms-3.2s of nothing, aria-
    // expanded still false, Escape lost, then the panel popped
    // open over whatever the user had moved on to). Loading hints
    // hold each lane; the fetches fill them in parallel. Closing
    // during the load bumps the sequence, so a late answer can
    // never reopen the panel.
    closeComposerMore();
    closeModelDropdown();
    const seq = ++notebookPickerSeq;
    panel.hidden = false;
    updateSourcesButton();
    // FIX37-A: the panel sits before the textarea in the DOM, so
    // Tab from the Sources button skipped its controls entirely
    // (More -> Send -> sidebar). Land on its first control like
    // the model menu lands on search; fine pointer only, so a
    // phone tap never summons a picker. Escape returns to Sources.
    if (window.matchMedia('(pointer: fine)').matches) {
      panel.querySelector('#nbPickerSelect')?.focus({ preventScroll: true });
    }
    for (const lane of ['[data-nb-picker-sources]',
      '[data-watched-picker-sources]', '[data-note-picker-notes]']) {
      const box = panel.querySelector(lane);
      if (box && !box.innerHTML.trim()) {
        box.innerHTML = '<p class="settings-hint" role="status">Loading sources…</p>';
      }
    }
    const notebooksLoad = (async () => {
      try {
        const data = await (await apiFetch('/notebooks')).json();
        if (seq !== notebookPickerSeq) return;
        const notebooks = data.notebooks || [];
        const select = panel.querySelector('#nbPickerSelect');
        const current = chatNotebookPicker.notebookId || '';
        select.innerHTML = '<option value="">No notebook — use attached files only</option>'
          + notebooks.map((nb) => `<option value="${escapeHtml(nb.id)}" ${nb.id === current ? 'selected' : ''}>${escapeHtml(nb.name)}</option>`).join('');
        if (current) await renderNotebookPickerSources(panel, current);
        else panel.querySelector('[data-nb-picker-sources]').innerHTML = '';
      } catch {
        if (seq === notebookPickerSeq) {
          panel.querySelector('[data-nb-picker-sources]').innerHTML = '<p class="settings-hint">Could not load notebooks.</p>';
        }
      }
    })();
    await Promise.all([notebooksLoad,
      renderWatchedPickerSources(panel), renderNotePickerNotes(panel)]);
    if (seq === notebookPickerSeq) updateSourcesButton();
  }

  function rememberComposerDraft() {
    if (temporaryMode) return; // P7-1: temporary drafts are discarded
    const id = getActiveChatId();
    const text = elements.messageInput?.value || '';
    const files = getAttachedFiles();
    if (text || files.length || projectSource) composerDrafts.set(id, { text, files, projectSource, ...draftReplyOptions() });
    else composerDrafts.delete(id);
  }

  function restoreComposerDraft(id) {
    const draft = composerDrafts.get(id);
    composerDrafts.delete(id);
    projectSource = draft?.projectSource;
    if (elements.messageInput) elements.messageInput.value = draft?.text || '';
    setAttachedFiles(draft?.files || []);
    if (isPinned) resetMessageTools();
    restoreDraftReplyOptions(draft);
    renderFileChips();
    autoResizeTextarea();
  }

  function switchComposerDraft(id) {
    if (id === getActiveChatId()) return;
    rememberComposerDraft();
    restoreComposerDraft(id);
  }

  function discardComposerDraft(id) {
    composerDrafts.delete(id);
    conversationScrollPositions.delete(id);
    if (id !== null) {
      clearPendingSubmittedDraftsForChat(id);
      if (pendingSubmittedDraft?.chatId === id) pendingSubmittedDraft = null;
      if (restoredPendingDraft?.chatId === id) restoredPendingDraft = null;
    }
    scheduleDraftSnapshot();
  }

  function pendingDraftId() {
    return globalThis.crypto?.randomUUID?.()
      || `${Date.now()}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
  }

  function rememberPendingSubmittedDraft(chatId, text, policy = draftReplyOptions(), id = pendingDraftId()) {
    if (!text) return null;
    pendingSubmittedDraft = { chatId, id, text, ...policy, originTab: tabId };
    savePendingSubmittedDraft(chatId, id, text, policy, tabId);
    return pendingSubmittedDraft;
  }

  function pendingForChat(chatId, id = null) {
    if (pendingSubmittedDraft?.chatId === chatId && (id === null || pendingSubmittedDraft.id === id)) {
      return pendingSubmittedDraft;
    }
    return readPendingSubmittedDraft(chatId, id);
  }

  function clearPendingDraft(id) {
    if (!id) return;
    clearPendingSubmittedDraft(id);
    if (pendingSubmittedDraft?.id === id) pendingSubmittedDraft = null;
  }

  function completePendingDraft(id) {
    if (!id) return;
    // P51B79-A: success also drops a stored draft holding the
    // exact sent text, so reload cannot resurrect the prompt.
    const done = pendingSubmittedDraft?.id === id
      ? pendingSubmittedDraft : null;
    clearPendingDraft(id);
    if (done && composerDrafts.get(done.chatId)?.text === done.text
        && elements.messageInput?.value !== done.text) {
      composerDrafts.delete(done.chatId);
      scheduleDraftSnapshot();
    }
    if (restoredPendingDraft?.id === id) {
      const storedDraft = composerDrafts.get(restoredPendingDraft.chatId);
      if (storedDraft?.text === restoredPendingDraft.text) {
        composerDrafts.delete(restoredPendingDraft.chatId);
        scheduleDraftSnapshot();
      }
      if ((restoredPendingDraft.chatId === null
          || restoredPendingDraft.chatId === getActiveChatId())
        && elements.messageInput?.value === restoredPendingDraft.text) {
        elements.messageInput.value = '';
        autoResizeTextarea();
      }
      restoredPendingDraft = null;
    }
  }

  function restorePendingSubmittedDraft(chatId, id = null) {
    const pending = pendingForChat(chatId, id);
    if (!pending || !elements.messageInput) return false;
    const current = elements.messageInput.value || '';
    const storedDraft = composerDrafts.get(chatId);
    const base = current || storedDraft?.text || '';
    if (!current && storedDraft) composerDrafts.delete(chatId);
    if (base !== pending.text) {
      elements.messageInput.value = base ? `${pending.text}\n\n${base}` : pending.text;
    }
    if (!base) restoreDraftReplyOptions(pending);
    restoredPendingDraft = elements.messageInput.value === pending.text
      ? { chatId, id: pending.id, text: pending.text } : null;
    clearPendingDraft(pending.id);
    autoResizeTextarea();
    if (!isPinned) syncWorkspaceDraft();
    return true;
  }

  function rearmRestoredPendingDraft(chatId) {
    if (!restoredPendingDraft || restoredPendingDraft.chatId !== chatId) return null;
    const { id, text } = restoredPendingDraft;
    return rememberPendingSubmittedDraft(chatId, text, draftReplyOptions(), id);
  }

  function snapshotComposerDrafts() {
    if (temporaryMode) return true; // P7-1: never persist temporary text
    if ((!isPinned && !canRecover()) || !getDraftRecoveryPreference().enabled) return false;
    const drafts = new Map(composerDrafts);
    // FIX4-CHAT-VOICE: queued follow-ups live only in memory; fold
    // them into this chat's saved draft so a reload mid-generation
    // returns the words instead of losing them.
    const currentText = [elements.messageInput?.value || '', ...queuedMessages]
      .filter((part) => part.trim()).join('\n\n');
    if (currentText || !drafts.has(getActiveChatId())) {
      drafts.set(getActiveChatId(), { text: currentText, ...draftReplyOptions() });
    }
    const entries = [...drafts].map(([id, { text, skipModelTools, toolNames, webSearch }]) => [
      id, text, { skipModelTools, toolNames, webSearch },
    ]);
    return saveRecoverableDrafts(entries, isPinned ? null : { tabId, chatId: getActiveChatId() });
  }

  function recoverWorkspaceDrafts() {
    const chatId = getActiveChatId();
    for (const [id, text, toolPolicy] of readWorkspaceDrafts(tabId, chatId)) {
      composerDrafts.set(id, { text, files: [], ...toolPolicy });
    }
    if (composerDrafts.has(chatId)) restoreComposerDraft(chatId);
    else syncWorkspaceDraft();
    restorePendingSubmittedDraft(chatId);
  }

  // SG-0369 (D-CR-2/D-CR-3/D-CR-4): persist an interrupted reply so it can
  // continue after a reload. The snapshot lives in the same
  // localStorage snapshot as the composer drafts (draft_recovery.js);
  // the backend deliberately never saves interrupted turns (orphan
  // avoidance), so this is the recovery path. Text replies only: image
  // input cannot be replayed after reload (local File objects are gone),
  // audio drafts and reply-media turns are already excluded from
  // continueResponse, and interrupted regenerations are not snapshotted
  // (the original reply is still saved — Regenerate remains available).
  // A snapshot is valid only while its turn is still the latest unsaved
  // turn: `baseLength` is the index of the snapshot's user message in
  // the transcript, and a restore requires the loaded history to end
  // exactly there (a later saved turn supersedes it).
  function snapshotInterruptedState() {
    const messages = getMessages();
    const latest = messages.at(-1);
    if (!latest) return false;
    const recovery = interruptedReplies.get(latest);
    if (!recovery || recovery.regenerate === true || recovery.requireImageInput === true
        || recovery.audioDraft !== undefined || recovery.replyMedia) return false;
    const clean = serialiseInterruptedRecovery(recovery);
    if (!clean || !recovery.model?.id) return false;
    let promptIndex = -1;
    let partial = '';
    if (latest.role === 'assistant' && latest.interrupted && typeof latest.content === 'string'
        && latest.content.trim()) {
      promptIndex = messages.length - 2;
      partial = latest.content;
    } else if (latest.role === 'user') {
      promptIndex = messages.length - 1;
    } else return false;
    if (promptIndex < 0 || messages[promptIndex]?.role !== 'user') return false;
    return saveInterruptedReply(getActiveChatId(), {
      prompt: clean.content, partial, modelId: recovery.model.id, baseLength: promptIndex, recovery: clean,
      tabId,
    });
  }

  function recoverInterruptedReply(chatId) {
    if (getIsGenerating() || getChatHistoryLoad().status !== 'ready') return false;
    if (getActiveChatId() !== chatId) return false;
    const entry = readInterruptedReply(chatId, tabId);
    if (!entry) return false;
    const messages = getMessages();
    // Already restored in this view: the transcript already ends with
    // this interrupted turn.
    const last = messages.at(-1);
    if (last?.role === 'assistant' && last.interrupted && last.content === entry.partial
        && messages.at(-2)?.role === 'user' && messages.at(-2)?.content === entry.prompt) return true;
    if (last?.role === 'user' && last.content === entry.prompt && interruptedReplies.has(last)) return true;
    // A later turn was saved since the interrupt (or the history
    // changed): the snapshot is stale — drop it, never duplicate.
    if (messages.length !== entry.baseLength) {
      clearInterruptedReply(chatId, tabId);
      return false;
    }
    const model = getModels().find((item) => item.id === entry.modelId);
    const recovery = { ...entry.recovery, model: model || undefined };
    const userMsg = {
      role: 'user', content: entry.prompt, created_at: new Date().toISOString(),
      file_ids: entry.recovery.fileIds || [], media_ids: entry.recovery.mediaIds || [],
      webSearch: entry.recovery.webSearch, allowTools: entry.recovery.allowTools,
      toolNames: entry.recovery.toolNames,
    };
    const restored = [userMsg];
    if (entry.partial) {
      const asstMsg = {
        id: null, role: 'assistant', content: entry.partial, model: entry.modelId,
        created_at: new Date().toISOString(), interrupted: true, incompleteStream: true,
      };
      interruptedReplies.set(asstMsg, recovery);
      restored.push(asstMsg);
    } else {
      interruptedReplies.set(userMsg, recovery);
    }
    setMessages([...messages, ...restored]);
    setLastUserText(entry.prompt);
    renderMessages();
    scrollToBottom(true);
    return true;
  }

  const scheduleDraftSnapshot = debounce(snapshotComposerDrafts, 250);

  function warnUnsavedComposer(event) {
    const saved = snapshotComposerDrafts();
    const hasFiles = getAttachedFiles().length || [...composerDrafts.values()].some(({ files }) => files.length);
    const hasText = elements.messageInput?.value.trim() || queuedMessages.length || [...composerDrafts.values()].some(({ text }) => text.trim());
    const pendingSaved = !pendingSubmittedDraft
      || Boolean(readPendingSubmittedDraft(pendingSubmittedDraft.chatId, pendingSubmittedDraft.id));
    if (!hasFiles && pendingSaved && (saved || !hasText)) return;
    event.preventDefault();
    event.returnValue = '';
  }

  // FIX24-UI: the server allows 2 concurrent uploads per user, but
  // attaching 3+ files fired them all at once and the extras failed
  // with a technical toast, losing the files. Uploads queue behind
  // two slots instead; queued chips say "Waiting to upload…" and a
  // chip removed while queued never uploads.
  let uploadSlots = 2;
  const uploadWaiters = [];
  function acquireUploadSlot() {
    if (uploadSlots > 0) { uploadSlots -= 1; return Promise.resolve(); }
    return new Promise((resolve) => uploadWaiters.push(resolve));
  }
  function releaseUploadSlot() {
    const next = uploadWaiters.shift();
    if (next) next(); else uploadSlots += 1;
  }

  /**
   * Handle file selection and upload.
   */
  function handleFileSelection(fileList) {
    const accepted = [];
    let rejected = 0;
    let emptyFiles = 0;
    let blockedImages = 0;
    let extraImages = 0;
    let extraFiles = 0;
    let extraAudio = 0;
    let audioCount = getAttachedFiles().filter((file) => file.isAudio).length;
    let mediaCount = getAttachedFiles().filter((file) => file.isImage || file.mediaId).length;
    let fileCount = getAttachedFiles().filter((file) => !file.isImage && !file.isAudio && !file.mediaId).length;
    const model = getWorkspaceModel();
    let duplicateFiles = 0;
    // FIX7-CHAT: name+size alone called a different file a
    // duplicate; lastModified tells two same-sized files apart
    // while picking the same file twice still matches.
    const attachedKeys = new Set(getAttachedFiles().map(
      (file) => `${file.name}\n${file.size}\n${file.lastModified || ''}`));

    Array.from(fileList).forEach((file) => {
      const name = extOf(file.name) ? file.name
        : CHAT_IMAGE_CLIPBOARD_NAMES.get(file.type) || CHAT_AUDIO_CLIPBOARD_NAMES.get(file.type) || file.name;
      const ext = extOf(name);
      const isImage = CHAT_IMAGE_EXTENSIONS.has(ext);
      const isAudio = CHAT_AUDIO_EXTENSIONS.has(ext);
      if (!file.size) { emptyFiles++; return; }
      // FIX6-CHAT: picking/pasting the same file twice uploaded and
      // sent it twice.
      const dupKey = `${name}\n${file.size}\n${file.lastModified || ''}`;
      if (attachedKeys.has(dupKey)) { duplicateFiles++; return; }
      attachedKeys.add(dupKey);
      if (isAudio && audioCount >= MAX_CHAT_FILES) { extraAudio++; return; }
      if (isAudio) audioCount++;
      if (isImage && !supportsComposerImages(model)) { blockedImages++; return; }
      if (isImage && !acceptsChatImageExtension(ext, model)) { rejected++; return; }
      if (isImage && mediaCount >= 10) { extraImages++; return; }
      if (!isImage && !isAudio && !FILE_ICON_MAP[ext]) {
        rejected++;
        return;
      }
      if (isImage) mediaCount++;
      else if (!isAudio && fileCount >= MAX_CHAT_FILES) { extraFiles++; return; }
      else if (!isAudio) fileCount++;
      accepted.push({ file, name, ext, isImage, isAudio });
    });

    if (rejected) showToast({ type: 'error', title: 'Unsupported file type', message: `${rejected} ${rejected === 1 ? 'file was' : 'files were'} skipped.` });
    if (blockedImages) showToast({ type: 'info', title: 'Choose a model that accepts Chat images' });
    if (extraImages) showToast({ type: 'info', title: 'Up to 10 media attachments per message' });
    if (extraFiles) showToast({ type: 'info', title: 'Up to 10 files per message' });
    if (extraAudio) showToast({ type: 'info', title: 'Up to 10 audio attachments per message' });
    if (emptyFiles) showToast({ type: 'error', title: 'Empty file skipped', message: `${emptyFiles} ${emptyFiles === 1 ? 'file' : 'files'} had nothing in ${emptyFiles === 1 ? 'it' : 'them'}.` });
    if (duplicateFiles) showToast({ type: 'info', title: 'Already attached', message: `${duplicateFiles} ${duplicateFiles === 1 ? 'file was' : 'files were'} already attached and ${duplicateFiles === 1 ? 'was' : 'were'} not added again.` });

    if (!accepted.length) return 0;
    const pending = accepted.map(({ file, name, ext, isImage, isAudio }) => {
      const localId = `local_${Math.random().toString(36).slice(2, 9)}`;
      const placeholder = { localId, id: null, name, size: file.size, ext, isImage, isAudio, uploading: true, queued: !isAudio, lastModified: file.lastModified || '' };
      if (isAudio) {
        placeholder.audioFile = file;
        placeholder.uploading = false;
      }
      if (TEXT_PREVIEW_TYPES.has(placeholder.ext)) {
        placeholder.previewBlob = file.slice(0, PREVIEW_BYTES);
        placeholder.previewTruncated = file.size > PREVIEW_BYTES;
      }
      return { file, placeholder };
    });
    setAttachedFiles([...getAttachedFiles(), ...pending.map(({ placeholder }) => placeholder)]);
    renderFileChips();

    // FIX6-CHAT: uploads run in parallel — ten attachments used to
    // pay ten serial round-trips before Send could proceed.
    // FIX24-UI: parallel, but capped at the server's 2 concurrent
    // uploads per user; the rest queue (see acquireUploadSlot).
    void Promise.all(pending.map(async ({ file, placeholder }) => {
      if (placeholder.isAudio) return;
      const retained = () => getAttachedFiles().includes(placeholder)
        || [...composerDrafts.values()].some((draft) => draft.files.includes(placeholder));
      if (!retained()) return;
      await acquireUploadSlot();
      placeholder.queued = false;
      if (!retained()) { releaseUploadSlot(); return; }
      if (getAttachedFiles().includes(placeholder)) renderFileChips();
      try {
        let uploadFile = file;
        if (placeholder.isImage && getSetting('imageCompression') === true
            && typeof createImageBitmap === 'function') {
          try {
            const bitmap = await createImageBitmap(file);
            try {
              const maxW = Math.min(8192, Math.max(64,
                Number(getSetting('imageMaxWidth')) || 1600));
              if (bitmap.width > maxW) {
                const canvas = document.createElement('canvas');
                canvas.width = maxW;
                // FIX2-CHAT: an extreme panorama rounded to height 0
                // and silently skipped compression; floor at 1.
                canvas.height = Math.max(1, Math.round(bitmap.height * maxW / bitmap.width));
                canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height);
                const blob = await new Promise((r) => canvas.toBlob(r, 'image/jpeg', 0.85));
                if (blob) uploadFile = new File([blob], placeholder.name.replace(/\.\w+$/, '.jpg'), { type: 'image/jpeg' });
              }
            } finally { bitmap.close?.(); }
          } catch { /* compression is best-effort; original uploads */ }
        }
        const form = new FormData();
        // FIX7-CHAT: compressed JPEG bytes went up under the .png
        // name; the uploaded name must match the actual bytes.
        // FIX7 seam: an uncompressed paste keeps the placeholder
        // name — the raw clipboard File is named 'clipboard' with
        // no extension and the server rightly rejects it.
        form.append('file', uploadFile,
          uploadFile === file ? placeholder.name : uploadFile.name);
        const endpoint = placeholder.isImage ? '/media/upload' : '/files';
        const res = await apiFetch(endpoint, { method: 'POST', body: form });
        const data = await res.json();

        if (placeholder.isImage) {
          if (data.kind !== 'image' || !/^[a-f0-9]{12}$/.test(data.id)) throw new Error('The uploaded image could not be identified.');
          placeholder.mediaId = data.id;
          placeholder.uploadedImage = { ...data, requires_vision: true };
        } else {
          // FIX7-CHAT: like images, a file upload without a real
          // id is a failure — marking the chip done sent the
          // message silently without the file.
          if (!/^[a-f0-9]{12}$/.test(data.file_id || '')) {
            throw new Error('The uploaded file could not be identified.');
          }
          placeholder.id = data.file_id;
        }
        Object.assign(placeholder, { size: data.size_bytes ?? file.size, uploading: false });
        if (!placeholder.previewBlob && typeof data.preview === 'string' && data.preview.trim()) {
          placeholder.previewText = data.preview.slice(0, 400);
        }
        if (getAttachedFiles().includes(placeholder)) renderFileChips();
      } catch (err) {
        if (!retained()) return;
        if (getAttachedFiles().includes(placeholder)) {
          setAttachedFiles(getAttachedFiles().filter((f) => f !== placeholder));
          renderFileChips();
        }
        for (const draft of composerDrafts.values()) {
          draft.files = draft.files.filter((f) => f !== placeholder);
        }
        showToast({ type: 'error', title: `Upload failed: ${placeholder.name}`, message: err.message });
      } finally {
        releaseUploadSlot();
      }
    }));
    // FIX7-CHAT: callers (large paste) need the accepted count
    // synchronously, before deciding to swallow the paste.
    return accepted.length;
  }

  async function transcribeAttachment(file) {
    if (!file.audioFile || file.uploading || !getAttachedFiles().includes(file)) return;
    file.uploading = true;
    renderFileChips();
    const form = new FormData();
    form.append('file', file.audioFile, file.name);
    try {
      const data = await (await apiFetch('/voice/stt', { method: 'POST', body: form })).json();
      if (typeof data.text !== 'string' || !data.text.trim()) throw new Error('No speech was detected.');
      file.transcript = data.text.trim();
      delete file.audioFile;
    } catch (error) {
      if (getAttachedFiles().includes(file)) {
        showToast({ type: 'error', title: `Could not transcribe ${file.name}`,
          message: error.status === 404 ? 'Enable speech-to-text to use audio in Chat.' : error.message });
      }
    } finally {
      file.uploading = false;
      if (getAttachedFiles().includes(file)) renderFileChips();
    }
  }

  function attachmentTranscripts(files) {
    return files.filter((file) => file.transcript).map((file) => `Transcript of ${file.name}\n${file.transcript}`);
  }

  function composePrompt(text, files) {
    return [text, ...attachmentTranscripts(files)].filter(Boolean).join('\n\n');
  }

  /**
   * Sending a message - main entry point.
   */
  function supportsComposerImages(model = getWorkspaceModel()) {
    return Boolean(model?.capabilities?.chat_image_input) && !getAgentModeEnabled()
      && (!isPinned || getMode() !== 'council');
  }

  function acceptsChatImageExtension(extension, model) {
    return CHAT_IMAGE_EXTENSIONS.has(extension)
      && (extension !== 'gif' || !['gemini', 'openrouter'].includes(model?.provider));
  }

  function supportsReplyMedia(model, kind) {
    if (kind === 'image') return model?.provider === 'openrouter' && model.capabilities?.chat_image_output === true;
    return kind === 'audio' && model?.provider === 'openai' && model.capabilities?.chat_audio_output === true;
  }

  function syncReplyMediaControl(model) {
    const select = elements.replyMedia;
    if (!select) return;
    const normalChat = !getAgentModeEnabled() && (!isPinned || getMode() !== 'council');
    const available = normalChat && ['image', 'audio'].some((kind) => supportsReplyMedia(model, kind));
    if (!available || replyMediaChoice?.modelId !== model?.id || !supportsReplyMedia(model, replyMediaChoice?.kind)) {
      replyMediaChoice = undefined;
    }
    for (const option of select.options) {
      option.hidden = option.disabled = Boolean(option.value) && !supportsReplyMedia(model, option.value);
    }
    select.value = replyMediaChoice?.kind || '';
    select.disabled = !available || getIsGenerating() || getChatHistoryLoad().status !== 'ready';
    elements.replyMediaControl.hidden = !available;
  }

  function attachStudioImage(image) {
    if (!/^[a-f0-9]{12}$/.test(image?.id)) return false;
    const model = getWorkspaceModel();
    if (!supportsComposerImages(model)) {
      showToast({ type: 'info', title: 'Choose a model that accepts Chat images' });
      return false;
    }
    if (getChatHistoryLoad().status !== 'ready' || needsLatestHistory()) {
      showToast({ type: 'info', title: 'Finish loading the Chat before attaching the image' });
      return false;
    }
    const files = getAttachedFiles();
    if (files.some((file) => file.mediaId === image.id)) return true;
    if (files.filter((file) => file.isImage || file.mediaId).length >= 10) {
      showToast({ type: 'info', title: 'Up to 10 media attachments per message' });
      return false;
    }
    const name = image.filename || 'generated.png';
    const ext = extOf(name);
    if (!acceptsChatImageExtension(ext, model)) {
      showToast({ type: 'info', title: 'Choose a PNG, JPEG or WebP image for this Chat' });
      return false;
    }
    setAttachedFiles([...files, {
      localId: `studio-${image.id}`, name, size: image.size_bytes || 0, ext, isImage: true, mediaId: image.id,
      uploadedImage: { id: image.id, kind: 'image', filename: name, requires_vision: true },
    }]);
    renderFileChips();
    return true;
  }

  function canReplayImages(message, model) {
    if (message?.media?.some((item) => item.requires_vision && (item.vision_provider || 'ollama') !== model.provider)) {
      showToast({ type: 'info', title: 'Attach the images to a new message to send them to a different provider' });
      return false;
    }
    return true;
  }

  // P3-51 (D-P51-5): /spec in chat opens the per-project spec
  // workflow (Work → Engineering) for this chat's project, with the
  // title prefilled from the text after /spec. It never goes to the
  // model: the spec form is the interface, and creating the spec
  // writes the versioned constitution / spec / plan / tasks
  // artifacts into the project.
  async function openSpecWorkflow(title) {
    try {
      const { setSpecPrefill } = await import('../work/engineering.js');
      setSpecPrefill({ projectId: activeProjectId || null,
                       title: (title || '').trim() });
      openToolTab('work.engineering');
    } catch (err) {
      showToast({ type: 'error', title: 'Could not open the spec workflow',
                  message: err?.message || String(err) });
    }
  }



  function renderQueue() {
    const box = elements.chatQueue;
    if (!box) return;
    box.hidden = queuedMessages.length === 0;
    box.replaceChildren(...queuedMessages.map((item, index) => {
      const row = document.createElement('div');
      row.className = 'chat-queue-item';
      const label = document.createElement('span');
      label.textContent = `Queued ${index + 1}: ${item}`;
      label.title = item; // FIX5: full words on hover; CSS ellipsises
      const cancel = document.createElement('button');
      cancel.type = 'button';
      // P38-COMPOSER
      // Put back returns them to the message box for editing —
      // typed words are never lost (draft law).
      cancel.textContent = 'Put back';
      cancel.setAttribute('aria-label', `Put queued message ${index + 1} back in the message box`);
      cancel.addEventListener('click', () => {
        const [text] = queuedMessages.splice(index, 1);
        renderQueue();
        restoreQueuedText([text]);
        scheduleDraftSnapshot();
      });
      row.append(label, cancel);
      return row;
    }));
  }

  // P38-COMPOSER
  // under any current draft) instead of being discarded when the
  // queue is cleared for a new/temporary chat; the caller then
  // remembers them as that chat's draft.
  function restoreQueuedText(texts, { focus = true } = {}) {
    const words = texts.filter(Boolean);
    if (!words.length || !elements.messageInput) return;
    const draft = elements.messageInput.value;
    elements.messageInput.value = draft.trim()
      ? `${draft.replace(/\s+$/, '')}\n\n${words.join('\n\n')}`
      : words.join('\n\n');
    autoResizeTextarea();
    if (focus) elements.messageInput.focus({ preventScroll: true });
  }

  function clearQueue({ restore = false, focus = true } = {}) {
    if (restore && queuedMessages.length) restoreQueuedText(queuedMessages, { focus });
    queuedMessages = [];
    if (queueDrainTimer) { clearInterval(queueDrainTimer); queueDrainTimer = null; }
    renderQueue();
  }

  // Send queued follow-ups in order once generation finishes. A short
  // poll is deliberate: generation can end through several paths
  // (normal, agent, council, temporary, stop), and the queue must
  // drain after any of them without coupling to each finally-block.
  function armQueueDrain() {
    if (queueDrainTimer) return;
    queueDrainTimer = setInterval(() => {
      if (!queuedMessages.length) { clearQueue(); return; }
      if (getIsGenerating() || getChatHistoryLoad().status !== 'ready') return;
      if (elements.messageInput?.value.trim()) return; // never clobber a new draft
      const next = queuedMessages.shift();
      renderQueue();
      scheduleDraftSnapshot();
      elements.messageInput.value = next;
      autoResizeTextarea();
      void handleSend();
    }, 300);
  }

  function queueFollowUp(text, { clearComposer = true } = {}) {
    if (queuedMessages.length >= 10) {
      // P51B80-A: report refusal — callers used to clear the
      // composer anyway, so the 11th typed follow-up vanished
      // with only this toast (draft law: typed words never lost).
      showToast({ type: 'info', title: 'Queue is full',
        message: 'At most 10 follow-ups can wait. Your words are kept in the box.' });
      return false;
    }
    queuedMessages.push(text);
    // FIX4-CHAT-VOICE: only the send path clears the composer (the
    // queued words came from it). A follow-up chip queues its own
    // text and must not erase a draft the user is still typing.
    if (clearComposer) {
      elements.messageInput.value = '';
      autoResizeTextarea();
    }
    scheduleDraftSnapshot();
    renderQueue();
    armQueueDrain();
    return true;
  }

  function syncTemporaryUi() {
    if (elements.temporaryBtn) {
      elements.temporaryBtn.setAttribute('aria-pressed', String(temporaryMode));
      elements.temporaryBtn.classList.toggle('active', temporaryMode);
    }
    if (elements.temporaryBanner) elements.temporaryBanner.hidden = !temporaryMode;
  }

  async function setTemporaryMode(on) {
    if (on === temporaryMode) return;
    if (getIsGenerating()) {
      showToast({ type: 'info', title: 'Wait for this reply to finish first' });
      return;
    }
    clearQueue({ restore: true });
    if (on) {
      // Start a fresh, unsaved conversation; any saved chat stays in
      // history untouched and can be reopened from the sidebar.
      await startNewChat({ restoreDraft: false });
      temporaryMode = true;
      if (elements.messageInput) elements.messageInput.value = '';
      autoResizeTextarea();
    } else {
      // Keep temporaryMode on during the reset so the temporary
      // composer text is discarded, not remembered as a draft.
      await startNewChat({ restoreDraft: false });
      temporaryMode = false;
      restoreComposerDraft(null);
    }
    syncTemporaryUi();
    // FIX26-A: Temporary starts a fresh chat; close More
    // like send does, dot re-synced for the closed button.
    closeComposerMore();
    syncComposerMoreDot?.();
    elements.messageInput?.focus({ preventScroll: true });
  }

  // One temporary turn: history comes from memory, the reply streams
  // from the no-save endpoint, and nothing is persisted anywhere —
  // no chat row, no draft recovery, no memory extraction.
  async function runTemporaryGeneration(model) {
    const history = getChatHistoryLoad();
    const controller = new AbortController();
    setAbortController(controller);
    setIsGenerating(true);
    setSendButtonState(true);
    showFailedTurn(null);
    elements.errorState?.classList.add('hidden');
    const reply = { role: 'assistant', content: '', created_at: new Date().toISOString(), model: model.id };
    setMessages([...getMessages(), reply]);
    let node = buildMessageNode(reply);
    elements.messages?.appendChild(node);
    // FIX5-CHAT-VOICE: temporary replies get the same honest
    // Thinking panel as saved chat (real steps inside).
    setThinkingPhase(node, 'connecting', null, { thinkingState: { getThinkingDisplay } });
    addThinkingStatus(node, connectingStep(model));
    const startedAt = Date.now();
    // P51B10-A
    // wait notes — a slow local model looked frozen here while
    // saved chat ticked. Same real timer/notes as the main lane.
    let tempWriting = false; let tempReasoning = false;
    const tempWaitShown = new Set();
    const tempTimer = setInterval(() => {
      const secs = Math.floor((Date.now() - startedAt) / 1000);
      const el = node.querySelector('.msg-thinking .think-elapsed');
      if (el) el.textContent = secs > 0 ? `· ${secs >= 3600 ? `${Math.floor(secs / 3600)}h ${Math.floor(secs % 3600 / 60)}m` : secs >= 60 ? `${Math.floor(secs / 60)}m ${secs % 60}s` : `${secs}s`}` : '';
      for (const [at, note] of [[8, 'Still waiting for the model — a local model can take a while to load the first time, and a busy online model can queue.'], [25, 'Still working after 25 seconds. A small local model on a busy laptop can be slow to start; Sangam keeps it loaded afterwards so the next message is faster.'], [60, 'Over a minute with no reply yet. You can keep waiting, or press Stop and pick another model (or Auto) — your message stays in the box.']]) {
        if (secs >= at && !tempWriting && !tempReasoning && !tempWaitShown.has(at)) { tempWaitShown.add(at); addThinkingStatus(node, note); }
      }
    }, 1000);
    scrollToBottom(true);
    let failed = null;
    let firstTokenAt = null;
    let truncated = false;
    const tune = workspaceTune?.read(); // FIX8-CHAT: Tune honoured here
    try {
      const response = await apiFetch('/chat/temporary/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model: model.id,
          temperature: canAdjustTemperature(model,
            tune?.effort ?? getReasoningEffort())
            ? (tune?.temperature ?? getTemperature()) : null,
          max_tokens: replyLimitForModel(model,
            tune?.tokens ?? (isPinned ? getMaxTokens() : 'auto')),
          // P51B4-A
          // temperature but never sent here, so a reasoning
          // model in Temporary chat never reasoned visibly.
          reasoning_effort: getModelReasoningEfforts(model)
            .includes(tune?.effort ?? getReasoningEffort())
            ? (tune?.effort ?? getReasoningEffort()) : null,
          messages: getMessages().slice(0, -1).slice(-200)
            .filter(({ role, content }) => (role === 'user' || role === 'assistant')
              && typeof content === 'string' && content.trim())
            .map(({ role, content }) => ({ role, content })),
        }),
        signal: controller.signal,
      }, false);
      if (!response.ok || !response.body) {
        const body = await response.json().catch(() => ({}));
        throw new Error(plainApiMessage(response.status, body.detail));
      }
      setThinkingPhase(node, 'thinking');
      addThinkingStatus(node,
        `Connected — ${model.name || model.id || 'the model'} is working on your reply…`);
      // FIX5-CHAT-VOICE: paint the article in place (like the main
      // stream) — rebuilding the whole node per frame killed text
      // selection/open details, and smooth-scrolling every frame
      // yanked a reader who had scrolled up.
      let paintFrame = null;
      let writing = false;
      let reasoningText = '';
      const paintTemporary = () => {
        paintFrame = null;
        const article = node.querySelector('article.assistant-response');
        if (article) updateStreamMarkdown(article, reply.content, true);
        autoscroll?.scrollToBottomIfNearBottom();
        autoscroll?.noteNewContent();
      };
      try {
        for await (const { event, data } of parseSSE(response.body, { acceptFinalFrame: true })) {
          if (controller.signal.aborted || getChatHistoryLoad() !== history) break;
          if (event === 'reasoning') {
            // P51B4-A
            // Thinking showed only Connecting/Writing while the
            // model reasoned. Show it like the saved-chat lane.
            try {
              const parsed = JSON.parse(data);
              if (typeof parsed.text === 'string' && parsed.text) {
                if (!reasoningText) addThinkingStatus(node,
                  'The model is reasoning — its real reasoning is below…');
                tempReasoning = true; reasoningText += parsed.text;
                showReasoningInNode(node, reasoningText,
                  { thinkingState: { getThinkingDisplay } });
              }
            } catch { /* keep streaming */ }
          } else if (event === 'truncated') {
            truncated = true;
          } else if (event === 'token') {
            try {
              const parsed = JSON.parse(data);
              // FIX7-CHAT: a non-string token entered the reply as
              // '[object Object]'.
              if (typeof parsed.text === 'string') reply.content += parsed.text;
            } catch { /* keep streaming */ }
            if (!writing && reply.content.trim()) {
              writing = true; tempWriting = true;
              firstTokenAt = Date.now();
              setThinkingPhase(node, 'writing');
              addThinkingStatus(node, 'Writing the reply…');
              paintTemporary();
            } else if (paintFrame === null) {
              paintFrame = requestAnimationFrame(paintTemporary);
            }
          } else if (event === 'error') {
            let message = data || 'The model could not reply.';
            try { const parsed = JSON.parse(data); message = parsed.detail || parsed.message || message; } catch { /* plain text */ }
            throw new Error(message);
          }
        }
      } finally {
        if (paintFrame !== null) { cancelAnimationFrame(paintFrame); paintTemporary(); }
      }
    } catch (error) {
      if (!controller.signal.aborted) failed = error;
    } finally {
      // P51B4-A
      // unlike the saved-chat lane (time to first visible token).
      clearInterval(tempTimer); // P51B10-A
      const elapsed = (((firstTokenAt ?? Date.now()) - startedAt) / 1000).toFixed(1);
      if (truncated && reply.content.trim()
          && !controller.signal.aborted && !failed) {
        // P51B85-B: lasting incomplete notice, like the saved lane.
        reply.generation = { truncated: true };
        addThinkingStatus(node, 'Stopped at the length limit — '
          + 'this reply is incomplete. Ask for the next part in '
          + 'a new message.');
        showToast({ type: 'info', title: 'Stopped at the length limit',
          message: 'This reply is incomplete — ask for the next part in a new message.' });
      }
      if (controller.signal.aborted) {
        reply.interrupted = true;
        setThinkingPhase(node, 'stopped', elapsed);
        showToast({ type: 'info', title: 'Generation stopped' });
      } else if (failed || !reply.content.trim()) {
        // FIX5: the failure is a toast, never assistant content —
        // error text in history was fed back to the model next turn.
        reply.interrupted = true;
        setThinkingPhase(node, 'stopped', elapsed);
        showToast({ type: 'error', title: 'No reply received',
          message: failed ? String(failed.message || failed) : 'The model returned nothing. Your message is above — send again.' });
      } else {
        setThinkingPhase(node, 'done', elapsed);
      }
      // Final node once (actions, markdown finalize), keeping the
      // live Thinking chip like the main stream does.
      if (getChatHistoryLoad() === history && node.isConnected) {
        const fresh = buildMessageNode(reply);
        replaceLiveReply(node, fresh);
        node = fresh;
        if (!failed && !controller.signal.aborted && reply.content.trim()) {
          import('../voice/voice.js').then((m) => m.maybeAutoSpeak(reply.content)).catch(() => {});
        }
      }
      if (getAbortController() === controller) {
        setAbortController(null);
        setIsGenerating(false);
        setSendButtonState(false);
      }
    }
  }



  function stopBackgroundPoll() {
    if (backgroundPollTimer) { clearInterval(backgroundPollTimer); backgroundPollTimer = null; }
  }

  async function refreshChatDepth(chatId) {
    stopBackgroundPoll();
    backgroundPollGeneration += 1;
    backgroundKnownStatus = new Map();
    backgroundEtag = null;
    chipsFor = null;
    if (elements.followups) { elements.followups.hidden = true; elements.followups.replaceChildren(); }
    if (!chatId || temporaryMode) { renderBackgroundBar([]); return; }
    await pollBackgroundTurns(chatId, true);
    void loadFollowupChips(chatId);
  }

  async function pollBackgroundTurns(chatId, first = false) {
    if (getActiveChatId() !== chatId) { stopBackgroundPoll(); return; }
    // P43-PERF
    // overlapping checks; one per chat now (a chat switch still
    // checks immediately — the generation guard drops stale answers).
    if (backgroundPollInFlightFor === chatId) return;
    backgroundPollInFlightFor = chatId;
    const generation = backgroundPollGeneration;
    try {
      await pollBackgroundTurnsOnce(chatId, first, generation);
    } finally {
      if (backgroundPollInFlightFor === chatId) {
        backgroundPollInFlightFor = null;
      }
    }
  }

  async function pollBackgroundTurnsOnce(chatId, first, generation) {
    let turns = [];
    try {
      const res = await apiFetch(`/chats/${encodeURIComponent(chatId)}/background-turns`, {
        headers: backgroundEtag ? { 'X-Sangam-If-None-Match': backgroundEtag } : {},
      }, false);
      if (res.status === 304) return; // unchanged; timer keeps running
      if (!res.ok) return;
      if (generation !== backgroundPollGeneration) return; // stale chat
      backgroundEtag = res.headers.get('etag') || backgroundEtag;
      turns = (await res.json()).turns || [];
    } catch { return; }
    if (generation !== backgroundPollGeneration) return; // stale chat
    if (getActiveChatId() !== chatId) return;
    let finishedNow = false;
    for (const turn of turns) {
      const before = backgroundKnownStatus.get(turn.id);
      if (!first && before && ['queued', 'running'].includes(before)
          && ['done', 'failed', 'cancelled', 'interrupted'].includes(turn.status)) {
        finishedNow = true;
        showToast(turn.status === 'done'
          ? { type: 'success', title: 'Background reply ready' }
          : { type: 'info', title: `Background reply ${turn.status}`,
              message: turn.error || '' });
      }
      backgroundKnownStatus.set(turn.id, turn.status);
    }
    // FIX44-D: forget turns that left the 50-turn page — the map
    // otherwise kept one entry per background turn for the whole
    // session. Current turns keep theirs (finish toasts + bar).
    const currentTurnIds = new Set(turns.map((t) => t.id));
    for (const id of backgroundKnownStatus.keys()) {
      if (!currentTurnIds.has(id)) backgroundKnownStatus.delete(id);
    }
    renderBackgroundBar(turns);
    const active = turns.some((t) => ['queued', 'running'].includes(t.status));
    if (active && !backgroundPollTimer) {
      backgroundPollTimer = setInterval(() => { if (!document.hidden) void pollBackgroundTurns(chatId); }, 3000);
    } else if (!active) {
      stopBackgroundPoll();
    }
    if (finishedNow && !getIsGenerating() && !elements.messageInput?.value.trim()) {
      void openConversation(chatId);
    }
  }

  function renderBackgroundBar(turns) {
    const bar = elements.backgroundBar;
    if (!bar) return;
    const visible = turns.filter((t) => ['queued', 'running'].includes(t.status)
      || (t.status === 'done' && backgroundKnownStatus.get(t.id) === 'done'));
    const active = visible.filter((t) => ['queued', 'running'].includes(t.status));
    bar.hidden = active.length === 0;
    bar.replaceChildren(...active.map((turn) => {
      const row = document.createElement('div');
      row.className = 'chat-queue-item chat-background-item';
      const label = document.createElement('span');
      const steerNote = turn.pending_steer?.length
        ? ` · steering queued: ${turn.pending_steer.join('; ')}` : '';
      label.textContent = `${turn.status === 'running' ? 'Background reply running' : 'Background reply queued'}: ${turn.content}${turn.content_truncated ? '…' : ''}${steerNote}`;
      label.title = label.textContent;
      const steer = document.createElement('button');
      steer.type = 'button';
      steer.textContent = 'Steer';
      steer.title = 'Send guidance that redirects this reply while it runs';
      steer.addEventListener('click', () => void steerBackgroundTurn(turn));
      const cancel = document.createElement('button');
      cancel.type = 'button';
      cancel.textContent = 'Cancel';
      cancel.addEventListener('click', async () => {
        try {
          await apiPost(`/background-turns/${encodeURIComponent(turn.id)}/cancel`, {});
          void pollBackgroundTurns(getActiveChatId());
        } catch (error) {
          showToast({ type: 'error', title: 'Could not cancel', message: error.message });
        }
      });
      row.append(label, steer, cancel);
      return row;
    }));
  }

  async function sendBackgroundTurn() {
    const chatId = getActiveChatId();
    const draft = elements.messageInput?.value || '';
    const text = draft.trim();
    if (temporaryMode) {
      showToast({ type: 'info', title: 'Temporary chat is not saved', message: 'Background replies need a saved conversation.' });
      return;
    }
    if (!chatId) {
      showToast({ type: 'info', title: 'Send a first message normally', message: 'Background replies attach to a saved conversation.' });
      return;
    }
    if (!text) {
      showToast({ type: 'info', title: 'Type a message first', message: 'It will run in the background and land here when done.' });
      elements.messageInput?.focus();
      return;
    }
    const model = getWorkspaceModel();
    if (!model) {
      showToast({ type: 'info', title: 'Model required', message: 'Select a model before sending.' });
      return;
    }
    try {
      const res = await apiPost(`/chats/${encodeURIComponent(chatId)}/background-turns`, {
        content: text, model: model.id, use_tools: getAgentModeEnabled(),
      });
      const turn = await res.json();
      // FIX4-CHAT-VOICE: words typed while the request was in
      // flight are a new draft, not part of this send.
      if (elements.messageInput.value === draft) {
        elements.messageInput.value = '';
        autoResizeTextarea();
      }
      showToast({ type: 'success',
        title: turn.queued_position > 0 ? 'Queued as a follow-up' : 'Running in the background',
        message: 'You can close this tab — you will be notified when the reply lands.' });
      void pollBackgroundTurns(chatId);
    } catch (error) {
      showToast({ type: 'error', title: 'Could not start background reply', message: error.message });
    }
  }

  async function steerBackgroundTurn(turn) {
    const dialog = document.createElement('dialog');
    dialog.className = 'file-preview-dialog';
    dialog.innerHTML = `<h2>Steer this reply</h2>
      <p>Guidance is applied while the reply runs — the agent lane picks it up at the next step; a plain reply is revised with it before landing.</p>
      <form><label>Steering <input class="provider-key-input" required maxlength="4000" placeholder="e.g. focus on cost, skip the history"></label>
      <p role="status"></p>
      <button type="button" data-cancel class="btn-secondary">Cancel</button>
      <button type="submit" class="btn-primary">Send steering</button></form>`;
    const input = dialog.querySelector('input');
    const status = dialog.querySelector('[role="status"]');
    dialog.querySelector('[data-cancel]').addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () => dialog.remove(), { once: true });
    dialog.querySelector('form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const submitBtn = dialog.querySelector('[type="submit"]');
      if (submitBtn.disabled) return;
      submitBtn.disabled = true;
      try {
        await apiPost(`/background-turns/${encodeURIComponent(turn.id)}/steer`,
          { message: input.value.trim() });
        dialog.close();
        showToast({ type: 'success', title: 'Steering sent' });
        void pollBackgroundTurns(getActiveChatId());
      } catch (error) {
        status.textContent = error.message;
        submitBtn.disabled = false;
      }
    });
    document.body.append(dialog);
    dialog.showModal();
    input.focus();
  }


  let lastFinishedReply = null;
  function onReplyFinished() {
    const last = getMessages().at(-1);
    // FIX5: dedupe by message identity — two identical replies
    // ('Yes.') each deserve auto-copy/haptic/title.
    if (!last || last.role !== 'assistant' || !last.content
        || last === lastFinishedReply) return;
    lastFinishedReply = last;
    if (getSetting('hapticFeedback') === true) navigator.vibrate?.(30);
    if (getSetting('autoCopyResponse') === true) {
      void copyReplyText(last.content).then(() =>
        showToast({ type: 'success', title: 'Reply copied' }))
        .catch(() => showToast({ type: 'error', title: 'Reply could not be copied' }));
    }
    if (getSetting('notificationSound') === true && document.hidden) {
      try {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        const osc = ctx.createOscillator(); const gain = ctx.createGain();
        osc.frequency.value = 880; gain.gain.value = 0.05;
        osc.connect(gain); gain.connect(ctx.destination);
        osc.start(); osc.stop(ctx.currentTime + 0.18);
        osc.onended = () => { void ctx.close().catch(() => {}); }; // FIX5: no leaked contexts
      } catch { /* sound is best-effort */ }
    }
    // Title/tags auto-generation once a saved chat has its first reply
    // and still carries the first-message title.
    const chatId = getActiveChatId();
    if (chatId && !temporaryMode
        && (getSetting('titleAutoGeneration') !== false
            || getSetting('tagsAutoGeneration') !== false)
        && getMessages().filter((m) => m.role === 'assistant').length === 1) {
      void apiPost(`/chats/${encodeURIComponent(chatId)}/auto-title-tags`,
        { model: getWorkspaceModel()?.id || null }).then(async (res) => {
        const data = await res.json();
        if (data.title && getSetting('displayChatTitleInTab') !== false && isPinned) {
          document.title = `${data.title} — Sangam`;
        }
        if (isPinned) {
          const sidebar = await import('../sidebar/sidebar.js');
          sidebar.renderChatHistory(document.getElementById('searchChats')?.value || '');
        }
      }).catch(() => {});
    }
  }
  async function copyReplyText(text) {
    if (getSetting('copyFormattedText') === true && window.ClipboardItem
        && navigator.clipboard?.write) {
      const html = renderMarkdown(text);
      await navigator.clipboard.write([new ClipboardItem({
        'text/html': new Blob([html], { type: 'text/html' }),
        'text/plain': new Blob([text], { type: 'text/plain' }),
      })]);
    } else {
      await copyTextToClipboard(text);
    }
  }
  function initPreferenceBehaviours(signal) {
    const defaultModel = String(getSetting('defaultModel') || '');
    if (defaultModel && !getActiveChatId()) {
      const model = getModels().find((m) => m.id === defaultModel);
      if (model) { if (isPinned) selectModel(model, { silent: true }); else setWorkspaceModelId(defaultModel); }
    }
    if (getSetting('temporaryChatByDefault') === true && !getActiveChatId() && !temporaryMode) {
      void setTemporaryMode(true);
    }
    document.addEventListener('selectionchange', () => {
      document.querySelector('.floating-quick-actions')?.remove();
      if (getSetting('floatingQuickActions') === false) return;
      const selection = window.getSelection();
      const text = selection?.toString().trim();
      if (!text || text.length < 3 || !selection.rangeCount) return;
      const node = selection.anchorNode?.parentElement;
      if (!node?.closest?.('.msg')) return;
      const rect = selection.getRangeAt(0).getBoundingClientRect();
      const bar = document.createElement('div');
      bar.className = 'floating-quick-actions';
      bar.style.left = `${Math.max(8, rect.left)}px`;
      bar.style.top = `${Math.max(8, rect.top - 42)}px`;
      let custom = [];
      try { custom = JSON.parse(getSetting('customQuickActions') || '[]'); } catch { custom = []; }
      const actions = [
        { label: 'Ask', prompt: `About this:\n\n{{CONTENT}}\n\n` },
        { label: 'Explain', prompt: 'Explain this simply:\n\n{{CONTENT}}' },
        ...(Array.isArray(custom) ? custom.slice(0, 6) : []),
      ];
      for (const action of actions) {
        if (!action?.label || !action?.prompt) continue;
        const btn = document.createElement('button');
        btn.type = 'button'; btn.textContent = String(action.label).slice(0, 40);
        btn.addEventListener('mousedown', (e) => {
          e.preventDefault();
          const next = String(action.prompt).replaceAll('{{CONTENT}}', text);
          if (draftBlocksReplacement(next)) { bar.remove(); return; }
          elements.messageInput.value = next;
          autoResizeTextarea(); elements.messageInput.focus(); bar.remove();
        });
        bar.appendChild(btn);
      }
      document.body.appendChild(bar);
    }, { signal });
    // Chat hover previews in history lists. FIX25-UI: the preview
    // fired instantly on every row (flicker while scanning the
    // sidebar), repeated titles that already fit ("Short #19 ·
    // Model: mock::smoke-test" — a raw model id), and stayed up
    // over the row's context menu and rename field. Now it waits
    // a beat, only appears when the title is actually cut off or
    // the chat has tags, names the model in plain words, and
    // never shows while a menu or rename is open.
    let hoverPreviewTimer = null;
    document.addEventListener('mouseover', (event) => {
      document.querySelector('.chat-hover-preview')?.remove();
      clearTimeout(hoverPreviewTimer);
      if (getSetting('chatHoverPreviews') === false) return;
      const item = event.target.closest?.('[data-chat-id]');
      if (!item || item.contains(event.relatedTarget)) return;
      const chat = getChats?.().find((c) => c.id === item.dataset.chatId);
      if (!chat) return;
      const titleEl = item.querySelector('.chat-item-title');
      const truncated = titleEl && titleEl.scrollWidth > titleEl.clientWidth + 1;
      if (!truncated && !chat.key_topics?.length) return;
      hoverPreviewTimer = setTimeout(() => {
        if (!item.isConnected || item.querySelector('.chat-rename-input')
            || document.querySelector('.chat-context-menu.show')) return;
        const preview = document.createElement('div');
        preview.className = 'chat-hover-preview';
        const rect = item.getBoundingClientRect();
        preview.style.left = `${rect.right + 10}px`;
        preview.style.top = `${rect.top}px`;
        const modelName = chat.model
          ? getModels().find((m) => m.id === chat.model)?.name : '';
        preview.textContent = [chat.title,
          chat.key_topics?.length ? `Tags: ${chat.key_topics.join(', ')}` : '',
          modelName ? `Model: ${modelName}` : ''].filter(Boolean).join(' · ');
        document.body.appendChild(preview);
        item.addEventListener('mouseleave', () => preview.remove(), { once: true });
      }, 600);
      item.addEventListener('mouseleave',
        () => clearTimeout(hoverPreviewTimer), { once: true });
    }, { signal });
    elements.messages?.addEventListener('click', (event) => {
      const pre = event.target.closest?.('pre');
      if (pre && getSetting('collapseCodeBlocks') === true) pre.classList.toggle('pref-expanded');
    }, { signal });
  }

  // FIX32-A: chips belong to the reply above them; once a new turn
  // starts they leave, instead of sitting through the next stream.
  function hideFollowupChips() {
    chipsFor = null;
    if (elements.followups) {
      elements.followups.hidden = true;
      elements.followups.replaceChildren();
    }
  }

  async function loadFollowupChips(chatId) {
    const box = elements.followups;
    if (!box || getActiveChatId() !== chatId || temporaryMode) return;
    if (getSetting('followUpAutoGeneration') === false) { box.hidden = true; return; }
    const last = getMessages().at(-1);
    // FIX41-A: suggestions confused the owner when they were generic.
    // No chips after a greeting/short reply, an interrupted or
    // length-limited reply (Continue is the one clear next step),
    // or while generating — hidden beats irrelevant.
    if (!last || last.role !== 'assistant' || getIsGenerating()
        || last.interrupted || last.generation?.truncated === true
        // FIX45-A: unfinished code gets Continue, not chips.
        || hasUnclosedCodeFence(last.content)
        || (last.content || '').trim().length < 80) {
      box.hidden = true;
      return;
    }
    if (chipsFor === last) return; // one suggestion spend per reply
    chipsFor = last;
    try {
      const res = await apiPost(`/chats/${encodeURIComponent(chatId)}/follow-up-suggestions`,
        { model: getWorkspaceModel()?.id || null });
      const data = await res.json();
      // FIX41-A: plain, clear, specific only. Cached generic chips
      // from older replies, long/vague/code-like text, and repeats
      // are dropped here even if the server still returns them.
      const vague = new Set(['give me a concrete example',
        'what are the trade-offs?', 'summarise this in 3 bullet points',
        'summarize this in 3 bullet points', 'what should i do next?',
        'tell me more', 'go deeper', 'explain more',
        // FIX42-A: cached heading chips naming the document, not
        // a topic ("Tell me more about Conclusion").
        'tell me more about conclusion', 'tell me more about summary',
        'tell me more about introduction', 'tell me more about overview',
        'tell me more about details', 'tell me more about answer',
        'tell me more about results', 'tell me more about notes',
        'tell me more about key points']);
      const seen = new Set();
      const texts = (Array.isArray(data.suggestions) ? data.suggestions : [])
        .map((text) => (typeof text === 'string' ? text.trim() : ''))
        .filter((text) => {
          const key = text.toLowerCase();
          if (!text || text.length > 90 || text.split(/\s+/).length > 12
              || vague.has(key) || seen.has(key)
              || /[`*_#<>]|https?:\/\//.test(text)) return false;
          seen.add(key); return true;
        }).slice(0, 3);
      // P51-UI44: chips belong to the reply they were made for.
      if (getActiveChatId() !== chatId || getMessages().at(-1) !== last
          || getIsGenerating() || !texts.length) return;
      const label = document.createElement('span');
      label.className = 'chat-followups-label';
      label.textContent = 'You could ask:';
      box.replaceChildren(label, ...texts.map((text) => {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'chat-followup-chip';
        chip.textContent = text;
        chip.title = 'Tap to ask this';
        chip.setAttribute('aria-label', `Ask: ${text}`);
        chip.addEventListener('click', () => {
          // Queueing while generating keeps the draft; inserting or
          // sending would replace it, so those paths ask first.
          const queueing = getIsGenerating()
            && getSetting('insertFollowUpToInput') !== true;
          if (!queueing && draftBlocksReplacement(text)) return;
          // FIX33-A: disabling + hiding the focused chip dropped
          // focus to <body>; hand it to the composer (fine pointer
          // only, so a phone tap does not summon the keyboard).
          const chipHadFocus = box.contains(document.activeElement);
          box.querySelectorAll('button').forEach((b) => { b.disabled = true; });
          chip.disabled = true;
          if (getSetting('keepFollowUpPrompts') !== true) box.hidden = true;
          if (getSetting('insertFollowUpToInput') === true) {
            elements.messageInput.value = text;
            autoResizeTextarea();
            elements.messageInput.focus();
            return;
          }
          if (chipHadFocus && window.matchMedia('(pointer: fine)').matches) {
            elements.messageInput.focus({ preventScroll: true });
          }
          if (getIsGenerating()) {
            if (!queueFollowUp(text, { clearComposer: false })) {
              box.hidden = false;
              box.querySelectorAll('button').forEach((b) => { b.disabled = false; });
            }
            return;
          }
          elements.messageInput.value = text;
          autoResizeTextarea();
          void handleSend();
        });
        return chip;
      }));
      box.hidden = false;
      const syncFollowFade = () => box.classList.toggle('menu-more-right',
        box.scrollWidth - box.scrollLeft - box.clientWidth > 4);
      if (!box.dataset.ff) {
        box.dataset.ff = '1';
        box.addEventListener('scroll', syncFollowFade, { passive: true });
        // FIX29-A: arrows/Home/End walk the chip strip.
        box.addEventListener('keydown', (event) => {
          if (!['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(event.key)) return;
          const chips = [...box.querySelectorAll('button:not([disabled])')];
          if (!chips.length) return;
          event.preventDefault();
          const at = chips.indexOf(document.activeElement);
          const next = event.key === 'Home' ? 0
            : event.key === 'End' ? chips.length - 1
            : (at + (event.key === 'ArrowRight' ? 1 : -1) + chips.length) % chips.length;
          chips[next].focus();
          chips[next].scrollIntoView({ block: 'nearest', inline: 'nearest' });
        });
      }
      box.scrollLeft = 0; syncFollowFade();
      // FIX32-A: chips land in the flow under the reply; keep them
      // in view only for a reader already following the bottom.
      autoscroll?.scrollToBottomIfNearBottom();
    } catch { chipsFor = null; /* chips optional; retry on reopen */ }
  }

  async function openBranchTree() {
    const chatId = getActiveChatId();
    if (!chatId) return;
    let tree;
    try {
      const res = await apiFetch(`/chats/${encodeURIComponent(chatId)}/tree`, {}, false);
      if (!res.ok) throw new Error(`Could not load branches (${res.status})`);
      tree = await res.json();
    } catch (error) {
      showToast({ type: 'error', title: 'Branches unavailable', message: error.message });
      return;
    }
    const dialog = document.createElement('dialog');
    dialog.className = 'file-preview-dialog chat-branch-dialog';
    dialog.setAttribute('aria-label', 'Conversation branches');
    const heading = document.createElement('h2');
    heading.textContent = 'Conversation branches';
    const note = document.createElement('p');
    note.textContent = tree.nodes.length > 1
      ? 'Every fork of this conversation. Branch from any message with its Branch action; the original is never changed.'
      : 'No branches yet. Use a message’s Branch action to fork the conversation from that point — the original stays untouched.';
    const list = document.createElement('div');
    list.className = 'chat-branch-list';
    for (const node of tree.nodes) {
      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'chat-branch-row';
      row.style.marginLeft = `${node.depth * 1.25}rem`;
      row.disabled = node.current;
      row.textContent = `${node.depth ? '↳ ' : ''}${node.title || 'Untitled'}${node.current ? ' (this conversation)' : ''}`;
      row.addEventListener('click', () => {
        dialog.close();
        void openConversation(node.id);
      });
      list.append(row);
    }
    const form = document.createElement('form');
    form.method = 'dialog';
    const close = document.createElement('button');
    close.className = 'btn-secondary';
    close.textContent = 'Close';
    close.autofocus = true;
    form.append(close);
    dialog.append(heading, note, list, form);
    dialog.addEventListener('close', () => dialog.remove(), { once: true });
    document.body.append(dialog);
    dialog.showModal();
  }

  async function handleSend() {
    if (sendStarting) return;
    sendStarting = true;
    elements.composer?.setAttribute('aria-busy', 'true');
    syncComposerSendState();
    try {
      await handleSendInner();
    } finally {
      sendStarting = false;
      elements.composer?.removeAttribute('aria-busy');
      syncComposerSendState();
    }
  }

  async function handleSendInner() {
    // P51B85-B: Send while dictating sent the draft without the
    // spoken words. Stop-and-keep first; next Send sends them.
    if (elements.messageInput?.id === 'messageInput'
        && !window.__sangamVoiceSession
        && window.__sangamDictComposer
        && (window.__sangamDictState === 'recording'
          || window.__sangamDictState === 'transcribing')) {
      if (window.__sangamDictState === 'recording') {
        document.getElementById('micBtn')?.click();
        showToast({ type: 'info', title: 'Dictation stopped',
          message: 'Your words will appear in the box — check them, then press Send.' });
      } else {
        showToast({ type: 'info', title: 'Still transcribing',
          message: 'Wait a moment for your words, then press Send.' });
      }
      return;
    }
    let history = getChatHistoryLoad();
    if (history.status !== 'ready' || needsLatestHistory()) {
      // FIX17-E2E: clicking Send while chats were still loading
      // silently did nothing — the customer could not tell whether
      // the message went. Say so plainly; the draft stays put.
      if (elements.messageInput?.value.trim()) {
        showToast({ type: 'info', title: 'Still loading your chats',
          message: 'Your message is kept in the box — send it again in a moment.' });
      }
      return;
    }
    const draft = elements.messageInput?.value || '';
    const text = draft.trim();
    const files = getAttachedFiles();
    const source = projectSource;
    // FIX35-A: words typed while this send is starting (lazy
    // chunks/routing/upload wait) are the NEXT draft, not part of
    // this prompt. They used to glue onto the sent words — or the
    // send silently cancelled when the box no longer matched.
    // Appended words survive as the new draft; editing the sent
    // words themselves still cancels plainly via the checks below.
    const draftSuffix = () => {
      const value = elements.messageInput?.value || '';
      return value.startsWith(draft) ? value.slice(draft.length) : null;
    };
    const clearSentDraft = () => {
      const suffix = draftSuffix();
      if (suffix === null || !elements.messageInput) return false;
      elements.messageInput.value = suffix.replace(/^[ \t]+/, '');
      elements.messageInput.dispatchEvent(new Event('input', { bubbles: true }));
      autoResizeTextarea();
      return true;
    };
    // FIX8-CHAT: temporary chat never writes/reads outside itself;
    // refuse plainly, keep the draft (read-only commands still work).
    if (temporaryMode && text && !files.length && !source) {
      let blocked = /^(?:please\s+)?(?:hey\s+)?(?:sangam[,!\s]+)?(?:please\s+)?(?:(?:make|take|create|save) a note|take note|note(?: that)?\b|remember that|remind me\b|(?:set (?:a )?)?timer for\b|undo\b|what needs (?:me|my attention)|(?:anything|does anything) need me|what happened|status digest|(?:turn (?:on|off) )?spoken replies(?: (?:on|off))?|speak replies|mute replies|(?:speak|read|stop speaking|stop reading|don't speak|do not speak) (?:replies|responses|answers))/i
        .test(text) || /^\/spec(\s|$)/.test(text);
      if (!blocked) {
        try {
          const { parseOpenIntent } = await import('./surface_actions.js');
          blocked = Boolean(parseOpenIntent(text));
        } catch { /* pre-routing must never block sending */ }
      }
      if (blocked) {
        showToast({ type: 'info', title: 'Temporary chat is not saved',
          message: 'That would save or open something outside this temporary chat. Turn Temporary off to use it — your draft is kept.' });
        return;
      }
    }
    // P3-51: a message starting with /spec is a command, not a
    // prompt — route it to the spec workflow instead of sending it.
    // (The slash menu handles the bare "/spec" token; this catches
    // "/spec <title>" typed in full, where the menu has closed.)
    if (/^\/spec(\s|$)/.test(text)) {
      // FIX6-CHAT: like instant commands, /spec queues behind a
      // streaming reply instead of running over it, and never
      // clears text while attachments stay behind.
      if (getIsGenerating() && files.length === 0 && !source) {
        if (queueFollowUp(text, { clearComposer: false })) clearSentDraft();
        return;
      }
      if (files.length || source) {
        showToast({ type: 'info', title: 'Remove attachments to use /spec' });
        return;
      }
      const title = text.replace(/^\/spec\s*/, '');
      // FIX5-CHAT-VOICE: clear only after it opened, and only the
      // words that were sent — a failure kept the draft.
      await openSpecWorkflow(title);
      clearSentDraft();
      return;
    }

    if (!text && files.length === 0) {
      elements.messageInput?.focus({ preventScroll: true });
      return;
    }
    // P47-SURFACE-SETTINGS deterministic pre-routing (REQ-C §7):
    // "open image tab" is done by Sangam itself, visibly, before any
    // model call — it works with a weak model or no model at all.
    // A compound ask ("open image tab and create a cat") opens
    // first, then the model does the rest of the same message.
    // P48-WAKE
    // what needs me, note/reminder, calculate, spoken replies,
    // stop/undo — no model, no key, no net. Typed and spoken
    // turns share this send, so both get them. The exchange is
    // shown in the transcript (local only, not saved to chat
    // history; a saved note/reminder itself persists) and spoken
    // when a voice session or spoken-by-default is on.
    // FIX4-CHAT-VOICE: while a reply is streaming, an instant
    // command queues like any follow-up — running it now appended
    // its exchange after the streaming node, out of order, and its
    // spoken reply talked over the stream.
    if (text && files.length === 0 && !source && !getIsGenerating()
        && elements.messageInput?.value === draft) {
      try {
        const instant = await import('./instant_commands.js');
        if (instant.isInstantCandidate(text)
            && elements.messageInput?.value === draft) {
          const done = await instant.tryInstantCommand(text);
          if (done?.rateLimited) {
            // FIX48-E: rate-limited — plain wait, draft kept.
            const wait = done.retryAfterSeconds
              ? ` Wait about ${done.retryAfterSeconds} seconds, then send again.`
              : ' Wait a few seconds, then send again.';
            showToast({ type: 'info',
              title: 'Too many quick commands',
              message: `Sangam is catching its breath.${wait} Your words are kept.` });
            return;
          }
          if (done) {
            // FIX5: it already ran — show the exchange even if the
            // user typed more meanwhile; only clear untouched words.
            showFailedTurn(null);
            hideFollowupChips();
            // FIX33-A: an instant exchange is a real conversation —
            // the welcome greeting/suggestions must leave, exactly as
            // on a model send (they stayed above the messages).
            elements.welcomeScreen?.classList.add('hidden');
            elements.errorState?.classList.add('hidden');
            clearSentDraft();
            const userMsg = { role: 'user', content: text,
              created_at: new Date().toISOString() };
            const replyMsg = { role: 'assistant',
              content: `${done.message}\n\n— Instant command, `
                + 'no model used.',
              created_at: new Date().toISOString() };
            setMessages([...getMessages(), userMsg, replyMsg]);
            elements.messages?.appendChild(buildMessageNode(userMsg));
            elements.messages?.appendChild(buildMessageNode(replyMsg));
            scrollToBottom(true);
            import('../voice/voice.js')
              .then((m) => m.maybeAutoSpeak(done.message))
              .catch(() => {});
            return;
          }
        }
      } catch { /* instant path must never block sending */ }
    }
    if (text && files.length === 0 && !source && !getIsGenerating()) {
      try {
        const surfaceActions = await import('./surface_actions.js');
        if (elements.messageInput?.value === draft) {
          const intent = surfaceActions.parseOpenIntent(text);
          if (intent?.pure) {
            const opened = await surfaceActions.executeVisibleAction({
              kind: 'open_surface', surface_id: intent.surfaceId,
              title: surfaceActions.SURFACE_TITLES[intent.surfaceId],
            });
            // FIX5: words clear only once the surface really opened.
            if (opened) clearSentDraft();
            if (opened) return;
          }
          if (intent && !getIsGenerating()) {
            await surfaceActions.executeVisibleAction({
              kind: 'open_surface', surface_id: intent.surfaceId,
              title: surfaceActions.SURFACE_TITLES[intent.surfaceId],
            });
            if (draftSuffix() === null) return;
          }
        }
      } catch { /* pre-routing must never block sending */ }
    }
    if (getIsGenerating()) {
      // P7-1: queue the follow-up; it sends in order when the reply
      // finishes. Attachments cannot queue (their uploads belong to
      // the current turn), so say so instead of dropping them.
      if (text && files.length === 0 && !source) {
        if (queueFollowUp(text, { clearComposer: false })) clearSentDraft();
      }
      else showToast({ type: 'info', title: 'Wait for this reply to finish to send attachments' });
      return;
    }
    if (temporaryMode && (files.length || source)) {
      showToast({ type: 'info', title: 'Temporary chat is text-only', message: 'Remove attachments to send, or turn Temporary off.' });
      return;
    }
    // P51B82-A: a plain error keeps the failed turn AND returns
    // its words to the box; Enter then appended the same prompt
    // again. Resending those exact words retries that turn.
    const failedLatest = getMessages().at(-1);
    const failedRecovery = failedLatest?.role === 'user'
      && !failedLatest.id && !files.length && !source
      && text === failedLatest.content.trim()
      ? interruptedReplies.get(failedLatest) : null;
    if (failedRecovery) {
      const pending = pendingForChat(getActiveChatId())
        || rearmRestoredPendingDraft(getActiveChatId())
        || rememberPendingSubmittedDraft(getActiveChatId(), draft);
      if (!clearSentDraft()) elements.messageInput.value = '';
      scheduleDraftSnapshot();
      runGeneration({ ...failedRecovery, pendingDraftId: pending?.id });
      return;
    }
    let agentMode = !temporaryMode && getAgentModeEnabled();
    let councilMode = !temporaryMode && isPinned && getMode() === 'council';
    if ((agentMode || councilMode) && (files.length || source)) {
      showToast({ type: 'info', title: source ? 'Switch to Chat to use the project source' : 'Switch to Chat to use attachments' });
      return;
    }
    let initialModel = getWorkspaceModel();
    if (!initialModel && getModelCatalogState() === 'loading') {
      // FIX49-E: a first send while the model list is still
      // loading was refused with "Connect a model first" even
      // though Ollama was connected — the customer had to
      // notice the transient toast and send again by hand.
      // Wait for the catalogue (Escape cancels, editing the
      // draft cancels), then send the same words.
      showToast({ type: 'info', title: 'Loading your model',
        message: 'Your message will send as soon as the model is ready.' });
      const modelDeadline = Date.now() + 120000;
      const modelAttempt = sendAttempt;
      // Wait for the model AND the chat list: either finishing
      // during the wait replaces its snapshot, and
      // isCurrentSend() would then silently cancel this send.
      while (Date.now() < modelDeadline
          && (!initialModel
            || getChatHistoryLoad().status !== 'ready')
          && (getModelCatalogState() === 'loading'
            || getChatHistoryLoad().status !== 'ready')) {
        await new Promise((resolve) => setTimeout(resolve, 250));
        if (modelAttempt !== sendAttempt || draftSuffix() === null
            || getIsGenerating()) {
          showToast({ type: 'info',
            message: 'Queued send cancelled — your draft is kept.' });
          return;
        }
        initialModel = getWorkspaceModel();
      }
      initialModel = initialModel || getWorkspaceModel();
      if (getChatHistoryLoad().status === 'ready') {
        history = getChatHistoryLoad();
      }
      agentMode = !temporaryMode && getAgentModeEnabled();
      councilMode = !temporaryMode && isPinned
        && getMode() === 'council';
    }
    if (!initialModel && getModelCatalogState() === 'loading') {
      showToast({ type: 'info', title: 'Still loading your model',
        message: 'Your draft is kept — send it again in a moment.' });
      return;
    }
    if (!initialModel) {
      showToast({ type: 'info', title: 'Connect a model first', message: isPinned
        ? 'Your draft is saved. Connect a provider or start Ollama, then send — notes, documents and automations already work without AI.'
        : 'Choose an available model for this Chat tab. Your draft is saved.' });
      return;
    }
    if (files.some((f) => f.uploading)) {
      // P8-CHAT-2 attachment queue: wait for uploads, then send. A
      // failed upload removes its placeholder — that holds the queue
      // (never send without the file the user attached).
      showToast({ type: 'info',
        message: 'Queued — this will send when the upload finishes.' });
      const deadline = Date.now() + 180000;
      const uploadAttempt = sendAttempt;
      while (files.some((f) => f.uploading) && Date.now() < deadline) {
        await new Promise((resolve) => setTimeout(resolve, 250));
        if (uploadAttempt !== sendAttempt
            || draftSuffix() === null
            || getAttachedFiles() !== files || getIsGenerating()) {
          showToast({ type: 'info',
            message: 'Queued send cancelled — the draft changed.' });
          return;
        }
      }
      if (files.some((f) => f.uploading)
          || files.some((f) => !getAttachedFiles().includes(f))) {
        showToast({ type: 'error',
          message: 'An upload did not finish, so nothing was sent. Check the attachments and try again.' });
        return;
      }
    }
    const recording = files.find((file) => file.audioFile);
    const audioFile = recording?.audioFile;
    const prompt = composePrompt(text, files);
    if (prompt.length > MAX_CHAT_PROMPT_LENGTH) {
      showToast({ type: 'info', title: 'Message is too long', message: 'Shorten the draft or remove a transcript.' });
      return;
    }
    const uploadedImages = files.flatMap((file) => file.uploadedImage ? [file.uploadedImage] : []);
    const requireImageInput = uploadedImages.length > 0;
    if (requireImageInput && !supportsComposerImages()) {
      showToast({ type: 'info', title: 'Choose a model that accepts Chat images' });
      return;
    }

    const attempt = ++sendAttempt;
    const initialMode = isPinned ? getMode() : effectiveTaskMode;
    const readWebSearch = () => isPinned ? isToolEnabled('web_search') : getWebSearchEnabled();
    const webSearch = readWebSearch();
    const skipTools = skipModelToolsForDraft();
    const toolNames = toolNamesForDraft();
    const replyMedia = replyMediaChoice?.modelId === initialModel.id ? replyMediaChoice.kind : undefined;
    if (audioFile) {
      if (initialMode !== 'chat' || initialModel.provider !== 'openai'
          || initialModel.capabilities?.chat_audio_input !== true || replyMedia !== 'audio') {
        showToast({ type: 'info', title: 'Transcribe the recording or select GPT-Audio-1.5 and an Audio reply in Chat' });
        return;
      }
      if (files.length !== 1 || source || (webSearch && getSetting('webSearchEnabled') !== false)) {
        showToast({ type: 'info', title: 'Send one recording with your message', message: 'Remove other attachments and the project source, and turn off web search.' });
        return;
      }
      if (recording.ext !== 'wav' || !CHAT_WAV_MIMES.has(audioFile.type) || !audioFile.size || audioFile.size > MAX_CHAT_WAV_BYTES) {
        showToast({ type: 'info', title: 'Use a WAV file up to 2 MB and 60 seconds, or transcribe the recording' });
        return;
      }
    }
    let expectedModel = initialModel;
    const sendChatId = getActiveChatId();
    const isCurrentSend = () => {
      const model = getWorkspaceModel();
      // FIX49-E: startup loads replace the history object (and
      // the empty attachments array) while a first send waits
      // for the model catalogue; identity checks then silently
      // cancelled the send. Same chat + history ready is the
      // same send; switching chats still cancels.
      const historyCurrent = getChatHistoryLoad() === history
        || (getChatHistoryLoad().status === 'ready'
          && getActiveChatId() === sendChatId);
      const filesCurrent = getAttachedFiles() === files
        || (files.length === 0 && getAttachedFiles().length === 0);
      return attempt === sendAttempt && historyCurrent && !getIsGenerating()
        && draftSuffix() !== null && filesCurrent && projectSource === source
        && getAgentModeEnabled() === agentMode && (isPinned ? getMode() : effectiveTaskMode) === initialMode
        && model?.id === expectedModel.id && model?.provider === expectedModel.provider
        && readWebSearch() === webSearch && skipModelToolsForDraft() === skipTools && toolNamesForDraft() === toolNames
        && replyMediaChoice?.kind === replyMedia
        && (!audioFile || (getActiveTabId() === tabId && recording.audioFile === audioFile && !recording.uploading));
    };

    // Routing: check if a rule matches this message (backend evaluation).
    // P7-1: temporary chat uses the chosen model as-is.
    try {
      if (temporaryMode) throw Object.assign(new Error('temporary'), { temporarySkip: true });
      const { evaluateRoutes } = await import('../routing/routes.js');
      if (!isCurrentSend()) return;
      const routedModel = requireImageInput || replyMedia ? null : await evaluateRoutes(text);
      if (!isCurrentSend()) {
        if (attempt === sendAttempt && getChatHistoryLoad() === history && getWorkspaceModel()?.id !== initialModel.id) {
          showToast({ type: 'info', title: 'Model selection changed. Review your draft and send again.' });
        }
        return;
      }
      if (routedModel) {
        const match = getModels().find((m) => m.id === routedModel);
        if (match) {
          if (match.provider !== initialModel.provider) {
            const from = getProviderDisplayInfo(initialModel.provider).label;
            const to = getProviderDisplayInfo(match.provider).label;
            const contents = draftDeliveryNotes(match, files, source, agentMode || councilMode);
            const approved = await showConfirmDialog({
              title: 'Send with a different model?',
              message: `A routing rule selected ${match.name} (${to}). The draft was set to ${from}.\n\n`
                + contents.join('\n') + '\n\nSend this reply request?',
              confirmLabel: 'Send',
              danger: false,
            });
            if (!approved || !isCurrentSend()) return;
          }
          expectedModel = match;
          if (isPinned) {
            chooseChatModel(match);
          } else {
            setWorkspaceModelId(match.id);
            renderWorkspaceModels();
          }
          showToast({ type: 'info', title: 'Routed', message: `Using ${match.name} (routing rule)` });
        }
      }
    } catch (error) {
      if (!error?.temporarySkip && isCurrentSend()) {
        showToast({ type: 'info', title: 'Routing check could not run',
          message: `Sending with ${initialModel.name} as chosen.` });
      }
    }

    if (!isCurrentSend()) return;
    if (requireImageInput && !supportsComposerImages()) return;
    const originModel = getWorkspaceModel();
    if (files.some((file) => file.isImage && !acceptsChatImageExtension(file.ext, originModel))) {
      showToast({ type: 'info', title: 'Use PNG, JPEG or WebP images with this model' });
      return;
    }
    let audioInput;
    if (audioFile) {
      const approvedWav = await showConfirmDialog({
        title: 'Send the original WAV recording?',
        message: 'Send the original WAV recording to OpenAI for this Audio reply? Sangam uses the original for this request only and saves the prompt and generated reply in this conversation.',
        confirmLabel: 'Send',
        danger: false,
      });
      if (!approvedWav) return;
      try {
        audioInput = await encodeChatWav(audioFile);
      } catch {
        if (isCurrentSend()) showToast({ type: 'error', title: 'Could not read the WAV recording' });
        return;
      }
      if (!isCurrentSend()) return;
    }
    document.dispatchEvent(new CustomEvent('sangam:before-send'));
    elements.welcomeScreen?.classList.add('hidden');
    const originChatId = getActiveChatId();
    const originHistoryGuard = historyGuardFor(originChatId);
    const originModelId = originModel?.id || '';
    const allowTools = projectAllowsModelTools && !skipTools && toolNames?.length !== 0
      && (!originModel?.capabilities?.chat_tools_requires_reasoning_off
        || modelSupportsChatTools(originModel, composerReasoningEffort()));
    const fileIds = files.map((file) => file.id).filter(Boolean);
    const mediaIds = files.map((file) => file.mediaId).filter(Boolean);
    const userMsg = {
      role: 'user', content: prompt || (audioInput ? '(Sent with a WAV recording)' : '(Sent with attached files)'), created_at: new Date().toISOString(),
      file_ids: fileIds, media_ids: mediaIds, webSearch, allowTools, toolNames,
      media: uploadedImages.map((image) => ({ ...image, vision_provider: originModel.provider })),
    };
    setMessages([...getMessages(), userMsg]);
    const userNode = buildMessageNode(userMsg);
    elements.messages?.appendChild(userNode);
    setLastUserText(userMsg.content);
    // P4-G6: hold the exact typed text as pending before clearing the
    // composer; it is cleared only when this turn succeeds.
    const pendingDraft = temporaryMode ? null : rememberPendingSubmittedDraft(originChatId, draft,
      { skipModelTools: skipTools, toolNames, webSearch });

    if (!clearSentDraft()) elements.messageInput.value = '';
    // P51B79-A: sent words live in pending, not the unsent draft;
    // the stored copy resurrected the prompt on reload. Drop it.
    if (composerDrafts.get(originChatId)?.text === draft) {
      composerDrafts.delete(originChatId);
    }
    scheduleDraftSnapshot();
    projectSource = undefined;
    replyMediaChoice = undefined;
    if (isPinned) resetMessageTools();
    else restoreDraftReplyOptions();
    autoResizeTextarea();

    setAttachedFiles([]);
    renderFileChips();
    autoscroll?.resetFollow();
    scrollToBottom(true);

    if (temporaryMode) {
      void runTemporaryGeneration(originModel);
      return;
    }
    const persistTurn = async (reply, replyNode) => {
      let chatId = originChatId;
      if (!chatId) {
        const created = await (await apiPost('/chats', {
          // P49-PERF
          // the send path replays this chat, never duplicates it.
          idempotency_key: globalThis.crypto?.randomUUID?.() || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`,
          title: plainChatTitle(userMsg.content), model: originModelId,
          ...(getSetting('newChatUsesSavedMemory') === false ? { disable_saved_memory: true } : {}),
        })).json();
        chatId = created.id;
        if (getChatHistoryLoad() === history) {
          chatUsesSavedMemory = created.use_saved_memory !== false;
          setActiveChatId(chatId);
        }
        import('../sidebar/sidebar.js').then((m) => m.loadChatList()).catch(() => {});
      }
      const saved = await (await apiPost(`/chats/${encodeURIComponent(chatId)}/messages`, {
        ...(originChatId ? originHistoryGuard : { expected_history_revision: null }),
        messages: [
          { role: 'user', content: userMsg.content },
          { role: 'assistant', content: reply.content },
        ],
      })).json();
      if (saved.history_revision !== undefined && getChatHistoryLoad() === history) {
        knownHistoryRevision = { chatId, revision: saved.history_revision };
      }
      if (saved.message_ids?.length === 2) {
        const [userId, replyId] = saved.message_ids;
        setSavedMessageId(userMsg, userNode, userId);
        setSavedMessageId(reply, replyNode, replyId);
      }
    };
    const handleTurnSaveFailure = (error) => {
      if (getChatHistoryLoad() === history && error instanceof ApiError && error.status === 409) {
        showHistoryConflict(error.message, draft, files,
          { skipModelTools: skipTools, toolNames, webSearch });
        if (elements.messageInput?.value === draft) {
          restoredPendingDraft = pendingDraft
            ? { chatId: originChatId, id: pendingDraft.id, text: draft } : null;
          clearPendingDraft(pendingDraft?.id);
        } else restorePendingSubmittedDraft(originChatId, pendingDraft?.id);
      } else {
        console.warn('[Chat] persist failed', error);
        if (getChatHistoryLoad() === history) {
          restorePendingSubmittedDraft(originChatId, pendingDraft?.id);
        }
      }
    };

    if (agentMode) {
      showFailedTurn(null);
      elements.errorState?.classList.add('hidden');
      const controller = new AbortController();
      setAbortController(controller);
      setIsGenerating(true);
      setSendButtonState(true);
      try {
        const { runAgentGeneration } = await import('./agent_mode.js');
        if (controller.signal.aborted || getChatHistoryLoad() !== history) {
          if (controller.signal.aborted && getChatHistoryLoad() === history) {
            restorePendingSubmittedDraft(originChatId, pendingDraft?.id);
          }
          return;
        }
        const answer = await runAgentGeneration({
          content: userMsg.content,
          model: originModel,
          messagesEl: elements.messages,
          scrollToBottom,
          signal: controller.signal,
          // P19-PLAN
          planFirst: getAgentPlanFirst(),
        });
        if (answer && !controller.signal.aborted && getChatHistoryLoad() === history) {
          const asstMsg = { role: 'assistant', content: answer, created_at: new Date().toISOString() };
          setMessages([...getMessages(), asstMsg]);
          try {
            await persistTurn(asstMsg);
            completePendingDraft(pendingDraft?.id);
          } catch (e) { handleTurnSaveFailure(e); }
          import('../voice/voice.js').then((m) => m.maybeAutoSpeak(answer)).catch(() => {});
        } else if (getChatHistoryLoad() === history) {
          restorePendingSubmittedDraft(originChatId, pendingDraft?.id);
        }
      } catch (err) {
        if (getChatHistoryLoad() === history) {
          restorePendingSubmittedDraft(originChatId, pendingDraft?.id);
        }
        if (!controller.signal.aborted && getChatHistoryLoad() === history) {
          showToast({ type: 'error', title: 'Agent mode could not start', message: err?.message || String(err) });
        }
      } finally {
        if (getAbortController() === controller) {
          setAbortController(null);
          setIsGenerating(false);
          setSendButtonState(false);
        }
      }
      return;
    }

    // Council mode (Batch 13): the question goes to the council panel,
    // not to a normal single-model reply. The verdict — with its vote
    // tally, minority report, and outcome-ledger entry id — is rendered
    // as the assistant message and persisted like any other chat turn,
    // so a split below the 2/3 bar is visible in Chat, never smoothed
    // into a fake consensus.
    try {
      if (getChatHistoryLoad() !== history) return;
      if (councilMode) {
        showFailedTurn(null);
        elements.errorState?.classList.add('hidden');
        const controller = new AbortController();
        setAbortController(controller);
        setIsGenerating(true);
        setSendButtonState(true);
        const intentScope = JSON.stringify([userMsg.content, originModelId]);
        if (!councilIntent || councilIntent.scope !== intentScope) {
          councilIntent = { scope: intentScope, key: globalThis.crypto?.randomUUID?.()
            || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
        }
        try {
          const res = await apiFetch('/teams/council/deliberate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ question: userMsg.content, model: originModelId, idempotency_key: councilIntent.key }),
            signal: controller.signal,
          });
          const data = await res.json().catch(() => ({}));
          if (res.ok) {
            councilIntent = null;
            if (data.deduplicated) showToast({ type: 'info', title: 'Already ran — not run twice', message: data.detail || '' });
          } else if (res.status !== 409) {
            councilIntent = null;
          }
          if (controller.signal.aborted || getChatHistoryLoad() !== history) {
            if (controller.signal.aborted && getChatHistoryLoad() === history) {
              restorePendingSubmittedDraft(originChatId, pendingDraft?.id);
            }
            return;
          }
          if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
          const tally = data.tally || {};
          const totals = Object.entries(tally.totals || {}).map(([opt, w]) => `- ${opt}: ${Number(w).toFixed(2)} / ${tally.denominator ?? ''}`).join('\n');
          const minority = (tally.dealbreakers || []).length
            ? `\n\nMinority report: dealbreaker dissent from ${tally.dealbreakers.join(', ')} — preserved even though outvoted.`
            : '';
          const split = data.split ? '\n\nNo consensus reached (below the 2/3 bar) — the split above is handed back for a human decision.' : '';
          const answer = `${data.verdict || ''}\n\nVote tally:\n${totals}${minority}${split}\n\nLedger entry: ${data.ledger_entry_id || 'n/a'} (review by ${data.review_date || 'n/a'}).`;
          const asstMsg = { role: 'assistant', content: answer, created_at: new Date().toISOString() };
          setMessages([...getMessages(), asstMsg]);
          const replyNode = buildMessageNode(asstMsg);
          elements.messages?.appendChild(replyNode);
          try {
            await persistTurn(asstMsg, replyNode);
            completePendingDraft(pendingDraft?.id);
          } catch (e) { handleTurnSaveFailure(e); }
          import('../voice/voice.js').then((m) => m.maybeAutoSpeak(answer)).catch(() => {});
        } catch (err) {
          // Definitive HTTP answer rotates; network-unknown, abort
          // and 409 still-running keep the intent for the replay.
          if (err?.status && err.status !== 409) councilIntent = null;
          if (getChatHistoryLoad() === history) {
            restorePendingSubmittedDraft(originChatId, pendingDraft?.id);
          }
          if (!controller.signal.aborted && getChatHistoryLoad() === history) {
            showToast({ type: 'error', title: 'Council run failed', message: err?.message || String(err) });
          }
        } finally {
          if (getAbortController() === controller) {
            setIsGenerating(false);
            setAbortController(null);
            setSendButtonState(false);
          }
        }
        return;
      }
    } catch {}

    if (getChatHistoryLoad() === history) {
      runGeneration({
        content: userMsg.content, fileIds, mediaIds, requireImageInput, submittedFiles: files, regenerate: false,
      webSearch, allowTools, toolNames, source, replyMedia, audioInput, audioDraft: audioInput ? draft : undefined,
        pendingDraftId: pendingDraft?.id,
      });
    }
  }

  function setSavedMessageId(message, node, id) {
    message.id = id;
    if (!node) return;
    node.dataset.id = id;
    node.querySelector('.branch-msg-btn')?.classList.remove('hidden');
    node.querySelector('.branch-model-btn')?.classList.remove('hidden');
    node.querySelector('.labels-msg-btn')?.classList.remove('hidden');
    node.querySelector('.link-msg-btn')?.classList.remove('hidden');
    node.querySelector('.share-msg-btn')?.classList.remove('hidden');
    node.querySelector('.save-project-reply-btn')?.classList.remove('hidden');
  }

  async function saveProjectReply(message) {
    const projectId = activeProjectId;
    if (!projectId || !message.id) return;
    const chatId = getActiveChatId();
    const history = getChatHistoryLoad();
    const path = `/projects/${encodeURIComponent(projectId)}/chats/${encodeURIComponent(chatId)}`;
    const saved = await (await apiPost(`${path}/replies/${encodeURIComponent(message.id)}/document`, {})).json();
    // D-P4-A2-2: under the grouped tab model there is no
    // [data-tool="knowledge.projects"] panel — Projects mounts inside the
    // Knowledge tab. Dispatch on the section's mount element, found via
    // the section tab's aria-controls panel (every mounted copy hears it,
    // e.g. a split view; an unmounted section needs no refresh — a fresh
    // mount loads the project with the document already linked).
    for (const tab of document.querySelectorAll('[data-knsection="projects"]')) {
      const panel = document.getElementById(tab.getAttribute('aria-controls') || '');
      panel?.querySelector('[data-kn-mount]')?.dispatchEvent(
        new CustomEvent('sangam:project-document-saved', { detail: { projectId } }));
    }
    if (getChatHistoryLoad() !== history || getActiveTabId() !== tabId) return;
    const { openArtifactWorkspace } = await import('../tabs/tabs.js');
    if (getChatHistoryLoad() === history && getActiveTabId() === tabId) openArtifactWorkspace(saved.id);
  }

  async function editMessage(message, content) {
    if (temporaryMode) {
      showToast({ type: 'info', title: 'Temporary chat', message: 'This conversation is not saved, so it cannot be branched or regenerated into history.' });
      return false;
    }
    const recovery = interruptedReplies.get(message);
    const messages = getMessages();
    if (!recovery || recovery.regenerate || message.id || messages.at(-1) !== message) {
      return branchMessage(message, content);
    }
    if (recovery.audioDraft !== undefined) return restoreAudioDraft(message, recovery, content);
    const model = getWorkspaceModel();
    if (getChatHistoryLoad().status !== 'ready' || needsLatestHistory() || getIsGenerating()) return false;
    if (!model) {
      showToast({ type: 'info', title: 'Model required', message: 'Select a model before resending.' });
      return false;
    }
    if (recovery.requireImageInput && (!supportsComposerImages(model) || !canReplayImages(message, model))) return false;
    if (recovery.replyMedia && !supportsReplyMedia(model, recovery.replyMedia)) {
      showToast({ type: 'info', title: 'Choose a model that can retry this reply format' });
      return false;
    }
    if (recovery.source && recovery.model.provider !== model.provider) {
      const provider = getProviderDisplayInfo(model.provider).label;
      const approvedResend = await showConfirmDialog({
        title: 'Send to a different provider?',
        message: `Send the edited message and selected project source excerpt to ${provider}?`,
        confirmLabel: 'Send',
        danger: false,
      });
      if (!approvedResend) return false;
    }
    setMessages([...messages.slice(0, -1), { ...message, content }]);
    setLastUserText(content);
    renderMessages();
    const pending = pendingForChat(getActiveChatId())
      || rearmRestoredPendingDraft(getActiveChatId());
    const pendingDraft = pending
      ? rememberPendingSubmittedDraft(getActiveChatId(), content,
        { skipModelTools: !recovery.allowTools, toolNames: recovery.toolNames,
          webSearch: recovery.webSearch }, pending.id)
      : rememberPendingSubmittedDraft(getActiveChatId(), content,
        { skipModelTools: !recovery.allowTools, toolNames: recovery.toolNames,
          webSearch: recovery.webSearch });
    runGeneration({ ...recovery, content, model, pendingDraftId: pendingDraft?.id });
    return true;
  }

  async function branchMessage(message, content = null, model = getWorkspaceModel()) {
    if (temporaryMode) {
      showToast({ type: 'info', title: 'Temporary chat', message: 'This conversation is not saved, so it cannot be branched or regenerated into history.' });
      return false;
    }
    const history = getChatHistoryLoad();
    const messages = getMessages();
    const index = messages.indexOf(message);
    if (history.status !== 'ready' || getIsGenerating() || index === -1) return false;
    if (!model) {
      showToast({ type: 'info', title: 'Model required', message: 'Select a model before branching.' });
      return false;
    }
    if (content !== null && !canReplayImages(message, model)) return false;
    const sourceId = getActiveChatId();
    if (!sourceId && content !== null) {
      setMessages([...messages.slice(0, index), { ...message, content }]);
      setLastUserText(content);
      renderMessages();
      const pendingDraft = rememberPendingSubmittedDraft(null, content);
      runGeneration({ content, ...promptOptions(message), regenerate: false,
        pendingDraftId: pendingDraft?.id });
      return true;
    }
    if (!sourceId || !message.id) {
      showToast({ type: 'info', title: 'Reopen the conversation to branch from this message' });
      return false;
    }

    const branchScope = `${sourceId}:${message.id}:${content || ''}:${model.id}`;
    if (branchIntent?.scope !== branchScope) {
      branchIntent = { scope: branchScope,
        key: globalThis.crypto?.randomUUID?.() || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
    }
    const branch = await (await apiPost(`/chats/${encodeURIComponent(sourceId)}/branches`, {
      message_id: message.id, content, model: model.id, idempotency_key: branchIntent.key,
    })).json();
    branchIntent = null;
    const sidebar = await import('../sidebar/sidebar.js');
    sidebar.loadChatList();
    if (getChatHistoryLoad() !== history || getMessages() !== messages || getActiveTabId() !== tabId) {
      showToast({ type: 'info', title: 'Branch saved in Chat history' });
      return true;
    }

    const opening = openConversation(branch.id);
    const branchHistory = getChatHistoryLoad();
    await opening;
    if (content !== null && getChatHistoryLoad() === branchHistory && branchHistory.status === 'ready'
        && getActiveChatId() === branch.id && getActiveTabId() === tabId) {
      const pending = pendingForChat(sourceId) || rearmRestoredPendingDraft(sourceId);
      runGeneration({ content, ...promptOptions(getMessages().at(-1)), regenerate: true,
        webSearch: message.webSearch, model, pendingDraftId: pending?.id });
    }
    return true;
  }

  function branchWithModel(response) {
    const messages = getMessages();
    const index = messages.indexOf(response);
    const prompt = index > 0 ? messages.slice(0, index).findLast((message) => message.role === 'user') : null;
    if (modelBranchDialog?.open) return;
    if (getIsGenerating()) {
      showToast({ type: 'info', title: 'Wait for this reply to finish',
        message: 'Works once this reply is done.' });
      return;
    }
    if (!prompt?.id || !getActiveChatId()) {
      showToast({ type: 'info', title: 'Reopen the conversation to branch from this message' });
      return;
    }
    const alternatives = getModels().filter((model) => model.id !== response.model);
    if (!alternatives.length) {
      showToast({ type: 'info', title: 'Connect another model to create a model branch' });
      return;
    }
    const dialog = document.createElement('dialog');
    modelBranchDialog = dialog;
    dialog.className = 'file-preview-dialog';
    dialog.setAttribute('aria-labelledby', 'chatBranchModelTitle');
    dialog.innerHTML = `
      <h2 id="chatBranchModelTitle">Branch with another model</h2>
      <form>
        <label>Branch model <select class="provider-key-input" required autofocus></select></label>
        <p role="status"></p>
        <button type="button" data-cancel class="btn-secondary">Cancel</button>
        <button type="submit" class="btn-primary">Create branch and reply</button>
      </form>`;
    const picker = dialog.querySelector('select');
    const submit = dialog.querySelector('[type="submit"]');
    const cancel = dialog.querySelector('[data-cancel]');
    const status = dialog.querySelector('[role="status"]');
    picker.append(new Option('Choose a model', ''));
    for (const model of alternatives) picker.add(new Option(model.name, model.id));
    const reply = elements.messages?.querySelector(`[data-id="${CSS.escape(response.id)}"] .msg-more-btn`);
    cancel.addEventListener('click', () => dialog.close());
    dialog.addEventListener('cancel', (event) => { if (submit.disabled) event.preventDefault(); });
    dialog.addEventListener('close', () => {
      if (modelBranchDialog === dialog) modelBranchDialog = undefined;
      dialog.remove();
      if (reply?.isConnected) reply.focus();
    });
    dialog.querySelector('form').addEventListener('submit', async (event) => {
      event.preventDefault();
      if (submit.disabled) return;
      const model = getModels().find((item) => item.id === picker.value);
      if (!model) { status.textContent = 'Choose an available model.'; return; }
      if (prompt.media?.some((item) => item.requires_vision)
          && (!supportsComposerImages(model) || !canReplayImages(prompt, model))) {
        status.textContent = 'This model cannot reuse the saved image. Attach the image to a new message for that model.';
        return;
      }
      submit.disabled = cancel.disabled = picker.disabled = true;
      try {
        if (await branchMessage(prompt, prompt.content, model)) dialog.close();
        else status.textContent = 'The conversation changed. Reopen this action and try again.';
      } catch (error) {
        status.textContent = error.message;
      } finally {
        submit.disabled = cancel.disabled = picker.disabled = false;
      }
    });
    document.body.appendChild(dialog);
    dialog.showModal();
  }

  /**
   * Regenerate last assistant response.
   */
  function regenerate(response) {
    if (temporaryMode) {
      showToast({ type: 'info', title: 'Temporary chat', message: 'Send a new message instead — temporary replies are not saved.' });
      return;
    }
    if (getIsGenerating()) {
      showToast({ type: 'info', title: 'Wait for this reply to finish',
        message: 'Regenerate works once the current reply is done.' });
      return;
    }
    if (getChatHistoryLoad().status !== 'ready' || needsLatestHistory() || !getLastUserText()) {
      showToast({ type: 'info', title: 'Regenerate is not ready yet', message: 'Wait for loading to finish.' });
      return;
    }
    const messages = getMessages();
    const latest = messages.at(-1);
    if (response && response !== latest) {
      showToast({ type: 'info', title: 'Only the latest reply can be regenerated',
        message: 'Use Branch from here on this message to retry from this point.' });
      return;
    }
    if (latest?.generation?.audio_input) {
      showToast({ type: 'info', title: 'Attach the original WAV to a new message to use it again' });
      return;
    }
    const interrupted = interruptedReplies.get(latest);
    if (interrupted?.audioDraft !== undefined) return restoreAudioDraft(latest, interrupted);
    const model = latest?.model ? getModels().find((item) => item.id === latest.model) : getWorkspaceModel();
    if (!model) {
      showToast({ type: 'info', title: 'Original model unavailable', message: 'Reconnect it or choose Branch with another model.' });
      return;
    }

    // FIX6-CHAT: validate everything runGeneration can refuse on
    // BEFORE removing an unsaved reply from the transcript — a
    // refusal after removal simply lost the reply.
    const effective = interrupted || {};
    const effectiveModel = effective.model || model;
    if (effective.requireImageInput
        && (!supportsComposerImages(effectiveModel)
          || !canReplayImages(messages.findLast((m) => m.role === 'user'), effectiveModel))) return;
    if (effective.replyMedia && !supportsReplyMedia(effectiveModel, effective.replyMedia)) {
      showToast({ type: 'info', title: 'Choose a model that can retry this reply format' });
      return;
    }
    // FIX27-A: the replaced reply node dropped focus to <body>;
    // land in the composer once every refusal above has passed.
    elements.messageInput?.focus();
    const replaceResponse = latest?.role === 'assistant' && latest.id && getActiveChatId() ? latest : null;
    const prompt = messages.findLast((message) => message.role === 'user');
    const options = {
      content: getLastUserText(), ...promptOptions(prompt), regenerate: true, model,
      replyMedia: latest?.generation?.reply_media,
      ...(typeof latest?.generation?.web_search === 'boolean' ? { webSearch: latest.generation.web_search } : {}),
      ...(latest?.generation?.allow_tools === false ? { allowTools: false } : {}),
      ...(Array.isArray(latest?.generation?.tool_names)
        ? { toolNames: readModelToolSelection(latest.generation.tool_names) } : {}),
    };
    const pending = pendingForChat(getActiveChatId())
      || rearmRestoredPendingDraft(getActiveChatId());
    if (replaceResponse) {
      return runGeneration({ ...options, replaceResponse, pendingDraftId: pending?.id });
    }
    if (latest?.role === 'assistant') {
      setMessages(messages.slice(0, -1));
      renderMessages();
    }

    runGeneration({ ...(interrupted || options), pendingDraftId: pending?.id });
  }

  function restoreAudioDraft(message, recovery, draft = recovery.audioDraft) {
    const input = elements.messageInput;
    const messages = getMessages();
    if (!input || !message || message.role !== 'user' || message.id || messages.at(-1) !== message
        || getIsGenerating() || needsLatestHistory()) return false;
    if (input.value || getAttachedFiles().length) {
      showToast({ type: 'info', title: 'Clear the current draft before restoring the recording' });
      return false;
    }
    const remaining = messages.slice(0, -1);
    setMessages(remaining);
    setLastUserText(remaining.findLast((item) => item.role === 'user')?.content || '');
    input.value = draft;
    restoreDraftReplyOptions({ skipModelTools: !recovery.allowTools, toolNames: recovery.toolNames, webSearch: false });
    setAttachedFiles(recovery.submittedFiles);
    const model = getWorkspaceModel();
    if (model?.id === recovery.model.id && supportsReplyMedia(model, 'audio')) {
      replyMediaChoice = { modelId: model.id, kind: 'audio' };
    }
    elements.errorState?.classList.add('hidden');
    renderMessages();
    renderFileChips();
    autoResizeTextarea();
    input.focus();
    return true;
  }

  function continueResponse(response, autoContinueCount = 0) {
    const interrupted = interruptedReplies.get(response);
    if (getIsGenerating()) {
      showToast({ type: 'info', title: 'Wait for this reply to finish',
        message: 'Continue works once the current reply is done.' });
      return;
    }
    if (getMessages().at(-1) !== response
        || (typeof response.content === 'string' && response.content.length > 100_000)) {
      showToast({ type: 'info', title: 'Only the latest reply can be continued',
        message: 'Use Branch from here on this message to carry on from this point.' });
      return;
    }
    const pending = pendingForChat(getActiveChatId())
      || rearmRestoredPendingDraft(getActiveChatId());
    if (interrupted) {
      if (interrupted.audioDraft !== undefined) return;
      return runGeneration({ ...interrupted, resumeResponse: response,
        pendingDraftId: pending?.id });
    }
    // P47-UI40: a saved reply cut at the length limit continues in
    // place — resumeResponse carries the prefix, replaceResponse
    // makes the server replace that reply instead of duplicating it.
    // FIX44-A: incomplete code continues like a length cut.
    const incompleteCode = hasUnclosedCodeFence(response.content);
    if ((response.generation?.truncated !== true && !incompleteCode) || temporaryMode
        || getChatHistoryLoad().status !== 'ready' || needsLatestHistory()
        || getIsGenerating() || !getLastUserText()) {
      showToast({ type: 'info', title: 'This reply cannot be continued here',
        message: temporaryMode ? 'Temporary replies are not saved.' : 'Wait for loading to finish.' });
      return;
    }
    const model = response.model
      ? getModels().find((item) => item.id === response.model) : getWorkspaceModel();
    if (!model) {
      showToast({ type: 'info', title: 'Original model unavailable', message: 'Reconnect it or choose Branch with another model.' });
      return;
    }
    const prompt = getMessages().findLast((message) => message.role === 'user');
    return runGeneration({
      content: getLastUserText(), ...promptOptions(prompt), regenerate: true, model,
      resumeResponse: response,
      replaceResponse: response.id && getActiveChatId() ? response : null,
      ...(typeof response.generation?.web_search === 'boolean'
        ? { webSearch: response.generation.web_search } : {}),
      ...(response.generation?.allow_tools === false ? { allowTools: false } : {}),
      // FIX8-CHAT: restore tool selection + reply format.
      ...(Array.isArray(response.generation?.tool_names)
        ? { toolNames: readModelToolSelection(response.generation.tool_names) } : {}),
      replyMedia: response.generation?.reply_media,
      pendingDraftId: pending?.id,
      autoContinueCount,
    });
  }

  /**
   * Core generation logic with SSE streaming.
   */
  async function runGeneration({
    content, fileIds, mediaIds, requireImageInput = false, submittedFiles, regenerate, resumeResponse, replaceResponse, webSearch = false,
    taskMode = (isPinned ? getMode() : elements.taskMode?.value) === 'analyze' ? 'analyze' : 'chat',
    routingMode = isPinned ? getMode() : elements.taskMode?.value,
    allowTools = true, toolNames = null, source, retryAttemptId, replyMedia, audioInput, audioDraft, pendingDraftId,
    model = getWorkspaceModel(), budgetConfirmed = false, autoContinueCount = 0,
  }) {
    const history = getChatHistoryLoad();
    if (history.status !== 'ready' || needsLatestHistory() || getIsGenerating()) return;
    releaseInlineChatAudio(findRoot());
    const previousReply = resumeResponse || replaceResponse;
    if (previousReply && getMessages().at(-1) !== previousReply) return;
    if (!model) {
      showToast({ type: 'info', title: 'Model required', message: 'Select a model before sending a message.' });
      return;
    }
    if (requireImageInput && !supportsComposerImages(model)) {
      showToast({ type: 'info', title: 'Choose a model that accepts Chat images' });
      return;
    }
    if (replyMedia && !supportsReplyMedia(model, replyMedia)) {
      showToast({ type: 'info', title: 'This model cannot generate the requested reply format' });
      return;
    }
    const prompt = getMessages().findLast((message) => message.role === 'user');
    if (requireImageInput && !canReplayImages(prompt, model)) return;

    const controller = new AbortController();
    setAbortController(controller);
    const genId = ++_genCounter;
    const genChatId = getActiveChatId();
    const messagesEl = elements.messages;
    const previousReplyNode = previousReply ? messagesEl?.lastElementChild : null;
    const recoveryOptions = { content, fileIds, mediaIds, requireImageInput, submittedFiles, regenerate, webSearch,
      taskMode, allowTools, toolNames, model, source, retryAttemptId, replyMedia, audioDraft, pendingDraftId };
    const isStale = () => genId !== _genCounter || elements.messages !== messagesEl
      || getChatHistoryLoad() !== history || getActiveChatId() !== genChatId;
    setIsGenerating(true);
    setSendButtonState(true);
    const workspaceId = isPinned ? null : findRoot().closest('.tool-tab-body')?.id;
    const jobId = workspaceId ? startJob({
      kind: 'chat', title: plainChatTitle(content), model: model.id, workspaceId,
      abort: () => controller.abort(),
    }) : null;
    clearStreamCache();
    await new Promise((r) => setTimeout(r, 0));
    if (isStale() || controller.signal.aborted) {
      if (jobId) finishJob(jobId, 'stopped');
      const latest = getMessages().at(-1);
      if (!isStale() && latest?.role === 'user') {
        interruptedReplies.set(latest, recoveryOptions);
        if (snapshotInterruptedState()) clearPendingDraft(pendingDraftId);
      }
      if (getAbortController() === controller) {
        setIsGenerating(false);
        setAbortController(null);
        setSendButtonState(false);
      }
      return;
    }

    const genStartedAt = Date.now();
    // FIX41-B
    // auto-continue is safe (see the final-message branch below).
    let autoContinueMsg = null;

    elements.errorState?.classList.add('hidden');
    // P51-FIX
    // "Why did the last reply fail?" link must not float over it.
    // If this attempt fails, its own failure link is shown then.
    showFailedTurn(null);
    // P51-FIX
    // consumed, and the floating menu must not cover the reply
    // or a Retry button.
    composerMoreOpen = false;
    // FIX2-CHAT: close only THIS workspace's More menu — sending in
    // one chat tab must not collapse another tab's open menu.
    if (elements.composerMore) elements.composerMore.hidden = true;
    elements.composerMoreBtn?.setAttribute('aria-expanded', 'false');
    const info = getProviderInfo(model);
    // FIX5-CHAT-VOICE: a clarification card from an earlier turn
    // is spent once any new generation starts.
    elements.messages?.querySelectorAll('.clarify-btn:not([disabled])')
      .forEach((b) => { b.disabled = true; });

    const typingNode = document.createElement('div');
    typingNode.className = 'msg assistant';
    typingNode.setAttribute('role', 'article');
    typingNode.setAttribute('aria-label', `Response from ${escapeHtml(model.name)}, generating`);
    typingNode.style.setProperty('--provider-color', info.color);
    // FIX45-A: same-model repeat, no meta live or final (no jump).
    const prevReply = getMessages().findLast((m) => m.role === 'assistant'
      && m !== previousReply);
    const repeatMeta = Boolean(prevReply
      && (getModels().find((m) => m.id === prevReply.model)?.name
        || prevReply.model) === model.name
      && getSetting('showMessageTimes') !== true);
    typingNode.innerHTML = `
      <div class="msg-avatar" style="color:color-mix(in srgb, ${info.color} 50%, var(--text-primary))" aria-hidden="true"><i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i></div>
      <div class="msg-body">
        ${repeatMeta ? '' : `<div class="msg-meta"><span class="msg-author">${escapeHtml(model.name)}</span>${model.name.toLowerCase().includes(info.label.toLowerCase()) ? '' : `<span class="msg-provider-tag" style="color:color-mix(in srgb, ${info.color} 50%, var(--text-primary))">${escapeHtml(info.label)}</span>`}</div>`}
        <article class="assistant-response" data-test-id="assistant-response" aria-busy="true"></article>
      </div>`;
    messagesEl?.appendChild(typingNode);
    if (previousReplyNode && (resumeResponse || replaceResponse)) {
      // P51B2-A
      // (Claude/ChatGPT): the old reply hides while the new one
      // streams in this node — regenerate used to stack the new
      // reply below the old, then swap. Every failure/stop path
      // below restores it; success removes it as before.
      previousReplyNode.hidden = true;
      if (resumeResponse) {
        const seedEl = typingNode.querySelector('.assistant-response');
        if (seedEl) updateStreamMarkdown(seedEl, resumeResponse.content, true);
      }
    }
    scrollToBottom(true);

    var _thinkStartTime = Date.now();
    var sawFirstToken = false;
    var sawReasoning = false; // FIX5: reasoning is a reply arriving
    var hasStartedWriting = false; // P51B2-A: visible words, not whitespace tokens
    var _thinkTimer = null;
    var _waitNotesShown = new Set();
    function startElapsedTimer() {
      if (_thinkTimer) clearInterval(_thinkTimer);
      _thinkTimer = setInterval(function() {
        var elapsed = Math.floor((Date.now() - _thinkStartTime) / 1000);
        var es = typingNode.querySelector(".msg-thinking .think-elapsed");
        // P51B5-A
        if (es) es.textContent = elapsed > 0
          ? "· " + (elapsed >= 3600
            ? Math.floor(elapsed / 3600) + "h " + Math.floor(elapsed % 3600 / 60) + "m"
            : elapsed >= 60
              ? Math.floor(elapsed / 60) + "m " + (elapsed % 60) + "s"
              : elapsed + "s") : "";
        // FIX2-CHAT: >= with once-flags — a throttled background-tab
        // interval can jump past the exact second and the honest
        // waiting note would never appear.
        if (elapsed >= 8 && !hasStartedWriting && !sawReasoning && !_waitNotesShown.has(8)) {
          _waitNotesShown.add(8);
          addThinkingStatus(typingNode,
            "Still waiting for the model — a local model can take a while to load the first time, and a busy online model can queue.");
        }
        if (elapsed >= 25 && !hasStartedWriting && !sawReasoning && !_waitNotesShown.has(25)) {
          _waitNotesShown.add(25);
          addThinkingStatus(typingNode,
            "Still working after 25 seconds. A small local model on a busy laptop can be slow to start; Sangam keeps it loaded afterwards so the next message is faster.");
        }
        if (elapsed >= 60 && !hasStartedWriting && !sawReasoning && !_waitNotesShown.has(60)) {
          _waitNotesShown.add(60);
          addThinkingStatus(typingNode,
            "Over a minute with no reply yet. You can keep waiting, or press Stop and pick another model (or Auto) — your message stays in the box.");
        }
      }, 1000);
    }

    // P51-B
    setThinkingPhase(typingNode, 'connecting', null, { thinkingState: { getThinkingDisplay } });
    addThinkingStatus(typingNode, connectingStep(model));
    startElapsedTimer();

    const promptMessages = previousReply ? getMessages().slice(0, -1) : getMessages();
    const userMessage = promptMessages.at(-1);
    const userNodes = messagesEl?.querySelectorAll(':scope > .msg.user');
    const userNode = userNodes?.[userNodes.length - 1];
    const tune = workspaceTune?.read() || {
      tokens: isPinned ? getMaxTokens() : 'auto', temperature: getTemperature(),
      effort: getReasoningEffort(), style: getSetting('outputStyle') || 'normal',
    };
    const sampling = samplingForModel(model, tune.sampling ?? getPinnedSampling(), tune.effort, tune.temperature);
    const body = {
      chat_id: getActiveChatId(),
      ...(!getActiveChatId() && getSetting('newChatUsesSavedMemory') === false ? { disable_saved_memory: true } : {}),
      ...historyGuardFor(genChatId),
      ...(genChatId && knownProjectContext?.chatId === genChatId
        ? { expected_project_context: knownProjectContext.revision } : {}),
      model: model.id,
      messages: promptMessages.slice(-200)
        .map(({ role, content, id, media }) => ({ role, content,
          ...(role === 'user' && /^[a-f0-9]{12}$/.test(id) && media?.some(({ requires_vision }) => requires_vision)
            ? { saved_image_message_id: id } : {}),
        })),
      ...(resumeResponse ? { resume_prefix: resumeResponse.content } : {}),
      ...(replaceResponse ? { replace_response_id: replaceResponse.id } : {}),
      ...(retryAttemptId ? { retry_attempt_id: retryAttemptId } : {}),
      file_ids: fileIds,
      // P3-28 (#31 open-notebook, ADAPT): notebook source picker —
      // scope this turn's RAG to the picked notebook, minus unchecked
      // sources. Read live so retries use the current picker.
      ...(chatNotebookPicker.notebookId
        ? { notebook_id: chatNotebookPicker.notebookId,
            excluded_source_ids: [...chatNotebookPicker.excludedSourceIds] } : {}),
      // P4-G1 (G-08): watched-folder allow-list for this question;
      // absent when unscoped so the turn is exactly today's.
      ...(chatWatchedScope?.length
        ? { watched_folder_ids: [...chatWatchedScope] } : {}),
      ...(chatAttachedNoteIds.length
        ? { note_ids: [...chatAttachedNoteIds] } : {}),
      ...(source ? { project_source: { project_id: source.project_id, kind: source.kind, id: source.id } } : {}),
      media_ids: mediaIds || [],
      ...(requireImageInput ? { require_image_input: true } : {}),
      temperature: canAdjustTemperature(model, tune.effort) ? tune.temperature : null,
      max_tokens: replyLimitForModel(model, tune.tokens),
      reasoning_effort: getModelReasoningEfforts(model).includes(tune.effort) ? tune.effort : null,
      ...(Object.keys(sampling).length ? { sampling } : {}),
      output_style: tune.style,
      ...(replyMedia ? { reply_media: replyMedia } : {}),
      ...(audioInput ? { audio_input: audioInput } : {}),
      ...(taskMode === 'analyze' ? { task_mode: taskMode } : {}),
      ...(elements.answerQuery?.checked
        ? { answer_mode: 'query' } : {}),
      ...(['fast', 'think', 'heavy', 'analyze', 'research'].includes(routingMode)
        ? { routing_mode: routingMode } : {}),
      regenerate,
      web_search: webSearch && getSetting('webSearchEnabled') !== false,
      ...(webSearch ? { search_depth: getSearchDepth() } : {}),
      ...(toolNames !== null ? { tool_names: toolNames } : {}),
      ...(replyMedia || !allowTools || !projectAllowsModelTools || (model.capabilities?.chat_tools_requires_reasoning_off
        && !modelSupportsChatTools(model, tune.effort)) ? { allow_tools: false } : {}),
      web_search_max_results: getSetting('webSearchMaxResults'),
      ...(budgetConfirmed ? { budget_confirmed: true } : {}),
    };

    let collected = '';
    let streamRenderFrame = null;
    let streamPaintTimer = null;
    const paintStream = () => {
      if (streamRenderFrame !== null) cancelAnimationFrame(streamRenderFrame);
      streamRenderFrame = null;
      if (streamPaintTimer !== null) {
        clearTimeout(streamPaintTimer);
        streamPaintTimer = null;
      }
      if (isStale()) return;
      const responseEl = typingNode.querySelector('.assistant-response');
      if (responseEl) {
        const startedAt = streamMetrics?.startRender(responseEl);
        // P51B2-A: Continue grows the SAME reply in place — paint
        // prefix + continuation joined exactly as it will save,
        // not a second fragment below the incomplete reply.
        updateStreamMarkdown(responseEl,
          resumeResponse ? joinContinuation(resumeResponse.content, collected) : collected, true);
        streamMetrics?.finishRender(startedAt, responseEl);
      }
      autoscroll?.scrollToBottomIfNearBottom();
      autoscroll?.noteNewContent();
    };
    const restorePreviousReply = () => {
      if (previousReplyNode) previousReplyNode.hidden = false;
    };
    let generation = null;
    let replySaved = false;
    let historyConflict = false;
    let askedForClarification = false;
   let reasoningContent = '';
   let firstTokenAt = null;
   let newChatId = null;
   let newChatMemory;
   let streamError = null;
   let responseMessageId = null;
   let responseRequestId = null; // Request correlation ID (Phase 2)
   let aborted = false;
   let responseController;
    // FIX9-SPEED: opt-in stream metrics (off by default) loads
    // lazily — its static import dragged it and shared/features.js
    // into the first-load graph even though app.js already
    // lazy-loads analytics after start. Best-effort: metrics
    // attach when the module lands, generation never waits on it.
    let streamMetrics = null;
    import('../analytics/stream_metrics.js')
      .then((m) => { streamMetrics = m.startChatStreamMetrics(); })
      .catch(() => {});
    let toolCalls = [];
    let citations = [];
    let artifacts = [];
    let savedMedia = [];
    // P1 escalation suggestion (SG-0469/SG-0470): the route-level
    // `suggestion` SSE event for this turn ("code" | "artifact"), rendered
    // as a one-tap chip on the finalized reply. Null when the turn needs
    // no escalation.
    let pendingSuggestion = null;
    // SG-0286/SG-0287: the route-level `web_search_auto` SSE event for
    // this turn (reason string), rendered as a small note on the
    // finalized reply so the user sees the search was automatic.
    // Null when the turn did not auto-search.
    let pendingAutoSearch = null;
    // P3-26: the route-level `provider_fallback` SSE event for this
    // turn (from/to model + provider, error category), rendered as a
    // small note on the finalized reply so the user sees the reply
    // came from a fallback provider. Null when no fallback happened.
    let pendingProviderFallback = null;
    // P3-34: the route-level `routing_decision` SSE event for this
    // turn (requested/model + the rule that matched), rendered as a
    // small note on the finalized reply so the user sees why this
    // model answered. Null when no rule matched, or when the rule
    // agreed with the model already selected.
    let pendingRoutingDecision = null;
    // P3-40: the route-level `answer_widget` SSE event(s) for this
    // turn (deterministic calculation cards, computed locally with
    // no model call), rendered inline in the finalized reply.
    // Empty when the message held no arithmetic.
    let pendingAnswerWidgets = [];
    // P7-3: budget refusal for this turn (soft warnings toast at once;
    // a confirmation_required refusal offers confirm-and-resend).
    let pendingBudgetRefusal = null;
    const renderStreamArtifact = (artifact, index) => {
      showArtifactInNode(typingNode, artifact, { index });
    };
    let artifactPaintFrame = null;
    const updateStreamArtifact = (event, final) => {
      const id = event.metadata?.artifact?.id ?? event.metadata?.id;
      const index = id == null ? artifacts.length - 1 : artifacts.findLastIndex((artifact) => artifact.id === id);
      const artifact = artifacts[index];
      if (!artifact || typeof event.content !== 'string' || !event.content) return;
      artifact.content = final ? event.content : (artifact.content || '') + event.content;
      // FIX5-CHAT-VOICE: coalesce artifact paints per frame — a
      // delta used to repaint the whole artifact per token.
      if (final) {
        if (artifactPaintFrame !== null) cancelAnimationFrame(artifactPaintFrame);
        artifactPaintFrame = null;
        renderStreamArtifact(artifact, index);
      } else if (artifactPaintFrame === null) {
        artifactPaintFrame = requestAnimationFrame(() => {
          artifactPaintFrame = null;
          if (!isStale()) renderStreamArtifact(artifact, index);
        });
      }
    };

   try {
      const stream = await streamChatCompletion(body, controller.signal, audioInput ? CHAT_AUDIO_CONTENT_TYPE : undefined);

      // P51-B: stream connected is a real step inside Thinking.
      setThinkingPhase(typingNode, 'thinking');
      addThinkingStatus(typingNode,
        `Connected — ${model.name || model.id || 'the model'} is working on your reply…`);

      responseController = createResponseController({
        messageStart: (event) => {
          responseMessageId = event.message_id || null;
          if (event.request_id) {
            responseRequestId = event.request_id;
          }
        },
        textDelta: (text) => {
          if (isStale()) return;
          if (!sawFirstToken) {
            sawFirstToken = true;
            const metaEl = typingNode.querySelector('.msg-meta');
            if (metaEl) metaEl.insertAdjacentHTML('beforeend', `<span class="msg-time">${nowTime()}</span>`);
            const responseEl = typingNode.querySelector('.assistant-response');
            if (responseEl) responseEl.removeAttribute('aria-busy');
          }

          // PHASE: Writing — first VISIBLE content (FIX5: a
          // whitespace-only first token is not writing yet)
          if (!hasStartedWriting && (collected + text).trim()) {
            hasStartedWriting = true;
            firstTokenAt = Date.now();
            setThinkingPhase(typingNode, 'writing');
            addThinkingStatus(typingNode, 'Writing the reply…');
          }

          const firstPaint = !collected;
          collected += text;
          if (!typingNode.parentElement) messagesEl?.appendChild(typingNode);
          if (firstPaint && collected.trim()) { paintStream(); return; } // FIX5: first words paint now, not next frame
          // P46-CHAT: paint at most once per animation frame. Tokens
          // still appear as they arrive (a frame is ~16ms), but a
          // fast local model no longer forces a full markdown
          // re-render per token on a weak laptop.
          if (streamRenderFrame === null && streamPaintTimer === null) {
            // P51B2-A: a long reply re-parses its whole markdown on
            // every paint, so per-frame painting turns quadratic and
            // janks a weak laptop (long code especially). Short
            // replies paint per frame; long ones coalesce to a
            // still-smooth ~10-20 paints/s. Final flush is unchanged.
            const paintDelay = collected.length > 24000 ? 100
              : collected.length > 8000 ? 50 : 0;
            if (paintDelay) {
              streamPaintTimer = setTimeout(paintStream, paintDelay);
            } else {
              streamRenderFrame = requestAnimationFrame(paintStream);
              // FIX7-CHAT: rAF never fires in a hidden tab — paint on
              // a timer there so the reply is current when shown.
              streamPaintTimer = setTimeout(paintStream, 300);
            }
          }
        },
        reasoningDelta: (text) => {
          if (!sawReasoning) addThinkingStatus(typingNode,
            'The model is reasoning — its real reasoning is below…');
          sawReasoning = true;
          reasoningContent += text;
          showReasoningInNode(typingNode, reasoningContent, { thinkingState: { getThinkingDisplay } });
        },
        toolStart: (event) => {
          const toolId = event.metadata?.tool_call_id || event.metadata?.tool_id || event.metadata?.id;
          if (typeof toolId !== 'string' || !toolId || toolCalls.some(({ id }) => id === toolId)) return;
          const args = event.metadata?.arguments;
          const tool = {
            id: toolId, name: event.metadata?.name || event.content || 'Tool',
            arguments: typeof args === 'string' ? args : args == null ? '' : JSON.stringify(args, null, 2),
            status: 'starting',
          };
          showToolCallInNode(typingNode, tool);
          // P51B10-A: step spoke the raw tool name ("calendar
          // create event") while the card said it plainly.
          addThinkingStatus(typingNode,
            `${toolActivityLabel(tool.name) || 'Using a tool'}…`);
          toolCalls.push(tool);
        },
        toolInputDelta: ({ toolId, content, replace }) => {
          const tc = toolCalls.find(t => t.id === toolId);
          if (!tc) return;
          tc.arguments = replace ? content : tc.arguments + content;
          showToolCallInNode(typingNode, tc);
        },
        toolResult: (event) => {
          const toolId = event.metadata?.tool_call_id || event.metadata?.tool_id || event.metadata?.id;
          if (typeof toolId !== 'string' || !toolId) return;
          const saved = toolCalls.find(t => t.id === toolId);
          const tc = saved || { id: toolId, name: event.metadata?.name || 'Tool' };
          tc.result = event.content ?? '';
          tc.data = event.metadata?.data || null;  // P9-AGENT-LIVE result card
          tc.error = Boolean(event.metadata?.is_error || event.metadata?.error);
          tc.status = 'completed';
          // SG-0378 (D-CR-7): the provider layer marks a failed read-only
          // call retryable; keep the flag on the live call so the
          // completed render offers the Retry button in-session.
          if (tc.error && event.metadata?.retryable === true) tc.retryable = true;
          if (!saved) toolCalls.push(tc);
          showToolCallInNode(typingNode, tc);
          addThinkingStatus(typingNode, tc.error
            ? `Could not finish: ${toolActivityLabel(tc.name) || 'that step'}`
            : `Finished: ${toolActivityLabel(tc.name) || 'that step'}`); // P51B10-A
          // P47-SURFACE-SETTINGS visible execution: a live result
          // carrying a visible_action directive is executed in front
          // of the user now (open the surface, apply the setting /
          // model). History replay never reaches this handler, so
          // reopening a chat never re-opens surfaces. A create that
          // finishes while its surface is already open highlights
          // the new work there ("open image tab and create...").
          if (!tc.error && tc.data && typeof tc.data === 'object') {
            const action = tc.data.visible_action;
            if (action && typeof action === 'object') {
              import('./surface_actions.js')
                .then((m) => m.executeVisibleAction(action))
                .catch(() => {});
            } else if (getActiveTabId() !== 'main') {
              import('./surface_actions.js')
                .then((m) => m.highlightCreateResult(tc.name, tc.data))
                .catch(() => {});
            }
          }
        },
        citation: (event) => {
          const citation = readStreamCitation(event);
          if (!citation) return;
          showCitationInNode(typingNode, citation);
          // FIX5: a repeated citation event must not duplicate in
          // the saved/final reply. FIX5 seam: it is an update —
          // replace the saved copy, or the final node reverts to
          // the first excerpt the live node had already replaced.
          const citeKey = citation.id || citation.url || citation.title;
          const citeAt = citeKey
            ? citations.findIndex((c) => (c.id || c.url || c.title) === citeKey)
            : -1;
          if (citeAt >= 0) citations[citeAt] = citation;
          else citations.push(citation);
        },
        artifactStart: (event) => {
          const meta = event.metadata?.artifact || event.metadata || {};
          const artifact = { ...meta, content: event.content || meta.content || '' };
          delete artifact.saved_artifact;
          artifacts.push(artifact);
          renderStreamArtifact(artifact, artifacts.length - 1);
        },
        artifactEnd: (event) => updateStreamArtifact(event, true),

        artifactDelta: (event) => updateStreamArtifact(event, false),
        clarification: (event) => {
          askedForClarification = true;
          // Phase 2: pre-response clarification card. Replaces the typing
          // indicator — no provider generation happened for this turn.
          const options = event.metadata?.options || [];
          const promptText = event.content || 'Which did you mean?';
          const responseEl = typingNode.querySelector('.assistant-response');
          if (responseEl) responseEl.removeAttribute('aria-busy');
          setThinkingPhase(typingNode, 'done');
          if (_thinkTimer) { clearInterval(_thinkTimer); _thinkTimer = null; }
          const card = document.createElement('div');
          card.className = 'clarification-card';
          card.innerHTML = `
            <p class="clarify-prompt">${escapeHtml(promptText)}</p>
            <div class="clarify-options">
              ${options.map(opt => `<button type="button" class="clarify-btn" data-text="${escapeHtml(opt)}">${escapeHtml(opt)}</button>`).join('')}
            </div>`;
          responseEl?.replaceWith(card);
          card.querySelectorAll('.clarify-btn').forEach((btn) => {
            btn.addEventListener('click', () => {
              const text = btn.dataset.text;
              if (!text || getIsGenerating()) return;
              card.querySelectorAll('.clarify-btn').forEach((b) => (b.disabled = true));
              const userMsg = { role: 'user', content: text, created_at: new Date().toISOString(), webSearch, allowTools, toolNames };
              setMessages([...getMessages(), userMsg]);
              elements.messages?.appendChild(buildMessageNode(userMsg));
              setLastUserText(text);
              scrollToBottom(true);
              runGeneration({ content: text, fileIds: [], regenerate: false, webSearch, allowTools, toolNames });
            });
          });
        },
        error: (err) => {
          if (streamError?.code === 'missing_response_event') return;
          streamError = err || { category: 'unknown', message: 'Provider request failed' };
        },
        // Unsupported response events are ignored quietly (Q2: no
        // console noise; genuine warnings still go through `warning`).
        unknown: () => {},
        warning: (message) => {
          if (location.hostname === 'localhost' || location.hostname === '127.0.0.1') console.warn(message);
        },
        messageEnd: () => {
          if (isStale()) return;
          // FIX4-CHAT-VOICE: Stop stays live until generation truly
          // ends — if the stream hangs after message_end (saving,
          // provider death), a disabled Stop left no way out.
          if (!typingNode.parentElement) messagesEl?.appendChild(typingNode);
          const responseEl = typingNode.querySelector('.assistant-response');
          if (responseEl && collected) updateStreamMarkdown(responseEl,
            resumeResponse ? joinContinuation(resumeResponse.content, collected) : collected);
        },
      });

      for await (const { event, data } of parseSSE(stream, { acceptFinalFrame: true })) {
        if (isStale()) break;
        if (event === 'status') {
          try {
            const status = JSON.parse(data);
            if (status && typeof status.message === 'string') {
              addThinkingStatus(typingNode, status.message);
            }
          } catch { /* Ignore a malformed optional status. */ }
          continue;
        }
        if (event === 'failed_turn') {
          try {
            const attempt = JSON.parse(data);
            if (attempt && /^[a-f0-9]{12}$/.test(attempt.id)) {
              showFailedTurn(attempt);
              recoveryOptions.retryAttemptId = attempt.id;
            }
          } catch { /* Ignore malformed optional evidence. */ }
          continue;
        }
        if (event === 'error') {
          // FIX7-CHAT: a trailing copy after the reply was saved
          // ([DONE] seen / terminal end) must not turn a complete,
          // saved reply into 'No reply' until reload.
          if (!replySaved && !responseController.terminal) streamError ||= data;
          continue;
        }
        if (event === 'chat_id') {
          newChatId = data;
          continue;
        }
        if (event === 'chat_saved_memory') {
          if (data === 'true' || data === 'false') newChatMemory = data === 'true';
          continue;
        }
        if (event === 'chat_history_conflict') {
          historyConflict = true;
          streamError = data;
          continue;
        }
        if (event === 'chat_history_revision') {
          try {
            const revision = JSON.parse(data);
            knownHistoryRevision = { chatId: newChatId || genChatId, revision };
            if (typeof revision === 'string' && revision) replySaved = true;
          } catch { /* malformed optional evidence must not kill the reply */ }
          continue;
        }
        if (event === 'suggestion') {
          try {
            const parsed = JSON.parse(data);
            if (parsed && (parsed.kind === 'code' || parsed.kind === 'artifact')) pendingSuggestion = parsed.kind;
          } catch { /* Ignore a malformed optional suggestion. */ }
          continue;
        }
        if (event === 'web_search_auto') {
          try {
            const parsed = JSON.parse(data);
            if (parsed && parsed.auto) pendingAutoSearch = typeof parsed.reason === 'string' ? parsed.reason : 'current information requested';
          } catch { /* Ignore a malformed optional auto-search notice. */ }
          continue;
        }
        if (event === 'answer_widget') {
          try {
            const parsed = JSON.parse(data);
            const widgets = Array.isArray(parsed) ? parsed : [parsed];
            for (const widget of widgets) {
              if (widget && widget.kind === 'calculation'
                && typeof widget.expression === 'string' && widget.expression
                && typeof widget.result_text === 'string') {
                pendingAnswerWidgets.push(widget);
              }
            }
          } catch { /* Ignore a malformed optional widget. */ }
          continue;
        }
        if (event === 'provider_fallback') {
          try {
            const parsed = JSON.parse(data);
            if (parsed && typeof parsed.to_model === 'string' && parsed.to_model) {
              pendingProviderFallback = parsed;
              // FIX2-CHAT: plain model name, never the raw
              // provider::id slug, in the Thinking step.
              addThinkingStatus(typingNode,
                `That model did not answer — switching to ${String(parsed.to_model).split('::').pop().replace(/^ollama\//, '')}…`);
            }
          } catch { /* Ignore a malformed optional fallback notice. */ }
          continue;
        }
        if (event === 'provider_cache') {
          // FIX3-CHAT: honest Thinking step for a replayed reply.
          addThinkingStatus(typingNode,
            'Answered from cache — the same question as before, so no model was called.');
          continue;
        }
        if (event === 'routing_decision') {
          try {
            const parsed = JSON.parse(data);
            if (parsed && typeof parsed.model === 'string' && parsed.model
              && parsed.model !== parsed.requested_model) {
              pendingRoutingDecision = parsed;
              addThinkingStatus(typingNode,
                `Auto chose ${String(parsed.model).split('::').pop().replace(/^ollama\//, '')}${parsed.reason ? ` — ${parsed.reason}` : ''}`);
            }
          } catch { /* Ignore a malformed optional routing notice. */ }
          continue;
        }
        if (event === 'budget_warning') {
          try {
            const parsed = JSON.parse(data);
            for (const warning of parsed.warnings || []) {
              showToast({ type: 'warning', title: 'Budget', message: warning });
            }
          } catch { /* Ignore a malformed optional budget notice. */ }
          continue;
        }
        if (event === 'budget_refusal') {
          try {
            const parsed = JSON.parse(data);
            if (parsed?.refusal) pendingBudgetRefusal = parsed.refusal;
          } catch { /* Ignore a malformed optional budget notice. */ }
          continue;
        }
        if (event === 'context_budget') {
          try {
          const { removed_messages, estimated_input_tokens, input_budget } = JSON.parse(data);
          const omitted = removed_messages > 0 ? `${removed_messages} conversation ${removed_messages === 1 ? 'message was' : 'messages were'} omitted. ` : '';
          showToast({ type: 'info', title: 'Model context limit',
            message: `${omitted}Estimated input ${estimated_input_tokens.toLocaleString()} of ${input_budget.toLocaleString()} tokens.` });
          } catch { /* malformed optional notice must not kill the reply */ }
          continue;
        }
        // P4-B2 (P2-11, D-P4-B2-4): the server's per-turn degradation
        // signal — a best-effort context source failed, so the reply
        // may be missing context the account usually has.
        if (event === 'degraded') {
          try {
            const { parts, message } = JSON.parse(data);
            showToast({ type: 'warning', title: 'Reply degraded',
              message: message || `Some context failed to load (${(parts || []).join(', ')}). The reply may be missing context.` });
          } catch { /* Ignore malformed optional evidence. */ }
          continue;
        }
        if (event === 'user_message_id') {
          if (userMessage?.role === 'user') {
            setSavedMessageId(userMessage, userNode, data);
            wireChatAttachments(userNode, userMessage, newChatId || genChatId);
          }
          continue;
        }
        if (event === 'generation_details') {
          try { generation = JSON.parse(data); } catch { /* Older streams may omit reply details. */ }
          continue;
        }
        if (event === 'saved_media') {
          try {
            const { media, summary } = JSON.parse(data);
            savedMedia = Array.isArray(media) ? media.filter((item) => item?.generated === true
              && /^[a-f0-9]{12}$/.test(item.id) && ['image', 'audio'].includes(item.kind)) : [];
            if (!collected.trim() && savedMedia.length && typeof summary === 'string') collected = summary;
          } catch { /* Ignore malformed optional evidence. */ }
          continue;
        }
        if (event === 'message' && data === '[DONE]') replySaved = true;
        if (event === 'provenance') {
          try {
            const evidence = JSON.parse(data);
            const sources = Array.isArray(evidence.sources) ? evidence.sources : (evidence.used_nodes || []).map((node) => ({
              title: node.label || node.id, source_id: node.id, source_type: node.type,
              reason: node.reason, purpose: 'prompt_context',
            }));
            citations.push(...sources.filter((source) => source?.purpose === 'prompt_context'));
            // P4-G1 (G-08): retrieved-chunk citations ride the same
            // event; they render as real citations with an
            // "Open passage" anchor, live and after reload alike.
            if (Array.isArray(evidence.citations)) {
              citations.push(...evidence.citations.filter(
                (cite) => cite && typeof cite === 'object'));
            }
          } catch { /* ignore malformed provenance */ }
          continue;
        }
        responseController.handleSSE({ event, data });
      }
      if (controller.signal.aborted) {
        streamError = null;
        aborted = true;
      } else if ((responseController.sawCanonical || collected) && !responseController.terminal) {
        streamError = {
          category: 'stream_error',
          code: 'incomplete_response',
          message: 'The provider response ended before a terminal event was received.',
          retryable: true,
        };
      } else if (replaceResponse && !streamError && (!replySaved || !responseMessageId)) {
        streamError = { message: 'The replacement reply was not confirmed. Reopen the conversation to check its latest reply.' };
      }
    } catch (err) {
      if (controller.signal.aborted || err.name === 'AbortError') {
        streamError = null;
        aborted = true;
      } else if (err instanceof ApiError) {
        historyConflict = err.status === 409 || err.detail?.code === 'project_source_unavailable';
        // FIX46-A (K18): an ApiError is Sangam's own HTTP answer
        // BEFORE any provider call. Labelling every status
        // network_error told the owner "could not reach a model,
        // check your internet" for a 401 whose real cause was a
        // superseded sign-in (deliberate single-session: a second
        // login ends the first) — Retry could never work and no
        // Ollama call was ever made. Only status 0 (fetch itself
        // failed) is a network error; the rest keep their truth.
        const apiCategory = err.status === 401 ? 'session_expired'
          : err.status === 403 ? 'forbidden'
          : err.status === 413 ? 'too_large'
          : err.status === 422 ? 'invalid_request'
          : err.status === 429 ? 'rate_limit'
          : err.status >= 500 ? 'sangam_error'
          : err.status === 0 ? 'network_error' : 'unknown';
        streamError = { category: apiCategory, message: err.message,
          retryable: err.status !== 401, status: err.status };
      } else if (responseController && err instanceof TypeError) {
        streamError = { category: 'stream_error', code: 'incomplete_response', message: err.message, retryable: true };
      } else {
        streamError = { category: 'unknown', message: err.message, retryable: false };
      }
    }

    try {
      if (aborted || streamError) responseController?.flush();
      // P46 milestone seam: a stream that finishes inside one frame
      // still paints (and counts) its reply before metrics report.
      if (streamRenderFrame !== null || streamPaintTimer !== null) {
        if (streamRenderFrame !== null) cancelAnimationFrame(streamRenderFrame);
        paintStream();
      }
      if (!isStale()) streamMetrics?.report(responseController, aborted);
      // SG-0554: retire the controller now the stream is done — a
      // superseded or aborted controller must not emit into a dead view
      // or hold buffered text past its lifetime. destroy() is idempotent
      // and leaves the sequence/terminal getters readable for the report.
      responseController?.destroy();
      // P46-CHAT: a successful reply clears the failure link — it
      // must never float over a chat whose last reply worked.
      if (!isStale() && replySaved && !streamError) showFailedTurn(null);
      const streamInterrupted = ['missing_response_event', 'incomplete_response'].includes(streamError?.code);
      if (replyMedia && aborted && !replySaved) collected = '';
      const canRecoverPrefix = !replyMedia && !replySaved && !replaceResponse && Boolean(collected.trim())
        && (streamInterrupted || (streamError && !historyConflict));
      const interrupted = aborted || canRecoverPrefix;
      const canLoadSaved = streamInterrupted && replySaved && (newChatId || genChatId);
      // Superseded (newer generation started) or chat switched mid-stream:
      // drop the orphaned node without mutating the current chat's state.
      if (isStale()) {
        typingNode.remove(); restorePreviousReply();
        if (!streamError && !aborted && (replySaved || askedForClarification || collected.trim())) {
          completePendingDraft(pendingDraftId);
        }
      } else if (replaceResponse && aborted) {
        typingNode.remove(); restorePreviousReply();
        showToast({ type: 'info', title: 'Regeneration stopped' });
      } else if (canLoadSaved) {
        typingNode.remove(); restorePreviousReply();
        if (newChatId && !getActiveChatId()) {
          chatUsesSavedMemory = newChatMemory ?? (getSetting('newChatUsesSavedMemory') !== false);
          setActiveChatId(newChatId);
        }
        completePendingDraft(pendingDraftId);
        showHistoryConflict('The conversation was saved and part of the stream was interrupted. Load the conversation to see what was saved.');
      } else if (historyConflict && streamError) {
        typingNode.remove(); restorePreviousReply();
        const pending = pendingForChat(genChatId, pendingDraftId);
        showHistoryConflict(streamError.message || String(streamError),
          regenerate ? '' : (pending?.text ?? audioDraft ?? content),
          submittedFiles, { skipModelTools: !allowTools, toolNames, webSearch });
        if (pending && elements.messageInput?.value === pending.text) {
          restoredPendingDraft = { chatId: genChatId, id: pending.id, text: pending.text };
          clearPendingDraft(pending.id);
        } else if (pending) restorePendingSubmittedDraft(genChatId, pending.id);
      } else if (streamError && !canRecoverPrefix) {
        typingNode.remove(); restorePreviousReply();
        if (userMessage?.role === 'user' && !previousReply && getMessages().at(-1) === userMessage) {
          interruptedReplies.set(userMessage, recoveryOptions);
          snapshotInterruptedState();
        }
        // P4-G6: a plain error returns the exact typed text to the
        // composer. Clear the interrupted-transcript snapshot then, so a
        // reload restores the composer draft once, not the same prompt in
        // both places. Partial/aborted replies keep Continue recovery.
        // A failed continuation/regeneration (previousReply) keeps that
        // recovery instead: the prompt is already in the transcript, so
        // restoring it would duplicate it ahead of any unsent draft
        // (P5-D smoke pin); the pending draft stays armed for Retry.
        if (!previousReply && restorePendingSubmittedDraft(genChatId, pendingDraftId)) {
          clearInterruptedReply(genChatId, tabId);
        }
        elements.errorState?.classList.remove('hidden');
        // P39-CHATFIX: name the provider/model that actually failed
        // (streamError carries it), not the Auto selection — "Auto
        // routing — Auto · Fast returned an error" told him nothing.
        const failedProvider = streamError.provider || null;
        const virtualFailure = !failedProvider
          || ['auto', 'combo', 'alias'].includes(failedProvider);
        const providerLabel = virtualFailure
          ? (model.name || 'Auto')
          : getProviderDisplayInfo(failedProvider).label;
        const modelName = streamError.model
          ? String(streamError.model).split('::').pop()
          : (model.name || 'Unknown model');
        elements.errorState.querySelector('strong').textContent =
          streamError.category === 'session_expired'
            ? 'No reply — your sign-in has ended'
            : virtualFailure
              ? `No reply — ${providerLabel} could not get an answer`
              : `No reply — ${providerLabel} (${modelName}) could not answer`;

        const streamErrorMessage = streamError.message || String(streamError);
        let guidance = streamErrorMessage;
        if (pendingBudgetRefusal?.message) guidance = pendingBudgetRefusal.message;
        const errLow = streamErrorMessage.toLowerCase();
        const category = streamError.category || 'unknown';
        // FIX6-CHAT: Sangam's own plain local-model instructions
        // ('ollama pull …', 'start the Ollama app') are the exact
        // next step — generic guidance must not overwrite them.
        const localPlain = errLow.includes('not downloaded in ollama')
          || errLow.includes('could not connect to ollama')
          || errLow.startsWith('ollama on this computer');
        const rateLimited = category === 'rate_limit';
        const quotaExceeded = category === 'quota_exceeded';
        if (category === 'session_expired') {
          guidance = 'Your sign-in has ended — Sangam keeps one signed-in browser, so signing in elsewhere (or a session expiring) ends this one. Sign in again, then send your message; it is kept below.';
        } else if (category === 'forbidden') {
          guidance = 'Sangam could not verify this page session. Reload the page, then send your message again; it is kept below.';
        } else if (category === 'too_large') {
          guidance = 'That message or attachment is too large to send. Shorten it or remove the attachment, then retry.';
        } else if (category === 'sangam_error') {
          guidance = 'Something went wrong inside Sangam before the model was reached. Your message is kept below — retry in a moment.';
        } else if (localPlain) {
          guidance = streamErrorMessage;
        } else if (rateLimited) {
          const seconds = streamError.retry_after_seconds;
          const delay = Number.isSafeInteger(seconds) && seconds > 0
            ? new Intl.NumberFormat(undefined, { style: 'unit', unit: 'second', unitDisplay: 'long' }).format(seconds)
            : '';
          guidance = delay
            ? `${providerLabel} is limiting requests. Wait at least ${delay} before retrying.`
            : `${providerLabel} is limiting requests. Wait a moment before retrying.`;
        } else if (quotaExceeded && !pendingBudgetRefusal) {
          guidance = `${providerLabel} reached a usage or billing limit. Check your API account limits and balance.`;
        } else if (category === 'model_not_found' || errLow.includes('not available') || errLow.includes('model not found') || errLow.includes('does not exist') || errLow.includes('requires a subscription') || errLow.includes('subscription required')) {
          guidance = `The model "${modelName}" is not available on ${providerLabel}. It may require a different subscription or have been deprecated. Try selecting a different model.`;
        } else if (category === 'authentication_error' || errLow.includes('invalid api key') || errLow.includes('incorrect api key') || errLow.includes('api key expired') || errLow.includes('authentication failed') || errLow.includes('unauthorized') || errLow.includes('http 401') || errLow.includes('status 401') || errLow.includes('no api key')) {
          guidance = `Your API key for ${providerLabel} appears to be invalid or missing. Open Settings → add or update your ${providerLabel} key.`;
        } else if (errLow.includes('rate limit') || errLow.includes('http 429') || errLow.includes('status 429') || errLow.includes('quota exceeded') || errLow.includes('insufficient_quota')) {
          guidance = `${providerLabel} rate limit or quota exceeded. Wait a moment and retry, or check your ${providerLabel} plan for usage limits.`;
        } else if (category === 'network_error' || errLow.includes('connection') || errLow.includes('network')) {
          guidance = virtualFailure
            ? 'Sangam could not reach a model. Check your internet connection, or pick a model on this computer in the model box — it needs no connection. Your message is kept below.'
            : `Sangam could not reach ${providerLabel}. Check your internet connection, or pick a model on this computer in the model box — it needs no connection. Your message is kept below.`;
        } else if (category === 'timeout' || errLow.includes('timeout') || errLow.includes('timed out')) {
          guidance = `${providerLabel} took too long to respond. Try a smaller model or reduce the max tokens setting.`;
        } else if (streamError.status !== 422 && (category === 'context_length' || errLow.includes('context length') || errLow.includes('context window') || errLow.includes('maximum context') || errLow.includes('too many tokens') || errLow.includes('prompt is too long'))) {
          guidance = `The conversation is too long for ${modelName}. Start a new chat or reduce the message history.`;
        }
        elements.errorState.querySelector('p').textContent = guidance;
        const hasDetails = !rateLimited && !quotaExceeded
          && guidance !== streamErrorMessage;
        elements.errorState.querySelector('.error-detail').textContent = hasDetails ? streamErrorMessage : '';
        elements.errorState.querySelector('.error-detail-toggle')?.classList.toggle('hidden', !hasDetails);

        // Add settings link in error
        const btnWrapper = elements.errorState.querySelector('.error-btns');
        if (btnWrapper && !btnWrapper.querySelector('.error-settings-link')) {
          const link = document.createElement('button');
          link.className = 'btn-secondary error-settings-link';
          link.textContent = 'Open Settings';
          link.addEventListener('click', () => {
            import('../../features/settings/open.js').then(m => m.openSettings());
          });
          btnWrapper.appendChild(link);
        }
        scrollToBottom(true);

        if (errLow.includes('not available') || errLow.includes('model not found') || errLow.includes('does not exist')) {
          // handled by models module
        }
      } else if (askedForClarification && !aborted) {
        restorePreviousReply();
        completePendingDraft(pendingDraftId);
        if (newChatId && !getActiveChatId()) {
          chatUsesSavedMemory = newChatMemory ?? (getSetting('newChatUsesSavedMemory') !== false);
          setActiveChatId(newChatId);
        }
        import('../sidebar/sidebar.js').then((sidebar) => sidebar.loadChatList()).catch(() => {});
      } else if (collected.trim()) {
        if (replyMedia && replySaved && !savedMedia?.some(({ kind }) => kind === replyMedia)) {
          showToast({ type: 'info', title: `The provider returned no supported ${replyMedia}` });
        }
        if (!interrupted) {
          if (newChatId && !getActiveChatId()) {
            chatUsesSavedMemory = newChatMemory ?? generation?.use_saved_memory
              ?? (getSetting('newChatUsesSavedMemory') !== false);
            setActiveChatId(newChatId);
          }
          import('../sidebar/sidebar.js').then((m) => m.loadChatList()).catch(() => {});
        }
        if (resumeResponse) collected = joinContinuation(resumeResponse.content, collected); // FIX42-B: display == saved join
        const elapsedMs = Date.now() - genStartedAt;
        const elapsedSec = (elapsedMs / 1000).toFixed(1);
        const replySeconds = Number.isFinite(generation?.duration_ms) && generation.duration_ms >= 0
          ? generation.duration_ms / 1000 : elapsedMs / 1000;
        const finalMsg = { id: interrupted ? null : responseMessageId, role: 'assistant', content: collected, model: model.id, created_at: new Date().toISOString(), response_time: replySeconds, tool_calls: toolCalls, citations: citations, artifacts: artifacts, media: savedMedia };
        if (generation) finalMsg.generation = generation;
        // FIX41-B (owner 18:36: replies stop at the length limit
        // generally): auto-continue where safe — a local model
        // (no cost), Auto reply limit (an explicit Tune limit is
        // the user's word and keeps the manual Continue button),
        // saved reply, at most twice. Anything else keeps the
        // plain label + Continue reply button.
        if (!interrupted && !aborted && !temporaryMode && finalMsg.id
            && generation?.truncated === true
            && generation.max_tokens == null
            && model?.provider === 'ollama'
            && autoContinueCount < 2
            && collected.length <= 100_000 && !replyMedia) {
          autoContinueMsg = finalMsg;
        }
        if (interrupted) {
          interruptedReplies.set(finalMsg, recoveryOptions);
        } else {
          completePendingDraft(pendingDraftId);
          // A turn completed in this chat supersedes any interrupted
          // snapshot for it — the snapshot's turn is no longer the
          // latest unsaved turn.
          clearInterruptedReply(genChatId, tabId);
        }
        finalMsg.interrupted = interrupted;
        finalMsg.incompleteStream = canRecoverPrefix;
        setMessages([...(previousReply ? getMessages().slice(0, -1) : getMessages()), finalMsg]);
        // SG-0369: snapshot AFTER setMessages — snapshotInterruptedState
        // reads the interrupted reply back from the message list, so
        // snapshotting before this line found only the user message
        // (never registered) and silently saved nothing.
        // FIX4-CHAT-VOICE: the interrupted snapshot now holds the
        // prompt — clear the pending submitted draft, or a reload
        // restored the same prompt in the transcript AND composer.
        if (interrupted && snapshotInterruptedState()) {
          clearPendingDraft(pendingDraftId);
        }
        if (interrupted) {
          // FIX4-CHAT-VOICE: settle the Thinking label — the final
          // node used to keep "Stopping…" (and its live counter)
          // forever after Stop.
          setThinkingPhase(typingNode, 'stopped', elapsedSec);
        }
        if (!interrupted) {
          // P47-UI40/P51B2-A: the chip counts thinking, not
          // writing — "Thought for Xs" is time to the first
          // visible token for EVERY reply. Without reasoning it
          // used to show total time, so a slow-written snake game
          // claimed minutes of "thought" that never happened.
          const thinkSeconds = firstTokenAt
            ? Math.max(0, (firstTokenAt - genStartedAt) / 1000) : elapsedMs / 1000;
          const chipSeconds = thinkSeconds >= 10
            ? String(Math.round(thinkSeconds)) : thinkSeconds.toFixed(1);
          setThinkingPhase(typingNode, 'done', chipSeconds);
          // FIX5-CHAT-VOICE: no settle delay — the final node keeps
          // the Thinking chip (transplanted), so actions, queue and
          // Send swap back at once like ChatGPT/Claude.
        }
        if (getChatHistoryLoad() === history && getMessages().at(-1) === finalMsg) {
          const finalNode = buildMessageNode(finalMsg);
          const liveBlocks = Array.from(typingNode.querySelectorAll('.assistant-response pre[data-stream-code]'), (block) => ({
            text: block.textContent, left: block.scrollLeft, top: block.scrollTop, focused: document.activeElement === block,
          }));
          const finalBlocks = finalNode.querySelectorAll('.assistant-response .code-block pre');
          previousReplyNode?.remove();
          replaceLiveReply(typingNode, finalNode);
          for (const [index, liveBlock] of liveBlocks.entries()) {
            const finalBlock = finalBlocks[index];
            if (!finalBlock || finalBlock.textContent !== liveBlock.text) continue;
            finalBlock.scrollLeft = liveBlock.left;
            finalBlock.scrollTop = liveBlock.top;
            if (liveBlock.focused) finalBlock.focus({ preventScroll: true });
          }
          if (pendingSuggestion && !interrupted) {
            appendSuggestionChip(finalNode, pendingSuggestion, userMessage?.content || '');
          }
          if (pendingAutoSearch && !interrupted) {
            appendAutoSearchNote(finalNode, pendingAutoSearch);
          }
          if (pendingProviderFallback && !interrupted) {
            appendProviderFallbackNote(finalNode, pendingProviderFallback);
          }
          if (pendingRoutingDecision && !interrupted) {
            appendRoutingNote(finalNode, pendingRoutingDecision);
          }
          if (pendingAnswerWidgets.length && !interrupted) {
            for (const widget of pendingAnswerWidgets) appendAnswerWidget(finalNode, widget);
          }
        } else typingNode.remove(); restorePreviousReply();
        if (aborted) showToast({ type: 'info', title: 'Generation stopped. Partial reply is available in this session.' });
        else if (canRecoverPrefix) showToast({ type: 'info', title: 'Reply interrupted — the partial reply is kept above. Continue reply carries on from it.',
          message: streamError?.message && !streamInterrupted ? String(streamError.message) : '' });
        else if (!savedMedia.some(({ kind }) => kind === 'audio')) import('../voice/voice.js').then((m) => {
          if (getChatHistoryLoad() === history && getActiveTabId() === tabId) m.maybeAutoSpeak(collected);
        }).catch(() => {});
      } else if (aborted || !collected.trim()) {
        // Aborted before any token, or a whitespace-only "reply"
        // (FIX4-CHAT-VOICE: that used to leave the typing node on
        // screen forever with no final message and no draft back).
        const latest = getMessages().at(-1);
        if (aborted && latest?.role === 'user') {
          interruptedReplies.set(latest, recoveryOptions);
          if (snapshotInterruptedState()) clearPendingDraft(pendingDraftId);
        }
        if (!aborted && restorePendingSubmittedDraft(genChatId, pendingDraftId)) {
          clearInterruptedReply(genChatId, tabId);
        }
        typingNode.remove(); restorePreviousReply();
        showToast({ type: 'info', title: aborted ? 'Generation stopped' : 'No reply received' });
      }
    } catch (_err) {
      // P51B3-A: a finalisation error left the typing node (and
      // a hidden old reply) on screen forever.
      typingNode.remove(); restorePreviousReply();
      streamError = { message: _err?.message || String(_err) };
      if (!isStale() && restorePendingSubmittedDraft(genChatId, pendingDraftId)) {
        clearInterruptedReply(genChatId, tabId);
      }
      showToast({ type: 'error', title: 'Unexpected error', message: _err?.message || String(_err) });
    }
    if (_thinkTimer) { clearInterval(_thinkTimer); _thinkTimer = null; }
    if (jobId) {
      if (controller.signal.aborted || getChatHistoryLoad() !== history) finishJob(jobId, 'stopped');
      else if (streamError || (!collected.trim() && !askedForClarification)) {
        finishJob(jobId, 'failed', streamError?.message || 'No reply received');
      } else finishJob(jobId, 'done');
    }

    // Swap Stop back to Send as soon as THIS generation ends. A visible Stop
    // button that can no longer stop anything is worse than a quick swap, so
    // there is no artificial minimum-visibility delay.
    if (getAbortController() === controller) {
      setIsGenerating(false);
      setAbortController(null);
      setSendButtonState(false);
    }
    // FIX41-B: carry on at once (before the queued-follow-up poll
    // can send the next message past an unfinished reply). Stop
    // stays available during the continuation, as usual.
    if (autoContinueMsg && genId === _genCounter && !getIsGenerating()
        && getMessages().at(-1) === autoContinueMsg
        && getActiveChatId()
        && (genChatId === null || getActiveChatId() === genChatId)) {
      showToast({ type: 'info', title: 'Reply hit the length limit — continuing it for you' });
      void continueResponse(autoContinueMsg, autoContinueCount + 1);
      return;
    }
    await new Promise((r) => setTimeout(r, 16));
    autoscroll?.scrollToBottomIfNearBottom();
    // P7-3: "ask" budget policy — the person decides, then the same
    // turn resends confirmed. A "refuse" policy never reaches here.
    if (pendingBudgetRefusal?.confirmation_required && !isStale()
        && !budgetConfirmed) {
      const approved = await showConfirmDialog({
        title: 'Send past your budget cap?',
        message: pendingBudgetRefusal.message,
        confirmLabel: 'Send anyway',
        danger: false,
      });
      // FIX5: only resend if this is still the latest turn — a
      // newer message (or a drained queue) supersedes it; the
      // words stay in the composer instead of duplicating.
      const stillLatest = getMessages().at(-1)?.role === 'user'
        && getMessages().at(-1)?.content === content;
      if (approved && !getIsGenerating() && stillLatest
          && getChatHistoryLoad() === history
          && getActiveChatId() === genChatId) {
        if (elements.messageInput && elements.messageInput.value === content) {
          elements.messageInput.value = '';
        }
        const pending = pendingForChat(genChatId)
          || rearmRestoredPendingDraft(genChatId);
        runGeneration({
          ...recoveryOptions, budgetConfirmed: true,
          pendingDraftId: pending?.id ?? pendingDraftId,
        });
      }
    }
  }

  /**
   * Scroll chat to the bottom (delegates to the autoscroll controller).
   */
  function scrollToBottom(smooth = true) {
    autoscroll?.scrollToBottom(smooth);
  }

  function rememberConversationScroll() {
    const position = autoscroll?.capture();
    if (!displayedChatId || !position) return;
    conversationScrollPositions.delete(displayedChatId);
    conversationScrollPositions.set(displayedChatId, position);
    if (conversationScrollPositions.size > 80) {
      conversationScrollPositions.delete(conversationScrollPositions.keys().next().value);
    }
  }

  function estimateTokenCost(tokens, price) {
    if (tokens <= 0 || !Number.isFinite(price) || price < 0) return '';
    const usd = tokens * price;
    if (!Number.isFinite(usd)) return '';
    return usd > 0 && usd < 0.000001 ? '<$0.000001' : usd.toLocaleString('en-US', {
      style: 'currency', currency: 'USD', maximumFractionDigits: 6,
    });
  }

  /**
   * P1 escalation chip (SG-0469/SG-0470): one-tap affordance for a
   * capability the server auto-selected for this turn. The chip is an
   * offer, not an auto-action — nothing opens or saves until clicked.
   * The code chip opens the Code tab prefilled with the user's request;
   * the artifact chip reuses the message's own Save-as-document action.
   */
  function appendSuggestionChip(node, kind, userText) {
    const body = node.querySelector('.msg-body');
    if (!body || body.querySelector('.chat-suggestion')) return;
    // FIX43-A: relevance gate. The server decision fired "Open in
    const replyText = body.querySelector('.assistant-response')?.textContent || '';
    if (kind === 'code' && !body.querySelector('.code-block')) return;
    if (kind !== 'code' && replyText.trim().length < 600) return;
    const row = document.createElement('div');
    row.className = 'chat-suggestion';
    row.setAttribute('role', 'group');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'msg-action-btn chat-suggestion-btn';
    if (kind === 'code') {
      button.innerHTML = '<i class="fa-solid fa-code" aria-hidden="true"></i> Open in Code Agent';
      button.setAttribute('aria-label', 'Open this request in the Code Agent');
      button.addEventListener('click', async () => {
        try {
          const { openCodeAgentWithTask } = await import('../code-agent/code-agent.js');
          await openCodeAgentWithTask(userText);
        } catch (error) {
          showToast({ type: 'error', title: 'Could not open the Code Agent', message: error?.message || String(error) });
        }
      });
    } else {
      button.innerHTML = '<i class="fa-solid fa-file-lines" aria-hidden="true"></i> Open as artifact';
      button.setAttribute('aria-label', 'Save this reply as a document artifact');
      button.addEventListener('click', () => {
        const saveBtn = node.querySelector('.save-artifact-btn');
        if (saveBtn) saveBtn.click();
        else showToast({ type: 'error', title: 'Could not open the reply as a document' });
      });
    }
    row.append(button);
    const before = body.querySelector(':scope > .msg-actions');
    body.insertBefore(row, before);
  }

  /**
   * Answer widget (P3-40): a deterministic calculation card rendered
   * inline in the reply — the expression and its exact result,
   * computed locally with no model call. Same append-note pattern
   * as the auto-search note: the card is evidence, not a chip, so
   * there is nothing to tap. Values are textContent, never HTML.
   */
  function appendAnswerWidget(node, widget) {
    const body = node.querySelector('.msg-body');
    if (!body) return;
    const row = document.createElement('div');
    row.className = 'chat-answer-widget';
    row.setAttribute('data-widget-kind', 'calculation');
    row.setAttribute('role', 'group');
    row.setAttribute('aria-label', `Calculation: ${widget.expression} equals ${widget.result_text}`);
    const label = document.createElement('span');
    label.textContent = 'Calculation';
    const expression = document.createElement('code');
    expression.textContent = widget.expression;
    const equals = document.createElement('span');
    equals.textContent = '=';
    const result = document.createElement('strong');
    result.textContent = widget.result_text;
    row.append(label, expression, equals, result);
    const before = body.querySelector(':scope > .msg-actions');
    body.insertBefore(row, before);
  }

  /**
   * Auto-search notice (SG-0286/SG-0287): a plain note, not a chip —
   * the search already happened, so there is nothing to tap. It
   * tells the user why the reply is grounded in web results.
   */
  function appendAutoSearchNote(node, reason) {
    const body = node.querySelector('.msg-body');
    if (!body || body.querySelector('.chat-auto-search')) return;
    const row = document.createElement('div');
    row.className = 'chat-auto-search';
    row.textContent = `Searched the web automatically — ${reason}.`;
    const before = body.querySelector(':scope > .msg-actions');
    body.insertBefore(row, before);
  }

  /**
   * Routing-rule notice (P3-34): a plain note, not a chip — the
   * rule already picked the model, so there is nothing to tap. It
   * tells the user why this model answered ("Routed to X — routing
   * rule matched keyword 'code'").
   */
  function appendRoutingNote(node, routing) {
    const body = node.querySelector('.msg-body');
    if (!body || body.querySelector('.chat-routing-note')) return;
    const row = document.createElement('div');
    row.className = 'chat-routing-note';
    const to = routing.model || 'another model';
    const why = typeof routing.reason === 'string' && routing.reason
      ? routing.reason : 'a routing rule matched';
    row.textContent = `Routed to ${to} — ${why}.`;
    const before = body.querySelector(':scope > .msg-actions');
    body.insertBefore(row, before);
  }

  /**
   * Provider-fallback notice (P3-26): a plain note, not a chip — the
   * switch already happened, so there is nothing to tap. It tells the
   * user the reply came from a fallback provider and why the first
   * provider could not answer (rate limit / quota).
   */
  function appendProviderFallbackNote(node, fallback) {
    const body = node.querySelector('.msg-body');
    if (!body || body.querySelector('.chat-provider-fallback')) return;
    const row = document.createElement('div');
    row.className = 'chat-provider-fallback';
    const plain = (id) => String(id || '').split('::').pop();
    const from = plain(fallback.from_model) || fallback.from_provider || 'the first model';
    const to = plain(fallback.to_model) || fallback.to_provider || 'another model';
    const local = String(fallback.to_model || '').startsWith('ollama::');
    const why = {
      quota_exceeded: 'its quota was exhausted',
      rate_limit: 'it hit its rate limit',
      authentication_error: 'its API key was not accepted — check it in Settings',
      model_not_found: 'that model is not available there',
      budget_cap: 'it would have crossed your budget cap',
      network_error: 'Sangam could not reach it',
      timeout: 'it took too long',
      provider_unavailable: 'it is unavailable right now',
    }[fallback.error_category] || 'it could not answer';
    row.textContent = `${to}${local ? ' (on this computer)' : ''} answered instead — ${from}: ${why}.`;
    const before = body.querySelector(':scope > .msg-actions');
    body.insertBefore(row, before);
  }

  function draftDeliveryNotes(model, files, source, specialMode) {
    const provider = model?.provider_label || getProviderDisplayInfo(model?.provider).label;
    if (specialMode) return [`${provider} receives the message for this mode.`];
    const history = getMessages().length ? ' and recent conversation text' : '';
    const notes = [`${provider} receives your message${history}.`];
    const hasSavedFiles = getMessages().some((message) => message.role === 'user' && message.file_ids?.length);
    if (files.some((file) => file.id && !file.isImage) || hasSavedFiles) {
      notes.push('Excerpts from attached documents may be included.');
    }
    if (files.some((file) => file.mediaId && file.isImage)) notes.push('Attached images are included.');
    if (model?.capabilities?.chat_image_input && getMessages().some((message) => message.media?.some(
      (item) => item.requires_vision && (item.vision_provider || 'ollama') === model.provider,
    ))) {
      notes.push('Previously attached images for this provider may be included.');
    }
    if (attachmentTranscripts(files).length) notes.push('Audio transcripts are included as message text.');
    if (model?.capabilities?.chat_audio_input && replyMediaChoice?.kind === 'audio' && files.some((file) => file.audioFile)) {
      notes.push('You can confirm sending the original WAV to OpenAI for this reply.');
    }
    if (source) notes.push('The selected project source excerpt is included.');
    const memoryOn = getActiveChatId() ? chatUsesSavedMemory : getSetting('newChatUsesSavedMemory') !== false;
    if (memoryOn && (projectUsesMemory || !activeProjectId)) notes.push('Relevant saved memory may be included.');
    if (replyMediaChoice) {
      notes.push('Model tools are skipped for this media reply.');
    } else if (projectAllowsModelTools && modelSupportsChatTools(model, composerReasoningEffort())
        && !skipModelToolsForDraft() && toolNamesForDraft()?.length !== 0) {
      notes.push('Tool results may be included if a tool runs for this reply.');
    }
    if ((isPinned ? isToolEnabled('web_search') : getWebSearchEnabled()) && getSetting('webSearchEnabled') !== false) {
      notes.push('The configured search service receives your web search query.');
    }
    return notes;
  }

  function openBudgetDetails(button) {
    if (budgetDialog?.open) return;
    const history = getChatHistoryLoad();
    const dialog = document.createElement('dialog');
    budgetDialog = dialog;
    dialog.className = 'file-preview-dialog chat-budget-dialog';
    dialog.setAttribute('aria-label', 'Context and cost estimate');
    dialog.innerHTML = '<h2>Context and cost estimate</h2><p></p><ul></ul><form method="dialog"><button class="btn-secondary" autofocus>Close estimate</button></form>';
    dialog.querySelector('p').textContent = button.textContent;
    const list = dialog.querySelector('ul');
    for (const note of budgetNotes) {
      const row = document.createElement('li');
      row.textContent = note;
      list.append(row);
    }
    const model = getWorkspaceModel();
    if (model) {
      const heading = document.createElement('h3');
      heading.textContent = 'Where your request goes';
      const delivery = document.createElement('ul');
      const specialMode = getAgentModeEnabled() || (isPinned && getMode() === 'council');
      for (const note of draftDeliveryNotes(model, getAttachedFiles(), projectSource, specialMode)) {
        const row = document.createElement('li');
        row.textContent = note;
        delivery.append(row);
      }
      const actions = dialog.querySelector('form');
      actions.before(heading, delivery);
    }
    const chatId = getActiveChatId();
    if (chatId && !temporaryMode) {
      const section = document.createElement('div');
      section.className = 'chat-context-breakdown';
      const heading = document.createElement('h3');
      heading.textContent = 'Conversation context';
      const body = document.createElement('p');
      body.textContent = 'Loading breakdown…';
      const compactBtn = document.createElement('button');
      compactBtn.type = 'button';
      compactBtn.className = 'btn-secondary chat-budget-compact';
      compactBtn.textContent = 'Compact conversation';
      compactBtn.title = 'Summarise older messages; future replies send the summary plus recent history instead of the full transcript. Nothing is deleted.';
      section.append(heading, body);
      // FIX24-UI: Compact shares the footer row with Close (left /
      // right on one baseline) instead of floating on its own row
      // above it. type=button, so the dialog form never submits.
      const footer = dialog.querySelector('form');
      footer.before(section);
      footer.prepend(compactBtn);
      const renderBreakdown = (data) => {
        const c = data.categories || {};
        const rows = [
          ['Instructions', c.instructions], ['Summary', c.summary],
          ['Your messages', c.user_history], ['Replies', c.assistant_history],
          ['Already compacted (not resent)', c.compacted_history],
        ].filter(([, v]) => v > 0)
          .map(([label, v]) => `${label}: ~${v.toLocaleString()} tokens`);
        body.textContent = rows.join(' · ')
          + ` — estimated sent ~${data.estimated_sent_tokens.toLocaleString()} tokens`
          + (data.context_window ? ` of ${data.context_window.toLocaleString()} (${data.utilization_pct}%)` : '')
          + '. Estimates only.';
      };
      apiFetch(`/chats/${encodeURIComponent(chatId)}/context`, {}, false)
        .then((res) => res.ok ? res.json() : Promise.reject(new Error(String(res.status))))
        .then(renderBreakdown)
        .catch(() => { body.textContent = 'Breakdown unavailable right now.'; });
      compactBtn.addEventListener('click', async () => {
        compactBtn.disabled = true;
        body.textContent = 'Compacting…';
        try {
          const res = await apiPost(`/chats/${encodeURIComponent(chatId)}/compact`,
            { model: getWorkspaceModel()?.id || null, keep_recent: 6 });
          const data = await res.json();
          body.textContent = `Compacted ${data.compacted_messages} messages into a summary `
            + `(${data.summary_source === 'model' ? 'model-written' : 'extractive — no model answered'}). `
            + `Estimated sent context ~${data.estimated_sent_before.toLocaleString()} → `
            + `~${data.estimated_sent_after.toLocaleString()} tokens. Full transcript stays readable.`;
          showToast({ type: 'success', title: 'Conversation compacted' });
        } catch (error) {
          body.textContent = error.message;
        } finally {
          compactBtn.disabled = false;
        }
      });
    }
    dialog.addEventListener('close', () => {
      if (budgetDialog === dialog) budgetDialog = undefined;
      dialog.remove();
      if (button.isConnected && getChatHistoryLoad() === history) button.focus();
    }, { once: true });
    document.body.append(dialog);
    dialog.showModal();
  }

  function updateTokenCounter() {
    updateProjectSourceButton();
    const { tokenCounter, messageInput, providerNotice, composer } = elements;
    if (composer) composer.toggleAttribute('data-project-tools-disabled', !projectAllowsModelTools);
    updateWorkspaceToolControl();
    if (!tokenCounter || !messageInput) return;
    const draft = composePrompt(messageInput.value, getAttachedFiles());
    // FIX27-A: whitespace alone read "~1 token" beside a Send that
    // says "type something first" — nothing typed, no estimate.
    const draftTokens = draft.trim() ? estimateTextTokens(draft) : 0;
    // REF-13 (M-P26/C5): an empty draft reads "~0 tokens" with no explanation,
    // so the counter says so in place instead of leaving the user to guess.
    const details = [draftTokens === 1 ? '~1 token' : `~${draftTokens.toLocaleString()} tokens`];
    const notes = ['Estimated draft tokens, including any transcribed audio. The model’s tokenizer determines actual usage.'];
    if (draftTokens === 0) notes.push('Nothing typed yet — type a message to see an estimate of its size.');
    tokenCounter.classList.remove('warning', 'danger');
    const model = getWorkspaceModel();
    syncReplyMediaControl(model);
    if (providerNotice) {
      const provider = model && getProviderDisplayInfo(model.provider).label;
      const mode = getAgentModeEnabled() ? 'Agent' : isPinned && getMode() === 'council' ? 'Council' : '';
      // Q1-CALM: with no model at all this notice stays silent — the
      // setup/welcome message says it once. (This notice repeating
      // the refusal also wrapped the controls row and grew the
      // composer from 131px to 167px.)
      providerNotice.hidden = !provider;
      const projectTools = !mode && !projectAllowsModelTools ? ' · Model tools disabled by project' : '';
      const memoryOn = getActiveChatId() ? chatUsesSavedMemory : getSetting('newChatUsesSavedMemory') !== false;
      const projectMemory = mode ? '' : !memoryOn ? ' · Saved memory off'
        : projectUsesMemory ? ' · Includes project memory' : '';
      const mediaCharges = replyMediaChoice ? ' · Media charges may apply' : '';
      // FIX12-CHATBOX: narrow widths hide the plain "Sends to X"
      // duplicate of the model button, but a mode or warning in this
      // line must stay visible at every width.
      providerNotice.classList.toggle('has-warning',
        Boolean(mode || projectTools || projectMemory || mediaCharges));
      providerNotice.textContent = !provider ? '' : mode ? `${mode} sends to ${provider}`
        : `Sends to ${provider}${projectTools}${projectMemory}${mediaCharges}`;
    }
    if (model && !getAgentModeEnabled() && (!isPinned || getMode() !== 'council')) {
      const history = getMessages().slice(-199);
      const inputTokens = draftTokens + history.reduce((sum, message) => sum + estimateMessageTokens(message), 0);
      const replyLimit = replyLimitForModel(model, workspaceTune?.read().tokens ?? (isPinned ? getMaxTokens() : 'auto'));
      if (Number.isSafeInteger(model.context_window) && model.context_window > 0) {
        const separateOutputBudget = model.capabilities?.separate_output_budget === true;
        const automaticReply = model.capabilities?.auto_reply_tokens_by_effort?.[composerReasoningEffort()]
          ?? model.capabilities?.auto_reply_tokens;
        const autoReservation = Math.max(0, Math.min(
          automaticReply || 1024,
          model.capabilities?.max_output_tokens || Infinity,
          model.context_window - CHAT_CONTEXT_SAFETY_MARGIN - 1,
        ));
        const reservedOutput = separateOutputBudget ? 0 : replyLimit ?? autoReservation;
        const available = Math.max(0, model.context_window - reservedOutput - CHAT_CONTEXT_SAFETY_MARGIN);
        details.push(`~${inputTokens.toLocaleString()} / ${available.toLocaleString()} context`);
        notes.push(separateOutputBudget
          ? 'This model has separate input and reply limits. System context and attachments can increase input use.'
          : 'The input budget reserves room for the model’s reply. System context and attachments can increase use.');
        if (!separateOutputBudget && replyLimit === null && automaticReply) {
          notes.push(`Auto reserves ${autoReservation.toLocaleString()} tokens in the context estimate.`);
        }
        if (draftTokens > available || !available) {
          tokenCounter.classList.add('danger');
          details.push('Check draft length');
          notes.push('This draft may exceed the input budget. Shorten it or select a model with more room.');
        } else if (inputTokens >= available * 0.85) {
          tokenCounter.classList.add('warning');
          if (inputTokens > available) details.push('History may be trimmed');
          notes.push('The conversation is near its input budget. Earlier messages may be omitted to fit the available context.');
        }
      }
      const inputCost = estimateTokenCost(inputTokens, model.input_price_per_token_usd);
      const replyCost = !replyMediaChoice && inputTokens > 0 ? estimateTokenCost(replyLimit, model.output_price_per_token_usd) : '';
      if (inputCost) details.push(`${inputCost} est. input`);
      if (replyCost) details.push(`${replyCost} at reply cap`);
      if (inputCost || replyCost) {
        notes.push('Token costs use the selected model’s listed USD rates. System additions, tools, attachments, and other charges can increase the total.');
      }
      if (replyMediaChoice) notes.push('The provider bills generated media separately. A total reply cost estimate is unavailable.');
      else if (model.output_price_per_token_usd > 0 && !replyLimit) notes.push('Set a reply limit in Tune to estimate output cost at that limit.');
    }
    if (projectSource) notes.push('The selected project source can add up to 2,000 characters.');
    budgetNotes = notes;
    tokenCounter.textContent = details.join(' · ');
    // FIX12-CHATBOX: a lone "~0 tokens" is clutter beside Send; the
    // estimate appears when there is a draft, context, cost or a
    // warning to report.
    tokenCounter.hidden = draftTokens === 0 && details.length === 1;
    // D-P4-A3-4 (F-P2-11): the counter opens the estimate dialog, so it
    // is a control, not a status display — carry a visible info affordance
    // so keyboard focus on it reads as intentional. (textContent above
    // wipes children, so the icon is appended after, on every update.)
    const infoIcon = document.createElement('i');
    infoIcon.className = 'fa-solid fa-circle-info';
    infoIcon.setAttribute('aria-hidden', 'true');
    tokenCounter.append(infoIcon);
    tokenCounter.title = notes.join(' ');
    tokenCounter.setAttribute('aria-label', `Context and cost estimate. ${tokenCounter.textContent}`);
  }

  function resizeComposerInput() {
    const ta = elements.messageInput;
    if (!ta) return;
    const previousScroll = ta.scrollTop;
    ta.style.height = 'auto';
    ta.style.height = `${ta.scrollHeight}px`;
    ta.scrollTop = previousScroll;
  }

  /** Auto-resize the textarea and update draft state. */
  function autoResizeTextarea() {
    resizeComposerInput();
    syncComposerSendState();
    updateTokenCounter();
    scheduleDraftSnapshot();
    if (!isPinned) syncWorkspaceDraft();
  }

  function syncWorkspaceDraft() {
    if (isPinned) return;
    const dirty = Boolean(elements.messageInput?.value.trim() || getAttachedFiles().length || composerDrafts.size);
    setWorkspaceDraftStatus(findRoot(), dirty, { warnOnUnload: false });
  }

  /**
   * Stop generation by aborting the current request.
   */
  function stopGeneration() {
    const ac = getAbortController();
    if (!ac || elements.stopBtn?.disabled) return;
    // FIX34-A: Stop means stop — queued follow-ups used to drain
    // and send the instant the stopped reply unwound, starting a
    // new generation the user had just cancelled. Their words go
    // back to the message box instead; sending again is a choice.
    // P51B113-C: disabling the focused Stop dropped keyboard focus
    // to <body> for good (the settle refocus checks activeElement,
    // already body by then). Hand it to the box first, fine pointer
    // only so a phone tap never summons the keyboard.
    if (queuedMessages.length) {
      clearQueue({ restore: true, focus: false });
      scheduleDraftSnapshot();
    }
    // P47-UI40: stopping must look stopped at once — a hung provider
    // unwinds slowly, and an unchanged Stop button reads as dead.
    if (elements.stopBtn) {
      if (document.activeElement === elements.stopBtn
          && window.matchMedia('(pointer: fine)').matches) {
        elements.messageInput?.focus({ preventScroll: true });
      }
      elements.stopBtn.disabled = true;
      elements.stopBtn.setAttribute('aria-label', 'Stopping…');
      elements.stopBtn.title = 'Stopping…';
    }
    // FIX5-CHAT-VOICE: only a LIVE chip says Stopping — agent/
    // council have no chip, and the last assistant node is then the
    // previous reply, whose settled 'Done — Xs' was overwritten.
    const label = elements.messages?.querySelector(
      '.msg.assistant:last-of-type .msg-thinking[data-phase="connecting"] .thinking-label, '
      + '.msg.assistant:last-of-type .msg-thinking[data-phase="thinking"] .thinking-label, '
      + '.msg.assistant:last-of-type .msg-thinking[data-phase="writing"] .thinking-label');
    if (label) label.textContent = 'Stopping…';
    ac.abort();
  }

  /**
   * Start a new chat with the composer prefilled (UI-simplify: Library
   * "Use in chat" reuses this instead of copy-paste). Does not send.
   */
  async function startNewChatWithText(text) {
    const reset = startNewChat({ restoreDraft: false });
    const history = getChatHistoryLoad();
    // FIX34-A: a refused reset (reply still streaming) must not
    // overwrite the composer with the prefilled text.
    if (await reset === false) return;
    if (getChatHistoryLoad() !== history) return;
    elements.messageInput.value = text || '';
    autoResizeTextarea();
    elements.messageInput?.focus();
  }

  /**
   * Start a new chat.
   */
  async function startNewChat({ preserveDraft = false, restoreDraft = true, resetSidebar = true } = {}) {
    // FIX34-A: New chat mid-reply aborted silently and the turn
    // was never saved — no sidebar row, no reply, the sent prompt
    // resurfaced as a draft in the new chat. Refuse plainly (the
    // Temporary toggle already does); Stop first to leave.
    if (plainReplyInFlight()) {
      showToast({ type: 'info', title: 'Wait for this reply to finish',
        message: 'Starting a new chat now would lose this reply. Press Stop first if you want to leave.' });
      return false;
    }
    releaseInlineChatAudio(findRoot());
    showFailedTurn(null);
    rememberConversationScroll();
    displayedChatId = undefined;
    instructionsDialog?.close();
    findDialog?.close();
    modelBranchDialog?.close();
    messageLabelsDialog?.close();
    projectSourceDialog?.close();
    budgetDialog?.close();
    attachmentPreviewDialog?.close();
    // P38-COMPOSER: queued words join the draft before it is
    // remembered, so leaving a chat never discards them.
    // FIX10-CHAT: fresh drafts remembered too.
    clearQueue({ restore: true });
    // FIX26-A: chips/background belong to the chat being
    // left; they survived into new/temporary chats.
    chipsFor = null;
    if (elements.followups) {
      elements.followups.hidden = true;
      elements.followups.replaceChildren();
      elements.followups.scrollLeft = 0;
    }
    renderBackgroundBar([]);
    if (getActiveChatId() !== null || elements.messageInput?.value
        || getAttachedFiles().length || projectSource) {
      rememberComposerDraft();
    }
    temporaryMode = false; // P7-1: a new chat is saved unless Temporary is on
    syncTemporaryUi();
    activeProjectId = undefined;
    projectAllowsModelTools = true;
    projectUsesMemory = false;
    chatUsesSavedMemory = true;
    projectSource = undefined;
    if (!preserveDraft) replyMediaChoice = undefined;
    resetChatState();
    // SG-0369: starting a new chat abandons any unsaved first-turn
    // interruption in this tab (in-session parity: the in-memory
    // interrupted state is dropped on the view reset).
    clearInterruptedReply(null, tabId);
    knownHistoryRevision = undefined;
    knownProjectContext = undefined;
    historyHasMore = false;
    historyTotalCount = 0;
    historyLoadingOlder = false;
    renderLoadOlderButton();
    clearHistoryConflictAction();
    if (!preserveDraft) {
      if (restoreDraft) {
        restoreComposerDraft(null);
      } else {
        if (elements.messageInput) elements.messageInput.value = '';
        setAttachedFiles([]);
        if (isPinned) resetMessageTools();
        renderFileChips();
        scheduleDraftSnapshot();
      }
      // P4-G6: abandoning an interrupted first turn must not abandon its
      // typed prompt; surface it in the new-chat composer instead.
      if (restoreDraft) restorePendingSubmittedDraft(null);
      if (getActiveTabId() !== tabId) switchTab(tabId);
    }
    if (!elements.messageInput?.value && !getAttachedFiles().length) {
      const mode = getSetting('defaultMode');
      if (isPinned) {
        const next = isChatPreset(mode) && !modeUnavailableReason(mode) ? mode : 'chat';
        if (next !== getMode()) setMode(next);
      } else {
        setWorkspaceTaskMode(mode);
      }
    }
    setSendButtonState(false);
    elements.errorState?.classList.add('hidden');
    elements.backendDownState?.classList.add('hidden');
    elements.skeletonWrap?.classList.add('hidden');
    elements.messages?.classList.remove('hidden');
    elements.messages.innerHTML = '';
    elements.welcomeScreen?.classList.remove('hidden');
    void loadFailedTurn(null);
    autoResizeTextarea();
    if (!preserveDraft || document.activeElement === document.body) {
      elements.messageInput?.focus({ preventScroll: true });
    }
    autoscroll?.resetFollow();
    if (isPinned) {
      const history = getChatHistoryLoad();
      const { renderChatHistory, resetHistoryView } = await import('../sidebar/sidebar.js');
      if (getChatHistoryLoad() === history) {
        // P51B112-C: every explicit New chat resets the sidebar
        // view; delete/archive (resetSidebar:false) and boot keep it.
        if (resetSidebar && !preserveDraft) resetHistoryView();
        else renderChatHistory(document.getElementById('searchChats')?.value || '');
      }
    }
  }

  /**
   * Initialize chat event listeners.
   */
  function initChatEvents({ openingConversation = false } = {}) {
    initElements();
    chatListeners?.abort();
    chatListeners = new AbortController();
    const { signal } = chatListeners;
    // P39-CHATFIX: calm composer — secondary controls behind one
    // More pill, collapsed by default on every load (expanded state
    // never persists into clutter). A dot on More says an option
    // inside is on, so nothing active is ever hidden silently.
    if (elements.composerMoreBtn && elements.composerMore) {
      const moreBtn = elements.composerMoreBtn;
      const more = elements.composerMore;
      // FIX39-C: the workspace More pill claimed aria-expanded but
      // named nothing it controls (its panel had no id, unlike the
      // main composer's #composerMore).
      if (!more.id) more.id = 'chatWorkspaceComposerMore';
      moreBtn.setAttribute('aria-controls', more.id);
      const syncMoreDot = () => {
        // P51B113-C: the generic selector counted defaults inside
        // the sub-popovers (Chat mode aria-pressed, Tune Auto), so
        // merely opening Mode lit the dot and "some are on" lied
        // forever. Count only real opt-ins: direct toggles, the
        // sources checkbox, Tools/Plan-first switches, non-Chat mode.
        const mode = more.querySelector('#modeBtn')?.dataset.mode;
        const active = (mode && mode !== 'chat')
          || more.querySelector('#toolsBtn')?.dataset.webOn === 'true'
          || more.querySelector(
            ':scope>button[aria-pressed="true"],'
            + ':scope>label input[type="checkbox"]:checked,'
            + '[data-skip-model-tools]:checked,'
            // P51B114-F: a recovered/selected tool restriction
            // is a real opt-in too; without this the dot lied
            // off while tools were restricted (tabs 368).
            + '[data-restrict-tools]:checked,'
            + '[data-model-tool]:checked,'
            + '[data-agent-plan-first]:checked');
        const dot = moreBtn.querySelector('.composer-more-dot');
        if (dot) dot.hidden = !active;
        moreBtn.setAttribute('aria-label', active
          ? 'More message options (some are on)' : 'More message options');
      };
      const subOpen = () => more.querySelector('.composer-popover:not(.hidden)');
      const syncMoreFade = () => more.classList.toggle('menu-more-below',
        !more.hidden && !subOpen()
        && more.scrollHeight - more.scrollTop - more.clientHeight > 4);
      more.addEventListener('scroll', syncMoreFade, { passive: true, signal });
      const setMoreOpen = (open) => {
        if (open) { closeNotebookSourcePicker(); closeModelDropdown(); }
        composerMoreOpen = open;
        more.hidden = !open;
        moreBtn.setAttribute('aria-expanded', String(open));
        if (open) {
          more.classList.remove('composer-more-down', 'composer-more-left');
          const btnRect = moreBtn.getBoundingClientRect();
          // FIX16-UI: anchor to the trigger on desktop (it opened
          // ~290px away at the composer's right edge); phones keep
          // the right-edge sheet; resize re-runs this.
          if (more.offsetParent) {
            const hostRect = more.offsetParent.getBoundingClientRect();
            const composer = more.closest('.composer');
            // P51B109-C: phones kept the CSS bottom (above the
            // controls row), so the panel covered the textarea
            // and the typed draft (390px: panel bottom 777,
            // composer top 734). Anchor above the whole composer
            // at every width; only the left anchor is desktop's.
            more.style.bottom = composer
              ? `${hostRect.top - composer.getBoundingClientRect().top
                  + hostRect.height + 8}px`
              : '';
            if (window.innerWidth >= 641) {
              const maxLeft = Math.max(0,
                hostRect.width - more.offsetWidth);
              const left = Math.min(maxLeft,
                Math.max(0, btnRect.left - hostRect.left));
              more.style.left = `${left}px`;
              more.style.right = 'auto';
            } else {
              more.style.left = '';
              more.style.right = '';
            }
          } else {
            more.style.left = '';
            more.style.right = '';
            more.style.bottom = '';
          }
          // FIX31-A: flip down only when below has more room
          // (unconditional: bottom 837 in a 500px window).
          more.style.maxHeight = '';
          const menuRect = more.getBoundingClientRect();
          if (menuRect.top < 8) {
            const host = more.offsetParent;
            const below = window.innerHeight - 16
              - (host ? host.getBoundingClientRect().bottom : btnRect.bottom);
            const above = menuRect.bottom - 8;
            if (below > above && below >= 160) {
              more.classList.add('composer-more-down');
              more.style.bottom = '';
              more.style.maxHeight = `${below}px`;
            } else more.style.maxHeight = `${Math.max(140, above)}px`;
          }
          // FIX11-CHATBOX: a menu 5px from the edge is on-screen;
          // flipping it left-aligned pushed its right edge flush to
          // the viewport at 320px. Flip only when truly clipped.
          if (more.getBoundingClientRect().left < 4) {
            more.classList.add('composer-more-left');
          }
        }
        syncMoreDot();
        syncMoreFade();
      };
      moreBtn.addEventListener('click', () => setMoreOpen(more.hidden), { signal });
      const walkMore = (event, fromTrigger) => {
        if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)
            || subOpen()) return;
        const rows = [...more.querySelectorAll(':scope>button,:scope>.composer-popover-wrap>button,:scope>label input')]
          .filter((el) => !el.disabled && el.offsetParent);
        if (!rows.length) return;
        event.preventDefault();
        const at = fromTrigger ? -1 : rows.indexOf(document.activeElement);
        const down = event.key === 'ArrowDown';
        rows[event.key === 'Home' ? 0 : event.key === 'End' ? rows.length - 1
          : at < 0 ? (down ? 0 : rows.length - 1)
          : (at + (down ? 1 : -1) + rows.length) % rows.length].focus();
      };
      moreBtn.addEventListener('keydown', (event) => {
        if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
        if (more.hidden) setMoreOpen(true);
        walkMore(event, true);
      }, { signal });
      more.addEventListener('keydown', (event) => {
        if (!event.target.closest?.('.composer-popover')) walkMore(event);
      }, { signal });
      // FIX23-UI: the model menu opening closes More + Sources
      // (models.js cannot import chat.js; it announces instead).
      window.addEventListener('sangam:composer-surface-open', (event) => {
        if (event.detail?.surface === 'model') {
          setMoreOpen(false);
          closeNotebookSourcePicker();
        }
      }, { signal });
      // P51-FIX: the More menu closes like a menu — outside click or
      // Escape — instead of staying open over the conversation.
      document.addEventListener('click', (event) => {
        // Synthetic clicks (toast auto-dismiss) are not the user
        // clicking away from the menu.
        if (event.isTrusted && !more.hidden && !more.contains(event.target)
            && !moreBtn.contains(event.target)
            && !event.target.closest('.composer-more-btn')
            && !event.target.closest('.composer-row, .composer-meta')
            && !event.target.closest('[role="dialog"], dialog')) setMoreOpen(false);
      }, { signal });
      document.addEventListener('keydown', (event) => {
        // A sub-popover (Mode/Tools/Tune) owns Escape first: it
        // closes itself and refocuses its own button.
        // FIX2-CHAT: focus inside the menu is the normal case after
        // toggling an option — Escape must still close it (only an
        // open sub-popover owns Escape first).
        if (event.key === 'Escape' && !more.hidden
            && !more.querySelector('.composer-popover:not(.hidden)')
            // The sub-popover's own Escape handler may run first and
            // close it (restoring focus to its button); the event
            // target still shows that Escape belonged to it.
            && !event.target.closest?.('.composer-popover')) {
          setMoreOpen(false);
          moreBtn.focus();
        }
      }, { signal });
      // FIX5-CHAT-VOICE: tapping into the message box closes More
      // (it floated over the reply while typing); resize/rotate
      // repositions it for the new size instead of stranding it.
      elements.messageInput?.addEventListener('pointerdown', () => {
        if (!more.hidden) setMoreOpen(false);
      }, { signal });
      window.addEventListener('resize', () => {
        if (!more.hidden) setMoreOpen(true);
      }, { signal });
      more.addEventListener('click', syncMoreDot, { signal });
      more.addEventListener('change', syncMoreDot, { signal });
      // Mode/web-search can change outside the panel (slash, one-shot
      // web search turning itself off after a reply): re-sync the dot.
      document.addEventListener('sangam:mode-changed', syncMoreDot, { signal });
      document.addEventListener('sangam:settings-changed', syncMoreDot, { signal });
      syncComposerMoreDot = syncMoreDot;
      syncMoreDot();
      // A re-render (model select, chat load) must not silently
      // close a menu the user opened.
      if (composerMoreOpen) setMoreOpen(true);
    }
    if (elements.toolSelection) {
      syncWorkspaceToolSelection = wireModelToolSelection(elements.toolSelection, {
        read: toolNamesForDraft,
        write(selection) {
          workspaceToolSelection = selection;
          scheduleDraftSnapshot();
        },
        model: getWorkspaceModel,
        available: workspaceToolsAvailable,
        skipped: skipModelToolsForDraft,
        focusFallback: () => workspaceToolsAvailable() ? elements.disableTools : elements.modelPicker,
      });
      elements.disableTools.addEventListener('change', () => {
        syncWorkspaceToolSelection();
        scheduleDraftSnapshot();
      }, { signal });
    }
    workspaceTune = wireWorkspaceTune(elements.tune, getWorkspaceModel, signal, {
      initialValues: initialTune,
      onChange(values) {
        onTuneChange?.(values);
        if (values.effort === 'off' && effectiveTaskMode === 'think') setWorkspaceTaskMode('chat');
        updateTokenCounter();
      },
    });
    signal.addEventListener('abort', subscribeMessages(updateTokenCounter), { once: true });
    if (isPinned) {
      signal.addEventListener('abort', subscribeSelectedModel(updateTokenCounter), { once: true });
      signal.addEventListener('abort', subscribeMaxTokens(updateTokenCounter), { once: true });
      signal.addEventListener('abort', subscribeReasoningEffort(updateTokenCounter), { once: true });
      document.addEventListener('sangam:mode-changed', updateTokenCounter, { signal });
    }
    // REF-3: re-evaluate the composer's no-model state when the model
    // catalogue settles or changes (provider linked, Ollama up, key saved).
    const refreshComposerForModelChange = () => { updateTokenCounter(); updateSendAvailability(); };
    signal.addEventListener('abort', subscribeModels(refreshComposerForModelChange), { once: true });
    window.addEventListener('sangam:model-catalog-state', refreshComposerForModelChange, { signal });
    window.addEventListener('sangam:model-changed', refreshComposerForModelChange, { signal });
    updateTokenCounter();
    const updateCompareBar = () => { if (elements.compareBar) elements.compareBar.hidden = !getActiveChatId(); };
    // FIX41-A: four top links were permanent clutter; one quiet
    // "Chat tools" button now holds them in a menu (same buttons,
    // same handlers). Esc/outside-click close, focus returns here,
    // and dialogs return focus to this visible button, not a
    // hidden menu item.
    const toolsMenu = elements.compareBar?.querySelector('.chat-tools-menu');
    const setToolsOpen = (open) => {
      if (!toolsMenu || !elements.toolsBtn) return;
      toolsMenu.hidden = !open;
      elements.toolsBtn.setAttribute('aria-expanded', String(open));
    };
    elements.toolsBtn?.addEventListener('click', () => {
      setToolsOpen(toolsMenu?.hidden !== false);
    }, { signal });
    toolsMenu?.addEventListener('click', (event) => {
      if (event.target.closest('button')) setToolsOpen(false);
    }, { signal });
    toolsMenu?.addEventListener('keydown', (event) => {
      if (event.key !== 'Escape') return;
      event.preventDefault(); setToolsOpen(false); elements.toolsBtn?.focus();
    }, { signal });
    elements.toolsBtn?.addEventListener('keydown', (event) => {
      if (event.key !== 'Escape' || toolsMenu?.hidden) return;
      event.preventDefault(); setToolsOpen(false);
    }, { signal });
    document.addEventListener('click', (event) => {
      if (toolsMenu && !toolsMenu.hidden
          && !elements.compareBar?.contains(event.target)) setToolsOpen(false);
    }, { signal });
    elements.compareBar?.addEventListener('focusout', (event) => {
      if (!elements.compareBar.contains(event.relatedTarget)) setToolsOpen(false);
    }, { signal });
    elements.instructionsBtn?.addEventListener('click', () => openChatInstructions(elements.toolsBtn || elements.instructionsBtn), { signal });
    elements.findBtn?.addEventListener('click', () => openChatFind(elements.toolsBtn || elements.findBtn), { signal });
    elements.sourcesBtn?.addEventListener('click', () => void openNotebookSourcePicker(), { signal });
    // FIX29-A: Sources arrows were dead and forward Tab never
    // reached the panel (it precedes the textarea in the DOM).
    elements.sourcesBtn?.addEventListener('keydown', (event) => {
      if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
      event.preventDefault();
      if (!chatNotebookPickerPanel || chatNotebookPickerPanel.hidden) {
        // The panel shows synchronously; its lanes load async.
        // Enter now, not after the fetches, or focus sits on
        // Sources while the panel is already open.
        void openNotebookSourcePicker();
      }
      const panel = chatNotebookPickerPanel;
      if (!panel || panel.hidden) return;
      (event.key === 'ArrowDown'
        ? panel.querySelector('#nbPickerSelect')
        : panel.querySelector('#nbPickerDone'))?.focus();
    }, { signal });
    updateSourcesButton();
    // P4-G1 (G-17): offline boundary line — follow the real
    // reachability probe; re-probe when the browser's connectivity
    // flips so the line appears/disappears with the network, and
    // refresh when the catalog lands (local test model truth).
    if (elements.offlineBoundaryLine) {
      if (getProviderReachabilityState() === 'ready') {
        void refreshOfflineBoundary(getProviders());
      }
      signal.addEventListener('abort', subscribeProviders(() => {
        if (getProviderReachabilityState() === 'ready') {
          void refreshOfflineBoundary(getProviders());
        } else if (elements.offlineBoundaryLine) {
          elements.offlineBoundaryLine.hidden = true;
        }
      }), { once: true });
      signal.addEventListener('abort', subscribeModels(() => {
        if (getProviderReachabilityState() === 'ready') {
          void refreshOfflineBoundary(getProviders());
        }
      }), { once: true });
      window.addEventListener('online', () => void reprobeOfflineBoundary(), { signal });
      window.addEventListener('offline', () => void reprobeOfflineBoundary(), { signal });
    }
    const unsubscribeCompareBar = subscribeActiveChatId((chatId) => {
      showFailedTurn(null);
      if (getChatHistoryLoad().status === 'ready') {
        displayedChatId = chatId;
        knownProjectContext = chatId ? { chatId, revision: null } : undefined;
      }
      updateCompareBar();
    });
    signal.addEventListener('abort', unsubscribeCompareBar, { once: true });
    signal.addEventListener('abort', () => showFailedTurn(null), { once: true });
    updateCompareBar();
    if (!isPinned && !openingConversation) void loadFailedTurn(null);
    elements.failedTurnBtn?.addEventListener('click', async (event) => {
      const view = failedTurnView;
      if (!view) return;
      const origin = event.currentTarget;
      const firstTurn = !getActiveChatId();
      const { inspectFailedTurn } = await import('../inspector/inspector.js');
      inspectFailedTurn(view.attempt, { origin, signal: view.controller.signal, firstTurn });
    }, { signal });
    elements.compareBtn?.addEventListener('click', async (event) => {
      const chatId = getActiveChatId();
      const trigger = elements.toolsBtn || event.currentTarget;
      if (!chatId) return;
      try {
        const { openChatComparison } = await import('./comparison.js');
        if (!signal.aborted && getActiveChatId() === chatId) openChatComparison(chatId, trigger);
      } catch (error) {
        if (!signal.aborted && getActiveChatId() === chatId) {
          showToast({ type: 'error', title: 'Could not open comparison', message: error?.message || String(error) });
        }
      }
    }, { signal });
    window.addEventListener('beforeunload', warnUnsavedComposer, { signal });
    window.addEventListener('pagehide', snapshotComposerDrafts, { signal });
    if (isPinned) {
      const applyRestoredDrafts = (detail) => {
        for (const [id, text, toolPolicy] of detail) {
          // FIX6-CHAT: a newer draft from another browser tab
          // replaces the stale copy (local attachments stay).
          composerDrafts.set(id, { text,
            files: composerDrafts.get(id)?.files || [], ...toolPolicy });
        }
        if (getActiveChatId() === null && !elements.messageInput?.value && !getAttachedFiles().length) {
          restoreComposerDraft(null);
        }
        // SG-0369: a first-turn interruption in the new-chat view
        // restores its prompt + partial reply with a Continue button.
        // P4-G6: otherwise a pending submitted prompt (reload mid-turn or
        // after a plain error) returns to the composer.
        if (getActiveChatId() === null) {
          recoverInterruptedReply(null);
          restorePendingSubmittedDraft(null);
        }
      };
      document.addEventListener('sangam:chat-drafts-restored',
        ({ detail }) => applyRestoredDrafts(detail), { signal });
      // FIX17-E2E: on reload the restore event fired before this
      // listener existed; pull the snapshot now so the typed
      // draft returns to the composer (never lose the prompt).
      const savedDrafts = readRecoverableDrafts();
      if (savedDrafts.length) applyRestoredDrafts(savedDrafts);
    }
    if (elements.modelPicker) {
      syncModelPicker = wireWorkspaceModelPicker(elements.modelPicker, {
        selectedId: () => workspaceModelId || getWorkspaceModel()?.id,
        choose: setWorkspaceModelId,
        signal,
      });
      const unsubscribeModels = subscribeModels(renderWorkspaceModels);
      signal.addEventListener('abort', unsubscribeModels, { once: true });
      const unsubscribeProviders = subscribeProviders(() => {
        syncModelPicker();
        updateTokenCounter();
      });
      signal.addEventListener('abort', unsubscribeProviders, { once: true });
      if (!openingConversation) renderWorkspaceModels();
    }
    if (elements.webSearch) {
      const unsubscribeWebSearch = subscribeWebSearchEnabled(updateWebSearchControl);
      signal.addEventListener('abort', unsubscribeWebSearch, { once: true });
      elements.webSearch.addEventListener('change', () => setWebSearchEnabled(elements.webSearch.checked), { signal });
      document.addEventListener('sangam:settings-changed', () => {
        syncWorkspaceTaskMode();
        updateWebSearchControl();
      }, { signal });
      updateWebSearchControl();
    }
    autoscroll?.dispose();
    autoscroll = elements.chatScroll ? createAutoscroll(elements) : null;
    // Send button — always sends a message.
    elements.sendBtn?.addEventListener('click', handleSend, { signal });
    elements.temporaryBtn?.addEventListener('click', () => void setTemporaryMode(!temporaryMode), { signal });
    elements.backgroundBtn?.addEventListener('click', () => void sendBackgroundTurn(), { signal });
    elements.branchesBtn?.addEventListener('click', () => void openBranchTree(), { signal });
    syncTemporaryUi();
    renderQueue();
    elements.replyMedia?.addEventListener('change', () => {
      const model = getWorkspaceModel();
      const kind = elements.replyMedia.value;
      replyMediaChoice = kind && supportsReplyMedia(model, kind) ? { modelId: model.id, kind } : undefined;
      updateTokenCounter();
    }, { signal });
    elements.projectSource?.addEventListener('click', () => openProjectSource(elements.projectSource), { signal });
    elements.tokenCounter?.addEventListener('click', () => openBudgetDetails(elements.tokenCounter), { signal });

    elements.stopBtn?.addEventListener('click', stopGeneration, { signal });
    elements.retryBtn?.addEventListener('click', async () => {
      if (getIsGenerating()) return;
      // FIX35-A: starting the reply hides/disables Retry, which
      // dropped keyboard focus to <body>; land in the box instead
      // (fine pointer only — no keyboard summon on phones).
      const handFocusToComposer = () => {
        if (window.matchMedia('(pointer: fine)').matches) {
          elements.messageInput?.focus({ preventScroll: true });
        }
      };
      const history = getChatHistoryLoad();
      if (history.status === 'failed' || needsLatestHistory()) {
        handFocusToComposer();
        await openConversation(getActiveChatId(), undefined, { preserveModel: !isPinned });
        return;
      }
      if (history.status === 'loading') return;
      const latest = getMessages().at(-1);
      if (latest?.interrupted) {
        handFocusToComposer();
        await continueResponse(latest);
        return;
      }
      // FIX5-CHAT-VOICE: keep the error (and Retry) until a
      // generation actually starts — runGeneration hides it.
      if (!getWorkspaceModel()) {
        showToast({ type: 'info', title: 'Model required', message: 'Select a model before retrying.' });
        return;
      }
      if (latest?.role === 'assistant' && latest.id) {
        handFocusToComposer();
        regenerate(latest);
        return;
      }
      const interrupted = interruptedReplies.get(latest);
      if (interrupted) {
        handFocusToComposer();
        if (interrupted.audioDraft !== undefined) restoreAudioDraft(latest, interrupted);
        else runGeneration(interrupted);
        return;
      }
      if (getLastUserText()) {
        handFocusToComposer();
        const prompt = getMessages().findLast((message) => message.role === 'user');
        runGeneration({ content: getLastUserText(), ...promptOptions(prompt), regenerate: true });
      }
    }, { signal });
    elements.attachBtn?.addEventListener('click', () => {
      if (!elements.fileInput) return;
      const extensions = [...Object.keys(FILE_ICON_MAP), ...CHAT_AUDIO_EXTENSIONS];
      const model = getWorkspaceModel();
      if (supportsComposerImages(model)) {
        extensions.push(...[...CHAT_IMAGE_EXTENSIONS].filter((ext) => acceptsChatImageExtension(ext, model)));
      }
      elements.fileInput.accept = extensions.map((extension) => `.${extension}`).join(',');
      elements.fileInput.click();
    }, { signal });
    elements.fileInput?.addEventListener('change', (e) => { handleFileSelection(e.target.files); e.target.value = ''; }, { signal });

    elements.messageInput?.addEventListener('input', autoResizeTextarea, { signal });
    if (elements.messageInput && typeof ResizeObserver === 'function') {
      let previousWidth;
      const observer = new ResizeObserver(([entry]) => {
        const width = entry.borderBoxSize?.[0]?.inlineSize ?? entry.contentRect.width;
        if (width === previousWidth) return;
        previousWidth = width;
        if (width > 0) resizeComposerInput();
      });
      observer.observe(elements.messageInput, { box: 'border-box' });
      signal.addEventListener('abort', () => observer.disconnect(), { once: true });
    }
    syncWorkspaceTaskMode();
    elements.taskMode?.addEventListener('change', (event) => setWorkspaceTaskMode(event.target.value), { signal });
    elements.messageInput?.addEventListener('paste', (event) => {
      const clipboard = event.clipboardData;
      if (!clipboard) return;
      // P7-11b: paste large text as a file (Ctrl+Shift+V bypass is the
      // browser's plain-paste; here a held Shift on paste also bypasses).
      const pastedText = clipboard.getData('text/plain') || '';
      const threshold = Math.max(500,
        Number(getSetting('pasteLargeTextThreshold')) || 8000);
      if (getSetting('pasteLargeTextAsFile') !== false && !event.shiftKey
          && pastedText.length > threshold && !clipboard.files.length) {
        const file = new File([pastedText], 'pasted-text.txt', { type: 'text/plain' });
        // FIX7-CHAT: only swallow the paste once the file really
        // attached — a refused attachment (full/duplicate) used to
        // eat the pasted words while claiming 'attached'.
        if (handleFileSelection([file])) {
          event.preventDefault();
          showToast({ type: 'info', title: 'Large paste attached as a file',
            message: `${pastedText.length.toLocaleString()} characters. Shift+paste keeps it inline.` });
        } else {
          showToast({ type: 'info', title: 'Pasted inline instead',
            message: 'The paste could not be attached as a file, so the words went into the message box.' });
        }
        return;
      }
      const files = clipboard.files.length ? [...clipboard.files]
        : [...clipboard.items].filter((item) => item.kind === 'file').map((item) => item.getAsFile()).filter(Boolean);
      if (!files.length) return;
      if (!clipboard.getData('text/plain')) event.preventDefault();
      handleFileSelection(files);
    }, { signal });
    elements.messageInput?.addEventListener('keydown', (e) => {
      // P47-UI40: Escape stops a running reply from the composer
      // (ChatGPT/Claude parity); it never clears typed words.
      // FIX6-CHAT: Escape cancelling an IME composition is not a
      // stop command; Escape during a queued upload-send cancels
      // that send (it was uncancellable for up to three minutes).
      if (e.key === 'Escape' && !e.isComposing && e.keyCode !== 229
          && getIsGenerating()) {
        e.preventDefault();
        stopGeneration();
        return;
      }
      if (e.key === 'Escape' && !e.isComposing && e.keyCode !== 229
          && sendStarting) {
        e.preventDefault();
        sendAttempt++;
        showToast({ type: 'info', message: 'Queued send cancelled — your draft is kept.' });
        return;
      }
      if (e.key !== 'Enter' || e.isComposing || e.keyCode === 229) return;
      if (e.altKey && !e.ctrlKey && !e.metaKey) {
        e.preventDefault();
        replaceTextareaRange(e.target, e.target.selectionStart,
          e.target.selectionEnd, '\n');
        e.target.dispatchEvent(new Event('input', { bubbles: true }));
        return;
      }
      const preference = getSetting('composerSendKey');
      const sends = !e.altKey && (e.ctrlKey || e.metaKey || (preference === 'enter' && !e.shiftKey)
        || (preference === 'auto' && e.shiftKey === (window.innerWidth <= 900)));
      if (sends) {
        e.preventDefault();
        if (!e.repeat) handleSend();
      }
    }, { signal });

    if (isPinned) document.addEventListener('sangam:mode-changed', (e) => {
      const mode = e.detail?.mode;
      if (mode === 'agent') {
        showToast({ type: 'info', title: 'Agent mode', message: 'Agent can now use tools (web, files, code).' });
      }
    }, { signal });

    const composerEl = elements.composer;
    let fileDrags = 0;
    const containsFiles = (transfer) => transfer?.types.includes('Files') || transfer?.files.length > 0;
    const clearFileDrag = () => {
      fileDrags = 0;
      composerEl?.removeAttribute('data-file-drag');
    };
    composerEl?.addEventListener('dragenter', (event) => {
      if (!containsFiles(event.dataTransfer)) return;
      event.preventDefault();
      fileDrags++;
      composerEl.setAttribute('data-file-drag', '');
    }, { signal });
    composerEl?.addEventListener('dragover', (event) => {
      if (!containsFiles(event.dataTransfer)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = 'copy';
    }, { signal });
    composerEl?.addEventListener('dragleave', () => {
      if (fileDrags > 0 && --fileDrags === 0) clearFileDrag();
    }, { signal });
    composerEl?.addEventListener('drop', (event) => {
      clearFileDrag();
      if (!containsFiles(event.dataTransfer)) return;
      event.preventDefault();
      handleFileSelection(event.dataTransfer.files);
    }, { signal });
    // FIX27-A: guard the window — a missed drop opened the file
    // and left Sangam. Chat-surface drops attach; other surfaces
    // keep their own drop zones.
    const chatView = composerEl?.closest('.chat-view');
    document.addEventListener('dragover', (event) => {
      if (!containsFiles(event.dataTransfer)) return;
      event.preventDefault();
      if (chatView?.contains(event.target)) {
        event.dataTransfer.dropEffect = 'copy';
        composerEl?.setAttribute('data-file-drag', '');
      } else {
        composerEl?.removeAttribute('data-file-drag');
      }
    }, { signal });
    document.addEventListener('dragleave', (event) => {
      if (!event.relatedTarget) clearFileDrag();
    }, { signal });
    document.addEventListener('drop', (event) => {
      if (!containsFiles(event.dataTransfer)) return;
      event.preventDefault();
      const onChat = chatView?.contains(event.target)
        && !composerEl?.contains(event.target);
      clearFileDrag();
      if (onChat) handleFileSelection(event.dataTransfer.files);
    }, { signal });
    signal.addEventListener('abort', clearFileDrag, { once: true });

    elements.suggestionCards.forEach((card) => {
      card.addEventListener('click', () => {
        if (draftBlocksReplacement(card.dataset.prompt || '')) return;
        if (card.dataset.needsFile === 'true' && getAttachedFiles().length === 0) {
          elements.messageInput.value = card.dataset.prompt || '';
          autoResizeTextarea();
          elements.fileInput?.click();
          elements.messageInput?.focus();
          return;
        }
        elements.messageInput.value = card.dataset.prompt;
        autoResizeTextarea();
        // FIX33-A: sending hides the welcome (and this card), which
        // dropped focus to <body>; land in the composer instead
        // (fine pointer only — no keyboard summon on phones).
        if (window.matchMedia('(pointer: fine)').matches) {
          elements.messageInput?.focus({ preventScroll: true });
        }
        handleSend();
      }, { signal });
    });

    const workspaceCommands = isPinned ? undefined : [
      {
        cmd: 'think', label: 'Think', desc: 'Enable adjustable reasoning in this Chat',
        available: () => Boolean(elements.taskMode) && !modeUnavailableReason('think', getWorkspaceModel() ?? null),
        run: () => setWorkspaceTaskMode('think'),
      },
      {
        cmd: 'research', label: 'Research', desc: 'Use web research with citations in this Chat',
        available: () => Boolean(elements.taskMode) && !modeUnavailableReason('research'),
        run: () => setWorkspaceTaskMode('research'),
      },
      {
        cmd: 'analyze', label: 'Analyze', desc: 'Examine evidence and assumptions in this Chat',
        available: () => Boolean(elements.taskMode),
        run: () => setWorkspaceTaskMode('analyze'),
      },
      {
        cmd: 'chat', label: 'Chat', desc: 'Use standard conversation mode in this Chat',
        available: () => Boolean(elements.taskMode),
        run: () => setWorkspaceTaskMode('chat'),
      },
      {
        cmd: 'search', label: 'Search the web', desc: 'Search the web for the next reply in this Chat',
        available: () => Boolean(elements.webSearch && !elements.webSearch.disabled),
        run: () => { if (!elements.webSearch.disabled) setWebSearchEnabled(true); },
      },
      {
        cmd: 'tune', label: 'Tune', desc: 'Open generation settings for this Chat',
        available: () => Boolean(workspaceTune), run: () => workspaceTune.open(),
      },
      {
        // P3-51 (D-P51-5): /spec opens the per-project spec workflow
        // for this chat's project. It is a command, not a mode: the
        // slash menu runs it directly, and a fully typed "/spec
        // <title>" is intercepted in handleSend instead of going to
        // the model. The pinned chat has no project context, so it
        // is workspace-chat only (workspaceCommands is undefined
        // when pinned).
        cmd: 'spec', label: 'Start a spec', desc: 'Open the per-project spec workflow for this chat’s project',
        run: () => openSpecWorkflow(''),
      },
    ];
    import('../composer/slash.js').then((m) => {
      m.initSlashMenu(elements.messageInput, signal, { workspaceCommands });
    }).catch(() => {});
    // P7-11b: @/#/$/: triggers + ghost Tab completion.
    import('../composer/triggers.js').then((m) => {
      m.initComposerTriggers(elements.messageInput, signal, {
        onModel: (modelId) => {
          const model = getModels().find((item) => item.id === modelId);
          if (!model) return;
          if (isPinned) selectModel(model); else setWorkspaceModelId(modelId);
          showToast({ type: 'info', title: `Model: ${model.name || modelId}` });
        },
        onUrl: async (url) => {
          try {
            await apiPost('/knowledge/ingest-url', { url });
            showToast({ type: 'success', title: 'Web page added to Knowledge' });
          } catch (err) { showError(err?.message || String(err), 'Could not add that web page'); }
        },
      });
    }).catch(() => {});
    import('../composer/format_toolbar.js').then((m) => {
      m.initFormatToolbar(elements.messageInput, signal);
    }).catch(() => {});
    document.addEventListener('sangam:reload-active-chat', () => {
      const active = getActiveChatId();
      if (active && !getIsGenerating()) void openConversation(active);
    }, { signal });
    import('../composer/ghost.js').then((m) => {
      m.initGhostCompletion(elements.messageInput, signal,
        { getModel: () => getWorkspaceModel()?.id || null });
    }).catch(() => {});
    initPreferenceBehaviours(signal);
    syncComposerPrefs();
    document.addEventListener('sangam:settings-changed', syncComposerPrefs, { signal });
    // P51B10-C: a language pack loads async; applyI18n repaints
    // data-i18n labels, but the placeholder/send words are set here
    // from t(), so they lagged one language behind until the next
    // settings change. Re-sync when the pack actually lands.
    document.addEventListener('sangam:language-changed', syncComposerPrefs, { signal });
    window.addEventListener('resize', syncComposerPrefs, { signal });
    autoResizeTextarea();
  }

  function dispose() {
    releaseInlineChatAudio(findRoot());
    instructionsDialog?.close();
    findDialog?.close();
    modelBranchDialog?.close();
    messageLabelsDialog?.close();
    projectSourceDialog?.close();
    budgetDialog?.close();
    attachmentPreviewDialog?.close();
    chatListeners?.abort();
    // FIX4-CHAT-VOICE: a disposed workspace must not keep polling
    // (queue drain could send from a dead view; background poll
    // kept hitting the server for a closed tab).
    clearQueue();
    stopBackgroundPoll();
    autoscroll?.dispose();
    composerDrafts.clear();
    conversationScrollPositions.clear();
    resetChatState();
    elements = {};
  }

  return {
    buildMessageNode, initElements, setSendButtonState, renderMessages,
    renderFileChips, switchComposerDraft, discardComposerDraft, handleFileSelection,
    handleSend, regenerate, runGeneration, scrollToBottom,
    autoResizeTextarea, stopGeneration, startNewChatWithText, startNewChat,
    initChatEvents, openConversation, plainReplyInFlight, dispose, toggleWebSearch, recoverWorkspaceDrafts, recoverInterruptedReply,
    attachStudioImage,
    focusMessage,
  };
}

export const {
  buildMessageNode, initElements, setSendButtonState, renderMessages,
  renderFileChips, switchComposerDraft, discardComposerDraft, handleFileSelection,
  handleSend, regenerate, runGeneration, scrollToBottom,
  autoResizeTextarea, stopGeneration, startNewChatWithText, startNewChat,
  initChatEvents, openConversation, plainReplyInFlight,
  attachStudioImage,
  focusMessage,
} = createChatWorkspace(pinnedChatWorkspaceState, () => document.getElementById('chatView') || document);

// P7-11: attach a note from elsewhere (Knowledge → Notebooks) to
// the next chat turn. Returns false when the 5-note cap is full.
export function attachNoteToChat(noteId) {
  if (!noteId || chatAttachedNoteIds.includes(noteId)) return true;
  if (chatAttachedNoteIds.length >= 5) return false;
  chatAttachedNoteIds = [...chatAttachedNoteIds, noteId];
  return true;
}

export function mountChatWorkspace(container, {
  tabId, chatId, modelId, tune, taskMode, onConversationChange, onModelChange, onTuneChange, onTaskModeChange,
  restoreDrafts, canRecover,
}) {
  const template = document.getElementById('chatWorkspaceTemplate');
  container.append(template.content.cloneNode(true));
  const root = container.querySelector('.chat-view');
  applyI18n(root);
  const state = createChatWorkspaceState();
  const workspace = createChatWorkspace(state, () => root, tabId, {
    canRecover, initialModelId: modelId, onModelChange, initialTune: tune, onTuneChange,
    initialTaskMode: taskMode, onTaskModeChange,
  });
  const unsubscribe = state.subscribeActiveChatId(onConversationChange);
  workspace.initChatEvents({ openingConversation: Boolean(chatId) });
  if (chatId) workspace.openConversation(chatId, undefined, { preserveModel: Boolean(modelId) });
  if (restoreDrafts) workspace.recoverWorkspaceDrafts();
  // SG-0369: a first-turn interruption in the new-chat view restores its
  // prompt + partial reply with a Continue button. Saved chats restore
  // inside openConversation above.
  if (!chatId) workspace.recoverInterruptedReply(null);
  return {
    regenerate: workspace.regenerate,
    getActiveChatId: state.getActiveChatId,
    getMessages: state.getMessages,
    getIsGenerating: state.getIsGenerating,
    getLastUserText: state.getLastUserText,
    toggleWebSearch: workspace.toggleWebSearch,
    focusComposer: () => root.querySelector('[data-chat-field="messageInput"]').focus(),
    focusModel: () => root.querySelector('[data-chat-field="chatWorkspaceModel"]').focus(),
    openModelPicker: () => root.querySelector('[data-chat-field="chatWorkspaceModel"]').click(),
    dispose() {
      unsubscribe();
      workspace.dispose();
    },
  };
}
