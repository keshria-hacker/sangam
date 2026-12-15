/**
 * Spreadsheet core (P10-SHEET) — workbook model + safe formula engine.
 *
 * Mirrors backend/spreadsheet.py: same workbook JSON, same formula
 * grammar, same error codes. Formulas are tokenised and parsed by hand;
 * arbitrary code is never run. Pure functions only — the grid UI lives
 * in spreadsheet.js. A shared test keeps this and the Python engine in
 * agreement on common cases.
 */

export const SHEET_FORMATS = ['general', 'number', 'currency', 'percent', 'date'];
export const MAX_ROWS = 5000;
export const MAX_COLS = 200;
const MAX_RANGE_CELLS = 10000;
// P10-STRESS abuse caps, mirroring backend/spreadsheet.py.
const MAX_RESULT_CHARS = 100000;
function guard(value) {
  if (typeof value === 'number' && !Number.isFinite(value)) throw new CellError('#VALUE!');
  if (typeof value === 'string' && value.length > MAX_RESULT_CHARS) throw new CellError('#VALUE!');
  return value;
}
const REF_RE = /^(\$?)([A-Za-z]{1,3})(\$?)(\d{1,7})$/;
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const NUM_RE = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;
// P23-OFFICE, mirroring backend/spreadsheet.py: cell links (web/mail
// only) and notes survive import/export; a leading zero marks a code
// that stays text while aggregates still read it as a number.
const SAFE_LINK_RE = /^(https?:\/\/|mailto:)[^\s"<>]+$/i;
function cleanLink(raw) {
  const text = String(raw || '').trim();
  return text.length <= 2000 && SAFE_LINK_RE.test(text) ? text : null;
}
function cleanNote(raw) {
  const text = String(raw || '').trim();
  return text ? text.slice(0, 2000) : null;
}
function aggNumber(value) {
  if (typeof value === 'number') return value;
  if (typeof value === 'string' && NUM_RE.test(value.trim())) {
    const n = Number(value.trim());
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

export function colToLetters(col) {
  let out = '';
  while (col > 0) {
    const rem = (col - 1) % 26;
    out = String.fromCharCode(65 + rem) + out;
    col = Math.floor((col - 1) / 26);
  }
  return out;
}

export function lettersToCol(letters) {
  let n = 0;
  for (const ch of letters.toUpperCase()) n = n * 26 + (ch.charCodeAt(0) - 64);
  return n;
}

export function parseRef(ref) {
  const m = REF_RE.exec(String(ref).trim());
  if (!m) throw new Error(`Not a cell reference: ${ref}`);
  return { row: Number(m[4]), col: lettersToCol(m[2]) };
}

export function makeRef(row, col) {
  return `${colToLetters(col)}${row}`;
}

function emptySheet(name = 'Sheet1') {
  return { name, cells: {}, col_widths: {}, rows: 50, cols: 12,
    freeze_rows: 0, freeze_cols: 0, charts: [], filter: null,
    print_areas: [], print_area: null };
}

export const CHART_KINDS = ['bar', 'line', 'pie'];

export function cleanRange(text) {
  const [start, end] = String(text || '').trim().split(':');
  try {
    const a = parseRef(start);
    const b = end ? parseRef(end) : a;
    if (Math.min(a.row, b.row) < 1 || Math.max(a.row, b.row) > MAX_ROWS
      || Math.min(a.col, b.col) < 1 || Math.max(a.col, b.col) > MAX_COLS) return null;
    return `${makeRef(Math.min(a.row, b.row), Math.min(a.col, b.col))}:${
      makeRef(Math.max(a.row, b.row), Math.max(a.col, b.col))}`;
  } catch { return null; }
}

/** A choice-list source -> [sheet name or null, cleaned range].
 * Accepts D1:D3, Lists!$A$1:$A$3, 'My Lists'!A1:A3 and the
 * mangled My Lists!$A$1:My Lists!$A$3 older ODS exports made
 * (P28-OFFICE, mirrors backend _parse_list_source). */
function parseListSource(text) {
  let rest = String(text || '').trim();
  let sheet = null;
  const quoted = /^'((?:[^']|'')+)'!(.*)$/s.exec(rest);
  if (quoted) {
    sheet = quoted[1].replace(/''/g, "'");
    rest = quoted[2];
  } else if (rest.includes('!')) {
    const at = rest.indexOf('!');
    sheet = rest.slice(0, at).trim() || null;
    rest = rest.slice(at + 1);
  }
  const [start, end] = rest.split(':');
  const tail = end && end.includes('!')
    ? end.slice(end.lastIndexOf('!') + 1) : end;
  const cleaned = cleanRange(
    (start + (tail ? `:${tail}` : '')).replace(/\$/g, ''));
  return [sheet, cleaned];
}

function quoteSheetName(name) {
  return /^[A-Za-z][A-Za-z0-9_]*$/.test(name)
    && !REF_RE.test(name)
    ? name : `'${name.replace(/'/g, "''")}'`;
}

/** The stored spelling of a choice-list source, or null. */
function canonicalListSource(text) {
  const [sheet, cleaned] = parseListSource(text);
  if (!cleaned) return null;
  if (!sheet) return cleaned;
  const { r1, c1, r2, c2 } = rangeBounds(cleaned);
  return `${quoteSheetName(sheet)}!$${colToLetters(c1)}$${r1}`
    + `:$${colToLetters(c2)}$${r2}`;
}

function cleanCharts(raw) {
  if (!Array.isArray(raw)) return [];
  const seen = new Set();
  const charts = [];
  raw.slice(0, 12).forEach((item, i) => {
    if (!item || !CHART_KINDS.includes(item.kind)) return;
    const range = cleanRange(item.range);
    if (!range) return;
    let id = String(item.id || '').replace(/[^A-Za-z0-9_-]/g, '').slice(0, 40)
      || `chart${i + 1}`;
    while (seen.has(id)) id = `${id}x`;
    seen.add(id);
    const chart = { id, kind: item.kind,
      title: String(item.title || '').slice(0, 80), range };
    // Multi-series is opt-in (P12), bar/line only — pie stays single.
    // "cols" (P13) picks exactly which columns compare, neighbours
    // or not; labels stay the range's first column.
    if (item.kind !== 'pie') {
      const [start, end] = range.split(':');
      const labelCol = parseRef(start).col;
      const lastCol = parseRef(end).col;
      const picked = [];
      if (Array.isArray(item.cols)) {
        for (const col of item.cols) {
          if (Number.isInteger(col) && col > labelCol && col <= lastCol
            && !picked.includes(col)) picked.push(col);
        }
      }
      if (picked.length) chart.cols = picked.slice(0, 8);
      if (item.multi === true || picked.length > 1) chart.multi = true;
    }
    charts.push(chart);
  });
  return charts;
}

const cleanFreeze = (v) => (Number.isInteger(v)
  ? Math.max(0, Math.min(50, v)) : 0);

function cleanFilter(raw) {
  // A list of {col, text} conditions, every one must match (P13);
  // a P12 single dict reads as a one-item list. One per column,
  // last given wins.
  const items = Array.isArray(raw) ? raw : [raw];
  const byCol = new Map();
  for (const item of items) {
    if (!item || typeof item !== 'object') continue;
    const text = String(item.text || '').trim();
    if (!Number.isInteger(item.col) || item.col < 1 || item.col > MAX_COLS
      || !text) continue;
    byCol.delete(item.col);
    byCol.set(item.col, { col: item.col, text: text.slice(0, 80) });
  }
  const conditions = [...byCol.values()].slice(0, 8);
  return conditions.length ? conditions : null;
}

function cleanPrintAreas(raw) {
  const items = Array.isArray(raw) ? raw : [raw];
  const areas = [];
  for (const item of items) {
    const cleaned = cleanRange(item);
    if (cleaned && !areas.includes(cleaned)) areas.push(cleaned);
  }
  return areas.slice(0, 8);
}


// P24-OFFICE layout/rules, mirroring backend/spreadsheet.py: merged
// ranges, hidden rows/columns, data validation and conditional
// formatting survive import/export. Keys are absent when empty, so
// older workbooks serialise exactly as before.
const RULE_OPERATORS = ['equal', 'not_equal', 'greater_than',
  'greater_than_or_equal', 'less_than', 'less_than_or_equal',
  'between', 'not_between'];
const VALIDATION_KINDS = ['list', 'whole', 'decimal', 'date', 'time',
  'text_length', 'custom'];
const CONDITIONAL_KINDS = ['cell_is', 'text', 'formula', 'duplicate',
  'unique', 'colour_scale', 'data_bar', 'icon_set', 'top10',
  'average'];
const TEXT_OPERATORS = ['contains', 'not_contains', 'begins_with',
  'ends_with'];

export function rangeBounds(area) {
  const [start, end] = String(area).split(':');
  const a = parseRef(start);
  const b = parseRef(end || start);
  return { r1: a.row, c1: a.col, r2: b.row, c2: b.col };
}

function cleanMerges(raw) {
  if (!Array.isArray(raw)) return [];
  const merges = [];
  const taken = [];
  for (const item of raw.slice(0, 400)) {
    const cleaned = cleanRange(item);
    if (!cleaned) continue;
    const { r1, c1, r2, c2 } = rangeBounds(cleaned);
    if (r1 === r2 && c1 === c2) continue;
    if (taken.some((t) => r1 <= t.r2 && t.r1 <= r2
      && c1 <= t.c2 && t.c1 <= c2)) continue;
    taken.push({ r1, c1, r2, c2 });
    merges.push(cleaned);
    if (merges.length >= 200) break;
  }
  return merges.sort((a, b) => {
    const x = rangeBounds(a); const y = rangeBounds(b);
    return x.r1 - y.r1 || x.c1 - y.c1;
  });
}

function cleanHidden(raw, cap) {
  if (!Array.isArray(raw)) return [];
  return [...new Set(raw.slice(0, cap * 2)
    .filter((n) => Number.isInteger(n) && n >= 1 && n <= cap))]
    .sort((a, b) => a - b);
}

function cleanRuleValues(raw) {
  if (!Array.isArray(raw)) return [];
  return raw.slice(0, 100)
    .filter((v) => v !== null && v !== undefined && String(v) !== '')
    .map((v) => String(v).slice(0, 500));
}

function cleanValidations(raw) {
  if (!Array.isArray(raw)) return [];
  const rules = [];
  for (const item of raw.slice(0, 100)) {
    if (!item || !VALIDATION_KINDS.includes(item.kind)) continue;
    const range = cleanRange(item.range);
    const values = cleanRuleValues(item.values);
    if (!range || (!values.length
      && ['list', 'custom'].includes(item.kind))) continue;
    const rule = { range, kind: item.kind, values };
    if (RULE_OPERATORS.includes(item.operator)) {
      rule.operator = item.operator;
    }
    if (item.source === 'range' && item.kind === 'list') {
      rule.source = 'range';
      const canonical = values.length
        ? canonicalListSource(values[0]) : null;
      if (canonical) rule.values = [canonical];
    }
    if (['warning', 'information'].includes(item.error_style)) {
      rule.error_style = item.error_style;
    }
    // Explicit false is stored too (P27): absent means "never
    // said" (empty passes), false cannot be left empty.
    if (typeof item.allow_blank === 'boolean') {
      rule.allow_blank = item.allow_blank;
    }
    for (const [key, cap] of [['prompt_title', 100], ['prompt', 500],
      ['error_title', 100], ['error', 500]]) {
      const text = String(item[key] || '').trim();
      if (text) rule[key] = text.slice(0, cap);
    }
    rules.push(rule);
  }
  return rules;
}

const cleanColour = (raw) => {
  const text = String(raw || '').trim().toLowerCase();
  return /^#[0-9a-f]{6}$/.test(text) ? text : null;
};

const CFVO_TYPES = ['min', 'max', 'num', 'percent', 'percentile',
  'formula'];

function cleanCfvo(raw, colour = false) {
  if (!raw || !CFVO_TYPES.includes(raw.type)) return null;
  const bound = { type: raw.type };
  if (['num', 'percent', 'percentile', 'formula'].includes(raw.type)) {
    const value = String(raw.value ?? '').trim();
    if (!value || value.length > 500) return null;
    if (raw.type !== 'formula' && aggNumber(value) === null) {
      return null;
    }
    bound.value = value;
  }
  if (colour) {
    const cleaned = cleanColour(raw.colour);
    if (!cleaned) return null;
    bound.colour = cleaned;
  }
  if (raw.gte === false) bound.gte = false;
  return bound;
}

function cleanConditional(raw) {
  if (!Array.isArray(raw)) return [];
  const rules = [];
  for (const item of raw.slice(0, 100)) {
    if (!item || !CONDITIONAL_KINDS.includes(item.kind)) continue;
    const range = cleanRange(item.range);
    const values = cleanRuleValues(item.values);
    const kind = item.kind;
    if (!range || (['cell_is', 'text', 'formula'].includes(kind)
      && !values.length)) continue;
    const rule = { range, kind, values };
    if (kind === 'colour_scale') {
      const stops = Array.isArray(item.stops)
        ? item.stops.map((s) => cleanCfvo(s, true)) : [];
      if (stops.length < 2 || stops.length > 3
        || stops.includes(null)) continue;
      rule.stops = stops;
    } else if (kind === 'data_bar') {
      const colour = cleanColour(item.colour);
      if (!colour) continue;
      rule.colour = colour;
      const negative = cleanColour(item.negative_colour);
      if (negative) rule.negative_colour = negative;
      rule.min = cleanCfvo(item.min) || { type: 'min' };
      rule.max = cleanCfvo(item.max) || { type: 'max' };
      if (item.show_value === false) rule.show_value = false;
      for (const key of ['min_length', 'max_length']) {
        if (Number.isInteger(item[key]) && item[key] >= 0
          && item[key] <= 100) rule[key] = item[key];
      }
      if (['middle', 'automatic'].includes(item.axis_position)) {
        rule.axis_position = item.axis_position;
      }
      const axisColour = cleanColour(item.axis_colour);
      if (axisColour && axisColour !== '#000000') {
        rule.axis_colour = axisColour;
      }
      // A fading (gradient) bar (P29-OFFICE); absent is solid.
      if (item.gradient === true) rule.gradient = true;
    } else if (kind === 'icon_set') {
      const thresholds = Array.isArray(item.thresholds)
        ? item.thresholds.map((t) => cleanCfvo(t)) : [];
      if (!/^[A-Za-z0-9]{1,40}$/.test(String(item.icon_set || ''))
        || thresholds.length < 2 || thresholds.length > 5
        || thresholds.includes(null)) continue;
      rule.icon_set = item.icon_set;
      rule.thresholds = thresholds;
      if (item.reverse === true) rule.reverse = true;
      if (item.show_value === false) rule.show_value = false;
    } else if (kind === 'top10') {
      if (!Number.isInteger(item.rank) || item.rank < 1) continue;
      rule.rank = Math.min(item.rank, 1000);
      if (item.percent === true) rule.percent = true;
      if (item.bottom === true) rule.bottom = true;
    } else if (kind === 'average') {
      if (typeof item.above !== 'boolean') continue;
      rule.above = item.above;
      if (item.equal === true) rule.equal = true;
      if (Number.isInteger(item.std_dev) && item.std_dev >= 1
        && item.std_dev <= 3) rule.std_dev = item.std_dev;
    } else {
      const operators = kind === 'text' ? TEXT_OPERATORS
        : RULE_OPERATORS;
      if (operators.includes(item.operator)) {
        rule.operator = item.operator;
      }
    }
    if (item.stop_if_true === true) rule.stop_if_true = true;
    if (['cell_is', 'text', 'formula', 'duplicate', 'unique',
      'top10', 'average'].includes(kind)) {
      for (const key of ['fill', 'font']) {
        const colour = cleanColour(item[key]);
        if (colour) rule[key] = colour;
      }
      if (item.bold === true) rule.bold = true;
      if (item.italic === true) rule.italic = true;
    }
    rules.push(rule);
  }
  return rules;
}

export function mergeAt(sheet, row, col) {
  for (const area of sheet.merges || []) {
    const { r1, c1, r2, c2 } = rangeBounds(area);
    if (row >= r1 && row <= r2 && col >= c1 && col <= c2) return area;
  }
  return null;
}

function cleanName(name, fallback) {
  const text = String(name || '').replace(/[[\]:*?/\\]/g, ' ').trim().slice(0, 31);
  return text || fallback;
}

export function normalizeWorkbook(data) {
  if (!data || data.sangam_sheet !== 1 || !Array.isArray(data.sheets) || !data.sheets.length) {
    throw new Error('This is not a Sangam spreadsheet workbook.');
  }
  const seen = new Set();
  const sheets = data.sheets.slice(0, 20).map((raw, i) => {
    let name = cleanName(raw?.name, `Sheet${i + 1}`);
    let suffix = i + 1;
    while (seen.has(name.toLowerCase())) {
      name = cleanName(`${name} ${suffix}`, `Sheet${i + 1}`);
      suffix += 1;
    }
    seen.add(name.toLowerCase());
    const cells = {};
    let maxRow = 0; let maxCol = 0;
    for (const [ref, cell] of Object.entries(raw?.cells || {})) {
      const { row, col } = parseRef(ref);
      if (row < 1 || row > MAX_ROWS || col > MAX_COLS) continue;
      const value = cell && typeof cell === 'object' ? String(cell.v ?? '') : String(cell ?? '');
      const fmt = cell && typeof cell === 'object' ? cell.fmt : null;
      const link = cell && typeof cell === 'object' ? cleanLink(cell.link) : null;
      const note = cell && typeof cell === 'object' ? cleanNote(cell.note) : null;
      if (value === '' && !fmt && !link && !note) continue;
      const entry = { v: value };
      if (SHEET_FORMATS.includes(fmt) && fmt !== 'general') entry.fmt = fmt;
      if (link) entry.link = link;
      if (note) entry.note = note;
      cells[makeRef(row, col)] = entry;
      maxRow = Math.max(maxRow, row); maxCol = Math.max(maxCol, col);
    }
    const widths = {};
    for (const [letters, px] of Object.entries(raw?.col_widths || {})) {
      if (/^[A-Za-z]{1,3}$/.test(letters) && Number.isFinite(Number(px))) {
        widths[letters.toUpperCase()] = Math.max(48, Math.min(480, Math.round(Number(px))));
      }
    }
    // print_areas wins when present; a lone P12 print_area reads as
    // one area, and print_area is re-derived as the first area.
    const printAreas = cleanPrintAreas(
      Array.isArray(raw?.print_areas) ? raw.print_areas : raw?.print_area);
    // P24-OFFICE layout/rules: present only when non-empty.
    const merges = cleanMerges(raw?.merges);
    for (const area of merges) {
      const { r2, c2 } = rangeBounds(area);
      maxRow = Math.max(maxRow, r2);
      maxCol = Math.max(maxCol, c2);
    }
    const layout = {};
    if (merges.length) layout.merges = merges;
    const hiddenRows = cleanHidden(raw?.hidden_rows, MAX_ROWS);
    if (hiddenRows.length) layout.hidden_rows = hiddenRows;
    const hiddenCols = cleanHidden(raw?.hidden_cols, MAX_COLS);
    if (hiddenCols.length) layout.hidden_cols = hiddenCols;
    const validations = cleanValidations(raw?.validations);
    if (validations.length) layout.validations = validations;
    const conditional = cleanConditional(raw?.conditional);
    if (conditional.length) layout.conditional = conditional;
    return {
      name, cells, col_widths: widths,
      rows: Math.max(50, Math.min(MAX_ROWS, raw?.rows || 50), maxRow),
      cols: Math.max(12, Math.min(MAX_COLS, raw?.cols || 12), maxCol),
      freeze_rows: cleanFreeze(raw?.freeze_rows),
      freeze_cols: cleanFreeze(raw?.freeze_cols),
      charts: cleanCharts(raw?.charts),
      filter: cleanFilter(raw?.filter),
      print_areas: printAreas,
      print_area: printAreas[0] || null,
      ...(raw?.hidden === true ? { hidden: true } : {}),
      ...layout,
    };
  });
  const active = Number.isInteger(data.active) ? data.active : 0;
  return { sangam_sheet: 1, active: Math.max(0, Math.min(active, sheets.length - 1)), sheets };
}

