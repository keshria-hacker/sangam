/**
 * Mermaid diagram text view (SG-0086) — FIX31-C: split out of the
 * eager markdown.js. The parsers for every Mermaid diagram type are
 * ~44 KB raw and only run when a reply actually contains a diagram
 * (or in the lazy Diagrams screen), so they load on first diagram
 * instead of on every first paint. Behaviour is unchanged: the same
 * parsers produce the same text view; markdown.js inserts it as
 * soon as this module lands (the source disclosure and preview
 * button still render synchronously).
 */
import { escapeHtml } from './utils.js';

// Mermaid flowchart text view (SG-0086 Gap 3). Saved flow diagrams in
// artifact_preview.js expose nodes and labeled connections through a native
// "Read diagram" disclosure; Mermaid diagrams in rich replies had only the
// raw source, which forces a keyboard/screen-reader user to parse Mermaid
// syntax. This parses the flowchart subset only — the one Mermaid type with
// a node/edge structure analogous to the saved flow diagrams — and renders
// the same Nodes + Connections wording as renderDiagramText, so the two
// surfaces stay in parity. Anything else (sequence, class, state, ER,
// gantt, pie, journey, mindmap, git graph, quadrant, timeline, sankey, or
// an unparseable flowchart) returns null and the caller keeps the existing
// "Diagram source" disclosure: no invented nodes, no empty list.
const MERMAID_NODE_SHAPES = [
  // Longest wrappers first: ([...]) stadium, ((...)) circle, [[...]]
  // subroutine and [(...)] cylinder must win over [...] box / (...) round.
  { re: /^\(\[(.*)\]\)$/, shape: 'round' },
  { re: /^\(\((.*)\)\)$/, shape: 'round' },
  { re: /^\[\[(.*)\]\]$/, shape: 'box' },
  { re: /^\[\((.*)\)\]$/, shape: 'box' },
  { re: /^\[(.*)\]$/, shape: 'box' },
  { re: /^\{\{(.*)\}\}$/, shape: 'diamond' },
  { re: /^\{(.*)\}$/, shape: 'diamond' },
  { re: /^\((.*)\)$/, shape: 'round' },
  { re: /^\[\/(.*)\/\]$/, shape: 'box' },
  { re: /^\[\\(.*)\\\]$/, shape: 'box' },
  { re: /^\[\/(.*)\\\]$/, shape: 'box' },
  { re: /^\[\\(.*)\/\]$/, shape: 'box' },
];

function parseMermaidNode(part) {
  const match = /^([A-Za-z0-9_]+)(.*)$/s.exec(part.trim());
  if (!match) return null;
  const [, id, rest] = match;
  const shapeText = rest.trim();
  if (!shapeText) return { id, label: id, shape: null };
  for (const { re, shape } of MERMAID_NODE_SHAPES) {
    const shapeMatch = re.exec(shapeText);
    if (!shapeMatch) continue;
    let label = shapeMatch[1].trim();
    if (label.length >= 2 && label.startsWith('"') && label.endsWith('"')) {
      label = label.slice(1, -1);
    }
    return { id, label: label || id, shape };
  }
  return null;
}

// Edge operators, longest labeled forms first: "-- label -->",
// "-. label .->", "== label ==>", then the bare operators, with an
// optional "|label|" suffix on any of them. A label never contains ">",
// "[" or the operator's own dashes/dots/equals, so a bare "-->" between
// two nodes can never be swallowed as a label spanning the middle node.
// A line containing "&" joins is skipped whole: splitting it would
// invent the wrong connections.
const MERMAID_EDGE_RE = /(--\s*[^\s\-\[\]>][^-\n\[\]>]*?\s*-->|-\.\s*[^\s.\[\]>][^.\n\[\]>]*?\s*\.->|==\s*[^\s=\[\]>][^=\n\[\]>]*?\s*==>|-->|---|-\.->|==>)(?:\|([^|\n]*)\|)?/g;

function mermaidEdgeLabel(operator, pipeLabel) {
  if (pipeLabel !== undefined && pipeLabel.trim()) return pipeLabel.trim();
  const labeled = /^(?:--|-\.|==)\s*(.*?)\s*(?:-->|\.->|==>)$/.exec(operator);
  return labeled && labeled[1] ? labeled[1].trim() : '';
}

function parseMermaidFlowchart(source) {
  const lines = String(source || '')
    .split('\n')
    .flatMap((line) => line.split(';'))
    .map((line) => line.split('%%')[0].trim())
    .filter(Boolean);
  if (!lines.length || !/^(graph|flowchart)\b/.test(lines[0])) return null;
  const nodes = new Map(); // id -> {label, shape}
  const edges = []; // {from, to, label}
  const remember = ({ id, label, shape }) => {
    if (nodes.has(id)) {
      const previous = nodes.get(id);
      // A bare re-reference (label === id, no shape) keeps the earlier
      // definition: it must not clobber a decision shape or a real label.
      nodes.set(id, {
        label: label === id ? previous.label : label,
        shape: shape ?? previous.shape,
      });
    } else {
      nodes.set(id, { label, shape: shape ?? 'box' });
    }
  };
  const SKIP_LINE = /^(direction\s+(TD|TB|BT|RL|LR)|subgraph\b|end$|classDef\b|class\b|style\b|linkStyle\b|click\b|accTitle\b|accDescr\b)/;
  for (const line of lines.slice(1)) {
    if (SKIP_LINE.test(line) || line.includes('&')) continue;
    const parts = [];
    const operators = [];
    let lastIndex = 0;
    let match;
    MERMAID_EDGE_RE.lastIndex = 0;
    while ((match = MERMAID_EDGE_RE.exec(line)) !== null) {
      parts.push(line.slice(lastIndex, match.index));
      operators.push(mermaidEdgeLabel(match[1], match[2]));
      lastIndex = match.index + match[0].length;
    }
    parts.push(line.slice(lastIndex));
    const parsed = parts.map((part) => parseMermaidNode(part));
    if (parsed.some((node) => node === null)) continue;
    if (parsed.length === 1) {
      remember(parsed[0]);
    } else {
      for (const node of parsed) remember(node);
      for (let i = 0; i + 1 < parsed.length; i++) {
        edges.push({ from: parsed[i].id, to: parsed[i + 1].id, label: operators[i] || '' });
      }
    }
    if (nodes.size > 500 || edges.length > 800) return null;
  }
  if (!nodes.size) return null;
  return { nodes, edges };
}

