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
  return { name, cells: {}, col_widths: {}, rows: 50, cols: 12 };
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
      if (value === '' && !fmt) continue;
      const entry = { v: value };
      if (SHEET_FORMATS.includes(fmt) && fmt !== 'general') entry.fmt = fmt;
      cells[makeRef(row, col)] = entry;
      maxRow = Math.max(maxRow, row); maxCol = Math.max(maxCol, col);
    }
    const widths = {};
    for (const [letters, px] of Object.entries(raw?.col_widths || {})) {
      if (/^[A-Za-z]{1,3}$/.test(letters) && Number.isFinite(Number(px))) {
        widths[letters.toUpperCase()] = Math.max(48, Math.min(480, Math.round(Number(px))));
      }
    }
    return {
      name, cells, col_widths: widths,
      rows: Math.max(50, Math.min(MAX_ROWS, raw?.rows || 50), maxRow),
      cols: Math.max(12, Math.min(MAX_COLS, raw?.cols || 12), maxCol),
    };
  });
  const active = Number.isInteger(data.active) ? data.active : 0;
  return { sangam_sheet: 1, active: Math.max(0, Math.min(active, sheets.length - 1)), sheets };
}

export function serializeWorkbook(wb) {
  return JSON.stringify(normalizeWorkbook(wb));
}

/** Small CSV reader (quoted cells, "" escapes, , ; or tab). */
export function parseCsv(text) {
  const firstLine = text.split(/\r?\n/, 1)[0] || '';
  const delim = ['\t', ';', ','].sort(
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
      if ((upper === 'TRUE' || upper === 'FALSE') && !this.isOp('(')) {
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
    return { k: 'call', name: name.toUpperCase(), args };
  }
}

function literal(raw) {
  const text = String(raw).trim();
  if (text === '') return null;
  if (NUM_RE.test(text)) return Number(text);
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

class Evaluator {
  constructor(wb) {
    this.wb = wb;
    this.byName = new Map(wb.sheets.map((s, i) => [s.name.toLowerCase(), i]));
    this.cache = new Map();
    this.visiting = new Set();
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
        const idx = this.sheetIndex(node.sheet, sheetIdx);
        const a = parseRef(node.a); const b = parseRef(node.b);
        const r1 = Math.min(a.row, b.row); const r2 = Math.max(a.row, b.row);
        const c1 = Math.min(a.col, b.col); const c2 = Math.max(a.col, b.col);
        if ((r2 - r1 + 1) * (c2 - c1 + 1) > MAX_RANGE_CELLS) throw new CellError('#VALUE!');
        const out = [];
        for (let r = r1; r <= r2; r += 1) {
          for (let c = c1; c <= c2; c += 1) out.push(this.cellValue(idx, makeRef(r, c)));
        }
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
      let a; let b;
      if (typeof left === 'string' && typeof right === 'string') {
        a = left.toLowerCase(); b = right.toLowerCase();
      } else if (left instanceof Date && right instanceof Date) {
        a = left.getTime(); b = right.getTime();
      } else if (typeof left === 'boolean' || typeof right === 'boolean') {
        a = toBool(left); b = toBool(right);
      } else { a = toNumber(left); b = toNumber(right); }
      return { '=': a === b, '<>': a !== b, '<': a < b, '<=': a <= b, '>': a > b, '>=': a >= b }[op];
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
    if (['SUM', 'AVERAGE', 'MIN', 'MAX', 'COUNT', 'COUNTA'].includes(name)) {
      if (name === 'COUNTA') {
        return this.flat(args, sheetIdx).filter((v) => v !== null && v !== '').length;
      }
      const nums = this.flat(args, sheetIdx).filter((v) => typeof v === 'number');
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
      const factor = 10 ** digits;
      return Math.round(num(0) * factor) / factor;
    }
    if (name === 'ABS' && args.length === 1) return Math.abs(num(0));
    if (name === 'SQRT' && args.length === 1) {
      if (num(0) < 0) throw new CellError('#VALUE!');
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
      const d = new Date(Date.UTC(Math.trunc(num(0)), Math.trunc(num(1)) - 1, Math.trunc(num(2))));
      if (d.getUTCMonth() !== Math.trunc(num(1)) - 1) throw new CellError('#VALUE!');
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
      const raw = rewriteFormula(source.v, (ref) => shiftRef(ref, {
        dRow: row - src.row, dCol: col - src.col, relativeOnly: true,
      }));
      const entry = { v: raw };
      if (source.fmt) entry.fmt = source.fmt;
      if (raw === '' && !entry.fmt) delete sheet.cells[makeRef(row, col)];
      else sheet.cells[makeRef(row, col)] = entry;
    }
  }
  return normalizeWorkbook(book);
}