export function serializeWorkbook(wb) {
  return JSON.stringify(normalizeWorkbook(wb));
}

/** Small CSV reader (quoted cells, "" escapes, , ; tab or |). */
export function parseCsv(text) {
  const firstLine = text.split(/\r?\n/, 1)[0] || '';
  const delim = ['\t', ';', ',', '|'].sort(
    (a, b) => firstLine.split(b).length - firstLine.split(a).length)[0];
  const rows = [];
  let row = []; let cell = ''; let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { cell += '"'; i += 1; }
      else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"' && cell === '') quoted = true;
    else if (ch === delim) { row.push(cell); cell = ''; }
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i += 1;
      row.push(cell); cell = ''; rows.push(row); row = [];
    } else cell += ch;
  }
  if (cell !== '' || row.length) { row.push(cell); rows.push(row); }
  return rows;
}

export function parseWorkbook(content) {
  const text = content || '';
  if (text.trimStart().startsWith('{') && text.slice(0, 200).includes('"sangam_sheet"')) {
    return normalizeWorkbook(JSON.parse(text));
  }
  if (!text.trim()) return normalizeWorkbook({ sangam_sheet: 1, sheets: [emptySheet()] });
  const rows = parseCsv(text);
  const cells = {};
  rows.forEach((row, r) => row.forEach((value, c) => {
    if (value !== '') cells[makeRef(r + 1, c + 1)] = { v: value };
  }));
  const sheet = emptySheet();
  sheet.cells = cells;
  sheet.rows = Math.max(50, rows.length);
  sheet.cols = Math.max(12, ...rows.map((r) => r.length), 0);
  return normalizeWorkbook({ sangam_sheet: 1, sheets: [sheet] });
}

// ------------------------------------------------------------------ engine
class CellError extends Error {
  constructor(code) { super(code); this.code = code; }
}

const TOKEN_RE = /\s*(?:"(?:[^"]|"")*"|'(?:[^']|'')+'!|[A-Za-z_][A-Za-z0-9_.]*!|\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?|\$?[A-Za-z]{1,3}\$?\d{1,7}|[A-Za-z_][A-Za-z0-9_.]*|<=|>=|<>|[-+*/^&%(),:<>=#])/y;

function tokenize(formula) {
  const tokens = [];
  let pos = 0;
  while (pos < formula.length) {
    if (/\s/.test(formula[pos])) { pos += 1; continue; }
    TOKEN_RE.lastIndex = pos;
    const m = TOKEN_RE.exec(formula);
    if (!m || m.index !== pos) throw new CellError('#VALUE!');
    const text = m[0].trim();
    let kind = 'op';
    if (text.startsWith('"')) kind = 'string';
    else if (text.endsWith('!')) kind = 'sheet';
    else if (/^[\d.]/.test(text)) kind = 'number';
    else if (REF_RE.test(text)) kind = 'ref';
    else if (/^[A-Za-z_]/.test(text)) kind = 'ident';
    tokens.push({ kind, text });
    pos = TOKEN_RE.lastIndex;
  }
  tokens.push({ kind: 'end', text: '' });
  return tokens;
}

class Parser {
  constructor(tokens) { this.tokens = tokens; this.i = 0; }
  peek() { return this.tokens[this.i]; }
  next() { const t = this.tokens[this.i]; this.i += 1; return t; }
  isOp(v) { const t = this.peek(); return t.kind === 'op' && t.text === v; }
  expect(v) { if (!this.isOp(v)) throw new CellError('#VALUE!'); this.next(); }
  parse() {
    const node = this.comparison();
    if (this.peek().kind !== 'end') throw new CellError('#VALUE!');
    return node;
  }
  comparison() {
    let node = this.concat();
    while (this.peek().kind === 'op' && ['=', '<>', '<', '<=', '>', '>='].includes(this.peek().text)) {
      const op = this.next().text;
      node = { k: 'bin', op, l: node, r: this.concat() };
    }
    return node;
  }
  concat() {
    let node = this.additive();
    while (this.isOp('&')) { this.next(); node = { k: 'bin', op: '&', l: node, r: this.additive() }; }
    return node;
  }
  additive() {
    let node = this.multiplicative();
    while (this.isOp('+') || this.isOp('-')) {
      const op = this.next().text;
      node = { k: 'bin', op, l: node, r: this.multiplicative() };
    }
    return node;
  }
  multiplicative() {
    let node = this.power();
    while (this.isOp('*') || this.isOp('/')) {
      const op = this.next().text;
      node = { k: 'bin', op, l: node, r: this.power() };
    }
    return node;
  }
  power() {
    const node = this.unary();
    if (this.isOp('^')) { this.next(); return { k: 'bin', op: '^', l: node, r: this.power() }; }
    return node;
  }
  unary() {
    if (this.isOp('-') || this.isOp('+')) {
      const op = this.next().text;
      return { k: 'unary', op, v: this.unary() };
    }
    let node = this.primary();
    while (this.isOp('%')) { this.next(); node = { k: 'unary', op: '%', v: node }; }
    return node;
  }
  primary() {
    let { kind, text } = this.next();
    if (kind === 'number') return { k: 'num', v: Number(text) };
    if (kind === 'string') return { k: 'str', v: text.slice(1, -1).replace(/""/g, '"') };
    if (kind === 'op' && text === '(') {
      const node = this.comparison();
      this.expect(')');
      return node;
    }
    if (kind === 'op' && text === '#') throw new CellError('#REF!');
    let sheet = null;
    if (kind === 'sheet') {
      sheet = text.slice(0, -1);
      if (sheet.startsWith("'")) sheet = sheet.slice(1, -1).replace(/''/g, "'");
      ({ kind, text } = this.next());
    }
    if (kind === 'ref') {
      if (this.isOp('(')) return this.call(text, sheet);
      if (this.isOp(':')) {
        this.next();
        let t2 = this.next();
        if (t2.kind === 'sheet') t2 = this.next();
        if (t2.kind !== 'ref') throw new CellError('#REF!');
        return { k: 'range', sheet, a: text, b: t2.text };
      }
      return { k: 'ref', sheet, ref: text };
    }
    if (kind === 'ident') {
      const upper = text.toUpperCase();
      if (upper === 'TRUE' || upper === 'FALSE') {
        if (this.isOp('(')) { this.next(); this.expect(')'); }
        return { k: 'bool', v: upper === 'TRUE' };
      }
      if (this.isOp('(')) return this.call(text, sheet);
      throw new CellError('#NAME?');
    }
    throw new CellError('#VALUE!');
  }
  call(name, sheet) {
    if (sheet !== null) throw new CellError('#NAME?');
    this.expect('(');
    const args = [];
    if (!this.isOp(')')) {
      args.push(this.comparison());
      while (this.isOp(',')) { this.next(); args.push(this.comparison()); }
    }
    this.expect(')');
    let upper = name.toUpperCase();
    for (const prefix of ['_XLFN._XLWS.', '_XLFN.', 'COM.MICROSOFT.']) {
      if (upper.startsWith(prefix)) { upper = upper.slice(prefix.length); break; }
    }
    return { k: 'call', name: upper, args };
  }
}

function literal(raw) {
  const text = String(raw).trim();
  if (text === '') return null;
  if (NUM_RE.test(text)) {
    if (/^[+-]?0\d/.test(text)) return raw; // a code, not a quantity
    return Number(text);
  }
  if (/^(TRUE|FALSE)$/i.test(text)) return text.toUpperCase() === 'TRUE';
  if (DATE_RE.test(text)) {
    const d = new Date(`${text}T00:00:00Z`);
    if (!Number.isNaN(d.getTime())) return d;
  }
  return raw;
}

function toNumber(value) {
  if (typeof value === 'boolean') return value ? 1 : 0;
  if (typeof value === 'number') return value;
  if (value === null || value === undefined) return 0;
  if (typeof value === 'string' && NUM_RE.test(value.trim())) return Number(value.trim());
  throw new CellError('#VALUE!');
}

export function valueToText(value) {
  if (value === null || value === undefined) return '';
  if (typeof value === 'boolean') return value ? 'TRUE' : 'FALSE';
  if (value instanceof Date) return value.toISOString().slice(0, 10);
  return String(value);
}

function toBool(value) {
  if (typeof value === 'boolean') return value;
  if (typeof value === 'number') return value !== 0;
  if (typeof value === 'string' && /^(TRUE|FALSE)$/i.test(value.trim())) {
    return value.trim().toUpperCase() === 'TRUE';
  }
  throw new CellError('#VALUE!');
}

// P30-OFFICE daily-driver formula parity, mirroring
// backend/spreadsheet.py: wildcards, criteria, lookups.
function compareValues(op, left, right) {
  let a; let b;
  let l = left; let r = right;
  if (l === null || l === undefined) l = typeof r === 'string' ? '' : 0;
  if (r === null || r === undefined) r = typeof l === 'string' ? '' : 0;
  if ((typeof l === 'string') !== (typeof r === 'string')
    && typeof l !== 'boolean' && typeof r !== 'boolean') {
    a = typeof l === 'string' ? 1 : 0;
    b = typeof r === 'string' ? 1 : 0;
    if (op === '=') return false;
    if (op === '<>') return true;
  } else if (typeof l === 'string' && typeof r === 'string') {
    a = l.toLowerCase(); b = r.toLowerCase();
  } else if (l instanceof Date && r instanceof Date) {
    a = l.getTime(); b = r.getTime();
  } else if (typeof l === 'boolean' || typeof r === 'boolean') {
    a = toBool(l); b = toBool(r);
  } else { a = toNumber(l); b = toNumber(r); }
  return { '=': a === b, '<>': a !== b, '<': a < b, '<=': a <= b, '>': a > b, '>=': a >= b }[op];
}
function wildcardRegex(pattern) {
  let out = '';
  for (let i = 0; i < pattern.length; i += 1) {
    const ch = pattern[i];
    if (ch === '~' && i + 1 < pattern.length && '*?~'.includes(pattern[i + 1])) {
      out += pattern[i + 1].replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      i += 1;
    } else if (ch === '*') out += '.*';
    else if (ch === '?') out += '.';
    else out += ch.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }
  return out;
}
function wildcardMatch(pattern, text) {
  return new RegExp(`^${wildcardRegex(pattern)}$`, 'is').test(text);
}
function criteriaOperand(text) {
  const stripped = text.trim();
  if (NUM_RE.test(stripped)) return Number(stripped);
  if (DATE_RE.test(stripped)) {
    const d = new Date(`${stripped}T00:00:00Z`);
    if (!Number.isNaN(d.getTime())) return d;
  }
  if (/^(TRUE|FALSE)$/i.test(stripped)) return stripped.toUpperCase() === 'TRUE';
  return text;
}
function criteriaMatch(value, criteria) {
  let op = '='; let operand = criteria;
  if (typeof criteria === 'string') {
    let text = criteria;
    for (const prefix of ['>=', '<=', '<>', '>', '<', '=']) {
      if (text.startsWith(prefix)) {
        op = prefix; text = text.slice(prefix.length); break;
      }
    }
    if (text === '' && (op === '=' || op === '<>')) {
      const empty = value === null || value === undefined || value === '';
      return op === '=' ? empty : !empty;
    }
    operand = criteriaOperand(text);
  }
  if (value === null || value === undefined || value === '') return op === '<>';
  if ((op === '=' || op === '<>') && typeof operand === 'string'
      && typeof value === 'string') {
    const matched = wildcardMatch(operand, value);
    return op === '=' ? matched : !matched;
  }
  if (typeof operand === 'number') {
    const number = aggNumber(value);
    if (number !== null) return compareValues(op, number, operand);
    if (op === '=' || op === '<>') return op === '<>';
  }
  return compareValues(op, value, operand);
}
function lookupEqual(left, right, wildcards = false) {
  if (typeof left === 'string' && typeof right === 'string') {
    return wildcards ? wildcardMatch(left, right)
      : left.toLowerCase() === right.toLowerCase();
  }
  const ln = aggNumber(left); const rn = aggNumber(right);
  if (ln !== null && rn !== null) return ln === rn;
  if (left instanceof Date && right instanceof Date) {
    return left.getTime() === right.getTime();
  }
  if (typeof left === 'boolean' && typeof right === 'boolean') return left === right;
  return false;
}
function roundHalfAway(value, digits) {
  // Excel ROUND through the decimal spelling: 2.675 -> 2.68.
  const shifted = Number(`${Math.abs(value)}e${digits}`);
  const rounded = Math.round(shifted);
  return Math.sign(value) * Number(`${rounded}e${-digits}`);
}
function addMonths(day, months) {
  const total = day.getUTCFullYear() * 12 + day.getUTCMonth() + months;
  const year = Math.floor(total / 12);
  const month = total - year * 12;
  if (year < 1 || year > 9999) throw new CellError('#NUM!');
  const last = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  return new Date(Date.UTC(year, month, Math.min(day.getUTCDate(), last)));
}
function asDate(value) {
  if (value instanceof Date) return value;
  if (typeof value === 'string' && DATE_RE.test(value.trim())) {
    const d = new Date(`${value.trim()}T00:00:00Z`);
    if (!Number.isNaN(d.getTime())) return d;
  }
  throw new CellError('#VALUE!');
}