// Shared helpers for the non-flowchart Mermaid text views (SG-0086).
// Every parser below follows the flowchart precedent: it restates the
// source, caps at 500 items / 800 links, skips unparseable lines whole,
// invents nothing, and returns null when nothing parseable remains.
// Entries (participants, classes, states, entities, slices, tasks, ...)
// count as items; relationships, transitions, messages and flows count
// as links. A parser that only has entries applies the 500 cap to them.
const MERMAID_TEXT_ITEM_CAP = 500;
const MERMAID_TEXT_LINK_CAP = 800;

function mermaidSourceLines(source) {
  return String(source || '')
    .split('\n')
    .map((line) => line.split('%%')[0].trim())
    .filter(Boolean);
}

// Mindmap depth lives in leading whitespace, so its parser needs lines
// with indentation preserved (comments still stripped).
function mermaidRawLines(source) {
  return String(source || '')
    .split('\n')
    .map((line) => line.split('%%')[0])
    .filter((line) => line.trim());
}

function mermaidUnquote(text) {
  const trimmed = String(text || '').trim();
  if (trimmed.length >= 2 && trimmed.startsWith('"') && trimmed.endsWith('"')) {
    return trimmed.slice(1, -1);
  }
  return trimmed;
}

function mermaidOverCap(items, links) {
  return items > MERMAID_TEXT_ITEM_CAP || links > MERMAID_TEXT_LINK_CAP;
}

// SG-0086: the author's own accessible description, surfaced verbatim in
// the text view. Mermaid accepts `accDescr: <text>` and the multi-line
// `accDescr { ... }` block; Mermaid itself renders it as the SVG <desc>,
// but every text-view parser skips the line, so the keyboard view drops
// it. First non-empty description wins; an empty one renders nothing.
// Lines are the parsers' comment-stripped, trimmed lines, so a blank
// line inside a block is dropped and indentation is not preserved.
function mermaidAccDescr(source) {
  const lines = mermaidSourceLines(source);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const single = /^accDescr\s*:\s*(.+)$/.exec(line);
    if (single) return single[1].trim();
    const open = /^accDescr\s*\{(.*)$/.exec(line);
    if (!open) continue;
    const parts = [];
    let rest = open[1];
    for (;;) {
      const close = /^(.*?)\}\s*$/.exec(rest);
      if (close) {
        if (close[1].trim()) parts.push(close[1].trim());
        break;
      }
      if (rest.trim()) parts.push(rest.trim());
      i++;
      if (i >= lines.length) break;
      rest = lines[i];
    }
    const text = parts.join('\n');
    if (text) return text;
  }
  return '';
}

// Same outer shell as the flowchart view: a native "Read diagram"
// disclosure; sections are <p> headings over <ul> (or <ol> when the
// order is the content, as in a git history). Sections with no items
// are omitted, so no empty list ever renders.
function mermaidTextView(title, sections, description) {
  const body = sections
    .filter(({ items }) => items && items.length)
    .map(({ heading, items, ordered }) => {
      const tag = ordered ? 'ol' : 'ul';
      return `<p>${escapeHtml(heading)}</p><${tag}>${items.join('')}</${tag}>`;
    })
    .join('');
  if (!body) return '';
  return `<details class="create-diagram-text mermaid-diagram-text"><summary>Read diagram</summary>\n`
    + `${description ? `<p class="mermaid-diagram-descr">Description: ${escapeHtml(description)}</p>` : ''}${title ? `<p>${escapeHtml(title)}</p>` : ''}${body}</details>`;
}

// `Label (id)` in lists, the id alone in links when the label is long —
// the flowchart rule, shared by the parsers that name endpoints.
function mermaidEndpointName(known, id, label) {
  const text = label ?? known.get(id) ?? id;
  if (text === id) return escapeHtml(id);
  return escapeHtml(text.length <= 80 ? `${text} (${id})` : id);
}

// sequenceDiagram: participants + messages in source order. Dotted
// arrows (-->>/--x) are Mermaid's return-message form, named ", reply";
// activate/deactivate/autonumber are lifeline presentation and are
// skipped — the messages already convey the conversation.
function parseMermaidSequence(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'sequenceDiagram') return null;
  const participants = new Map(); // id -> label
  const messages = []; // <li> strings, in source order
  const remember = (id, label) => {
    if (!participants.has(id)) participants.set(id, label || id);
    else if (label && label !== id) participants.set(id, label);
  };
  const BLOCK_LABEL = {
    loop: 'Loop', alt: 'Alt', opt: 'Option', par: 'Parallel',
    critical: 'Critical', break: 'Break', else: 'Else', and: 'And', box: 'Group',
  };
  for (const line of lines.slice(1)) {
    if (/^(direction|accTitle|accDescr|autonumber|activate|deactivate|end$|rect\b)/.test(line)) continue;
    const participant = /^(actor|participant)\s+([A-Za-z0-9_]+)(?:\s+as\s+(.+))?$/.exec(line);
    if (participant) {
      remember(participant[2], mermaidUnquote(participant[3] || participant[2]));
      continue;
    }
    const note = /^Note\s+(left of|right of|over)\s+([^:]+):\s*(.+)$/.exec(line);
    if (note) {
      const actors = note[2].split(',').map((actor) => actor.trim()).filter(Boolean).join(', ');
      messages.push(`<li>Note (${escapeHtml(actors)}): ${escapeHtml(note[3].trim())}</li>`);
      continue;
    }
    const block = /^(loop|alt|opt|par|critical|break|else|and|box)\b\s*(.*)$/.exec(line);
    if (block) {
      messages.push(`<li>${BLOCK_LABEL[block[1]]}${block[2] ? `: ${escapeHtml(block[2].trim())}` : ''}</li>`);
      continue;
    }
    const message = /^([A-Za-z0-9_]+)\s*(-->>|->>|-->|->|--x|-x)([+-]?)\s*([A-Za-z0-9_]+)\s*:\s*(.*)$/.exec(line);
    if (message) {
      const [, from, arrow, , to, text] = message;
      remember(from);
      remember(to);
      const reply = arrow === '-->>' || arrow === '--x' ? ', reply' : '';
      messages.push(`<li>From ${mermaidEndpointName(participants, from)} to ${mermaidEndpointName(participants, to)}: ${escapeHtml(text.trim())}${reply}</li>`);
      continue;
    }
    // Anything else (including malformed lines) is skipped whole.
  }
  if (mermaidOverCap(participants.size, messages.length)) return null;
  const participantItems = Array.from(participants, ([id, label]) =>
    `<li>${escapeHtml(label === id ? id : `${label} (${id})`)}</li>`);
  return {
    title: '',
    sections: [
      { heading: 'Participants', items: participantItems },
      { heading: 'Messages', items: messages },
    ],
  };
}

// classDiagram: classes with members + relationships. The eight
// documented operators (and their reversed forms) map to kind words;
// a relationship line with any other operator is skipped whole.
const MERMAID_CLASS_KINDS = {
  '<|--': 'inheritance', '--|>': 'inheritance',
  '*--': 'composition', '--*': 'composition',
  'o--': 'aggregation', '--o': 'aggregation',
  '-->': 'association', '<--': 'association',
  '..>': 'dependency', '<..': 'dependency',
  '..|>': 'realization', '<|..': 'realization',
  '--': 'link', '..': 'dashed link',
};
const MERMAID_CLASS_REL_RE = /^([A-Za-z0-9_~.]+)\s*(?:"([^"]*)"\s*)?(\<\|--|--\|>|\*--|--\*|o--|--o|-->|<--|\<\|..|\.\.\|>|\<\.\.|\.\.>|--|..)\s*(?:"([^"]*)"\s*)?([A-Za-z0-9_~.]+)(?:\s*:\s*(.*))?$/;

function parseMermaidClass(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'classDiagram') return null;
  const classes = new Map(); // name -> members[]
  const relationships = [];
  let currentClass = null;
  const remember = (name) => {
    if (!classes.has(name)) classes.set(name, []);
  };
  for (const line of lines.slice(1)) {
    if (/^(direction|accTitle|accDescr|cssClass|link|click)\b/.test(line)) continue;
    if (line === '}' || line === 'end') { currentClass = null; continue; }
    if (line.startsWith('namespace ')) continue;
    const blockOpen = /^class\s+([A-Za-z0-9_~.]+)\s*\{(.*)$/.exec(line);
    if (blockOpen) {
      remember(blockOpen[1]);
      const rest = blockOpen[2].trim();
      if (rest.includes('}')) {
        // Single-line block: members between the braces, ';'-separated.
        for (const member of rest.slice(0, rest.indexOf('}')).split(';')) {
          const text = member.trim();
          if (text) classes.get(blockOpen[1]).push(text);
        }
        currentClass = null;
      } else {
        currentClass = blockOpen[1];
        if (rest) classes.get(blockOpen[1]).push(rest);
      }
      continue;
    }
    if (currentClass) {
      classes.get(currentClass).push(line);
      continue;
    }
    const relation = MERMAID_CLASS_REL_RE.exec(line);
    if (relation) {
      const [, from, leftCard, operator, rightCard, to, label] = relation;
      remember(from);
      remember(to);
      const kind = MERMAID_CLASS_KINDS[operator];
      const cards = [leftCard, rightCard].filter(Boolean);
      relationships.push(`<li>From ${escapeHtml(from)} to ${escapeHtml(to)}, ${kind}`
        + `${label ? `, ${escapeHtml(mermaidUnquote(label))}` : ''}`
        + `${cards.length ? `, ${cards.map(escapeHtml).join(' to ')}` : ''}</li>`);
      continue;
    }
    const bare = /^class\s+([A-Za-z0-9_~.]+)$/.exec(line);
    if (bare) { remember(bare[1]); continue; }
    const member = /^([A-Za-z0-9_~.]+)\s*:\s*(.+)$/.exec(line);
    if (member) {
      remember(member[1]);
      classes.get(member[1]).push(member[2].trim());
      continue;
    }
    // Anything else (including css-class applications such as
    // `class Order myStyle`) is skipped whole.
  }
  if (mermaidOverCap(classes.size, relationships.length)) return null;
  const classItems = Array.from(classes, ([name, members]) =>
    members.length
      ? `<li>${escapeHtml(name)}<ul>${members.map((member) => `<li>${escapeHtml(member)}</li>`).join('')}</ul></li>`
      : `<li>${escapeHtml(name)}</li>`);
  return {
    title: '',
    sections: [
      { heading: 'Classes', items: classItems },
      { heading: 'Relationships', items: relationships },
    ],
  };
}

// stateDiagram / stateDiagram-v2: states + transitions. [*] is Start as
// a source and End as a target. Composite `state X {` blocks flatten —
// inner transitions still list. A `state X : description` line labels a
// state that has no label yet. Multi-line notes are skipped whole.
function parseMermaidState(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || !/^stateDiagram(-v2)?\b/.test(lines[0])) return null;
  const states = new Map(); // id -> {label, marker}
  const transitions = [];
  const notes = [];
  let inNote = false;
  const remember = (id, label, marker) => {
    if (states.has(id)) {
      const previous = states.get(id);
      states.set(id, {
        label: label && label !== id ? label : previous.label,
        marker: marker ?? previous.marker,
      });
    } else {
      states.set(id, { label: label || id, marker: marker ?? null });
    }
  };
  const endpoint = (id) => {
    if (id === '[*]') return null; // handled by the caller (Start/End)
    return mermaidEndpointName(new Map(Array.from(states, ([key, { label }]) => [key, label])), id);
  };
  for (const line of lines.slice(1)) {
    if (inNote) {
      if (line === 'end note') inNote = false;
      continue;
    }
    if (/^(direction|accTitle|accDescr)\b/.test(line) || line === '}' || line === 'end note') continue;
    const noteStart = /^note\s+(right|left)\s+of\s+(\S+)$/.exec(line);
    if (noteStart) { inNote = true; continue; }
    const note = /^note\s+(right|left)\s+of\s+(\S+)\s*:\s*(.+)$/.exec(line);
    if (note) {
      notes.push(`<li>Note (${escapeHtml(note[2])}): ${escapeHtml(note[3].trim())}</li>`);
      continue;
    }
    const definition = /^state\s+(?:"([^"]+)"\s+as\s+)?([A-Za-z0-9_]+)\s*(<<\s*(fork|join|choice)\s*>>)?\s*\{?$/.exec(line);
    if (definition) {
      remember(definition[2], definition[1] || definition[2], definition[4] || null);
      continue;
    }
    const description = /^state\s+([A-Za-z0-9_]+)\s*:\s*(.+)$/.exec(line);
    if (description) {
      if (!states.has(description[1])) remember(description[1], description[2].trim());
      else if (states.get(description[1]).label === description[1]) {
        states.get(description[1]).label = description[2].trim();
      }
      continue;
    }
    const transition = /^(\[\*\]|[A-Za-z0-9_]+)\s*-->\s*(\[\*\]|[A-Za-z0-9_]+)(?:\s*:\s*(.*))?$/.exec(line);
    if (transition) {
      const [, from, to, label] = transition;
      if (from !== '[*]') remember(from);
      if (to !== '[*]') remember(to);
      const fromText = from === '[*]' ? 'Start' : endpoint(from);
      const toText = to === '[*]' ? 'End' : endpoint(to);
      transitions.push(`<li>From ${fromText} to ${toText}${label ? `, ${escapeHtml(label.trim())}` : ''}</li>`);
      continue;
    }
    // Anything else is skipped whole.
  }
  if (mermaidOverCap(states.size, transitions.length)) return null;
  const stateItems = Array.from(states, ([id, { label, marker }]) =>
    `<li>${escapeHtml(label === id ? id : `${label} (${id})`)}${marker ? `, ${marker}` : ''}</li>`);
  return {
    title: '',
    sections: [
      { heading: 'States', items: stateItems },
      { heading: 'Transitions', items: transitions },
      { heading: 'Notes', items: notes },
    ],
  };
}