class Evaluator {
  constructor(wb) {
    this.wb = wb;
    this.byName = new Map(wb.sheets.map((s, i) => [s.name.toLowerCase(), i]));
    this.cache = new Map();
    this.visiting = new Set();
    // P27: the cell a formula is being read for (ROW()/COLUMN()).
    this.current = null;
    // P20-PERF, mirroring backend/spreadsheet.py: range results,
    // single-range aggregates and single-line prefix aggregates, so
    // repeated/running-total range formulas are not quadratic in
    // formula-cells x range-size. Evaluator-scoped (one
    // evaluateWorkbook call); cached range lists are read-only.
    this.rangeCache = new Map();
    this.aggCache = new Map();
    this.prefixCache = new Map();
  }
  rangeBounds(node, sheetIdx) {
    const idx = this.sheetIndex(node.sheet, sheetIdx);
    const a = parseRef(node.a); const b = parseRef(node.b);
    const r1 = Math.min(a.row, b.row); const r2 = Math.max(a.row, b.row);
    const c1 = Math.min(a.col, b.col); const c2 = Math.max(a.col, b.col);
    if ((r2 - r1 + 1) * (c2 - c1 + 1) > MAX_RANGE_CELLS) throw new CellError('#VALUE!');
    return { idx, r1, c1, r2, c2 };
  }
  linePrefix(idx, fixed, start, end, isCol) {
    // Prefix aggregates over one column/row from `start`, extended
    // only as far as asked, in plain-walk order (identical error
    // and float-summation semantics; see the Python twin).
    const key = `${idx}:${isCol ? 'c' : 'r'}:${fixed}:${start}`;
    let state = this.prefixCache.get(key);
    if (!state) {
      state = { builtTo: start - 1, sums: [], counts: [], nonempties: [],
        mins: [], maxs: [], error: null };
      this.prefixCache.set(key, state);
    }
    if (state.error && end >= state.error.pos) throw state.error.err;
    while (state.builtTo < end && !state.error) {
      const pos = state.builtTo + 1;
      let value;
      try {
        value = this.cellValue(idx, isCol ? makeRef(pos, fixed) : makeRef(fixed, pos));
      } catch (err) {
        if (err instanceof CellError) { state.error = { pos, err }; break; }
        throw err;
      }
      const number = aggNumber(value);
      const last = (arr, dflt) => (arr.length ? arr[arr.length - 1] : dflt);
      state.sums.push(last(state.sums, 0) + (number !== null ? number : 0));
      state.counts.push(last(state.counts, 0) + (number !== null ? 1 : 0));
      state.nonempties.push(last(state.nonempties, 0)
        + (value !== null && value !== '' ? 1 : 0));
      const prevMin = last(state.mins, null);
      const prevMax = last(state.maxs, null);
      state.mins.push(number !== null && (prevMin === null || number < prevMin) ? number : prevMin);
      state.maxs.push(number !== null && (prevMax === null || number > prevMax) ? number : prevMax);
      state.builtTo = pos;
    }
    if (state.error && end >= state.error.pos) throw state.error.err;
    return { state, i: end - start };
  }
  rangeAggregate(name, node, sheetIdx) {
    const { idx, r1, c1, r2, c2 } = this.rangeBounds(node, sheetIdx);
    if (['SUM', 'AVERAGE', 'MIN', 'MAX', 'COUNT', 'COUNTA'].includes(name)
        && (c1 === c2 || r1 === r2)) {
      const { state, i } = c1 === c2
        ? this.linePrefix(idx, c1, r1, r2, true)
        : this.linePrefix(idx, r1, c1, c2, false);
      if (name === 'SUM') return guard(state.sums[i]);
      if (name === 'COUNT') return state.counts[i];
      if (name === 'COUNTA') return state.nonempties[i];
      if (!state.counts[i]) throw new CellError(name === 'AVERAGE' ? '#DIV/0!' : '#VALUE!');
      if (name === 'AVERAGE') return guard(state.sums[i] / state.counts[i]);
      return name === 'MIN' ? state.mins[i] : state.maxs[i];
    }
    const key = `${name}:${idx}:${r1}:${c1}:${r2}:${c2}`;
    if (this.aggCache.has(key)) {
      const cached = this.aggCache.get(key);
      if (cached instanceof CellError) throw cached;
      return cached;
    }
    try {
      const values = this.node(node, sheetIdx);
      let result;
      if (name === 'COUNTA') {
        result = values.filter((v) => v !== null && v !== '').length;
      } else if (name === 'AND' || name === 'OR') {
        const vals = values.filter((v) => v !== null).map(toBool);
        if (!vals.length) throw new CellError('#VALUE!');
        result = name === 'AND' ? vals.every(Boolean) : vals.some(Boolean);
      } else if (name === 'CONCAT') {
        result = guard(values.map(valueToText).join(''));
      } else {
        const nums = values.map(aggNumber).filter((v) => v !== null);
        if (name === 'SUM') result = guard(nums.reduce((a, b) => a + b, 0));
        else if (name === 'COUNT') result = nums.length;
        else if (!nums.length) {
          throw new CellError(name === 'AVERAGE' ? '#DIV/0!' : '#VALUE!');
        } else if (name === 'AVERAGE') {
          result = guard(nums.reduce((a, b) => a + b, 0) / nums.length);
        } else {
          result = name === 'MIN' ? Math.min(...nums) : Math.max(...nums);
        }
      }
      this.aggCache.set(key, result);
      return result;
    } catch (err) {
      if (err instanceof CellError) this.aggCache.set(key, err);
      throw err;
    }
  }
  sheetIndex(name, current) {
    if (name === null) return current;
    const idx = this.byName.get(name.toLowerCase());
    if (idx === undefined) throw new CellError('#REF!');
    return idx;
  }
  cellValue(sheetIdx, ref) {
    const { row, col } = parseRef(ref);
    if (row < 1 || row > MAX_ROWS || col > MAX_COLS) throw new CellError('#REF!');
    const key = `${sheetIdx}:${makeRef(row, col)}`;
    if (this.cache.has(key)) {
      const v = this.cache.get(key);
      if (v instanceof CellError) throw v;
      return v;
    }
    if (this.visiting.has(key)) throw new CellError('#CIRC!');
    const cell = this.wb.sheets[sheetIdx].cells[makeRef(row, col)];
    if (!cell) return null;
    const raw = cell.v || '';
    if (!raw.startsWith('=')) {
      const v = literal(raw);
      this.cache.set(key, v);
      return v;
    }
    this.visiting.add(key);
    const outer = this.current;
    this.current = { row, col };
    try {
      let value = this.node(new Parser(tokenize(raw.slice(1))).parse(), sheetIdx);
      if (Array.isArray(value)) {
        if (value.length === 1) [value] = value;
        else throw new CellError('#VALUE!');
      }
      this.cache.set(key, value);
      return value;
    } catch (err) {
      if (err instanceof CellError) this.cache.set(key, err);
      throw err;
    } finally {
      this.visiting.delete(key);
      this.current = outer;
    }
  }
  nodeAt(node, sheetIdx, row, col) {
    const outer = this.current;
    this.current = { row, col };
    try { return this.node(node, sheetIdx); } finally {
      this.current = outer;
    }
  }
  scalar(node, sheetIdx) {
    const value = this.node(node, sheetIdx);
    if (Array.isArray(value)) {
      if (value.length === 1) return value[0];
      throw new CellError('#VALUE!');
    }
    return value;
  }
  node(node, sheetIdx) {
    switch (node.k) {
      case 'num': case 'str': case 'bool': return guard(node.v);
      case 'ref': return this.cellValue(this.sheetIndex(node.sheet, sheetIdx), node.ref);
      case 'range': {
        const { idx, r1, c1, r2, c2 } = this.rangeBounds(node, sheetIdx);
        const key = `${idx}:${r1}:${c1}:${r2}:${c2}`;
        const cached = this.rangeCache.get(key);
        if (cached) return cached;
        // Successes only, as in the Python twin.
        const out = [];
        for (let r = r1; r <= r2; r += 1) {
          for (let c = c1; c <= c2; c += 1) out.push(this.cellValue(idx, makeRef(r, c)));
        }
        this.rangeCache.set(key, out);
        return out;
      }
      case 'unary': {
        const v = toNumber(this.scalar(node.v, sheetIdx));
        return node.op === '-' ? -v : node.op === '%' ? v / 100 : v;
      }
      case 'bin': return this.binary(node, sheetIdx);
      case 'call': return this.call(node, sheetIdx);
      default: throw new CellError('#VALUE!');
    }
  }
  binary(node, sheetIdx) {
    const left = this.scalar(node.l, sheetIdx);
    const right = this.scalar(node.r, sheetIdx);
    const { op } = node;
    if (op === '&') return guard(valueToText(left) + valueToText(right));
    if (['=', '<>', '<', '<=', '>', '>='].includes(op)) {
      return compareValues(op, left, right);
    }
    const day = 86400000;
    if (left instanceof Date && (op === '+' || op === '-') && !(right instanceof Date)) {
      return new Date(left.getTime() + (op === '+' ? 1 : -1) * toNumber(right) * day);
    }
    if (right instanceof Date && op === '+' && !(left instanceof Date)) {
      return new Date(right.getTime() + toNumber(left) * day);
    }
    if (left instanceof Date && right instanceof Date && op === '-') {
      return Math.round((left.getTime() - right.getTime()) / day);
    }
    const a = toNumber(left); const b = toNumber(right);
    if (op === '+') return guard(a + b);
    if (op === '-') return guard(a - b);
    if (op === '*') return guard(a * b);
    if (op === '/') {
      if (b === 0) throw new CellError('#DIV/0!');
      return guard(a / b);
    }
    if (op === '^') {
      const result = a ** b;
      if (!Number.isFinite(result)) throw new CellError('#VALUE!');
      return result;
    }
    throw new CellError('#VALUE!');
  }
  grid(node, sheetIdx) {
    if (node.k === 'range') {
      const { idx, r1, c1, r2, c2 } = this.rangeBounds(node, sheetIdx);
      const out = [];
      for (let r = r1; r <= r2; r += 1) {
        const row = [];
        for (let c = c1; c <= c2; c += 1) row.push(this.cellValue(idx, makeRef(r, c)));
        out.push(row);
      }
      return out;
    }
    if (node.k === 'ref') return [[this.node(node, sheetIdx)]];
    const value = this.node(node, sheetIdx);
    return Array.isArray(value) ? [value] : [[value]];
  }
  gridSized(node, sheetIdx, rows, cols) {
    if (node.k === 'range' || node.k === 'ref') {
      let idx; let r1; let c1;
      if (node.k === 'range') {
        ({ idx, r1, c1 } = this.rangeBounds(node, sheetIdx));
      } else {
        idx = this.sheetIndex(node.sheet, sheetIdx);
        ({ row: r1, col: c1 } = parseRef(node.ref));
      }
      if (rows * cols > MAX_RANGE_CELLS) throw new CellError('#VALUE!');
      const out = [];
      for (let dr = 0; dr < rows; dr += 1) {
        const row = [];
        for (let dc = 0; dc < cols; dc += 1) {
          row.push(this.cellValue(idx, makeRef(r1 + dr, c1 + dc)));
        }
        out.push(row);
      }
      return out;
    }
    return this.grid(node, sheetIdx);
  }
  criteriaMask(pairs, sheetIdx) {
    let shape = null;
    const grids = [];
    for (const [rangeNode, criteriaNode] of pairs) {
      const grid = this.grid(rangeNode, sheetIdx);
      const dims = [grid.length, grid.length ? grid[0].length : 0];
      if (shape === null) shape = dims;
      else if (dims[0] !== shape[0] || dims[1] !== shape[1]) {
        throw new CellError('#VALUE!');
      }
      grids.push([grid, this.scalar(criteriaNode, sheetIdx)]);
    }
    const [rows, cols] = shape;
    const mask = [];
    for (let r = 0; r < rows; r += 1) {
      for (let c = 0; c < cols; c += 1) {
        mask.push(grids.every(([grid, criteria]) => criteriaMatch(grid[r][c], criteria)));
      }
    }
    return { rows, cols, mask };
  }
  lookupPosition(lookup, line, mode) {
    if (mode === 'exact' || mode === 'exact_plain') {
      for (let i = 0; i < line.length; i += 1) {
        if (lookupEqual(lookup, line[i], mode === 'exact')) return i;
      }
      return null;
    }
    let best = null;
    for (let i = 0; i < line.length; i += 1) {
      const value = line[i];
      if (value === null || value === undefined || value === '') continue;
      if (mode === 'floor') {
        if (compareValues('<=', value, lookup)) best = i; else break;
      } else if (compareValues('>=', value, lookup)) best = i;
      else break;
    }
    return best;
  }
  criteriaCall(name, args, sheetIdx) {
    let rows; let cols; let mask; let flat;
    if (['COUNTIF', 'SUMIF', 'AVERAGEIF'].includes(name)) {
      const ok = name === 'COUNTIF' ? args.length === 2
        : args.length === 2 || args.length === 3;
      if (!ok) throw new CellError('#VALUE!');
      ({ rows, cols, mask } = this.criteriaMask([[args[0], args[1]]], sheetIdx));
      if (name === 'COUNTIF') return mask.filter(Boolean).length;
      const grid = args.length === 3
        ? this.gridSized(args[2], sheetIdx, rows, cols)
        : this.grid(args[0], sheetIdx);
      flat = grid.flat();
    } else {
      const lead = name === 'COUNTIFS' ? 0 : 1;
      const rest = args.slice(lead);
      if (!rest.length || rest.length % 2) throw new CellError('#VALUE!');
      const pairs = [];
      for (let i = 0; i < rest.length; i += 2) pairs.push([rest[i], rest[i + 1]]);
      ({ rows, cols, mask } = this.criteriaMask(pairs, sheetIdx));
      if (name === 'COUNTIFS') return mask.filter(Boolean).length;
      const grid = this.grid(args[0], sheetIdx);
      if (grid.length !== rows || (grid.length ? grid[0].length : 0) !== cols) {
        throw new CellError('#VALUE!');
      }
      flat = grid.flat();
    }
    const nums = flat.filter((v, i) => mask[i])
      .map(aggNumber).filter((v) => v !== null);
    if (name === 'SUMIF' || name === 'SUMIFS') {
      return guard(nums.reduce((a, b) => a + b, 0));
    }
    if (name === 'AVERAGEIF' || name === 'AVERAGEIFS') {
      if (!nums.length) throw new CellError('#DIV/0!');
      return guard(nums.reduce((a, b) => a + b, 0) / nums.length);
    }
    if (!nums.length) return 0;
    return name === 'MAXIFS' ? Math.max(...nums) : Math.min(...nums);
  }
  lookupCall(name, args, sheetIdx) {
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    if (name === 'VLOOKUP' || name === 'HLOOKUP') {
      if (args.length < 3 || args.length > 4) throw new CellError('#VALUE!');
      const grid = this.grid(args[1], sheetIdx);
      const pick = Math.trunc(num(2));
      if (pick < 1) throw new CellError('#VALUE!');
      const exact = args.length === 4 && !toBool(scalar(3));
      let value;
      if (name === 'VLOOKUP') {
        if (pick > grid[0].length) throw new CellError('#REF!');
        const pos = this.lookupPosition(scalar(0), grid.map((r) => r[0]),
          exact ? 'exact' : 'floor');
        if (pos === null) throw new CellError('#N/A');
        value = grid[pos][pick - 1];
      } else {
        if (pick > grid.length) throw new CellError('#REF!');
        const pos = this.lookupPosition(scalar(0), grid[0],
          exact ? 'exact' : 'floor');
        if (pos === null) throw new CellError('#N/A');
        value = grid[pick - 1][pos];
      }
      return value === null || value === undefined ? 0 : value;
    }
    if (name === 'INDEX') {
      if (args.length < 2 || args.length > 3) throw new CellError('#VALUE!');
      const grid = this.grid(args[0], sheetIdx);
      const rows = grid.length; const cols = grid[0].length;
      let row = Math.trunc(num(1));
      let col = args.length === 3 ? Math.trunc(num(2)) : null;
      if (col === null) {
        if (rows === 1 && cols > 1) { col = row; row = 1; }
        else if (cols === 1) col = 1;
        else col = 0;
      }
      if (row < 0 || col < 0 || row > rows || col > cols) {
        throw new CellError('#REF!');
      }
      if (row === 0 && col === 0) throw new CellError('#VALUE!');
      if (row === 0) return grid.map((r) => r[col - 1]);
      if (col === 0) return [...grid[row - 1]];
      const value = grid[row - 1][col - 1];
      return value === null || value === undefined ? 0 : value;
    }
    if (name === 'MATCH') {
      if (args.length < 2 || args.length > 3) throw new CellError('#VALUE!');
      const grid = this.grid(args[1], sheetIdx);
      if (grid.length > 1 && grid[0].length > 1) throw new CellError('#N/A');
      const line = grid.length > 1 ? grid.map((r) => r[0]) : [...grid[0]];
      const kind = args.length === 3 ? Math.trunc(num(2)) : 1;
      const mode = { 0: 'exact', 1: 'floor', '-1': 'ceil_desc' }[kind];
      if (!mode) throw new CellError('#VALUE!');
      const pos = this.lookupPosition(scalar(0), line, mode);
      if (pos === null) throw new CellError('#N/A');
      return pos + 1;
    }
    // XLOOKUP
    if (args.length < 3 || args.length > 6) throw new CellError('#VALUE!');
    const lookup = scalar(0);
    const lookGrid = this.grid(args[1], sheetIdx);
    const returnGrid = this.grid(args[2], sheetIdx);
    const vertical = lookGrid.length >= lookGrid[0].length;
    const line = vertical ? lookGrid.map((r) => r[0]) : [...lookGrid[0]];
    const matchMode = args.length >= 5 ? Math.trunc(num(4)) : 0;
    const searchMode = args.length === 6 ? Math.trunc(num(5)) : 1;
    if (![0, -1, 1, 2].includes(matchMode)
        || ![1, -1, 2, -2].includes(searchMode)) {
      throw new CellError('#VALUE!');
    }
    let pos = null;
    if (matchMode === 0 || matchMode === 2) {
      const order = line.map((_, i) => i);
      if (searchMode === -1) order.reverse();
      for (const i of order) {
        if (lookupEqual(lookup, line[i], matchMode === 2)) { pos = i; break; }
      }
    } else {
      let best = null;
      for (let i = 0; i < line.length; i += 1) {
        const value = line[i];
        if (value === null || value === undefined || value === '') continue;
        if (lookupEqual(lookup, value)) { best = i; break; }
        const side = matchMode === -1 ? '<=' : '>=';
        if (compareValues(side, value, lookup)
            && (best === null || compareValues(
              matchMode === -1 ? '>=' : '<=', value, line[best]))) {
          best = i;
        }
      }
      pos = best;
    }
    if (pos === null) {
      if (args.length >= 4) return scalar(3);
      throw new CellError('#N/A');
    }
    if (vertical) {
      if (pos >= returnGrid.length) throw new CellError('#VALUE!');
      const row = returnGrid[pos];
      return row.length === 1 ? row[0] : [...row];
    }
    if (pos >= returnGrid[0].length) throw new CellError('#VALUE!');
    const column = returnGrid.map((r) => r[pos]);
    return column.length === 1 ? column[0] : column;
  }
  statsCall(name, args, sheetIdx) {
    if (name === 'SUMPRODUCT') {
      if (!args.length) throw new CellError('#VALUE!');
      const grids = args.map((a) => this.grid(a, sheetIdx));
      const rows = grids[0].length; const cols = grids[0][0].length;
      if (grids.some((g) => g.length !== rows || g[0].length !== cols)) {
        throw new CellError('#VALUE!');
      }
      let total = 0;
      for (let r = 0; r < rows; r += 1) {
        for (let c = 0; c < cols; c += 1) {
          let product = 1;
          for (const grid of grids) {
            const number = aggNumber(grid[r][c]);
            product *= number === null ? 0 : number;
          }
          total += product;
        }
      }
      return guard(total);
    }
    if (name === 'COUNTBLANK') {
      if (args.length !== 1) throw new CellError('#VALUE!');
      return this.flat(args, sheetIdx)
        .filter((v) => v === null || v === undefined || v === '').length;
    }
    if (name === 'LARGE' || name === 'SMALL') {
      if (args.length !== 2) throw new CellError('#VALUE!');
      const nums = this.flat(args.slice(0, 1), sheetIdx)
        .map(aggNumber).filter((v) => v !== null)
        .sort((a, b) => a - b);
      const k = Math.trunc(toNumber(this.scalar(args[1], sheetIdx)));
      if (k < 1 || k > nums.length) throw new CellError('#NUM!');
      return name === 'LARGE' ? nums[nums.length - k] : nums[k - 1];
    }
    const nums = this.flat(args, sheetIdx)
      .map(aggNumber).filter((v) => v !== null)
      .sort((a, b) => a - b);
    if (!nums.length) throw new CellError('#NUM!');
    const middle = Math.floor(nums.length / 2);
    return nums.length % 2 ? nums[middle]
      : guard((nums[middle - 1] + nums[middle]) / 2);
  }
  textCall(name, args, sheetIdx) {
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    if (name === 'TEXTJOIN') {
      if (args.length < 3) throw new CellError('#VALUE!');
      const delimiter = valueToText(scalar(0));
      const ignore = toBool(scalar(1));
      let parts = this.flat(args.slice(2), sheetIdx).map(valueToText);
      if (ignore) parts = parts.filter((part) => part !== '');
      return guard(parts.join(delimiter));
    }
    if (name === 'SUBSTITUTE') {
      if (args.length < 3 || args.length > 4) throw new CellError('#VALUE!');
      const text = valueToText(scalar(0));
      const oldText = valueToText(scalar(1));
      const newText = valueToText(scalar(2));
      if (oldText === '') return text;
      if (args.length === 3) return guard(text.split(oldText).join(newText));
      const which = Math.trunc(toNumber(scalar(3)));
      if (which < 1) throw new CellError('#VALUE!');
      let seen = 0; let start = 0;
      for (;;) {
        const found = text.indexOf(oldText, start);
        if (found < 0) return text;
        seen += 1;
        if (seen === which) {
          return guard(text.slice(0, found) + newText
            + text.slice(found + oldText.length));
        }
        start = found + oldText.length;
      }
    }
    if (name === 'REPT') {
      if (args.length !== 2) throw new CellError('#VALUE!');
      const text = valueToText(scalar(0));
      const count = Math.trunc(toNumber(scalar(1)));
      if (count < 0 || text.length * count > MAX_RESULT_CHARS) {
        throw new CellError('#VALUE!');
      }
      return text.repeat(count);
    }
    if (name === 'EXACT') {
      if (args.length !== 2) throw new CellError('#VALUE!');
      return valueToText(scalar(0)) === valueToText(scalar(1));
    }
    if (name === 'PROPER') {
      if (args.length !== 1) throw new CellError('#VALUE!');
      return guard(valueToText(scalar(0)).toLowerCase()
        .replace(/[a-z]+/g, (m) => m[0].toUpperCase() + m.slice(1)));
    }
    // VALUE
    if (args.length !== 1) throw new CellError('#VALUE!');
    const value = scalar(0);
    if (typeof value === 'number') return value;
    const text = valueToText(value).trim();
    if (text.endsWith('%') && NUM_RE.test(text.slice(0, -1).trim())) {
      return Number(text.slice(0, -1).trim()) / 100;
    }
    if (DATE_RE.test(text)) {
      const d = new Date(`${text}T00:00:00Z`);
      if (!Number.isNaN(d.getTime())) return d;
    }
    const clock = /^(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(text);
    if (clock) {
      const hour = Number(clock[1]); const minute = Number(clock[2]);
      const second = Number(clock[3] || 0);
      if (hour <= 23 && minute <= 59 && second <= 59) {
        return (hour * 3600 + minute * 60 + second) / 86400;
      }
    }
    if (NUM_RE.test(text)) return Number(text);
    throw new CellError('#VALUE!');
  }
  dateCall(name, args, sheetIdx) {
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    if (name === 'DATEVALUE') {
      if (args.length !== 1) throw new CellError('#VALUE!');
      const text = valueToText(scalar(0)).trim().replaceAll('/', '-');
      if (DATE_RE.test(text)) {
        const d = new Date(`${text}T00:00:00Z`);
        if (!Number.isNaN(d.getTime())) return d;
      }
      throw new CellError('#VALUE!');
    }
    if (name === 'WEEKDAY') {
      if (args.length < 1 || args.length > 2) throw new CellError('#VALUE!');
      const day = asDate(scalar(0));
      const kind = args.length === 2 ? Math.trunc(toNumber(scalar(1))) : 1;
      const monday0 = (day.getUTCDay() + 6) % 7;
      if (kind === 1) return (monday0 + 1) % 7 + 1;
      if (kind === 2) return monday0 + 1;
      if (kind === 3) return monday0;
      throw new CellError('#NUM!');
    }
    if (args.length !== 2) throw new CellError('#VALUE!');
    const day = asDate(scalar(0));
    const months = Math.trunc(toNumber(scalar(1)));
    if (name === 'EDATE') return addMonths(day, months);
    const first = new Date(Date.UTC(
      day.getUTCFullYear(), day.getUTCMonth(), 1));
    const shifted = addMonths(first, months);
    return new Date(addMonths(shifted, 1).getTime() - 86400000);
  }
  flat(args, sheetIdx) {
    const out = [];
    for (const arg of args) {
      const v = this.node(arg, sheetIdx);
      if (Array.isArray(v)) out.push(...v); else out.push(v);
    }
    return out;
  }
  call(node, sheetIdx) {
    const { name, args } = node;
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    if (name === 'IF') {
      if (args.length < 2 || args.length > 3) throw new CellError('#VALUE!');
      if (toBool(scalar(0))) return scalar(1);
      return args.length === 3 ? scalar(2) : false;
    }
    if (name === 'IFERROR') {
      if (args.length !== 2) throw new CellError('#VALUE!');
      try { return scalar(0); } catch (err) {
        if (err instanceof CellError) return scalar(1);
        throw err;
      }
    }
    if (name === 'ISERROR') {
      if (args.length !== 1) throw new CellError('#VALUE!');
      try { scalar(0); return false; } catch (err) {
        if (err instanceof CellError) return true;
        throw err;
      }
    }
    if (name === 'IFNA') {
      if (args.length !== 2) throw new CellError('#VALUE!');
      try { return scalar(0); } catch (err) {
        if (err instanceof CellError && err.code === '#N/A') return scalar(1);
        throw err;
      }
    }
    if (name === 'ISNA') {
      if (args.length !== 1) throw new CellError('#VALUE!');
      try { scalar(0); return false; } catch (err) {
        if (err instanceof CellError) return err.code === '#N/A';
        throw err;
      }
    }
    if (name === 'ROW' || name === 'COLUMN') {
      if (!args.length) {
        if (!this.current) throw new CellError('#VALUE!');
        return name === 'ROW' ? this.current.row : this.current.col;
      }
      if (args.length === 1
        && (args[0].k === 'ref' || args[0].k === 'range')) {
        const at = parseRef(args[0].ref || args[0].a);
        return name === 'ROW' ? at.row : at.col;
      }
      throw new CellError('#VALUE!');
    }
    if (['SUM', 'AVERAGE', 'MIN', 'MAX', 'COUNT', 'COUNTA', 'AND', 'OR', 'CONCAT']
        .includes(name) && args.length === 1 && args[0].k === 'range') {
      return this.rangeAggregate(name, args[0], sheetIdx);
    }
    if (['SUM', 'AVERAGE', 'MIN', 'MAX', 'COUNT', 'COUNTA'].includes(name)) {
      if (name === 'COUNTA') {
        return this.flat(args, sheetIdx).filter((v) => v !== null && v !== '').length;
      }
      const nums = this.flat(args, sheetIdx).map(aggNumber).filter((v) => v !== null);
      if (name === 'SUM') return guard(nums.reduce((a, b) => a + b, 0));
      if (name === 'COUNT') return nums.length;
      if (!nums.length) throw new CellError(name === 'AVERAGE' ? '#DIV/0!' : '#VALUE!');
      if (name === 'AVERAGE') return guard(nums.reduce((a, b) => a + b, 0) / nums.length);
      return name === 'MIN' ? Math.min(...nums) : Math.max(...nums);
    }
    if (name === 'AND' || name === 'OR') {
      const vals = this.flat(args, sheetIdx).filter((v) => v !== null).map(toBool);
      if (!vals.length) throw new CellError('#VALUE!');
      return name === 'AND' ? vals.every(Boolean) : vals.some(Boolean);
    }
    if (name === 'NOT' && args.length === 1) return !toBool(scalar(0));
    if (name === 'ROUND' && args.length >= 1 && args.length <= 2) {
      const digits = args.length === 2 ? Math.trunc(num(1)) : 0;
      return roundHalfAway(num(0), digits);
    }
    if (name === 'ABS' && args.length === 1) return Math.abs(num(0));
    if (name === 'SQRT' && args.length === 1) {
      if (num(0) < 0) throw new CellError('#NUM!');
      return Math.sqrt(num(0));
    }
    if (name === 'POWER' && args.length === 2) {
      return this.binary({ k: 'bin', op: '^', l: args[0], r: args[1] }, sheetIdx);
    }
    if (name === 'MOD' && args.length === 2) {
      if (num(1) === 0) throw new CellError('#DIV/0!');
      return ((num(0) % num(1)) + num(1)) % num(1);
    }
    if (name === 'INT' && args.length === 1) return Math.floor(num(0));
    if (name === 'LEN' && args.length === 1) return valueToText(scalar(0)).length;
    if (['UPPER', 'LOWER', 'TRIM'].includes(name) && args.length === 1) {
      const text = valueToText(scalar(0));
      if (name === 'UPPER') return text.toUpperCase();
      if (name === 'LOWER') return text.toLowerCase();
      return text.split(/\s+/).filter(Boolean).join(' ');
    }
    if (name === 'CONCAT') return guard(this.flat(args, sheetIdx).map(valueToText).join(''));
    if ((name === 'LEFT' || name === 'RIGHT') && args.length >= 1 && args.length <= 2) {
      const text = valueToText(scalar(0));
      const n = args.length === 2 ? Math.trunc(num(1)) : 1;
      if (n < 0) throw new CellError('#VALUE!');
      return name === 'LEFT' ? text.slice(0, n) : (n ? text.slice(-n) : '');
    }
    if (name === 'MID' && args.length === 3) {
      const start = Math.trunc(num(1));
      const count = Math.trunc(num(2));
      if (start < 1 || count < 0) throw new CellError('#VALUE!');
      return valueToText(scalar(0)).slice(start - 1, start - 1 + count);
    }
    if (name === 'DATE' && args.length === 3) {
      // Excel rolls overflow (P30-OFFICE).
      let year = Math.trunc(num(0));
      const month = Math.trunc(num(1));
      const day = Math.trunc(num(2));
      if (year < 0) throw new CellError('#NUM!');
      if (year < 1900) year += 1900;
      const d = new Date(Date.UTC(year, month - 1, day));
      if (Number.isNaN(d.getTime())) throw new CellError('#NUM!');
      return d;
    }
    if (['YEAR', 'MONTH', 'DAY'].includes(name) && args.length === 1) {
      let v = scalar(0);
      if (typeof v === 'string' && DATE_RE.test(v.trim())) v = literal(v);
      if (!(v instanceof Date)) throw new CellError('#VALUE!');
      return name === 'YEAR' ? v.getUTCFullYear()
        : name === 'MONTH' ? v.getUTCMonth() + 1 : v.getUTCDate();
    }
    if (name === 'TODAY' && args.length === 0) {
      const now = new Date();
      return new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()));
    }
    if (name === 'NOW' && args.length === 0) return new Date();
    if (name === 'TIME' && args.length === 3) {
      const total = Math.trunc(num(0)) * 3600
        + Math.trunc(num(1)) * 60 + Math.trunc(num(2));
      if (total < 0) throw new CellError('#NUM!');
      return (total % 86400) / 86400;
    }
    if (['ISBLANK', 'ISNUMBER', 'ISTEXT'].includes(name)
      && args.length === 1) {
      const value = scalar(0);
      if (name === 'ISBLANK') {
        return value === null || value === undefined || value === '';
      }
      if (name === 'ISNUMBER') {
        return typeof value === 'number' || value instanceof Date;
      }
      return typeof value === 'string';
    }
    if ((name === 'SEARCH' || name === 'FIND')
      && args.length >= 2 && args.length <= 3) {
      const needle = valueToText(scalar(0));
      const haystack = valueToText(scalar(1));
      const start = args.length === 3 ? Math.trunc(num(2)) : 1;
      if (start < 1 || start > haystack.length + 1) {
        throw new CellError('#VALUE!');
      }
      if (name === 'SEARCH') {
        const match = new RegExp(wildcardRegex(needle), 'is')
          .exec(haystack.slice(start - 1));
        if (!match) throw new CellError('#VALUE!');
        return start + match.index;
      }
      const found = haystack.indexOf(needle, start - 1);
      if (found < 0) throw new CellError('#VALUE!');
      return found + 1;
    }
    if (['COUNTIF', 'COUNTIFS', 'SUMIF', 'SUMIFS', 'AVERAGEIF',
      'AVERAGEIFS', 'MAXIFS', 'MINIFS'].includes(name)) {
      return this.criteriaCall(name, args, sheetIdx);
    }
    if (['VLOOKUP', 'HLOOKUP', 'INDEX', 'MATCH', 'XLOOKUP']
        .includes(name)) {
      return this.lookupCall(name, args, sheetIdx);
    }
    if (['MEDIAN', 'LARGE', 'SMALL', 'COUNTBLANK', 'SUMPRODUCT']
        .includes(name)) {
      return this.statsCall(name, args, sheetIdx);
    }
    if (['TEXTJOIN', 'SUBSTITUTE', 'REPT', 'EXACT', 'PROPER',
      'VALUE'].includes(name)) {
      return this.textCall(name, args, sheetIdx);
    }
    if (['EDATE', 'EOMONTH', 'WEEKDAY', 'DATEVALUE'].includes(name)) {
      return this.dateCall(name, args, sheetIdx);
    }
    throw new CellError('#NAME?');
  }
}

/** Computed value per filled cell, per sheet. Errors are code strings. */
export function evaluateWorkbook(wb) {
  const book = normalizeWorkbook(wb);
  const ev = new Evaluator(book);
  return book.sheets.map((sheet, idx) => {
    const values = {};
    for (const ref of Object.keys(sheet.cells)) {
      try {
        values[ref] = ev.cellValue(idx, ref);
      } catch (err) {
        values[ref] = err instanceof CellError ? err.code : '#VALUE!';
      }
    }
    return values;
  });
}

// --------------------------------------------------------------- formatting
function indianGroup(intPart) {
  if (intPart.length <= 3) return intPart;
  let head = intPart.slice(0, -3);
  const tail = intPart.slice(-3);
  const parts = [];
  while (head.length > 2) { parts.unshift(head.slice(-2)); head = head.slice(0, -2); }
  if (head) parts.unshift(head);
  return [...parts, tail].join(',');
}

function grouped(value) {
  const text = Math.abs(value).toFixed(2);
  const [intPart, frac] = text.split('.');
  return `${value < 0 ? '-' : ''}${indianGroup(intPart)}.${frac}`;
}

export function formatValue(value, fmt = 'general') {
  if (value === null || value === undefined) return '';
  if (typeof value === 'string' && value.startsWith('#')) return value;
  if (fmt === 'date') {
    let v = value;
    if (typeof v === 'string' && DATE_RE.test(v.trim())) v = literal(v);
    if (v instanceof Date) {
      return v.toLocaleDateString('en-GB', {
        day: '2-digit', month: 'short', year: 'numeric', timeZone: 'UTC',
      });
    }
    return valueToText(value);
  }
  if (['number', 'currency', 'percent'].includes(fmt)) {
    let num;
    try { num = toNumber(value); } catch { return valueToText(value); }
    if (fmt === 'currency') return `${num < 0 ? '-' : ''}₹${grouped(Math.abs(num))}`;
    if (fmt === 'percent') return `${(num * 100).toFixed(2)}%`;
    return grouped(num);
  }
  if (typeof value === 'number' && !Number.isInteger(value)) {
    return String(Math.round(value * 1e10) / 1e10);
  }
  return valueToText(value);
}

// --------------------------------------------------------- structural edits
const REF_TOKEN_RE = /"(?:[^"]|"")*"|'(?:[^']|'')+'!|[A-Za-z_][A-Za-z0-9_.]*!|(\$?[A-Za-z]{1,3}\$?\d{1,7})(?!\()/g;

export function rewriteFormula(formula, fn) {
  if (!formula.startsWith('=')) return formula;
  return formula.replace(REF_TOKEN_RE, (whole, ref) => (ref ? fn(ref) : whole));
}

function shiftRef(ref, { dRow = 0, dCol = 0, rowAt = null, colAt = null,
  deleteRow = null, deleteCol = null, relativeOnly = false } = {}) {
  const m = REF_RE.exec(ref);
  const [, colAbs, letters, rowAbs, digits] = m;
  let row = Number(digits);
  let col = lettersToCol(letters);
  if (deleteRow !== null && row === deleteRow) return '#REF!';
  if (deleteCol !== null && col === deleteCol) return '#REF!';
  if (relativeOnly) {
    if (!rowAbs) row += dRow;
    if (!colAbs) col += dCol;
  } else {
    if (rowAt !== null && row >= rowAt) row += dRow;
    if (colAt !== null && col >= colAt) col += dCol;
    if (deleteRow !== null && row > deleteRow) row -= 1;
    if (deleteCol !== null && col > deleteCol) col -= 1;
  }
  if (row < 1 || col < 1 || row > MAX_ROWS || col > MAX_COLS) return '#REF!';
  return `${colAbs}${colToLetters(col)}${rowAbs}${row}`;
}

function structural(wb, sheetIdx, opts) {
  const book = normalizeWorkbook(JSON.parse(JSON.stringify(wb)));
  const sheet = book.sheets[sheetIdx];
  const moved = (row, col) => {
    let r = row; let c = col;
    if (opts.deleteRow) {
      if (r === opts.deleteRow) return null;
      if (r > opts.deleteRow) r -= 1;
    }
    if (opts.deleteCol) {
      if (c === opts.deleteCol) return null;
      if (c > opts.deleteCol) c -= 1;
    }
    if (opts.insertRow && r >= opts.insertRow) r += 1;
    if (opts.insertCol && c >= opts.insertCol) c += 1;
    return { row: r, col: c };
  };
  const movedRange = (area) => {
    // A range after the edit: follows its cells, shrinks when an
    // edge row/column is deleted, null when wholly deleted.
    const [start, end] = area.split(':');
    const a0 = parseRef(start); const b0 = parseRef(end || start);
    const a = moved(a0.row, a0.col); const b = moved(b0.row, b0.col);
    if (!a && !b) return null;
    const top = a ? a.row : a0.row;
    const left = a ? a.col : a0.col;
    let bottom; let right;
    if (b) { bottom = b.row; right = b.col; } else if (opts.deleteRow) {
      bottom = b0.row - 1; right = b0.col;
    } else { bottom = b0.row; right = b0.col - 1; }
    if (opts.deleteRow && a0.row < opts.deleteRow && opts.deleteRow < b0.row) {
      bottom = b0.row - 1;
    }
    if (opts.deleteCol && a0.col < opts.deleteCol && opts.deleteCol < b0.col) {
      right = b0.col - 1;
    }
    return `${makeRef(top, left)}:${makeRef(bottom, right)}`;
  };
  const rewrite = (raw) => rewriteFormula(raw, (ref) => shiftRef(ref, {
    dRow: opts.insertRow ? 1 : 0, dCol: opts.insertCol ? 1 : 0,
    rowAt: opts.insertRow || null, colAt: opts.insertCol || null,
    deleteRow: opts.deleteRow || null, deleteCol: opts.deleteCol || null,
  }));
  const cells = {};
  for (const [ref, cell] of Object.entries(sheet.cells)) {
    const { row, col } = parseRef(ref);
    const spot = moved(row, col);
    if (spot) cells[makeRef(spot.row, spot.col)] = { ...cell, v: rewrite(cell.v) };
  }
  sheet.cells = cells;
  const widths = {};
  for (const [letters, px] of Object.entries(sheet.col_widths)) {
    const spot = moved(1, lettersToCol(letters));
    if (spot) widths[colToLetters(spot.col)] = px;
  }
  sheet.col_widths = widths;
  sheet.charts = (sheet.charts || []).flatMap((chart) => {
    const range = movedRange(chart.range);
    if (!range) return [];
    const kept = { ...chart, range };
    if (chart.cols) {
      // Picked series columns move with their data (P13).
      const picked = [];
      for (let col of chart.cols) {
        if (opts.deleteCol && col === opts.deleteCol) continue;
        if (opts.deleteCol && col > opts.deleteCol) col -= 1;
        else if (opts.insertCol && col >= opts.insertCol) col += 1;
        picked.push(col);
      }
      if (picked.length) kept.cols = picked;
      else { delete kept.cols; delete kept.multi; }
    }
    return [kept];
  });
  // Saved filter / print areas follow their cells (P12/P13).
  if (sheet.filter) {
    const conditions = [];
    for (const cond of sheet.filter) {
      let { col } = cond;
      if (opts.deleteCol && col === opts.deleteCol) continue;
      if (opts.deleteCol && col > opts.deleteCol) col -= 1;
      else if (opts.insertCol && col >= opts.insertCol) col += 1;
      conditions.push({ ...cond, col });
    }
    sheet.filter = conditions.length ? conditions : null;
  }
  sheet.print_areas = (sheet.print_areas || []).map(movedRange)
    .filter(Boolean);
  sheet.print_area = sheet.print_areas[0] || null;
  // P24-OFFICE: merges, hidden rows/columns and rules follow their
  // cells; a merge shrunk to one cell stops being a merge, and
  // deleting a hidden row/column unhides its neighbour.
  if (sheet.merges) {
    sheet.merges = sheet.merges.map(movedRange).filter((area) => {
      if (!area) return false;
      const { r1, c1, r2, c2 } = rangeBounds(area);
      return r1 !== r2 || c1 !== c2;
    });
  }
  for (const [key, insertAt, deleteAt] of [
    ['hidden_rows', opts.insertRow, opts.deleteRow],
    ['hidden_cols', opts.insertCol, opts.deleteCol]]) {
    if (sheet[key]) {
      sheet[key] = sheet[key].flatMap((n) => {
        if (deleteAt && n === deleteAt) return [];
        let moved = n;
        if (deleteAt && n > deleteAt) moved = n - 1;
        else if (insertAt && n >= insertAt) moved = n + 1;
        return [moved];
      });
    }
  }
  for (const key of ['validations', 'conditional']) {
    if (sheet[key]) {
      sheet[key] = sheet[key].flatMap((rule) => {
        const range = movedRange(rule.range);
        return range ? [{ ...rule, range }] : [];
      });
    }
  }
  if (opts.insertRow && opts.insertRow <= sheet.freeze_rows) sheet.freeze_rows += 1;
  if (opts.insertCol && opts.insertCol <= sheet.freeze_cols) sheet.freeze_cols += 1;
  if (opts.deleteRow && opts.deleteRow <= sheet.freeze_rows) sheet.freeze_rows -= 1;
  if (opts.deleteCol && opts.deleteCol <= sheet.freeze_cols) sheet.freeze_cols -= 1;
  if (opts.insertRow) sheet.rows = Math.min(MAX_ROWS, sheet.rows + 1);
  if (opts.insertCol) sheet.cols = Math.min(MAX_COLS, sheet.cols + 1);
  return normalizeWorkbook(book);
}

export function insertRow(wb, sheetIdx, atRow) {
  return structural(wb, sheetIdx, { insertRow: Math.max(1, atRow) });
}
export function deleteRow(wb, sheetIdx, atRow) {
  return structural(wb, sheetIdx, { deleteRow: Math.max(1, atRow) });
}
export function insertCol(wb, sheetIdx, atCol) {
  return structural(wb, sheetIdx, { insertCol: Math.max(1, atCol) });
}
export function deleteCol(wb, sheetIdx, atCol) {
  return structural(wb, sheetIdx, { deleteCol: Math.max(1, atCol) });
}