// erDiagram: entities with attributes + relationships. Cardinality is
// crow's-foot tokens rendered in words (an unrecognised token is shown
// verbatim, never re-mapped); the `--`/`..` middle names whether the
// relationship is identifying. Word-form cardinalities
// (`only one to zero or more ORDER`) are accepted too.
const MERMAID_ER_CARDINALITY = {
  '||': 'exactly one', '|o': 'zero or one', 'o|': 'zero or one',
  '}o': 'zero or more', 'o{': 'zero or more',
  '}|': 'one or more', '|{': 'one or more',
  'only one': 'exactly one', '1': 'exactly one',
  'zero or one': 'zero or one', 'one or zero': 'zero or one',
  'zero or more': 'zero or more', 'zero or many': 'zero or more', '0+': 'zero or more',
  'one or more': 'one or more', 'one or many': 'one or more', '1+': 'one or more',
};
const MERMAID_ER_WORD = 'only one|zero or one|zero or more|one or more|1|0\\+|1\\+';
const MERMAID_ER_REL_RE = new RegExp(
  `^([A-Za-z0-9_-]+)\\s+(?:([|o}{]{2})(--|..)([|o}{]{2})|(${MERMAID_ER_WORD})\\s+(to|optionally to)\\s+(${MERMAID_ER_WORD}))\\s+([A-Za-z0-9_-]+)\\s*:\\s*(.*)$`,
);

function parseMermaidEr(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'erDiagram') return null;
  const entities = new Map(); // name -> attributes[]
  const relationships = [];
  let currentEntity = null;
  const remember = (name) => {
    if (!entities.has(name)) entities.set(name, []);
  };
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    if (line === '}') { currentEntity = null; continue; }
    if (currentEntity) {
      if (line.endsWith('}')) {
        const attribute = line.slice(0, -1).trim();
        if (attribute) entities.get(currentEntity).push(attribute);
        currentEntity = null;
      } else {
        entities.get(currentEntity).push(line);
      }
      continue;
    }
    const blockOpen = /^([A-Za-z0-9_-]+)\s*\{(.*)$/.exec(line);
    if (blockOpen) {
      remember(blockOpen[1]);
      const rest = blockOpen[2].trim();
      if (rest.includes('}')) {
        const attribute = rest.slice(0, rest.indexOf('}')).trim();
        if (attribute) entities.get(blockOpen[1]).push(attribute);
      } else {
        currentEntity = blockOpen[1];
        if (rest) entities.get(blockOpen[1]).push(rest);
      }
      continue;
    }
    const relation = MERMAID_ER_REL_RE.exec(line);
    if (relation) {
      const [, from, leftTok, middle, rightTok, leftWord, wordMiddle, rightWord, to, label] = relation;
      remember(from);
      remember(to);
      const left = MERMAID_ER_CARDINALITY[leftTok || leftWord] || (leftTok || leftWord);
      const right = MERMAID_ER_CARDINALITY[rightTok || rightWord] || (rightTok || rightWord);
      const identifying = (middle || wordMiddle) === '--' || (middle || wordMiddle) === 'to'
        ? 'identifying' : 'non-identifying';
      relationships.push(`<li>From ${escapeHtml(from)} to ${escapeHtml(to)}`
        + `${label ? `, ${escapeHtml(mermaidUnquote(label))}` : ''}`
        + ` (${escapeHtml(left)} to ${escapeHtml(right)}, ${identifying})</li>`);
      continue;
    }
    // A bare entity name with no block and no relationship is an entity
    // with no attributes; anything else is skipped whole.
    if (/^[A-Za-z0-9_-]+$/.test(line)) remember(line);
  }
  if (mermaidOverCap(entities.size, relationships.length)) return null;
  const entityItems = Array.from(entities, ([name, attributes]) =>
    attributes.length
      ? `<li>${escapeHtml(name)}<ul>${attributes.map((attr) => `<li>${escapeHtml(attr)}</li>`).join('')}</ul></li>`
      : `<li>${escapeHtml(name)}</li>`);
  return {
    title: '',
    sections: [
      { heading: 'Entities', items: entityItems },
      { heading: 'Relationships', items: relationships },
    ],
  };
}