/** Copy one cell over a range, adjusting relative references. */
export function fillRange(wb, sheetIdx, sourceRef, targetRange) {
  const book = normalizeWorkbook(JSON.parse(JSON.stringify(wb)));
  const sheet = book.sheets[sheetIdx];
  const src = parseRef(sourceRef);
  const source = sheet.cells[makeRef(src.row, src.col)] || { v: '' };
  const [start, end] = targetRange.split(':');
  const a = parseRef(start);
  const b = parseRef(end || start);
  for (let row = Math.min(a.row, b.row); row <= Math.max(a.row, b.row); row += 1) {
    for (let col = Math.min(a.col, b.col); col <= Math.max(a.col, b.col); col += 1) {
      if (row === src.row && col === src.col) continue;
      // Covered merge cells hold no value of their own (P24-OFFICE).
      const area = mergeAt(sheet, row, col);
      if (area) {
        const top = rangeBounds(area);
        if (top.r1 !== row || top.c1 !== col) continue;
      }
      const raw = rewriteFormula(source.v, (ref) => shiftRef(ref, {
        dRow: row - src.row, dCol: col - src.col, relativeOnly: true,
      }));
      const entry = { v: raw };
      if (source.fmt) entry.fmt = source.fmt;
      if (source.link) entry.link = source.link;
      if (raw === '' && !entry.fmt && !entry.link) delete sheet.cells[makeRef(row, col)];
      else sheet.cells[makeRef(row, col)] = entry;
    }
  }
  return normalizeWorkbook(book);
}

/** Does the saved filter hide this row? Every condition must match
 * (contains, case-insensitive, on the formatted value) — P13. */
export function rowHiddenByFilter(sheet, values, row) {
  for (const cond of sheet.filter || []) {
    const ref = makeRef(row, cond.col);
    const shown = formatValue(values[ref], sheet.cells[ref]?.fmt || 'general');
    if (!shown.toLowerCase().includes(cond.text.toLowerCase())) return true;
  }
  return false;
}


// ------------------------------------------------- P24-OFFICE rules
const OPERATOR_WORDS = {
  equal: 'equal to', not_equal: 'not equal to',
  greater_than: 'greater than', greater_than_or_equal: 'at least',
  less_than: 'less than', less_than_or_equal: 'at most',
  between: 'between', not_between: 'outside',
};
const KIND_WORDS = {
  whole: 'a whole number', decimal: 'a number', date: 'a date',
  time: 'a time', text_length: 'text with a length',
};

export function validationDescription(rule) {
  const values = rule.values || [];
  if (rule.kind === 'list') {
    if (rule.source === 'range') {
      return values[0] ? `one of the values in ${values[0]}`
        : 'one of the listed values';
    }
    const shown = values.slice(0, 12).join(', ');
    return `one of ${shown}${values.length > 12
      ? `, and ${values.length - 12} more` : ''}`;
  }
  if (rule.kind === 'custom') {
    return values[0] ? `a value matching the rule ${values[0]}`
      : 'a value matching its rule';
  }
  const operator = rule.operator || 'equal';
  const words = OPERATOR_WORDS[operator] || operator;
  if (rule.kind === 'text_length') {
    if (['between', 'not_between'].includes(operator)
      && values.length > 1) {
      return `text ${words} ${values[0]} and ${values[1]} characters long`;
    }
    return values[0] ? `text ${words} ${values[0]} characters long`
      : 'text of a set length';
  }
  const base = KIND_WORDS[rule.kind] || 'a value';
  if (['between', 'not_between'].includes(operator)
    && values.length > 1) {
    return `${base} ${words} ${values[0]} and ${values[1]}`;
  }
  return values[0] ? `${base} ${words} ${values[0]}` : base;
}

export function validationAt(sheet, row, col) {
  for (const rule of sheet.validations || []) {
    const { r1, c1, r2, c2 } = rangeBounds(rule.range);
    if (row >= r1 && row <= r2 && col >= c1 && col <= c2) return rule;
  }
  return null;
}

function compareRule(operator, left, right, right2) {
  switch (operator) {
    case 'equal': return left === right;
    case 'not_equal': return left !== right;
    case 'greater_than': return left > right;
    case 'greater_than_or_equal': return left >= right;
    case 'less_than': return left < right;
    case 'less_than_or_equal': return left <= right;
    case 'between': return right <= left && left <= right2;
    case 'not_between': return !(right <= left && left <= right2);
    default: return true;
  }
}

function dateOf(text) {
  const match = /^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(
    String(text || '').trim());
  if (!match) return null;
  const d = new Date(Date.UTC(+match[1], +match[2] - 1, +match[3]));
  return Number.isNaN(d.getTime()) ? null : d.getTime();
}

function timeMinutes(text) {
  const match = /^(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?$/.exec(
    String(text || '').trim());
  if (!match) return null;
  return +match[1] * 60 + +match[2] + (+(match[3] || 0)) / 60;
}

/** [workbook, index of sheet in it] for rule evaluation
 * (mirrors backend _workbook_context). */
function workbookContext(sheet, workbook) {
  const sheets = workbook && Array.isArray(workbook.sheets)
    ? workbook.sheets : null;
  if (!sheets || !sheets.length) {
    return [{ sangam_sheet: 1, active: 0, sheets: [sheet] }, 0];
  }
  const byIdentity = sheets.indexOf(sheet);
  if (byIdentity >= 0) return [workbook, byIdentity];
  const name = String(sheet.name || '').toLowerCase();
  const byName = sheets.findIndex(
    (s) => String(s.name || '').toLowerCase() === name);
  if (byName >= 0) return [workbook, byName];
  return [{ sangam_sheet: 1, active: 0,
    sheets: [sheet, ...sheets] }, 0];
}

export function listOptions(sheet, rule, workbook = null) {
  if (rule.source !== 'range' || !rule.values?.length) {
    return [...(rule.values || [])];
  }
  // Choices read live from the named cells, on the sheet the
  // source names (P28-OFFICE — the prefix used to be stripped
  // and the wrong sheet read). An unfound source sheet yields
  // no choices, so the rule never blocks on a guess. Formula
  // cells contribute their result.
  const [sheetName, range] = parseListSource(rule.values[0]);
  if (!range) return [];
  const [wb, sheetIdx] = workbookContext(sheet, workbook);
  let sourceIdx = sheetIdx;
  if (sheetName && sheetName.toLowerCase()
      !== String(sheet.name || '').toLowerCase()) {
    sourceIdx = wb.sheets.findIndex(
      (s) => String(s.name || '').toLowerCase()
        === sheetName.toLowerCase());
    if (sourceIdx < 0) return [];
  }
  const source = wb.sheets[sourceIdx];
  const { r1, c1, r2, c2 } = rangeBounds(range);
  const ev = new Evaluator(wb);
  const found = [];
  for (const ref of Object.keys(source.cells || {})) {
    let row; let col;
    try { ({ row, col } = parseRef(ref)); } catch { continue; }
    if (row < r1 || row > r2 || col < c1 || col > c2) continue;
    let text = '';
    try { text = valueToText(ev.cellValue(sourceIdx, ref)); }
    catch { continue; }
    if (text) found.push([row, col, text]);
  }
  found.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  return found.slice(0, 100).map(([, , text]) => text);
}

function shiftRuleFormula(formula, rule, row, col) {
  const { r1, c1 } = rangeBounds(rule.range);
  const text = formula.startsWith('=') ? formula : `=${formula}`;
  return rewriteFormula(text, (ref) => shiftRef(ref, {
    dRow: row - r1, dCol: col - c1, relativeOnly: true,
  }));
}

/** One checking-rule bound as a comparable value, or null when
 * unreadable (P28-OFFICE): a literal reads as itself, anything
 * else is an expression evaluated live. */
function validationBound(kind, text, rule, row, col, wb, sheetIdx) {
  if (['whole', 'decimal', 'text_length'].includes(kind)) {
    const number = aggNumber(text);
    if (number !== null) return number;
  } else if (kind === 'date') {
    const when = dateOf(text);
    if (when !== null) return when;
  } else if (kind === 'time') {
    const minutes = timeMinutes(text);
    if (minutes !== null) return minutes;
  }
  let result;
  try {
    const shifted = shiftRuleFormula(text, rule, row, col);
    result = new Evaluator(wb).nodeAt(
      new Parser(tokenize(shifted.slice(1))).parse(),
      sheetIdx, row, col);
  } catch { return null; }
  if (['whole', 'decimal', 'text_length'].includes(kind)) {
    return aggNumber(result);
  }
  if (kind === 'date') {
    if (result instanceof Date) return result.getTime();
    if (typeof result === 'string') return dateOf(result);
    const number = aggNumber(result);
    return number !== null && number > 20000
      ? Date.UTC(1899, 11, 30) + Math.trunc(number) * 86400000
      : null;
  }
  if (result instanceof Date) {
    if (!result.getUTCHours() && !result.getUTCMinutes()
      && !result.getUTCSeconds()) return 0; // a plain date
    return result.getHours() * 60 + result.getMinutes()
      + result.getSeconds() / 60;
  }
  if (typeof result === 'string') return timeMinutes(result);
  const number = aggNumber(result);
  return number !== null && number >= 0 && number < 1
    ? number * 24 * 60 : null;
}

function validationProblem(sheet, ref, raw, workbook) {
  const text = String(raw || '').trim();
  if (text.startsWith('=')) return null;
  const { row, col } = parseRef(ref);
  const rule = validationAt(sheet, row, col);
  if (!rule) return null;
  if (!text) {
    return rule.allow_blank === false
      ? `${makeRef(row, col)} cannot be left empty — it must be `
        + `${validationDescription(rule)}.`
      : null;
  }
  const values = rule.values || [];
  const operator = rule.operator || 'equal';
  const [wb, sheetIdx] = workbookContext(sheet, workbook);
  let ok = null;
  if (rule.kind === 'list') {
    const options = listOptions(sheet, rule, workbook);
    ok = options.length
      ? options.some((o) => o.toLowerCase() === text.toLowerCase())
      : null;
  } else if (rule.kind === 'custom' && values.length) {
    const probe = JSON.parse(JSON.stringify(sheet));
    probe.cells[makeRef(row, col)] = { v: text };
    const sheets = [...wb.sheets];
    sheets[sheetIdx] = probe;
    try {
      const ev = new Evaluator({ ...wb, sheets });
      const shifted = shiftRuleFormula(values[0], rule, row, col);
      ok = toBool(ev.nodeAt(new Parser(tokenize(shifted.slice(1)))
        .parse(), sheetIdx, row, col));
    } catch { ok = null; }
  } else {
    const { kind } = rule;
    let left;
    if (kind === 'whole' || kind === 'decimal') {
      left = aggNumber(text);
      if (left !== null && kind === 'whole'
        && !Number.isInteger(left)) left = null;
    } else if (kind === 'date') left = dateOf(text);
    else if (kind === 'time') left = timeMinutes(text);
    else left = text.length;
    if (left === null) {
      ok = false;
    } else if (!values.length) {
      ok = true;
    } else {
      const wanted = ['between', 'not_between'].includes(operator)
        ? 2 : 1;
      const bounds = values.slice(0, wanted).map((value) =>
        validationBound(kind, value, rule, row, col, wb, sheetIdx));
      ok = bounds.length < wanted
        || bounds.some((bound) => bound === null)
        ? null
        : compareRule(operator, left, bounds[0], bounds[1]);
    }
  }
  if (ok !== false) return null;
  let message = `${makeRef(row, col)} must be `
    + `${validationDescription(rule)}.`;
  if (rule.error && !message.includes(rule.error)) {
    message += ` ${rule.error}`;
  }
  return message;
}

/** None when the typed value satisfies the cell's rule, else a
 * plain-language message and the value is not saved. A
 * warn-but-allow rule never blocks (see validationWarning);
 * workbook lets choices and bounds read other sheets. Mirrors
 * backend validation_check. */
export function validationCheck(sheet, ref, raw, workbook = null) {
  const { row, col } = parseRef(ref);
  const rule = validationAt(sheet, row, col);
  if (rule && ['warning', 'information'].includes(
    rule.error_style)) return null;
  return validationProblem(sheet, ref, raw, workbook);
}

/** The warning for a value breaking a warn-but-allow rule: the
 * value is saved and this message shown (P28-OFFICE). */
export function validationWarning(sheet, ref, raw, workbook = null) {
  const { row, col } = parseRef(ref);
  const rule = validationAt(sheet, row, col);
  if (!rule || !['warning', 'information'].includes(
    rule.error_style)) return null;
  return validationProblem(sheet, ref, raw, workbook);
}

function conditionalMatch(sheet, values, rule, row, col, ev,
  sheetIdx = 0) {
  const ref = makeRef(row, col);
  const value = values[ref];
  if (rule.kind === 'duplicate' || rule.kind === 'unique') {
    if (value === null || value === undefined || value === '') {
      return false;
    }
    const { r1, c1, r2, c2 } = rangeBounds(rule.range);
    let seen = 0;
    for (let r = r1; r <= r2; r += 1) {
      for (let c = c1; c <= c2; c += 1) {
        const other = values[makeRef(r, c)];
        if (other !== null && other !== undefined && other !== ''
          && valueToText(other).toLowerCase()
            === valueToText(value).toLowerCase()) seen += 1;
      }
    }
    return rule.kind === 'duplicate' ? seen > 1 : seen === 1;
  }
  if (rule.kind === 'text') {
    const text = valueToText(value).toLowerCase();
    const needle = String(rule.values[0] || '').toLowerCase();
    switch (rule.operator || 'contains') {
      case 'contains': return text.includes(needle);
      case 'not_contains': return !text.includes(needle);
      case 'begins_with': return text.startsWith(needle);
      case 'ends_with': return text.endsWith(needle);
      default: return false;
    }
  }
  if (rule.kind === 'formula') {
    if (!rule.values.length) return false;
    try {
      const shifted = shiftRuleFormula(rule.values[0], rule, row, col);
      return toBool(ev.nodeAt(new Parser(tokenize(shifted.slice(1)))
        .parse(), sheetIdx, row, col));
    } catch { return false; }
  }
  if (value === null || value === undefined || value === '') {
    return false;
  }
  const bounds = [];
  for (const bound of rule.values.slice(0, 2)) {
    const text = String(bound).trim();
    if (text.length >= 2 && text.startsWith('"')
      && text.endsWith('"')) {
      bounds.push(text.slice(1, -1).replace(/""/g, '"'));
    } else if (aggNumber(text) !== null) bounds.push(aggNumber(text));
    else if (dateOf(text) !== null) bounds.push(new Date(dateOf(text)));
    else {
      try {
        const shifted = shiftRuleFormula(text, rule, row, col);
        bounds.push(ev.nodeAt(new Parser(tokenize(shifted.slice(1)))
          .parse(), sheetIdx, row, col));
      } catch { return false; }
    }
  }
  if (!bounds.length) return false;
  let left = value;
  let right = bounds;
  if (bounds.every((b) => typeof b === 'number')) {
    left = aggNumber(value);
    if (left === null) return false;
  } else if (bounds.every((b) => b instanceof Date)) {
    left = value instanceof Date ? value.getTime() : dateOf(value);
    if (left === null) return false;
    right = bounds.map((b) => b.getTime());
  } else {
    left = valueToText(value).toLowerCase();
    right = bounds.map((b) => valueToText(b).toLowerCase());
  }
  return compareRule(rule.operator || 'equal', left, right[0], right[1]);
}

function boundWords(bound) {
  switch (bound?.type) {
    case 'min': return 'the lowest value';
    case 'max': return 'the highest value';
    case 'percent': return `${bound.value}% of the span`;
    case 'percentile': return `the ${bound.value} percentile`;
    case 'formula': return `=${bound.value}`;
    default: return String(bound?.value || '');
  }
}

/** A highlight rule in plain words, for the status line. */
export function conditionalDescription(rule) {
  const where = ` on ${rule.range}`;
  switch (rule.kind) {
    case 'colour_scale': {
      const stops = rule.stops || [];
      return stops.length >= 2
        ? `a colour scale from ${boundWords(stops[0])} to `
          + `${boundWords(stops[stops.length - 1])}${where}`
        : `a colour scale${where}`;
    }
    case 'data_bar':
      return rule.min && rule.max
        ? `data bars from ${boundWords(rule.min)} to `
          + `${boundWords(rule.max)}${where}`
        : `data bars${where}`;
    case 'icon_set': {
      const name = String(rule.icon_set || '').toLowerCase();
      const label = name.includes('traffic') ? 'traffic-light icons'
        : name.includes('arrow') ? 'arrow icons'
          : name.includes('flag') ? 'flag icons'
            : name.includes('star') ? 'star icons'
              : /rating|quarter|box/.test(name) ? 'rating icons'
                : 'icons';
      return `${label}${where}`;
    }
    case 'top10': {
      const side = rule.bottom ? 'bottom' : 'top';
      const amount = rule.percent ? `${rule.rank}%` : rule.rank;
      return `the ${side} ${amount} highlighted${where}`;
    }
    case 'average': {
      const side = rule.above ? 'above' : 'below';
      const equal = rule.equal ? ' or equal to' : '';
      return `values ${side}${equal} average highlighted${where}`;
    }
    case 'duplicate':
    case 'unique': return `${rule.kind} values highlighted${where}`;
    case 'cell_is': {
      const shown = (rule.values || []).map((v) => (
        v.length >= 2 && v.startsWith('"') && v.endsWith('"')
          ? v.slice(1, -1).replace(/""/g, '"') : v));
      if (!shown.length) return `a highlight rule${where}`;
      const words = OPERATOR_WORDS[rule.operator || 'equal']
        || 'equal to';
      return ['between', 'not_between'].includes(rule.operator)
        && shown.length > 1
        ? `values ${words} ${shown[0]} and ${shown[1]} highlighted${where}`
        : `values ${words} ${shown[0]} highlighted${where}`;
    }
    case 'text': {
      if (!rule.values?.length) return `a highlight rule${where}`;
      const words = { contains: 'containing',
        not_contains: 'not containing',
        begins_with: 'beginning with',
        ends_with: 'ending with' }[rule.operator || 'contains']
        || 'containing';
      return `text ${words} “${rule.values[0]}” highlighted${where}`;
    }
    case 'formula': return rule.values?.[0]
      ? `cells where ${rule.values[0]} is true highlighted${where}`
      : `a formula highlight rule${where}`;
    default: return `a highlight rule${where}`;
  }
}

function percentile(sorted, percent) {
  if (!sorted.length) return 0;
  const rank = Math.max(0, Math.min(100, percent)) / 100
    * (sorted.length - 1);
  const low = Math.floor(rank);
  const high = Math.min(low + 1, sorted.length - 1);
  return sorted[low] + (sorted[high] - sorted[low]) * (rank - low);
}

function cfvoValue(bound, numbers, rule, ev, sheetIdx = 0) {
  if (!numbers.length) return null;
  const min = Math.min(...numbers);
  const max = Math.max(...numbers);
  switch (bound.type) {
    case 'min': return min;
    case 'max': return max;
    case 'num': return aggNumber(bound.value);
    case 'percent': {
      const p = aggNumber(bound.value);
      return p === null ? null : min + (p / 100) * (max - min);
    }
    case 'percentile': {
      const p = aggNumber(bound.value);
      return p === null ? null
        : percentile([...numbers].sort((a, b) => a - b), p);
    }
    default: {
      try {
        const { r1, c1 } = rangeBounds(rule.range);
        const shifted = shiftRuleFormula(bound.value || '', rule,
          r1, c1);
        return aggNumber(ev.nodeAt(new Parser(tokenize(
          shifted.slice(1))).parse(), sheetIdx, r1, c1));
      } catch { return null; }
    }
  }
}

function blend(a, b, fraction) {
  const f = Math.max(0, Math.min(1, fraction));
  let out = '#';
  for (const i of [1, 3, 5]) {
    const ca = parseInt(a.slice(i, i + 2), 16);
    const cb = parseInt(b.slice(i, i + 2), 16);
    out += Math.round(ca + (cb - ca) * f).toString(16)
      .padStart(2, '0');
  }
  return out;
}

/** ref -> style for the P25 kinds, evaluated over the whole range
 * (mirrors backend _graded_styles). */
function gradedStyles(rule, values, ev, sheetIdx = 0) {
  const { r1, c1, r2, c2 } = rangeBounds(rule.range);
  const pairs = [];
  for (let row = r1; row <= r2; row += 1) {
    for (let col = c1; col <= c2; col += 1) {
      const ref = makeRef(row, col);
      const number = aggNumber(values[ref]);
      if (number !== null && Number.isFinite(number)) {
        pairs.push([ref, number]);
      }
    }
  }
  if (!pairs.length) return {};
  const numbers = pairs.map(([, n]) => n);
  const out = {};
  const plain = () => Object.fromEntries(
    ['fill', 'font', 'bold', 'italic']
      .filter((k) => rule[k] !== undefined)
      .map((k) => [k, rule[k]]));
  if (rule.kind === 'colour_scale') {
    const stops = rule.stops.map((stop) => [
      cfvoValue(stop, numbers, rule, ev, sheetIdx), stop.colour]);
    if (stops.some(([at]) => at === null)) return {};
    for (const [ref, number] of pairs) {
      let colour = stops[stops.length - 1][1];
      if (number <= stops[0][0]) colour = stops[0][1];
      else if (number < stops[stops.length - 1][0]) {
        for (let i = 0; i + 1 < stops.length; i += 1) {
          const [atA, colourA] = stops[i];
          const [atB, colourB] = stops[i + 1];
          if (atA <= number && number <= atB) {
            colour = blend(colourA, colourB,
              atB === atA ? 0 : (number - atA) / (atB - atA));
            break;
          }
        }
      }
      out[ref] = { fill: colour };
    }
  } else if (rule.kind === 'data_bar') {
    const low = cfvoValue(rule.min, numbers, rule, ev, sheetIdx);
    const high = cfvoValue(rule.max, numbers, rule, ev, sheetIdx);
    if (low === null || high === null || high === low) return {};
    // Axis (P29-OFFICE): 'middle' always grows bars either way
    // from a middle line; 'automatic' only when the span
    // crosses zero; no axis named grows from the left.
    const middle = rule.axis_position === 'middle'
      || (rule.axis_position === 'automatic' && low < 0 && high > 0);
    for (const [ref, number] of pairs) {
      let fraction;
      if (middle) {
        fraction = number >= 0
          ? (high > 0 ? Math.max(0, Math.min(1, number / high)) : 1)
          : (low < 0
            ? Math.max(-1, Math.min(0, number / Math.abs(low))) : -1);
      } else {
        fraction = Math.max(0, Math.min(1,
          (number - low) / (high - low)));
      }
      const bar = {
        fraction,
        colour: number < 0 && rule.negative_colour
          ? rule.negative_colour : rule.colour,
      };
      if (middle) {
        bar.axis = 'middle';
        if (rule.axis_colour) bar.axis_colour = rule.axis_colour;
      }
      if (rule.gradient) bar.gradient = true;
      for (const key of ['min_length', 'max_length']) {
        if (rule[key] !== undefined) bar[key] = rule[key];
      }
      if (rule.show_value === false) bar.show_value = false;
      out[ref] = { bar };
    }
  } else if (rule.kind === 'icon_set') {
    const thresholds = rule.thresholds.map(
      (t) => cfvoValue(t, numbers, rule, ev, sheetIdx));
    if (thresholds.some((at) => at === null)) return {};
    const count = thresholds.length;
    for (const [ref, number] of pairs) {
      let index = 0;
      thresholds.slice(1).forEach((at, i) => {
        if (number > at || (rule.thresholds[i + 1].gte !== false
          && number === at)) index += 1;
      });
      if (rule.reverse) index = count - 1 - index;
      out[ref] = {
        icon: {
          set: rule.icon_set, index, count,
          show_value: rule.show_value !== false,
        },
      };
    }
  } else if (rule.kind === 'top10') {
    const ordered = [...numbers].sort(
      (a, b) => (rule.bottom ? a - b : b - a));
    const wanted = rule.percent
      ? Math.max(1, Math.floor((rule.rank / 100) * ordered.length))
      : Math.min(rule.rank, ordered.length);
    const cut = ordered[wanted - 1];
    for (const [ref, number] of pairs) {
      if (rule.bottom ? number <= cut : number >= cut) {
        out[ref] = plain();
      }
    }
  } else if (rule.kind === 'average') {
    const mean = numbers.reduce((a, b) => a + b, 0) / numbers.length;
    let threshold = mean;
    if (rule.std_dev) {
      const variance = numbers.reduce(
        (a, n) => a + (n - mean) ** 2, 0) / numbers.length;
      const offset = rule.std_dev * Math.sqrt(variance);
      threshold = rule.above ? mean + offset : mean - offset;
    }
    for (const [ref, number] of pairs) {
      const hit = rule.above
        ? number > threshold || (rule.equal && number === threshold)
        : number < threshold || (rule.equal && number === threshold);
      if (hit) out[ref] = plain();
    }
  }
  return out;
}

/** ref -> {fill, font, bold, italic, bar, icon} for cells a
 * conditional rule
 * lights up; first matching rule wins per property. */
export function conditionalStyles(sheet, values, workbook = null) {
  const rules = sheet.conditional || [];
  if (!rules.length) return {};
  const [wb, sheetIdx] = workbookContext(sheet, workbook);
  const ev = new Evaluator(wb);
  const styles = {};
  const stopped = new Set();
  const merge = (ref, style) => {
    if (stopped.has(ref)) return;
    const target = styles[ref] ||= {};
    for (const [key, value] of Object.entries(style)) {
      if (target[key] === undefined) target[key] = value;
    }
  };
  for (const rule of rules) {
    const { r1, c1, r2, c2 } = rangeBounds(rule.range);
    if ((r2 - r1 + 1) * (c2 - c1 + 1) > MAX_RANGE_CELLS) continue;
    const matched = [];
    if (['colour_scale', 'data_bar', 'icon_set', 'top10',
      'average'].includes(rule.kind)) {
      for (const [ref, style] of Object.entries(
        gradedStyles(rule, values, ev, sheetIdx))) {
        if (!stopped.has(ref)) matched.push(ref);
        merge(ref, style);
      }
    } else {
      for (let row = r1; row <= r2; row += 1) {
        for (let col = c1; col <= c2; col += 1) {
          const ref = makeRef(row, col);
          if (stopped.has(ref)) continue;
          if (!conditionalMatch(sheet, values, rule, row, col, ev,
            sheetIdx)) {
            continue;
          }
          matched.push(ref);
          merge(ref, Object.fromEntries(
            ['fill', 'font', 'bold', 'italic']
              .filter((k) => rule[k] !== undefined)
              .map((k) => [k, rule[k]])));
        }
      }
    }
    // Stop-if-true (P28-OFFICE): no lower rule applies there.
    if (rule.stop_if_true) {
      for (const ref of matched) stopped.add(ref);
    }
  }
  return Object.fromEntries(Object.entries(styles)
    .filter(([, style]) => Object.keys(style).length));
}

export function conditionalStyle(sheet, values, ref, workbook = null) {
  return conditionalStyles(sheet, values, workbook)[ref] || {};
}

// P26/P27-OFFICE authoring: every highlight kind can be authored
// (P27 closed formula and icon-set; mirrors the backend). A
// formula is written for the range's first cell and moves with
// each checked cell; icon thresholds are plain splits. Imported
// detail beyond the form stays uneditable, never flattened.
export const AUTHORABLE_CONDITIONAL_KINDS = ['cell_is', 'text',
  'formula', 'duplicate', 'unique', 'top10', 'average',
  'colour_scale', 'data_bar', 'icon_set'];
export const ICON_SETS = ['3TrafficLights1', '3TrafficLights2',
  '3Arrows', '3ArrowsGray', '3Flags', '3Signs', '3Symbols',
  '3Symbols2', '4TrafficLights', '4Arrows', '4ArrowsGray',
  '4Rating', '4RedToBlack', '5Arrows', '5ArrowsGray',
  '5Quarters', '5Rating', '3Stars', '3Triangles', '5Boxes'];
const KNOWN_FUNCTIONS = new Set(['IF', 'IFERROR', 'ISERROR',
  'ROW', 'COLUMN', 'SUM', 'AVERAGE', 'MIN', 'MAX', 'COUNT',
  'COUNTA', 'AND', 'OR', 'CONCAT', 'NOT', 'ROUND', 'ABS', 'SQRT',
  'POWER', 'MOD', 'INT', 'LEN', 'UPPER', 'LOWER', 'TRIM', 'LEFT',
  'RIGHT', 'MID', 'DATE', 'YEAR', 'MONTH', 'DAY', 'TODAY',
  'NOW', 'TIME', 'ISBLANK', 'ISNUMBER', 'ISTEXT', 'SEARCH',
  'FIND', 'IFNA', 'ISNA', 'COUNTIF', 'COUNTIFS', 'SUMIF',
  'SUMIFS', 'AVERAGEIF', 'AVERAGEIFS', 'MAXIFS', 'MINIFS',
  'VLOOKUP', 'HLOOKUP', 'INDEX', 'MATCH', 'XLOOKUP', 'MEDIAN',
  'LARGE', 'SMALL', 'COUNTBLANK', 'SUMPRODUCT', 'TEXTJOIN',
  'SUBSTITUTE', 'REPT', 'EXACT', 'PROPER', 'VALUE', 'EDATE',
  'EOMONTH', 'WEEKDAY', 'DATEVALUE']);

/** [stored formula, null] or [null, plain error]; the stored
 * form drops the leading "=", as imported rules carry it. */
function authoredFormula(raw) {
  let text = String(raw || '').trim();
  if (text.startsWith('=')) text = text.slice(1).trim();
  if (!text) {
    return [null, 'Type a formula, like =MOD(ROW(),2)=0 for '
      + 'banded rows.'];
  }
  if (text.length > 500) {
    return [null, 'That formula is too long for a rule — '
      + 'shorten it and try again.'];
  }
  let node;
  try {
    node = new Parser(tokenize(text)).parse();
  } catch {
    return [null, 'That formula could not be read — check it '
      + 'and try again. Write it for the first cell of the '
      + 'range; other cells adjust.'];
  }
  const stack = [node];
  while (stack.length) {
    const item = stack.pop();
    if (!item || typeof item !== 'object') continue;
    if (item.k === 'call' && !KNOWN_FUNCTIONS.has(item.name)) {
      return [null, `Sangam does not know the ${item.name} `
        + 'function yet, so that rule would never match — use '
        + 'a simpler formula.'];
    }
    for (const part of Object.values(item)) {
      if (Array.isArray(part)) stack.push(...part);
      else if (part && typeof part === 'object') stack.push(part);
    }
  }
  return [text, null];
}

const numText = (value) => (Number.isInteger(value)
  ? String(value) : String(value));

function authoredValue(text) {
  const date = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text);
  const realDate = date && dateOf(text) !== null
    && new Date(dateOf(text)).toISOString().slice(0, 10) === text;
  return aggNumber(text) !== null || realDate
    ? text : `"${text.replace(/"/g, '""')}"`;
}