// Gantt / journey / timeline share the shape: an optional title, named
// sections, and colon-separated entries. Entry specs are verbatim.
function parseMermaidTitledSections(source, header, entryRe, renderEntry) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== header) return null;
  let title = '';
  const sections = [];
  let current = null;
  const ensureSection = (name) => {
    if (!current || current.name !== name) {
      current = { name, items: [] };
      sections.push(current);
    }
    return current;
  };
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    const titleMatch = /^title\s+(.+)$/.exec(line);
    if (titleMatch) { title = titleMatch[1].trim(); continue; }
    const section = /^section\s+(.+)$/.exec(line);
    if (section) { ensureSection(section[1].trim()); continue; }
    const entry = entryRe.exec(line);
    if (entry) {
      ensureSection(current ? current.name : null);
      const rendered = renderEntry(entry);
      current.items.push(...(Array.isArray(rendered) ? rendered : [rendered]));
      continue;
    }
    // Config lines (dateFormat, axisFormat, includes, excludes,
    // todayMarker, click) and anything else are skipped whole.
  }
  const total = sections.reduce((sum, section) => sum + section.items.length, 0);
  if (mermaidOverCap(total, 0)) return null;
  return {
    title,
    sections: sections.map(({ name, items }) => ({
      heading: name || 'Tasks',
      items,
    })),
  };
}

function parseMermaidGantt(source) {
  const parsed = parseMermaidTitledSections(
    source,
    'gantt',
    /^([^:]+?)\s*:\s*(.+)$/,
    ([, name, spec]) => `<li>${escapeHtml(name.trim())} : ${escapeHtml(spec.trim())}</li>`,
  );
  if (!parsed || !parsed.sections.some(({ items }) => items.length)) return null;
  return parsed;
}

function parseMermaidJourney(source) {
  const parsed = parseMermaidTitledSections(
    source,
    'journey',
    /^(.+?)\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*:\s*(.+)$/,
    ([, name, score, actors]) =>
      `<li>${escapeHtml(name.trim())}: ${escapeHtml(score)}, ${escapeHtml(actors.trim())}</li>`,
  );
  if (!parsed || !parsed.sections.some(({ items }) => items.length)) return null;
  return parsed;
}

function parseMermaidTimeline(source) {
  const parsed = parseMermaidTitledSections(
    source,
    'timeline',
    /^(.+?)\s*:\s*(.+)$/,
    ([, period, rest]) => rest.split(':').map((event) => event.trim()).filter(Boolean)
      .map((event) => `<li>${escapeHtml(period.trim())}: ${escapeHtml(event)}</li>`),
  );
  if (!parsed) return null;
  // Timeline entries expand to one item per event, so flatten the
  // per-section items into a single chronological list.
  const items = parsed.sections.flatMap(({ items: sectionItems }) => sectionItems);
  if (!items.length || mermaidOverCap(items.length, 0)) return null;
  return {
    title: parsed.title,
    sections: [{ heading: 'Events', items }],
  };
}

// pie: slices with value and the share computed from the source's own
// values (the same information the SVG encodes as slice size).
function parseMermaidPie(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || !/^pie\b/.test(lines[0])) return null;
  let title = lines[0].replace(/^pie\b/, '').replace(/\bshowData\b/, '').trim();
  if (/^title\s+/i.test(title)) title = title.replace(/^title\s+/i, '').trim();
  const slices = [];
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr|showData)\b/.test(line)) continue;
    const slice = /^"([^"]+)"\s*:\s*([0-9]+(?:\.[0-9]+)?)$/.exec(line)
      || /^([^:"]+?)\s*:\s*([0-9]+(?:\.[0-9]+)?)$/.exec(line);
    if (!slice) continue;
    slices.push({ label: slice[1].trim(), value: slice[2] });
  }
  if (!slices.length || mermaidOverCap(slices.length, 0)) return null;
  const total = slices.reduce((sum, { value }) => sum + parseFloat(value), 0);
  const fmt = (n) => (Number.isInteger(n) ? String(n) : n.toFixed(1));
  const items = slices.map(({ label, value }) =>
    `<li>${escapeHtml(label)}: ${escapeHtml(value)} (${((parseFloat(value) / total) * 100).toFixed(1)}%)</li>`);
  return {
    title,
    sections: [{ heading: `Slices (total ${fmt(total)})`, items }],
  };
}

// gitGraph: an ordered history — order is the content, so the view is
// an <ol>. The current branch is tracked through the log.
function parseMermaidGitArgs(text) {
  const attrs = {};
  const re = /(\w+):\s*"([^"]*)"|(\w+):\s*([A-Za-z0-9_.-]+)/g;
  let match;
  while ((match = re.exec(text || '')) !== null) {
    attrs[match[1] || match[3]] = match[2] ?? match[4];
  }
  return attrs;
}

function mermaidGitAttrsText(attrs) {
  const parts = [];
  if (attrs.id) parts.push(`id ${attrs.id}`);
  if (attrs.tag) parts.push(`tag ${attrs.tag}`);
  if (attrs.type && attrs.type !== 'NORMAL') parts.push(`type ${attrs.type}`);
  return parts.length ? ` (${parts.map(escapeHtml).join(', ')})` : '';
}