/** One colour-scale stop / data-bar bound from the editor
 * (P29-OFFICE): [bound, null] or [null, plain error]. */
function authoredBound(kind, value, label) {
  if (!CFVO_TYPES.includes(kind)) {
    return [null, `Choose how the ${label} is measured: lowest `
      + 'value, highest value, a number, percent of the span, '
      + 'percentile or a formula.'];
  }
  if (kind === 'min' || kind === 'max') return [{ type: kind }, null];
  const text = String(value ?? '').trim();
  if (kind === 'formula') {
    if (!text) {
      return [null, `Type a formula for the ${label}, like =$D$2/2.`];
    }
    const [stored, error] = authoredFormula(text);
    return error ? [null, error]
      : [{ type: 'formula', value: stored }, null];
  }
  if (!text) return [null, `Type a value for the ${label}.`];
  const number = aggNumber(text);
  if (number === null) {
    return [null, `The ${label} must be a number.`];
  }
  if ((kind === 'percent' || kind === 'percentile')
    && (number < 0 || number > 100)) {
    return [null, `A percent or percentile for the ${label} `
      + 'runs from 0 to 100.'];
  }
  return [{ type: kind, value: numText(number) }, null];
}

function boundsIncreasing(bounds) {
  return bounds.every((bound, i) => i === 0
    || bound.type !== bounds[i - 1].type
    || !['num', 'percent', 'percentile'].includes(bound.type)
    || aggNumber(bounds[i - 1].value) < aggNumber(bound.value));
}

/** Build one highlight rule from the simple editor's fields:
 * {rule} or {error} in plain words, never a half-built rule.
 * Mirrors conditional_rule_from_spec in the backend. */
export function buildConditionalRule(spec) {
  if (!spec || typeof spec !== 'object') {
    return { error: 'That rule could not be read.' };
  }
  const { kind } = spec;
  if (!AUTHORABLE_CONDITIONAL_KINDS.includes(kind)) {
    return { error: 'That kind of rule is not offered in the '
      + 'simple editor — imported rules of that kind keep '
      + 'working and can be deleted.' };
  }
  const range = cleanRange(spec.range);
  if (!range) {
    return { error: 'Type a range like A1:A20 for the cells '
      + 'this rule covers.' };
  }
  const { r1, c1, r2, c2 } = rangeBounds(range);
  if ((r2 - r1 + 1) * (c2 - c1 + 1) > MAX_RANGE_CELLS) {
    return { error: 'That range covers more than 10,000 cells '
      + '— choose a smaller range so the rule can be checked '
      + 'live.' };
  }
  const rule = { range, kind, values: [] };
  if (spec.stopIfTrue === true) rule.stop_if_true = true;
  if (kind === 'cell_is') {
    if (!RULE_OPERATORS.includes(spec.operator)) {
      return { error: 'Choose how the value is compared.' };
    }
    const value = String(spec.value || '').trim();
    if (!value) return { error: 'Type the value to compare with.' };
    rule.operator = spec.operator;
    // A value typed with '=' is an expression bound (=$B$1,
    // P28-OFFICE), stored without the '='.
    const texts = ['between', 'not_between'].includes(spec.operator)
      ? [value, String(spec.value2 || '').trim()] : [value];
    for (const text of texts) {
      if (!text) return { error: 'Type the second value too.' };
      if (text.startsWith('=')) {
        const [stored, error] = authoredFormula(text);
        if (error) return { error };
        rule.values.push(stored);
      } else {
        rule.values.push(authoredValue(text));
      }
    }
    if (texts.length > 1) {
      const low = aggNumber(texts[0]);
      const high = aggNumber(texts[1]);
      if (low !== null && high !== null && low > high) {
        return { error: 'The first value must be the smaller one.' };
      }
    }
  } else if (kind === 'text') {
    if (!TEXT_OPERATORS.includes(spec.operator)) {
      return { error: 'Choose how the text is matched.' };
    }
    const value = String(spec.value || '').trim();
    if (!value) return { error: 'Type the text to look for.' };
    rule.operator = spec.operator;
    rule.values = [value.slice(0, 500)];
  } else if (kind === 'formula') {
    const [stored, error] = authoredFormula(spec.value);
    if (error) return { error };
    rule.values = [stored];
  } else if (kind === 'icon_set') {
    const name = String(spec.iconSet || '');
    if (!ICON_SETS.includes(name)) {
      return { error: 'Choose an icon set from the list.' };
    }
    if (!['percent', 'num', 'percentile', 'formula']
      .includes(spec.thresholdType)) {
      return { error: 'Choose how the icon thresholds are '
        + 'measured: percent, number, percentile or formula.' };
    }
    const separator = spec.thresholdType === 'formula' ? ';' : ',';
    const parts = Array.isArray(spec.thresholds)
      ? spec.thresholds.map((part) => String(part).trim())
      : String(spec.thresholds || '').split(separator)
        .map((part) => part.trim()).filter(Boolean);
    const count = Number(name[0]);
    if (parts.length !== count) {
      return { error: `That icon set needs ${count} thresholds, `
        + 'smallest first, separated by '
        + (separator === ';' ? 'semicolons.' : 'commas.') };
    }
    if (spec.thresholdType === 'formula') {
      const thresholds = [];
      for (const part of parts) {
        const [stored, error] = authoredFormula(part);
        if (error) return { error };
        thresholds.push({ type: 'formula', value: stored });
      }
      rule.icon_set = name;
      rule.thresholds = thresholds;
      if (spec.reverse === true) rule.reverse = true;
      if (spec.showValue === false) rule.show_value = false;
      return { rule: cleanConditional([rule])[0] };
    }
    const numbers = parts.map(aggNumber);
    if (numbers.some((number) => number === null)) {
      return { error: 'Every icon threshold must be a number.' };
    }
    if (numbers.some((number, i) => i > 0
      && number <= numbers[i - 1])) {
      return { error: 'Icon thresholds must be increasing, '
        + 'smallest first.' };
    }
    if (spec.thresholdType !== 'num'
      && (numbers[0] < 0 || numbers[count - 1] > 100)) {
      return { error: 'Percent and percentile thresholds run '
        + 'from 0 to 100.' };
    }
    rule.icon_set = name;
    rule.thresholds = numbers.map((number) => ({
      type: spec.thresholdType, value: numText(number),
    }));
    if (spec.reverse === true) rule.reverse = true;
    if (spec.showValue === false) rule.show_value = false;
    return { rule: cleanConditional([rule])[0] };
  } else if (kind === 'top10') {
    const rank = typeof spec.rank === 'string'
      && /^\d+$/.test(spec.rank.trim())
      ? Number(spec.rank.trim()) : spec.rank;
    if (!Number.isInteger(rank) || rank < 1) {
      return { error: 'Say how many values to highlight.' };
    }
    if (spec.percent === true && rank > 100) {
      return { error: 'A percent rule can highlight at most '
        + '100 percent.' };
    }
    rule.rank = Math.min(rank, 1000);
    if (spec.percent === true) rule.percent = true;
    if (spec.bottom === true) rule.bottom = true;
  } else if (kind === 'average') {
    rule.above = spec.above !== false;
    if (spec.equal === true) rule.equal = true;
  } else if (kind === 'colour_scale') {
    const low = cleanColour(spec.lowColour);
    const high = cleanColour(spec.highColour);
    const mid = spec.useMid === true
      ? cleanColour(spec.midColour) : null;
    if (!low || !high || (spec.useMid === true && !mid)) {
      return { error: 'Choose a colour for the low and high '
        + 'ends of the scale.' };
    }
    // Each end's bound is authorable (P29-OFFICE); absent bound
    // fields keep the old lowest / 50th percentile / highest.
    const ends = [['low end', spec.lowType || 'min',
      spec.lowValue, low]];
    if (mid) {
      ends.push(['middle', spec.midType || 'percentile',
        spec.midValue === undefined || spec.midValue === ''
          ? '50' : spec.midValue, mid]);
    }
    ends.push(['high end', spec.highType || 'max',
      spec.highValue, high]);
    const stops = [];
    for (const [label, boundKind, boundValue, colour] of ends) {
      const [bound, error] = authoredBound(
        boundKind, boundValue, label);
      if (error) return { error };
      stops.push({ ...bound, colour });
    }
    if (!boundsIncreasing(stops)) {
      return { error: 'The scale bounds must be increasing, '
        + 'low end first — check the values and try again.' };
    }
    rule.stops = stops;
    return { rule: cleanConditional([rule])[0] };
  } else if (kind === 'data_bar') {
    const colour = cleanColour(spec.barColour);
    if (!colour) return { error: 'Choose a colour for the bars.' };
    rule.colour = colour;
    const negative = cleanColour(spec.negativeColour);
    if (negative) rule.negative_colour = negative;
    const bounds = {};
    for (const [key, label, typeKey, valueKey, fallback] of [
      ['min', 'shortest bar', 'barMinType', 'barMinValue', 'min'],
      ['max', 'longest bar', 'barMaxType', 'barMaxValue', 'max']]) {
      const [bound, error] = authoredBound(
        spec[typeKey] || fallback, spec[valueKey], label);
      if (error) return { error };
      bounds[key] = bound;
    }
    if (!boundsIncreasing([bounds.min, bounds.max])) {
      return { error: 'The bar bounds must be increasing, '
        + 'shortest bar first — check the values and try again.' };
    }
    rule.min = bounds.min;
    rule.max = bounds.max;
    if (['middle', 'automatic'].includes(spec.axisPosition)) {
      rule.axis_position = spec.axisPosition;
    } else if (spec.axisPosition
      && spec.axisPosition !== 'none') {
      return { error: 'Choose where the bars start: from the '
        + 'left, from a middle line, or automatically.' };
    }
    if (spec.axisColour) {
      const axisColour = cleanColour(spec.axisColour);
      if (!axisColour) {
        return { error: 'Choose a colour for the middle line.' };
      }
      if (axisColour !== '#000000') rule.axis_colour = axisColour;
    }
    if (spec.gradient === true) rule.gradient = true;
    const lengths = {};
    for (const [key, specKey] of [['min_length', 'minLength'],
      ['max_length', 'maxLength']]) {
      let raw = spec[specKey];
      if (raw === undefined || raw === null || raw === '') continue;
      if (typeof raw === 'string' && /^\d+$/.test(raw.trim())) {
        raw = Number(raw.trim());
      }
      if (!Number.isInteger(raw) || raw < 0 || raw > 100) {
        return { error: 'Bar lengths run from 0 to 100 percent '
          + 'of the cell.' };
      }
      lengths[key] = raw;
    }
    if (lengths.min_length !== undefined
      && lengths.max_length !== undefined
      && lengths.min_length > lengths.max_length) {
      return { error: 'The shortest bar cannot be longer than '
        + 'the longest bar.' };
    }
    Object.assign(rule, lengths);
    if (spec.showValue === false) rule.show_value = false;
    return { rule: cleanConditional([rule])[0] };
  }
  for (const key of ['fill', 'font']) {
    const colour = cleanColour(spec[key]);
    if (colour) rule[key] = colour;
  }
  if (spec.bold === true) rule.bold = true;
  if (spec.italic === true) rule.italic = true;
  if (!['fill', 'font', 'bold', 'italic'].some((k) => rule[k])) {
    return { error: 'Choose a fill colour, a text colour, bold '
      + 'or italic so matching cells stand out.' };
  }
  const cleaned = cleanConditional([rule]);
  return cleaned.length ? { rule: cleaned[0] }
    : { error: 'That rule could not be saved.' };
}