function parseMermaidGit(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'gitGraph') return null;
  let branch = 'main';
  const ops = [];
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    const commit = /^commit\b\s*(.*)$/.exec(line);
    if (commit) {
      ops.push(`<li>Commit on ${escapeHtml(branch)}${mermaidGitAttrsText(parseMermaidGitArgs(commit[1]))}</li>`);
      continue;
    }
    const branchLine = /^branch\s+(.+?)\s*$/.exec(line);
    if (branchLine) {
      branch = branchLine[1].trim();
      ops.push(`<li>Branch ${escapeHtml(branch)}</li>`);
      continue;
    }
    const checkout = /^checkout\s+(.+?)\s*$/.exec(line);
    if (checkout) {
      branch = checkout[1].trim();
      ops.push(`<li>Checkout ${escapeHtml(branch)}</li>`);
      continue;
    }
    const merge = /^merge\s+([^\s]+)\s*(.*)$/.exec(line);
    if (merge) {
      ops.push(`<li>Merge ${escapeHtml(merge[1])} into ${escapeHtml(branch)}${mermaidGitAttrsText(parseMermaidGitArgs(merge[2]))}</li>`);
      continue;
    }
    const cherryPick = /^cherry-pick\s+id:\s*"?([^"\s]+)"?\s*$/.exec(line);
    if (cherryPick) {
      ops.push(`<li>Cherry-pick ${escapeHtml(cherryPick[1])} onto ${escapeHtml(branch)}</li>`);
      continue;
    }
    // Anything else is skipped whole.
  }
  if (!ops.length || mermaidOverCap(ops.length, 0)) return null;
  return { title: '', sections: [{ heading: 'History', items: ops, ordered: true }] };
}

// mindmap: a nested list by indentation (stack-based depth, so any
// consistent indent width works). Shape wrappers reduce to the label;
// an id is split off only when a shape follows it — otherwise the whole
// line is the label. ::icon(...) tokens are decorative and stripped.
const MERMAID_MINDMAP_SHAPES = [
  /^\(\((.*)\)\)$/, // circle
  /^\)\)(.*)\(\($/, // cloud
  /^\{\{(.*)\}\}$/, // hexagon
  /^\[(.*)\]$/, // square
  /^\((.*)\)$/, // rounded
  /^\)(.*)\($/, // bang
];

function parseMindmapNode(text) {
  const cleaned = text.replace(/::icon\([^)]*\)/g, '').trim();
  if (!cleaned) return null;
  for (const re of MERMAID_MINDMAP_SHAPES) {
    const match = re.exec(cleaned);
    if (match) return match[1].trim() || null;
  }
  // An id is split off only when a shape follows it — `root((Topic))`
  // has no space between the id and the shape, while a bare label such
  // as `Idea one` keeps its first word.
  const withId = /^([A-Za-z0-9_]+)\s*(.+)$/.exec(cleaned);
  if (withId) {
    for (const re of MERMAID_MINDMAP_SHAPES) {
      const match = re.exec(withId[2]);
      if (match) return match[1].trim() || null;
    }
  }
  return cleaned;
}

function parseMermaidMindmap(source) {
  const lines = mermaidRawLines(source);
  if (!lines.length || lines[0].trim() !== 'mindmap') return null;
  const roots = [];
  const stack = []; // {indent, node}
  let count = 0;
  for (const raw of lines.slice(1)) {
    const indent = /^(\s*)/.exec(raw)[1].length;
    const label = parseMindmapNode(raw);
    if (!label) continue;
    const node = { label, children: [] };
    count += 1;
    while (stack.length && stack[stack.length - 1].indent >= indent) stack.pop();
    if (stack.length) stack[stack.length - 1].node.children.push(node);
    else roots.push(node);
    stack.push({ indent, node });
  }
  if (!roots.length || mermaidOverCap(count, 0)) return null;
  const render = (nodes) =>
    nodes.map(({ label, children }) =>
      `<li>${escapeHtml(label)}${children.length ? `<ul>${render(children)}</ul>` : ''}</li>`).join('');
  return { title: '', sections: [{ heading: 'Topics', items: [render(roots)] }] };
}

// quadrantChart: axes + quadrant labels + points with coordinates
// verbatim. Points are never assigned to quadrants — that
// classification is not stated in the source.
function parseMermaidQuadrant(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'quadrantChart') return null;
  let title = '';
  const axes = [];
  const quadrants = [];
  const points = [];
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    const titleMatch = /^title\s+(.+)$/.exec(line);
    if (titleMatch) { title = titleMatch[1].trim(); continue; }
    const axis = /^([xy])-axis\s+(.+)$/.exec(line);
    if (axis) {
      axes.push(`<li>${axis[1].toUpperCase()} axis: ${escapeHtml(axis[2].trim())}</li>`);
      continue;
    }
    const quadrant = /^quadrant-([1-4])\s+(.+)$/.exec(line);
    if (quadrant) {
      quadrants.push(`<li>Quadrant ${quadrant[1]}: ${escapeHtml(quadrant[2].trim())}</li>`);
      continue;
    }
    const point = /^"([^"]+)"\s*:\s*\[([^\]]+)\]$/.exec(line)
      || /^([^:]+?)\s*:\s*\[([^\]]+)\]$/.exec(line);
    if (point) {
      points.push(`<li>${escapeHtml(point[1].trim())} (${escapeHtml(point[2].trim())})</li>`);
      continue;
    }
    // Anything else is skipped whole.
  }
  if (mermaidOverCap(points.length, 0)) return null;
  return {
    title,
    sections: [
      { heading: 'Axes', items: axes },
      { heading: 'Quadrants', items: quadrants },
      { heading: 'Points', items: points },
    ],
  };
}

// sankey-beta: flows as quote-aware comma triples.
function splitMermaidCsv(line) {
  const fields = [];
  let current = '';
  let inQuotes = false;
  for (const ch of line) {
    if (ch === '"') { inQuotes = !inQuotes; current += ch; }
    else if (ch === ',' && !inQuotes) { fields.push(current.trim()); current = ''; }
    else current += ch;
  }
  fields.push(current.trim());
  return fields.map(mermaidUnquote);
}

function parseMermaidSankey(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'sankey-beta') return null;
  const flows = [];
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    const fields = splitMermaidCsv(line);
    if (fields.length !== 3 || !fields[0] || !fields[1]
      || !/^-?[0-9]+(?:\.[0-9]+)?$/.test(fields[2])) continue;
    flows.push(`<li>From ${escapeHtml(fields[0])} to ${escapeHtml(fields[1])}: ${escapeHtml(fields[2])}</li>`);
  }
  if (!flows.length || mermaidOverCap(0, flows.length)) return null;
  return { title: '', sections: [{ heading: 'Flows', items: flows }] };
}

// requirementDiagram: requirement blocks with their fields, element
// blocks, and - satisfies/traces/contains/verifies/refines -
// relationships. Fields are rendered in source order, verbatim.
const MERMAID_REQUIREMENT_TYPES = new Set([
  'requirement', 'functionalRequirement', 'performanceRequirement',
  'interfaceRequirement', 'physicalRequirement', 'designConstraint',
]);

function parseMermaidRequirement(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'requirementDiagram') return null;
  const requirements = [];
  const elements = [];
  const relationships = [];
  let current = null; // {kind, type, name, fields: []}
  const closeBlock = () => {
    if (!current) return;
    if (current.kind === 'requirement') requirements.push(current);
    else elements.push(current);
    current = null;
  };
  const addFields = (text) => {
    if (!current) return;
    for (const fragment of String(text).split(';')) {
      const field = /^([A-Za-z0-9_]+)\s*:\s*(.+)$/.exec(fragment.trim());
      if (field) current.fields.push([field[1], mermaidUnquote(field[2].trim())]);
    }
  };
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    const reqOpen = /^(requirement|functionalRequirement|performanceRequirement|interfaceRequirement|physicalRequirement|designConstraint)\s+([A-Za-z0-9_]+)\s*\{$/.exec(line);
    if (reqOpen) {
      closeBlock();
      current = { kind: 'requirement', type: reqOpen[1], name: reqOpen[2], fields: [] };
      continue;
    }
    const elOpen = /^element\s+([A-Za-z0-9_]+)\s*\{$/.exec(line);
    if (elOpen) {
      closeBlock();
      current = { kind: 'element', type: 'element', name: elOpen[1], fields: [] };
      continue;
    }
    if (current) {
      if (line === '}') { closeBlock(); continue; }
      if (line.endsWith('}')) {
        addFields(line.slice(0, -1));
        closeBlock();
        continue;
      }
      addFields(line);
      continue;
    }
    const relation = /^([A-Za-z0-9_]+)\s*-\s*(satisfies|traces|contains|verifies|refines)\s*->\s*([A-Za-z0-9_]+)$/.exec(line);
    if (relation) {
      relationships.push(`<li>From ${escapeHtml(relation[1])} to ${escapeHtml(relation[3])}, ${relation[2]}</li>`);
      continue;
    }
    // Anything else is skipped whole.
  }
  closeBlock();
  if (mermaidOverCap(requirements.length + elements.length, relationships.length)) return null;
  const fieldText = ({ fields }) => fields.map(([key, value]) => `, ${escapeHtml(key)}: ${escapeHtml(value)}`).join('');
  return {
    title: '',
    sections: [
      {
        heading: 'Requirements',
        items: requirements.map(({ type, name, fields }) =>
          `<li>${escapeHtml(name)} (${escapeHtml(type)})${fieldText({ fields })}</li>`),
      },
      {
        heading: 'Elements',
        items: elements.map(({ name, fields }) =>
          `<li>${escapeHtml(name)}${fieldText({ fields })}</li>`),
      },
      { heading: 'Relationships', items: relationships },
    ],
  };
}

// C4 diagrams (C4Context/C4Container/C4Component/C4Dynamic/
// C4Deployment): elements + relationships, split on commas outside
// quotes. Container/Component take (alias, label, technology,
// description); Person/System take (alias, label, description).
// Boundaries are section markers; their inner elements still list.
// UpdateRelStyle/UpdateLayoutConfig are layout, not content.
const MERMAID_C4_ELEMENTS = new Set([
  'Person', 'Person_Ext', 'System', 'System_Ext', 'SystemDb', 'SystemQueue',
  'Container', 'ContainerDb', 'ContainerQueue', 'Container_Ext',
  'Component', 'ComponentDb', 'ComponentQueue', 'Component_Ext',
]);
const MERMAID_C4_RELATIONS = new Set([
  'Rel', 'Rel_U', 'Rel_D', 'Rel_L', 'Rel_R', 'BiRel', 'Rel_Back', 'Rel_Neighbor',
]);

function splitMermaidArgs(text) {
  const args = [];
  let current = '';
  let inQuotes = false;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === '"' && text[i - 1] !== '\\') { inQuotes = !inQuotes; current += ch; }
    else if (ch === ',' && !inQuotes) { args.push(current.trim()); current = ''; }
    else current += ch;
  }
  args.push(current.trim());
  return args;
}

function parseMermaidC4(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || !/^C4(Context|Container|Component|Dynamic|Deployment)\b/.test(lines[0])) return null;
  const elements = new Map(); // alias -> {kind, label, tech, descr}
  const items = [];
  const relationships = [];
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr|UpdateRelStyle|UpdateLayoutConfig)\b/.test(line) || line === '}') continue;
    const call = /^([A-Za-z_]+)\s*\((.*)\)\s*\{?$/.exec(line);
    if (!call) continue;
    const [, keyword, argText] = call;
    const args = splitMermaidArgs(argText).map(mermaidUnquote);
    if (MERMAID_C4_ELEMENTS.has(keyword)) {
      const [alias, label, third, fourth] = args;
      if (!alias || !label) continue;
      const isContainer = keyword.startsWith('Container') || keyword.startsWith('Component');
      elements.set(alias, {
        kind: keyword,
        label,
        tech: isContainer ? (third || '') : '',
        descr: isContainer ? (fourth || '') : (third || ''),
      });
      const element = elements.get(alias);
      items.push(`<li>${escapeHtml(element.kind)}: ${escapeHtml(element.label)} (${escapeHtml(alias)})`
        + `${element.tech ? `, ${escapeHtml(element.tech)}` : ''}`
        + `${element.descr ? `, ${escapeHtml(element.descr)}` : ''}</li>`);
      continue;
    }
    if (keyword === 'Boundary' || keyword.endsWith('_Boundary') || keyword === 'Deployment_Node') {
      const label = args[1] || args[0];
      if (!label) continue;
      items.push(`<li>${keyword === 'Deployment_Node' ? 'Deployment node' : 'Boundary'}: ${escapeHtml(label)}</li>`);
      continue;
    }
    if (MERMAID_C4_RELATIONS.has(keyword)) {
      const [from, to, label, tech, descr] = args;
      if (!from || !to) continue;
      const fromText = mermaidEndpointName(new Map(Array.from(elements, ([alias, el]) => [alias, el.label])), from);
      const toText = mermaidEndpointName(new Map(Array.from(elements, ([alias, el]) => [alias, el.label])), to);
      relationships.push(`<li>From ${fromText} to ${toText}`
        + `${label ? `, ${escapeHtml(label)}` : ''}`
        + `${tech ? ` (${escapeHtml(tech)})` : ''}`
        + `${descr ? `, ${escapeHtml(descr)}` : ''}`
        + `${keyword === 'BiRel' ? ', both directions' : ''}</li>`);
      continue;
    }
    // Any other call is skipped whole.
  }
  if (mermaidOverCap(elements.size, relationships.length)) return null;
  return {
    title: '',
    sections: [
      { heading: 'Elements', items },
      { heading: 'Relationships', items: relationships },
    ],
  };
}