/** The simple editor's fields for a stored rule, or null when the
 * rule is too detailed to edit without losing something (mixed
 * icon thresholds, a bound formula Sangam cannot read, an
 * average with standard deviations). Colour-scale stops and
 * data-bar bounds edit since P29-OFFICE. */
export function conditionalRuleSpec(rule) {
  if (!rule || !AUTHORABLE_CONDITIONAL_KINDS.includes(rule.kind)) {
    return null;
  }
  const spec = { range: rule.range, kind: rule.kind,
    fill: rule.fill || '', font: rule.font || '',
    bold: rule.bold === true, italic: rule.italic === true,
    stopIfTrue: rule.stop_if_true === true };
  const unquote = (v) => (String(v).length >= 2
    && String(v).startsWith('"') && String(v).endsWith('"')
    ? String(v).slice(1, -1).replace(/""/g, '"') : String(v));
  if (rule.kind === 'cell_is') {
    // Literal bounds show as themselves; expression bounds
    // (P28-OFFICE) show with '=' when Sangam knows every
    // function in them, else the rule stays uneditable.
    const shown = (v) => {
      if (aggNumber(unquote(v)) !== null
        || dateOf(unquote(v)) !== null
        || String(v).startsWith('"')) return unquote(v);
      return authoredFormula(`=${v}`)[1] ? null : `=${v}`;
    };
    if (!rule.values?.length) return null;
    const values = rule.values.map(shown);
    if (values.includes(null)) return null;
    spec.operator = rule.operator || 'equal';
    [spec.value, spec.value2 = ''] = values;
  } else if (rule.kind === 'text') {
    spec.operator = rule.operator || 'contains';
    spec.value = rule.values?.[0] || '';
  } else if (rule.kind === 'formula') {
    if (!rule.values?.length) return null;
    spec.value = `=${rule.values[0]}`;
  } else if (rule.kind === 'icon_set') {
    // Plain same-type thresholds fit the form — numbers, or
    // formulas Sangam knows (P28-OFFICE, shown with '=' and
    // separated by semicolons). Mixed types, min/max bounds or
    // strict greater-than bounds stay uneditable.
    const thresholds = rule.thresholds || [];
    const type = thresholds[0]?.type;
    const simple = ICON_SETS.includes(rule.icon_set)
      && ['percent', 'num', 'percentile', 'formula'].includes(type)
      && thresholds.length === Number(rule.icon_set[0])
      && thresholds.every((th) => th.type === type
        && th.gte !== false
        && (type === 'formula'
          ? !authoredFormula(`=${th.value}`)[1]
          : aggNumber(th.value) !== null));
    if (!simple) return null;
    spec.iconSet = rule.icon_set;
    spec.thresholdType = type;
    spec.thresholds = type === 'formula'
      ? thresholds.map((th) => `=${th.value}`).join('; ')
      : thresholds.map((th) => th.value).join(', ');
    spec.reverse = rule.reverse === true;
    spec.showValue = rule.show_value !== false;
  } else if (rule.kind === 'top10') {
    spec.rank = rule.rank;
    spec.percent = rule.percent === true;
    spec.bottom = rule.bottom === true;
  } else if (rule.kind === 'average') {
    if (rule.std_dev) return null;
    spec.above = rule.above !== false;
    spec.equal = rule.equal === true;
  } else if (rule.kind === 'colour_scale') {
    // Custom bounds edit in the form since P29-OFFICE; a bound
    // whose formula Sangam cannot read, or a strict-greater
    // bound, stays uneditable rather than flattened.
    const stops = rule.stops || [];
    const editable = (bound) => bound && bound.gte !== false
      && (['min', 'max'].includes(bound.type)
        || (bound.type === 'formula'
          ? !authoredFormula(`=${bound.value}`)[1]
          : aggNumber(bound.value) !== null));
    if (![2, 3].includes(stops.length)
      || !stops.every(editable)) return null;
    const shown = (bound) => (bound.type === 'formula'
      ? `=${bound.value}` : String(bound.value ?? ''));
    spec.lowColour = stops[0].colour;
    spec.lowType = stops[0].type;
    spec.lowValue = shown(stops[0]);
    spec.useMid = stops.length === 3;
    spec.midColour = stops.length === 3 ? stops[1].colour : '#ffeb84';
    spec.midType = stops.length === 3 ? stops[1].type : 'percentile';
    spec.midValue = stops.length === 3 ? shown(stops[1]) : '50';
    spec.highColour = stops[stops.length - 1].colour;
    spec.highType = stops[stops.length - 1].type;
    spec.highValue = shown(stops[stops.length - 1]);
  } else if (rule.kind === 'data_bar') {
    const editable = (bound) => bound && bound.gte !== false
      && (['min', 'max'].includes(bound.type)
        || (bound.type === 'formula'
          ? !authoredFormula(`=${bound.value}`)[1]
          : aggNumber(bound.value) !== null));
    if (!editable(rule.min) || !editable(rule.max)) return null;
    const shown = (bound) => (bound.type === 'formula'
      ? `=${bound.value}` : String(bound.value ?? ''));
    spec.barColour = rule.colour;
    spec.negativeColour = rule.negative_colour || '';
    spec.barMinType = rule.min.type;
    spec.barMinValue = shown(rule.min);
    spec.barMaxType = rule.max.type;
    spec.barMaxValue = shown(rule.max);
    spec.axisPosition = rule.axis_position || '';
    spec.axisColour = rule.axis_colour || '';
    spec.gradient = rule.gradient === true;
    spec.minLength = rule.min_length ?? '';
    spec.maxLength = rule.max_length ?? '';
    spec.showValue = rule.show_value !== false;
  }
  return spec;
}

/** Add a rule first (so it is not hidden behind an older rule on
 * the same cells) or replace the rule at index, keeping its
 * place. Throws a plain Error at the 100-rule cap. */
export function upsertConditionalRule(wb, sheetIdx, rule,
  index = null) {
  const book = normalizeWorkbook(JSON.parse(JSON.stringify(wb)));
  const sheet = book.sheets[sheetIdx];
  if (!sheet) throw new Error('That sheet does not exist.');
  const cleaned = cleanConditional([rule]);
  if (!cleaned.length) {
    throw new Error('That highlight rule could not be saved.');
  }
  const rules = [...(sheet.conditional || [])];
  if (index === null || index === undefined) {
    if (rules.length >= 100) {
      throw new Error('This sheet already has 100 highlight '
        + 'rules — delete one first.');
    }
    rules.unshift(cleaned[0]);
  } else if (index >= 0 && index < rules.length) {
    rules[index] = cleaned[0];
  } else {
    throw new Error('That highlight rule no longer exists.');
  }
  sheet.conditional = rules;
  return normalizeWorkbook(book);
}

export function deleteConditionalRule(wb, sheetIdx, index) {
  const book = normalizeWorkbook(JSON.parse(JSON.stringify(wb)));
  const sheet = book.sheets[sheetIdx];
  if (!sheet) throw new Error('That sheet does not exist.');
  const rules = [...(sheet.conditional || [])];
  if (!(index >= 0 && index < rules.length)) {
    throw new Error('That highlight rule no longer exists.');
  }
  rules.splice(index, 1);
  if (rules.length) sheet.conditional = rules;
  else delete sheet.conditional;
  return normalizeWorkbook(book);
}

function authoredDate(text) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text);
  if (!match) return null;
  const at = dateOf(text);
  return at !== null
    && new Date(at).toISOString().slice(0, 10) === text
    ? text : null;
}

function authoredTime(text) {
  const match = /^(\d{1,2}):(\d{2})$/.exec(text);
  if (!match) return null;
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  if (hour > 23 || minute > 59) return null;
  return `${String(hour).padStart(2, '0')}:`
    + `${String(minute).padStart(2, '0')}`;
}

/** Build one checking rule from the simple editor's fields
 * (P27-OFFICE): {rule} or {error} in plain words. Mirrors
 * validation_rule_from_spec in the backend. */
export function buildValidationRule(spec) {
  if (!spec || typeof spec !== 'object') {
    return { error: 'That rule could not be read.' };
  }
  const { kind } = spec;
  if (!VALIDATION_KINDS.includes(kind)) {
    return { error: 'Choose what kind of checking rule this is.' };
  }
  const range = cleanRange(spec.range);
  if (!range) {
    return { error: 'Type a range like A1:A20 for the cells '
      + 'this rule covers.' };
  }
  const { r1, c1, r2, c2 } = rangeBounds(range);
  if ((r2 - r1 + 1) * (c2 - c1 + 1) > MAX_RANGE_CELLS) {
    return { error: 'That range covers more than 10,000 cells '
      + '— choose a smaller range so every cell can be checked '
      + 'live.' };
  }
  const rule = { range, kind, values: [] };
  if (kind === 'list') {
    const source = String(spec.sourceRange || '').trim();
    if (source) {
      // Choices may live on another sheet (P28-OFFICE):
      // Lists!A1:A5 or 'My Lists'!A1:A5.
      const [sheetName, cleaned] = parseListSource(source);
      if (!cleaned) {
        return { error: 'Type the cells the choices come from, '
          + 'like D1:D5 on this sheet or Lists!A1:A5 on '
          + 'another sheet.' };
      }
      if (sheetName && Array.isArray(spec.sheetNames)
        && spec.sheetNames.length
        && !spec.sheetNames.some((name) => String(name)
          .toLowerCase() === sheetName.toLowerCase())) {
        return { error: `There is no sheet called ${sheetName} `
          + '— check the name and try again.' };
      }
      rule.values = [sheetName && sheetName.toLowerCase()
        !== String(spec.sheetName || '').toLowerCase()
        ? canonicalListSource(source) : cleaned];
      rule.source = 'range';
    } else {
      const lines = Array.isArray(spec.choices)
        ? spec.choices : String(spec.choices || '').split('\n');
      const choices = [];
      const seen = new Set();
      for (const line of lines) {
        const choice = String(line).trim();
        if (!choice || seen.has(choice.toLowerCase())) continue;
        if (choice.length > 500) {
          return { error: 'One choice is too long — shorten '
            + 'it and try again.' };
        }
        seen.add(choice.toLowerCase());
        choices.push(choice);
      }
      if (!choices.length) {
        return { error: 'Type at least one choice, one per line.' };
      }
      if (choices.length > 100) {
        return { error: 'A list can hold at most 100 choices.' };
      }
      rule.values = choices;
    }
  } else if (kind === 'custom') {
    const [stored, error] = authoredFormula(spec.value);
    if (error) return { error };
    rule.values = [stored];
  } else {
    const value = String(spec.value || '').trim();
    const value2 = String(spec.value2 || '').trim();
    if (!value && kind !== 'text_length') {
      rule.values = [];  // any whole number / date / time
    } else {
      if (!RULE_OPERATORS.includes(spec.operator)) {
        return { error: 'Choose how the value is compared.' };
      }
      const texts = [value];
      if (['between', 'not_between'].includes(spec.operator)) {
        if (!value2) return { error: 'Type the second value too.' };
        texts.push(value2);
      }
      const storedValues = [];
      const numbers = [];
      for (const text of texts) {
        if (text.startsWith('=')) {
          const [stored, error] = authoredFormula(text);
          if (error) return { error };
          storedValues.push(stored);
        } else if (['whole', 'decimal', 'text_length']
          .includes(kind)) {
          const number = aggNumber(text);
          if (number === null) {
            return { error: 'Type a number for the bound.' };
          }
          if (kind === 'whole' && !Number.isInteger(number)) {
            return { error: 'A whole-number rule needs '
              + 'whole-number bounds.' };
          }
          if (kind === 'text_length'
            && (!Number.isInteger(number) || number < 0)) {
            return { error: 'A text length must be a whole '
              + 'number of characters, 0 or more.' };
          }
          numbers.push(number);
          storedValues.push(numText(number));
        } else if (kind === 'date') {
          const stored = authoredDate(text);
          if (!stored) {
            return { error: 'Type a real date like 2026-01-31.' };
          }
          storedValues.push(stored);
        } else {
          const stored = authoredTime(text);
          if (!stored) {
            return { error: 'Type a real time like 09:00.' };
          }
          storedValues.push(stored);
        }
      }
      if (storedValues.length === 2
        && ((numbers.length === 2 && numbers[0] > numbers[1])
          || (['date', 'time'].includes(kind)
            && texts.every((text) => !text.startsWith('='))
            && storedValues[0] > storedValues[1]))) {
        return { error: 'The first value must be the smaller one.' };
      }
      rule.operator = spec.operator;
      rule.values = storedValues;
    }
  }
  if (typeof spec.allowBlank === 'boolean') {
    rule.allow_blank = spec.allowBlank;
  }
  if (['warning', 'information'].includes(spec.errorStyle)) {
    rule.error_style = spec.errorStyle;
  } else if (spec.errorStyle
    && spec.errorStyle !== 'stop') {
    return { error: 'Choose what happens when a value breaks '
      + 'the rule.' };
  }
  for (const [specKey, ruleKey, cap] of [
    ['promptTitle', 'prompt_title', 100], ['prompt', 'prompt', 500],
    ['errorTitle', 'error_title', 100], ['error', 'error', 500]]) {
    const text = String(spec[specKey] || '').trim();
    if (text) rule[ruleKey] = text.slice(0, cap);
  }
  const cleaned = cleanValidations([rule]);
  return cleaned.length ? { rule: cleaned[0] }
    : { error: 'That rule could not be saved.' };
}

/** The simple editor's fields for a stored checking rule, or
 * null when editing would lose detail (a bound whose functions
 * Sangam does not know). Cross-sheet choices and expression
 * bounds edit in the form since P28-OFFICE. */
export function validationRuleSpec(rule) {
  if (!rule || !VALIDATION_KINDS.includes(rule.kind)) return null;
  const spec = { range: rule.range, kind: rule.kind,
    operator: rule.operator || 'equal', value: '', value2: '',
    choices: '', sourceRange: '',
    allowBlank: rule.allow_blank !== false,
    errorStyle: rule.error_style || 'stop',
    promptTitle: rule.prompt_title || '',
    prompt: rule.prompt || '',
    errorTitle: rule.error_title || '',
    error: rule.error || '' };
  const values = rule.values || [];
  if (rule.kind === 'list') {
    if (rule.source === 'range') {
      const source = String(values[0] || '');
      const [sheetName, cleaned] = parseListSource(source);
      if (!cleaned) return null;
      spec.sourceRange = sheetName
        ? canonicalListSource(source) : cleaned;
    } else {
      spec.choices = values.join('\n');
    }
  } else if (rule.kind === 'custom') {
    if (!values.length) return null;
    spec.value = `=${values[0]}`;
  } else if (values.length) {
    // Literal bounds show as themselves; expression bounds
    // (P28-OFFICE) show with '=' when Sangam knows them.
    const shown = (text) => {
      const plain = ['whole', 'decimal', 'text_length']
        .includes(rule.kind)
        ? aggNumber(text) !== null
        : rule.kind === 'date'
          ? authoredDate(text) !== null
          : authoredTime(text) !== null;
      if (plain) return text;
      return authoredFormula(`=${text}`)[1] ? null : `=${text}`;
    };
    const shownValues = values.map(shown);
    if (shownValues.includes(null)) return null;
    [spec.value, spec.value2 = ''] = shownValues;
  }
  return spec;
}

/** Add a checking rule last (an older rule on the same cells
 * keeps deciding) or replace the rule at index. Throws a plain
 * Error at the 100-rule cap. */
export function upsertValidationRule(wb, sheetIdx, rule,
  index = null) {
  const book = normalizeWorkbook(JSON.parse(JSON.stringify(wb)));
  const sheet = book.sheets[sheetIdx];
  if (!sheet) throw new Error('That sheet does not exist.');
  const cleaned = cleanValidations([rule]);
  if (!cleaned.length) {
    throw new Error('That checking rule could not be saved.');
  }
  const rules = [...(sheet.validations || [])];
  if (index === null || index === undefined) {
    if (rules.length >= 100) {
      throw new Error('This sheet already has 100 checking '
        + 'rules — delete one first.');
    }
    rules.push(cleaned[0]);
  } else if (index >= 0 && index < rules.length) {
    rules[index] = cleaned[0];
  } else {
    throw new Error('That checking rule no longer exists.');
  }
  sheet.validations = rules;
  return normalizeWorkbook(book);
}

export function deleteValidationRule(wb, sheetIdx, index) {
  const book = normalizeWorkbook(JSON.parse(JSON.stringify(wb)));
  const sheet = book.sheets[sheetIdx];
  if (!sheet) throw new Error('That sheet does not exist.');
  const rules = [...(sheet.validations || [])];
  if (!(index >= 0 && index < rules.length)) {
    throw new Error('That checking rule no longer exists.');
  }
  rules.splice(index, 1);
  if (rules.length) sheet.validations = rules;
  else delete sheet.validations;
  return normalizeWorkbook(book);
}