// xychart-beta: title + x-axis categories + y-axis + one line per
// series, each restated on its own. Series values and categories are
// never paired by position — that join lives across separate lines,
// and a mis-pair would silently mislabel data.
function parseMermaidXychart(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'xychart-beta') return null;
  let title = '';
  const categories = [];
  const yAxis = [];
  const series = [];
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    const titleMatch = /^title\s+(.+)$/.exec(line);
    if (titleMatch) { title = titleMatch[1].trim(); continue; }
    const xAxis = /^x-axis\s+(.+)$/.exec(line);
    if (xAxis) {
      const rest = xAxis[1].trim();
      if (rest.startsWith('[')) {
        const inner = rest.slice(1, rest.indexOf(']') === -1 ? undefined : rest.indexOf(']'));
        for (const category of splitMermaidCsv(inner)) {
          if (category) categories.push(`<li>${escapeHtml(category)}</li>`);
        }
      } else {
        const quoted = Array.from(rest.matchAll(/"([^"]*)"/g), ([, text]) => text);
        const parts = quoted.length ? quoted : rest.split(/\s+/);
        for (const category of parts) {
          if (category) categories.push(`<li>${escapeHtml(category)}</li>`);
        }
      }
      continue;
    }
    const yAxisMatch = /^y-axis\s+(.+)$/.exec(line);
    if (yAxisMatch) {
      yAxis.push(`<li>${escapeHtml(yAxisMatch[1].trim())}</li>`);
      continue;
    }
    const seriesMatch = /^(bar|line)\s+\[([^\]]*)\]$/.exec(line);
    if (seriesMatch) {
      const values = seriesMatch[2].split(',').map((value) => value.trim()).filter(Boolean);
      if (values.length) {
        series.push(`<li>${seriesMatch[1] === 'bar' ? 'Bar' : 'Line'}: ${values.map(escapeHtml).join(', ')}</li>`);
      }
      continue;
    }
    // Anything else is skipped whole.
  }
  const valueCount = categories.length + series.reduce((sum, item) => sum + (item.match(/,/g) || []).length + 1, 0);
  if (mermaidOverCap(valueCount, 0)) return null;
  return {
    title,
    sections: [
      { heading: 'X axis', items: categories },
      { heading: 'Y axis', items: yAxis },
      { heading: 'Series', items: series },
    ],
  };
}

// Structured text view for one Mermaid source, or '' when the source
// has no parseable text view. Same wording as the saved flow diagrams:
// full labels in the node list (decision nodes marked), the node id in
// a connection when its label is longer than 80 characters. Flowcharts
// go through parseMermaidFlowchart; the other types through the parsers
// above, dispatched on the first line. `info`, unknown types and the
// Mermaid 11.x types the pinned 10.6.1 build cannot render keep the
// "Diagram source" disclosure only — the fallback in enhanceDiagrams.
export function mermaidDiagramText(source) {
  const first = mermaidSourceLines(source)[0] || '';
  // SG-0086: the author's accessible description, surfaced verbatim in
  // the text view when one exists. It does not count toward the caps
  // (author metadata, not a parsed item or link), and sources with no
  // parsed view keep the fallback — their source disclosure already
  // shows the raw accDescr line.
  const description = mermaidAccDescr(source);
  if (/^(graph|flowchart)\b/.test(first)) {
    const parsed = parseMermaidFlowchart(source);
    if (!parsed) return '';
    const { nodes, edges } = parsed;
    const nodeName = (id, label) => escapeHtml(label === id ? id : `${label} (${id})`);
    const nodesList = Array.from(nodes, ([id, { label, shape }]) =>
      `<li>${nodeName(id, label)}${shape === 'diamond' ? ', decision' : ''}</li>`);
    const describeEndpoint = (id) => {
      const { label } = nodes.get(id);
      return nodeName(id, label.length <= 80 ? label : id);
    };
    const connections = edges.map(({ from, to, label }) =>
      `<li>From ${describeEndpoint(from)} to ${describeEndpoint(to)}${label ? `, ${escapeHtml(label)}` : ''}</li>`);
    return mermaidTextView('', [
      { heading: 'Nodes', items: nodesList },
      { heading: 'Connections', items: connections },
    ], description);
  }
  const keyword = first.split(/\s+/)[0];
  const parserFor = {
    sequenceDiagram: parseMermaidSequence,
    classDiagram: parseMermaidClass,
    stateDiagram: parseMermaidState,
    'stateDiagram-v2': parseMermaidState,
    erDiagram: parseMermaidEr,
    gantt: parseMermaidGantt,
    pie: parseMermaidPie,
    gitGraph: parseMermaidGit,
    journey: parseMermaidJourney,
    mindmap: parseMermaidMindmap,
    timeline: parseMermaidTimeline,
    quadrantChart: parseMermaidQuadrant,
    'sankey-beta': parseMermaidSankey,
    requirementDiagram: parseMermaidRequirement,
    C4Context: parseMermaidC4,
    C4Container: parseMermaidC4,
    C4Component: parseMermaidC4,
    C4Dynamic: parseMermaidC4,
    C4Deployment: parseMermaidC4,
    'xychart-beta': parseMermaidXychart,
  };
  const parser = parserFor[keyword];
  if (!parser) return '';
  const parsed = parser(source);
  if (!parsed) return '';
  return mermaidTextView(parsed.title || '', parsed.sections, description);
}