/** Find & replace in one sheet's typed values (P13): literal,
 * case-insensitive, every occurrence; formulas are never rewritten.
 * Returns [workbook, cellsChanged]. */
export function replaceInSheet(wb, sheetIdx, find, replacement) {
  const book = normalizeWorkbook(JSON.parse(JSON.stringify(wb)));
  const sheet = book.sheets[sheetIdx];
  const needle = String(find || '');
  if (!needle.trim() || !sheet) return [book, 0];
  const pattern = new RegExp(
    needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
  let changed = 0;
  for (const cell of Object.values(sheet.cells)) {
    if (cell.v.startsWith('=')) continue;
    const next = cell.v.replace(pattern, () => String(replacement));
    if (next !== cell.v) { cell.v = next; changed += 1; }
  }
  return [normalizeWorkbook(book), changed];
}

// --------------------------------------------------- charts/sort (P11/P12)
/** Labels + series a chart draws, read live from its range (mirrors
 * backend chart_data). Single-series (saved charts, pie): labels in
 * the first column, numbers in the last. Multi bar/line ("multi"):
 * every column after the labels is a named series (max 8); missing
 * cells are gaps (null), never zero. A heading row names the series. */
export function chartData(wb, sheetIdx, chart) {
  const book = normalizeWorkbook(wb);
  const range = cleanRange(chart?.range);
  if (!range || !CHART_KINDS.includes(chart?.kind)) {
    throw new Error('That chart is not readable.');
  }
  const [start, end] = range.split(':');
  const a = parseRef(start); const b = parseRef(end);
  const values = evaluateWorkbook(book)[sheetIdx];
  let title = String(chart.title || '');
  // Picked columns (P13) compare exactly those, neighbours or not.
  const picked = chart.kind !== 'pie' && Array.isArray(chart.cols)
    ? chart.cols.filter((c) => Number.isInteger(c) && c > a.col && c <= b.col)
      .slice(0, 8)
    : [];
  const multi = b.col > a.col && chart.kind !== 'pie'
    && (picked.length > 1 || (!picked.length && chart.multi === true));
  const seriesCols = picked.length ? picked
    : multi
      ? Array.from({ length: Math.min(b.col, a.col + 8) - a.col },
        (_, i) => a.col + 1 + i)
      : [b.col];
  const plottable = (v) => aggNumber(v) !== null && Number.isFinite(aggNumber(v));
  const first = seriesCols.map((c) => values[makeRef(a.row, c)]);
  const heading = multi || picked.length
    ? first.some((v) => !plottable(v) && valueToText(v))
    : !plottable(first[0]);
  const names = seriesCols.map((c, i) => {
    const name = heading ? valueToText(values[makeRef(a.row, c)]) : '';
    return name || (multi || picked.length ? `Series ${i + 1}` : title || 'Chart');
  });
  if (!multi && !picked.length && heading && !title) {
    title = valueToText(first[0]) || valueToText(values[makeRef(a.row, a.col)]);
    names[0] = title || 'Chart';
  }
  const labels = [];
  const buckets = seriesCols.map(() => []);
  for (let row = a.row + (heading ? 1 : 0); row <= b.row; row += 1) {
    const rowValues = seriesCols.map((c) => values[makeRef(row, c)]);
    if (!rowValues.some(plottable)) continue;
    const label = b.col > a.col
      ? valueToText(values[makeRef(row, a.col)]) : String(row - a.row + 1);
    labels.push(label || String(labels.length + 1));
    rowValues.forEach((v, i) => buckets[i].push(plottable(v) ? aggNumber(v) : null));
    if (labels.length >= 100) break;
  }
  const series = names.map((name, i) => ({ name, values: buckets[i] }));
  return { id: chart.id || '', kind: chart.kind, title: title || 'Chart',
    range, multi, labels, values: series[0].values, series };
}

const CHART_COLOURS = ['#8A4B12', '#2E6B4F', '#33526B', '#9C3B2E', '#6B5B95',
  '#B07D2B', '#3E7C7B', '#7A4A6B', '#556B2F', '#A0522D'];
const escSvg = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;')
  .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const shortLabel = (t) => (String(t).length > 14
  ? `${String(t).slice(0, 13)}…` : String(t));

/** A calm paper-toned SVG for a chart — used in the grid, the print
 * view and the HTML export. Pure string building, labels escaped. */
export function chartSvg(data, { width = 560, height = 300 } = {}) {
  const { kind, title, labels } = data;
  let { values } = data;
  let names = labels;
  if (kind === 'pie') {
    const kept = values.map((v, i) => [v, labels[i]]).filter(([v]) => v > 0);
    values = kept.map(([v]) => v);
    names = kept.map(([, l]) => l);
  }
  const head = `<svg viewBox="0 0 ${width} ${height}" role="img" `
    + `aria-label="${escSvg(title)} chart" xmlns="http://www.w3.org/2000/svg" `
    + 'style="max-width:100%;height:auto;background:#FBF7EE;border:1px solid #E3D9C6;border-radius:10px">';
  const titleSvg = `<text x="${width / 2}" y="24" text-anchor="middle" `
    + `font-size="15" font-weight="600" fill="#262019">${escSvg(title)}</text>`;
  if (!values.length) {
    return `${head}${titleSvg}<text x="${width / 2}" y="${height / 2}" `
      + 'text-anchor="middle" font-size="13" fill="#6B5D4F">'
      + 'Add numbers in the chart range and it will draw itself.</text></svg>';
  }
  if (kind === 'pie') {
    const total = values.reduce((x, y) => x + y, 0);
    const cx = width * 0.36; const cy = height / 2 + 12;
    const r = Math.min(width, height) * 0.34;
    let angle = -Math.PI / 2; let slices = ''; let legend = '';
    values.forEach((v, i) => {
      const sweep = (v / total) * Math.PI * 2;
      const x1 = cx + r * Math.cos(angle); const y1 = cy + r * Math.sin(angle);
      angle += sweep;
      const x2 = cx + r * Math.cos(angle); const y2 = cy + r * Math.sin(angle);
      const colour = CHART_COLOURS[i % CHART_COLOURS.length];
      slices += values.length === 1
        ? `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${colour}"/>`
        : `<path d="M${cx},${cy} L${x1.toFixed(1)},${y1.toFixed(1)} `
          + `A${r},${r} 0 ${sweep > Math.PI ? 1 : 0} 1 ${x2.toFixed(1)},${y2.toFixed(1)} Z" `
          + `fill="${colour}" stroke="#FBF7EE" stroke-width="2"/>`;
      const ly = 52 + i * 20;
      if (ly < height - 8) {
        legend += `<rect x="${width * 0.66}" y="${ly - 10}" width="11" height="11" fill="${colour}"/>`
          + `<text x="${width * 0.66 + 17}" y="${ly}" font-size="12" fill="#262019">`
          + `${escSvg(shortLabel(names[i]))} — ${formatValue(v, 'number')} `
          + `(${((v / total) * 100).toFixed(1)}%)</text>`;
      }
    });
    return `${head}${titleSvg}${slices}${legend}</svg>`;
  }
  // Bar/line, one or more series (P12): grouped bars / one line per
  // series, colour per series, legend when there is more than one.
  // Gaps (null) draw nothing — never a fake zero. Mirrors _chart_svg.
  const series = data.series || [{ name: title, values }];
  const flat = series.flatMap((item) => item.values.filter((v) => v !== null));
  if (!flat.length) {
    return `${head}${titleSvg}<text x="${width / 2}" y="${height / 2}" `
      + 'text-anchor="middle" font-size="13" fill="#6B5D4F">'
      + 'Add numbers in the chart range and it will draw itself.</text></svg>';
  }
  const multi = series.length > 1;
  const left = 56; const right = width - 16;
  const top = multi ? 66 : 42; const bottom = height - 42;
  const max = Math.max(...flat, 0); const min = Math.min(...flat, 0);
  const span = (max - min) || 1;
  const y = (v) => bottom - ((v - min) / span) * (bottom - top);
  let body = `<line x1="${left}" y1="${y(0)}" x2="${right}" y2="${y(0)}" stroke="#B9A888"/>`
    + `<text x="${left - 6}" y="${y(max) + 4}" text-anchor="end" font-size="11" fill="#6B5D4F">${escSvg(formatValue(max, 'number'))}</text>`
    + (min < 0 ? `<text x="${left - 6}" y="${y(min) + 4}" text-anchor="end" font-size="11" fill="#6B5D4F">${escSvg(formatValue(min, 'number'))}</text>` : '');
  if (multi) {
    let lx = left;
    series.forEach((item, si) => {
      if (lx > width - 90) return;
      const colour = CHART_COLOURS[si % CHART_COLOURS.length];
      const name = String(item.name).slice(0, 18);
      body += `<rect x="${lx}" y="38" width="11" height="11" fill="${colour}"/>`
        + `<text x="${lx + 15}" y="48" font-size="12" fill="#262019">${escSvg(name)}</text>`;
      lx += 24 + name.length * 7;
    });
  }
  const step = (right - left) / Math.max(1, labels.length);
  if (kind === 'bar') {
    const group = step * 0.72;
    const bw = Math.min(56, group / series.length);
    series.forEach((item, si) => {
      item.values.forEach((v, i) => {
        if (v === null) return;
        const x = left + step * i + (step - group) / 2 + si * bw;
        const fill = multi ? CHART_COLOURS[si % CHART_COLOURS.length]
          : CHART_COLOURS[i % CHART_COLOURS.length];
        body += `<rect x="${x.toFixed(1)}" y="${Math.min(y(v), y(0)).toFixed(1)}" `
          + `width="${Math.max(1, bw - 1).toFixed(1)}" `
          + `height="${Math.abs(y(0) - y(v)).toFixed(1)}" `
          + `fill="${fill}" rx="3"/>`;
      });
    });
  } else {
    series.forEach((item, si) => {
      const colour = CHART_COLOURS[si % CHART_COLOURS.length];
      let segment = [];
      const segments = [];
      item.values.forEach((v, i) => {
        if (v === null) {
          if (segment.length) { segments.push(segment); segment = []; }
          return;
        }
        segment.push(`${(left + step * (i + 0.5)).toFixed(1)},${y(v).toFixed(1)}`);
      });
      if (segment.length) segments.push(segment);
      segments.forEach((points) => {
        body += `<polyline points="${points.join(' ')}" fill="none" `
          + `stroke="${colour}" stroke-width="2.5"/>`
          + points.map((pt) => `<circle cx="${pt.split(',')[0]}" cy="${pt.split(',')[1]}" r="3.5" fill="${colour}"/>`).join('');
      });
    });
  }
  const every = Math.ceil(labels.length / 12);
  labels.forEach((label, i) => {
    if (i % every !== 0) return;
    body += `<text x="${(left + step * (i + 0.5)).toFixed(1)}" y="${bottom + 18}" `
      + `text-anchor="middle" font-size="11" fill="#6B5D4F">${escSvg(shortLabel(label))}</text>`;
  });
  return `${head}${titleSvg}${body}</svg>`;
}

function sortKeyOf(value) {
  if (typeof value === 'boolean') return [2, value ? 1 : 0, ''];
  if (typeof value === 'number') return [0, value, ''];
  if (value instanceof Date) return [0, value.getTime(), ''];
  return [1, 0, valueToText(value).toLowerCase()];
}

/** Sort a range's rows by one column (mirrors backend sort_range):
 * formulas referencing moved cells follow them, blanks stay last. */
export function sortRange(wb, sheetIdx, rangeText, keyCol,
  { descending = false, hasHeader = true } = {}) {
  const book = normalizeWorkbook(JSON.parse(JSON.stringify(wb)));
  const sheet = book.sheets[sheetIdx];
  const range = cleanRange(rangeText);
  if (!range) throw new Error('That sort range is outside the sheet.');
  const [start, end] = range.split(':');
  const a = parseRef(start); const b = parseRef(end);
  if (keyCol < a.col || keyCol > b.col) {
    throw new Error('Sort by a column inside the selection.');
  }
  for (const area of sheet.merges || []) {
    const m = rangeBounds(area);
    if (m.r1 <= b.row && a.row <= m.r2 && m.c1 <= b.col
      && a.col <= m.c2) {
      throw new Error(`Cells ${area} are merged — unmerge them `
        + 'before sorting this selection.');
    }
  }
  const first = hasHeader ? a.row + 1 : a.row;
  if (b.row - first < 1) return book;
  const values = evaluateWorkbook(book)[sheetIdx];
  const isBlank = (row) => {
    const v = values[makeRef(row, keyCol)];
    return v === null || v === undefined || v === '';
  };
  const rows = [];
  for (let r = first; r <= b.row; r += 1) rows.push(r);
  // Stable in both directions: descending inverts the comparison,
  // never the list, so equal keys keep their original order and
  // blanks stay last either way (mirrors backend sort_range).
  const finalOrder = [...rows].sort((x, y) => {
    if (isBlank(x) !== isBlank(y)) return isBlank(x) ? 1 : -1;
    const kx = sortKeyOf(values[makeRef(x, keyCol)]);
    const ky = sortKeyOf(values[makeRef(y, keyCol)]);
    for (let i = 0; i < 3; i += 1) {
      if (kx[i] < ky[i]) return descending ? 1 : -1;
      if (kx[i] > ky[i]) return descending ? -1 : 1;
    }
    return x - y;
  });
  const rowMap = new Map(finalOrder.map((old, i) => [old, first + i]));
  if (rows.every((r) => rowMap.get(r) === r)) return book;
  const movedCells = {};
  rows.forEach((old) => {
    for (let col = a.col; col <= b.col; col += 1) {
      const cell = sheet.cells[makeRef(old, col)];
      delete sheet.cells[makeRef(old, col)];
      if (cell) movedCells[makeRef(rowMap.get(old), col)] = cell;
    }
  });
  Object.assign(sheet.cells, movedCells);
  const follow = (ref) => {
    const m = REF_RE.exec(ref);
    const row = Number(m[4]); const col = lettersToCol(m[2]);
    return rowMap.has(row) && col >= a.col && col <= b.col
      ? `${m[1]}${m[2]}${m[3]}${rowMap.get(row)}` : ref;
  };
  // A sheet qualifier is part of the reference: =Other!A2 must never
  // follow this sheet's sort; =Main!A2 on Main follows like a bare ref.
  const pattern = /"(?:[^"]|"")*"|('(?:[^']|'')+'!|[A-Za-z_][A-Za-z0-9_.]*!)?(\$?[A-Za-z]{1,3}\$?\d{1,7}:\$?[A-Za-z]{1,3}\$?\d{1,7})|('(?:[^']|'')+'!|[A-Za-z_][A-Za-z0-9_.]*!)?(\$?[A-Za-z]{1,3}\$?\d{1,7})(?!\()/g;
  Object.values(sheet.cells).forEach((cell) => {
    if (!cell.v.startsWith('=')) return;
    cell.v = cell.v.replace(pattern, (whole, spanSheet, span, refSheet, ref) => {
      const qualifier = spanSheet || refSheet || '';
      if (qualifier) {
        let name = qualifier.slice(0, -1);
        if (name.startsWith("'")) name = name.slice(1, -1).replace(/''/g, "'");
        if (name.toLowerCase() !== sheet.name.toLowerCase()) return whole;
      }
      if (span) {
        const [x, y] = span.split(':');
        const pa = parseRef(x); const pb = parseRef(y);
        if (pa.col >= a.col && pb.col <= b.col
          && rowMap.has(pa.row) && rowMap.has(pb.row)) {
          const lo = Math.min(rowMap.get(pa.row), rowMap.get(pb.row));
          const hi = Math.max(rowMap.get(pa.row), rowMap.get(pb.row));
          if (hi - lo === Math.abs(pb.row - pa.row)) return whole;
        }
        return `${qualifier}${follow(x)}:${follow(y)}`;
      }
      return ref ? qualifier + follow(ref) : whole;
    });
  });
  return normalizeWorkbook(book);
}

/** Ready-made sheets (mirrors backend spreadsheet_template). */
export function sheetTemplate(name) {
  const build = (sheetName, rows, widths, charts = []) => {
    const cells = {};
    rows.forEach((row, r) => row.forEach((value, c) => {
      if (value === null || value === undefined || value === '') return;
      if (Array.isArray(value)) {
        cells[makeRef(r + 1, c + 1)] = { v: String(value[0]), fmt: value[1] };
      } else cells[makeRef(r + 1, c + 1)] = { v: String(value) };
    }));
    return normalizeWorkbook({ sangam_sheet: 1, sheets: [{
      name: sheetName, cells, col_widths: widths,
      rows: Math.max(50, rows.length + 10),
      cols: Math.max(12, ...rows.map((r) => r.length)),
      freeze_rows: 1, freeze_cols: 0, charts }] });
  };
  if (name === 'budget') {
    return build('Monthly budget', [
      ['Item', 'Amount (₹)', 'Notes'], ['Rent / home'], ['Food'], ['Travel'],
      ['Bills (phone, light, water)'], ['Study / work'], ['Savings'], ['Other'],
      ['Total', ['=SUM(B2:B8)', 'currency']],
    ], { A: 240, B: 140, C: 220 },
    [{ id: 'budget-chart', kind: 'pie', title: 'Where the money goes', range: 'A1:B8' }]);
  }
  if (name === 'marks') {
    const rows = [['Student', 'Maths', 'Science', 'English', 'Total',
      'Average %', 'Grade']];
    for (let i = 2; i <= 11; i += 1) {
      rows.push([`Student ${i - 1}`, '', '', '',
        `=IF(COUNT(B${i}:D${i})=0,"",SUM(B${i}:D${i}))`,
        [`=IF(COUNT(B${i}:D${i})=0,"",E${i}/3)`, 'number'],
        `=IF(F${i}="","",IF(F${i}>=90,"A",IF(F${i}>=75,"B",IF(F${i}>=60,"C",IF(F${i}>=40,"D","Needs work")))))`]);
    }
    rows.push(['Class average', '=IFERROR(AVERAGE(B2:B11),"")',
      '=IFERROR(AVERAGE(C2:C11),"")', '=IFERROR(AVERAGE(D2:D11),"")',
      '=IFERROR(AVERAGE(E2:E11),"")',
      ['=IFERROR(AVERAGE(F2:F11),"")', 'number'], '']);
    return build('Marks sheet', rows,
      { A: 200, B: 100, C: 100, D: 100, E: 100, F: 100, G: 130 },
      [{ id: 'marks-chart', kind: 'bar', title: 'Total marks', range: 'A1:E11' },
        { id: 'marks-subjects', kind: 'bar', title: 'Subject marks',
          range: 'A1:D11', multi: true }]);
  }
  if (name === 'inventory') {
    const rows = [['Item', 'Quantity', 'Price each (₹)', 'Value (₹)',
      'Stock note']];
    const items = ['Notebook', 'Pen', 'Rice (kg)', 'Oil (litre)', 'Soap',
      '', '', '', '', ''];
    items.forEach((item, idx) => {
      const i = idx + 2;
      rows.push([item, '', ['', 'currency'],
        [`=IF(OR(B${i}="",C${i}=""),"",B${i}*C${i})`, 'currency'],
        `=IF(B${i}="","",IF(B${i}<=5,"Order soon","OK"))`]);
    });
    rows.push(['Total value', '', '', ['=SUM(D2:D11)', 'currency'], '']);
    return build('Inventory', rows,
      { A: 220, B: 110, C: 140, D: 140, E: 130 });
  }
  throw new Error('Choose a template: budget, marks or inventory.');
}
