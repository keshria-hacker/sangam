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
  const text = typeof raw === 'string' ? raw.trim() : '';
  return text.length <= 2000 && SAFE_LINK_RE.test(text) ? text : null;
}
function cleanNote(raw) {
  const text = typeof raw === 'string' ? raw.trim() : '';
  return text ? text.slice(0, 2000) : null;
}
// P38-OFFICE: an omitted argument, SUM(1,,3) — reads 0
// as a number, FALSE as a boolean, "" as text, and
// aggregates count it; a cell returning it shows 0.
// Mirrors _MISSING in backend/spreadsheet.py.
const MISSING = Symbol('omitted argument');
// SWARM-E: the Python engine learned Indian shop-sheet cells
// over many batches (₹500, 1,00,000, 500 रुपये, 1 lakh, 18%,
// (500), 500/-, 15/08/2026) but this visible grid never did:
// SUM over ₹ money silently read 0 and "=A1+1" / YEAR over an
// Indian date was #VALUE! on screen while exports counted.
// Mirror backend _indian_number/_indian_date for the digit
// forms (word amounts like "paanch lakh" stay Python-only).
function foldDevanagariDigits(text) {
  return text.replace(/[\u0966-\u096f]/g,
    (ch) => String(ch.charCodeAt(0) - 0x966));
}
const INDIAN_NUMBER_RE = /^(rs\.?|inr|rupees?|रु\.?|रुपये|रुपए|रुपया|रूपये|रूपए|rupaye|rupaya|rupaiya|rupya|rupay|[$€£¥₹])?\s*([-+]?[0-9][0-9,]*(?:\.[0-9]*)?(?:[eE][-+]?[0-9]+)?)\s*(%|\/-(?:\s+(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|inr|रुपये|रुपए|रुपया|रूपये|रूपए))?|(?:lakh|lac|crore|hazaar|hazar|thousand|hundred|लाख|करोड़|हजार|हज़ार)(?:\s+(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|inr|रुपये|रुपए|रुपया|रूपये|रूपए))?(?:\s*\/-)?|k(?:\s+(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|inr|रुपये|रुपए|रुपया|रूपये|रूपए))?(?:\s*\/-)?|(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|dollars?|euros?|pounds?)(?:\s*\/-)?|(?:rs\.?|inr|रुपये|रुपए|रुपया|रूपये|रूपए|रु\.?|₹)(?:\s*\/-)?|dr\.?|cr\.?)?$/i;
const INDIAN_MULTIPLIERS = {
  lakh: 100000, lac: 100000, crore: 10000000, hazaar: 1000,
  hazar: 1000, thousand: 1000, hundred: 100,
  'लाख': 100000, 'करोड़': 10000000, 'हजार': 1000, 'हज़ार': 1000,
};
const FRACTION_WORDS = {
  dedh: 1.5, 'डेढ़': 1.5, dhai: 2.5, 'ढाई': 2.5,
  aadha: 0.5, 'आधा': 0.5,
  // P51B80-B: pauna/पौना counted in Python (b78) but was
  // #VALUE! in this grid.
  pauna: 0.75, 'पौना': 0.75, chauthai: 0.25, 'चौथाई': 0.25,
  half: 0.5, quarter: 0.25,
};
const FRACTION_OFFSETS = {
  paune: -0.25, 'पौने': -0.25, sadhe: 0.5, sade: 0.5,
  saadhe: 0.5, 'साढ़े': 0.5, sava: 0.25, 'सवा': 0.25,
};
const SMALL_WORD_NUMBERS = {
  ek: 1, 'एक': 1, do: 2, 'दो': 2, teen: 3, 'तीन': 3,
  chaar: 4, char: 4, 'चार': 4, paanch: 5, panch: 5,
  'पाँच': 5, 'पांच': 5, chhah: 6, chhe: 6, 'छह': 6,
  saat: 7, 'सात': 7, aath: 8, 'आठ': 8, nau: 9, 'नौ': 9,
  das: 10, 'दस': 10,
};
const FRACTION_SCALES = {
  ...INDIAN_MULTIPLIERS, sau: 100, 'सौ': 100,
  // P51B81-B: Python counts arab..shankh/million..trillion
  // bare scales; the grid read them as 0 in SUM.
  arab: 1e9, kharab: 1e11, neel: 1e13, padma: 1e15,
  shankh: 1e17, million: 1e6, billion: 1e9, trillion: 1e12,
  'अरब': 1e9, 'खरब': 1e11, 'नील': 1e13, 'पद्म': 1e15,
  'शंख': 1e17,
};
function indianNumber(raw) {
  let text = foldDevanagariDigits(String(raw).trim());
  let negative = text.startsWith('(') && text.endsWith(')');
  if (negative) text = text.slice(1, -1).trim();
  let sign = 1;
  if (text[0] === '+' || text[0] === '-') {
    sign = text[0] === '-' ? -1 : 1;
    text = text.slice(1).trim();
  }
  text = text.replace(/\s+(?:only|matra|मात्र)$/i, '');
  let value = null;
  let m = /^([0-9][0-9,]*(?:\.[0-9]*)?)\s+(?:percent|pratishat|प्रतिशत)$/i
    .exec(text);
  if (m) value = Number(m[1].replaceAll(',', '')) / 100;
  if (value === null) {
    m = /^([0-9][0-9,]*(?:\.[0-9]*)?)\s+(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए|रूपये)\s+(?:(?:and|aur|और)\s+)?([0-9][0-9,]*(?:\.[0-9]*)?)\s+(?:paise|paisa|पैसे|पैसा)$/i
      .exec(text);
    if (m) {
      value = Number(m[1].replaceAll(',', ''))
        + Number(m[2].replaceAll(',', '')) / 100;
    }
  }
  if (value === null) {
    m = /^([0-9][0-9,]*(?:\.[0-9]*)?)\s+(?:paise|paisa|पैसे|पैसा)$/i
      .exec(text);
    if (m) value = Number(m[1].replaceAll(',', '')) / 100;
  }
  if (value === null) {
    // P51B80-B: "1 lakh ka pauna/sava", "aadha of 100" —
    // the Python sheet counts them; mirror the digit-base
    // forms here (word bases stay Python-only, as before).
    const fracValue = (phrase) => {
      const toks = phrase.trim().toLowerCase().split(/\s+/)
        .filter((t) => !['hissa', 'हिस्सा', 'guna', 'गुना'].includes(t));
      const joined = toks.join(' ');
      if (joined in FRACTION_WORDS) return FRACTION_WORDS[joined];
      if (joined === 'sava' || joined === 'सवा') return 1.25;
      if (['ek chauthai', 'एक चौथाई', 'one quarter'].includes(joined)) return 0.25;
      if (['teen chauthai', 'तीन चौथाई', 'three quarters'].includes(joined)) return 0.75;
      if (toks.length === 2 && toks[0] in FRACTION_OFFSETS
        && SMALL_WORD_NUMBERS[toks[1]] !== undefined) {
        return SMALL_WORD_NUMBERS[toks[1]] + FRACTION_OFFSETS[toks[0]];
      }
      return null;
    };
    const bare = text.replace(/\s+(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|रुपये|रुपए|रुपया|रूपये|रूपए)$/i, '');
    m = /^(.+?)\s+(?:ka|का)\s+(.+)$/i.exec(bare)
      || /^(.+?)\s+of\s+(.+)$/i.exec(bare);
    if (m) {
      const isKa = /\s(?:ka|का)\s/i.test(bare);
      const frac = fracValue(isKa ? m[2] : m[1]);
      const base = frac === null ? null
        : indianNumber(isKa ? m[1] : m[2]);
      if (frac !== null && base !== null) value = base * frac;
      m = null;
    }
  }
  if (value === null) {
    m = /^(dedh|dhai|aadha|pauna|chauthai|डेढ़|ढाई|आधा|पौना|चौथाई|sava|सवा|paune|पौने|sadhe|sade|saadhe|साढ़े)(?:\s+(\S+))?(?:\s+(lakh|lac|crore|hazaar|hazar|thousand|sau|hundred|लाख|करोड़|हजार|हज़ार|सौ))?(?:\s+(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|रुपये|रुपए|रुपया|रूपये|रूपए))?$/i
      .exec(text);
    if (m) {
      const head = m[1].toLowerCase();
      let base = null;
      // P51B80-B: "pauna/dedh/sava lakh" put the scale in
      // the middle slot and read 0 in SUM while Python
      // counted them; the scale is the scale.
      let scaleWord = m[3] ? m[3].toLowerCase() : null;
      // P51B90-B: "aadha rupaya" read 0 in SUM (Python too).
      if (m[2] && !scaleWord && /^(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|रुपये|रुपए|रुपया|रूपये|रूपए)$/i.test(m[2])) {
        m[2] = undefined;
      }
      if (m[2] && !scaleWord
        && m[2].toLowerCase() in FRACTION_SCALES) {
        scaleWord = m[2].toLowerCase();
        m[2] = undefined;
      }
      if (head in FRACTION_WORDS && !m[2]) base = FRACTION_WORDS[head];
      else if (head === 'sava' || head === 'सवा') {
        base = m[2] && SMALL_WORD_NUMBERS[m[2].toLowerCase()] !== undefined
          ? SMALL_WORD_NUMBERS[m[2].toLowerCase()] + 0.25 : 1.25;
        if (m[2] && SMALL_WORD_NUMBERS[m[2].toLowerCase()] === undefined) {
          base = null;
        }
      } else if (head in FRACTION_OFFSETS && m[2]
        && SMALL_WORD_NUMBERS[m[2].toLowerCase()] !== undefined) {
        base = SMALL_WORD_NUMBERS[m[2].toLowerCase()]
          + FRACTION_OFFSETS[head];
      } else if ((head === 'paune' || head === 'पौने')
        && !m[2] && scaleWord) {
        base = 0.75;
      }
      // A bare fraction word with no scale/rupee tail is a
      // plain word, never a guessed number (Python parity).
      if (base !== null && (scaleWord || /\s(?:rupees?|rupaye|rupaya|rupaiya|rs\.?|रुपये|रुपए)$/i.test(text))) {
        value = base * (scaleWord ? FRACTION_SCALES[scaleWord] : 1);
      }
    }
  }
  if (value === null) {
    // P51B81-B (b80 remaining): a bare scale word is 1x the
    // scale — "hundred" / "sau" / "hundred rupees" / "a lakh
    // rupees" read 0 in SUM while Python counted them and
    // "one hundred" is the same amount said with its unit.
    const bare = text.replace(
      /\s+(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|रुपये|रुपए|रुपया|रूपये|रूपए)$/i, '')
      .trim().toLowerCase().replace(/^(?:a|an)\s+/, '');
    if (bare in FRACTION_SCALES) value = FRACTION_SCALES[bare];
  }
  if (value === null) {
    m = INDIAN_NUMBER_RE.exec(text);
    if (!m) return null;
    value = Number(m[2].replaceAll(',', ''));
    if (!Number.isFinite(value)) return null;
    const suffix = (m[3] || '').toLowerCase();
    if (suffix === '%') value /= 100;
    else if (suffix.startsWith('k')) {
      if (!m[1] && suffix === 'k') return null;
      value *= 1000;
    } else {
      for (const [word, mult] of Object.entries(INDIAN_MULTIPLIERS)) {
        if (suffix.startsWith(word)) { value *= mult; break; }
      }
    }
    if (suffix === 'dr' || suffix === 'dr.') value = -Math.abs(value);
    else if (suffix === 'cr' || suffix === 'cr.') value = Math.abs(value);
  }
  value *= sign;
  if (negative) value = -Math.abs(value);
  return Number.isFinite(value) ? value : null;
}
const MONTH_NAME_NUMBERS = {
  jan: 1, january: 1, feb: 2, february: 2, mar: 3, march: 3,
  apr: 4, april: 4, may: 5, jun: 6, june: 6, jul: 7, july: 7,
  aug: 8, august: 8, sep: 9, sept: 9, september: 9, oct: 10,
  october: 10, nov: 11, november: 11, dec: 12, december: 12,
  'जनवरी': 1, 'फ़रवरी': 2, 'फरवरी': 2, 'मार्च': 3, 'अप्रैल': 4,
  'मई': 5, 'जून': 6, 'जुलाई': 7, 'अगस्त': 8, 'सितंबर': 9,
  'सितम्बर': 9, 'अक्टूबर': 10, 'अक्तूबर': 10, 'नवंबर': 11,
  'नवम्बर': 11, 'दिसंबर': 12, 'दिसम्बर': 12,
  janvari: 1, farvari: 2, maarch: 3, aprail: 4, mai: 5,
  julai: 7, agast: 8, sitambar: 9, sitamber: 9, aktubar: 10,
  navambar: 11, disambar: 12,
};
function realDate(year, month, day) {
  const d = new Date(Date.UTC(year, month - 1, day));
  return d.getUTCFullYear() === year && d.getUTCMonth() === month - 1
    && d.getUTCDate() === day ? d : null;
}
function indianDate(raw) {
  const text = foldDevanagariDigits(String(raw).trim());
  let m = /^(\d{4})\.(\d{1,2})\.(\d{1,2})$/.exec(text);
  if (m) return realDate(Number(m[1]), Number(m[2]), Number(m[3]));
  m = /^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$/.exec(text);
  if (m) return realDate(Number(m[3]), Number(m[2]), Number(m[1]));
  m = /^(?:(\d{1,2})(?:st|nd|rd|th)?[\s\-/]([^\s\-/,]+),?[\s\-/](\d{4})|([^\s\-/]+)[\s/-]+(\d{1,2})(?:st|nd|rd|th)?,?[\s/-]+(\d{4}))$/i
    .exec(text);
  if (m) {
    const day = m[1] ? m[1] : m[5];
    const monthWord = (m[1] ? m[2] : m[4]).toLowerCase();
    const year = m[1] ? m[3] : m[6];
    const month = MONTH_NAME_NUMBERS[monthWord];
    if (month) return realDate(Number(year), month, Number(day));
  }
  return null;
}
function aggNumber(value) {
  if (value === MISSING) return 0;
  if (typeof value === 'number') return value;
  if (typeof value === 'string' && NUM_RE.test(value.trim())) {
    const n = Number(value.trim());
    return Number.isFinite(n) ? n : null;
  }
  if (typeof value === 'string') return indianNumber(value);
  return null;
}
// P51B86-F: a value typed directly into an aggregate's
// argument list, Excel semantics — SUM(TRUE,1) is 2,
// SUM("x",1) is #VALUE!, COUNT("x",1) is 1 (COUNT is the
// non-strict caller), a direct date is its serial. The
// same values through a cell/range stay ignored above.
function directNumber(value, strict = true) {
  if (typeof value === 'boolean') return value ? 1 : 0;
  if (value instanceof Date) return aNumber(value);
  try { return toNumber(value); } catch (e) {
    if (strict) throw e;
    return null;
  }
}
// The A-variant reading (P38-OFFICE): text (numeric text
// included) 0, TRUE 1, FALSE 0, a date its Excel serial,
// "" 0; only a truly empty cell is skipped.
function aNumber(value) {
  if (value === null || value === undefined) return null;
  if (value === MISSING) return 0;
  if (typeof value === 'boolean') return value ? 1 : 0;
  if (typeof value === 'number') return value;
  if (value instanceof Date) {
    return (value.getTime() - SERIAL_EPOCH) / 86400000;
  }
  if (typeof value === 'string') return 0;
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
  if (!m) throw new Error('That cell name could not be read. Use a cell name like B3.');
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

/** A defined-name source -> [sheet or null, name], or null
 * (P33-OFFICE, mirrors backend _parse_name_source): Cities,
 * Lists!Cities, 'My Lists'!Cities. A cell reference is not a
 * name, so Lists!A1 stays a range source. */
function parseNameSource(text) {
  let rest = String(text || '').trim();
  let sheet = null;
  const quoted = /^'((?:[^']|'')+)'!(.*)$/s.exec(rest);
  if (quoted) {
    sheet = quoted[1].replace(/''/g, "'");
    rest = quoted[2].trim();
  } else if (rest.includes('!')) {
    const at = rest.indexOf('!');
    sheet = rest.slice(0, at).trim() || null;
    rest = rest.slice(at + 1).trim();
    if (!sheet) return null;
  }
  const name = validDefinedName(rest);
  return name ? [sheet, name] : null;
}
function canonicalNameSource(text) {
  const parsed = parseNameSource(text);
  if (!parsed) return null;
  const [sheet, name] = parsed;
  return sheet ? `${quoteSheetName(sheet)}!${name}` : name;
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
    // P33-OFFICE: a chart may read a defined name live; the
    // stored range stays as its last-known cells.
    const nameSource = canonicalNameSource(item.name);
    if (nameSource) chart.name = nameSource;
    if (typeof item.sheet === 'string' && item.sheet.trim()) {
      chart.sheet = item.sheet.trim().slice(0, 64);
    }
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
    if (['range', 'name'].includes(item.source)
      && item.kind === 'list') {
      rule.source = item.source;
      const canonical = values.length
        ? (item.source === 'range'
          ? canonicalListSource(values[0])
          : canonicalNameSource(values[0])) : null;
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
  const text = (typeof name === 'string' ? name : '')
    .replace(/[[\]:*?/\\]/g, ' ').trim().slice(0, 31);
  return text || fallback;
}

// P32-OFFICE defined names, mirroring backend/spreadsheet.py:
// a letter, _ or \\ first, then letters/digits/_/. (unicode
// letters included); never a cell reference, a boolean, a
// known function, or an Excel built-in _xlnm.* name.
const NAME_RE = /^(?:[\p{L}_\\])[\p{L}\p{N}\p{M}_.]*$/u;
const R1C1_NAME_RE = /^[Rr](?:\d+[Cc]\d*|[Cc]\d+)?$|^[Cc]$/;
function validDefinedName(name, existing = false) {
  const text = String(name || '').trim();
  // A name a workbook already carries with an everyday
  // function's spelling (Fact the LAMBDA, P36-OFFICE)
  // predates that function here and is kept — and wins
  // at call time. Authoring a new one is still refused.
  const functionWord = KNOWN_FUNCTIONS.has(text.toUpperCase())
    && !(existing && EVERYDAY_FUNCTIONS.has(text.toUpperCase()));
  if (!text || text.length > 255 || text.endsWith('.')
      || !NAME_RE.test(text) || REF_RE.test(text)
      || R1C1_NAME_RE.test(text)
      || ['TRUE', 'FALSE'].includes(text.toUpperCase())
      || functionWord
      || text.toLowerCase().startsWith('_xlnm.')
      || text.toLowerCase().startsWith('_xlfn.')) return null;
  return text;
}
function cleanNames(raw, sheetNames) {
  if (!Array.isArray(raw)) return [];
  const canonical = new Map(sheetNames.map((n) => [n.toLowerCase(), n]));
  const names = [];
  const seen = new Set();
  for (const entry of raw.slice(0, 1000)) {
    if (names.length >= 500 || !entry || typeof entry !== 'object') continue;
    const name = validDefinedName(entry.name, true);
    let ref = String(entry.ref || '').trim();
    if (ref.startsWith('=')) ref = ref.slice(1).trim();
    if (!name || !ref || ref.length > 1000) continue;
    let sheet = null;
    if (entry.sheet !== undefined && entry.sheet !== null) {
      sheet = canonical.get(String(entry.sheet).trim().toLowerCase());
      if (!sheet) continue;
    }
    const key = `${(sheet || '').toLowerCase()}:${name.toLowerCase()}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const cleaned = { name, ref };
    if (sheet) cleaned.sheet = sheet;
    if (entry.hidden === true) cleaned.hidden = true;
    names.push(cleaned);
  }
  return names;
}

function cleanTables(raw, sheets) {
  // P51B104-F Excel tables, mirroring Python: bounded,
  // deduped by name; columns default to the header row.
  if (!Array.isArray(raw)) return [];
  const canonical = new Map(
    sheets.map((sh) => [sh.name.toLowerCase(), sh]));
  const tables = []; const seen = new Set();
  for (const entry of raw.slice(0, 200)) {
    if (tables.length >= 100 || !entry
        || typeof entry !== 'object') continue;
    const name = validDefinedName(entry.name, true);
    const sheet = canonical.get(
      String(entry.sheet || '').trim().toLowerCase());
    const ref = cleanRange(
      String(entry.ref || '').replaceAll('$', '').trim());
    if (!name || !sheet || !ref || seen.has(name.toLowerCase())) {
      continue;
    }
    const { r1, c1, c2 } = rangeBounds(ref);
    const columns = [];
    for (let offset = 0; offset <= c2 - c1; offset += 1) {
      let text = Array.isArray(entry.columns)
        ? String(entry.columns[offset] || '').trim().slice(0, 255)
        : '';
      if (!text && !entry.no_header) {
        const cell = sheet.cells[makeRef(r1, c1 + offset)];
        text = String(cell?.v || '').trim().slice(0, 255);
        if (text.startsWith('=')) text = '';
      }
      columns.push(text || `Column${offset + 1}`);
    }
    seen.add(name.toLowerCase());
    const cleaned = { name, sheet: sheet.name, ref, columns };
    if (entry.totals === true) cleaned.totals = true;
    if (entry.no_header === true) cleaned.no_header = true;
    tables.push(cleaned);
  }
  return tables;
}
function parseTableSpec(spec) {
  // Mirrors Python _parse_table_spec.
  const text = spec.trim();
  if (!text) return null;
  const parts = []; let depth = 0; let start = 0;
  for (let i = 0; i < text.length; i += 1) {
    if (text[i] === '[') depth += 1;
    else if (text[i] === ']') depth -= 1;
    else if (text[i] === ',' && depth === 0) {
      parts.push(text.slice(start, i)); start = i + 1;
    }
  }
  parts.push(text.slice(start));
  const trimmed = parts.map((part) => part.trim());
  if (trimmed.length > 2 || trimmed.some((part) => !part)) {
    return null;
  }
  let rowSpec = null; let column = null; let columnEnd = null;
  const unescape = (v) => v.trim()
    .replace(/'([\[\]#@',:])/g, '$1');
  const columnPart = (part) => {
    let m = /^\[(.*)\]\s*:\s*\[(.*)\]$/s.exec(part);
    if (m) {
      column = unescape(m[1]); columnEnd = unescape(m[2]);
      return !!(column && columnEnd);
    }
    m = /^\[(.*)\]$/s.exec(part);
    if (m) { column = unescape(m[1]); return !!column; }
    if (part.includes('[') || part.includes(']')) return false;
    column = unescape(part); return !!column;
  };
  for (const part of trimmed) {
    const inner = part.startsWith('[') && part.endsWith(']')
      && trimmed.length === 2 ? part.slice(1, -1).trim() : null;
    const lowered = (inner ?? part).toLowerCase()
      .split(/\s+/).join(' ');
    if (['#all', '#data', '#headers', '#totals', '#this row']
      .includes(lowered)) {
      if (rowSpec) return null;
      rowSpec = { '#all': 'all', '#data': 'data',
        '#headers': 'headers', '#totals': 'totals',
        '#this row': 'thisrow' }[lowered];
    } else if (lowered === '@') {
      if (rowSpec) return null;
      rowSpec = 'thisrow';
    } else if (part.startsWith('@')) {
      if (rowSpec || trimmed.length !== 1) return null;
      rowSpec = 'thisrow';
      const rest = part.slice(1).trim();
      if (rest && !columnPart(
        rest.startsWith('[') ? rest : `[${rest}]`)) return null;
    } else if (!columnPart(part)) return null;
  }
  return [rowSpec || 'data', column, columnEnd];
}

export function normalizeWorkbook(data) {
  if (!data || data.sangam_sheet !== 1 || !Array.isArray(data.sheets) || !data.sheets.length) {
    throw new Error('That workbook could not be read.');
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
      // P51B122-F, mirroring Python: a damaged cell shape (an
      // object/array value, a non-finite number) was stringified
      // into the cell ("[object Object]") with success.
      const rawValue = cell && typeof cell === 'object'
        && !Array.isArray(cell) ? cell.v : cell;
      let value;
      if (rawValue === null || rawValue === undefined) value = '';
      else if (typeof rawValue === 'boolean') {
        value = rawValue ? 'TRUE' : 'FALSE';
      } else if (typeof rawValue === 'string') value = rawValue;
      else if (typeof rawValue === 'number'
        && Number.isFinite(rawValue)) value = String(rawValue);
      else throw new Error('A cell in this sheet could not be read.');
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
  // P32-OFFICE: defined names, present only when non-empty.
  const names = cleanNames(data.names, sheets.map((sh) => sh.name));
  const tables = cleanTables(data.tables, sheets);
  const book = { sangam_sheet: 1,
    active: Math.max(0, Math.min(active, sheets.length - 1)), sheets,
    ...(names.length ? { names } : {}),
    ...(tables.length ? { tables } : {}) };
  // P51B122-F, mirroring Python: a lone surrogate kept anywhere
  // in the cleaned workbook saved, then export crashed raw.
  const stack = [book];
  while (stack.length) {
    const item = stack.pop();
    if (typeof item === 'string') {
      if (/[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/.test(item)) {  // lone surrogate only; valid pairs (emoji) are fine
        throw new Error('This spreadsheet holds damaged '
          + 'characters and could not be read.');
      }
    } else if (Array.isArray(item)) stack.push(...item);
    else if (item && typeof item === 'object') {
      stack.push(...Object.keys(item), ...Object.values(item));
    }
  }
  return book;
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

// P33-OFFICE LAMBDA value: parameters, body, captured
// LET/LAMBDA variables and sheet. Only ever called — a cell
// holding one uncalled reads #CALC!, as in Excel. Depth and
// total calls are capped in the evaluator (mirrors backend).
class LambdaValue {
  constructor(params, body, env, sheetIdx) {
    this.params = params; // [[lower name, optional], ...]
    this.body = body;
    this.env = env;
    this.sheetIdx = sheetIdx;
  }
}
const OMITTED = Symbol('omitted lambda parameter');
const MAX_LAMBDA_DEPTH = 64;
const MAX_LAMBDA_CALLS = 200000;

// P32-OFFICE: identifiers/sheet names may carry unicode
// letters, and a reference must not be the head of a longer
// name (Q1Sales is a defined name, not Q1 plus junk).
const TOKEN_RE = /\s*(?:[\p{L}_][\p{L}\p{N}\p{M}_.]*\[(?:'[\[\]#@',:]|[^\[\]]|\[(?:'[\[\]#@',:]|[^\]])*\])*\]|\[@(?:'[\[\]#@',:]|[^\[\]]|\[(?:'[\[\]#@',:]|[^\]])*\])*\]|\[\[#(?:'[\[\]#@',:]|[^\[\]]|\[(?:'[\[\]#@',:]|[^\]])*\])*\]|"(?:[^"]|"")*"|'(?:[^']|'')+'!|[\p{L}_][\p{L}\p{N}\p{M}_.]*!|\$[A-Za-z]{1,3}(?![\p{L}\p{N}\p{M}_.$])|\$\d{1,7}(?![\p{L}\p{N}\p{M}_.])|\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?|\$?[A-Za-z]{1,3}\$?\d{1,7}(?![\p{L}\p{N}\p{M}_.])|[\p{L}_][\p{L}\p{N}\p{M}_.]*|<=|>=|<>|[-+*/^&%(),:<>=#![\]?{};|@~])/yu;

function tokenize(formula) {
  const tokens = [];
  let pos = 0;
  while (pos < formula.length) {
    if (/\s/.test(formula[pos])) {
      // P51B94-F intersection space, mirroring Python:
      // only ref-ending -> ref-starting spaces operate.
      while (pos < formula.length && /\s/.test(formula[pos])) pos += 1;
      const prev = tokens[tokens.length - 1];
      if (prev && pos < formula.length) {
        TOKEN_RE.lastIndex = pos;
        const m = TOKEN_RE.exec(formula);
        if (m && m.index === pos) {
          const text = m[0].trim();
          let kind = 'op';
          if (text.includes('[') && text.endsWith(']')) kind = 'tableref';
          else if (text.startsWith('"')) kind = 'string';
          else if (text.length > 1 && text.endsWith('!')) kind = 'sheet';
          else if (/^\$[A-Za-z]{1,3}$/.test(text)) kind = 'colref';
          else if (/^\$\d+$/.test(text)) kind = 'rowref';
          else if (/^[\d.]/.test(text)) kind = 'number';
          else if (REF_RE.test(text)) kind = 'ref';
          else if (/^[\p{L}_]/u.test(text)) kind = 'ident';
          const ends = ['ref', 'ident', 'colref', 'rowref',
            'number', 'tableref'].includes(prev.kind)
            || (prev.kind === 'op'
              // P51B103-F: A1# A2:A3 intersection.
              && [')', '}', '#'].includes(prev.text));
          const starts = ['ref', 'sheet', 'ident', 'colref',
            'rowref', 'number', 'tableref'].includes(kind)
            || (kind === 'op' && text === '('
              && (prev.kind === 'ref'
                || (prev.kind === 'op'
                  && [')', '}'].includes(prev.text))));
          if (ends && starts) tokens.push({ kind: 'op', text: ' ' });
        }
      }
      continue;
    }
    TOKEN_RE.lastIndex = pos;
    const m = TOKEN_RE.exec(formula);
    if (!m || m.index !== pos) throw new CellError('#VALUE!');
    const text = m[0].trim();
    let kind = 'op';
    if (text.includes('[') && text.endsWith(']')) kind = 'tableref';
    else if (text.startsWith('"')) kind = 'string';
    else if (text.length > 1 && text.endsWith('!')) kind = 'sheet';
    else if (/^\$[A-Za-z]{1,3}$/.test(text)) kind = 'colref';
    else if (/^\$\d+$/.test(text)) kind = 'rowref';
    else if (/^[\d.]/.test(text)) kind = 'number';
    else if (REF_RE.test(text)) kind = 'ref';
    else if (/^[\p{L}_]/u.test(text)) kind = 'ident';
    tokens.push({ kind, text });
    pos = TOKEN_RE.lastIndex;
  }
  tokens.push({ kind: 'end', text: '' });
  return tokens;
}

function nameRefFormula(ref) {
  // P51B105-F Excel's unparenthesised union name
  // Jan!$A$1,Jan!$B$2, mirroring Python: a top-level
  // comma outside strings/quoted sheets is the union
  // operator, so parenthesise exactly that shape.
  let depth = 0; let inString = false; let inQuote = false;
  for (let i = 0; i < ref.length; i += 1) {
    const char = ref[i];
    if (inString) {
      if (char === '"') {
        if (ref[i + 1] === '"') i += 1; else inString = false;
      }
    } else if (inQuote) {
      if (char === "'") {
        if (ref[i + 1] === "'") i += 1; else inQuote = false;
      }
    } else if (char === '"') inString = true;
    else if (char === "'") inQuote = true;
    else if ('({['.includes(char)) depth += 1;
    else if (')}]'.includes(char)) depth -= 1;
    else if (char === ',' && depth === 0) return `=(${ref})`;
  }
  return `=${ref}`;
}
const parseCache = new Map();
function parseFormula(formula) {
  // Cached (P32-OFFICE), mirroring the Python engine: spill
  // scanning parses every formula once. Errors are not cached.
  let node = parseCache.get(formula);
  if (!node) {
    node = new Parser(tokenize(formula.slice(1))).parse();
    if (parseCache.size > 4096) parseCache.clear();
    parseCache.set(formula, node);
  }
  return node;
}

class Parser {
  constructor(tokens) { this.tokens = tokens; this.i = 0; this.depth = 0; }
  // Deterministic nesting cap, mirroring the Python engine (P31 seam).
  enter() { this.depth += 1; if (this.depth > 128) throw new CellError('#VALUE!'); }
  leave() { this.depth -= 1; }
  peek() { return this.tokens[this.i]; }
  next() { const t = this.tokens[this.i]; this.i += 1; return t; }
  isOp(v) { const t = this.peek(); return !!t && t.kind === 'op' && t.text === v; }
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
    // P51B85-F: ^ is left-associative in Excel/Sheets —
    // 2^3^2 is (2^3)^2 = 64, not 512. Unary binds tighter.
    let node = this.unary();
    while (this.isOp('^')) {
      this.next();
      node = { k: 'bin', op: '^', l: node, r: this.unary() };
    }
    return node;
  }
  unary() {
    if (this.isOp('-') || this.isOp('+')) {
      const op = this.next().text;
      this.enter();
      try { return { k: 'unary', op, v: this.unary() }; }
      finally { this.leave(); }
    }
    if (this.isOp('@')) {
      // P51B102-F implicit intersection, mirroring
      // Python: @A1:A3 picks the formula row's cell;
      // operand is one primary plus reference operators,
      // never arithmetic or % (@A1:A3% percents the pick).
      this.next(); this.enter();
      let node;
      try { node = { k: 'implicit', v: this.implicitOperand() }; }
      finally { this.leave(); }
      while (this.isOp('%')) {
        this.next(); node = { k: 'unary', op: '%', v: node };
      }
      return node;
    }
    let node = this.referenceOperators(this.primary());
    while (this.isOp('%')) { this.next(); node = { k: 'unary', op: '%', v: node }; }
    return node;
  }
  referenceOperators(node) {
    // Calling a result, LAMBDA(x,x*2)(21) (P32-OFFICE): parses
    // and reads #NAME? instead of degrading to text on export.
    while (this.isOp('(') && ['call', 'name'].includes(node.k)) {
      this.next();
      const args = this.argList();
      this.expect(')');
      node = { k: 'apply', fn: node, args };
    }
    // P51B94-F intersection; P51B103-F colon chains off
    // any reference primary (A1#:A3, INDEX(...):A3).
    while (this.isOp(' ') || this.isOp(':')
        || this.isOp('~')) {
      const op = this.next().text; this.enter();
      try {
        let right = this.primary();
        if (op === '~') {
          // P51B105-F typed LibreOffice union SUM(A1~B2),
          // mirroring Python; it read #VALUE! before.
          right = this.referenceOperators(right);
          const parts = node.k === 'union'
            ? [...node.parts] : [node];
          parts.push(...(right.k === 'union'
            ? right.parts : [right]));
          node = { k: 'union', parts };
        } else {
          node = { k: op === ' ' ? 'isect' : 'rangeof',
            l: node, r: right };
        }
      } finally { this.leave(); }
    }
    return node;
  }
  implicitOperand() {
    if (this.isOp('@')) {
      this.next(); this.enter();
      try {
        return { k: 'implicit', v: this.implicitOperand() };
      } finally { this.leave(); }
    }
    return this.referenceOperators(this.primary());
  }
  wholeKind(kind, text) {
    // P51B93-F whole column/row A:A, 1:1, mirroring Python.
    if (!this.isOp(':')) return null;
    if (kind === 'colref' || (kind === 'ident'
      && /^[A-Za-z]{1,3}$/.test(text))) return true;
    if (kind === 'rowref' || (kind === 'number'
      && /^\d+$/.test(text))) return false;
    return null;
  }
  wholeRange(sheet, first, isCol) {
    this.expect(':');
    const { kind, text } = this.next();
    if (isCol) {
      if (!['ident', 'colref'].includes(kind)
        || !/^\$?[A-Za-z]{1,3}$/.test(text)) {
        throw new CellError('#REF!');
      }
      const cols = [first, text].map(
        (t) => lettersToCol(t.replace('$', '')));
      if (!cols.every((c) => c >= 1 && c <= MAX_COLS)) {
        throw new CellError('#REF!');
      }
      return { k: 'range', sheet,
        a: `${colToLetters(cols[0])}1`,
        b: `${colToLetters(cols[1])}${MAX_ROWS}` };
    }
    if (!['number', 'rowref'].includes(kind)
      || !/^\$?\d+$/.test(text)) throw new CellError('#REF!');
    const rows = [first, text].map(
      (t) => Number(t.replace('$', '')));
    if (!rows.every((r) => r >= 1 && r <= MAX_ROWS)) {
      throw new CellError('#REF!');
    }
    return { k: 'range', sheet, a: `A${rows[0]}`,
      b: `${colToLetters(MAX_COLS)}${rows[1]}` };
  }
  range3dTail(first, second) {
    // P51B105-F whole-column/row 3D Jan:Mar!A:A / 1:1,
    // mirroring Python; it read #REF! before.
    const { kind, text } = this.next();
    if (kind === 'ref') {
      let end = text;
      if (this.isOp(':')) {
        this.next();
        const t3 = this.next();
        if (t3.kind !== 'ref') throw new CellError('#REF!');
        end = t3.text;
      }
      return { k: 'range3d', sheet: first, sheet2: second,
        a: text, b: end };
    }
    if (['ident', 'colref'].includes(kind)
        && /^\$?[A-Za-z]{1,3}$/.test(text) && this.isOp(':')) {
      this.next();
      const t3 = this.next();
      if (!['ident', 'colref'].includes(t3.kind)
          || !/^\$?[A-Za-z]{1,3}$/.test(t3.text)) {
        throw new CellError('#REF!');
      }
      const cols = [text, t3.text].map(
        (s) => lettersToCol(s.replace('$', '')));
      if (!cols.every((c) => c >= 1 && c <= MAX_COLS)) {
        throw new CellError('#REF!');
      }
      return { k: 'range3d', sheet: first, sheet2: second,
        a: `${colToLetters(cols[0])}1`,
        b: `${colToLetters(cols[1])}${MAX_ROWS}` };
    }
    if (['number', 'rowref'].includes(kind)
        && /^\$?\d+$/.test(text) && this.isOp(':')) {
      this.next();
      const t3 = this.next();
      if (!['number', 'rowref'].includes(t3.kind)
          || !/^\$?\d+$/.test(t3.text)) {
        throw new CellError('#REF!');
      }
      const rows = [text, t3.text].map(
        (s) => Number(s.replace('$', '')));
      if (!rows.every((r) => r >= 1 && r <= MAX_ROWS)) {
        throw new CellError('#REF!');
      }
      return { k: 'range3d', sheet: first, sheet2: second,
        a: `A${rows[0]}`,
        b: `${colToLetters(MAX_COLS)}${rows[1]}` };
    }
    throw new CellError('#REF!');
  }
  primary() {
    let { kind, text } = this.next();
    if (kind === 'tableref') {
      // P51B104-F structured reference, mirroring Python.
      if (text.startsWith('[')) {
        return { k: 'table', name: null, spec: text.slice(1, -1) };
      }
      const at = text.indexOf('[');
      return { k: 'table', name: text.slice(0, at),
        spec: text.slice(at + 1, -1) };
    }
    if (kind === 'colref' || kind === 'rowref') {
      return this.wholeRange(null, text, kind === 'colref');
    }
    if (kind === 'number') {
      if (this.wholeKind(kind, text) === false) {
        return this.wholeRange(null, text, false);
      }
      return { k: 'num', v: Number(text) };
    }
    if (kind === 'string') return { k: 'str', v: text.slice(1, -1).replace(/""/g, '"') };
    if (kind === 'op' && text === '(') {
      this.enter();
      let node;
      try {
        node = this.comparison();
        if (this.isOp(',')) { // P51B94-F union (A1,B2)
          const parts = [node];
          while (this.isOp(',')) {
            this.next(); parts.push(this.comparison());
          }
          node = { k: 'union', parts };
        }
      } finally { this.leave(); }
      this.expect(')');
      return node;
    }
    if (kind === 'op' && text === '#') {
      // An error literal (P43-OFFICE), mirroring
      // Python: #VALUE!/#N/A/… are values ERROR.TYPE
      // and ISERR read; anything else stays #REF!.
      let literal = '#';
      while (['ident', 'number', 'sheet']
          .includes(this.peek().kind)
          || ['/', '!', '?'].includes(this.peek().text)) {
        literal += this.next().text;
        if (literal.endsWith('!') || literal.endsWith('?')) break;
      }
      const code = literal.toUpperCase();
      if (['#NULL!', '#DIV/0!', '#VALUE!', '#REF!',
        '#NAME?', '#NUM!', '#N/A', '#GETTING_DATA']
        .includes(code)) return { k: 'error', code };
      throw new CellError('#REF!');
    }
    if (kind === 'op' && text === '[') {
      // An optional LAMBDA parameter, [y] (P33-OFFICE):
      // [name] followed by , or ).
      const ahead = this.tokens.slice(this.i, this.i + 3);
      if (ahead.length === 3 && ahead[0].kind === 'ident'
        && ahead[1].kind === 'op' && ahead[1].text === ']'
        && ahead[2].kind === 'op'
        && [',', ')'].includes(ahead[2].text)) {
        this.next(); this.next();
        return { k: 'optional', name: ahead[0].text };
      }
      // External-workbook reference (P31-OFFICE): never opened.
      while (this.peek().text !== ']' && this.peek().kind !== 'end') this.next();
      if (this.peek().text === ']') this.next();
      if (this.peek().kind === 'sheet') this.next();
      if (this.peek().kind === 'ref') {
        this.next();
        if (this.isOp(':')) {
          this.next();
          if (['sheet', 'ref'].includes(this.peek().kind)) this.next();
          if (this.peek().kind === 'ref') this.next();
        }
      }
      throw new CellError('#REF!');
    }
    if (kind === 'op' && text === '{') {
      // P51B92-F array constant {1,2;3,4}, mirroring Python.
      this.enter();
      let rows;
      try {
        rows = [[this.arrayElement()]];
        while (this.isOp(',') || this.isOp(';')) {
          const sep = this.next().text;
          if (sep === ';') rows.push([]);
          rows[rows.length - 1].push(this.arrayElement());
        }
        this.expect('}');
      } finally { this.leave(); }
      if (new Set(rows.map((r) => r.length)).size !== 1) {
        throw new CellError('#VALUE!');
      }
      return { k: 'array', rows };
    }
    let sheet = null;
    if (kind === 'sheet') {
      sheet = text.slice(0, -1);
      if (sheet.startsWith("'")) sheet = sheet.slice(1, -1).replace(/''/g, "'");
      if (sheet.includes(':')) {
        // P51B96-F 3D quoted span 'My Sheet:Other
        // Sheet'!A1:B2, mirroring Python.
        const [first, second] = sheet.split(/:(.*)/s)
          .filter((s) => s !== '');
        if (!first || !second) throw new CellError('#REF!');
        return this.range3dTail(first, second);
      }
      ({ kind, text } = this.next());
      if (kind === 'op' && text === '#') {
        // Data!#REF! (P32-OFFICE): a deleted name target.
        while (this.peek().kind === 'ident') this.next();
        if (this.isOp('!')) this.next();
        throw new CellError('#REF!');
      }
    }
    if (sheet === null && kind === 'ident') {
      // P51B96-F Jan:Mar!A1:B2, mirroring Python (Jan
      // is three letters; whole-column claimed it).
      const ahead = this.tokens.slice(this.i, this.i + 3);
      if (ahead.length === 3 && ahead[0].kind === 'op'
          && ahead[0].text === ':' && ahead[1].kind === 'sheet'
          && ['ref', 'ident', 'colref', 'number', 'rowref']
            .includes(ahead[2].kind)) {
        this.next();
        let second = this.next().text.slice(0, -1);
        if (second.startsWith("'")) {
          second = second.slice(1, -1).replace(/''/g, "'");
        }
        return this.range3dTail(text, second);
      }
    }
    const whole = this.wholeKind(kind, text);
    if (whole !== null) return this.wholeRange(sheet, text, whole);
    if (kind === 'ref') {
      if (this.isOp('(')) return this.call(text, sheet);
      if (this.isOp(':')) {
        const ahead = this.tokens.slice(this.i, this.i + 3);
        if (sheet === null && ahead.length === 3
            && ahead[1].kind === 'sheet'
            && ['ref', 'ident', 'colref', 'number', 'rowref']
              .includes(ahead[2].kind)) {
          // P51B96-F Q1:Q2!A1 first sheet ref-shaped.
          this.next();
          let second = this.next().text.slice(0, -1);
          if (second.startsWith("'")) {
            second = second.slice(1, -1).replace(/''/g, "'");
          }
          return this.range3dTail(text, second);
        }
        this.next();
        let t2 = this.next();
        let sheet2 = null;
        if (t2.kind === 'sheet') {
          sheet2 = t2.text.slice(0, -1);
          if (sheet2.startsWith("'")) {
            sheet2 = sheet2.slice(1, -1).replace(/''/g, "'");
          }
          t2 = this.next();
        }
        if (t2.kind !== 'ref') throw new CellError('#REF!');
        if (sheet2 !== null && (sheet === null
            || sheet2.toLowerCase() !== sheet.toLowerCase())) {
          // P51B96-F Jan!A1:Mar!B2 (ODS import form);
          // second sheet was silently dropped.
          return { k: 'range3d', sheet, sheet2,
            a: text, b: t2.text };
        }
        return { k: 'range', sheet, a: text, b: t2.text };
      }
      if (this.isOp('#')) { // spill reference AA1# (P31-OFFICE)
        this.next();
        return { k: 'spill', sheet, ref: text };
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
      // A bare name (P32-OFFICE): LET variable or defined name.
      return { k: 'name', sheet, name: text };
    }
    throw new CellError('#VALUE!');
  }
  arrayElement() {
    let sign = 1;
    while (this.isOp('-') || this.isOp('+')) {
      if (this.next().text === '-') sign = -sign;
    }
    const { kind, text } = this.next();
    if (kind === 'number') return sign * Number(text);
    if (sign < 0) throw new CellError('#VALUE!');
    if (kind === 'string') return text.slice(1, -1).replace(/""/g, '"');
    if (kind === 'ident' && ['TRUE', 'FALSE'].includes(text.toUpperCase())) {
      return text.toUpperCase() === 'TRUE';
    }
    if (kind === 'op' && text === '#') {
      let literal = '#';
      while (['ident', 'number', 'sheet'].includes(this.peek().kind)
          || ['/', '!', '?'].includes(this.peek().text)) {
        literal += this.next().text;
        if (literal.endsWith('!') || literal.endsWith('?')) break;
      }
      const code = literal.toUpperCase();
      if (['#NULL!', '#DIV/0!', '#VALUE!', '#REF!', '#NAME?',
        '#NUM!', '#N/A', '#GETTING_DATA'].includes(code)) {
        return new CellError(code);
      }
    }
    throw new CellError('#VALUE!');
  }
  // Arguments after '(', up to but not consuming ')'. An
  // omitted argument — F(1,,3), F(1,), F(,3) (P38-OFFICE)
  // — is a {k:'missing'} node counted in the arity; a
  // bare F() stays zero arguments. Mirrors the Python twin.
  argList() {
    const args = [];
    this.enter();
    try {
      if (this.isOp(')')) return args;
      for (;;) {
        if (this.isOp(',') || this.isOp(')')) {
          args.push({ k: 'missing' });
        } else {
          args.push(this.comparison());
        }
        if (!this.isOp(',')) return args;
        this.next();
      }
    } finally { this.leave(); }
  }
  call(name, sheet) {
    // A sheet-qualified call (Data!LocalFn(3), P33-OFFICE)
    // reads that sheet's local defined-name LAMBDA.
    this.expect('(');
    const args = this.argList();
    this.expect(')');
    let upper = name.toUpperCase();
    for (const prefix of ['_XLFN._XLWS.', '_XLFN.', 'COM.MICROSOFT.']) {
      if (upper.startsWith(prefix)) { upper = upper.slice(prefix.length); break; }
    }
    if (upper === 'ANCHORARRAY' && sheet === null
        && args.length === 1 && args[0].k === 'ref') {
      // P51B103-F: Excel stores A1# in XLSX as
      // _xlfn.ANCHORARRAY(A1); same node as A1#.
      return { k: 'spill', sheet: args[0].sheet, ref: args[0].ref };
    }
    return { k: 'call', name: upper, args, sheet };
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
  // An error element from a tolerant array evaluation
  // (P43-OFFICE) stays an error.
  if (value instanceof CellError) throw value;
  if (value === MISSING) return 0;
  if (typeof value === 'boolean') return value ? 1 : 0;
  if (typeof value === 'number') return value;
  if (value === null || value === undefined) return 0;
  if (typeof value === 'string' && NUM_RE.test(value.trim())) return Number(value.trim());
  if (typeof value === 'string') {
    const indian = indianNumber(value);
    if (indian !== null) return indian;
  }
  throw new CellError('#VALUE!');
}

export function valueToText(value) {
  if (value instanceof CellError) throw value;
  if (value instanceof LambdaValue) throw new CellError('#CALC!');
  if (value === OMITTED) throw new CellError('#VALUE!');
  if (value === MISSING || value === null
    || value === undefined) return '';
  if (typeof value === 'boolean') return value ? 'TRUE' : 'FALSE';
  if (value instanceof Date) return value.toISOString().slice(0, 10);
  return String(value);
}

function toBool(value) {
  if (value instanceof CellError) throw value;
  if (value === MISSING) return false;
  if (typeof value === 'boolean') return value;
  if (typeof value === 'number') return value !== 0;
  if (typeof value === 'string' && /^(TRUE|FALSE)$/i.test(value.trim())) {
    return value.trim().toUpperCase() === 'TRUE';
  }
  throw new CellError('#VALUE!');
}


// P47-OFFICE: Bessel functions of integer order,
// mirroring backend/spreadsheet.py exactly — series
// for moderate x, Hankel asymptotic expansion for
// x >= 15 with order <= x/2. Overflow and an
// order/argument pair past the iteration cap are an
// honest #NUM!.
const EULER_GAMMA = 0.5772156649015329;
const BESSEL_CAP = 200000;
function besselLgamma(x0) {
  const coeff = [0.99999999999980993, 676.5203681218851,
    -1259.1392167224028, 771.32342877765313,
    -176.61502916214059, 12.507343278686905,
    -0.13857109526572012, 9.9843695780195716e-6,
    1.5056327351493116e-7];
  if (x0 < 0.5) {
    return Math.log(Math.PI)
      - Math.log(Math.abs(Math.sin(Math.PI * x0)))
      - besselLgamma(1 - x0);
  }
  const x = x0 - 1;
  let total = coeff[0];
  for (let i = 1; i < 9; i += 1) total += coeff[i] / (x + i);
  const t = x + 7.5;
  return 0.5 * Math.log(2 * Math.PI)
    + (x + 0.5) * Math.log(t) - t + Math.log(total);
}
function besselSeriesJi(kind, x, n) {
  if (x === 0) return n === 0 ? 1 : 0;
  let term = Math.exp(n * Math.log(x / 2)
    - besselLgamma(n + 1));
  if (!Number.isFinite(term)) throw new CellError('#NUM!');
  let total = term;
  const quarter = (x / 2) * (x / 2);
  for (let k = 1; k <= BESSEL_CAP; k += 1) {
    term *= (kind === 'J' ? -quarter : quarter) / (k * (k + n));
    total += term;
    if (k > x
        && Math.abs(term) <= 1e-17 * Math.max(1, Math.abs(total))) {
      return total;
    }
  }
  throw new CellError('#NUM!');
}
function besselAsymptotic(kind, x, n) {
  const terms = [1];
  let term = 1;
  for (let k = 1; k <= 200; k += 1) {
    const nxt = term * (4 * n * n - (2 * k - 1) ** 2)
      / (8 * k * x);
    if (Math.abs(nxt) >= Math.abs(term)) break;
    terms.push(nxt);
    term = nxt;
    if (Math.abs(term) < 1e-18) break;
  }
  if (kind === 'I') {
    const total = terms.reduce(
      (sum, t, k) => sum + (k % 2 === 0 ? t : -t), 0);
    const result = Math.exp(x) / Math.sqrt(2 * Math.PI * x)
      * total;
    if (!Number.isFinite(result)) {
      throw new CellError('#NUM!');
    }
    return result;
  }
  if (kind === 'K') {
    return Math.sqrt(Math.PI / (2 * x)) * Math.exp(-x)
      * terms.reduce((a, b) => a + b, 0);
  }
  let even = 0;
  let odd = 0;
  terms.forEach((t, k) => {
    const signed = Math.floor(k / 2) % 2 === 0 ? t : -t;
    if (k % 2 === 0) even += signed;
    else odd += signed;
  });
  const angle = x - (n / 2 + 0.25) * Math.PI;
  const scale = Math.sqrt(2 / (Math.PI * x));
  return kind === 'J'
    ? scale * (even * Math.cos(angle) - odd * Math.sin(angle))
    : scale * (even * Math.sin(angle) + odd * Math.cos(angle));
}
function besselSeriesKy(kind, x, n) {
  if (n > 100000) throw new CellError('#NUM!');
  const logHalf = Math.log(x / 2);
  const quarter = (x / 2) * (x / 2);
  let first = 0;
  if (n > 0) {
    const q = kind === 'Y' ? quarter : -quarter;
    let u = 1;
    let totalU = 1;
    for (let k = 1; k < n; k += 1) {
      u *= q / (k * (n - k));
      totalU += u;
    }
    const magnitude = Math.exp(besselLgamma(n) - n * logHalf);
    if (!Number.isFinite(magnitude)) {
      throw new CellError('#NUM!');
    }
    first = magnitude * totalU / (kind === 'Y' ? Math.PI : 2);
    if (kind === 'Y') first = -first;
  }
  const q = kind === 'Y' ? -quarter : quarter;
  let harmonicK = 0;
  let harmonicNk = 0;
  for (let i = 1; i <= n; i += 1) harmonicNk += 1 / i;
  let term = 1;
  let total = 0;
  let done = false;
  for (let k = 0; k < BESSEL_CAP; k += 1) {
    const piece = (harmonicK + harmonicNk - 2 * EULER_GAMMA)
      * term;
    total += piece;
    const next = k + 1;
    harmonicK += 1 / next;
    harmonicNk += 1 / (n + next);
    term *= q / (next * (n + next));
    if (next > x && Math.abs(piece)
        <= 1e-17 * Math.max(1, Math.abs(total))) {
      done = true;
      break;
    }
  }
  if (!done) throw new CellError('#NUM!');
  const factor = Math.exp(n * logHalf - besselLgamma(n + 1));
  if (!Number.isFinite(factor)) throw new CellError('#NUM!');
  if (kind === 'Y') {
    return first + (2 / Math.PI) * logHalf
      * besselSeriesJi('J', x, n) - factor * total / Math.PI;
  }
  const sign = n % 2 ? -1 : 1;
  return first - sign * logHalf * besselSeriesJi('I', x, n)
    + sign * factor * total / 2;
}
function besselValue(kind, x, n) {
  let result;
  if (kind === 'J' || kind === 'I') {
    const ax = Math.abs(x);
    result = ax >= 15 && n <= ax / 2
      ? besselAsymptotic(kind, ax, n)
      : besselSeriesJi(kind, ax, n);
    if (x < 0 && n % 2 === 1) result = -result;
  } else if (x >= 15 && n <= x / 2) {
    result = besselAsymptotic(kind, x, n);
  } else {
    result = besselSeriesKy(kind, x, n);
  }
  if (!Number.isFinite(result)) throw new CellError('#NUM!');
  return result;
}

// P45-OFFICE: engineering conversions, mirroring
// backend/spreadsheet.py exactly. Base values are
// two's complement at a fixed width (binary 10
// bits, octal 30, hex 40). CONVERT factors are the
// exact definitions (LibreOffice carries slightly
// stale constants for a few units and wrong ones
// for flb/MTON); pond/acre are LibreOffice
// spellings. A metric prefix scales by its
// multiplier to the unit's power (km2/km3);
// power null refuses prefixes.
const BASE_WIDTHS = { BIN: [2, 10], OCT: [8, 30],
  HEX: [16, 40] };
const BASE_CONVERSIONS = {
  BIN2DEC: ['BIN', 'DEC'], BIN2HEX: ['BIN', 'HEX'],
  BIN2OCT: ['BIN', 'OCT'], DEC2BIN: ['DEC', 'BIN'],
  DEC2HEX: ['DEC', 'HEX'], DEC2OCT: ['DEC', 'OCT'],
  HEX2BIN: ['HEX', 'BIN'], HEX2DEC: ['HEX', 'DEC'],
  HEX2OCT: ['HEX', 'OCT'], OCT2BIN: ['OCT', 'BIN'],
  OCT2DEC: ['OCT', 'DEC'], OCT2HEX: ['OCT', 'HEX'],
};
const CONVERT_UNITS = {
  "g": ["mass", 1, 1],
  "sg": ["mass", 14593.902937206361, null],
  "lbm": ["mass", 453.59237, null],
  "u": ["mass", 1.6605390666e-24, 1],
  "ozm": ["mass", 28.349523125, null],
  "grain": ["mass", 0.06479891, null],
  "cwt": ["mass", 45359.237, null],
  "shweight": ["mass", 45359.237, null],
  "uk_cwt": ["mass", 50802.34544, null],
  "lcwt": ["mass", 50802.34544, null],
  "hweight": ["mass", 50802.34544, null],
  "stone": ["mass", 6350.29318, null],
  "ton": ["mass", 907184.74, null],
  "uk_ton": ["mass", 1016046.9088, null],
  "LTON": ["mass", 1016046.9088, null],
  "brton": ["mass", 1016046.9088, null],
  "m": ["distance", 1, 1],
  "mi": ["distance", 1609.344, null],
  "Nmi": ["distance", 1852, null],
  "in": ["distance", 0.0254, null],
  "ft": ["distance", 0.3048, null],
  "yd": ["distance", 0.9144, null],
  "ang": ["distance", 1e-10, 1],
  "ell": ["distance", 1.143, null],
  "ly": ["distance", 9460528000000000.0, 1],
  "parsec": ["distance", 3.08567785708313e+16, 1],
  "pc": ["distance", 3.08567785708313e+16, 1],
  "Picapt": ["distance", 0.000352777777777778, null],
  "Pica": ["distance", 0.000352777777777778, null],
  "pica": ["distance", 0.00423333333333333, null],
  "survey_mi": ["distance", 1609.34721869444, null],
  "yr": ["time", 31557600, null],
  "day": ["time", 86400, null],
  "d": ["time", 86400, null],
  "hr": ["time", 3600, null],
  "mn": ["time", 60, null],
  "min": ["time", 60, null],
  "sec": ["time", 1, 1],
  "s": ["time", 1, 1],
  "Pa": ["pressure", 1, 1],
  "p": ["pressure", 1, 1],
  "atm": ["pressure", 101325, 1],
  "at": ["pressure", 101325, 1],
  "mmHg": ["pressure", 133.322387415, 1],
  "psi": ["pressure", 6894.757293168361, null],
  "Torr": ["pressure", 133.32236842105263, null],
  "N": ["force", 1, 1],
  "dyn": ["force", 1e-05, 1],
  "dy": ["force", 1e-05, 1],
  "lbf": ["force", 4.4482216152605, null],
  "pond": ["force", 0.00980665, 1],
  "J": ["energy", 1, 1],
  "e": ["energy", 1e-07, 1],
  "c": ["energy", 4.184, 1],
  "cal": ["energy", 4.1868, 1],
  "eV": ["energy", 1.602176634e-19, 1],
  "ev": ["energy", 1.602176634e-19, 1],
  "HPh": ["energy", 2684519.537696173, null],
  "hh": ["energy", 2684519.537696173, null],
  "Wh": ["energy", 3600, 1],
  "wh": ["energy", 3600, 1],
  "flb": ["energy", 1.3558179483314003, null],
  "BTU": ["energy", 1055.05585262, null],
  "btu": ["energy", 1055.05585262, null],
  "HP": ["power", 745.6998715822702, null],
  "h": ["power", 745.6998715822702, null],
  "PS": ["power", 735.49875, null],
  "W": ["power", 1, 1],
  "w": ["power", 1, 1],
  "T": ["magnetism", 1, 1],
  "ga": ["magnetism", 0.0001, 1],
  "C": ["temperature", 1, null],
  "cel": ["temperature", 1, null],
  "F": ["temperature", 1, null],
  "fah": ["temperature", 1, null],
  "K": ["temperature", 1, 1],
  "kel": ["temperature", 1, 1],
  "Rank": ["temperature", 1, null],
  "Reau": ["temperature", 1, null],
  "tsp": ["volume", 0.00492892159375, null],
  "tspm": ["volume", 0.005, null],
  "tbs": ["volume", 0.01478676478125, null],
  "oz": ["volume", 0.0295735295625, null],
  "cup": ["volume", 0.2365882365, null],
  "pt": ["volume", 0.473176473, null],
  "us_pt": ["volume", 0.473176473, null],
  "uk_pt": ["volume", 0.56826125, null],
  "qt": ["volume", 0.946352946, null],
  "uk_qt": ["volume", 1.1365225, null],
  "gal": ["volume", 3.785411784, null],
  "uk_gal": ["volume", 4.54609, null],
  "l": ["volume", 1, 1],
  "L": ["volume", 1, 1],
  "lt": ["volume", 1, 1],
  "ang3": ["volume", 1e-27, 3],
  "ang^3": ["volume", 1e-27, 3],
  "barrel": ["volume", 158.987294928, null],
  "bushel": ["volume", 35.23907016688, null],
  "ft3": ["volume", 28.316846592, null],
  "ft^3": ["volume", 28.316846592, null],
  "in3": ["volume", 0.016387064, null],
  "in^3": ["volume", 0.016387064, null],
  "ly3": ["volume", 8.467322986064371e+50, null],
  "ly^3": ["volume", 8.467322986064371e+50, null],
  "m3": ["volume", 1000, 3],
  "m^3": ["volume", 1000, 3],
  "mi3": ["volume", 4168181825440.58, null],
  "mi^3": ["volume", 4168181825440.58, null],
  "yd3": ["volume", 764.554857984, null],
  "yd^3": ["volume", 764.554857984, null],
  "Nmi3": ["volume", 6352182208000, null],
  "Nmi^3": ["volume", 6352182208000, null],
  "Picapt3": ["volume", 4.3903956618655686e-08, null],
  "Picapt^3": ["volume", 4.3903956618655686e-08, null],
  "Pica3": ["volume", 4.3903956618655686e-08, null],
  "Pica^3": ["volume", 4.3903956618655686e-08, null],
  "GRT": ["volume", 2831.6846592, null],
  "regton": ["volume", 2831.6846592, null],
  "MTON": ["volume", 1132.67386368, null],
  "uk_acre": ["area", 4046.8564224, null],
  "us_acre": ["area", 4046.87260987425, null],
  "acre": ["area", 4046.8564224, null],
  "ang2": ["area", 1e-20, 2],
  "ang^2": ["area", 1e-20, 2],
  "ar": ["area", 100, 1],
  "ft2": ["area", 0.09290304, null],
  "ft^2": ["area", 0.09290304, null],
  "ha": ["area", 10000, null],
  "in2": ["area", 0.00064516, null],
  "in^2": ["area", 0.00064516, null],
  "ly2": ["area", 8.9501590038784e+31, null],
  "ly^2": ["area", 8.9501590038784e+31, null],
  "m2": ["area", 1, 2],
  "m^2": ["area", 1, 2],
  "Morgen": ["area", 2500, null],
  "mi2": ["area", 2589988.110336, null],
  "mi^2": ["area", 2589988.110336, null],
  "Nmi2": ["area", 3429904, null],
  "Nmi^2": ["area", 3429904, null],
  "Picapt2": ["area", 1.2445216049382715e-07, null],
  "Picapt^2": ["area", 1.2445216049382715e-07, null],
  "Pica2": ["area", 1.2445216049382715e-07, null],
  "Pica^2": ["area", 1.2445216049382715e-07, null],
  "yd2": ["area", 0.83612736, null],
  "yd^2": ["area", 0.83612736, null],
  "bit": ["information", 1, 1],
  "byte": ["information", 8, 1],
  "admkn": ["speed", 0.5144444, null],
  "kn": ["speed", 0.5144444444444445, null],
  "m/h": ["speed", 0.0002777777777777778, 1],
  "m/hr": ["speed", 0.0002777777777777778, 1],
  "m/s": ["speed", 1, 1],
  "m/sec": ["speed", 1, 1],
  "mph": ["speed", 0.44704, null],
};
const CONVERT_PREFIXES = {
  Y: 1e24, Z: 1e21, E: 1e18, P: 1e15, T: 1e12,
  G: 1e9, M: 1e6, k: 1e3, h: 1e2, da: 1e1, e: 1e1,
  d: 1e-1, c: 1e-2, m: 1e-3, u: 1e-6, n: 1e-9,
  p: 1e-12, f: 1e-15, a: 1e-18, z: 1e-21, y: 1e-24,
};
const CONVERT_BINARY_PREFIXES = {
  Yi: 2 ** 80, Zi: 2 ** 70, Ei: 2 ** 60, Pi: 2 ** 50,
  Ti: 2 ** 40, Gi: 2 ** 30, Mi: 2 ** 20, ki: 2 ** 10,
};
function convertUnit(text) {
  // [group, factor, base name]; unknown is #N/A.
  // Exact spellings win first ("min" a minute, "c"
  // a calorie, "h" horsepower).
  if (Object.hasOwn(CONVERT_UNITS, text)) {
    const [group, factor] = CONVERT_UNITS[text];
    return [group, factor, text];
  }
  for (const [prefixes, binary] of [
    [CONVERT_BINARY_PREFIXES, true],
    [CONVERT_PREFIXES, false]]) {
    const ordered = Object.keys(prefixes)
      .sort((x, y) => y.length - x.length);
    for (const prefix of ordered) {
      if (!text.startsWith(prefix)) continue;
      const rest = text.slice(prefix.length);
      if (!Object.hasOwn(CONVERT_UNITS, rest)) continue;
      const [group, factor, power] = CONVERT_UNITS[rest];
      if (power === null) continue;
      if (binary && group !== 'information') continue;
      return [group, factor * prefixes[prefix] ** power,
        rest];
    }
  }
  throw new CellError('#N/A');
}
function convertTemperature(number, fromUnit, toUnit) {
  const [, fromFactor, fromBase] = fromUnit;
  const [, toFactor, toBase] = toUnit;
  let celsius;
  if (fromBase === 'C' || fromBase === 'cel') {
    celsius = number;
  } else if (fromBase === 'F' || fromBase === 'fah') {
    celsius = (number - 32) * 5 / 9;
  } else if (fromBase === 'K' || fromBase === 'kel') {
    celsius = number * fromFactor - 273.15;
  } else if (fromBase === 'Rank') {
    celsius = number * 5 / 9 - 273.15;
  } else {
    celsius = number * 1.25;
  }
  if (toBase === 'C' || toBase === 'cel') return celsius;
  if (toBase === 'F' || toBase === 'fah') {
    return celsius * 9 / 5 + 32;
  }
  if (toBase === 'K' || toBase === 'kel') {
    return (celsius + 273.15) / toFactor;
  }
  if (toBase === 'Rank') return (celsius + 273.15) * 9 / 5;
  return celsius / 1.25;
}
// Complex numbers ride as text ("3+4i", "3+4j").
// Parsing is strict: no spaces, suffix i or j only.
const COMPLEX_NUM = '(?:\\d+\\.?\\d*|\\.\\d+)'
  + '(?:[eE][+-]?\\d+)?';
const COMPLEX_RE = new RegExp(
  `^([+-]?${COMPLEX_NUM})?`
  + `([+-](?:${COMPLEX_NUM})?[ij])?$`);
const COMPLEX_IMAG_RE = new RegExp(
  `^([+-]?(?:${COMPLEX_NUM})?)([ij])$`);
function parseComplex(value) {
  if (value === null || value === undefined
      || value === MISSING) return [0, 0, null];
  if (typeof value === 'boolean') {
    return [value ? 1 : 0, 0, null];
  }
  if (typeof value === 'number') return [value, 0, null];
  if (typeof value !== 'string' || !value) {
    throw new CellError('#NUM!');
  }
  let match = COMPLEX_IMAG_RE.exec(value);
  if (match) {
    const coeff = match[1];
    const imag = coeff === '' || coeff === '+' ? 1
      : coeff === '-' ? -1 : Number(coeff);
    return [0, imag, match[2]];
  }
  match = COMPLEX_RE.exec(value);
  if (!match || (match[1] === undefined
      && match[2] === undefined)) {
    throw new CellError('#NUM!');
  }
  const real = match[1] ? Number(match[1]) : 0;
  if (!match[2]) return [real, 0, null];
  const coeff = match[2].slice(0, -1);
  const imag = coeff === '+' ? 1
    : coeff === '-' ? -1 : Number(coeff);
  return [real, imag, match[2].slice(-1)];
}
function complexNumberText(value) {
  // 15 significant digits, plain between 1e-4 and
  // 1e15, scientific outside; built from
  // toExponential(14) like the Python .14e form.
  if (value === 0) return '0';
  const sign = value < 0 ? '-' : '';
  const [mantissa, expText] = Math.abs(value)
    .toExponential(14).split('e');
  const exponent = Number(expText);
  const digits = mantissa.replace('.', '')
    .replace(/0+$/, '') || '0';
  if (exponent >= -4 && exponent < 15) {
    let plain;
    if (exponent >= digits.length - 1) {
      plain = digits
        + '0'.repeat(exponent - digits.length + 1);
    } else if (exponent >= 0) {
      plain = `${digits.slice(0, exponent + 1)}.`
        + digits.slice(exponent + 1);
    } else {
      plain = `0.${'0'.repeat(-exponent - 1)}${digits}`;
    }
    return sign + plain;
  }
  const head = digits[0]
    + (digits.length > 1 ? `.${digits.slice(1)}` : '');
  return `${sign}${head}e${exponent >= 0 ? '+' : '-'}`
    + String(Math.abs(exponent)).padStart(2, '0');
}
function complexText(real, imag, suffix) {
  if (imag === 0) return complexNumberText(real);
  if (real === 0) {
    if (imag === 1) return suffix;
    if (imag === -1) return `-${suffix}`;
    return complexNumberText(imag) + suffix;
  }
  const coeff = Math.abs(imag) === 1 ? ''
    : complexNumberText(Math.abs(imag));
  return complexNumberText(real)
    + (imag > 0 ? '+' : '-') + coeff + suffix;
}
function complexResult(real, imag, suffix) {
  if (!Number.isFinite(real) || !Number.isFinite(imag)) {
    throw new CellError('#NUM!');
  }
  return complexText(real, imag, suffix);
}
function complexDivide(a, b, c, d) {
  if (c === 0 && d === 0) throw new CellError('#NUM!');
  const scale = c * c + d * d;
  return [(a * c + b * d) / scale,
    (b * c - a * d) / scale];
}

// P30-OFFICE daily-driver formula parity, mirroring
// backend/spreadsheet.py: wildcards, criteria, lookups.
function compareValues(op, left, right) {
  let a; let b;
  let l = left; let r = right;
  if (l === MISSING) l = null;
  if (r === MISSING) r = null;
  // P51B85-F: Excel type order — number (a date is its
  // serial) < text < FALSE < TRUE; equality only within
  // one type. A blank adopts the other side's type.
  if (l === null || l === undefined) {
    l = typeof r === 'string' ? '' : (typeof r === 'boolean' ? false : 0);
  }
  if (r === null || r === undefined) {
    r = typeof l === 'string' ? '' : (typeof l === 'boolean' ? false : 0);
  }
  const key = (v) => {
    if (typeof v === 'boolean') return [2, v ? 1 : 0];
    if (typeof v === 'string') return [1, v.toLowerCase()];
    if (v instanceof Date) return [0, (v.getTime() - SERIAL_EPOCH) / 86400000];
    return [0, toNumber(v)];
  };
  const [rankA, valA] = key(l);
  const [rankB, valB] = key(r);
  if (rankA !== rankB) { a = rankA; b = rankB; } else { a = valA; b = valB; }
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

// P37-OFFICE: the REGEX* family runs on a small Pike-VM
// engine written here (mirroring backend/spreadsheet.py),
// never on JS RegExp: a user's pattern is untrusted
// input, and a backtracking engine can be hung by one
// cell (ReDoS). The VM simulates every thread at once,
// so a search costs O(text x program) with a hard step
// budget past which the cell reads #VALUE! — bounded,
// never a hang. Supported syntax and refusals match the
// Python engine exactly (see its comment).
const REGEX_MAX_PATTERN = 1000;
const REGEX_MAX_TEXT = 32767;
const REGEX_MAX_PROGRAM = 4000;
const REGEX_MAX_REPEAT = 10000;
const REGEX_STEP_BUDGET = 3000000;
const REGEX_WORD = new Set(
  'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_');
function regexFold(ch) {
  const lowered = ch.toLowerCase();
  return [...lowered].length === 1 ? lowered : ch;
}
class RegexParser {
  constructor(pattern) {
    this.pattern = [...pattern];
    this.i = 0;
    this.groups = 0;
    this.ignoreCase = false;
    this.dotall = false;
    const m = /^\(\?([is]+)\)/.exec(pattern);
    if (m) {
      this.ignoreCase = m[1].includes('i');
      this.dotall = m[1].includes('s');
      this.i = m[0].length;
    }
  }
  peek() {
    return this.i < this.pattern.length
      ? this.pattern[this.i] : '';
  }
  fail() { throw new CellError('#VALUE!'); }
  parse() {
    const node = this.alt();
    if (this.i !== this.pattern.length) this.fail();
    return node;
  }
  alt() {
    const branches = [this.concat()];
    while (this.peek() === '|') {
      this.i += 1;
      branches.push(this.concat());
    }
    return branches.length === 1
      ? branches[0] : ['alt', branches];
  }
  concat() {
    const items = [];
    while (this.i < this.pattern.length
      && this.peek() !== '|' && this.peek() !== ')') {
      items.push(this.repeat());
    }
    if (!items.length) return ['empty'];
    return items.length === 1 ? items[0] : ['concat', items];
  }
  repeat() {
    const atom = this.atom();
    const ch = this.peek();
    if (!ch || !'*+?{'.includes(ch)) return atom;
    let low; let high;
    if (ch === '{') {
      const m = /^\{(\d+)(?:,(\d*))?\}/
        .exec(this.pattern.slice(this.i).join(''));
      if (!m) return atom; // a literal brace, as in Excel
      low = Number(m[1]);
      if (m[2] === undefined) high = low;
      else if (m[2] === '') high = null;
      else high = Number(m[2]);
      this.i += m[0].length;
    } else {
      this.i += 1;
      [low, high] = { '*': [0, null], '+': [1, null],
        '?': [0, 1] }[ch];
    }
    if (atom[0] === 'assert') this.fail();
    if (low > REGEX_MAX_REPEAT || (high !== null
      && (high > REGEX_MAX_REPEAT || high < low))) {
      this.fail();
    }
    let greedy = true;
    if (this.peek() === '?') { greedy = false; this.i += 1; }
    return ['repeat', atom, low, high, greedy];
  }
  atom() {
    const ch = this.pattern[this.i];
    this.i += 1;
    if (ch === '(') {
      let index = null;
      if (this.peek() === '?') {
        if (this.pattern.slice(this.i, this.i + 2).join('') !== '?:') {
          this.fail();
        }
        this.i += 2;
      } else {
        this.groups += 1;
        index = this.groups;
      }
      const node = this.alt();
      if (this.peek() !== ')') this.fail();
      this.i += 1;
      return ['group', index, node];
    }
    if (ch === '[') return this.charClass();
    if (ch === '.') return ['any'];
    if (ch === '^') return ['assert', 'bol'];
    if (ch === '$') return ['assert', 'eol'];
    if (ch === '\\') return this.escape(false);
    if ('*+?'.includes(ch)) this.fail();
    return ['char', ch];
  }
  escape(inClass) {
    if (this.i >= this.pattern.length) this.fail();
    const ch = this.pattern[this.i];
    this.i += 1;
    if ('dDwWsS'.includes(ch)) {
      const kind = { d: 'digit', w: 'word',
        s: 'space' }[ch.toLowerCase()];
      return ['shorthand', kind, ch === ch.toUpperCase()];
    }
    if (!inClass && 'bBAz'.includes(ch)) {
      return ['assert', { b: 'wb', B: 'nwb',
        A: 'bol', z: 'eol' }[ch]];
    }
    const simple = { n: '\n', r: '\r', t: '\t',
      f: '\f', v: '\v' };
    if (inClass && ch === 'b') return ['char', '\b'];
    if (ch in simple) return ['char', simple[ch]];
    if (ch === '0' && !/\d/.test(this.peek())) {
      return ['char', '\0'];
    }
    if (ch === 'x' || ch === 'u') {
      const width = ch === 'x' ? 2 : 4;
      const digits = this.pattern.slice(this.i,
        this.i + width).join('');
      if (digits.length !== width
        || !/^[0-9a-fA-F]+$/.test(digits)) this.fail();
      this.i += width;
      return ['char', String.fromCharCode(
        parseInt(digits, 16))];
    }
    if (/[A-Za-z0-9]/.test(ch)) this.fail();
    return ['char', ch];
  }
  charClass() {
    let negate = false;
    if (this.peek() === '^') { negate = true; this.i += 1; }
    const items = [];
    let first = true;
    for (;;) {
      if (this.i >= this.pattern.length) this.fail();
      if (this.peek() === ']' && !first) {
        this.i += 1;
        break;
      }
      first = false;
      let piece;
      if (this.peek() === '\\') {
        this.i += 1;
        piece = this.escape(true);
      } else {
        piece = ['char', this.pattern[this.i]];
        this.i += 1;
      }
      if (piece[0] === 'shorthand') {
        items.push(piece);
        continue;
      }
      const low = piece[1];
      if (this.peek() === '-'
        && this.i + 1 < this.pattern.length
        && this.pattern[this.i + 1] !== ']') {
        this.i += 1;
        let high;
        if (this.peek() === '\\') {
          this.i += 1;
          const highPiece = this.escape(true);
          if (highPiece[0] !== 'char') this.fail();
          high = highPiece[1];
        } else {
          high = this.pattern[this.i];
          this.i += 1;
        }
        if (high.codePointAt(0) < low.codePointAt(0)) this.fail();
        items.push(['range', low, high]);
      } else {
        items.push(['range', low, low]);
      }
    }
    if (!items.length) this.fail();
    return ['class', negate, items];
  }
}
function regexCompile(pattern, ignoreCase) {
  if ([...pattern].length > REGEX_MAX_PATTERN) {
    throw new CellError('#VALUE!');
  }
  const parser = new RegexParser(pattern);
  const tree = parser.parse();
  const program = [];
  const emit = (op, arg = null, arg2 = null) => {
    program.push([op, arg, arg2]);
    if (program.length > REGEX_MAX_PROGRAM) {
      throw new CellError('#VALUE!');
    }
    return program.length - 1;
  };
  const compileNode = (node) => {
    const kind = node[0];
    if (kind === 'empty') return;
    if (kind === 'char') emit('char', node[1]);
    else if (kind === 'any') emit('any');
    else if (kind === 'shorthand') {
      emit('class', false, [node]);
    } else if (kind === 'class') emit('class', node[1], node[2]);
    else if (kind === 'assert') emit('assert', node[1]);
    else if (kind === 'group') {
      if (node[1] === null) compileNode(node[2]);
      else {
        emit('save', 2 * node[1]);
        compileNode(node[2]);
        emit('save', 2 * node[1] + 1);
      }
    } else if (kind === 'concat') {
      for (const item of node[1]) compileNode(item);
    } else if (kind === 'alt') {
      const jumps = [];
      for (const branch of node[1].slice(0, -1)) {
        const split = emit('split');
        program[split][1] = program.length;
        compileNode(branch);
        jumps.push(emit('jmp'));
        program[split][2] = program.length;
      }
      compileNode(node[1][node[1].length - 1]);
      for (const jump of jumps) program[jump][1] = program.length;
    } else if (kind === 'repeat') {
      const [, inner, low, high, greedy] = node;
      for (let k = 0; k < low; k += 1) compileNode(inner);
      if (high === null) {
        const split = emit('split');
        const body = program.length;
        compileNode(inner);
        emit('jmp', split);
        const after = program.length;
        program[split][1] = greedy ? body : after;
        program[split][2] = greedy ? after : body;
      } else {
        const splits = [];
        for (let k = 0; k < high - low; k += 1) {
          splits.push(emit('split'));
          program[splits[splits.length - 1]][1] = program.length;
          compileNode(inner);
        }
        const after = program.length;
        for (const split of splits) {
          const body = program[split][1];
          program[split][1] = greedy ? body : after;
          program[split][2] = greedy ? after : body;
        }
      }
    }
  };
  emit('save', 0);
  compileNode(tree);
  emit('save', 1);
  emit('match');
  return [program, parser.groups,
    ignoreCase || parser.ignoreCase, parser.dotall];
}
function regexClassMatch(items, negate, ch, ignoreCase) {
  const variants = [ch];
  if (ignoreCase) {
    for (const variant of [ch.toLowerCase(),
      ch.toUpperCase()]) {
      if ([...variant].length === 1
        && !variants.includes(variant)) {
        variants.push(variant);
      }
    }
  }
  let matched = false;
  for (const variant of variants) {
    for (const item of items) {
      if (item[0] === 'range') {
        if (item[1].codePointAt(0) <= variant.codePointAt(0)
          && variant.codePointAt(0) <= item[2].codePointAt(0)) {
          matched = true;
        }
      } else if (item[1] === 'digit') {
        matched = matched
          || (/[0-9]/.test(variant) !== item[2]);
      } else if (item[1] === 'word') {
        matched = matched
          || (REGEX_WORD.has(variant) !== item[2]);
      } else {
        matched = matched
          || (' \t\n\r\f\v'.includes(variant) !== item[2]);
      }
    }
  }
  return matched !== negate;
}
function regexSearch(compiled, text, start, budget) {
  const [program, groups, ignoreCase, dotall] = compiled;
  const chars = [...text];
  const total = chars.length;
  const addThread = (threads, visited, pc0, pos, slots0) => {
    const stack = [[pc0, slots0]];
    while (stack.length) {
      budget[0] += 1;
      if (budget[0] > REGEX_STEP_BUDGET) {
        throw new CellError('#VALUE!');
      }
      const [pc, slots] = stack.pop();
      if (visited.has(pc)) continue;
      visited.add(pc);
      const [op, arg, arg2] = program[pc];
      if (op === 'jmp') stack.push([arg, slots]);
      else if (op === 'split') {
        stack.push([arg2, slots]);
        stack.push([arg, slots]);
      } else if (op === 'save') {
        const copied = [...slots];
        copied[arg] = pos;
        stack.push([pc + 1, copied]);
      } else if (op === 'assert') {
        const before = pos > 0
          && REGEX_WORD.has(chars[pos - 1]);
        const after = pos < total
          && REGEX_WORD.has(chars[pos]);
        const holds = { bol: pos === 0,
          eol: pos === total, wb: before !== after,
          nwb: before === after }[arg];
        if (holds) stack.push([pc + 1, slots]);
      } else {
        threads.push([pc, slots]);
      }
    }
  };
  const consumes = (pc, ch) => {
    const [op, arg, arg2] = program[pc];
    if (op === 'char') {
      return ignoreCase
        ? regexFold(arg) === regexFold(ch) : arg === ch;
    }
    if (op === 'any') return dotall || ch !== '\n';
    if (op === 'class') {
      return regexClassMatch(arg2, arg, ch, ignoreCase);
    }
    return false;
  };
  let threads = [];
  let visited = new Set();
  let matched = null;
  const emptySlots = Array(2 * (groups + 1)).fill(null);
  for (let pos = start; pos <= total; pos += 1) {
    if (matched === null) {
      addThread(threads, visited, 0, pos, [...emptySlots]);
    }
    if (!threads.length) break;
    const following = [];
    const followingVisited = new Set();
    for (const [pc, slots] of threads) {
      if (program[pc][0] === 'match') {
        matched = slots;
        break; // lower-priority threads are cut
      }
      if (pos < total && consumes(pc, chars[pos])) {
        addThread(following, followingVisited,
          pc + 1, pos + 1, slots);
      }
    }
    threads = following;
    visited = followingVisited;
    if (!threads.length && matched !== null) break;
  }
  if (matched === null) return null;
  // Slots count code points; callers slice the string by
  // code points too (see regexCall).
  return [matched[0], matched[1], matched];
}
function regexMatches(compiled, text) {
  if ([...text].length > REGEX_MAX_TEXT) {
    throw new CellError('#VALUE!');
  }
  const budget = [0];
  const found = [];
  let pos = 0;
  const total = [...text].length;
  while (pos <= total) {
    const hit = regexSearch(compiled, text, pos, budget);
    if (hit === null) break;
    found.push(hit);
    if (found.length > MAX_RANGE_CELLS) {
      throw new CellError('#VALUE!');
    }
    pos = hit[1] === hit[0] ? hit[1] + 1 : hit[1];
  }
  return found;
}
function criteriaOperand(text) {
  const stripped = text.trim();
  if (NUM_RE.test(stripped)) return Number(stripped);
  if (DATE_RE.test(stripped)) {
    const d = new Date(`${stripped}T00:00:00Z`);
    if (!Number.isNaN(d.getTime())) return d;
  }
  const indian = indianDate(stripped);
  if (indian) return indian;
  if (/^(TRUE|FALSE)$/i.test(stripped)) return stripped.toUpperCase() === 'TRUE';
  return text;
}
function criteriaMatch(value, criteria) {
  if (value instanceof CellError) {
    // P51B88-F: an error cell in the criteria range does
    // not propagate; it matches only its own error-code
    // criteria, "<>" and "<>operand" (not a wildcard).
    if (typeof criteria === 'string') {
      let text = criteria; let op = '=';
      for (const prefix of ['>=', '<=', '<>', '>', '<', '=']) {
        if (text.startsWith(prefix)) {
          op = prefix; text = text.slice(prefix.length); break;
        }
      }
      if (text === '' && (op === '=' || op === '<>')) return op === '<>';
      if (text.toUpperCase() === value.code) return op === '=';
      if (op === '<>') return !text.includes('*') && !text.includes('?');
    }
    return false;
  }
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
  // P51B88-F: exact lookups skip error cells in the line.
  if (left instanceof CellError || right instanceof CellError) return false;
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
  if (typeof value === 'string') {
    const indian = indianDate(value);
    if (indian) return indian;
  }
  throw new CellError('#VALUE!');
}

// P31-OFFICE: an array value is a flat JS array remembering
// its shape (rows/cols properties), mirroring Python _Array.
function makeArray(values, rows, cols, isConst = false,
  multi = false) {
  const out = [...values];
  out.rows = rows;
  out.cols = cols;
  // P51B92-F: array-constant logicals count in aggregates.
  out.isConst = isConst;
  // P51B105-F: union/3D reference flattened for an
  // aggregate; bare/arithmetic/spill uses read #VALUE!.
  out.multi = multi;
  return out;
}
function arrayFromGrid(grid) {
  const rows = grid.length;
  const cols = rows ? grid[0].length : 0;
  if (rows * cols > MAX_RANGE_CELLS) throw new CellError('#VALUE!');
  return makeArray(grid.flat(), rows, cols);
}
function gridOf(value) {
  if (Array.isArray(value) && value.rows !== undefined) {
    const out = [];
    for (let r = 0; r < value.rows; r += 1) {
      out.push(value.slice(r * value.cols, (r + 1) * value.cols));
    }
    return out;
  }
  return Array.isArray(value) ? [[...value]] : [[value]];
}
const MONTHS = ['January', 'February', 'March', 'April', 'May',
  'June', 'July', 'August', 'September', 'October', 'November',
  'December'];
const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday',
  'Friday', 'Saturday', 'Sunday'];
const SERIAL_EPOCH = Date.UTC(1899, 11, 30);
function formatSections(fmt) {
  const sections = [];
  let current = '';
  let quoted = false;
  for (const char of fmt) {
    if (char === '"') { quoted = !quoted; current += char; } else if (char === ';' && !quoted) {
      sections.push(current); current = '';
    } else current += char;
  }
  sections.push(current);
  return sections;
}
function isDateFormat(fmt) {
  const text = fmt.replace(/"[^"]*"/g, '')
    .replace(/\[[^\]]*\]/g, '').toLowerCase();
  if (/am\/pm|a\/p/.test(text)) return true;
  if (/[yd]/.test(text) || text.includes('mmm')) return true;
  return /[hs]\s*:|:\s*[ms]/.test(text);
}
function serialMoment(value) {
  if (value instanceof Date) return value;
  const number = toNumber(value);
  if (number < 0) throw new CellError('#VALUE!');
  return new Date(SERIAL_EPOCH + number * 86400000);
}
function textDateFormat(value, fmt) {
  const moment = serialMoment(value);
  const serial = (moment.getTime() - SERIAL_EPOCH) / 86400000;
  const lower = fmt.toLowerCase();
  const minuteAt = new Set();
  for (const match of lower.matchAll(/h+\]?\s*:\s*(m+)|(?<![a-z])(m+)\s*:\s*s+/g)) {
    const group = match[1] ? 1 : 2;
    const start = match.index + match[0].indexOf(match[group]);
    for (let k = start; k < start + match[group].length; k += 1) minuteAt.add(k);
  }
  const ampm = lower.includes('am/pm') || lower.includes('a/p');
  let out = '';
  let i = 0;
  while (i < fmt.length) {
    const char = fmt[i];
    if (char === '"') {
      const end = fmt.indexOf('"', i + 1);
      if (end < 0) { out += fmt.slice(i + 1); break; }
      out += fmt.slice(i + 1, end); i = end + 1; continue;
    }
    if (char === '\\' && i + 1 < fmt.length) {
      out += fmt[i + 1]; i += 2; continue;
    }
    if (char === '[') {
      const end = fmt.indexOf(']', i);
      const inside = end > i ? fmt.slice(i + 1, end).toLowerCase() : '';
      if (['h', 'm', 's'].includes(inside)) {
        const total = { h: serial * 24, m: serial * 1440, s: serial * 86400 }[inside];
        out += String(Math.trunc(total));
      }
      i = end > i ? end + 1 : i + 1; continue;
    }
    if (lower.startsWith('am/pm', i)) {
      out += moment.getUTCHours() < 12 ? 'AM' : 'PM'; i += 5; continue;
    }
    if (lower.startsWith('a/p', i)) {
      out += moment.getUTCHours() < 12 ? 'A' : 'P'; i += 3; continue;
    }
    const run = /^([a-z])\1*/.exec(lower.slice(i));
    if (run && /[a-z]/i.test(char)) {
      const code = run[1];
      const count = run[0].length;
      const hour = ampm ? (moment.getUTCHours() % 12 || 12)
        : moment.getUTCHours();
      const monday0 = (moment.getUTCDay() + 6) % 7;
      if (code === 'y') {
        out += count >= 4 ? String(moment.getUTCFullYear()).padStart(4, '0')
          : String(moment.getUTCFullYear() % 100).padStart(2, '0');
      } else if (code === 'd') {
        if (count >= 4) out += WEEKDAYS[monday0];
        else if (count === 3) out += WEEKDAYS[monday0].slice(0, 3);
        else if (count === 2) out += String(moment.getUTCDate()).padStart(2, '0');
        else out += String(moment.getUTCDate());
      } else if (code === 'm' && !minuteAt.has(i)) {
        if (count >= 4) out += MONTHS[moment.getUTCMonth()];
        else if (count === 3) out += MONTHS[moment.getUTCMonth()].slice(0, 3);
        else if (count === 2) out += String(moment.getUTCMonth() + 1).padStart(2, '0');
        else out += String(moment.getUTCMonth() + 1);
      } else if (code === 'm') {
        out += count >= 2 ? String(moment.getUTCMinutes()).padStart(2, '0')
          : String(moment.getUTCMinutes());
      } else if (code === 'h') {
        out += count >= 2 ? String(hour).padStart(2, '0') : String(hour);
      } else if (code === 's') {
        out += count >= 2 ? String(moment.getUTCSeconds()).padStart(2, '0')
          : String(moment.getUTCSeconds());
      } else out += fmt.slice(i, i + count);
      i += count; continue;
    }
    out += char; i += 1;
  }
  return out;
}
function groupDigits(intPart, indian) {
  if (indian) return indianGroup(intPart);
  const parts = [];
  let rest = intPart;
  while (rest.length > 3) {
    parts.unshift(rest.slice(-3)); rest = rest.slice(0, -3);
  }
  parts.unshift(rest);
  return parts.join(',');
}
function textNumberFormat(value, fmt) {
  const literals = new Map();
  const cleaned = [];
  let i = 0;
  while (i < fmt.length) {
    const char = fmt[i];
    if (char === '"') {
      const end = fmt.indexOf('"', i + 1);
      literals.set(cleaned.length, end > i ? fmt.slice(i + 1, end) : fmt.slice(i + 1));
      cleaned.push('\x00'); i = end > i ? end + 1 : fmt.length;
    } else if (char === '\\' && i + 1 < fmt.length) {
      literals.set(cleaned.length, fmt[i + 1]);
      cleaned.push('\x00'); i += 2;
    } else if ((char === '_' || char === '*') && i + 1 < fmt.length) {
      literals.set(cleaned.length, char === '_' ? ' ' : '');
      cleaned.push('\x00'); i += 2;
    } else if (char === '[') {
      const end = fmt.indexOf(']', i);
      const inside = end > i ? fmt.slice(i + 1, end) : '';
      const symbol = /^\$([^-]+)-/.exec(inside);
      literals.set(cleaned.length, symbol ? symbol[1] : '');
      cleaned.push('\x00'); i = end > i ? end + 1 : fmt.length;
    } else { cleaned.push(char); i += 1; }
  }
  const pattern = cleaned.join('');
  let number = Math.abs(value);
  if (pattern.includes('%')) number *= 100;
  if (pattern.includes('‰')) number *= 1000;
  const fraction = /([#0?]*)\s*(\?+)\/(\?+)/.exec(pattern);
  const scientific = /([#0][#0,]*)(?:\.([#0?]+))?[eE]([+-])(0+)/.exec(pattern);
  let body; let start; let end;
  if (fraction) {
    let whole = Math.trunc(number);
    const rest = number - whole;
    const maxDen = 10 ** fraction[3].length - 1;
    let best = [Infinity, 0, 1];
    for (let d = 1; d <= maxDen; d += 1) {
      const n = Math.round(rest * d);
      const err = Math.abs(rest - n / d);
      if (err < best[0]) best = [err, n, d];
    }
    let [, num, den] = best;
    if (num === den) { whole += 1; num = 0; }
    if (fraction[1]) {
      if (num && whole === 0 && !fraction[1].includes('0')) {
        body = ` ${num}/${den}`;
      } else body = num ? `${whole} ${num}/${den}` : `${whole}`;
      body = body.padStart(fraction[1].length
        + fraction[2].length * 2 + 1);
    } else body = `${whole * den + num}/${den}`;
    start = fraction.index; end = start + fraction[0].length;
  } else if (scientific) {
    const decimals = (scientific[2] || '').length;
    let mantissa = number;
    let exponent = 0;
    if (mantissa) {
      exponent = Math.floor(Math.log10(mantissa));
      mantissa /= 10 ** exponent;
    }
    let rounded = roundHalfAway(mantissa, decimals);
    if (rounded >= 10) { rounded /= 10; exponent += 1; }
    let sign = exponent >= 0 ? '+' : '-';
    if (scientific[3] === '-' && exponent >= 0) sign = '';
    body = `${rounded.toFixed(decimals)}E${sign}`
      + String(Math.abs(exponent)).padStart(scientific[4].length, '0');
    start = scientific.index; end = start + scientific[0].length;
  } else {
    const core = /[#0?][#0?,]*(?:\.[#0?]*)?/.exec(pattern);
    if (!core) { body = ''; start = 0; end = 0; } else {
      const [intPart, fracPart = ''] = core[0].split('.');
      let scaling = intPart.length - intPart.replace(/,+$/, '').length;
      const tail = pattern.slice(core.index + core[0].length);
      scaling += tail.length - tail.replace(/^,+/, '').length;
      number /= 1000 ** scaling;
      const grouping = intPart.replace(/,+$/, '').includes(',');
      const indian = /#,##,##0|##,##0/.test(intPart);
      const minDigits = (intPart.match(/0/g) || []).length;
      const decimals = fracPart.length;
      const rounded = roundHalfAway(number, decimals);
      const digits = rounded.toFixed(decimals);
      let [whole, frac = ''] = digits.split('.');
      whole = whole.padStart(minDigits, '0');
      if (grouping && whole.length > 3) whole = groupDigits(whole, indian);
      while (frac && frac.endsWith('0')
          && fracPart[frac.length - 1] === '#') frac = frac.slice(0, -1);
      frac = [...frac].map((char, pos) => (char === '0'
        && fracPart[pos] === '?' ? ' ' : char)).join('');
      body = whole + (frac ? `.${frac}` : '');
      start = core.index;
      end = start + core[0].length + scaling
        - (intPart.length - intPart.replace(/,+$/, '').length);
    }
  }
  const render = (text, offset) => [...text].map((char, pos) => (char === '\x00'
    ? (literals.get(offset + pos) ?? char) : char)).join('');
  let suffix = render(pattern.slice(end), end);
  if (!fraction && !scientific) suffix = suffix.replace(/^,+/, '');
  return guard(render(pattern.slice(0, start), 0) + body + suffix);
}
function textFormat(value, fmt) {
  const sections = formatSections(fmt);
  if (sections.length > 4) throw new CellError('#VALUE!');
  if (typeof value === 'boolean') return value ? 'TRUE' : 'FALSE';
  if (typeof value === 'string' || value === null || value === undefined) {
    const text = value ?? '';
    if (sections.length === 4) {
      return guard(sections[3].replaceAll('@', text).replaceAll('"', ''));
    }
    return text;
  }
  let number;
  if (value instanceof Date) {
    if (isDateFormat(sections[0])) return guard(textDateFormat(value, sections[0]));
    number = (value.getTime() - SERIAL_EPOCH) / 86400000;
  } else number = toNumber(value);
  if (sections[0].trim().toLowerCase() === 'general') {
    return valueToText(Number.isInteger(number) ? number : number);
  }
  let chosen = null;
  let negative = number < 0;
  for (const section of sections) {
    const condition = /^\s*\[(>=|<=|<>|>|<|=)(-?[\d.]+)\]/.exec(section);
    if (condition) {
      const operand = Number(condition[2]);
      const matched = { '=': number === operand, '<>': number !== operand,
        '>': number > operand, '<': number < operand,
        '>=': number >= operand, '<=': number <= operand }[condition[1]];
      if (matched) {
        chosen = section.slice(condition[0].length);
        negative = false;
        break;
      }
    }
  }
  if (chosen === null) {
    if (sections.length === 1) [chosen] = sections;
    else if (number > 0 || (number === 0 && sections.length === 2)) {
      [chosen] = sections; negative = false;
    } else if (number < 0) { chosen = sections[1]; negative = false; } else {
      chosen = sections[2]; negative = false;
    }
  }
  if (isDateFormat(chosen)) return guard(textDateFormat(number, chosen));
  const rendered = textNumberFormat(number, chosen);
  return negative ? `-${rendered}` : rendered;
}
function sortKey(value) {
  if (value === null || value === undefined || value === '') return [3, 0, ''];
  if (typeof value === 'boolean') return [2, value ? 1 : 0, ''];
  if (typeof value === 'number') return [0, value, ''];
  if (value instanceof Date) {
    return [0, Math.floor((value.getTime() - SERIAL_EPOCH) / 86400000), ''];
  }
  return [1, 0, String(value).toLowerCase()];
}
function compareSortKeys(a, b) {
  if (a[0] !== b[0]) return a[0] - b[0];
  if (a[1] !== b[1]) return a[1] - b[1];
  return a[2] < b[2] ? -1 : a[2] > b[2] ? 1 : 0;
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
    // P32-OFFICE defined names: `${scope}:${lower}` -> entry,
    // scope -1 for workbook names. Cleaned here too, so a
    // workbook handed straight to a rule check resolves the
    // same names normalizeWorkbook would keep.
    this.names = new Map();
    for (const entry of cleanNames(wb.names,
      wb.sheets.map((sh) => sh.name))) {
      const scope = entry.sheet
        ? this.byName.get(entry.sheet.toLowerCase()) : -1;
      this.names.set(`${scope}:${entry.name.toLowerCase()}`, entry);
    }
    this.visitingNames = new Set();
    this.tables = new Map(cleanTables(wb.tables, wb.sheets)
      .map((t) => [t.name.toLowerCase(), t]));
    this.letEnv = [];
    this.lambdaDepth = 0;
    this.lambdaCalls = 0;
    // P32-OFFICE visual spill state, mirroring the Python twin.
    this.spillOverlay = wb.sheets.map(() => new Map());
    this.spillAnchorOf = wb.sheets.map(() => new Map());
    this.spillState = wb.sheets.map(() => new Map());
    this.spillCandidates = wb.sheets.map(() => null);
    this.spillsReady = false;
    // P43-OFFICE, mirroring Python: AGGREGATE's
    // ignore-errors options evaluate their array
    // argument tolerantly (error elements ride as
    // CellError), and the nested-subtotal test is
    // cached per cell.
    this.tolerant = 0;
    this.nestedCache = new Map();
  }
  nameEntry(sheet, name, sheetIdx) {
    const lower = name.toLowerCase();
    if (sheet !== null) {
      const idx = this.byName.get(sheet.toLowerCase());
      if (idx === undefined) throw new CellError('#REF!');
      const local = this.names.get(`${idx}:${lower}`);
      if (local) return [idx, local];
      const global = this.names.get(`-1:${lower}`);
      return global ? [-1, global] : [null, null];
    }
    const local = this.names.get(`${sheetIdx}:${lower}`);
    if (local) return [sheetIdx, local];
    const global = this.names.get(`-1:${lower}`);
    return global ? [-1, global] : [null, null];
  }
  nameValue(sheet, name, sheetIdx) {
    if (sheet === null) {
      // Excel stores LET/LAMBDA variables as _xlpm.x.
      let key = name.toLowerCase();
      if (key.startsWith('_xlpm.')) key = key.slice(6);
      for (let i = this.letEnv.length - 1; i >= 0; i -= 1) {
        if (key in this.letEnv[i]) return this.letEnv[i][key];
      }
    }
    const [scope, entry] = this.nameEntry(sheet, name, sheetIdx);
    if (!entry) throw new CellError('#NAME?');
    const key = `${scope}:${name.toLowerCase()}`;
    if (this.visitingNames.has(key)) throw new CellError('#CIRC!');
    const context = scope >= 0 ? scope : sheetIdx;
    this.visitingNames.add(key);
    const outerEnv = this.letEnv;
    this.letEnv = [];
    try {
      return this.node(parseFormula(nameRefFormula(entry.ref)), context);
    } finally {
      this.letEnv = outerEnv;
      this.visitingNames.delete(key);
    }
  }
  letCall(args, sheetIdx) {
    if (args.length < 3 || args.length % 2 === 0) {
      throw new CellError('#VALUE!');
    }
    const frame = {};
    this.letEnv.push(frame);
    try {
      for (let i = 0; i < args.length - 1; i += 2) {
        const nameNode = args[i];
        if (nameNode.k !== 'name' || nameNode.sheet !== null
            || !NAME_RE.test(nameNode.name)
            || nameNode.name.endsWith('.')
            || ['TRUE', 'FALSE'].includes(nameNode.name.toUpperCase())) {
          throw new CellError('#NAME?');
        }
        let bound = nameNode.name.toLowerCase();
        if (bound.startsWith('_xlpm.')) bound = bound.slice(6);
        frame[bound] = this.node(args[i + 1], sheetIdx);
      }
      return this.node(args[args.length - 1], sheetIdx);
    } finally {
      this.letEnv.pop();
    }
  }
  lambdaCall(args, sheetIdx) {
    if (!args.length) throw new CellError('#VALUE!');
    const params = [];
    let seenOptional = false;
    for (const node of args.slice(0, -1)) {
      const optional = node.k === 'optional';
      let name = optional ? node.name
        : (node.k === 'name' && node.sheet === null
          ? node.name : null);
      if (name === null) throw new CellError('#VALUE!');
      if (name.toLowerCase().startsWith('_xlpm.')) {
        name = name.slice(6);
      }
      if (!NAME_RE.test(name) || name.endsWith('.')
        || ['TRUE', 'FALSE'].includes(name.toUpperCase())) {
        throw new CellError('#NAME?');
      }
      if (optional) seenOptional = true;
      else if (seenOptional) throw new CellError('#VALUE!');
      if (params.some(([p]) => p === name.toLowerCase())) {
        throw new CellError('#VALUE!');
      }
      params.push([name.toLowerCase(), optional]);
    }
    const env = this.letEnv.map((frame) => ({ ...frame }));
    return new LambdaValue(params, args[args.length - 1],
      env, sheetIdx);
  }
  applyLambda(fn, argNodes, sheetIdx) {
    if (argNodes.length > fn.params.length) {
      throw new CellError('#VALUE!');
    }
    // An omitted argument in the call, F(1,,3), leaves
    // that parameter omitted (P38-OFFICE), as in Python.
    const values = argNodes.map((node) => (node.k === 'missing'
      ? OMITTED : this.node(node, sheetIdx)));
    return this.applyLambdaValues(fn, values);
  }
  // P34-OFFICE: the MAP/REDUCE/BYROW family feeds a lambda
  // cell values, rows and running totals, not formula nodes.
  // Same arity, optional-parameter and depth/call bounds as
  // a direct call (mirrors the Python twin).
  applyLambdaValues(fn, values) {
    if (values.length > fn.params.length) {
      throw new CellError('#VALUE!');
    }
    const frame = {};
    fn.params.forEach(([name, optional], i) => {
      if (i < values.length) frame[name] = values[i];
      else if (optional) frame[name] = OMITTED;
      else throw new CellError('#VALUE!');
    });
    this.lambdaCalls += 1;
    if (this.lambdaCalls > MAX_LAMBDA_CALLS
      || this.lambdaDepth >= MAX_LAMBDA_DEPTH) {
      throw new CellError('#CALC!');
    }
    const outerEnv = this.letEnv;
    this.letEnv = [...fn.env, frame];
    this.lambdaDepth += 1;
    try {
      return this.node(fn.body, fn.sheetIdx);
    } finally {
      this.lambdaDepth -= 1;
      this.letEnv = outerEnv;
    }
  }
  helperLambda(node, sheetIdx) {
    // A LAMBDA written there, a LET-bound lambda, or a
    // defined name holding one. Anything else is #CALC!;
    // an unknown name stays #NAME? from the name read.
    // P50-OFFICE: an eta-reduced name (SUM, ...) reads
    // as a lambda here too, as in Excel.
    return this.aggregator(node, sheetIdx, '#CALC!')[0];
  }
  helperScalar(value) {
    if (value === MISSING) return 0;
    if (value instanceof LambdaValue || value === OMITTED) {
      throw new CellError('#CALC!');
    }
    if (Array.isArray(value)) {
      if (value.length === 1) return this.helperScalar(value[0]);
      throw new CellError('#CALC!');
    }
    return guard(value);
  }
  helperGrid(node, sheetIdx) {
    const grid = this.grid(node, sheetIdx);
    if (!grid.length || !grid[0].length
        || grid.length * grid[0].length > MAX_RANGE_CELLS) {
      throw new CellError('#VALUE!');
    }
    for (const row of grid) {
      for (const value of row) {
        if (value instanceof LambdaValue || value === OMITTED) {
          throw new CellError('#CALC!');
        }
      }
    }
    return grid;
  }
  lambdaHelperCall(name, args, sheetIdx) {
    // MAP / REDUCE / SCAN / BYROW / BYCOL / MAKEARRAY
    // (P34-OFFICE), Excel semantics, bounded like every
    // array here. Row-by-row; an error cell inside an
    // array argument stops the helper with that error.
    if (name === 'MAP') {
      if (args.length < 2) throw new CellError('#VALUE!');
      const grids = args.slice(0, -1)
        .map((arg) => this.helperGrid(arg, sheetIdx));
      const rows = grids[0].length;
      const cols = grids[0][0].length;
      if (grids.some((g) => g.length !== rows
          || g[0].length !== cols)) {
        throw new CellError('#VALUE!');
      }
      const fn = this.helperLambda(args[args.length - 1], sheetIdx);
      return arrayFromGrid(Array.from({ length: rows }, (_, r) => (
        Array.from({ length: cols }, (_, c) => this.helperScalar(
          this.applyLambdaValues(fn, grids.map((g) => g[r][c])))))));
    }
    if (name === 'BYROW' || name === 'BYCOL') {
      if (args.length !== 2) throw new CellError('#VALUE!');
      const grid = this.helperGrid(args[0], sheetIdx);
      const fn = this.helperLambda(args[1], sheetIdx);
      if (name === 'BYROW') {
        return arrayFromGrid(grid.map((row) => [this.helperScalar(
          this.applyLambdaValues(
            fn, [makeArray(row, 1, row.length)]))]));
      }
      return arrayFromGrid([grid[0].map((_, c) => this.helperScalar(
        this.applyLambdaValues(fn, [makeArray(
          grid.map((row) => row[c]), grid.length, 1)])))]);
    }
    if (name === 'REDUCE' || name === 'SCAN') {
      if (args.length !== 3) throw new CellError('#VALUE!');
      let total = this.node(args[0], sheetIdx);
      if (total instanceof LambdaValue || total === OMITTED) {
        throw new CellError('#CALC!');
      }
      const grid = this.helperGrid(args[1], sheetIdx);
      const fn = this.helperLambda(args[2], sheetIdx);
      const steps = [];
      for (const row of grid) {
        const stepRow = [];
        for (const value of row) {
          total = this.applyLambdaValues(fn, [total, value]);
          if (name === 'SCAN') {
            total = this.helperScalar(total);
            stepRow.push(total);
          }
        }
        steps.push(stepRow);
      }
      if (name === 'SCAN') return arrayFromGrid(steps);
      if (total instanceof LambdaValue || total === OMITTED
          || (Array.isArray(total) && total.some(
            (v) => v instanceof LambdaValue || v === OMITTED))) {
        throw new CellError('#CALC!');
      }
      return total;
    }
    // MAKEARRAY(rows, cols, lambda(row, col)), 1-based.
    if (args.length !== 3) throw new CellError('#VALUE!');
    const rows = Math.trunc(toNumber(this.scalar(args[0], sheetIdx)));
    const cols = Math.trunc(toNumber(this.scalar(args[1], sheetIdx)));
    if (rows < 1 || cols < 1 || rows * cols > MAX_RANGE_CELLS) {
      throw new CellError('#VALUE!');
    }
    const fn = this.helperLambda(args[2], sheetIdx);
    return arrayFromGrid(Array.from({ length: rows }, (_, r) => (
      Array.from({ length: cols }, (_, c) => this.helperScalar(
        this.applyLambdaValues(fn, [r + 1, c + 1]))))));
  }
  callDefinedName(sheet, name, args, sheetIdx) {
    if (sheet === null) {
      let key = name.toLowerCase();
      if (key.startsWith('_xlpm.')) key = key.slice(6);
      for (let i = this.letEnv.length - 1; i >= 0; i -= 1) {
        if (key in this.letEnv[i]) {
          const value = this.letEnv[i][key];
          if (value instanceof LambdaValue) {
            return this.applyLambda(value, args, sheetIdx);
          }
          throw new CellError('#NAME?');
        }
      }
    }
    const [, entry] = this.nameEntry(sheet, name, sheetIdx);
    if (!entry) throw new CellError('#NAME?');
    const value = this.nameValue(sheet, name, sheetIdx);
    if (!(value instanceof LambdaValue)) {
      throw new CellError('#NAME?');
    }
    return this.applyLambda(value, args, sheetIdx);
  }
  couldSpill(node) {
    if (['range', 'range3d', 'spill', 'name', 'apply', 'array',
      'isect', 'union', 'rangeof', 'table'].includes(node.k)) return true;
    if (node.k === 'unary') return this.couldSpill(node.v);
    if (node.k === 'bin') return this.couldSpill(node.l) || this.couldSpill(node.r);
    if (node.k === 'call') {
      if (['SORT', 'SORTBY', 'UNIQUE', 'FILTER', 'SEQUENCE',
        'TRANSPOSE', 'TAKE', 'DROP', 'HSTACK', 'VSTACK', 'TOCOL',
        'TOROW', 'OFFSET', 'INDIRECT', 'INDEX',
        // P34-OFFICE helpers spill their array.
        'MAP', 'REDUCE', 'SCAN', 'BYROW', 'BYCOL', 'MAKEARRAY',
        // P36-OFFICE array shapers spill too.
        'CHOOSECOLS', 'CHOOSEROWS', 'WRAPROWS', 'WRAPCOLS',
        // P37-OFFICE array results spill too.
        'MODE.MULT', 'TEXTSPLIT', 'REGEXEXTRACT',
        // P40-OFFICE regression arrays spill too.
        'TREND', 'GROWTH', 'LINEST', 'LOGEST',
        // P43-OFFICE: ROW/COLUMN of a range spills.
        'ROW', 'COLUMN',
        // P44-OFFICE: matrix results spill.
        'MMULT', 'MINVERSE', 'MUNIT',
        // P47-OFFICE: FREQUENCY and EXPAND spill.
        'FREQUENCY', 'EXPAND',
        // P50-OFFICE: aggregation results spill.
        'GROUPBY', 'PIVOTBY', 'TRIMRANGE']
        .includes(node.name)) return true;
      if (node.name === 'LET' && node.args.length) {
        return this.couldSpill(node.args[node.args.length - 1]);
      }
      // A defined-name LAMBDA call may return a spilling array.
      if (!KNOWN_FUNCTIONS.has(node.name)) return true;
      if (['IF', 'IFERROR', 'IFNA', 'IFS', 'SWITCH', 'CHOOSE']
        .includes(node.name)) {
        return node.args.slice(1).some((arg) => this.couldSpill(arg));
      }
    }
    return false;
  }
  ensureSpills() {
    if (this.spillsReady || this.visiting.size) return;
    this.spillsReady = true;
    this.wb.sheets.forEach((sheet, idx) => {
      const candidates = [];
      for (const [ref, cell] of Object.entries(sheet.cells)) {
        const raw = cell.v || '';
        if (!raw.startsWith('=')) continue;
        let node;
        try { node = parseFormula(raw); } catch { continue; }
        if (this.couldSpill(node)) {
          const { row, col } = parseRef(ref);
          candidates.push({ row, col, ref });
        }
      }
      candidates.sort((a, b) => a.row - b.row || a.col - b.col);
      this.spillCandidates[idx] = candidates;
      for (const cand of candidates) this.spillAnchor(idx, cand.ref);
    });
  }
  spillAnchor(idx, ref) {
    const state = this.spillState[idx];
    if (state.has(ref)) return state.get(ref);
    state.set(ref, null);
    const cell = this.wb.sheets[idx].cells[ref];
    const raw = cell ? (cell.v || '') : '';
    if (!raw.startsWith('=')) return null;
    const { row, col } = parseRef(ref);
    const key = `${idx}:${ref}`;
    if (this.visiting.has(key)) return null;
    this.visiting.add(key);
    const outer = this.current;
    this.current = { row, col };
    let value;
    // P51B103-F: error elements spill as errors
    // (SEQUENCE(3)/0), mirroring Python.
    this.tolerant += 1;
    try {
      value = guard(this.node(parseFormula(raw), idx));
    } catch (err) {
      if (err instanceof CellError) return null;
      throw err;
    } finally {
      this.tolerant -= 1;
      this.visiting.delete(key);
      this.current = outer;
    }
    if (Array.isArray(value) && value.rows === undefined) {
      value = makeArray(value, value.length, 1);
    }
    if (value instanceof LambdaValue) return null;
    if (Array.isArray(value) && value.multi) return null;
    if (!Array.isArray(value) || value.rows * value.cols <= 1) return null;
    if (value.some((v) => v instanceof LambdaValue || v === OMITTED)) {
      state.set(ref, '#CALC!');
      return '#CALC!';
    }
    return this.landSpill(idx, ref, row, col, value);
  }
  landSpill(idx, ref, row, col, value) {
    const state = this.spillState[idx];
    const r2 = row + value.rows - 1;
    const c2 = col + value.cols - 1;
    if (r2 > MAX_ROWS || c2 > MAX_COLS
        || this.spillBlocked(idx, row, col, r2, c2)) {
      state.set(ref, '#SPILL!');
      return '#SPILL!';
    }
    state.set(ref, value);
    for (let dr = 0; dr < value.rows; dr += 1) {
      for (let dc = 0; dc < value.cols; dc += 1) {
        if (dr === 0 && dc === 0) continue;
        const target = makeRef(row + dr, col + dc);
        this.spillOverlay[idx].set(target, value[dr * value.cols + dc]);
        this.spillAnchorOf[idx].set(target, ref);
      }
    }
    return value;
  }
  spillBlocked(idx, r1, c1, r2, c2) {
    const sheet = this.wb.sheets[idx];
    for (let r = r1; r <= r2; r += 1) {
      for (let c = c1; c <= c2; c += 1) {
        if (r === r1 && c === c1) continue;
        const cell = sheet.cells[makeRef(r, c)];
        if (cell && cell.v) return true;
      }
    }
    for (const area of sheet.merges || []) {
      const b = rangeBounds(area);
      if (b.r1 <= r2 && b.r2 >= r1 && b.c1 <= c2 && b.c2 >= c1) return true;
    }
    for (const cand of this.spillCandidates[idx] || []) {
      if (cand.row > r1 || (cand.row === r1 && cand.col >= c1)) break;
      if (cand.row > r2 || cand.col > c2) continue;
      const landed = this.spillAnchor(idx, cand.ref);
      if (Array.isArray(landed)
          && cand.row + landed.rows - 1 >= r1
          && cand.col + landed.cols - 1 >= c1) return true;
    }
    return false;
  }
  spillArray(idx, row, col) {
    // P51B103-F mirroring Python: A1# is a reference to
    // a dynamic-array formula's spill range; a value,
    // scalar formula, erroring or blocked anchor has no
    // spill range and reads #REF!. A one-cell array
    // result (SEQUENCE(1), {5}) is still a spill.
    if (row < 1 || row > MAX_ROWS || col > MAX_COLS) {
      throw new CellError('#REF!');
    }
    const ref = makeRef(row, col);
    const key = `${idx}:${ref}`;
    if (this.visiting.has(key)) throw new CellError('#CIRC!');
    const cell = this.wb.sheets[idx].cells[ref];
    const raw = cell ? (cell.v || '') : '';
    if (!raw.startsWith('=')) throw new CellError('#REF!');
    const landed = this.spillAnchor(idx, ref);
    if (landed === '#SPILL!' || landed === '#CALC!') {
      throw new CellError('#REF!');
    }
    if (Array.isArray(landed)) {
      // Reference semantics, not array-constant ones.
      return makeArray(landed, landed.rows, landed.cols);
    }
    this.visiting.add(key);
    const outer = this.current;
    this.current = { row, col };
    this.tolerant += 1;
    try {
      const value = this.node(parseFormula(raw), idx);
      if (Array.isArray(value) && value.multi) {
        throw new CellError('#REF!');
      }
      if (Array.isArray(value) && value.rows !== undefined) {
        return makeArray(value, value.rows, value.cols);
      }
      if (Array.isArray(value)) {
        return makeArray(value, value.length, 1);
      }
      throw new CellError('#REF!');
    } catch (err) {
      if (err instanceof CellError && err.code !== '#CIRC!') {
        throw new CellError('#REF!');
      }
      throw err;
    } finally {
      this.tolerant -= 1;
      this.visiting.delete(key);
      this.current = outer;
    }
  }
  spillBounds(node, sheetIdx) {
    const idx = this.sheetIndex(node.sheet, sheetIdx);
    const { row, col } = parseRef(node.ref);
    const value = this.spillArray(idx, row, col);
    return { idx, r1: row, c1: col,
      r2: row + value.rows - 1, c2: col + value.cols - 1 };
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
      // P51B87-F: a "" formula cell is a value COUNTA
      // counts; only truly blank (null) is not.
      state.nonempties.push(last(state.nonempties, 0)
        + (value !== null && value !== undefined ? 1 : 0));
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
    const { idx, r1, c1, r2, c2 } = ['table', 'name'].includes(node.k)
      ? this.refBounds(node, sheetIdx)
      : this.rangeBounds(node, sheetIdx);
    if (name === 'COUNT' || name === 'COUNTA') {
      // P51B87-F: COUNT ignores error cells in a
      // reference, COUNTA counts them (SUBTOTAL already
      // did, P43); other aggregates keep propagating.
      const key = `${name}:${idx}:${r1}:${c1}:${r2}:${c2}`;
      if (this.aggCache.has(key)) return this.aggCache.get(key);
      let total = 0;
      for (let row = r1; row <= r2; row += 1) {
        for (let col = c1; col <= c2; col += 1) {
          let value;
          try {
            value = this.cellValue(idx, makeRef(row, col));
          } catch (err) {
            if (!(err instanceof CellError)) throw err;
            if (name === 'COUNTA') total += 1;
            continue;
          }
          if (name === 'COUNTA') {
            if (value !== null && value !== undefined) total += 1;
          } else if (aggNumber(value) !== null) total += 1;
        }
      }
      this.aggCache.set(key, total);
      return total;
    }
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
        result = values.filter(
          (v) => v !== null && v !== undefined).length;
      } else if (name === 'AND' || name === 'OR') {
        // P51B88-F: text/empty cells in the range ignored.
        const vals = values
          .filter((v) => v !== null && v !== undefined
            && typeof v !== 'string')
          .map((v) => (typeof v === 'boolean' ? v
            : v instanceof Date ? true : v !== 0));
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
    if (!this.visiting.size) this.ensureSpills();
    const key = `${sheetIdx}:${makeRef(row, col)}`;
    if (this.cache.has(key)) {
      const v = this.cache.get(key);
      if (v instanceof CellError) throw v;
      return v;
    }
    if (this.visiting.has(key)) throw new CellError('#CIRC!');
    const cell = this.wb.sheets[sheetIdx].cells[makeRef(row, col)];
    if (!cell || !cell.v) {
      // An empty cell inside a spill reads the spilled value
      // (P32-OFFICE), as in Excel.
      const overlay = this.spillOverlay[sheetIdx];
      const target = makeRef(row, col);
      if (!overlay.has(target)) {
        for (const cand of this.spillCandidates[sheetIdx] || []) {
          if (cand.row > row || cand.col > col) continue;
          if (!this.spillState[sheetIdx].has(cand.ref)) {
            this.spillAnchor(sheetIdx, cand.ref);
          }
          if (overlay.has(target)) break;
        }
      }
      if (overlay.has(target)) return overlay.get(target);
      if (!cell) return null;
    }
    const raw = cell.v || '';
    if (!raw.startsWith('=')) {
      const v = literal(raw);
      this.cache.set(key, v);
      return v;
    }
    const anchor = this.spillState[sheetIdx].get(makeRef(row, col));
    if (anchor === '#SPILL!' || anchor === '#CALC!') {
      const err = new CellError(anchor);
      this.cache.set(key, err);
      throw err;
    }
    if (Array.isArray(anchor)) {
      this.cache.set(key, anchor[0]);
      if (anchor[0] instanceof CellError) throw anchor[0];
      return anchor[0];
    }
    this.visiting.add(key);
    const outer = this.current;
    this.current = { row, col };
    try {
      let value = guard(this.node(parseFormula(raw), sheetIdx));
      if (value instanceof LambdaValue || value === OMITTED) {
        throw new CellError('#CALC!');
      }
      if (value === MISSING) value = 0;
      if (value instanceof CellError) throw value;
      if (Array.isArray(value)) {
        if (value.multi) throw new CellError('#VALUE!');
        if (value.length === 1) {
          value = value[0] === MISSING ? 0 : value[0];
        }
        else {
          const shaped = value.rows !== undefined
            ? value : makeArray(value, value.length, 1);
          const landed = this.landSpill(
            sheetIdx, makeRef(row, col), row, col, shaped);
          if (landed === '#SPILL!') throw new CellError('#SPILL!');
          [value] = shaped;
        }
      }
      if (value instanceof CellError) throw value;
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
  tableEntry(name, sheetIdx) {
    if (name !== null) {
      const entry = this.tables.get(name.toLowerCase());
      if (!entry) throw new CellError('#REF!');
      return entry;
    }
    if (this.current) {
      const { row, col } = this.current;
      for (const entry of this.tables.values()) {
        if (this.byName.get(entry.sheet.toLowerCase())
            !== sheetIdx) continue;
        const { r1, c1, r2, c2 } = rangeBounds(entry.ref);
        const dataR1 = r1 + (entry.no_header ? 0 : 1);
        const dataR2 = r2 - (entry.totals ? 1 : 0);
        if (row >= dataR1 && row <= dataR2
            && col >= c1 && col <= c2) return entry;
      }
    }
    throw new CellError('#VALUE!');
  }
  tableBounds(name, spec, sheetIdx) {
    // Mirrors Python _table_bounds (Excel semantics).
    const entry = this.tableEntry(name, sheetIdx);
    const idx = this.byName.get(entry.sheet.toLowerCase());
    const { r1, c1, r2, c2 } = rangeBounds(entry.ref);
    const header = entry.no_header ? 0 : 1;
    const totals = entry.totals ? 1 : 0;
    let rowSpec = 'data'; let column = null; let columnEnd = null;
    if (spec !== null) {
      const parsed = parseTableSpec(spec);
      if (!parsed) throw new CellError('#REF!');
      [rowSpec, column, columnEnd] = parsed;
    }
    let rows;
    if (rowSpec === 'all') rows = [r1, r2];
    else if (rowSpec === 'headers') {
      if (!header) throw new CellError('#REF!');
      rows = [r1, r1];
    } else if (rowSpec === 'totals') {
      if (!totals) throw new CellError('#REF!');
      rows = [r2, r2];
    } else if (rowSpec === 'thisrow') {
      if (!this.current || this.current.row < r1 + header
          || this.current.row > r2 - totals) {
        throw new CellError('#VALUE!');
      }
      rows = [this.current.row, this.current.row];
    } else rows = [r1 + header, r2 - totals];
    if (rows[0] > rows[1]) throw new CellError('#REF!');
    let cols = [c1, c2];
    if (column !== null) {
      const lowered = entry.columns.map((n) => n.toLowerCase());
      const find = (text) => {
        const at = lowered.indexOf(text.toLowerCase());
        if (at < 0) throw new CellError('#REF!');
        return c1 + at;
      };
      const first = find(column);
      const last = columnEnd ? find(columnEnd) : first;
      cols = [Math.min(first, last), Math.max(first, last)];
    }
    if ((rows[1] - rows[0] + 1) * (cols[1] - cols[0] + 1)
        > MAX_RANGE_CELLS) throw new CellError('#VALUE!');
    return { idx, r1: rows[0], c1: cols[0],
      r2: rows[1], c2: cols[1] };
  }
  isTableName(node, sheetIdx) {
    return node.k === 'name' && node.sheet === null
      && !this.letEnv.some(
        (f) => node.name.toLowerCase() in f)
      && this.tables.has(node.name.toLowerCase())
      && !this.nameEntry(null, node.name, sheetIdx)[1];
  }
  nodeAt(node, sheetIdx, row, col) {
    if (!this.visiting.size) this.ensureSpills();
    const outer = this.current;
    this.current = { row, col };
    try { return this.node(node, sheetIdx); } finally {
      this.current = outer;
    }
  }
  scalar(node, sheetIdx) {
    const value = this.node(node, sheetIdx);
    if (value instanceof CellError) throw value;
    if (value instanceof LambdaValue) throw new CellError('#CALC!');
    if (value === OMITTED) throw new CellError('#VALUE!');
    if (Array.isArray(value)) {
      if (value.multi) throw new CellError('#VALUE!');
      if (value.length === 1) return value[0];
      throw new CellError('#VALUE!');
    }
    return value;
  }
  node(node, sheetIdx) {
    switch (node.k) {
      case 'error': throw new CellError(node.code);
      case 'num': case 'str': case 'bool': return guard(node.v);
      case 'ref': return this.cellValue(this.sheetIndex(node.sheet, sheetIdx), node.ref);
      case 'table': {
        const b = this.tableBounds(node.name, node.spec, sheetIdx);
        return this.node({ k: 'range',
          sheet: this.wb.sheets[b.idx].name,
          a: makeRef(b.r1, b.c1), b: makeRef(b.r2, b.c2) },
        sheetIdx);
      }
      case 'name': {
        if (this.isTableName(node, sheetIdx)) {
          const b = this.tableBounds(node.name, null, sheetIdx);
          return this.node({ k: 'range',
            sheet: this.wb.sheets[b.idx].name,
            a: makeRef(b.r1, b.c1), b: makeRef(b.r2, b.c2) },
          sheetIdx);
        }
        return this.nameValue(node.sheet, node.name, sheetIdx);
      }
      case 'apply': {
        const fn = this.node(node.fn, sheetIdx);
        if (!(fn instanceof LambdaValue)) {
          throw new CellError('#CALC!');
        }
        return this.applyLambda(fn, node.args, sheetIdx);
      }
      case 'optional': throw new CellError('#VALUE!');
      case 'missing': return MISSING;
      case 'implicit': // P51B102-F @operand never spills
        return this.implicitValue(node.v, sheetIdx);
      case 'isect': { // P51B94-F overlap rectangle
        const b = this.refBounds(node, sheetIdx);
        return this.node({ k: 'range',
          sheet: this.wb.sheets[b.idx].name,
          a: makeRef(b.r1, b.c1), b: makeRef(b.r2, b.c2) },
        sheetIdx);
      }
      case 'union': { // P51B94-F every part's cells in order
        const values = [];
        for (const part of node.parts) {
          const got = this.node(part, sheetIdx);
          if (Array.isArray(got)) values.push(...got);
          else values.push(got);
        }
        return makeArray(values, values.length, 1, false, true);
      }
      case 'range3d': {
        // P51B96-F every sheet first..second inclusive
        // (either order), flattened like a union,
        // mirroring Python. Unknown sheet #REF!.
        let lo = this.sheetIndex(node.sheet, sheetIdx);
        let hi = this.sheetIndex(node.sheet2, sheetIdx);
        [lo, hi] = [Math.min(lo, hi), Math.max(lo, hi)];
        const a = parseRef(node.a); const b = parseRef(node.b);
        const r1 = Math.min(a.row, b.row);
        const r2 = Math.max(a.row, b.row);
        const c1 = Math.min(a.col, b.col);
        const c2 = Math.max(a.col, b.col);
        if (lo === hi) {
          // P51B105-F one-sheet span is just that range.
          return this.node({ k: 'range',
            sheet: this.wb.sheets[lo].name,
            a: makeRef(r1, c1), b: makeRef(r2, c2) },
          sheetIdx);
        }
        if ((hi - lo + 1) * (r2 - r1 + 1) * (c2 - c1 + 1)
            > MAX_RANGE_CELLS) throw new CellError('#VALUE!');
        const values = [];
        for (let idx = lo; idx <= hi; idx += 1) {
          for (let r = r1; r <= r2; r += 1) {
            for (let c = c1; c <= c2; c += 1) {
              if (this.tolerant) {
                try {
                  values.push(this.cellValue(idx, makeRef(r, c)));
                } catch (err) {
                  if (!(err instanceof CellError)) throw err;
                  values.push(err);
                }
              } else {
                values.push(this.cellValue(idx, makeRef(r, c)));
              }
            }
          }
        }
        return makeArray(values, values.length, 1, false, true);
      }
      case 'range': {
        const { idx, r1, c1, r2, c2 } = this.rangeBounds(node, sheetIdx);
        if (this.tolerant) {
          // P43-OFFICE tolerant array evaluation:
          // error cells ride as their CellError,
          // never cached.
          const out = [];
          for (let r = r1; r <= r2; r += 1) {
            for (let c = c1; c <= c2; c += 1) {
              try {
                out.push(this.cellValue(idx, makeRef(r, c)));
              } catch (err) {
                if (!(err instanceof CellError)) throw err;
                out.push(err);
              }
            }
          }
          return makeArray(out, r2 - r1 + 1, c2 - c1 + 1);
        }
        const key = `${idx}:${r1}:${c1}:${r2}:${c2}`;
        const cached = this.rangeCache.get(key);
        if (cached) return cached;
        // Successes only, as in the Python twin.
        const out = [];
        for (let r = r1; r <= r2; r += 1) {
          for (let c = c1; c <= c2; c += 1) out.push(this.cellValue(idx, makeRef(r, c)));
        }
        const shaped = makeArray(out, r2 - r1 + 1, c2 - c1 + 1);
        this.rangeCache.set(key, shaped);
        return shaped;
      }
      case 'array': {
        const rows = node.rows;
        return makeArray(rows.flat().map((v) => (
          v instanceof CellError ? v : guard(v))),
        rows.length, rows[0].length, true);
      }
      case 'spill': {
        const idx = this.sheetIndex(node.sheet, sheetIdx);
        const { row, col } = parseRef(node.ref);
        return this.spillArray(idx, row, col);
      }
      case 'rangeof': { // P51B103-F A1#:A3 rectangle
        const b = this.refBounds(node, sheetIdx);
        return this.node({ k: 'range',
          sheet: this.wb.sheets[b.idx].name,
          a: makeRef(b.r1, b.c1), b: makeRef(b.r2, b.c2) },
        sheetIdx);
      }
      case 'unary': {
        const raw = this.node(node.v, sheetIdx);
        if (Array.isArray(raw) && raw.multi) {
          throw new CellError('#VALUE!');
        }
        const apply = (v) => {
          try {
            const n = toNumber(v);
            return guard(node.op === '-' ? -n
              : node.op === '%' ? n / 100 : n);
          } catch (err) {
            if (this.tolerant && err instanceof CellError) {
              return err;
            }
            throw err;
          }
        };
        if (Array.isArray(raw)) {
          const values = raw.map(apply);
          return raw.rows !== undefined
            ? makeArray(values, raw.rows, raw.cols) : values;
        }
        return apply(raw);
      }
      case 'bin': return this.binary(node, sheetIdx);
      case 'call': return this.call(node, sheetIdx);
      default: throw new CellError('#VALUE!');
    }
  }
  binary(node, sheetIdx) {
    const left = this.node(node.l, sheetIdx);
    const right = this.node(node.r, sheetIdx);
    if ((Array.isArray(left) && left.multi)
        || (Array.isArray(right) && right.multi)) {
      // P51B105-F union/3D arithmetic #VALUE!, as LO.
      throw new CellError('#VALUE!');
    }
    const { op } = node;
    if (Array.isArray(left) || Array.isArray(right)) {
      // Array arithmetic with broadcasting (P31-OFFICE).
      const shape = (value) => {
        if (Array.isArray(value) && value.rows !== undefined) {
          return [value.rows, value.cols, gridOf(value)];
        }
        if (Array.isArray(value)) return [1, value.length, [[...value]]];
        return [1, 1, [[value]]];
      };
      const [lRows, lCols, lGrid] = shape(left);
      const [rRows, rCols, rGrid] = shape(right);
      if (lRows === 1 && lCols === 1 && rRows === 1 && rCols === 1) {
        return this.binaryValues(op, lGrid[0][0], rGrid[0][0]);
      }
      const rows = Math.max(lRows, rRows);
      const cols = Math.max(lCols, rCols);
      if (![1, rows].includes(lRows) || ![1, rows].includes(rRows)
          || ![1, cols].includes(lCols) || ![1, cols].includes(rCols)
          || rows * cols > MAX_RANGE_CELLS) {
        throw new CellError('#VALUE!');
      }
      const out = [];
      for (let r = 0; r < rows; r += 1) {
        for (let c = 0; c < cols; c += 1) {
          try {
            out.push(this.binaryValues(op,
              lGrid[Math.min(r, lRows - 1)][Math.min(c, lCols - 1)],
              rGrid[Math.min(r, rRows - 1)][Math.min(c, rCols - 1)]));
          } catch (err) {
            // P43-OFFICE: inside AGGREGATE's
            // ignore-errors evaluation an error
            // element stays an element.
            if (!this.tolerant
                || !(err instanceof CellError)) throw err;
            out.push(err);
          }
        }
      }
      return makeArray(out, rows, cols);
    }
    return this.binaryValues(op, left, right);
  }
  binaryValues(op, left, right) {
    if (left instanceof CellError) throw left;
    if (right instanceof CellError) throw right;
    if (op === '&') return guard(valueToText(left) + valueToText(right));
    if (['=', '<>', '<', '<=', '>', '>='].includes(op)) {
      return compareValues(op, left, right);
    }
    // SWARM-E: Indian date text in arithmetic, mirroring
    // backend _binary_values ("15/08/2026" + 7, days between).
    if (op === '+' || op === '-') {
      if (typeof left === 'string' && typeof right !== 'string') {
        const parsed = indianDate(left);
        if (parsed) left = parsed;
      }
      if (typeof right === 'string' && typeof left !== 'string') {
        const parsed = indianDate(right);
        if (parsed) right = parsed;
      }
      if (typeof left === 'string' && typeof right === 'string'
        && op === '-') {
        const parsedLeft = indianDate(left);
        const parsedRight = indianDate(right);
        if (parsedLeft && parsedRight) {
          left = parsedLeft; right = parsedRight;
        }
      }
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
      // P51B86-F: (-2)^2% is #NUM! in Excel, not #VALUE!.
      if (Number.isNaN(result)) throw new CellError('#NUM!');
      if (!Number.isFinite(result)) throw new CellError('#VALUE!');
      return result;
    }
    throw new CellError('#VALUE!');
  }
  cellOrError(idx, ref) {
    try { return this.cellValue(idx, ref); } catch (err) {
      if (err instanceof CellError) return err;
      throw err;
    }
  }
  grid(node, sheetIdx, tolerant = false) {
    // P51B88-F tolerant: error cells in a reference ride
    // as CellError elements for criteria/lookup callers;
    // a direct error expression still propagates.
    if (node.k === 'range') {
      const { idx, r1, c1, r2, c2 } = this.rangeBounds(node, sheetIdx);
      const out = [];
      for (let r = r1; r <= r2; r += 1) {
        const row = [];
        for (let c = c1; c <= c2; c += 1) {
          row.push(tolerant
            ? this.cellOrError(idx, makeRef(r, c))
            : this.cellValue(idx, makeRef(r, c)));
        }
        out.push(row);
      }
      return out;
    }
    if (node.k === 'ref') {
      if (tolerant) {
        const idx = this.sheetIndex(node.sheet, sheetIdx);
        return [[this.cellOrError(idx, node.ref)]];
      }
      return [[this.node(node, sheetIdx)]];
    }
    if (tolerant && ['name', 'spill', 'table'].includes(node.k)) {
      this.tolerant += 1;
      try {
        return gridOf(this.node(node, sheetIdx));
      } catch (err) {
        if (err instanceof CellError) return [[err]];
        throw err;
      } finally { this.tolerant -= 1; }
    }
    return gridOf(this.node(node, sheetIdx));
  }
  gridSized(node, sheetIdx, rows, cols, tolerant = false) {
    if (['range', 'ref', 'table'].includes(node.k)
        || this.isTableName(node, sheetIdx)) {
      let idx; let r1; let c1;
      if (node.k === 'range') {
        ({ idx, r1, c1 } = this.rangeBounds(node, sheetIdx));
      } else if (node.k === 'table' || node.k === 'name') {
        ({ idx, r1, c1 } = this.refBounds(node, sheetIdx));
      } else {
        idx = this.sheetIndex(node.sheet, sheetIdx);
        ({ row: r1, col: c1 } = parseRef(node.ref));
      }
      if (rows * cols > MAX_RANGE_CELLS) throw new CellError('#VALUE!');
      const out = [];
      for (let dr = 0; dr < rows; dr += 1) {
        const row = [];
        for (let dc = 0; dc < cols; dc += 1) {
          row.push(tolerant
            ? this.cellOrError(idx, makeRef(r1 + dr, c1 + dc))
            : this.cellValue(idx, makeRef(r1 + dr, c1 + dc)));
        }
        out.push(row);
      }
      return out;
    }
    return this.grid(node, sheetIdx, tolerant);
  }
  criteriaMask(pairs, sheetIdx) {
    let shape = null;
    const grids = [];
    for (const [rangeNode, criteriaNode] of pairs) {
      const grid = this.grid(rangeNode, sheetIdx, true);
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
      if (value instanceof CellError) break; // P51B88-F
      if (value === null || value === undefined || value === '') continue;
      if (mode === 'floor') {
        if (compareValues('<=', value, lookup)) best = i; else break;
      } else if (compareValues('>=', value, lookup)) best = i;
      else break;
    }
    return best;
  }
  // P31-OFFICE reference family, mirroring the Python twin:
  // dynamic references only point inside this workbook.
  range3dBounds(node, sheetIdx) {
    let lo = this.sheetIndex(node.sheet, sheetIdx);
    let hi = this.sheetIndex(node.sheet2, sheetIdx);
    [lo, hi] = [Math.min(lo, hi), Math.max(lo, hi)];
    const a = parseRef(node.a); const b = parseRef(node.b);
    const r1 = Math.min(a.row, b.row);
    const r2 = Math.max(a.row, b.row);
    const c1 = Math.min(a.col, b.col);
    const c2 = Math.max(a.col, b.col);
    if (r1 < 1 || r2 > MAX_ROWS || c1 < 1 || c2 > MAX_COLS) {
      throw new CellError('#REF!');
    }
    return { lo, hi, r1, c1, r2, c2 };
  }
  resolveRange3d(node, sheetIdx) {
    // P51B105-F, mirroring Python.
    if (node.k === 'range3d') {
      return this.range3dBounds(node, sheetIdx);
    }
    if (node.k === 'call' && node.name === 'INDIRECT') {
      let node3d = null;
      try {
        node3d = this.indirect3dNode(node.args, sheetIdx);
      } catch { return null; }
      return node3d
        ? this.range3dBounds(node3d, sheetIdx) : null;
    }
    if (node.k === 'call' && ['IF', 'IFS', 'SWITCH',
      'CHOOSE'].includes(node.name)) {
      let branch;
      try {
        branch = this.refBranch(node, sheetIdx);
      } catch { return null; }
      return this.resolveRange3d(branch, sheetIdx);
    }
    if (node.k === 'name' && !(node.sheet === null
        && this.letEnv.some(
          (f) => node.name.toLowerCase() in f))) {
      const [scope, entry] = this.nameEntry(
        node.sheet, node.name, sheetIdx);
      if (!entry) return null;
      const key = `${scope}:${node.name.toLowerCase()}`;
      if (this.visitingNames.has(key)) return null;
      const context = scope >= 0 ? scope : sheetIdx;
      this.visitingNames.add(key);
      try {
        return this.resolveRange3d(
          parseFormula(nameRefFormula(entry.ref)), context);
      } catch { return null; } finally {
        this.visitingNames.delete(key);
      }
    }
    return null;
  }
  areaBoundsList(node, sheetIdx) {
    // P51B105-F, mirroring Python.
    if (node.k === 'union') {
      const areas = [];
      for (const part of node.parts) {
        const got = this.areaBoundsList(part, sheetIdx);
        if (!got) return null;
        areas.push(...got);
      }
      return areas;
    }
    if (node.k === 'range3d') {
      const { lo, hi, r1, c1, r2, c2 } = this.range3dBounds(
        node, sheetIdx);
      const areas = [];
      for (let idx = lo; idx <= hi; idx += 1) {
        areas.push({ idx, r1, c1, r2, c2 });
      }
      return areas;
    }
    if (node.k === 'call' && ['IF', 'IFS', 'SWITCH',
      'CHOOSE'].includes(node.name)) {
      return this.areaBoundsList(
        this.refBranch(node, sheetIdx), sheetIdx);
    }
    if (node.k === 'call' && node.name === 'INDIRECT') {
      const node3d = this.indirect3dNode(node.args, sheetIdx);
      if (node3d) return this.areaBoundsList(node3d, sheetIdx);
      return [this.indirectBounds(node.args, sheetIdx)];
    }
    if (node.k === 'name' && !(node.sheet === null
        && this.letEnv.some(
          (f) => node.name.toLowerCase() in f))) {
      const [scope, entry] = this.nameEntry(
        node.sheet, node.name, sheetIdx);
      if (!entry) {
        return this.isTableName(node, sheetIdx)
          ? [this.tableBounds(node.name, null, sheetIdx)]
          : null;
      }
      const key = `${scope}:${node.name.toLowerCase()}`;
      if (this.visitingNames.has(key)) {
        throw new CellError('#CIRC!');
      }
      const context = scope >= 0 ? scope : sheetIdx;
      this.visitingNames.add(key);
      try {
        return this.areaBoundsList(
          parseFormula(nameRefFormula(entry.ref)), context);
      } finally {
        this.visitingNames.delete(key);
      }
    }
    try {
      return [this.refBounds(node, sheetIdx)];
    } catch (err) {
      if (err instanceof CellError && err.code === '#VALUE!') {
        return null;
      }
      throw err;
    }
  }
  largeAggregate(name, args, sheetIdx) {
    // P51B105-F SUM(Jan:Mar!A:A) etc, mirroring Python:
    // per-sheet/per-column prefix aggregates combine.
    const perArg = [];
    let large = false;
    for (const arg of args) {
      let areas = null;
      try {
        areas = this.areaBoundsList(arg, sheetIdx);
      } catch { return null; }
      if (areas && areas.reduce((sum, b) => sum
          + (b.r2 - b.r1 + 1) * (b.c2 - b.c1 + 1), 0)
          > MAX_RANGE_CELLS) {
        large = true;
        perArg.push(areas);
      } else perArg.push(null);
    }
    if (!large) return null;
    let total = 0; let count = 0; let counta = 0;
    const extremes = [];
    args.forEach((arg, i) => {
      const areas = perArg[i];
      if (!areas) {
        if (name === 'COUNTA') {
          const value = this.node(arg, sheetIdx);
          counta += Array.isArray(value)
            ? value.filter(
              (v) => v !== null && v !== undefined).length
            : 1;
          return;
        }
        const nums = this.aggNumbers(
          [arg], sheetIdx, name !== 'COUNT');
        total += nums.reduce((a, b) => a + b, 0);
        count += nums.length;
        extremes.push(...nums);
        return;
      }
      for (const b of areas) {
        for (let col = b.c1; col <= b.c2; col += 1) {
          const node = { k: 'range',
            sheet: this.wb.sheets[b.idx].name,
            a: makeRef(b.r1, col), b: makeRef(b.r2, col) };
          if (name === 'COUNTA') {
            counta += this.rangeAggregate(
              'COUNTA', node, sheetIdx);
          } else {
            if (name === 'SUM' || name === 'AVERAGE') {
              total += this.rangeAggregate(
                'SUM', node, sheetIdx);
            }
            if (name === 'COUNT' || name === 'AVERAGE') {
              count += this.rangeAggregate(
                'COUNT', node, sheetIdx);
            }
            if (name === 'MIN' || name === 'MAX') {
              try {
                extremes.push(this.rangeAggregate(
                  name, node, sheetIdx));
              } catch (err) {
                if (!(err instanceof CellError)
                    || err.code !== '#VALUE!') throw err;
              }
            }
          }
        }
      }
    });
    if (name === 'SUM') return guard(total);
    if (name === 'COUNT') return count;
    if (name === 'COUNTA') return counta;
    if (name === 'AVERAGE') {
      if (!count) throw new CellError('#DIV/0!');
      return guard(total / count);
    }
    if (!extremes.length) throw new CellError('#VALUE!');
    return name === 'MIN'
      ? Math.min(...extremes) : Math.max(...extremes);
  }
  indirect3dNode(args, sheetIdx) {
    // P51B105-F INDIRECT("Jan:Mar!A1"), mirroring Python.
    if (args.length < 1 || args.length > 2) return null;
    let text; let a1;
    try {
      text = valueToText(this.scalar(args[0], sheetIdx)).trim();
      a1 = args.length === 2
        ? toBool(this.scalar(args[1], sheetIdx)) : true;
    } catch { return null; }
    if (!a1 || ['[', ']', '://', '\\'].some(
      (m) => text.includes(m))) return null;
    const match = /^'((?:[^']|'')+):((?:[^']|'')+)'!(.+)$/s
      .exec(text)
      || /^([^\s!:'"]+):([^\s!:'"]+)!(.+)$/s.exec(text);
    if (!match) return null;
    const first = match[1].replaceAll("''", "'");
    const second = match[2].replaceAll("''", "'");
    const rest = match[3].trim();
    let whole = /^\$?([A-Za-z]{1,3}):\$?([A-Za-z]{1,3})$/
      .exec(rest);
    if (whole) {
      const cols = [lettersToCol(whole[1]),
        lettersToCol(whole[2])];
      if (!cols.every((c) => c >= 1 && c <= MAX_COLS)) {
        throw new CellError('#REF!');
      }
      return { k: 'range3d', sheet: first, sheet2: second,
        a: `${colToLetters(cols[0])}1`,
        b: `${colToLetters(cols[1])}${MAX_ROWS}` };
    }
    whole = /^\$?(\d{1,7}):\$?(\d{1,7})$/.exec(rest);
    if (whole) {
      const rows = [Number(whole[1]), Number(whole[2])];
      if (!rows.every((r) => r >= 1 && r <= MAX_ROWS)) {
        throw new CellError('#REF!');
      }
      return { k: 'range3d', sheet: first, sheet2: second,
        a: `A${rows[0]}`,
        b: `${colToLetters(MAX_COLS)}${rows[1]}` };
    }
    if (!/^\$?[A-Za-z]{1,3}\$?\d{1,7}(?::\$?[A-Za-z]{1,3}\$?\d{1,7})?$/
      .test(rest)) return null;
    const [start, end] = rest.split(':');
    return { k: 'range3d', sheet: first, sheet2: second,
      a: start, b: end || start };
  }
  areaNodes(node, sheetIdx) {
    // P51B98-F: a union's parts are its areas (nested
    // unions flatten), a defined name pointing at a union
    // resolves to its areas, anything else is one area.
    // INDEX(...,area) and AREAS share this.
    if (node.k === 'union') {
      const areas = [];
      for (const part of node.parts) {
        areas.push(...this.areaNodes(part, sheetIdx));
      }
      return areas;
    }
    if (node.k === 'name' && !(node.sheet === null
        && this.letEnv.some(
          (f) => node.name.toLowerCase() in f))) {
      const [scope, entry] = this.nameEntry(
        node.sheet, node.name, sheetIdx);
      if (entry) {
        const key = `${scope}:${node.name.toLowerCase()}`;
        if (this.visitingNames.has(key)) {
          throw new CellError('#CIRC!');
        }
        const context = scope >= 0 ? scope : sheetIdx;
        this.visitingNames.add(key);
        try {
          return this.areaNodes(
            parseFormula(nameRefFormula(entry.ref)), context);
        } finally {
          this.visitingNames.delete(key);
        }
      }
    }
    return [[node, sheetIdx]];
  }
  indexArea(args, sheetIdx) {
    // P51B98-F, mirroring Python: area defaults to 1 and
    // truncates; below 1 is #VALUE!, past the last area
    // #REF!. P51B100-F: the 2-argument form over a
    // multi-area reference reads a one-row/one-column
    // first area as a vector (INDEX((A1,B2),1) = 1, ,2)
    // #REF!); a two-dimensional first area is #VALUE!.
    if (args.length < 2 || args.length > 4) {
      throw new CellError('#VALUE!');
    }
    const areas = this.areaNodes(args[0], sheetIdx);
    if (args.length === 2 && areas.length > 1) {
      let twoDimensional = false;
      try {
        const b = this.refBounds(areas[0][0], areas[0][1]);
        twoDimensional = b.r2 > b.r1 && b.c2 > b.c1;
      } catch { /* value/ref form surfaces the error */ }
      if (twoDimensional) throw new CellError('#VALUE!');
    }
    const area = args.length === 4
      ? Math.trunc(toNumber(this.scalar(args[3], sheetIdx)))
      : 1;
    if (area < 1) throw new CellError('#VALUE!');
    if (area > areas.length) throw new CellError('#REF!');
    const [node, context] = areas[area - 1];
    const bounds3d = this.resolveRange3d(node, context);
    if (bounds3d && bounds3d.hi > bounds3d.lo) {
      throw new CellError('#REF!'); // INDEX over 3D, as LO
    }
    const row = Math.trunc(
      toNumber(this.scalar(args[1], sheetIdx)));
    const col = args.length >= 3
      ? Math.trunc(toNumber(this.scalar(args[2], sheetIdx)))
      : null;
    return [node, context, row, col];
  }
  refBranch(node, sheetIdx) {
    // P51B99-F, mirroring Python: the branch a lazy
    // IF/IFS/SWITCH/CHOOSE picks, same selector errors,
    // dead branches unread; a missing IF else picks
    // nothing (#VALUE!).
    const { name, args } = node;
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    if (name === 'IF') {
      if (args.length < 2 || args.length > 3) {
        throw new CellError('#VALUE!');
      }
      if (toBool(scalar(0))) return args[1];
      if (args.length === 3) return args[2];
      throw new CellError('#VALUE!');
    }
    if (name === 'IFS') {
      if (args.length < 2 || args.length % 2) {
        throw new CellError('#VALUE!');
      }
      for (let i = 0; i < args.length; i += 2) {
        if (toBool(scalar(i))) return args[i + 1];
      }
      throw new CellError('#N/A');
    }
    if (name === 'SWITCH') {
      if (args.length < 3) throw new CellError('#VALUE!');
      const wanted = scalar(0);
      const rest = args.slice(1);
      for (let i = 0; i < Math.floor(rest.length / 2); i += 1) {
        if (compareValues(
          '=', wanted, this.scalar(rest[2 * i], sheetIdx))) {
          return rest[2 * i + 1];
        }
      }
      if (rest.length % 2) return rest[rest.length - 1];
      throw new CellError('#N/A');
    }
    if (args.length < 2) throw new CellError('#VALUE!');
    const pick = Math.trunc(toNumber(scalar(0)));
    if (pick < 1 || pick > args.length - 1) {
      throw new CellError('#VALUE!');
    }
    return args[pick];
  }
  implicitPick(bounds) {
    // P51B102-F, mirroring Python: vertical range picks
    // the formula's row, horizontal its column, 2-D
    // needs both, single cell is itself, else #VALUE!.
    const { idx, r1, c1, r2, c2 } = bounds;
    if (r1 === r2 && c1 === c2) return bounds;
    if (!this.current) throw new CellError('#VALUE!');
    const { row, col } = this.current;
    if (c1 === c2) {
      if (row < r1 || row > r2) throw new CellError('#VALUE!');
      return { idx, r1: row, c1, r2: row, c2: c1 };
    }
    if (r1 === r2) {
      if (col < c1 || col > c2) throw new CellError('#VALUE!');
      return { idx, r1, c1: col, r2: r1, c2: col };
    }
    if (row < r1 || row > r2 || col < c1 || col > c2) {
      throw new CellError('#VALUE!');
    }
    return { idx, r1: row, c1: col, r2: row, c2: col };
  }
  implicitRawBounds(node, sheetIdx) {
    // Unpicked bounds when @operand points at cells
    // (incl. a spill range's anchor footprint); #VALUE!
    // here means read it as a value instead, while a
    // no-intersection pick never falls back.
    if (node.k === 'implicit') {
      return this.implicitBounds(node.v, sheetIdx);
    }
    if (node.k === 'call' && node.name === 'SINGLE') {
      if (node.args.length !== 1) throw new CellError('#VALUE!');
      return this.implicitBounds(node.args[0], sheetIdx);
    }
    if (node.k === 'spill') {
      return this.spillBounds(node, sheetIdx);
    }
    return this.refBounds(node, sheetIdx);
  }
  implicitBounds(node, sheetIdx) {
    return this.implicitPick(
      this.implicitRawBounds(node, sheetIdx));
  }
  implicitMulti(node, sheetIdx) {
    // Union / 3-D operands have no one intersecting
    // cell (#VALUE!, never a flattened top-left).
    if (node.k === 'union' || node.k === 'range3d') return true;
    if (node.k === 'implicit') {
      return this.implicitMulti(node.v, sheetIdx);
    }
    if (node.k === 'call' && node.name === 'SINGLE'
        && node.args.length === 1) {
      return this.implicitMulti(node.args[0], sheetIdx);
    }
    if (node.k === 'call' && ['IF', 'IFS', 'SWITCH', 'CHOOSE']
      .includes(node.name)) {
      let branch;
      try {
        branch = this.refBranch(node, sheetIdx);
      } catch { return false; }
      return this.implicitMulti(branch, sheetIdx);
    }
    if (node.k === 'name' && !(node.sheet === null
        && this.letEnv.some(
          (f) => node.name.toLowerCase() in f))) {
      let scope; let entry;
      try {
        [scope, entry] = this.nameEntry(
          node.sheet, node.name, sheetIdx);
      } catch { return false; }
      if (!entry) return false;
      const key = `${scope}:${node.name.toLowerCase()}`;
      if (this.visitingNames.has(key)) return false;
      const context = scope >= 0 ? scope : sheetIdx;
      this.visitingNames.add(key);
      try {
        return this.implicitMulti(
          parseFormula(nameRefFormula(entry.ref)), context);
      } catch { return false; } finally {
        this.visitingNames.delete(key);
      }
    }
    return false;
  }
  implicitValue(node, sheetIdx) {
    // Reference picks its intersecting cell (empty 0);
    // single value is itself; array picks top-left.
    if (this.implicitMulti(node, sheetIdx)) {
      throw new CellError('#VALUE!');
    }
    if (node.k === 'call' && node.name === 'IF') {
      if (node.args.length < 2 || node.args.length > 3) {
        throw new CellError('#VALUE!');
      }
      if (toBool(this.scalar(node.args[0], sheetIdx))) {
        return this.implicitValue(node.args[1], sheetIdx);
      }
      if (node.args.length === 3) {
        return this.implicitValue(node.args[2], sheetIdx);
      }
      return false;
    }
    let bounds = null;
    try {
      bounds = this.implicitRawBounds(node, sheetIdx);
    } catch (err) {
      if (!(err instanceof CellError)
          || err.code !== '#VALUE!') throw err;
    }
    if (bounds) {
      return this.refValue(this.implicitPick(bounds));
    }
    const value = this.node(node, sheetIdx);
    if (value instanceof CellError) throw value;
    if (value instanceof LambdaValue) {
      throw new CellError('#CALC!');
    }
    if (value === OMITTED) throw new CellError('#VALUE!');
    if (Array.isArray(value)) {
      if (!value.length) throw new CellError('#VALUE!');
      const top = value[0];
      if (top instanceof CellError) throw top;
      return top === null || top === undefined
        || top === MISSING ? 0 : top;
    }
    return value;
  }
  refBounds(node, sheetIdx) {
    if (node.k === 'ref') {
      const idx = this.sheetIndex(node.sheet, sheetIdx);
      const { row, col } = parseRef(node.ref);
      if (row < 1 || row > MAX_ROWS || col < 1 || col > MAX_COLS) {
        throw new CellError('#REF!');
      }
      return { idx, r1: row, c1: col, r2: row, c2: col };
    }
    if (node.k === 'range') return this.rangeBounds(node, sheetIdx);
    if (node.k === 'range3d') {
      // P51B105-F ISREF/AREAS/ROW/CELL first sheet, as LO.
      const { lo, r1, c1, r2, c2 } = this.range3dBounds(
        node, sheetIdx);
      return { idx: lo, r1, c1, r2, c2 };
    }
    if (node.k === 'table') {
      return this.tableBounds(node.name, node.spec, sheetIdx);
    }
    if (node.k === 'spill') {
      // P51B103-F: ROW/ISREF/OFFSET/… of A1# point at
      // its footprint cells.
      return this.spillBounds(node, sheetIdx);
    }
    if (node.k === 'rangeof') {
      const a = this.refBounds(node.l, sheetIdx);
      const b = this.refBounds(node.r, sheetIdx);
      if (a.idx !== b.idx) throw new CellError('#REF!');
      return { idx: a.idx, r1: Math.min(a.r1, b.r1),
        c1: Math.min(a.c1, b.c1), r2: Math.max(a.r2, b.r2),
        c2: Math.max(a.c2, b.c2) };
    }
    if (node.k === 'implicit'
        || (node.k === 'call' && node.name === 'SINGLE')) {
      // P51B102-F: the pick is a single-cell reference;
      // a value operand is #VALUE! (ISREF(@{1;2}) FALSE).
      const operand = node.k === 'implicit' ? node.v
        : node.args.length === 1 ? node.args[0] : null;
      if (!operand || this.implicitMulti(operand, sheetIdx)) {
        throw new CellError('#VALUE!');
      }
      return this.implicitBounds(operand, sheetIdx);
    }
    if (node.k === 'isect') { // P51B94-F; disjoint #NULL!
      const a = this.refBounds(node.l, sheetIdx);
      const b = this.refBounds(node.r, sheetIdx);
      if (a.idx !== b.idx) throw new CellError('#NULL!');
      const out = { idx: a.idx, r1: Math.max(a.r1, b.r1),
        c1: Math.max(a.c1, b.c1), r2: Math.min(a.r2, b.r2),
        c2: Math.min(a.c2, b.c2) };
      if (out.r1 > out.r2 || out.c1 > out.c2) {
        throw new CellError('#NULL!');
      }
      return out;
    }
    if (node.k === 'name') {
      if (node.sheet === null
          && this.letEnv.some((f) => node.name.toLowerCase() in f)) {
        throw new CellError('#VALUE!');
      }
      const [scope, entry] = this.nameEntry(node.sheet, node.name, sheetIdx);
      if (!entry) {
        if (this.isTableName(node, sheetIdx)) {
          return this.tableBounds(node.name, null, sheetIdx);
        }
        throw new CellError('#NAME?');
      }
      const key = `${scope}:${node.name.toLowerCase()}`;
      if (this.visitingNames.has(key)) throw new CellError('#CIRC!');
      this.visitingNames.add(key);
      try {
        return this.refBounds(parseFormula(nameRefFormula(entry.ref)),
          scope >= 0 ? scope : sheetIdx);
      } finally {
        this.visitingNames.delete(key);
      }
    }
    if (node.k === 'call' && node.name === 'OFFSET') {
      return this.offsetBounds(node.args, sheetIdx);
    }
    if (node.k === 'call' && node.name === 'INDIRECT') {
      return this.indirectBounds(node.args, sheetIdx);
    }
    if (node.k === 'call' && ['IF', 'IFS', 'SWITCH', 'CHOOSE']
      .includes(node.name)) {
      // P51B99-F, mirroring Python: a lazy branch picking
      // a reference is a reference (ISREF/ROW/CELL).
      return this.refBounds(
        this.refBranch(node, sheetIdx), sheetIdx);
    }
    if (node.k === 'call' && node.name === 'INDEX') {
      // P51B98-F: the area argument picks the union part.
      const [areaNode, context, row0, col0] = this.indexArea(
        node.args, sheetIdx);
      const base = this.refBounds(areaNode, context);
      const rows = base.r2 - base.r1 + 1;
      const cols = base.c2 - base.c1 + 1;
      let row = row0;
      let col = col0;
      if (col === null) {
        if (rows === 1 && cols > 1) { col = row; row = 1; } else if (cols === 1) col = 1;
        else col = 0;
      }
      if (row < 0 || col < 0) throw new CellError('#VALUE!');
      if (row > rows || col > cols) {
        throw new CellError('#REF!');
      }
      return {
        idx: base.idx,
        r1: row === 0 ? base.r1 : base.r1 + row - 1,
        c1: col === 0 ? base.c1 : base.c1 + col - 1,
        r2: row === 0 ? base.r2 : base.r1 + row - 1,
        c2: col === 0 ? base.c2 : base.c1 + col - 1,
      };
    }
    throw new CellError('#VALUE!');
  }
  offsetBounds(args, sheetIdx) {
    if (args.length < 3 || args.length > 5) throw new CellError('#VALUE!');
    const bounds3d = this.resolveRange3d(args[0], sheetIdx);
    if ((bounds3d && bounds3d.hi > bounds3d.lo)
        || this.areaNodes(args[0], sheetIdx).length > 1) {
      throw new CellError('#VALUE!'); // OFFSET union/3D, as LO
    }
    const base = this.refBounds(args[0], sheetIdx);
    const num = (i) => Math.trunc(toNumber(this.scalar(args[i], sheetIdx)));
    const top = base.r1 + num(1);
    const left = base.c1 + num(2);
    const height = args.length >= 4 ? num(3) : base.r2 - base.r1 + 1;
    const width = args.length === 5 ? num(4) : base.c2 - base.c1 + 1;
    if (height < 1 || width < 1) throw new CellError('#REF!');
    if (height * width > MAX_RANGE_CELLS) throw new CellError('#VALUE!');
    if (top < 1 || top + height - 1 > MAX_ROWS
        || left < 1 || left + width - 1 > MAX_COLS) {
      throw new CellError('#REF!');
    }
    return { idx: base.idx, r1: top, c1: left,
      r2: top + height - 1, c2: left + width - 1 };
  }
  indirectBounds(args, sheetIdx) {
    if (args.length < 1 || args.length > 2) throw new CellError('#VALUE!');
    const node3d = this.indirect3dNode(args, sheetIdx);
    if (node3d) return this.refBounds(node3d, sheetIdx);
    const text = valueToText(this.scalar(args[0], sheetIdx)).trim();
    const a1 = args.length === 2
      ? toBool(this.scalar(args[1], sheetIdx)) : true;
    const tableMatch = a1
      ? /^([\p{L}_][\p{L}\p{N}_.]*)\[(.*)\]$/su.exec(text)
      : null;
    if (tableMatch
        && this.tables.has(tableMatch[1].toLowerCase())) {
      return this.tableBounds(
        tableMatch[1], tableMatch[2], sheetIdx);
    }
    if (!text || ['[', ']', '://', '\\'].some((m) => text.includes(m))) {
      throw new CellError('#REF!');
    }
    let sheet = null;
    let rest = text;
    const quoted = /^'((?:[^']|'')+)'!(.+)$/s.exec(text);
    if (quoted) {
      sheet = quoted[1].replaceAll("''", "'");
      rest = quoted[2];
    } else if (text.includes('!')) {
      const at = text.indexOf('!');
      sheet = text.slice(0, at).trim();
      rest = text.slice(at + 1);
      if (!sheet || sheet.includes('/') || sheet.includes(':')) {
        throw new CellError('#REF!');
      }
    }
    if (a1 && validDefinedName(rest.trim()) !== null) {
      try {
        return this.refBounds(
          { k: 'name', sheet, name: rest.trim() }, sheetIdx);
      } catch (err) {
        if (err instanceof CellError
            && ['#NAME?', '#VALUE!'].includes(err.code)) {
          throw new CellError('#REF!');
        }
        throw err;
      }
    }
    const idx = this.sheetIndex(sheet, sheetIdx);
    rest = rest.replace(/:(?:'[^']+'|[\p{L}_][\p{L}\p{N}\p{M}_.]*)!/u, ':');
    let r1; let c1; let r2; let c2;
    if (a1) {
      const wholeCol = /^\$?([A-Za-z]{1,3}):\$?([A-Za-z]{1,3})$/
        .exec(rest);
      const wholeRow = /^\$?(\d{1,7}):\$?(\d{1,7})$/.exec(rest);
      if (wholeCol) { // INDIRECT("A:A") (P51B93-F)
        r1 = 1; r2 = MAX_ROWS;
        c1 = lettersToCol(wholeCol[1]);
        c2 = lettersToCol(wholeCol[2]);
      } else if (wholeRow) {
        c1 = 1; c2 = MAX_COLS;
        r1 = Number(wholeRow[1]); r2 = Number(wholeRow[2]);
      } else {
        const spill = /^\$?([A-Za-z]{1,3})\$?(\d{1,7})#(?::\$?([A-Za-z]{1,3})\$?(\d{1,7}))?$/
          .exec(rest);
        if (spill) {
          // P51B103-F: INDIRECT("A1#") / "A1#:A3".
          const bounds = this.spillBounds(
            { k: 'spill', sheet, ref: `${spill[1]}${spill[2]}` },
            sheetIdx);
          if (!spill[3]) return bounds;
          const rr = Number(spill[4]);
          const cc = lettersToCol(spill[3]);
          if (rr < 1 || rr > MAX_ROWS || cc < 1 || cc > MAX_COLS) {
            throw new CellError('#REF!');
          }
          return { idx: bounds.idx,
            r1: Math.min(bounds.r1, rr),
            c1: Math.min(bounds.c1, cc),
            r2: Math.max(bounds.r2, rr),
            c2: Math.max(bounds.c2, cc) };
        }
        const match = /^\$?([A-Za-z]{1,3})\$?(\d{1,7})(?::\$?([A-Za-z]{1,3})\$?(\d{1,7}))?$/
          .exec(rest);
        if (!match) throw new CellError('#REF!');
        r1 = Number(match[2]); c1 = lettersToCol(match[1]);
        r2 = match[4] ? Number(match[4]) : r1;
        c2 = match[3] ? lettersToCol(match[3]) : c1;
      }
    } else {
      const corner = (part) => {
        const found = /^R(\d+|\[(-?\d+)\])?C(\d+|\[(-?\d+)\])?$/i.exec(part);
        if (!found || (!this.current && (found[2] !== undefined
            || found[4] !== undefined || !found[1] || !found[3]))) {
          throw new CellError('#REF!');
        }
        const row = found[1] && found[2] === undefined
          ? Number(found[1]) : this.current.row + Number(found[2] || 0);
        const col = found[3] && found[4] === undefined
          ? Number(found[3]) : this.current.col + Number(found[4] || 0);
        return [row, col];
      };
      if (rest.endsWith('#')) {
        // P51B103-F: INDIRECT("R1C1#",FALSE).
        const [rr, cc] = corner(rest.slice(0, -1));
        return this.spillBounds(
          { k: 'spill', sheet, ref: makeRef(rr, cc) }, sheetIdx);
      }
      const parts = rest.split(':');
      if (parts.length > 2) throw new CellError('#REF!');
      [r1, c1] = corner(parts[0]);
      [r2, c2] = parts.length === 2 ? corner(parts[1]) : [r1, c1];
    }
    [r1, r2] = [Math.min(r1, r2), Math.max(r1, r2)];
    [c1, c2] = [Math.min(c1, c2), Math.max(c1, c2)];
    if (r1 < 1 || r2 > MAX_ROWS || c1 < 1 || c2 > MAX_COLS) {
      throw new CellError('#REF!');
    }
    if ((r2 - r1 + 1) * (c2 - c1 + 1) > MAX_RANGE_CELLS) {
      throw new CellError('#VALUE!');
    }
    return { idx, r1, c1, r2, c2 };
  }
  refValue(bounds) {
    const { idx, r1, c1, r2, c2 } = bounds;
    if (r1 === r2 && c1 === c2) {
      const value = this.cellValue(idx, makeRef(r1, c1));
      return value === null || value === undefined ? 0 : value;
    }
    const out = [];
    for (let r = r1; r <= r2; r += 1) {
      for (let c = c1; c <= c2; c += 1) out.push(this.cellValue(idx, makeRef(r, c)));
    }
    return makeArray(out, r2 - r1 + 1, c2 - c1 + 1);
  }
  referenceCall(name, args, sheetIdx) {
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    if (name === 'OFFSET') return this.refValue(this.offsetBounds(args, sheetIdx));
    if (name === 'INDIRECT') {
      const node3d = this.indirect3dNode(args, sheetIdx);
      if (node3d) return this.node(node3d, sheetIdx);
      return this.refValue(this.indirectBounds(args, sheetIdx));
    }
    if (name === 'ISREF') {
      if (args.length !== 1) throw new CellError('#VALUE!');
      // P51B99-F, mirroring Python: a multi-area union is
      // a reference, every area pointing at cells; a lazy
      // branch picking a union counts the same way.
      const isRef = (node, context) => {
        const areas = this.areaNodes(node, context);
        if (areas.length > 1) {
          return areas.every(
            ([part, partContext]) => isRef(part, partContext));
        }
        if (node.k === 'call' && ['IF', 'IFS', 'SWITCH',
          'CHOOSE'].includes(node.name)) {
          return isRef(this.refBranch(node, context), context);
        }
        this.refBounds(node, context);
        return true;
      };
      try { return isRef(args[0], sheetIdx); } catch (err) {
        if (err instanceof CellError) return false;
        throw err;
      }
    }
    if (name === 'ROWS' || name === 'COLUMNS') {
      if (args.length !== 1) throw new CellError('#VALUE!');
      // P51B99-F, mirroring Python: a multi-area union or
      // a plain scalar has no shape (#VALUE!, LibreOffice
      // Err:504); an array value keeps its shape.
      if (this.areaNodes(args[0], sheetIdx).length > 1) {
        throw new CellError('#VALUE!');
      }
      const bounds3d = this.resolveRange3d(args[0], sheetIdx);
      if (bounds3d) {
        // P51B105-F dimension times sheet count, as LO.
        const sheets = bounds3d.hi - bounds3d.lo + 1;
        return name === 'ROWS'
          ? (bounds3d.r2 - bounds3d.r1 + 1) * sheets
          : (bounds3d.c2 - bounds3d.c1 + 1) * sheets;
      }
      try {
        const b = this.refBounds(args[0], sheetIdx);
        return name === 'ROWS' ? b.r2 - b.r1 + 1 : b.c2 - b.c1 + 1;
      } catch (err) {
        if (!(err instanceof CellError) || err.code !== '#VALUE!') throw err;
      }
      const value = this.node(args[0], sheetIdx);
      if (!Array.isArray(value)) throw new CellError('#VALUE!');
      const grid = gridOf(value);
      return name === 'ROWS' ? grid.length
        : (grid.length ? grid[0].length : 0);
    }
    if (args.length < 2 || args.length > 5) throw new CellError('#VALUE!');
    const row = Math.trunc(num(0));
    const col = Math.trunc(num(1));
    if (row < 1 || row > MAX_ROWS || col < 1 || col > MAX_COLS) {
      throw new CellError('#REF!');
    }
    const absolute = args.length >= 3 ? Math.trunc(num(2)) : 1;
    const a1 = args.length >= 4 ? toBool(scalar(3)) : true;
    if (![1, 2, 3, 4].includes(absolute)) throw new CellError('#VALUE!');
    let text;
    if (a1) {
      text = `${[1, 3].includes(absolute) ? '$' : ''}${colToLetters(col)}`
        + `${[1, 2].includes(absolute) ? '$' : ''}${row}`;
    } else {
      text = `${[1, 2].includes(absolute) ? `R${row}` : `R[${row}]`}`
        + `${[1, 3].includes(absolute) ? `C${col}` : `C[${col}]`}`;
    }
    if (args.length === 5) {
      const sheet = valueToText(scalar(4));
      if (sheet) {
        const prefix = /^[A-Za-z_][A-Za-z0-9_.]*$/.test(sheet)
          ? sheet : `'${sheet.replaceAll("'", "''")}'`;
        text = `${prefix}!${text}`;
      }
    }
    return text;
  }
  datedCashflows(args, sheetIdx) {
    const values = this.flat(args.slice(0, 1), sheetIdx);
    const dates = this.flat(args.slice(1, 2), sheetIdx);
    if (values.length !== dates.length || !values.length) {
      throw new CellError('#VALUE!');
    }
    const numbers = values.map((value) => {
      const number = aggNumber(value);
      if (number === null) throw new CellError('#VALUE!');
      return number;
    });
    const days = dates.map((day) => asDate(day).getTime());
    const spans = days.map((day) => (day - days[0]) / 86400000 / 365);
    if (spans.some((span) => span < 0)) throw new CellError('#NUM!');
    return [numbers, spans];
  }
  solveRate(values, spans, guess) {
    const npv = (rate) => values.reduce(
      (sum, v, i) => sum + v / (1 + rate) ** spans[i], 0);
    let rate = guess > -1 ? guess : 0.1;
    for (let i = 0; i < 100; i += 1) {
      const value = npv(rate);
      if (Math.abs(value) < 1e-10) return rate;
      const slope = values.reduce((sum, v, j) => sum
        - spans[j] * v / (1 + rate) ** (spans[j] + 1), 0);
      if (slope === 0) break;
      rate -= value / slope;
      if (rate <= -1 || !Number.isFinite(rate)) break;
    }
    let low = -0.9999;
    let high = 100;
    let lowValue = npv(low);
    if (lowValue * npv(high) > 0) throw new CellError('#NUM!');
    for (let i = 0; i < 200; i += 1) {
      const middle = (low + high) / 2;
      const value = npv(middle);
      if (Math.abs(value) < 1e-12) return middle;
      if (lowValue * value <= 0) high = middle;
      else { low = middle; lowValue = value; }
    }
    return (low + high) / 2;
  }
  financialCall(name, args, sheetIdx) {
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    const opt = (i, dflt = 0) => (args.length > i ? num(i) : dflt);
    const annuity = (rate, nper, pmt, pv, fv, kind) => {
      if (rate === 0) return pv + pmt * nper + fv;
      const factor = (1 + rate) ** nper;
      return pv * factor + pmt * (1 + rate * kind) * (factor - 1) / rate + fv;
    };
    if (['PMT', 'PV', 'FV', 'NPER'].includes(name)) {
      if (args.length < 3 || args.length > 5) throw new CellError('#VALUE!');
      const rate = num(0);
      if (name === 'PMT') {
        const nper = num(1); const pv = num(2);
        const fv = opt(3); const kind = opt(4);
        if (nper === 0) throw new CellError('#DIV/0!');
        if (rate === 0) return guard(-(pv + fv) / nper);
        const factor = (1 + rate) ** nper;
        return guard(-(pv * factor + fv) * rate / (factor - 1)
          / (1 + rate * kind));
      }
      if (name === 'PV') {
        const nper = num(1); const pmt = num(2);
        const fv = opt(3); const kind = opt(4);
        if (rate === 0) return guard(-(fv + pmt * nper));
        const factor = (1 + rate) ** nper;
        return guard(-(fv + pmt * (1 + rate * kind)
          * (factor - 1) / rate) / factor);
      }
      if (name === 'FV') {
        const nper = num(1); const pmt = num(2);
        const pv = args.length > 3 ? num(3) : 0; const kind = opt(4);
        if (rate === 0) return guard(-(pv + pmt * nper));
        const factor = (1 + rate) ** nper;
        return guard(-(pv * factor
          + pmt * (1 + rate * kind) * (factor - 1) / rate));
      }
      const pmt = num(1); const pv = num(2);
      const fv = opt(3); const kind = opt(4);
      if (rate === 0) {
        if (pmt === 0) throw new CellError('#DIV/0!');
        return guard(-(pv + fv) / pmt);
      }
      const top = pmt * (1 + rate * kind) / rate - fv;
      const bottom = pv + pmt * (1 + rate * kind) / rate;
      if (bottom === 0 || top / bottom <= 0) throw new CellError('#NUM!');
      return guard(Math.log(top / bottom) / Math.log(1 + rate));
    }
    if (name === 'IPMT' || name === 'PPMT') {
      if (args.length < 4 || args.length > 6) throw new CellError('#VALUE!');
      const rate = num(0); const per = num(1);
      const nper = num(2); const pv = num(3);
      const fv = opt(4); const kind = opt(5);
      if (per < 1 || per > nper) throw new CellError('#NUM!');
      const pmt = this.financialCall('PMT',
        [args[0], args[2], args[3], ...args.slice(4)], sheetIdx);
      let interest = 0;
      // A type-1 first payment carries no interest
      // (P39-OFFICE fix, mirroring Python).
      if (rate !== 0 && !(kind === 1 && per === 1)) {
        const factor = (1 + rate) ** (per - 1);
        interest = -(pv * factor
          + pmt * (1 + rate * kind) * (factor - 1) / rate)
          * rate / (1 + rate * kind);
      }
      return guard(name === 'IPMT' ? interest : pmt - interest);
    }
    if (name === 'RATE') {
      if (args.length < 3 || args.length > 6) throw new CellError('#VALUE!');
      const nper = num(0); const pmt = num(1); const pv = num(2);
      const fv = opt(3); const kind = opt(4);
      let rate = opt(5, 0.1);
      for (let i = 0; i < 100; i += 1) {
        const value = annuity(rate, nper, pmt, pv, fv, kind);
        if (Math.abs(value) < 1e-10) return guard(rate);
        const step = 1e-7;
        const slope = (annuity(rate + step, nper, pmt, pv, fv, kind)
          - value) / step;
        if (slope === 0) break;
        rate -= value / slope;
        if (rate <= -1 || !Number.isFinite(rate)) break;
      }
      if (Math.abs(annuity(rate, nper, pmt, pv, fv, kind)) < 1e-6) {
        return guard(rate);
      }
      throw new CellError('#NUM!');
    }
    if (name === 'NPV') {
      if (args.length < 2) throw new CellError('#VALUE!');
      const rate = num(0);
      const values = this.flat(args.slice(1), sheetIdx)
        .map(aggNumber).filter((v) => v !== null);
      return guard(values.reduce(
        (sum, v, i) => sum + v / (1 + rate) ** (i + 1), 0));
    }
    if (name === 'IRR' || name === 'XIRR') {
      let values; let spans; let guess;
      if (name === 'IRR') {
        if (args.length < 1 || args.length > 2) throw new CellError('#VALUE!');
        values = this.flat(args.slice(0, 1), sheetIdx)
          .map(aggNumber).filter((v) => v !== null);
        spans = values.map((_, i) => i);
        guess = args.length === 2 ? num(1) : 0.1;
      } else {
        if (args.length < 2 || args.length > 3) throw new CellError('#VALUE!');
        [values, spans] = this.datedCashflows(args, sheetIdx);
        guess = args.length === 3 ? num(2) : 0.1;
      }
      if (!values.some((v) => v > 0) || !values.some((v) => v < 0)) {
        throw new CellError('#NUM!');
      }
      return guard(this.solveRate(values, spans, guess));
    }
    if (name === 'XNPV') {
      if (args.length !== 3) throw new CellError('#VALUE!');
      const [values, spans] = this.datedCashflows(args.slice(1), sheetIdx);
      const rate = num(0);
      return guard(values.reduce(
        (sum, v, i) => sum + v / (1 + rate) ** spans[i], 0));
    }
    if (name === 'EFFECT' || name === 'NOMINAL') {
      // EFFECT/NOMINAL (P38-OFFICE), mirroring Python:
      // periods truncate; negative rate or <1 period is
      // #NUM!; a zero EFFECT rate is honestly 0.
      if (args.length !== 2) throw new CellError('#VALUE!');
      const rate = num(0); const periods = Math.trunc(num(1));
      if (periods < 1 || rate < 0
        || (name === 'NOMINAL' && rate === 0)) {
        throw new CellError('#NUM!');
      }
      return guard(name === 'EFFECT'
        ? (1 + rate / periods) ** periods - 1
        : periods * ((1 + rate) ** (1 / periods) - 1));
    }
    if (name === 'MIRR') {
      // MIRR(values, finance, reinvest) (P38-OFFICE):
      // positives compound at reinvest, negatives
      // discount at finance, over n-1 periods.
      if (args.length !== 3) throw new CellError('#VALUE!');
      const finance = num(1); const reinvest = num(2);
      if (finance <= -1 || reinvest <= -1) {
        throw new CellError('#NUM!');
      }
      const values = this.flat(args.slice(0, 1), sheetIdx)
        .map(aggNumber).filter((v) => v !== null);
      if (!values.some((v) => v > 0)
        || !values.some((v) => v < 0)) {
        throw new CellError('#DIV/0!');
      }
      const last = values.length - 1;
      let future = 0; let present = 0;
      values.forEach((v, i) => {
        if (v > 0) future += v * (1 + reinvest) ** (last - i);
        if (v < 0) present += v / (1 + finance) ** i;
      });
      return guard((future / -present) ** (1 / last) - 1);
    }
    if (name === 'DOLLARDE' || name === 'DOLLARFR') {
      // Fractional-price conversion (P39-OFFICE),
      // mirroring Python: digits are
      // ceil(log10(fraction)); zero fraction #DIV/0!,
      // negative #NUM!.
      if (args.length !== 2) throw new CellError('#VALUE!');
      const value = num(0);
      if (num(1) < 0) throw new CellError('#NUM!');
      const fraction = Math.trunc(num(1));
      if (fraction === 0) throw new CellError('#DIV/0!');
      const digits = fraction > 1
        ? Math.ceil(Math.log10(fraction)) : 0;
      const whole = Math.floor(Math.abs(value));
      const part = Math.abs(value) - whole;
      const result = name === 'DOLLARDE'
        ? whole + part * 10 ** digits / fraction
        : whole + part * fraction / 10 ** digits;
      return guard(Math.sign(value) * result);
    }
    if (name === 'FVSCHEDULE') {
      if (args.length !== 2) throw new CellError('#VALUE!');
      let result = num(0);
      for (const rate of this.flat(args.slice(1), sheetIdx)
        .map(aggNumber).filter((v) => v !== null)) {
        result = guard(result * (1 + rate));
      }
      return result;
    }
    if (name === 'CUMIPMT' || name === 'CUMPRINC') {
      // Cumulative interest/principal (P39-OFFICE),
      // closed form mirroring Python; bad shapes
      // #NUM!.
      if (args.length !== 6) throw new CellError('#VALUE!');
      const rate = num(0);
      const nper = Math.trunc(num(1)); const pv = num(2);
      const start = Math.trunc(num(3));
      const end = Math.trunc(num(4));
      const kind = Math.trunc(num(5));
      if (rate <= 0 || nper <= 0 || start < 1
        || end < start || end > nper
        || ![0, 1].includes(kind)) {
        throw new CellError('#NUM!');
      }
      const q = 1 + rate;
      const pmt = -(pv * q ** nper) * rate
        / (q ** nper - 1) / (1 + rate * kind);
      const cTerm = pmt * (1 + rate * kind) / rate;
      const span = end - start + 1;
      const geometric = q ** (start - 1)
        * (q ** span - 1) / rate;
      let interest = -((pv + cTerm) * geometric
        - cTerm * span) * rate / (1 + rate * kind);
      if (kind === 1 && start === 1) {
        interest += pv * rate / (1 + rate);
      }
      return guard(name === 'CUMIPMT'
        ? interest : span * pmt - interest);
    }
    if (name === 'ISPMT') {
      if (args.length !== 4) throw new CellError('#VALUE!');
      const nper = num(2);
      if (nper === 0) throw new CellError('#DIV/0!');
      return guard(num(3) * num(0) * (num(1) / nper - 1));
    }
    if (name === 'PDURATION' || name === 'RRI') {
      if (args.length !== 3) throw new CellError('#VALUE!');
      if (name === 'PDURATION') {
        const rate = num(0); const pv = num(1);
        const fv = num(2);
        if (rate <= 0 || pv <= 0 || fv <= 0) {
          throw new CellError('#NUM!');
        }
        return guard((Math.log(fv) - Math.log(pv))
          / Math.log(1 + rate));
      }
      const nper = num(0); const pv = num(1);
      const fv = num(2);
      if (nper <= 0 || pv <= 0 || fv < 0) {
        throw new CellError('#NUM!');
      }
      return guard((fv / pv) ** (1 / nper) - 1);
    }
    if (name === 'DB') {
      // Fixed-declining-balance (P39-OFFICE), mirroring
      // Python: rate rounds to three decimals, first
      // period prorates by month, short first year
      // leaves a life+1th period.
      if (args.length < 4 || args.length > 5) {
        throw new CellError('#VALUE!');
      }
      const cost = num(0); const salvage = num(1);
      const life = Math.trunc(num(2));
      const per = Math.trunc(num(3));
      const month = args.length === 5
        ? Math.trunc(num(4)) : 12;
      if (cost < 0 || salvage < 0 || life <= 0 || per < 1
        || month < 1 || month > 12
        || per > life + (month < 12 ? 1 : 0)) {
        throw new CellError('#NUM!');
      }
      if (cost === 0) return 0;
      const rate = roundHalfAway(
        1 - (salvage / cost) ** (1 / life), 3);
      let accumulated = 0; let result = 0;
      for (let period = 1; period <= per; period += 1) {
        if (period === 1) {
          result = cost * rate * month / 12;
        } else if (period === life + 1) {
          result = (cost - accumulated) * rate
            * (12 - month) / 12;
        } else {
          result = (cost - accumulated) * rate;
        }
        accumulated += result;
      }
      return guard(result);
    }
    if (name === 'VDB') {
      // Variable declining balance (P39-OFFICE),
      // mirroring Python.
      if (args.length < 5 || args.length > 7) {
        throw new CellError('#VALUE!');
      }
      const cost = num(0); const salvage = num(1);
      const life = num(2); const start = num(3);
      const end = num(4); const factor = opt(5, 2);
      const noSwitch = args.length === 7 && toBool(scalar(6));
      if (cost < 0 || salvage < 0 || life <= 0 || start < 0
        || end < start || end > life || factor <= 0
        || end - start > 1000000) {
        throw new CellError('#NUM!');
      }
      let book = cost; let total = 0;
      for (let period = 0; period < end; period += 1) {
        const declining = book * factor / life;
        const straight = (book - salvage) / (life - period);
        let depreciation = noSwitch || declining >= straight
          ? declining : straight;
        depreciation = Math.max(
          Math.min(depreciation, book - salvage), 0);
        const overlap = Math.min(end, period + 1)
          - Math.max(start, period);
        if (overlap > 0) total += depreciation * overlap;
        book -= depreciation;
      }
      return guard(total);
    }
    if (['DISC', 'INTRATE', 'RECEIVED', 'TBILLEQ',
      'TBILLPRICE', 'TBILLYIELD'].includes(name)) {
      // Discount securities (P39-OFFICE), mirroring
      // Python: basis 1 counts actual days over the
      // settlement year's length; TBILL* count actual
      // days (Excel), not LibreOffice's DAYS360+1.
      const settle = asDate(scalar(0));
      const maturity = asDate(scalar(1));
      const dayMs = (d) => Date.UTC(d.getUTCFullYear(),
        d.getUTCMonth(), d.getUTCDate());
      const days = Math.round(
        (dayMs(maturity) - dayMs(settle)) / 86400000);
      if (name.startsWith('TBILL')) {
        if (args.length !== 3) throw new CellError('#VALUE!');
        if (days <= 0
          || dayMs(maturity) > dayMs(addMonths(settle, 12))) {
          throw new CellError('#NUM!');
        }
        if (name === 'TBILLYIELD') {
          const price = num(2);
          if (price <= 0) throw new CellError('#NUM!');
          return guard((100 - price) / price * 360 / days);
        }
        const discount = num(2);
        if (discount <= 0) throw new CellError('#NUM!');
        if (name === 'TBILLPRICE') {
          return guard(100 * (1 - discount * days / 360));
        }
        const denominator = 360 - discount * days;
        if (denominator <= 0) throw new CellError('#NUM!');
        return guard(365 * discount / denominator);
      }
      if (args.length < 4 || args.length > 5) {
        throw new CellError('#VALUE!');
      }
      const basis = args.length === 5
        ? Math.trunc(num(4)) : 0;
      if (![0, 1, 2, 3, 4].includes(basis) || days <= 0) {
        throw new CellError('#NUM!');
      }
      let fraction;
      if (basis === 1) {
        const year = settle.getUTCFullYear();
        const leap = year % 4 === 0
          && (year % 100 !== 0 || year % 400 === 0);
        fraction = days / (leap ? 366 : 365);
      } else {
        fraction = yearfrac(settle, maturity, basis);
      }
      if (fraction <= 0) throw new CellError('#NUM!');
      if (name === 'DISC') {
        const price = num(2); const redemption = num(3);
        if (price <= 0 || redemption <= 0) {
          throw new CellError('#NUM!');
        }
        return guard((redemption - price)
          / redemption / fraction);
      }
      if (name === 'INTRATE') {
        const invested = num(2); const redemption = num(3);
        if (invested <= 0 || redemption <= 0) {
          throw new CellError('#NUM!');
        }
        return guard((redemption - invested)
          / invested / fraction);
      }
      const invested = num(2); const discount = num(3);
      if (invested <= 0 || discount <= 0
        || discount * fraction >= 1) {
        throw new CellError('#NUM!');
      }
      return guard(invested / (1 - discount * fraction));
    }
    const cost = num(0); const salvage = num(1); const life = num(2);
    if (life === 0) throw new CellError('#DIV/0!');
    if (name === 'SLN') {
      if (args.length !== 3) throw new CellError('#VALUE!');
      return guard((cost - salvage) / life);
    }
    if (args.length < 4 || args.length > 5) throw new CellError('#VALUE!');
    const per = num(3);
    if (per < 1 || per > life) throw new CellError('#NUM!');
    if (name === 'SYD') {
      return guard((cost - salvage) * (life - per + 1)
        / (life * (life + 1) / 2));
    }
    const rate = opt(4, 2) / life;
    if (rate >= 1) throw new CellError('#NUM!');
    const book = cost * (1 - rate) ** (per - 1);
    return guard(Math.max(Math.min(book * rate, book - salvage), 0));
  }
  arrayCall(name, args, sheetIdx) {
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    if (name === 'SEQUENCE') {
      if (args.length < 1 || args.length > 4) throw new CellError('#VALUE!');
      const rows = Math.trunc(num(0));
      const cols = args.length >= 2 ? Math.trunc(num(1)) : 1;
      const start = args.length >= 3 ? num(2) : 1;
      const step = args.length === 4 ? num(3) : 1;
      if (rows < 1 || cols < 1 || rows * cols > MAX_RANGE_CELLS) {
        throw new CellError('#VALUE!');
      }
      return makeArray(Array.from({ length: rows * cols },
        (_, i) => guard(start + i * step)), rows, cols);
    }
    if (name === 'HSTACK' || name === 'VSTACK') {
      if (!args.length) throw new CellError('#VALUE!');
      const grids = args.map((arg) => this.grid(arg, sheetIdx));
      if (name === 'HSTACK') {
        const rows = Math.max(...grids.map((g) => g.length));
        return arrayFromGrid(Array.from({ length: rows }, (_, r) => grids
          .flatMap((g) => (r < g.length ? g[r]
            : Array(g[0].length).fill(null)))));
      }
      const cols = Math.max(...grids.map((g) => g[0].length));
      return arrayFromGrid(grids.flatMap((g) => g.map(
        (row) => [...row, ...Array(cols - row.length).fill(null)])));
    }
    if (!args.length) throw new CellError('#VALUE!');
    const grid = this.grid(args[0], sheetIdx);
    const rows = grid.length;
    const cols = rows ? grid[0].length : 0;
    if (name === 'TRANSPOSE') {
      if (args.length !== 1) throw new CellError('#VALUE!');
      return arrayFromGrid(Array.from({ length: cols }, (_, c) => grid
        .map((row) => row[c])));
    }
    if (name === 'TOCOL' || name === 'TOROW') {
      if (args.length > 3) throw new CellError('#VALUE!');
      const ignore = args.length >= 2 ? Math.trunc(num(1)) : 0;
      const byCol = args.length === 3 ? toBool(scalar(2)) : false;
      if (![0, 1, 2, 3].includes(ignore)) throw new CellError('#VALUE!');
      let flat = byCol
        ? Array.from({ length: cols }, (_, c) => grid.map((r) => r[c])).flat()
        : grid.flat();
      if (ignore === 1 || ignore === 3) {
        flat = flat.filter((v) => v !== null && v !== undefined && v !== '');
      }
      if (!flat.length) throw new CellError('#CALC!');
      return name === 'TOCOL' ? makeArray(flat, flat.length, 1)
        : makeArray(flat, 1, flat.length);
    }
    if (name === 'TAKE' || name === 'DROP') {
      if (args.length < 2 || args.length > 3) throw new CellError('#VALUE!');
      const sliceLines = (lines, count) => {
        if (count === 0) throw new CellError('#CALC!');
        if (name === 'TAKE') {
          return count > 0 ? lines.slice(0, count) : lines.slice(count);
        }
        const kept = count > 0 ? lines.slice(count) : lines.slice(0, count);
        if (!kept.length) throw new CellError('#CALC!');
        return kept;
      };
      let keptRows = sliceLines(grid, Math.trunc(num(1)));
      if (args.length === 3) {
        const picks = sliceLines(
          Array.from({ length: cols }, (_, c) => c), Math.trunc(num(2)));
        keptRows = keptRows.map((row) => picks.map((c) => row[c]));
      }
      return arrayFromGrid(keptRows);
    }
    if (name === 'SORT') {
      if (args.length > 4) throw new CellError('#VALUE!');
      const index = args.length >= 2 ? Math.trunc(num(1)) : 1;
      const order = args.length >= 3 ? Math.trunc(num(2)) : 1;
      const byCol = args.length === 4 ? toBool(scalar(3)) : false;
      if (![1, -1].includes(order)) throw new CellError('#VALUE!');
      const lines = byCol
        ? Array.from({ length: cols }, (_, c) => grid.map((r) => r[c]))
        : grid.map((row) => [...row]);
      if (index < 1 || index > (byCol ? rows : cols)) {
        throw new CellError('#VALUE!');
      }
      const filled = lines.filter((l) => sortKey(l[index - 1])[0] !== 3);
      const blanks = lines.filter((l) => sortKey(l[index - 1])[0] === 3);
      filled.sort((a, b) => compareSortKeys(
        sortKey(a[index - 1]), sortKey(b[index - 1]))
        * (order === -1 ? -1 : 1));
      let keyed = [...filled, ...blanks];
      if (byCol) {
        keyed = Array.from({ length: rows }, (_, r) => keyed
          .map((line) => line[r]));
      }
      return arrayFromGrid(keyed);
    }
    if (name === 'SORTBY') {
      if (args.length < 2) throw new CellError('#VALUE!');
      const keys = [];
      let i = 1;
      while (i < args.length) {
        const keyGrid = this.grid(args[i], sheetIdx);
        if (keyGrid.length !== rows || keyGrid[0].length !== 1) {
          throw new CellError('#VALUE!');
        }
        let order = 1;
        if (i + 1 < args.length
            && ['num', 'unary', 'str', 'bool'].includes(args[i + 1].k)) {
          order = Math.trunc(num(i + 1)); i += 1;
        }
        if (![1, -1].includes(order)) throw new CellError('#VALUE!');
        keys.push([keyGrid.map((row) => row[0]), order]);
        i += 1;
      }
      let orderRows = Array.from({ length: rows }, (_, r) => r);
      for (const [values, direction] of [...keys].reverse()) {
        const filled = orderRows.filter((r) => sortKey(values[r])[0] !== 3);
        const blanks = orderRows.filter((r) => sortKey(values[r])[0] === 3);
        filled.sort((a, b) => compareSortKeys(sortKey(values[a]),
          sortKey(values[b])) * (direction === -1 ? -1 : 1));
        orderRows = [...filled, ...blanks];
      }
      return arrayFromGrid(orderRows.map((r) => grid[r]));
    }
    if (name === 'UNIQUE') {
      if (args.length > 3) throw new CellError('#VALUE!');
      const byCol = args.length >= 2 ? toBool(scalar(1)) : false;
      const once = args.length === 3 ? toBool(scalar(2)) : false;
      const lines = byCol
        ? Array.from({ length: cols }, (_, c) => grid.map((r) => r[c]))
        : grid;
      const lineKey = (line) => JSON.stringify(line.map(sortKey));
      const counts = new Map();
      for (const line of lines) {
        counts.set(lineKey(line), (counts.get(lineKey(line)) || 0) + 1);
      }
      const seen = new Set();
      let kept = [];
      for (const line of lines) {
        const key = lineKey(line);
        if (seen.has(key)) continue;
        seen.add(key);
        if (once && counts.get(key) !== 1) continue;
        kept.push(line);
      }
      if (!kept.length) throw new CellError('#CALC!');
      if (byCol) {
        kept = Array.from({ length: rows }, (_, r) => kept
          .map((line) => line[r]));
      }
      return arrayFromGrid(kept);
    }
    if (args.length < 2 || args.length > 3) throw new CellError('#VALUE!');
    const include = this.grid(args[1], sheetIdx);
    let kept;
    if (include.length === rows && include[0].length === 1) {
      kept = grid.filter((_, r) => include[r][0] !== null
        && include[r][0] !== undefined && toBool(include[r][0]));
    } else if (include.length === 1 && include[0].length === cols) {
      const picks = [];
      include[0].forEach((value, c) => {
        if (value !== null && value !== undefined && toBool(value)) picks.push(c);
      });
      kept = picks.length ? grid.map((row) => picks.map((c) => row[c])) : [];
    } else throw new CellError('#VALUE!');
    if (!kept.length) {
      if (args.length === 3) return this.node(args[2], sheetIdx);
      throw new CellError('#CALC!');
    }
    return arrayFromGrid(kept);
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
        ? this.gridSized(args[2], sheetIdx, rows, cols, true)
        : this.grid(args[0], sheetIdx, true);
      flat = grid.flat();
    } else {
      const lead = name === 'COUNTIFS' ? 0 : 1;
      const rest = args.slice(lead);
      if (!rest.length || rest.length % 2) throw new CellError('#VALUE!');
      const pairs = [];
      for (let i = 0; i < rest.length; i += 2) pairs.push([rest[i], rest[i + 1]]);
      ({ rows, cols, mask } = this.criteriaMask(pairs, sheetIdx));
      if (name === 'COUNTIFS') return mask.filter(Boolean).length;
      const grid = this.grid(args[0], sheetIdx, true);
      if (grid.length !== rows || (grid.length ? grid[0].length : 0) !== cols) {
        throw new CellError('#VALUE!');
      }
      flat = grid.flat();
    }
    const nums = [];
    flat.forEach((v, i) => {
      if (!mask[i]) return;
      // P51B88-F: matched value error propagates,
      // unmatched is ignored.
      if (v instanceof CellError) throw v;
      const n = aggNumber(v);
      if (n !== null) nums.push(n);
    });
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
      const grid = this.grid(args[1], sheetIdx, true);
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
      if (value instanceof CellError) throw value;
      return value === null || value === undefined ? 0 : value;
    }
    if (name === 'INDEX') {
      // P51B98-F multi-area INDEX, mirroring Python:
      // area picks the union part, 0/omitted row or
      // column reads the whole column/row, both 0 the
      // whole area, negative is #VALUE!.
      const [areaNode, context, row0, col0] = this.indexArea(
        args, sheetIdx);
      const grid = this.grid(areaNode, context, true);
      const rows = grid.length; const cols = grid[0].length;
      let row = row0;
      let col = col0;
      if (col === null) {
        if (rows === 1 && cols > 1) { col = row; row = 1; }
        else if (cols === 1) col = 1;
        else col = 0;
      }
      if (row < 0 || col < 0) throw new CellError('#VALUE!');
      if (row > rows || col > cols) {
        throw new CellError('#REF!');
      }
      if (row === 0 && col === 0) {
        return makeArray(grid.flat(), rows, cols);
      }
      if (row === 0) return makeArray(grid.map((r) => r[col - 1]), rows, 1);
      if (col === 0) return makeArray(grid[row - 1], 1, cols);
      const value = grid[row - 1][col - 1];
      if (value instanceof CellError) throw value;
      return value === null || value === undefined ? 0 : value;
    }
    if (name === 'MATCH') {
      if (args.length < 2 || args.length > 3) throw new CellError('#VALUE!');
      const grid = this.grid(args[1], sheetIdx, true);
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
    const lookGrid = this.grid(args[1], sheetIdx, true);
    const returnGrid = this.grid(args[2], sheetIdx, true);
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
        if (value === null || value === undefined || value === ''
            || value instanceof CellError) continue;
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
      if (row.length === 1 && row[0] instanceof CellError) throw row[0];
      return row.length === 1 ? row[0] : makeArray(row, 1, row.length);
    }
    if (pos >= returnGrid[0].length) throw new CellError('#VALUE!');
    const column = returnGrid.map((r) => r[pos]);
    if (column.length === 1 && column[0] instanceof CellError) {
      throw column[0];
    }
    return column.length === 1 ? column[0]
      : makeArray(column, column.length, 1);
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
      let values;
      if (this.refArg(args[0], sheetIdx)) {
        // P51B87-F: an error cell is not blank and does
        // not propagate; a "" formula cell still counts.
        this.tolerant += 1;
        try {
          values = this.flat(args, sheetIdx);
        } catch (err) {
          if (!(err instanceof CellError)) throw err;
          return 0;
        } finally {
          this.tolerant -= 1;
        }
      } else {
        values = this.flat(args, sheetIdx);
      }
      return values
        .filter((v) => v === null || v === undefined || v === '').length;
    }
    if (name === 'LARGE' || name === 'SMALL') {
      if (args.length !== 2) throw new CellError('#VALUE!');
      const nums = this.aggNumbers(args.slice(0, 1), sheetIdx)
        .sort((a, b) => a - b);
      const k = Math.trunc(toNumber(this.scalar(args[1], sheetIdx)));
      if (k < 1 || k > nums.length) throw new CellError('#NUM!');
      return name === 'LARGE' ? nums[nums.length - k] : nums[k - 1];
    }
    const nums = this.aggNumbers(args, sheetIdx)
      .sort((a, b) => a - b);
    if (!nums.length) throw new CellError('#NUM!');
    const middle = Math.floor(nums.length / 2);
    return nums.length % 2 ? nums[middle]
      : guard((nums[middle - 1] + nums[middle]) / 2);
  }
  textCall(name, args, sheetIdx) {
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    if (name === 'TEXT') {
      if (args.length !== 2) throw new CellError('#VALUE!');
      return textFormat(scalar(0), valueToText(scalar(1)));
    }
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
    const indian = indianNumber(text);
    if (indian !== null) return indian;
    throw new CellError('#VALUE!');
  }
  dateCall(name, args, sheetIdx) {
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    if (name === 'DATEVALUE') {
      if (args.length !== 1) throw new CellError('#VALUE!');
      const raw = valueToText(scalar(0)).trim();
      const indian = indianDate(raw);
      if (indian) return indian;
      const text = raw.replaceAll('/', '-');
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
  // P36-OFFICE everyday family, mirroring
  // backend/spreadsheet.py _everyday_call exactly: rounding
  // variants, PRODUCT/SUMSQ, spread statistics, trig/log,
  // GCD/LCM/FACT/COMBIN/PERMUT, XOR + IS/TYPE/N/T,
  // CHAR/CODE/CLEAN, clock parts and workday dates,
  // XMATCH/LOOKUP, TEXTBEFORE/TEXTAFTER, CHOOSE/WRAP.
  // P40-OFFICE, mirroring backend/spreadsheet.py
  // _p40_call exactly: regression (SLOPE…LOGEST, COVAR
  // family, STANDARDIZE, FISHER pair), hyperbolic /
  // reciprocal trig, the math tail and ROMAN/ARABIC,
  // BASE/DECIMAL, BIT*, UNICHAR/UNICODE.
  p40Call(name, args, sheetIdx) {
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    const boolArg = (i, fallback) => {
      if (i >= args.length || args[i].k === 'missing') {
        return fallback;
      }
      const value = scalar(i);
      return typeof value === 'boolean'
        ? value : toNumber(value) !== 0;
    };
    const paired = (yArg, xArg) => {
      const yg = this.grid(yArg, sheetIdx);
      const xg = this.grid(xArg, sheetIdx);
      if (yg.length !== xg.length
        || yg.some((row, i) => row.length !== xg[i].length)) {
        throw new CellError('#N/A');
      }
      const ys = []; const xs = [];
      yg.forEach((row, r) => row.forEach((yVal, c) => {
        const yNum = aggNumber(yVal);
        const xNum = aggNumber(xg[r][c]);
        if (yNum !== null && xNum !== null) {
          ys.push(yNum); xs.push(xNum);
        }
      }));
      return [ys, xs];
    };
    const pairStats = (ys, xs) => {
      const count = ys.length;
      const meanY = count
        ? ys.reduce((a, b) => a + b, 0) / count : 0;
      const meanX = count
        ? xs.reduce((a, b) => a + b, 0) / count : 0;
      let sxx = 0; let syy = 0; let sxy = 0;
      ys.forEach((y, i) => {
        sxx += (xs[i] - meanX) ** 2;
        syy += (y - meanY) ** 2;
        sxy += (y - meanY) * (xs[i] - meanX);
      });
      return { count, meanY, meanX, sxx, syy, sxy };
    };
    const fit = (ys, xcols, constant) => {
      // Least squares by modified Gram-Schmidt; a
      // collinear column drops with coefficient and
      // standard error 0, as Excel's LINEST does.
      const count = ys.length;
      const cols = xcols.map((col) => [...col]);
      if (constant) cols.push(new Array(count).fill(1));
      const basis = []; const rCols = []; const kept = [];
      cols.forEach((col, index) => {
        let vec = [...col];
        const coeffs = [];
        for (const unit of basis) {
          const coeff = vec.reduce(
            (sum, v, i) => sum + v * unit[i], 0);
          coeffs.push(coeff);
          vec = vec.map((v, i) => v - coeff * unit[i]);
        }
        const norm = Math.sqrt(
          vec.reduce((sum, v) => sum + v * v, 0));
        const orig = Math.sqrt(
          col.reduce((sum, v) => sum + v * v, 0));
        if (norm === 0 || norm <= 1e-10 * orig) return;
        basis.push(vec.map((v) => v / norm));
        rCols.push([...coeffs, norm]);
        kept.push(index);
      });
      const size = kept.length;
      const qty = basis.map((unit) => unit.reduce(
        (sum, v, i) => sum + v * ys[i], 0));
      const betaKept = new Array(size).fill(0);
      for (let i = size - 1; i >= 0; i -= 1) {
        let rest = qty[i];
        for (let j = i + 1; j < size; j += 1) {
          rest -= rCols[j][i] * betaKept[j];
        }
        betaKept[i] = rest / rCols[i][i];
      }
      const beta = new Array(cols.length).fill(0);
      kept.forEach((index, pos) => {
        beta[index] = betaKept[pos];
      });
      const fitted = ys.map((_, i) => cols.reduce(
        (sum, col, j) => sum + beta[j] * col[i], 0));
      const ssResid = ys.reduce(
        (sum, y, i) => sum + (y - fitted[i]) ** 2, 0);
      const df = count - size;
      const seY = df > 0 ? Math.sqrt(ssResid / df) : 0;
      const se = new Array(cols.length).fill(0);
      if (df > 0 && size) {
        const rInv = Array.from({ length: size },
          () => new Array(size).fill(0));
        for (let colI = 0; colI < size; colI += 1) {
          for (let i = colI; i >= 0; i -= 1) {
            let rest = i === colI ? 1 : 0;
            for (let j = i + 1; j <= colI; j += 1) {
              rest -= rCols[j][i] * rInv[j][colI];
            }
            rInv[i][colI] = rest / rCols[i][i];
          }
        }
        kept.forEach((index, pos) => {
          let variance = 0;
          for (let j = pos; j < size; j += 1) {
            variance += rInv[pos][j] ** 2;
          }
          se[index] = seY * Math.sqrt(variance);
        });
      }
      let ssTotal; let ssReg; let numDf;
      if (constant) {
        const meanY = count
          ? ys.reduce((a, b) => a + b, 0) / count : 0;
        ssTotal = ys.reduce(
          (sum, v) => sum + (v - meanY) ** 2, 0);
        ssReg = fitted.reduce(
          (sum, v) => sum + (v - meanY) ** 2, 0);
        numDf = size - 1;
      } else {
        ssTotal = ys.reduce((sum, v) => sum + v * v, 0);
        ssReg = fitted.reduce((sum, v) => sum + v * v, 0);
        numDf = size;
      }
      const r2 = ssTotal === 0
        ? (ssResid === 0 ? 1 : 0) : 1 - ssResid / ssTotal;
      let fStat;
      if (df <= 0 || numDf <= 0) fStat = '#N/A';
      else if (ssResid === 0) fStat = '#DIV/0!';
      else fStat = (ssReg / numDf) / (ssResid / df);
      return { beta, se, r2, seY, f: fStat, df,
        ssReg, ssResid };
    };
    const regressionData = (yArg, xArg) => {
      const yg = this.grid(yArg, sheetIdx);
      const yIsRow = yg.length === 1 && yg[0].length > 1;
      let yVals;
      if (yIsRow) yVals = [...yg[0]];
      else if (yg.every((row) => row.length === 1)) {
        yVals = yg.map((row) => row[0]);
      } else throw new CellError('#VALUE!');
      const count = yVals.length;
      let xRows;
      if (xArg === null) {
        xRows = yVals.map((_, i) => [i + 1]);
      } else {
        const xg = this.grid(xArg, sheetIdx);
        if (yIsRow) {
          if (xg.some((row) => row.length !== count)) {
            throw new CellError('#N/A');
          }
          xRows = yVals.map((_, i) => xg.map((row) => row[i]));
        } else if (xg.length === count) {
          xRows = xg.map((row) => [...row]);
        } else if (count === 1 && xg.length === 1) {
          xRows = [[...xg[0]]];
        } else throw new CellError('#N/A');
      }
      const ys = []; const keptRows = [];
      yVals.forEach((yVal, i) => {
        const yNum = aggNumber(yVal);
        const xNums = xRows[i].map(aggNumber);
        if (yNum === null || xNums.includes(null)) return;
        ys.push(yNum); keptRows.push(xNums);
      });
      const width = xRows.length ? xRows[0].length : 1;
      const xcols = Array.from({ length: width },
        (_, j) => keptRows.map((row) => row[j]));
      return [ys, xcols, yIsRow];
    };
    if (['SLOPE', 'INTERCEPT', 'CORREL', 'RSQ', 'STEYX',
      'COVAR', 'COVARIANCE.P', 'COVARIANCE.S']
      .includes(name)) {
      arity(2);
      const [ys, xs] = paired(args[0], args[1]);
      const { count, meanY, meanX, sxx, syy, sxy }
        = pairStats(ys, xs);
      if (name === 'COVAR' || name === 'COVARIANCE.P') {
        if (!count) throw new CellError('#DIV/0!');
        return guard(sxy / count);
      }
      if (name === 'COVARIANCE.S') {
        if (count < 2) throw new CellError('#DIV/0!');
        return guard(sxy / (count - 1));
      }
      if (!count || sxx === 0) throw new CellError('#DIV/0!');
      if (name === 'SLOPE') return guard(sxy / sxx);
      if (name === 'INTERCEPT') {
        return guard(meanY - (sxy / sxx) * meanX);
      }
      if (name === 'STEYX') {
        if (count <= 2) throw new CellError('#DIV/0!');
        return guard(Math.sqrt(
          Math.max(syy - (sxy * sxy) / sxx, 0)
          / (count - 2)));
      }
      if (syy === 0) throw new CellError('#DIV/0!');
      const correl = sxy / Math.sqrt(sxx * syy);
      return guard(name === 'CORREL' ? correl : correl ** 2);
    }
    if (name === 'FORECAST' || name === 'FORECAST.LINEAR') {
      arity(3);
      const value = num(0);
      const [ys, xs] = paired(args[1], args[2]);
      const { count, meanY, meanX, sxx, sxy }
        = pairStats(ys, xs);
      if (!count || sxx === 0) throw new CellError('#DIV/0!');
      return guard(meanY + (sxy / sxx) * (value - meanX));
    }
    if (name === 'STANDARDIZE') {
      arity(3);
      if (num(2) <= 0) throw new CellError('#NUM!');
      return guard((num(0) - num(1)) / num(2));
    }
    if (name === 'FISHER' || name === 'FISHERINV') {
      arity(1);
      const value = num(0);
      if (name === 'FISHER') {
        if (!(value > -1 && value < 1)) {
          throw new CellError('#NUM!');
        }
        return guard(Math.atanh(value));
      }
      return guard(Math.tanh(value));
    }
    if (['TREND', 'GROWTH', 'LINEST', 'LOGEST']
      .includes(name)) {
      arity(1, 4);
      const constant = boolArg(
        name === 'LINEST' || name === 'LOGEST' ? 2 : 3,
        true);
      const xArg = args.length >= 2
        && args[1].k !== 'missing' ? args[1] : null;
      const [ys, xcols, yIsRow] = regressionData(
        args[0], xArg);
      if (!ys.length) throw new CellError('#VALUE!');
      const logForm = name === 'GROWTH' || name === 'LOGEST';
      if (logForm && ys.some((v) => v <= 0)) {
        throw new CellError('#NUM!');
      }
      const result = fit(
        logForm ? ys.map((v) => Math.log(v)) : ys,
        xcols, constant);
      const { beta, se } = result;
      const width = xcols.length;
      const intercept = constant ? beta[width] : 0;
      if (name === 'LINEST' || name === 'LOGEST') {
        let coeffs = beta.slice(0, width).reverse();
        const errors = se.slice(0, width).reverse();
        let head;
        if (logForm) {
          coeffs = coeffs.map((v) => Math.exp(v));
          head = constant ? Math.exp(intercept) : 1;
        } else head = intercept;
        const grid = [[...coeffs.map(guard), guard(head)]];
        if (boolArg(3, false)) {
          const pad = new Array(width - 1).fill('#N/A');
          grid.push([...errors.map(guard),
            constant ? guard(se[width]) : '#N/A']);
          grid.push([guard(result.r2), guard(result.seY),
            ...pad]);
          grid.push([typeof result.f === 'string'
            ? result.f : guard(result.f), result.df, ...pad]);
          grid.push([guard(result.ssReg),
            guard(result.ssResid), ...pad]);
        }
        return arrayFromGrid(grid);
      }
      const predict = (row) => {
        const total = intercept + row.reduce(
          (sum, v, j) => sum + beta[j] * v, 0);
        return guard(logForm ? Math.exp(total) : total);
      };
      return this.p40Trend(
        args, sheetIdx, xcols, yIsRow, predict, width);
    }
    return this.p40Scalar(name, args, sheetIdx);
  }
  p40Trend(args, sheetIdx, xcols, yIsRow, predict, width) {
    // TREND/GROWTH predictions (P40-OFFICE), mirroring
    // Python _p40_trend.
    if (args.length < 3 || args[2].k === 'missing') {
      const rows = xcols[0].map((_, i) => xcols.map(
        (col) => col[i]));
      const values = rows.map(predict);
      return arrayFromGrid(
        yIsRow ? [values] : values.map((v) => [v]));
    }
    const grid = this.grid(args[2], sheetIdx);
    if (width === 1) {
      return arrayFromGrid(grid.map((row) => row.map((v) => {
        const n = aggNumber(v);
        return n === null ? '#VALUE!' : predict([n]);
      })));
    }
    if (yIsRow) {
      if (grid.length !== width
        || grid.some((row) => row.length !== grid[0].length)) {
        throw new CellError('#N/A');
      }
      const rows = grid[0].map((_, i) => grid.map(
        (row) => row[i]));
      return arrayFromGrid([rows.map((row) => {
        const nums = row.map(aggNumber);
        return nums.includes(null) ? '#VALUE!' : predict(nums);
      })]);
    }
    if (grid.some((row) => row.length !== width)) {
      throw new CellError('#N/A');
    }
    return arrayFromGrid(grid.map((row) => {
      const nums = row.map(aggNumber);
      return [nums.includes(null) ? '#VALUE!' : predict(nums)];
    }));
  }
  p40Scalar(name, args, sheetIdx) {
    // P40-OFFICE scalar tail, mirroring Python
    // _p40_scalar exactly.
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    if (['SINH', 'COSH', 'TANH', 'ASINH', 'ACOSH', 'ATANH',
      'SEC', 'CSC', 'COT', 'SECH', 'CSCH', 'COTH', 'ACOT',
      'ACOTH', 'SQRTPI'].includes(name)) {
      arity(1);
      const value = num(0);
      if (name === 'SQRTPI') {
        if (value < 0) throw new CellError('#NUM!');
        return guard(Math.sqrt(value * Math.PI));
      }
      if (name === 'ACOSH' && value < 1) {
        throw new CellError('#NUM!');
      }
      if (name === 'ATANH' && !(value > -1 && value < 1)) {
        throw new CellError('#NUM!');
      }
      if (name === 'ACOTH' && value >= -1 && value <= 1) {
        throw new CellError('#NUM!');
      }
      if ((name === 'CSC' || name === 'COT')
        && Math.sin(value) === 0) {
        throw new CellError('#DIV/0!');
      }
      if (name === 'SEC' && Math.cos(value) === 0) {
        throw new CellError('#DIV/0!');
      }
      if ((name === 'CSCH' || name === 'COTH')
        && value === 0) {
        throw new CellError('#DIV/0!');
      }
      const plain = {
        SINH: Math.sinh, COSH: Math.cosh, TANH: Math.tanh,
        ASINH: Math.asinh, ACOSH: Math.acosh,
        ATANH: Math.atanh,
        SEC: (v) => 1 / Math.cos(v),
        CSC: (v) => 1 / Math.sin(v),
        COT: (v) => 1 / Math.tan(v),
        SECH: (v) => 1 / Math.cosh(v),
        CSCH: (v) => 1 / Math.sinh(v),
        COTH: (v) => 1 / Math.tanh(v),
        ACOT: (v) => Math.PI / 2 - Math.atan(v),
        ACOTH: (v) => Math.atanh(1 / v),
      };
      return guard(plain[name](value));
    }
    if (name === 'FACTDOUBLE') {
      arity(1);
      const count = Math.trunc(num(0));
      if (count < 0) throw new CellError('#NUM!');
      let result = 1;
      for (let term = count; term > 0; term -= 2) {
        result *= term;
        if (!Number.isFinite(result)) {
          throw new CellError('#VALUE!');
        }
      }
      return guard(result);
    }
    if (name === 'MULTINOMIAL') {
      if (!args.length) throw new CellError('#VALUE!');
      const counts = this.flat(args, sheetIdx)
        .map(aggNumber).filter((v) => v !== null)
        .map((v) => Math.trunc(v));
      if (counts.some((v) => v < 0)) {
        throw new CellError('#NUM!');
      }
      let result = 1; let total = 0;
      for (const count of counts) {
        for (let i = 1; i <= count; i += 1) {
          result = (result * (total + i)) / i;
        }
        total += count;
      }
      return guard(result);
    }
    if (name === 'SERIESSUM') {
      arity(4);
      const value = num(0); const start = num(1);
      const step = num(2);
      const coeffs = this.flat(args.slice(3), sheetIdx)
        .map(aggNumber).filter((v) => v !== null);
      let total = 0;
      coeffs.forEach((coeff, i) => {
        const power = start + i * step;
        if (value === 0 && power < 0 && coeff) {
          throw new CellError('#DIV/0!');
        }
        total += coeff * value ** power;
      });
      return guard(total);
    }
    if (name === 'COMBINA' || name === 'PERMUTATIONA') {
      arity(2);
      const total = Math.trunc(num(0));
      const pick = Math.trunc(num(1));
      if (total < 0 || pick < 0) throw new CellError('#NUM!');
      if (name === 'PERMUTATIONA') {
        if (total === 0 && pick === 0) return 1;
        return guard(total ** pick);
      }
      if (total === 0) {
        if (pick === 0) return 0;
        throw new CellError('#NUM!');
      }
      let result = 1;
      for (let i = 1; i <= pick; i += 1) {
        result = (result * (total + pick - i)) / i;
      }
      return guard(result);
    }
    if (name === 'ROMAN') {
      arity(1, 2);
      let number = Math.trunc(num(0));
      const form = args.length === 2 ? Math.trunc(num(1)) : 0;
      if (form < 0 || form > 4 || number < 0
        || number > 3999) {
        throw new CellError('#VALUE!');
      }
      if (number === 0) return '';
      const table = [[1000, 'M'], [900, 'CM'], [500, 'D'],
        [400, 'CD'], [100, 'C'], [90, 'XC'], [50, 'L'],
        [40, 'XL'], [10, 'X'], [9, 'IX'], [5, 'V'],
        [4, 'IV'], [1, 'I']];
      const extra = {
        1: [[950, 'LM'], [450, 'LD'], [95, 'VC'], [45, 'VL']],
        2: [[990, 'XM'], [490, 'XD'], [99, 'IC'], [49, 'IL']],
        3: [[995, 'VM'], [495, 'VD']],
        4: [[999, 'IM'], [499, 'ID']],
      };
      for (let level = 1; level <= form; level += 1) {
        table.push(...extra[level]);
      }
      table.sort((a, b) => b[0] - a[0]);
      let out = '';
      for (const [value, glyph] of table) {
        while (number >= value) {
          out += glyph; number -= value;
        }
      }
      return out;
    }
    if (name === 'ARABIC') {
      arity(1);
      let text = valueToText(scalar(0)).trim().toUpperCase();
      let sign = 1;
      if (text.startsWith('-')) {
        sign = -1; text = text.slice(1);
      }
      if (!text) return 0;
      const values = { I: 1, V: 5, X: 10, L: 50, C: 100,
        D: 500, M: 1000 };
      if (text.length > 255
        || [...text].some((ch) => !(ch in values))) {
        throw new CellError('#VALUE!');
      }
      let total = 0; let previous = 0;
      for (const ch of [...text].reverse()) {
        const value = values[ch];
        if (value < previous) {
          if (![1, 10, 100].includes(value)) {
            throw new CellError('#VALUE!');
          }
          total -= value;
        } else {
          total += value; previous = value;
        }
      }
      return sign * total;
    }
    if (name === 'BASE') {
      arity(2, 3);
      let number = Math.trunc(num(0));
      const radix = Math.trunc(num(1));
      const length = args.length === 3
        ? Math.trunc(num(2)) : 0;
      if (number < 0 || radix < 2 || radix > 36
        || length < 0) {
        throw new CellError('#NUM!');
      }
      if (length > 255) throw new CellError('#VALUE!');
      const digits
        = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ';
      let out = number === 0 ? '0' : '';
      while (number) {
        out = digits[number % radix] + out;
        number = Math.floor(number / radix);
      }
      return out.padStart(length, '0');
    }
    if (name === 'DECIMAL') {
      arity(2);
      const text = valueToText(scalar(0)).trim().toUpperCase();
      const radix = Math.trunc(num(1));
      if (radix < 2 || radix > 36 || text.length > 255) {
        throw new CellError('#NUM!');
      }
      if (!text) return 0;
      const digits
        = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ';
      let total = 0;
      for (const ch of text) {
        const digit = digits.indexOf(ch);
        if (digit < 0 || digit >= radix) {
          throw new CellError('#NUM!');
        }
        total = total * radix + digit;
      }
      return guard(total);
    }
    if (['BITAND', 'BITOR', 'BITXOR', 'BITLSHIFT',
      'BITRSHIFT'].includes(name)) {
      arity(2);
      const left = Math.trunc(num(0));
      const right = Math.trunc(num(1));
      const ceiling = 2 ** 48 - 1;
      if (name === 'BITLSHIFT' || name === 'BITRSHIFT') {
        if (left < 0 || left > ceiling) {
          throw new CellError('#NUM!');
        }
        const shift = name === 'BITLSHIFT' ? right : -right;
        if (shift >= 0) {
          if (left && shift > 47) {
            throw new CellError('#NUM!');
          }
          const result = left * 2 ** shift;
          if (result > ceiling) throw new CellError('#NUM!');
          return result;
        }
        return Math.floor(left / 2 ** Math.min(-shift, 63));
      }
      if (left < 0 || left > ceiling || right < 0
        || right > ceiling) {
        throw new CellError('#NUM!');
      }
      const a = BigInt(left); const b = BigInt(right);
      return Number(name === 'BITAND' ? a & b
        : name === 'BITOR' ? a | b : a ^ b);
    }
    if (name === 'UNICHAR') {
      arity(1);
      const code = Math.trunc(num(0));
      if (code < 1 || code > 0x10FFFF
        || (code >= 0xD800 && code <= 0xDFFF)) {
        throw new CellError('#VALUE!');
      }
      return String.fromCodePoint(code);
    }
    if (name === 'UNICODE') {
      arity(1);
      const text = valueToText(scalar(0));
      if (!text) throw new CellError('#VALUE!');
      return text.codePointAt(0);
    }
    throw new CellError('#NAME?');
  }
  p41Call(name0, args, sheetIdx) {
    // P41-OFFICE: the distribution family recorded in
    // P40 (modern and legacy spellings), CONFIDENCE /
    // Z.TEST / T.TEST / CHISQ.TEST / F.TEST / PROB,
    // ERF/ERFC and DOLLAR/FIXED, mirroring Python
    // _p41_call exactly — same Lanczos / incomplete-
    // gamma / incomplete-beta arithmetic both engines.
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    const numError = () => { throw new CellError('#NUM!'); };
    const lgamma = (x0) => {
      const coeff = [0.99999999999980993, 676.5203681218851,
        -1259.1392167224028, 771.32342877765313,
        -176.61502916214059, 12.507343278686905,
        -0.13857109526572012, 9.9843695780195716e-6,
        1.5056327351493116e-7];
      if (x0 < 0.5) {
        return Math.log(Math.PI)
          - Math.log(Math.abs(Math.sin(Math.PI * x0)))
          - lgamma(1 - x0);
      }
      const x = x0 - 1;
      let total = coeff[0];
      for (let i = 1; i < 9; i += 1) {
        total += coeff[i] / (x + i);
      }
      const t = x + 7.5;
      return 0.5 * Math.log(2 * Math.PI)
        + (x + 0.5) * Math.log(t) - t + Math.log(total);
    };
    const gammaFn = (x) => {
      if (x === Math.trunc(x) && x <= 0) numError();
      let result;
      if (x < 0) {
        result = Math.PI / (Math.sin(Math.PI * x)
          * Math.exp(lgamma(1 - x)));
      } else {
        result = Math.exp(lgamma(x));
      }
      if (!Number.isFinite(result)) numError();
      return result;
    };
    const gammaP = (a, x) => {
      if (x <= 0) return 0;
      if (x < a + 1) {
        let term = 1 / a;
        let total = term;
        for (let n = 1; n < 10000; n += 1) {
          term *= x / (a + n);
          total += term;
          if (Math.abs(term) < Math.abs(total) * 1e-16) break;
        }
        return total * Math.exp(-x + a * Math.log(x)
          - lgamma(a));
      }
      return 1 - gammaQ(a, x);
    };
    const gammaQ = (a, x) => {
      if (x <= 0) return 1;
      if (x < a + 1) return 1 - gammaP(a, x);
      const tiny = 1e-300;
      let b = x + 1 - a;
      let c = 1 / tiny;
      let d = b ? 1 / b : 1 / tiny;
      let h = d;
      for (let i = 1; i < 10000; i += 1) {
        const an = -i * (i - a);
        b += 2;
        d = an * d + b;
        if (Math.abs(d) < tiny) d = tiny;
        c = b + an / c;
        if (Math.abs(c) < tiny) c = tiny;
        d = 1 / d;
        const delta = d * c;
        h *= delta;
        if (Math.abs(delta - 1) < 1e-16) break;
      }
      return Math.exp(-x + a * Math.log(x) - lgamma(a)) * h;
    };
    const betaI = (x, a, b) => {
      if (x <= 0) return 0;
      if (x >= 1) return 1;
      const front = Math.exp(lgamma(a + b) - lgamma(a)
        - lgamma(b) + a * Math.log(x)
        + b * Math.log(1 - x));
      const fraction = (aa, bb, xx) => {
        const tiny = 1e-300;
        const qab = aa + bb; const qap = aa + 1;
        const qam = aa - 1;
        let c = 1;
        let d = 1 - qab * xx / qap;
        if (Math.abs(d) < tiny) d = tiny;
        d = 1 / d;
        let h = d;
        for (let m = 1; m < 10000; m += 1) {
          const m2 = 2 * m;
          let step = (m * (bb - m) * xx)
            / ((qam + m2) * (aa + m2));
          d = 1 + step * d;
          if (Math.abs(d) < tiny) d = tiny;
          c = 1 + step / c;
          if (Math.abs(c) < tiny) c = tiny;
          d = 1 / d;
          h *= d * c;
          step = (-(aa + m) * (qab + m) * xx)
            / ((aa + m2) * (qap + m2));
          d = 1 + step * d;
          if (Math.abs(d) < tiny) d = tiny;
          c = 1 + step / c;
          if (Math.abs(c) < tiny) c = tiny;
          d = 1 / d;
          const delta = d * c;
          h *= delta;
          if (Math.abs(delta - 1) < 3e-16) break;
        }
        return h;
      };
      if (x < (a + 1) / (a + b + 2)) {
        return front * fraction(a, b, x) / a;
      }
      return 1 - front * fraction(b, a, 1 - x) / b;
    };
    const erfFn = (x) => (x === 0 ? 0
      : Math.sign(x) * gammaP(0.5, x * x));
    const erfcFn = (x) => (x >= 0 ? gammaQ(0.5, x * x)
      : 2 - gammaQ(0.5, x * x));
    const normCdf = (z) => 0.5 * erfcFn(-z / Math.sqrt(2));
    const normPdf = (z) => Math.exp(-z * z / 2)
      / Math.sqrt(2 * Math.PI);
    const normInv = (p) => {
      const a = [-3.969683028665376e+01, 2.209460984245205e+02,
        -2.759285984469534e+02, 1.383577518672690e+02,
        -3.066479806614716e+01, 2.506628277459239e+00];
      const b = [-5.447609879822406e+01, 1.615858368580409e+02,
        -1.556989798598866e+02, 6.680131188771972e+01,
        -1.328068155288572e+01];
      const c = [-7.784894002430293e-03, -3.223964580411365e-01,
        -2.400758277161838e+00, -2.549732539343734e+00,
        4.374664141464968e+00, 2.938163982698783e+00];
      const d = [7.784695709041462e-03, 3.224671290700398e-01,
        2.445134137142996e+00, 3.754408661907416e+00];
      let x;
      if (p < 0.02425) {
        const q = Math.sqrt(-2 * Math.log(p));
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q
          + c[4]) * q + c[5])
          / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q
            + 1);
      } else if (p <= 1 - 0.02425) {
        const q = p - 0.5;
        const r = q * q;
        x = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r
          + a[4]) * r + a[5]) * q
          / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r
            + b[4]) * r + 1);
      } else {
        const q = Math.sqrt(-2 * Math.log(1 - p));
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q
          + c[4]) * q + c[5])
          / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q
            + 1);
      }
      for (let i = 0; i < 2; i += 1) {
        const err = normCdf(x) - p;
        const u = err * Math.sqrt(2 * Math.PI)
          * Math.exp(x * x / 2);
        x -= u / (1 + x * u / 2);
      }
      return x;
    };
    const invert = (cdf, p, lo0, hi0) => {
      let lo = lo0; let hi = hi0;
      while (cdf(lo) > p) {
        hi = lo;
        lo -= Math.max(1, Math.abs(lo));
        if (lo < -1e18) break;
      }
      while (cdf(hi) < p) {
        lo = hi;
        hi += Math.max(1, Math.abs(hi));
        if (hi > 1e18) break;
      }
      for (let i = 0; i < 200; i += 1) {
        const mid = (lo + hi) / 2;
        if (cdf(mid) < p) lo = mid; else hi = mid;
      }
      return (lo + hi) / 2;
    };
    const tCdf = (t, df) => {
      const tail = 0.5 * betaI(df / (df + t * t), df / 2, 0.5);
      return t >= 0 ? 1 - tail : tail;
    };
    const tPdf = (t, df) => Math.exp(lgamma((df + 1) / 2)
      - lgamma(df / 2) - 0.5 * Math.log(df * Math.PI)
      - (df + 1) / 2 * Math.log(1 + t * t / df));
    const chisqCdf = (x, df) => gammaP(df / 2, x / 2);
    const fCdf = (x, d1, d2) => (x <= 0 ? 0
      : betaI(d1 * x / (d1 * x + d2), d1 / 2, d2 / 2));
    const logComb = (n, k) => lgamma(n + 1) - lgamma(k + 1)
      - lgamma(n - k + 1);
    const binomPmf = (k, n, p) => {
      if (k < 0 || k > n) return 0;
      if (p === 0) return k === 0 ? 1 : 0;
      if (p === 1) return k === n ? 1 : 0;
      return Math.exp(logComb(n, k) + k * Math.log(p)
        + (n - k) * Math.log(1 - p));
    };
    const binomCdf = (k, n, p) => {
      if (k < 0) return 0;
      if (k >= n) return 1;
      if (p === 0) return 1;
      if (p === 1) return 0;
      let term = binomPmf(k, n, p);
      let total = term;
      for (let i = k; i > 0; i -= 1) {
        term *= (i / (n - i + 1)) * ((1 - p) / p);
        total += term;
      }
      return Math.min(total, 1);
    };
    const poissonPmf = (k, mean) => {
      if (mean === 0) return k === 0 ? 1 : 0;
      return Math.exp(-mean + k * Math.log(mean)
        - lgamma(k + 1));
    };
    const poissonCdf = (k, mean) => {
      if (k < 0) return 0;
      if (mean === 0) return 1;
      let term = poissonPmf(k, mean);
      let total = term;
      for (let i = k; i > 0; i -= 1) {
        term *= i / mean;
        total += term;
      }
      return Math.min(total, 1);
    };
    const negbinomPmf = (x, r, p) => Math.exp(
      logComb(x + r - 1, x) + r * Math.log(p)
      + x * Math.log(1 - p));
    const negbinomCdf = (x, r, p) => {
      let term = negbinomPmf(x, r, p);
      let total = term;
      for (let i = x; i > 0; i -= 1) {
        term *= (i / (i + r - 1)) / (1 - p);
        total += term;
      }
      return Math.min(total, 1);
    };
    const hypgeomPmf = (x, sample, successes, population) =>
      Math.exp(logComb(successes, x)
        + logComb(population - successes, sample - x)
        - logComb(population, sample));
    const hypgeomCdf = (x, sample, successes, population) => {
      const low = Math.max(0,
        sample - (population - successes));
      if (x < low) return 0;
      let term = hypgeomPmf(x, sample, successes, population);
      let total = term;
      for (let i = x; i > low; i -= 1) {
        term *= (i / (successes - i + 1))
          * ((population - successes - sample + i)
            / (sample - i + 1));
        total += term;
      }
      return Math.min(total, 1);
    };
    const dfArg = (i) => {
      const df = Math.trunc(num(i));
      if (df < 1) numError();
      return df;
    };
    const probOpen = (p) => {
      if (!(p > 0 && p < 1)) numError();
      return p;
    };
    const name = ({
      NORMDIST: 'NORM.DIST', NORMINV: 'NORM.INV',
      NORMSDIST: 'NORM.S.DIST1', NORMSINV: 'NORM.S.INV',
      LOGINV: 'LOGNORM.INV', BINOMDIST: 'BINOM.DIST',
      CRITBINOM: 'BINOM.INV', POISSON: 'POISSON.DIST',
      EXPONDIST: 'EXPON.DIST', GAMMADIST: 'GAMMA.DIST',
      GAMMAINV: 'GAMMA.INV', WEIBULL: 'WEIBULL.DIST',
      CONFIDENCE: 'CONFIDENCE.NORM', ZTEST: 'Z.TEST',
      TTEST: 'T.TEST', CHITEST: 'CHISQ.TEST',
      FTEST: 'F.TEST',
    })[name0] || name0;
    if (['NORM.DIST', 'NORM.S.DIST', 'NORM.S.DIST1']
      .includes(name)) {
      if (name === 'NORM.S.DIST1') {
        arity(1);
        return guard(normCdf(num(0)));
      }
      if (name === 'NORM.S.DIST') {
        arity(2);
        const z = num(0);
        return guard(toBool(scalar(1)) ? normCdf(z)
          : normPdf(z));
      }
      arity(4);
      const sd = num(2);
      if (sd <= 0) numError();
      const z = (num(0) - num(1)) / sd;
      return guard(toBool(scalar(3)) ? normCdf(z)
        : normPdf(z) / sd);
    }
    if (['NORM.INV', 'NORM.S.INV', 'LOGNORM.INV']
      .includes(name)) {
      if (name === 'NORM.S.INV') {
        arity(1);
        return guard(normInv(probOpen(num(0))));
      }
      arity(3);
      const p = probOpen(num(0));
      const mean = num(1); const sd = num(2);
      if (sd <= 0) numError();
      const z = normInv(p);
      return guard(name === 'LOGNORM.INV'
        ? Math.exp(mean + sd * z) : mean + sd * z);
    }
    if (name === 'LOGNORM.DIST' || name === 'LOGNORMDIST') {
      let cumulative = true;
      if (name === 'LOGNORMDIST') arity(3);
      else { arity(4); cumulative = toBool(scalar(3)); }
      const x = num(0); const mean = num(1); const sd = num(2);
      if (x <= 0 || sd <= 0) numError();
      const z = (Math.log(x) - mean) / sd;
      return guard(cumulative ? normCdf(z)
        : normPdf(z) / (x * sd));
    }
    if (['T.DIST', 'T.DIST.RT', 'T.DIST.2T', 'TDIST']
      .includes(name)) {
      if (name === 'TDIST') {
        arity(3);
        const x = num(0); const df = dfArg(1);
        const tails = Math.trunc(num(2));
        if (x < 0 || (tails !== 1 && tails !== 2)) numError();
        const right = 0.5 * betaI(df / (df + x * x),
          df / 2, 0.5);
        return guard(tails === 1 ? right : 2 * right);
      }
      if (name === 'T.DIST') {
        arity(3);
        const x = num(0); const df = dfArg(1);
        return guard(toBool(scalar(2)) ? tCdf(x, df)
          : tPdf(x, df));
      }
      arity(2);
      const x = num(0); const df = dfArg(1);
      if (name === 'T.DIST.2T' && x < 0) numError();
      // Right tail direct from the incomplete beta,
      // never 1 - cdf (that cancels to 0 far out).
      const tail = 0.5 * betaI(df / (df + x * x),
        df / 2, 0.5);
      const right = x >= 0 ? tail : 1 - tail;
      return guard(name === 'T.DIST.RT' ? right
        : 2 * tail);
    }
    if (['T.INV', 'T.INV.2T', 'TINV'].includes(name)) {
      arity(2);
      const p = num(0); const df = dfArg(1);
      if (name === 'T.INV') {
        probOpen(p);
        return guard(invert((t) => tCdf(t, df), p, -1, 1));
      }
      if (!(p > 0 && p <= 1)) numError();
      if (p === 1) return 0;
      return guard(invert((t) => tCdf(t, df), 1 - p / 2,
        0, 1));
    }
    if (['CHISQ.DIST', 'CHISQ.DIST.RT', 'CHIDIST']
      .includes(name)) {
      if (name === 'CHISQ.DIST') {
        arity(3);
        const x = num(0); const df = dfArg(1);
        const cumulative = toBool(scalar(2));
        if (x < 0) numError();
        if (cumulative) return guard(chisqCdf(x, df));
        if (x === 0) {
          if (df < 2) numError();
          return df === 2 ? 0.5 : 0;
        }
        return guard(Math.exp((df / 2 - 1) * Math.log(x)
          - x / 2 - (df / 2) * Math.log(2)
          - lgamma(df / 2)));
      }
      arity(2);
      const x = num(0); const df = dfArg(1);
      if (x < 0) numError();
      return guard(gammaQ(df / 2, x / 2));
    }
    if (['CHISQ.INV', 'CHISQ.INV.RT', 'CHIINV']
      .includes(name)) {
      arity(2);
      let p = num(0); const df = dfArg(1);
      if (name === 'CHISQ.INV') {
        if (!(p >= 0 && p < 1)) numError();
        if (p === 0) return 0;
      } else {
        if (!(p > 0 && p <= 1)) numError();
        if (p === 1) return 0;
        p = 1 - p;
      }
      return guard(invert((x) => chisqCdf(x, df), p, 0,
        Math.max(1, df)));
    }
    if (['F.DIST', 'F.DIST.RT', 'FDIST'].includes(name)) {
      if (name === 'F.DIST'
        || (name === 'FDIST' && args.length === 4)) {
        arity(4);
        const x = num(0); const d1 = dfArg(1);
        const d2 = dfArg(2);
        const cumulative = toBool(scalar(3));
        if (x < 0) numError();
        if (cumulative) return guard(fCdf(x, d1, d2));
        if (x === 0) {
          if (d1 < 2) numError();
          return d1 === 2 ? 1 : 0;
        }
        return guard(Math.exp(lgamma((d1 + d2) / 2)
          - lgamma(d1 / 2) - lgamma(d2 / 2)
          + (d1 / 2) * Math.log(d1 / d2)
          + (d1 / 2 - 1) * Math.log(x)
          - (d1 + d2) / 2 * Math.log(1 + d1 * x / d2)));
      }
      arity(3);
      const x = num(0); const d1 = dfArg(1); const d2 = dfArg(2);
      if (x < 0) numError();
      if (x === 0) return 1;
      return guard(betaI(d2 / (d2 + d1 * x), d2 / 2,
        d1 / 2));
    }
    if (['F.INV', 'F.INV.RT', 'FINV'].includes(name)) {
      arity(3);
      let p = num(0); const d1 = dfArg(1); const d2 = dfArg(2);
      if (name === 'F.INV') {
        if (!(p >= 0 && p < 1)) numError();
        if (p === 0) return 0;
      } else {
        if (!(p > 0 && p <= 1)) numError();
        if (p === 1) return 0;
        p = 1 - p;
      }
      return guard(invert((x) => fCdf(x, d1, d2), p, 0, 1));
    }
    if (name === 'BINOM.DIST') {
      arity(4);
      const k = Math.trunc(num(0));
      const n = Math.trunc(num(1)); const p = num(2);
      const cumulative = toBool(scalar(3));
      if (k < 0 || n < 0 || k > n || p < 0 || p > 1) {
        numError();
      }
      return guard(cumulative ? binomCdf(k, n, p)
        : binomPmf(k, n, p));
    }
    if (name === 'BINOM.DIST.RANGE') {
      arity(3, 4);
      const n = Math.trunc(num(0)); const p = num(1);
      const low = Math.trunc(num(2));
      const high = args.length === 4
        ? Math.trunc(num(3)) : n;
      if (n < 0 || p < 0 || p > 1 || low < 0 || high > n
        || high < low) numError();
      let total = 0;
      let term = binomPmf(low, n, p);
      for (let i = low; i <= high; i += 1) {
        if (i > low) {
          term *= p > 0 && p < 1
            ? ((n - i + 1) / i) * (p / (1 - p)) : 0;
          if (p === 1) term = i === n ? 1 : 0;
        }
        total += term;
      }
      return guard(Math.min(total, 1));
    }
    if (name === 'BINOM.INV') {
      arity(3);
      const n = Math.trunc(num(0)); const p = num(1);
      const alpha = num(2);
      if (n < 0 || p < 0 || p > 1 || alpha < 0
        || alpha > 1) numError();
      if (alpha === 0 || p === 0) return 0;
      if (p === 1) return n;
      let lo = 0; let hi = n;
      while (lo < hi) {
        const mid = Math.floor((lo + hi) / 2);
        if (binomCdf(mid, n, p) >= alpha) hi = mid;
        else lo = mid + 1;
      }
      return lo;
    }
    if (name === 'POISSON.DIST') {
      arity(3);
      const k = Math.trunc(num(0)); const mean = num(1);
      const cumulative = toBool(scalar(2));
      if (k < 0 || mean < 0) numError();
      return guard(cumulative ? poissonCdf(k, mean)
        : poissonPmf(k, mean));
    }
    if (name === 'EXPON.DIST') {
      arity(3);
      const x = num(0); const rate = num(1);
      const cumulative = toBool(scalar(2));
      if (x < 0 || rate <= 0) numError();
      return guard(cumulative ? 1 - Math.exp(-rate * x)
        : rate * Math.exp(-rate * x));
    }
    if (name === 'GAMMA.DIST') {
      arity(4);
      const x = num(0); const alpha = num(1);
      const beta = num(2);
      const cumulative = toBool(scalar(3));
      if (x < 0 || alpha <= 0 || beta <= 0) numError();
      if (cumulative) return guard(gammaP(alpha, x / beta));
      if (x === 0) {
        if (alpha < 1) numError();
        return alpha === 1 ? 1 / beta : 0;
      }
      return guard(Math.exp((alpha - 1) * Math.log(x)
        - x / beta - lgamma(alpha)
        - alpha * Math.log(beta)));
    }
    if (name === 'GAMMA.INV') {
      arity(3);
      const p = num(0); const alpha = num(1);
      const beta = num(2);
      if (!(p >= 0 && p < 1) || alpha <= 0 || beta <= 0) {
        numError();
      }
      if (p === 0) return 0;
      return guard(beta * invert((x) => gammaP(alpha, x),
        p, 0, Math.max(1, alpha)));
    }
    if (name === 'GAMMALN' || name === 'GAMMALN.PRECISE') {
      arity(1);
      const x = num(0);
      if (x <= 0) numError();
      return guard(lgamma(x));
    }
    if (name === 'GAMMA') {
      arity(1);
      return guard(gammaFn(num(0)));
    }
    if (name === 'BETA.DIST' || name === 'BETADIST') {
      let x; let a; let b; let cumulative; let low; let high;
      if (name === 'BETADIST') {
        arity(3, 5);
        cumulative = true;
        x = num(0); a = num(1); b = num(2);
        low = args.length >= 4 ? num(3) : 0;
        high = args.length === 5 ? num(4) : 1;
      } else {
        arity(4, 6);
        x = num(0); a = num(1); b = num(2);
        cumulative = toBool(scalar(3));
        low = args.length >= 5 ? num(4) : 0;
        high = args.length === 6 ? num(5) : 1;
      }
      if (a <= 0 || b <= 0 || low >= high || x < low
        || x > high) numError();
      const scaled = (x - low) / (high - low);
      if (cumulative) return guard(betaI(scaled, a, b));
      if (scaled === 0 || scaled === 1) {
        const edge = scaled === 0 ? a : b;
        if (edge < 1) numError();
        if (edge > 1) return 0;
        const other = scaled === 0 ? b : a;
        return guard(other / (high - low));
      }
      return guard(Math.exp((a - 1) * Math.log(scaled)
        + (b - 1) * Math.log(1 - scaled)
        - (lgamma(a) + lgamma(b) - lgamma(a + b)))
        / (high - low));
    }
    if (name === 'BETA.INV' || name === 'BETAINV') {
      arity(3, 5);
      const p = num(0); const a = num(1); const b = num(2);
      const low = args.length >= 4 ? num(3) : 0;
      const high = args.length === 5 ? num(4) : 1;
      if (p < 0 || p > 1 || a <= 0 || b <= 0
        || low >= high) numError();
      if (p === 0) return guard(low);
      if (p === 1) return guard(high);
      const scaled = invert((x) => betaI(x, a, b), p, 0, 1);
      return guard(low + scaled * (high - low));
    }
    if (name === 'WEIBULL.DIST') {
      arity(4);
      const x = num(0); const alpha = num(1);
      const beta = num(2);
      const cumulative = toBool(scalar(3));
      if (x < 0 || alpha <= 0 || beta <= 0) numError();
      if (cumulative) {
        return guard(1 - Math.exp(-((x / beta) ** alpha)));
      }
      if (x === 0) {
        if (alpha < 1) numError();
        return alpha === 1 ? 1 / beta : 0;
      }
      return guard((alpha / beta)
        * (x / beta) ** (alpha - 1)
        * Math.exp(-((x / beta) ** alpha)));
    }
    if (name === 'HYPGEOM.DIST' || name === 'HYPGEOMDIST') {
      let cumulative = false;
      if (name === 'HYPGEOMDIST') arity(4);
      else { arity(5); cumulative = toBool(scalar(4)); }
      const x = Math.trunc(num(0));
      const sample = Math.trunc(num(1));
      const successes = Math.trunc(num(2));
      const population = Math.trunc(num(3));
      if (x < 0 || sample < 0 || successes < 0
        || population < 0 || sample > population
        || successes > population || x > sample
        || x > successes
        || sample - x > population - successes) numError();
      return guard(cumulative
        ? hypgeomCdf(x, sample, successes, population)
        : hypgeomPmf(x, sample, successes, population));
    }
    if (name === 'NEGBINOM.DIST' || name === 'NEGBINOMDIST') {
      let cumulative = false;
      if (name === 'NEGBINOMDIST') arity(3);
      else { arity(4); cumulative = toBool(scalar(3)); }
      const x = Math.trunc(num(0));
      const r = Math.trunc(num(1)); const p = num(2);
      if (x < 0 || r < 1 || !(p > 0 && p < 1)) numError();
      return guard(cumulative ? negbinomCdf(x, r, p)
        : negbinomPmf(x, r, p));
    }
    if (name === 'CONFIDENCE.NORM'
      || name === 'CONFIDENCE.T') {
      arity(3);
      const alpha = num(0); const sd = num(1);
      const size = Math.trunc(num(2));
      if (!(alpha > 0 && alpha < 1) || sd <= 0 || size < 1) {
        numError();
      }
      if (name === 'CONFIDENCE.NORM') {
        return guard(normInv(1 - alpha / 2) * sd
          / Math.sqrt(size));
      }
      if (size < 2) numError();
      const crit = invert((t) => tCdf(t, size - 1),
        1 - alpha / 2, 0, 1);
      return guard(crit * sd / Math.sqrt(size));
    }
    if (name === 'ERF' || name === 'ERF.PRECISE') {
      if (name === 'ERF') arity(1, 2); else arity(1);
      if (args.length === 2) {
        return guard(erfFn(num(1)) - erfFn(num(0)));
      }
      return guard(erfFn(num(0)));
    }
    if (name === 'ERFC' || name === 'ERFC.PRECISE') {
      arity(1);
      return guard(erfcFn(num(0)));
    }
    if (name === 'DOLLAR' || name === 'FIXED') {
      let decimals; let noCommas = false;
      if (name === 'DOLLAR') {
        arity(1, 2);
        decimals = args.length === 2
          ? Math.trunc(num(1)) : 2;
      } else {
        arity(1, 3);
        decimals = args.length >= 2
          ? Math.trunc(num(1)) : 2;
        noCommas = args.length === 3 && toBool(scalar(2));
      }
      if (decimals < -100 || decimals > 100) {
        throw new CellError('#VALUE!');
      }
      const rounded = roundHalfAway(num(0), decimals);
      const negative = rounded < 0;
      const text = Math.abs(rounded)
        .toFixed(Math.max(decimals, 0));
      let [whole, frac] = text.split('.');
      if (!noCommas) {
        whole = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
      }
      let shown = whole + (frac ? `.${frac}` : '');
      if (name === 'DOLLAR') shown = `$${shown}`;
      return guard((negative ? '-' : '') + shown);
    }
    if (name === 'PROB') {
      arity(3, 4);
      const xs = this.flat(args.slice(0, 1), sheetIdx);
      const probs = this.flat(args.slice(1, 2), sheetIdx);
      if (xs.length !== probs.length) {
        throw new CellError('#N/A');
      }
      let lower = num(2);
      let upper = args.length === 4 ? num(3) : lower;
      if (upper < lower) [lower, upper] = [upper, lower];
      let total = 0; let picked = 0;
      xs.forEach((xVal, i) => {
        const xNum = aggNumber(xVal);
        const pNum = aggNumber(probs[i]);
        if (xNum === null || pNum === null) return;
        if (!(pNum > 0 && pNum <= 1)) numError();
        total += pNum;
        if (xNum >= lower && xNum <= upper) picked += pNum;
      });
      if (Math.abs(total - 1) > 1e-9) numError();
      return guard(picked);
    }
    if (['Z.TEST', 'T.TEST', 'CHISQ.TEST', 'F.TEST']
      .includes(name)) {
      return this.p41TestCall(name, args, sheetIdx,
        erfcFn, betaI, gammaQ, fCdf);
    }
    throw new CellError('#NAME?');
  }

  p41TestCall(name, args, sheetIdx, erfcFn, betaI,
    gammaQ, fCdf) {
    // P41-OFFICE test family, mirroring Python
    // _p41_test_call exactly.
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    const nums = (i) => this.flat(args.slice(i, i + 1),
      sheetIdx).map(aggNumber).filter((v) => v !== null);
    const meanVar = (values) => {
      const count = values.length;
      const mean = values.reduce((a, b) => a + b, 0) / count;
      const variance = count > 1
        ? values.reduce((a, v) => a + (v - mean) ** 2, 0)
          / (count - 1) : 0;
      return [count, mean, variance];
    };
    if (name === 'Z.TEST') {
      arity(2, 3);
      const values = nums(0);
      if (!values.length) throw new CellError('#N/A');
      const [count, mean, variance] = meanVar(values);
      const sd = args.length === 3 ? num(2)
        : Math.sqrt(variance);
      if (sd <= 0) {
        throw new CellError(args.length === 3
          ? '#NUM!' : '#DIV/0!');
      }
      const z = (mean - num(1)) / (sd / Math.sqrt(count));
      return guard(0.5 * erfcFn(z / Math.sqrt(2)));
    }
    if (name === 'F.TEST') {
      arity(2);
      const first = nums(0); const second = nums(1);
      if (first.length < 2 || second.length < 2) {
        throw new CellError('#DIV/0!');
      }
      const var1 = meanVar(first)[2];
      const var2 = meanVar(second)[2];
      if (var1 === 0 || var2 === 0) {
        throw new CellError('#DIV/0!');
      }
      const ratio = var1 / var2;
      const d1 = first.length - 1;
      const d2 = second.length - 1;
      const left = fCdf(ratio, d1, d2);
      const right = betaI(d2 / (d2 + d1 * ratio),
        d2 / 2, d1 / 2);
      return guard(2 * Math.min(left, right));
    }
    if (name === 'CHISQ.TEST') {
      arity(2);
      const actual = this.flat(args.slice(0, 1), sheetIdx);
      const expected = this.flat(args.slice(1, 2), sheetIdx);
      if (actual.length !== expected.length) {
        throw new CellError('#N/A');
      }
      const pairs = [];
      actual.forEach((aVal, i) => {
        const aNum = aggNumber(aVal);
        const eNum = aggNumber(expected[i]);
        if (aNum !== null && eNum !== null) {
          pairs.push([aNum, eNum]);
        }
      });
      if (pairs.length < 2
        || pairs.some(([, e]) => e === 0)) {
        throw new CellError('#DIV/0!');
      }
      const stat = pairs.reduce(
        (a, [x, e]) => a + (x - e) ** 2 / e, 0);
      return guard(gammaQ((pairs.length - 1) / 2,
        stat / 2));
    }
    arity(4);
    const first = nums(0); const second = nums(1);
    const tails = Math.trunc(num(2));
    const kind = Math.trunc(num(3));
    if (![1, 2].includes(tails) || ![1, 2, 3].includes(kind)) {
      throw new CellError('#NUM!');
    }
    let stat; let df;
    if (kind === 1) {
      const raw1 = this.flat(args.slice(0, 1), sheetIdx);
      const raw2 = this.flat(args.slice(1, 2), sheetIdx);
      if (raw1.length !== raw2.length) {
        throw new CellError('#N/A');
      }
      const diffs = [];
      raw1.forEach((aVal, i) => {
        const aNum = aggNumber(aVal);
        const bNum = aggNumber(raw2[i]);
        if (aNum !== null && bNum !== null) {
          diffs.push(aNum - bNum);
        }
      });
      if (diffs.length < 2) throw new CellError('#DIV/0!');
      const [count, mean, variance] = meanVar(diffs);
      if (variance === 0) throw new CellError('#DIV/0!');
      stat = mean / Math.sqrt(variance / count);
      df = count - 1;
    } else {
      if (first.length < 2 || second.length < 2) {
        throw new CellError('#DIV/0!');
      }
      const [n1, mean1, var1] = meanVar(first);
      const [n2, mean2, var2] = meanVar(second);
      if (kind === 2) {
        const pooled = ((n1 - 1) * var1 + (n2 - 1) * var2)
          / (n1 + n2 - 2);
        if (pooled === 0) throw new CellError('#DIV/0!');
        stat = (mean1 - mean2)
          / Math.sqrt(pooled * (1 / n1 + 1 / n2));
        df = n1 + n2 - 2;
      } else {
        if (var1 === 0 && var2 === 0) {
          throw new CellError('#DIV/0!');
        }
        const se2 = var1 / n1 + var2 / n2;
        stat = (mean1 - mean2) / Math.sqrt(se2);
        // Welch df stays fractional (verified).
        df = se2 ** 2
          / ((var1 / n1) ** 2 / (n1 - 1)
            + (var2 / n2) ** 2 / (n2 - 1));
        if (df < 1) throw new CellError('#DIV/0!');
      }
    }
    const right = 0.5 * betaI(df / (df + stat * stat),
      df / 2, 0.5);
    return guard(tails === 1 ? right : 2 * right);
  }

  p42Call(name, args, sheetIdx) {
    // P42-OFFICE: the bond-coupon family recorded in
    // P41, mirroring Python _p42_call exactly — coupon
    // dates anchor at maturity, basis day counts
    // follow the P37/P39 rules, domain errors are
    // #NUM!. ODDFPRICE/ODDFYIELD read #VALUE! in
    // LibreOffice 24.2 for every valid shape probed,
    // so those follow the documented Excel cash-flow
    // structure; the rest are verified against
    // LibreOffice values both file directions.
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => Number(toNumber(scalar(i)));
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    const numError = () => { throw new CellError('#NUM!'); };
    const dayMs = (d) => Date.UTC(d.getUTCFullYear(),
      d.getUTCMonth(), d.getUTCDate());
    const daysBetween = (a, b) => Math.round(
      (dayMs(b) - dayMs(a)) / 86400000);
    const freqBasis = (freqI, basisI) => {
      const freq = Math.trunc(num(freqI));
      const basis = basisI !== null && args.length > basisI
        ? Math.trunc(num(basisI)) : 0;
      if (![1, 2, 4].includes(freq)
          || ![0, 1, 2, 3, 4].includes(basis)) numError();
      return [freq, basis];
    };
    const basisOnly = (basisI) => {
      const basis = args.length > basisI
        ? Math.trunc(num(basisI)) : 0;
      if (![0, 1, 2, 3, 4].includes(basis)) numError();
      return basis;
    };
    const countDays = (start, end, basis) => {
      if (dayMs(end) < dayMs(start)) {
        return -countDays(end, start, basis);
      }
      if ([1, 2, 3].includes(basis)) {
        return daysBetween(start, end);
      }
      return Math.round(yearfrac(start, end, basis) * 360);
    };
    const fraction = (start, end, basis) => {
      if (dayMs(end) < dayMs(start)) {
        return -fraction(end, start, basis);
      }
      if (basis === 2) return daysBetween(start, end) / 360;
      if (basis === 3) return daysBetween(start, end) / 365;
      return yearfrac(start, end, basis);
    };
    const periodDays = (pcd, ncd, freq, basis) => (basis === 1
      ? daysBetween(pcd, ncd)
      : (basis === 3 ? 365 : 360) / freq);
    const schedule = (settle, maturity, freq) => {
      if (dayMs(settle) >= dayMs(maturity)) numError();
      const months = 12 / freq;
      const span = (maturity.getUTCFullYear()
        - settle.getUTCFullYear()) * 12
        + maturity.getUTCMonth() - settle.getUTCMonth();
      let k = Math.max(0, Math.floor(span / months) - 1);
      while (dayMs(addMonths(maturity, -k * months))
          <= dayMs(settle)) {
        k -= 1;
        if (k < 0) numError();
      }
      while (dayMs(addMonths(maturity, -(k + 1) * months))
          > dayMs(settle)) k += 1;
      return [addMonths(maturity, -k * months),
        addMonths(maturity, -(k + 1) * months), k + 1];
    };
    const regular = (settle, maturity, freq, basis) => {
      const [ncd, pcd, count] = schedule(
        settle, maturity, freq);
      return { ncd, pcd, count,
        a: countDays(pcd, settle, basis),
        dsc: countDays(settle, ncd, basis),
        e: periodDays(pcd, ncd, freq, basis) };
    };
    const priceRegular = (rate, yld, redemption, reg, freq) => {
      const coupon = 100 * rate / freq;
      const exponent = reg.dsc / reg.e;
      let dirty;
      if (yld === 0) {
        dirty = redemption + coupon * reg.count;
      } else {
        const v = 1 / (1 + yld / freq);
        dirty = redemption * v ** (reg.count - 1 + exponent)
          + coupon * v ** exponent
          * (1 - v ** reg.count) / (1 - v);
      }
      return dirty - coupon * reg.a / reg.e;
    };
    const solveYield = (priceOf, target, freq) => {
      let delta = freq / 2;
      let low = -freq + delta;
      while (priceOf(low) < target) {
        delta /= 4;
        if (delta < 1e-15) numError();
        low = -freq + delta;
      }
      let high = 1;
      while (priceOf(high) > target) {
        high *= 2;
        if (high > 1e15) numError();
      }
      for (let i = 0; i < 200; i += 1) {
        const middle = (low + high) / 2;
        if (priceOf(middle) > target) low = middle;
        else high = middle;
      }
      return (low + high) / 2;
    };
    const quasiUnits = (start, end, anchor, freq, basis) => {
      const months = 12 / freq;
      const span = (anchor.getUTCFullYear()
        - start.getUTCFullYear()) * 12
        + anchor.getUTCMonth() - start.getUTCMonth();
      let k = Math.floor(span / months) + 1;
      while (dayMs(addMonths(anchor, -k * months))
          > dayMs(start)) k += 1;
      while (dayMs(addMonths(anchor, -(k - 1) * months))
          <= dayMs(start)) k -= 1;
      let total = 0;
      let guardCount = 0;
      for (;;) {
        const qStart = addMonths(anchor, -k * months);
        const qEnd = addMonths(anchor, -(k - 1) * months);
        const overlapStart = dayMs(start) > dayMs(qStart)
          ? start : qStart;
        const overlapEnd = dayMs(end) < dayMs(qEnd)
          ? end : qEnd;
        if (dayMs(overlapEnd) > dayMs(overlapStart)) {
          total += countDays(overlapStart, overlapEnd, basis)
            / periodDays(qStart, qEnd, freq, basis);
        }
        if (dayMs(qEnd) >= dayMs(end)) return total;
        k -= 1;
        guardCount += 1;
        if (guardCount > 100000) numError();
      }
    };
    if (name.startsWith('COUP')) {
      arity(3, 4);
      const settle = asDate(scalar(0));
      const maturity = asDate(scalar(1));
      const [freq, basis] = freqBasis(2, 3);
      const reg = regular(settle, maturity, freq, basis);
      if (name === 'COUPNCD') return reg.ncd;
      if (name === 'COUPPCD') return reg.pcd;
      if (name === 'COUPNUM') return reg.count;
      if (name === 'COUPDAYS') return guard(reg.e);
      if (name === 'COUPDAYBS') return guard(reg.a);
      return guard(reg.dsc);
    }
    if (['PRICE', 'YIELD', 'DURATION', 'MDURATION']
        .includes(name)) {
      let freq;
      let basis;
      if (name === 'PRICE' || name === 'YIELD') {
        arity(6, 7);
        [freq, basis] = freqBasis(5, 6);
      } else {
        arity(5, 6);
        [freq, basis] = freqBasis(4, 5);
      }
      const settle = asDate(scalar(0));
      const maturity = asDate(scalar(1));
      const rate = num(2);
      if (rate < 0) numError();
      const reg = regular(settle, maturity, freq, basis);
      if (name === 'YIELD') {
        const price = num(3);
        const redemption = num(4);
        if (price <= 0 || redemption <= 0) numError();
        return guard(solveYield(
          (y) => priceRegular(rate, y, redemption, reg, freq),
          price, freq));
      }
      const yld = num(3);
      if (yld < 0) numError();
      if (name === 'PRICE') {
        const redemption = num(4);
        if (redemption <= 0) numError();
        return guard(priceRegular(
          rate, yld, redemption, reg, freq));
      }
      const coupon = 100 * rate / freq;
      const exponent = reg.dsc / reg.e;
      const base = 1 + yld / freq;
      let dirty = 0;
      let weighted = 0;
      for (let i = 0; i < reg.count; i += 1) {
        const when = (i + exponent) / freq;
        const cash = coupon
          + (i === reg.count - 1 ? 100 : 0);
        const present = cash / base ** (i + exponent);
        dirty += present;
        weighted += when * present;
      }
      if (dirty <= 0) numError();
      const duration = weighted / dirty;
      return guard(name === 'DURATION'
        ? duration : duration / base);
    }
    if (name === 'ACCRINT' || name === 'ACCRINTM') {
      if (name === 'ACCRINT') {
        arity(6, 8);
        const issue = asDate(scalar(0));
        const first = asDate(scalar(1));
        const settle = asDate(scalar(2));
        const rate = num(3);
        const par = num(4);
        const [, basis] = freqBasis(5, 6);
        let start = issue;
        if (args.length === 8
            && dayMs(settle) > dayMs(first)
            && !toBool(scalar(7))) {
          start = first;
        }
        if (dayMs(issue) >= dayMs(settle)
            || rate <= 0 || par <= 0) numError();
        const span = basis === 1
          ? daysBetween(start, settle) / 365
          : fraction(start, settle, basis);
        return guard(par * rate * span);
      }
      arity(3, 5);
      const issue = asDate(scalar(0));
      const settle = asDate(scalar(1));
      const rate = num(2);
      const par = args.length > 3 ? num(3) : 1000;
      const basis = basisOnly(4);
      if (dayMs(issue) >= dayMs(settle)
          || rate <= 0 || par <= 0) numError();
      let span;
      if (basis === 1) {
        const year = issue.getUTCFullYear();
        const leap = year % 4 === 0
          && (year % 100 !== 0 || year % 400 === 0);
        span = daysBetween(issue, settle) / (leap ? 366 : 365);
      } else {
        span = fraction(issue, settle, basis);
      }
      return guard(par * rate * span);
    }
    if (name === 'PRICEDISC' || name === 'YIELDDISC') {
      arity(4, 5);
      const settle = asDate(scalar(0));
      const maturity = asDate(scalar(1));
      const basis = basisOnly(4);
      if (dayMs(settle) >= dayMs(maturity)) numError();
      let span;
      if (basis === 1) {
        const year = settle.getUTCFullYear();
        const leap = year % 4 === 0
          && (year % 100 !== 0 || year % 400 === 0);
        span = daysBetween(settle, maturity)
          / (leap ? 366 : 365);
      } else {
        span = fraction(settle, maturity, basis);
      }
      if (name === 'PRICEDISC') {
        const discount = num(2);
        const redemption = num(3);
        if (discount <= 0 || redemption <= 0) numError();
        return guard(redemption * (1 - discount * span));
      }
      const price = num(2);
      const redemption = num(3);
      if (price <= 0 || redemption <= 0 || span <= 0) {
        numError();
      }
      return guard((redemption - price) / price / span);
    }
    if (name === 'PRICEMAT' || name === 'YIELDMAT') {
      arity(5, 6);
      const settle = asDate(scalar(0));
      const maturity = asDate(scalar(1));
      const issue = asDate(scalar(2));
      const rate = num(3);
      const basis = basisOnly(5);
      if (dayMs(settle) >= dayMs(maturity)
          || dayMs(issue) >= dayMs(settle)
          || rate < 0) numError();
      const toMaturity = fraction(issue, maturity, basis);
      const settleSpan = fraction(settle, maturity, basis);
      const accruedSpan = fraction(issue, settle, basis);
      if (name === 'PRICEMAT') {
        const yld = num(4);
        if (yld < 0) numError();
        return guard((100 + 100 * rate * toMaturity)
          / (1 + yld * settleSpan)
          - 100 * rate * accruedSpan);
      }
      const price = num(4);
      if (price <= 0 || settleSpan <= 0) numError();
      return guard(((100 + 100 * rate * toMaturity)
        / (price + 100 * rate * accruedSpan) - 1)
        / settleSpan);
    }
    if (name === 'ODDFPRICE' || name === 'ODDFYIELD') {
      arity(8, 9);
      const settle = asDate(scalar(0));
      const maturity = asDate(scalar(1));
      const issue = asDate(scalar(2));
      const first = asDate(scalar(3));
      const rate = num(4);
      const redemption = num(6);
      const [freq, basis] = freqBasis(7, 8);
      if (!(dayMs(issue) < dayMs(settle)
          && dayMs(settle) < dayMs(first)
          && dayMs(first) <= dayMs(maturity))
          || rate < 0 || redemption <= 0) numError();
      const months = 12 / freq;
      const coupon = 100 * rate / freq;
      const longFirst = dayMs(issue)
        < dayMs(addMonths(first, -months));
      const firstCash = longFirst
        ? coupon * quasiUnits(issue, first, first, freq, basis)
        : coupon;
      const accrued = coupon
        * quasiUnits(issue, settle, first, freq, basis);
      const exponent = quasiUnits(
        settle, first, first, freq, basis);
      const dates = [];
      let when = first;
      while (dayMs(when) < dayMs(maturity)) {
        dates.push(when);
        when = addMonths(when, months);
        if (dates.length > 100000) numError();
      }
      dates.push(maturity);
      const oddfPrice = (yld) => {
        const base = 1 + yld / freq;
        let dirty = 0;
        for (let i = 0; i < dates.length; i += 1) {
          let cash = i === 0 ? firstCash : coupon;
          if (i === dates.length - 1) cash += redemption;
          dirty += cash / base ** (exponent + i);
        }
        return dirty - accrued;
      };
      if (name === 'ODDFPRICE') {
        const yld = num(5);
        if (yld < 0) numError();
        return guard(oddfPrice(yld));
      }
      const price = num(5);
      if (price <= 0) numError();
      return guard(solveYield(oddfPrice, price, freq));
    }
    if (name === 'ODDLPRICE' || name === 'ODDLYIELD') {
      arity(7, 8);
      const settle = asDate(scalar(0));
      const maturity = asDate(scalar(1));
      const last = asDate(scalar(2));
      const rate = num(3);
      const redemption = num(5);
      const [freq, basis] = freqBasis(6, 7);
      void freq;
      if (!(dayMs(last) < dayMs(settle)
          && dayMs(settle) < dayMs(maturity))
          || rate < 0 || redemption <= 0) numError();
      const finalSpan = fraction(last, maturity, basis);
      const settleSpan = fraction(settle, maturity, basis);
      const accruedSpan = fraction(last, settle, basis);
      if (name === 'ODDLPRICE') {
        const yld = num(4);
        if (yld < 0) numError();
        return guard((redemption + 100 * rate * finalSpan)
          / (1 + yld * settleSpan)
          - 100 * rate * accruedSpan);
      }
      const price = num(4);
      if (price <= 0 || settleSpan <= 0) numError();
      return guard(((redemption + 100 * rate * finalSpan)
        / (price + 100 * rate * accruedSpan) - 1)
        / settleSpan);
    }
    throw new CellError('#VALUE!');
  }

  p43Call(name, args, sheetIdx) {
    // P43-OFFICE: SUBTOTAL and AGGREGATE, the French
    // depreciation pair AMORDEGRC/AMORLINC recorded
    // in P42, and ISERR/ERROR.TYPE — mirroring
    // Python _p43_call exactly, including where
    // Excel wins over LibreOffice (bad function/
    // options numbers #VALUE!, MODE no-repeat
    // #N/A, MEDIAN of nothing #NUM!, AMOR domain
    // errors #NUM!, LARGE/SMALL k outside #NUM!).
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    if (name === 'ISERR' || name === 'ERROR.TYPE') {
      arity(1);
      try {
        scalar(0);
      } catch (err) {
        if (!(err instanceof CellError)) throw err;
        if (name === 'ISERR') return err.code !== '#N/A';
        const code = { '#NULL!': 1, '#DIV/0!': 2,
          '#VALUE!': 3, '#REF!': 4, '#NAME?': 5,
          '#NUM!': 6, '#N/A': 7 }[err.code];
        if (code === undefined) {
          throw new CellError('#N/A');
        }
        return code;
      }
      if (name === 'ISERR') return false;
      throw new CellError('#N/A');
    }
    if (name === 'AMORDEGRC' || name === 'AMORLINC') {
      arity(6, 7);
      const cost = num(0);
      const salvage = num(3);
      const purchase = asDate(scalar(1));
      const firstEnd = asDate(scalar(2));
      const period = Math.trunc(num(4));
      const rate = num(5);
      const basis = args.length === 7
        ? Math.trunc(num(6)) : 0;
      if (cost <= 0 || salvage < 0 || salvage > cost
          || purchase.getTime() > firstEnd.getTime()
          || period < 0 || rate <= 0
          || ![0, 1, 2, 3, 4].includes(basis)) {
        throw new CellError('#NUM!');
      }
      const firstFraction = yearfrac(
        purchase, firstEnd, basis);
      if (name === 'AMORLINC') {
        const annual = cost * rate;
        const first = annual * firstFraction;
        if (period === 0) return guard(first);
        const before = first + (period - 1) * annual;
        return guard(Math.min(annual,
          Math.max(0, cost - salvage - before)));
      }
      const life = 1 / rate;
      const coefficient = life < 3 ? 1
        : life < 5 ? 1.5 : life <= 6 ? 2 : 2.5;
      let book = cost;
      let amount = 0;
      for (let index = 0; index <= period; index += 1) {
        if (index > 1000000) {
          throw new CellError('#NUM!');
        }
        let declining = book * rate * coefficient;
        if (index === 0) {
          declining *= firstFraction;
        } else if (book - declining < salvage) {
          amount = roundHalfAway(book / 2, 0);
          if (index < period) return 0;
          break;
        }
        amount = roundHalfAway(declining, 0);
        if (amount === 0 && index < period) return 0;
        book -= amount;
      }
      return guard(amount);
    }
    const filterHidden = (idx, row) => {
      const sheet = this.wb.sheets[idx];
      for (const cond of sheet.filter || []) {
        const ref = makeRef(row, cond.col);
        let value;
        try {
          value = this.cellValue(idx, ref);
        } catch (err) {
          if (!(err instanceof CellError)) throw err;
          value = err.code;
        }
        const shown = formatValue(value,
          sheet.cells[ref]?.fmt || 'general');
        if (!shown.toLowerCase()
          .includes(cond.text.toLowerCase())) return true;
      }
      return false;
    };
    const nestedAggregate = (idx, ref) => {
      const key = `${idx}:${ref}`;
      if (this.nestedCache.has(key)) {
        return this.nestedCache.get(key);
      }
      const cell = this.wb.sheets[idx].cells[ref];
      const raw = cell ? (cell.v || '') : '';
      let found = false;
      if (raw.startsWith('=')) {
        let stack;
        try {
          stack = [parseFormula(raw)];
        } catch {
          stack = [];
        }
        while (stack.length && !found) {
          const node = stack.pop();
          if (node && typeof node === 'object') {
            if (node.k === 'call'
                && ['SUBTOTAL', 'AGGREGATE']
                  .includes(node.name)) {
              found = true;
            } else {
              stack.push(...Object.values(node));
            }
          }
        }
      }
      this.nestedCache.set(key, found);
      return found;
    };
    const collect = (argNodes, ignoreManual,
      ignoreFilter, ignoreNested, ignoreErrors, fn) => {
      const entries = [];
      for (const node of argNodes) {
        let bounds = null;
        let isRange = false;
        if (node.k === 'range') {
          bounds = this.rangeBounds(node, sheetIdx);
          isRange = true;
        } else if (node.k === 'ref') {
          const idx = this.sheetIndex(node.sheet, sheetIdx);
          const { row, col } = parseRef(node.ref);
          if (row < 1 || row > MAX_ROWS
              || col < 1 || col > MAX_COLS) {
            throw new CellError('#REF!');
          }
          bounds = { idx, r1: row, c1: col,
            r2: row, c2: col };
        } else if (['name', 'table', 'isect', 'rangeof',
              'spill'].includes(node.k)
            || (node.k === 'call'
              && ['OFFSET', 'INDIRECT', 'INDEX']
                .includes(node.name))) {
          try {
            bounds = this.refBounds(node, sheetIdx);
            isRange = true;
          } catch (err) {
            if (!(err instanceof CellError)
                || err.code !== '#VALUE!') throw err;
            bounds = null;
          }
        }
        if (bounds) {
          const sheet = this.wb.sheets[bounds.idx];
          const hidden = new Set(sheet.hidden_rows || []);
          for (let row = bounds.r1; row <= bounds.r2;
            row += 1) {
            if (ignoreManual && hidden.has(row)) continue;
            if (ignoreFilter && sheet.filter
                && filterHidden(bounds.idx, row)) {
              continue;
            }
            for (let col = bounds.c1; col <= bounds.c2;
              col += 1) {
              const ref = makeRef(row, col);
              if (isRange && ignoreNested
                  && nestedAggregate(bounds.idx, ref)) {
                continue;
              }
              try {
                entries.push([this.cellValue(
                  bounds.idx, ref), false]);
              } catch (err) {
                if (!(err instanceof CellError)) throw err;
                if (ignoreErrors || fn === 2) continue;
                if (fn === 3) {
                  entries.push([err, false]);
                  continue;
                }
                throw err;
              }
            }
          }
          continue;
        }
        let value;
        try {
          if (ignoreErrors) {
            this.tolerant += 1;
            try {
              value = this.node(node, sheetIdx);
            } finally {
              this.tolerant -= 1;
            }
          } else {
            value = this.node(node, sheetIdx);
          }
        } catch (err) {
          if (ignoreErrors
              && err instanceof CellError) continue;
          throw err;
        }
        if (value instanceof LambdaValue) {
          throw new CellError('#CALC!');
        }
        if (Array.isArray(value)) {
          if (name === 'SUBTOTAL') {
            throw new CellError('#VALUE!');
          }
          for (const item of value) {
            if (item instanceof CellError) {
              if (ignoreErrors || fn === 2) continue;
              if (fn === 3) {
                entries.push([item, false]);
                continue;
              }
              throw item;
            }
            entries.push([item, false]);
          }
        } else {
          entries.push([value, true]);
        }
      }
      return entries;
    };
    const aggregateValue = (fn, entries, k) => {
      const entryNumber = ([value, direct]) => {
        if (value instanceof CellError) return null;
        if (direct) {
          if (typeof value === 'boolean') {
            return value ? 1 : 0;
          }
          if (value instanceof Date) return aNumber(value);
        }
        return aggNumber(value);
      };
      if (fn === 3) {
        // P51B87-F: as plain COUNTA, a "" formula cell counts.
        return entries.filter(([value]) => value !== null
          && value !== undefined).length;
      }
      const nums = entries.map(entryNumber)
        .filter((v) => v !== null);
      if (fn === 2) return nums.length;
      const total = nums.reduce((a, b) => a + b, 0);
      if (fn === 9) return guard(total);
      if (fn === 1) {
        if (!nums.length) throw new CellError('#DIV/0!');
        return guard(total / nums.length);
      }
      if (fn === 4 || fn === 5) {
        if (!nums.length) return 0;
        return fn === 4 ? Math.max(...nums)
          : Math.min(...nums);
      }
      if (fn === 6) {
        let result = 1;
        for (const value of nums) {
          result = guard(result * value);
        }
        return nums.length ? result : 0;
      }
      if ([7, 8, 10, 11].includes(fn)) {
        const sample = fn === 7 || fn === 10;
        if (nums.length < (sample ? 2 : 1)) {
          throw new CellError('#DIV/0!');
        }
        const mean = total / nums.length;
        const variance = nums.reduce(
          (a, v) => a + (v - mean) ** 2, 0)
          / (sample ? nums.length - 1 : nums.length);
        return guard(fn === 7 || fn === 8
          ? Math.sqrt(variance) : variance);
      }
      if (fn === 12) {
        if (!nums.length) throw new CellError('#NUM!');
        const ordered = [...nums].sort((a, b) => a - b);
        const middle = Math.floor(ordered.length / 2);
        if (ordered.length % 2) return ordered[middle];
        return guard((ordered[middle - 1]
          + ordered[middle]) / 2);
      }
      if (fn === 13) {
        const counts = new Map();
        for (const value of nums) {
          counts.set(value, (counts.get(value) || 0) + 1);
        }
        const best = Math.max(0, ...counts.values());
        if (best < 2) throw new CellError('#N/A');
        return nums.find((v) => counts.get(v) === best);
      }
      const ordered = [...nums].sort((a, b) => a - b);
      if (fn === 14 || fn === 15) {
        const pick = Math.trunc(k);
        if (pick < 1 || pick > ordered.length) {
          throw new CellError('#NUM!');
        }
        return fn === 14
          ? ordered[ordered.length - pick]
          : ordered[pick - 1];
      }
      if (fn === 16 || fn === 17) {
        let fraction;
        if (fn === 16) {
          fraction = k;
          if (fraction < 0 || fraction > 1) {
            throw new CellError('#NUM!');
          }
        } else {
          const quart = Math.trunc(k);
          if (quart < 0 || quart > 4) {
            throw new CellError('#NUM!');
          }
          fraction = quart / 4;
        }
        if (!ordered.length) throw new CellError('#NUM!');
        return guard(percentile(ordered, fraction * 100));
      }
      let fraction;
      if (fn === 18) {
        fraction = k;
      } else {
        const quart = Math.trunc(k);
        if (![1, 2, 3].includes(quart)) {
          throw new CellError('#NUM!');
        }
        fraction = quart / 4;
      }
      const rank = fraction * (ordered.length + 1);
      if (!ordered.length || rank < 1
          || rank > ordered.length) {
        throw new CellError('#NUM!');
      }
      const low = Math.floor(rank);
      if (low >= ordered.length) {
        return guard(ordered[ordered.length - 1]);
      }
      return guard(ordered[low - 1]
        + (ordered[low] - ordered[low - 1])
        * (rank - low));
    };
    if (name === 'SUBTOTAL') {
      if (args.length < 2) throw new CellError('#VALUE!');
      let fn = Math.trunc(num(0));
      let ignoreManual;
      if (fn >= 101 && fn <= 111) {
        ignoreManual = true;
        fn -= 100;
      } else if (fn >= 1 && fn <= 11) {
        ignoreManual = false;
      } else {
        throw new CellError('#VALUE!');
      }
      const entries = collect(args.slice(1),
        ignoreManual, true, true, false, fn);
      return aggregateValue(fn, entries, null);
    }
    if (args.length < 3) throw new CellError('#VALUE!');
    const fn = Math.trunc(num(0));
    const options = Math.trunc(num(1));
    if (fn < 1 || fn > 19 || options < 0 || options > 7) {
      throw new CellError('#VALUE!');
    }
    const ignoreNested = [0, 1, 2, 3].includes(options);
    const ignoreHidden = [1, 3, 5, 7].includes(options);
    const ignoreErrors = [2, 3, 6, 7].includes(options);
    let k = null;
    let refArgs = args.slice(2);
    if (fn >= 14) {
      if (args.length !== 4) throw new CellError('#VALUE!');
      k = num(3);
      refArgs = args.slice(2, 3);
    }
    const entries = collect(refArgs, ignoreHidden,
      ignoreHidden, ignoreNested, ignoreErrors, fn);
    return aggregateValue(fn, entries, k);
  }
  p44Call(name, args, sheetIdx) {
    // P44-OFFICE: the database family (DSUM and
    // kin, recorded in P43) and the matrix family
    // (MMULT/MINVERSE/MDETERM/MUNIT) — mirroring
    // Python _p44_call exactly, including where
    // Excel wins over LibreOffice (bad label
    // #VALUE!, DGET several matches #NUM!, spread
    // of too few #DIV/0!, non-square/mismatched
    // matrix #VALUE!, singular inverse #NUM!).
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    if (['MMULT', 'MINVERSE', 'MDETERM', 'MUNIT']
      .includes(name)) {
      if (name === 'MUNIT') {
        arity(1);
        const size = Math.trunc(toNumber(
          this.scalar(args[0], sheetIdx)));
        if (size < 1 || size * size > MAX_RANGE_CELLS) {
          throw new CellError('#VALUE!');
        }
        return arrayFromGrid(Array.from(
          { length: size }, (_, r) => Array.from(
            { length: size }, (_, c) => (r === c ? 1 : 0))));
      }
      const matrix = (node) => this.grid(node, sheetIdx)
        .map((row) => row.map((value) => {
          if (typeof value === 'boolean'
              || typeof value === 'number'
              || value instanceof Date) {
            return aNumber(value);
          }
          // Text (numeric text too) and blanks are
          // #VALUE! (verified); an error cell
          // already raised its own code in grid().
          throw new CellError('#VALUE!');
        }));
      if (name === 'MMULT') {
        arity(2);
        const left = matrix(args[0]);
        const right = matrix(args[1]);
        if (left[0].length !== right.length) {
          throw new CellError('#VALUE!');
        }
        return arrayFromGrid(left.map((row) => right[0]
          .map((_, c) => guard(row.reduce(
            (sum, v, k) => sum + v * right[k][c], 0)))));
      }
      arity(1);
      const grid = matrix(args[0]);
      const size = grid.length;
      if (grid.some((row) => row.length !== size)) {
        throw new CellError('#VALUE!');
      }
      // Gauss-Jordan with partial pivoting, the
      // same steps as the Python twin.
      const scale = Math.max(0, ...grid.flat()
        .map((v) => Math.abs(v)));
      const work = grid.map((row, r) => [...row,
        ...Array.from({ length: size },
          (_, c) => (r === c ? 1 : 0))]);
      let determinant = 1;
      for (let col = 0; col < size; col += 1) {
        let pivot = col;
        for (let r = col + 1; r < size; r += 1) {
          if (Math.abs(work[r][col])
              > Math.abs(work[pivot][col])) pivot = r;
        }
        if (Math.abs(work[pivot][col]) <= 1e-12 * scale) {
          if (name === 'MDETERM') return 0;
          throw new CellError('#NUM!');
        }
        if (pivot !== col) {
          [work[col], work[pivot]] = [work[pivot], work[col]];
          determinant = -determinant;
        }
        const head = work[col][col];
        determinant *= head;
        work[col] = work[col].map((v) => v / head);
        for (let r = 0; r < size; r += 1) {
          if (r !== col && work[r][col] !== 0) {
            const factor = work[r][col];
            work[r] = work[r].map(
              (v, i) => v - factor * work[col][i]);
          }
        }
      }
      if (name === 'MDETERM') return guard(determinant);
      return arrayFromGrid(work.map(
        (row) => row.slice(size).map((v) => guard(v))));
    }
    // ---- database family ----
    arity(3);
    const readGrid = (node) => {
      // Cell errors ride as their CellError so an
      // error in a column nobody reads never
      // poisons the answer (verified).
      let bounds;
      try {
        bounds = this.refBounds(node, sheetIdx);
      } catch (err) {
        if (!(err instanceof CellError)
            || err.code !== '#VALUE!') throw err;
        return [this.grid(node, sheetIdx), null];
      }
      const { idx, r1, c1, r2, c2 } = bounds;
      const grid = [];
      for (let r = r1; r <= r2; r += 1) {
        const row = [];
        for (let c = c1; c <= c2; c += 1) {
          try {
            row.push(this.cellValue(idx, makeRef(r, c)));
          } catch (err) {
            if (!(err instanceof CellError)) throw err;
            row.push(err);
          }
        }
        grid.push(row);
      }
      return [grid, bounds];
    };
    const labelKey = (value) => {
      if (typeof value === 'string') {
        return `text:${value.trim().toLowerCase()}`;
      }
      if (typeof value === 'boolean') return `bool:${value}`;
      if (typeof value === 'number') return `number:${value}`;
      if (value instanceof Date) {
        return `date:${value.getTime()}`;
      }
      return null;
    };
    const [database, dbBounds] = readGrid(args[0]);
    const [criteria, critBounds] = readGrid(args[2]);
    if (!database.length || !database[0].length
        || !criteria.length || !criteria[0].length) {
      throw new CellError('#VALUE!');
    }
    const headers = database[0];
    const width = headers.length;
    const fieldValue = this.scalar(args[1], sheetIdx);
    let field;
    if (fieldValue === MISSING) {
      if (!['DCOUNT', 'DCOUNTA'].includes(name)) {
        throw new CellError('#VALUE!');
      }
      field = null;
    } else if (typeof fieldValue === 'boolean'
        || typeof fieldValue === 'number') {
      field = Math.trunc(fieldValue === true ? 1
        : fieldValue === false ? 0 : fieldValue) - 1;
      if (field < 0 || field >= width) {
        throw new CellError('#VALUE!');
      }
    } else if (typeof fieldValue === 'string') {
      const wanted = labelKey(fieldValue);
      field = headers.findIndex(
        (header) => labelKey(header) === wanted);
      if (field < 0) throw new CellError('#VALUE!');
    } else {
      throw new CellError('#VALUE!');
    }
    const critColumns = criteria[0].map((header) => {
      const key = labelKey(header);
      const match = headers.findIndex(
        (dbHeader) => key !== null
          && labelKey(dbHeader) === key);
      return match < 0 ? null : match;
    });
    const shiftRef = (ref, delta) => {
      const parsed = REF_RE.exec(ref);
      if (!parsed || parsed[3] === '$') return ref;
      const row = Number(parsed[4]) + delta;
      if (row < 1 || row > MAX_ROWS) {
        throw new CellError('#REF!');
      }
      return `${parsed[1]}${parsed[2]}${row}`;
    };
    const shifted = (node, delta) => {
      if (Array.isArray(node)) {
        return node.map((item) => shifted(item, delta));
      }
      if (node && typeof node === 'object') {
        if (node.k === 'ref' || node.k === 'spill') {
          return { ...node, ref: shiftRef(node.ref, delta) };
        }
        if (node.k === 'range') {
          return { ...node, a: shiftRef(node.a, delta),
            b: shiftRef(node.b, delta) };
        }
        return Object.fromEntries(Object.entries(node)
          .map(([k, v]) => [k, shifted(v, delta)]));
      }
      return node;
    };
    const computedTest = (rowIndex, colIndex, recordRow) => {
      if (!critBounds || !dbBounds) {
        throw new CellError('#VALUE!');
      }
      const cell = this.wb.sheets[critBounds.idx]
        .cells[makeRef(critBounds.r1 + rowIndex,
          critBounds.c1 + colIndex)];
      const raw = cell ? (cell.v || '') : '';
      if (!raw.startsWith('=')) {
        throw new CellError('#VALUE!');
      }
      const delta = recordRow - (dbBounds.r1 + 1);
      let value = this.node(
        shifted(parseFormula(raw), delta), critBounds.idx);
      if (Array.isArray(value)) {
        if (value.length !== 1) {
          throw new CellError('#VALUE!');
        }
        value = value[0];
      }
      return toBool(value);
    };
    const critRows = criteria.length > 1
      ? criteria.slice(1)
      : [[...Array(criteria[0].length)].map(() => null)];
    const matching = [];
    database.slice(1).forEach((record, recordIndex) => {
      const recordRow = dbBounds
        ? dbBounds.r1 + 1 + recordIndex : recordIndex + 2;
      for (let rowIndex = 1; rowIndex <= critRows.length;
          rowIndex += 1) {
        const critRow = critRows[rowIndex - 1];
        let ok = true;
        for (let j = 0; j < critRow.length; j += 1) {
          const critValue = critRow[j];
          if (critValue === null || critValue === undefined
              || critValue === '') continue;
          const column = critColumns[j];
          if (column === null) {
            if (!computedTest(rowIndex, j, recordRow)) {
              ok = false;
              break;
            }
            continue;
          }
          if (critValue instanceof CellError) throw critValue;
          const cell = record[column];
          if (cell instanceof CellError) throw cell;
          if (!criteriaMatch(cell, critValue)) {
            ok = false;
            break;
          }
        }
        if (ok) {
          matching.push(record);
          break;
        }
      }
    });
    if (name === 'DGET') {
      if (!matching.length) throw new CellError('#VALUE!');
      if (matching.length > 1) throw new CellError('#NUM!');
      const value = matching[0][field];
      if (value instanceof CellError) throw value;
      return value === null || value === undefined ? 0 : value;
    }
    if (field === null) return matching.length;
    const values = matching.map((record) => record[field]);
    for (const value of values) {
      if (value instanceof CellError) throw value;
    }
    if (name === 'DCOUNTA') {
      return values.filter(
        (v) => v !== null && v !== undefined && v !== '')
        .length;
    }
    const nums = values.map(aggNumber)
      .filter((v) => v !== null);
    if (name === 'DCOUNT') return nums.length;
    if (name === 'DSUM') {
      return guard(nums.reduce((a, b) => a + b, 0));
    }
    if (name === 'DAVERAGE') {
      if (!nums.length) throw new CellError('#DIV/0!');
      return guard(nums.reduce((a, b) => a + b, 0)
        / nums.length);
    }
    if (name === 'DMAX' || name === 'DMIN') {
      if (!nums.length) return 0;
      return name === 'DMAX'
        ? Math.max(...nums) : Math.min(...nums);
    }
    if (name === 'DPRODUCT') {
      if (!nums.length) return 0;
      return guard(nums.reduce((a, v) => guard(a * v), 1));
    }
    const sample = name === 'DSTDEV' || name === 'DVAR';
    if (nums.length < (sample ? 2 : 1)) {
      throw new CellError('#DIV/0!');
    }
    const mean = nums.reduce((a, b) => a + b, 0) / nums.length;
    const variance = nums.reduce(
      (a, v) => a + (v - mean) ** 2, 0)
      / (sample ? nums.length - 1 : nums.length);
    return guard(name.startsWith('DSTDEV')
      ? Math.sqrt(variance) : variance);
  }
  p45Call(name, args, sheetIdx) {
    // P45-OFFICE: the engineering conversions
    // recorded in P44 — base conversions, CONVERT,
    // COMPLEX and the IM* family, mirroring Python
    // _p45_call exactly, including where Excel wins
    // over LibreOffice (#NUM!/#N/A codes, exact
    // CONVERT factors, a complex coefficient of 1
    // omitted). IMQUOTIENT/IMCOTH calculate in
    // Sangam only (#NAME? in Excel/LibreOffice).
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    if (Object.hasOwn(BASE_CONVERSIONS, name)) {
      const [src, dst] = BASE_CONVERSIONS[name];
      arity(1, dst !== 'DEC' ? 2 : 1);
      let places = null;
      if (args.length === 2) {
        const rawPlaces = scalar(1);
        if (rawPlaces !== MISSING) {
          if (typeof rawPlaces === 'boolean') {
            throw new CellError('#NUM!');
          }
          places = Math.trunc(toNumber(rawPlaces));
          if (places < 1 || places > 10) {
            throw new CellError('#NUM!');
          }
        }
      }
      let value;
      if (src === 'DEC') {
        value = Math.trunc(toNumber(scalar(0)));
      } else {
        const raw = scalar(0);
        let text;
        if (typeof raw === 'boolean') {
          text = raw ? '1' : '0';
        } else if (typeof raw === 'number') {
          if (raw < 0 || Math.trunc(raw) !== raw) {
            throw new CellError('#NUM!');
          }
          text = String(raw);
        } else if (typeof raw === 'string') {
          text = raw;
        } else if (raw === null || raw === undefined
            || raw === MISSING) {
          text = '';
        } else {
          throw new CellError('#NUM!');
        }
        const [base, width] = BASE_WIDTHS[src];
        const digits = '0123456789ABCDEF'.slice(0, base);
        if (text.length > 10
            || ![...text.toUpperCase()]
              .every((ch) => digits.includes(ch))) {
          throw new CellError('#NUM!');
        }
        const unsigned = text
          ? parseInt(text, base) : 0;
        value = unsigned >= 2 ** (width - 1)
          ? unsigned - 2 ** width : unsigned;
      }
      if (dst === 'DEC') return value;
      const [base, width] = BASE_WIDTHS[dst];
      const low = -(2 ** (width - 1));
      const high = 2 ** (width - 1) - 1;
      if (value < low || value > high) {
        throw new CellError('#NUM!');
      }
      if (value < 0) {
        // Full 10-character two's complement; places
        // validated above but ignored (verified).
        return (value + 2 ** width).toString(base)
          .toUpperCase().padStart(10, '0');
      }
      let out = value.toString(base).toUpperCase();
      if (places !== null) {
        if (places < out.length) {
          throw new CellError('#NUM!');
        }
        out = out.padStart(places, '0');
      }
      return out;
    }
    if (name === 'CONVERT') {
      arity(3);
      const number = toNumber(scalar(0));
      const units = [1, 2].map((i) => {
        const raw = scalar(i);
        if (typeof raw !== 'string') {
          throw new CellError('#N/A');
        }
        return convertUnit(raw);
      });
      const [[fromGroup, fromFactor],
        [toGroup, toFactor]] = units;
      if (fromGroup !== toGroup) {
        throw new CellError('#N/A');
      }
      if (fromGroup === 'temperature') {
        return guard(convertTemperature(
          number, units[0], units[1]));
      }
      return guard(number * fromFactor / toFactor);
    }
    if (name === 'COMPLEX') {
      arity(2, 3);
      const real = toNumber(scalar(0));
      const imag = toNumber(scalar(1));
      let suffix = 'i';
      if (args.length === 3) {
        const raw = scalar(2);
        if (raw !== MISSING) {
          if (raw !== 'i' && raw !== 'j') {
            throw new CellError('#VALUE!');
          }
          suffix = raw;
        }
      }
      return complexText(real, imag, suffix);
    }
    const complexArg = (i) => parseComplex(scalar(i));
    if (name === 'IMSUM' || name === 'IMPRODUCT') {
      if (!args.length) throw new CellError('#VALUE!');
      const parts = args.map((_, i) => complexArg(i));
      const suffix = (parts.find((p) => p[2]) || [])[2]
        || 'i';
      let real;
      let imag;
      if (name === 'IMSUM') {
        real = parts.reduce((sum, p) => sum + p[0], 0);
        imag = parts.reduce((sum, p) => sum + p[1], 0);
      } else {
        real = 1;
        imag = 0;
        for (const [r, i] of parts) {
          [real, imag] = [real * r - imag * i,
            real * i + imag * r];
        }
      }
      return complexResult(real, imag, suffix);
    }
    if (['IMSUB', 'IMDIV', 'IMQUOTIENT'].includes(name)) {
      arity(2);
      const [a, b, suffixA] = complexArg(0);
      const [c, d, suffixB] = complexArg(1);
      const suffix = suffixA || suffixB || 'i';
      if (name === 'IMSUB') {
        return complexResult(a - c, b - d, suffix);
      }
      return complexResult(
        ...complexDivide(a, b, c, d), suffix);
    }
    if (name === 'IMPOWER') {
      arity(2);
      const [a, b, suffix0] = complexArg(0);
      const suffix = suffix0 || 'i';
      const power = toNumber(scalar(1));
      if (a === 0 && b === 0) {
        if (power <= 0) throw new CellError('#NUM!');
        return complexResult(0, 0, suffix);
      }
      const radius = Math.hypot(a, b) ** power;
      const angle = power * Math.atan2(b, a);
      return complexResult(
        radius * Math.cos(angle),
        radius * Math.sin(angle), suffix);
    }
    arity(1);
    const [a, b, suffix0] = complexArg(0);
    const suffix = suffix0 || 'i';
    if (name === 'IMABS') return guard(Math.hypot(a, b));
    if (name === 'IMREAL') return guard(a);
    if (name === 'IMAGINARY') return guard(b);
    if (name === 'IMARGUMENT') {
      if (a === 0 && b === 0) {
        throw new CellError('#NUM!');
      }
      return Math.atan2(b, a);
    }
    if (name === 'IMCONJUGATE') {
      return complexResult(a, -b, suffix);
    }
    if (name === 'IMEXP') {
      const scale = Math.exp(a);
      return complexResult(
        scale * Math.cos(b), scale * Math.sin(b),
        suffix);
    }
    if (['IMLN', 'IMLOG10', 'IMLOG2'].includes(name)) {
      if (a === 0 && b === 0) {
        throw new CellError('#NUM!');
      }
      const radius = Math.hypot(a, b);
      const angle = Math.atan2(b, a);
      if (name === 'IMLN') {
        return complexResult(
          Math.log(radius), angle, suffix);
      }
      if (name === 'IMLOG10') {
        return complexResult(
          Math.log10(radius), angle / Math.log(10),
          suffix);
      }
      return complexResult(
        Math.log2(radius), angle / Math.log(2), suffix);
    }
    if (name === 'IMSQRT') {
      const radius = Math.hypot(a, b);
      const real = Math.sqrt((radius + a) / 2);
      let imag = Math.sqrt((radius - a) / 2);
      if (b < 0) imag = -imag;
      return complexResult(real, imag, suffix);
    }
    const pair = (kind) => {
      if (kind === 'sin') {
        return [Math.sin(a) * Math.cosh(b),
          Math.cos(a) * Math.sinh(b)];
      }
      if (kind === 'cos') {
        return [Math.cos(a) * Math.cosh(b),
          -Math.sin(a) * Math.sinh(b)];
      }
      if (kind === 'sinh') {
        return [Math.sinh(a) * Math.cos(b),
          Math.cosh(a) * Math.sin(b)];
      }
      return [Math.cosh(a) * Math.cos(b),
        Math.sinh(a) * Math.sin(b)];
    };
    const shapes = {
      IMSIN: ['sin', null], IMCOS: ['cos', null],
      IMSINH: ['sinh', null], IMCOSH: ['cosh', null],
      IMTAN: ['sin', 'cos'], IMCOT: ['cos', 'sin'],
      IMSEC: [null, 'cos'], IMCSC: [null, 'sin'],
      IMSECH: [null, 'cosh'], IMCSCH: [null, 'sinh'],
      IMCOTH: ['cosh', 'sinh'],
    };
    const [top, bottom] = shapes[name];
    if (bottom === null) {
      const [real, imag] = pair(top);
      return complexResult(real, imag, suffix);
    }
    const [numR, numI] = top === null ? [1, 0] : pair(top);
    const [denR, denI] = pair(bottom);
    return complexResult(
      ...complexDivide(numR, numI, denR, denI), suffix);
  }
  p46Call(name, args, sheetIdx) {
    // P46-OFFICE: the recorded tail — SUMX2MY2/
    // SUMX2PY2/SUMXMY2, RANDARRAY and ARRAYTOTEXT/
    // VALUETOTEXT/NUMBERVALUE, mirroring Python
    // _p46_call exactly, including where Excel wins
    // over LibreOffice (NUMBERVALUE empty text is
    // 0, only a separator's first character counts,
    // omitted separators are "." and ","). SUMX*
    // ride bare in files; NUMBERVALUE rides _xlfn.
    // in XLSX and bare in ODS; RANDARRAY
    // (_xlfn._xlws.) and ARRAYTOTEXT/VALUETOTEXT
    // (_xlfn.) are preserved under those spellings
    // in ODS, where LibreOffice 24.2 reads them
    // #NAME? and the export note names them.
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    if (['SUMX2MY2', 'SUMX2PY2', 'SUMXMY2'].includes(name)) {
      arity(2);
      const grids = args.map((a) => this.grid(a, sheetIdx));
      const rows = grids[0].length;
      const cols = grids[0][0].length;
      if (grids[1].length !== rows
          || grids[1][0].length !== cols) {
        throw new CellError('#VALUE!');
      }
      const element = (value) => (value instanceof Date
        ? aNumber(value) : toNumber(value));
      let total = 0;
      for (let r = 0; r < rows; r += 1) {
        for (let c = 0; c < cols; c += 1) {
          const x = element(grids[0][r][c]);
          const y = element(grids[1][r][c]);
          if (name === 'SUMX2MY2') total += x * x - y * y;
          else if (name === 'SUMX2PY2') total += x * x + y * y;
          else total += (x - y) * (x - y);
        }
      }
      return guard(total);
    }
    if (name === 'RANDARRAY') {
      // Volatile, honestly, like RAND (P37-OFFICE).
      arity(0, 5);
      const dimension = (i) => {
        if (i >= args.length) return 1;
        const raw = scalar(i);
        if (raw === MISSING) return 1;
        if (raw === null || raw === undefined) {
          throw new CellError('#CALC!');
        }
        return Math.trunc(toNumber(raw));
      };
      const rows = dimension(0);
      const cols = dimension(1);
      if (rows < 1 || cols < 1) {
        throw new CellError('#CALC!');
      }
      if (rows * cols > MAX_RANGE_CELLS) {
        throw new CellError('#VALUE!');
      }
      const bound = (i, fallback) => {
        if (i >= args.length) return fallback;
        const raw = scalar(i);
        if (raw === MISSING || raw === null
            || raw === undefined) return fallback;
        return toNumber(raw);
      };
      const low = bound(2, 0);
      const high = bound(3, 1);
      let whole = false;
      if (args.length === 5) {
        const raw = scalar(4);
        if (raw !== MISSING && raw !== null
            && raw !== undefined) whole = toBool(raw);
      }
      if (low > high) throw new CellError('#VALUE!');
      if (whole && (Math.trunc(low) !== low
          || Math.trunc(high) !== high)) {
        throw new CellError('#VALUE!');
      }
      const values = Array.from(
        { length: rows * cols }, () => (whole
          ? low + Math.floor(
            Math.random() * (high - low + 1))
          : guard(low + Math.random() * (high - low))));
      return makeArray(values, rows, cols);
    }
    if (name === 'ARRAYTOTEXT' || name === 'VALUETOTEXT') {
      arity(1, 2);
      let fmt = 0;
      if (args.length === 2) {
        const raw = scalar(1);
        if (raw !== MISSING && raw !== null
            && raw !== undefined) {
          fmt = Math.trunc(toNumber(raw));
        }
        if (fmt !== 0 && fmt !== 1) {
          throw new CellError('#VALUE!');
        }
      }
      const render = (value) => {
        // Errors render as their code text, as in
        // Excel — they never propagate here.
        if (value instanceof CellError) return value.code;
        if (value instanceof LambdaValue) {
          throw new CellError('#CALC!');
        }
        if (value === OMITTED) {
          throw new CellError('#VALUE!');
        }
        if (value === null || value === undefined
            || value === MISSING) return '';
        if (typeof value === 'boolean') {
          return value ? 'TRUE' : 'FALSE';
        }
        if (value instanceof Date) {
          return complexNumberText(aNumber(value));
        }
        if (typeof value === 'number') {
          return complexNumberText(value);
        }
        const text = String(value);
        return fmt === 1
          ? `"${text.replaceAll('"', '""')}"` : text;
      };
      // Tolerant evaluation: error cells ride as
      // elements so they can render as text.
      this.tolerant += 1;
      let value;
      try {
        try {
          value = this.node(args[0], sheetIdx);
        } catch (err) {
          if (!(err instanceof CellError)) throw err;
          value = err;
        }
      } finally {
        this.tolerant -= 1;
      }
      if (name === 'VALUETOTEXT') {
        if (Array.isArray(value)) {
          const rendered = value.map(render);
          return value.rows !== undefined
            ? makeArray(rendered, value.rows, value.cols)
            : makeArray(rendered, 1, rendered.length);
        }
        return guard(render(value));
      }
      let grid;
      if (Array.isArray(value) && value.rows !== undefined) {
        grid = gridOf(value);
      } else if (Array.isArray(value)) {
        grid = [[...value]];
      } else if (value === null || value === undefined
          || value === MISSING) {
        // A lone blank is #VALUE! in Excel
        // (ARRAYTOTEXT("") is {""} strict).
        throw new CellError('#VALUE!');
      } else {
        grid = [[value]];
      }
      if (fmt === 0) {
        return guard(grid.flat().map(render).join(', '));
      }
      return guard(`{${grid.map(
        (row) => row.map(render).join(',')).join(';')}}`);
    }
    // NUMBERVALUE
    arity(1, 3);
    const separators = [];
    [[1, '.'], [2, ',']].forEach(([i, fallback]) => {
      if (i >= args.length) {
        separators.push(fallback);
        return;
      }
      const raw = scalar(i);
      if (raw === MISSING || raw === null
          || raw === undefined) {
        separators.push(fallback);
      } else if (typeof raw === 'string' && raw) {
        // Only the first character counts (Excel;
        // LibreOffice Err:502).
        separators.push(raw[0]);
      } else {
        throw new CellError('#VALUE!');
      }
    });
    const [decimalSep, groupSep] = separators;
    if (decimalSep === groupSep) {
      throw new CellError('#VALUE!');
    }
    const parse = (value) => {
      if (value instanceof CellError) throw value;
      if (value instanceof LambdaValue) {
        throw new CellError('#CALC!');
      }
      if (value === OMITTED) throw new CellError('#VALUE!');
      if (value === null || value === undefined
          || value === MISSING) return 0;
      if (typeof value === 'boolean'
          || typeof value === 'number'
          || value instanceof Date) {
        // A non-text value passes through (TRUE
        // verified in LibreOffice).
        return value;
      }
      let text = String(value).replaceAll(' ', '');
      if (!text) return 0;
      let percent = 0;
      while (text.endsWith('%')) {
        percent += 1;
        text = text.slice(0, -1);
      }
      if (!text) return 0;
      let sign = 1;
      if (text[0] === '+' || text[0] === '-') {
        sign = text[0] === '-' ? -1 : 1;
        text = text.slice(1);
      }
      let exponent = 0;
      if (!'eE'.includes(decimalSep)
          && !'eE'.includes(groupSep)) {
        const at = text.search(/[eE]/);
        if (at >= 0) {
          const expText = text.slice(at + 1);
          if (!/^[+-]?\d+$/.test(expText)) {
            throw new CellError('#VALUE!');
          }
          exponent = Number(expText);
          text = text.slice(0, at);
        }
      }
      if (text.split(decimalSep).length > 2) {
        throw new CellError('#VALUE!');
      }
      const [wholeRaw, fraction = ''] = text.split(decimalSep);
      if (fraction.includes(groupSep)) {
        throw new CellError('#VALUE!');
      }
      const whole = wholeRaw.replaceAll(groupSep, '');
      if (!whole && !fraction) {
        throw new CellError('#VALUE!');
      }
      if ((whole && !/^\d+$/.test(whole))
          || (fraction && !/^\d+$/.test(fraction))) {
        throw new CellError('#VALUE!');
      }
      const number = Number(
        `${whole || '0'}.${fraction || '0'}e${exponent}`);
      return guard(sign * number / 100 ** percent);
    };
    const value = this.node(args[0], sheetIdx);
    if (Array.isArray(value)) {
      const parsed = value.map(parse);
      return value.rows !== undefined
        ? makeArray(parsed, value.rows, value.cols)
        : makeArray(parsed, 1, parsed.length);
    }
    return parse(value);
  }
  p47Call(name, args, sheetIdx) {
    // P47-OFFICE: BESSELI/J/K/Y, DELTA, GESTEP,
    // FREQUENCY, REPLACE, EXPAND and ENCODEURL,
    // mirroring Python _p47_call exactly. The first
    // eight are pre-2007 and ride bare in files
    // (LibreOffice calculates them, verified);
    // EXPAND rides _xlfn._xlws., preserved in ODS
    // where LibreOffice 24.2 reads it #NAME?
    // (verified); ENCODEURL rides _xlfn. in XLSX
    // and COM.MICROSOFT. in ODS, calculating in
    // LibreOffice both ways (verified). Bessel
    // values are the accurate series values;
    // LibreOffice/Excel BESSELK differs by about
    // 1e-8 relative (their approximation).
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => {
      const value = scalar(i);
      return value instanceof Date
        ? aNumber(value) : toNumber(value);
    };
    if (['BESSELI', 'BESSELJ', 'BESSELK', 'BESSELY']
      .includes(name)) {
      arity(2);
      const x = num(0);
      const order = Math.trunc(num(1));
      if (order < 0) throw new CellError('#NUM!');
      const kind = name.slice(-1);
      if ((kind === 'K' || kind === 'Y') && x <= 0) {
        throw new CellError('#NUM!');
      }
      return guard(besselValue(kind, x, order));
    }
    if (name === 'DELTA' || name === 'GESTEP') {
      arity(1, 2);
      const value = num(0);
      const other = args.length === 2 ? num(1) : 0;
      if (name === 'DELTA') return value === other ? 1 : 0;
      return value >= other ? 1 : 0;
    }
    if (name === 'FREQUENCY') {
      arity(2);
      const readings = (arg) => {
        // A range/array reads element by element
        // (text and blanks ignored, booleans count);
        // a scalar must be a number (verified).
        const value = this.node(arg, sheetIdx);
        if (Array.isArray(value)) {
          const out = [];
          for (const item of value) {
            if (item instanceof CellError) throw item;
            if (typeof item === 'boolean') {
              out.push(item ? 1 : 0);
            } else if (typeof item === 'number') {
              out.push(item);
            } else if (item instanceof Date) {
              out.push(aNumber(item));
            }
          }
          return out;
        }
        if (typeof value === 'boolean') {
          return [value ? 1 : 0];
        }
        if (typeof value === 'number') return [value];
        if (value instanceof Date) return [aNumber(value)];
        throw new CellError('#VALUE!');
      };
      const data = readings(args[0]);
      const bins = readings(args[1]).sort((a, b) => a - b);
      const counts = [];
      let counted = 0;
      for (const edge of bins) {
        const upto = data.filter((v) => v <= edge).length;
        counts.push(upto - counted);
        counted = upto;
      }
      counts.push(data.length - counted);
      return makeArray(counts, counts.length, 1);
    }
    if (name === 'REPLACE') {
      arity(4);
      const text = valueToText(scalar(0));
      const start = Math.trunc(num(1));
      const count = Math.trunc(num(2));
      if (start < 1 || count < 0) {
        throw new CellError('#VALUE!');
      }
      const inserted = valueToText(scalar(3));
      return guard(text.slice(0, start - 1) + inserted
        + text.slice(start - 1 + count));
    }
    if (name === 'EXPAND') {
      arity(2, 4);
      const grid = this.grid(args[0], sheetIdx);
      const curRows = grid.length;
      const curCols = curRows ? grid[0].length : 0;
      const dimension = (i, current) => {
        if (i >= args.length) return current;
        const raw = scalar(i);
        if (raw === MISSING) return current;
        return Math.trunc(toNumber(raw));
      };
      const rows = dimension(1, curRows);
      const cols = dimension(2, curCols);
      if (rows < curRows || cols < curCols
          || rows * cols > MAX_RANGE_CELLS) {
        throw new CellError('#VALUE!');
      }
      let pad = new CellError('#N/A');
      if (args.length === 4) {
        let raw;
        try {
          raw = this.node(args[3], sheetIdx);
        } catch (err) {
          if (!(err instanceof CellError)) throw err;
          raw = err;
        }
        if (Array.isArray(raw)) {
          if (raw.length !== 1) {
            throw new CellError('#VALUE!');
          }
          [raw] = raw;
        }
        if (raw instanceof LambdaValue) {
          throw new CellError('#CALC!');
        }
        if (raw !== MISSING) pad = raw;
      }
      const out = [];
      for (let r = 0; r < rows; r += 1) {
        for (let c = 0; c < cols; c += 1) {
          out.push(r < curRows && c < curCols
            ? grid[r][c] : pad);
        }
      }
      return makeArray(out, rows, cols);
    }
    // ENCODEURL
    arity(1);
    const encode = (value) => {
      if (value instanceof CellError) throw value;
      const text = valueToText(value);
      const safe = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
        + 'abcdefghijklmnopqrstuvwxyz0123456789-_.~';
      let out = '';
      for (const byte of new TextEncoder().encode(text)) {
        const ch = String.fromCharCode(byte);
        out += safe.includes(ch)
          ? ch
          : `%${byte.toString(16).toUpperCase()
            .padStart(2, '0')}`;
      }
      return guard(out);
    };
    const value = this.node(args[0], sheetIdx);
    if (Array.isArray(value)) {
      const encoded = value.map(encode);
      return value.rows !== undefined
        ? makeArray(encoded, value.rows, value.cols)
        : makeArray(encoded, 1, encoded.length);
    }
    return encode(value);
  }
  p48Call(name, args, sheetIdx) {
    // P48-OFFICE: the reference-inspection family,
    // mirroring Python _p48_call exactly. HYPERLINK
    // and AREAS ride bare in files; ISFORMULA,
    // FORMULATEXT, SHEET and SHEETS ride _xlfn. in
    // XLSX (bare reads #NAME? in LibreOffice,
    // verified), bare in ODS except FORMULATEXT,
    // whose native ODS spelling is FORMULA
    // (verified both ways). CELL joined in P51B89-F (honest answers only);
    // INFO stays #NAME? (no faked platform identity).
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    const bounds = () => {
      try {
        return this.refBounds(args[0], sheetIdx);
      } catch (err) {
        if (err instanceof CellError
            && (err.code === '#VALUE!'
              || err.code === '#NAME?')) return null;
        throw err;
      }
    };
    if (name === 'HYPERLINK') {
      arity(1, 2);
      const link = valueToText(this.scalar(args[0], sheetIdx));
      if (args.length === 2) {
        return guard(valueToText(
          this.scalar(args[1], sheetIdx)));
      }
      return guard(link);
    }
    if (name === 'ISFORMULA' || name === 'FORMULATEXT') {
      arity(1);
      const found = bounds();
      if (found === null) {
        if (name === 'ISFORMULA') return false;
        throw new CellError('#N/A');
      }
      const { idx, r1, c1, r2, c2 } = found;
      if (r1 !== r2 || c1 !== c2) {
        if (name === 'ISFORMULA') return false;
        throw new CellError('#VALUE!');
      }
      const cell = this.wb.sheets[idx].cells[makeRef(r1, c1)];
      const raw = cell ? cell.v : '';
      if (typeof raw !== 'string' || !raw.startsWith('=')) {
        if (name === 'ISFORMULA') return false;
        throw new CellError('#N/A');
      }
      return name === 'ISFORMULA' ? true : guard(raw);
    }
    if (name === 'SHEET' || name === 'SHEETS') {
      arity(0, 1);
      if (!args.length) {
        return name === 'SHEET'
          ? sheetIdx + 1 : this.wb.sheets.length;
      }
      const found = bounds();
      if (found !== null) {
        return name === 'SHEET' ? found.idx + 1 : 1;
      }
      if (name === 'SHEET') {
        const value = this.scalar(args[0], sheetIdx);
        if (typeof value === 'string') {
          const at = this.wb.sheets.findIndex(
            (sheet) => sheet.name.toLowerCase()
              === value.toLowerCase());
          if (at >= 0) return at + 1;
          throw new CellError('#N/A');
        }
      }
      throw new CellError('#VALUE!');
    }
    if (name === 'CELL') {
      // P51B89-F: mirroring Python exactly — only
      // answers Sangam truly knows (address/row/col/
      // contents/type/width/format/prefix, honest
      // zeros/empty for protect/color/parentheses/
      // filename); INFO stays #NAME?.
      arity(1, 2);
      const info = valueToText(
        this.scalar(args[0], sheetIdx)).trim().toLowerCase();
      if (!['address', 'row', 'col', 'contents', 'type',
        'width', 'format', 'prefix', 'protect', 'color',
        'parentheses', 'filename'].includes(info)) {
        throw new CellError('#VALUE!');
      }
      let idx; let r1; let c1;
      if (args.length === 2) {
        try {
          ({ idx, r1, c1 } = this.refBounds(args[1], sheetIdx));
        } catch (err) {
          if (err instanceof CellError
              && (err.code === '#VALUE!'
                || err.code === '#NAME?')) {
            throw new CellError('#REF!');
          }
          throw err;
        }
      } else if (this.current) {
        idx = sheetIdx;
        r1 = this.current.row; c1 = this.current.col;
      } else {
        throw new CellError('#VALUE!');
      }
      if (info === 'address') return `$${colToLetters(c1)}$${r1}`;
      if (info === 'row') return r1;
      if (info === 'col') return c1;
      if (info === 'filename') return '';
      if (['protect', 'color', 'parentheses'].includes(info)) return 0;
      const sheet = this.wb.sheets[idx];
      if (info === 'width') {
        const px = (sheet.col_widths || {})[colToLetters(c1)] || 120;
        return Math.floor(px / 7 + 0.5);
      }
      const cell = sheet.cells[makeRef(r1, c1)];
      if (info === 'format') {
        return { number: 'F2', percent: 'P2',
          currency: 'C2' }[cell?.fmt] || 'G';
      }
      let value;
      try {
        value = this.cellValue(idx, makeRef(r1, c1));
      } catch (err) {
        if (info === 'contents') throw err;
        return info === 'type' ? 'v' : '';
      }
      if (value === null || value === undefined) {
        return info === 'contents' ? 0
          : info === 'type' ? 'b' : '';
      }
      if (typeof value === 'string') {
        if (info === 'contents') return guard(value);
        return info === 'type' ? 'l' : "'";
      }
      if (info === 'contents') return value;
      return info === 'type' ? 'v' : '';
    }
    // AREAS (P51B98-F): a union counts its areas, every
    // part still a reference; mirroring Python.
    arity(1);
    const areas = this.areaNodes(args[0], sheetIdx);
    if (areas.length > 1) {
      for (const [areaNode, context] of areas) {
        try {
          this.refBounds(areaNode, context);
        } catch (err) {
          if (err instanceof CellError
              && (err.code === '#VALUE!'
                || err.code === '#NAME?')) {
            throw new CellError('#VALUE!');
          }
          throw err;
        }
      }
      return areas.length;
    }
    if (bounds() === null) throw new CellError('#VALUE!');
    return 1;
  }
  p49Call(name, args, sheetIdx) {
    // P49-OFFICE: the DBCS/width text family,
    // mirroring Python _p49_call exactly. The byte
    // nine and ASC/JIS ride bare in files; BAHTTEXT
    // rides _xlfn. in XLSX and COM.MICROSOFT. in ODS
    // (bare reads #NAME? in LibreOffice, verified);
    // PHONETIC is preserved in ODS, where LibreOffice
    // reads it #NAME? (verified) and the export note
    // names it. INFO stays #NAME? (P48 record).
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    // LibreOffice's byte-width table, extracted
    // whole-BMP by probe: width 2 exactly on these
    // ranges, astral characters count 4, else 1.
    const wide = [[0x1100, 0x11FF], [0x2E80, 0x2FDF],
      [0x2FF0, 0x31EF], [0x3200, 0x4DBF],
      [0x4E00, 0xA4CF], [0xAC00, 0xD7AF],
      [0xE000, 0xFAFF], [0xFE30, 0xFE4F],
      [0xFF00, 0xFFEF]];
    const width = (char) => {
      const code = char.codePointAt(0);
      if (code > 0xFFFF) return 4;
      return wide.some(([lo, hi]) => lo <= code
        && code <= hi) ? 2 : 1;
    };
    const byteLen = (text) => [...text].reduce(
      (sum, char) => sum + width(char), 0);
    const byteSlice = (text, start, end) => {
      // Bytes [start, end); a character only half
      // inside reads as one space (verified).
      let out = '';
      let offset = 0;
      for (const char of text) {
        const size = width(char);
        if (offset >= start && offset + size <= end) {
          out += char;
        } else if (offset < end
          && offset + size > start) {
          out += ' ';
        }
        offset += size;
      }
      return out;
    };
    if (name === 'LENB') {
      arity(1);
      return byteLen(valueToText(scalar(0)));
    }
    if (name === 'LEFTB' || name === 'RIGHTB') {
      arity(1, 2);
      const text = valueToText(scalar(0));
      const count = args.length === 2
        ? Math.trunc(num(1)) : 1;
      if (count < 0) throw new CellError('#VALUE!');
      if (name === 'LEFTB') {
        return guard(byteSlice(text, 0, count));
      }
      return guard(byteSlice(
        text, byteLen(text) - count, byteLen(text)));
    }
    if (name === 'MIDB') {
      arity(3);
      const text = valueToText(scalar(0));
      const start = Math.trunc(num(1));
      const count = Math.trunc(num(2));
      if (start < 1 || count < 0) {
        throw new CellError('#VALUE!');
      }
      return guard(byteSlice(
        text, start - 1, start - 1 + count));
    }
    if (name === 'FINDB' || name === 'SEARCHB') {
      arity(2, 3);
      const needle = valueToText(scalar(0));
      const haystack = valueToText(scalar(1));
      const start = args.length === 3
        ? Math.trunc(num(2)) : 1;
      if (start < 1 || start > byteLen(haystack) + 1) {
        throw new CellError('#VALUE!');
      }
      if (!needle) {
        // Excel FIND/SEARCH of "" is the start
        // position; LibreOffice FINDB("") is #VALUE!
        // (verified) — Excel kept.
        return start;
      }
      const chars = [...haystack];
      let offset = 0;
      for (let index = 0; index < chars.length;
        index += 1) {
        if (offset >= start - 1) {
          const rest = chars.slice(index).join('');
          const hit = name === 'FINDB'
            ? rest.startsWith(needle)
            : new RegExp(
              `^(?:${wildcardRegex(needle)})`, 'is')
              .test(rest);
          if (hit) return offset + 1;
        }
        offset += width(chars[index]);
      }
      throw new CellError('#VALUE!');
    }
    if (name === 'REPLACEB') {
      arity(4);
      const text = valueToText(scalar(0));
      const start = Math.trunc(num(1));
      const count = Math.trunc(num(2));
      if (start < 1 || count < 0) {
        throw new CellError('#VALUE!');
      }
      const fresh = valueToText(scalar(3));
      // A start past the end appends, as REPLACE
      // does here; LibreOffice REPLACEB errors there
      // (verified) — Excel kept.
      return guard(byteSlice(text, 0, start - 1) + fresh
        + byteSlice(text, start - 1 + count,
          byteLen(text)));
    }
    // Half-width katakana FF61-FF9F and their
    // full-width forms, in codepoint order.
    const half = '｡｢｣､･ｦｧｨｩｪｫｬｭｮｯｰ'
      + 'ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄ'
      + 'ﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖ'
      + 'ﾗﾘﾙﾚﾛﾜﾝﾞﾟ';
    const full = '。「」、・ヲァィゥェォャュョッー'
      + 'アイウエオカキクケコサシスセソタチツテト'
      + 'ナニヌネノハヒフヘホマミムメモヤユヨ'
      + 'ラリルレロワン゛゜';
    const toFull = new Map([...half].map(
      (char, i) => [char, [...full][i]]));
    const toHalf = new Map([...toFull].map(
      ([k, v]) => [v, k]));
    // Voiced kana have no single half-width form:
    // ASC writes the base plus ﾞ/ﾟ (verified).
    const voiced = {
      'ガ': 'ｶﾞ', 'ギ': 'ｷﾞ', 'グ': 'ｸﾞ', 'ゲ': 'ｹﾞ',
      'ゴ': 'ｺﾞ', 'ザ': 'ｻﾞ', 'ジ': 'ｼﾞ', 'ズ': 'ｽﾞ',
      'ゼ': 'ｾﾞ', 'ゾ': 'ｿﾞ', 'ダ': 'ﾀﾞ', 'ヂ': 'ﾁﾞ',
      'ヅ': 'ﾂﾞ', 'デ': 'ﾃﾞ', 'ド': 'ﾄﾞ', 'バ': 'ﾊﾞ',
      'ビ': 'ﾋﾞ', 'ブ': 'ﾌﾞ', 'ベ': 'ﾍﾞ', 'ボ': 'ﾎﾞ',
      'パ': 'ﾊﾟ', 'ピ': 'ﾋﾟ', 'プ': 'ﾌﾟ', 'ペ': 'ﾍﾟ',
      'ポ': 'ﾎﾟ', 'ヴ': 'ｳﾞ', 'ヷ': 'ﾜﾞ', 'ヸ': 'ヰﾞ',
      'ヹ': 'ヱﾞ', 'ヺ': 'ｦﾞ' };
    // JIS composes base + ﾞ/ﾟ back, except ウ + ﾞ
    // which stays ウ゛ (verified); ヲ/ワ compose to
    // ヺ/ヷ (verified).
    const compose = new Map(Object.entries(voiced)
      .filter(([k, v]) => [...v].length === 2
        && toFull.has([...v][0]) && k !== 'ヴ')
      .map(([k, v]) => [
        toFull.get([...v][0]) + [...v][1], k]));
    if (name === 'ASC') {
      arity(1);
      let out = '';
      for (const char of valueToText(scalar(0))) {
        const code = char.codePointAt(0);
        if (code >= 0xFF01 && code <= 0xFF5E) {
          out += String.fromCodePoint(code - 0xFEE0);
        } else if (char === '￥') {
          out += '\\';
        } else if (voiced[char]) {
          out += voiced[char];
        } else {
          out += toHalf.get(char) || char;
        }
      }
      return guard(out);
    }
    if (name === 'JIS' || name === 'DBCS') {
      arity(1);
      const out = [];
      for (const char of valueToText(scalar(0))) {
        const code = char.codePointAt(0);
        if ((char === 'ﾞ' || char === 'ﾟ') && out.length) {
          const joined = compose.get(
            out[out.length - 1] + char);
          if (joined !== undefined) {
            out[out.length - 1] = joined;
          } else {
            // ウ + ﾞ stays ウ゛, never ヴ (verified).
            out.push(toFull.get(char));
          }
        } else if (toFull.has(char)) {
          out.push(toFull.get(char));
        } else if (char === '\\') {
          out.push('￥');
        } else if (code >= 0x21 && code <= 0x7E) {
          out.push(String.fromCodePoint(code + 0xFEE0));
        } else {
          out.push(char);
        }
      }
      return guard(out.join(''));
    }
    if (name === 'PHONETIC') {
      arity(1);
      let value = this.node(args[0], sheetIdx);
      if (Array.isArray(value)) {
        // A range reads its top-left cell.
        value = value.length ? value[0] : null;
      }
      return guard(valueToText(value));
    }
    // BAHTTEXT
    arity(1);
    const value = num(0);
    // Round to whole satang half-up on the entered
    // decimal text, so 1.005 is 101 satang exactly
    // as LibreOffice answers (verified), never a
    // float artefact.
    const parts = String(Math.abs(value)).match(
      /^(\d+)(?:\.(\d+))?(?:e([+-]?\d+))?$/);
    const digitsText = parts[1] + (parts[2] || '');
    const shift = Number(parts[3] || 0)
      - (parts[2] || '').length + 2;
    let satang;
    if (shift >= 0) {
      satang = BigInt(digitsText) * 10n ** BigInt(shift);
    } else {
      const divisor = 10n ** BigInt(-shift);
      satang = BigInt(digitsText) / divisor;
      if ((BigInt(digitsText) % divisor) * 2n >= divisor) {
        satang += 1n;
      }
    }
    const digits = ['ศูนย์', 'หนึ่ง', 'สอง', 'สาม',
      'สี่', 'ห้า', 'หก', 'เจ็ด', 'แปด', 'เก้า'];
    const places = ['', 'สิบ', 'ร้อย', 'พัน', 'หมื่น',
      'แสน'];
    const groupWords = (group) => {
      // One six-digit group; เอ็ด only when the tens
      // digit is present (101 is หนึ่งร้อยหนึ่ง, 11 is
      // สิบเอ็ด — both verified).
      let out = '';
      for (let place = 5; place >= 0; place -= 1) {
        const digit = Math.floor(group / 10 ** place) % 10;
        if (!digit) continue;
        if (place === 1 && digit === 1) {
          out += 'สิบ';
        } else if (place === 1 && digit === 2) {
          out += 'ยี่สิบ';
        } else if (place === 0 && digit === 1
          && Math.floor(group / 10) % 10) {
          out += 'เอ็ด';
        } else {
          out += digits[digit] + places[place];
        }
      }
      return out;
    };
    const bahtWords = (amount) => {
      if (!amount) return digits[0];
      const out = [];
      let rest = amount;
      let level = 0;
      while (rest > 0n) {
        const group = Number(rest % 1000000n);
        if (group) {
          out.push(groupWords(group)
            + 'ล้าน'.repeat(level));
        }
        rest /= 1000000n;
        level += 1;
      }
      return out.reverse().join('');
    };
    const baht = satang / 100n;
    const sat = Number(satang % 100n);
    let shown;
    if (sat && baht > 0n) {
      shown = `${bahtWords(baht)}บาท`
        + `${groupWords(sat)}สตางค์`;
    } else if (sat) {
      shown = `${groupWords(sat)}สตางค์`;
    } else {
      shown = `${bahtWords(baht)}บาทถ้วน`;
    }
    // The minus word rides even when the amount
    // rounds to zero (verified: -0.004).
    return guard((value < 0 ? 'ลบ' : '') + shown);
  }
  aggregator(node, sheetIdx, error = '#VALUE!') {
    // P50-OFFICE: [lambda, eta name or null] for an
    // aggregator argument — a LAMBDA, a LET/defined-name
    // lambda (those win), or an eta-reduced function
    // name (SUM, PERCENTOF, ...). Mirrors Python.
    if (node.k === 'name' && node.sheet === null) {
      let upper = node.name.toUpperCase();
      for (const prefix of ['_XLFN._XLWS.', '_XLFN.',
        'COM.MICROSOFT.']) {
        if (upper.startsWith(prefix)) {
          upper = upper.slice(prefix.length);
          break;
        }
      }
      let value;
      try {
        value = this.node(node, sheetIdx);
      } catch (err) {
        if (err instanceof CellError
            && err.code === '#NAME?'
            && KNOWN_FUNCTIONS.has(upper)
            && !['LET', 'LAMBDA', 'ISOMITTED']
              .includes(upper)) {
          const params = [['_eta_a', false]];
          const callArgs = [
            { k: 'name', sheet: null, name: '_eta_a' }];
          if (upper === 'PERCENTOF') {
            params.push(['_eta_b', false]);
            callArgs.push(
              { k: 'name', sheet: null, name: '_eta_b' });
          }
          return [new LambdaValue(params,
            { k: 'call', name: upper, args: callArgs,
              sheet: null }, [], sheetIdx), upper];
        }
        throw err;
      }
      if (value instanceof LambdaValue) return [value, null];
      throw new CellError(error);
    }
    const value = this.node(node, sheetIdx);
    if (value instanceof LambdaValue) return [value, null];
    throw new CellError(error);
  }
  aggregators(node, sheetIdx) {
    // One aggregator, or an HSTACK vector of them. A
    // VSTACK vector is refused plainly (mirrors Python).
    if (node.k === 'call' && node.name === 'HSTACK'
        && !node.sheet) {
      if (!node.args.length) {
        throw new CellError('#VALUE!');
      }
      return node.args.map(
        (arg) => this.aggregator(arg, sheetIdx));
    }
    if (node.k === 'call' && node.name === 'VSTACK'
        && !node.sheet) {
      throw new CellError('#VALUE!');
    }
    return [this.aggregator(node, sheetIdx)];
  }
  p50Call(name, args, sheetIdx) {
    // P50-OFFICE: GROUPBY/PIVOTBY/PERCENTOF/TRIMRANGE,
    // mirroring Python _p50_call exactly. All four ride
    // _xlfn. in XLSX and ODS (LibreOffice 24.2 preserves
    // the spelling, reads #NAME? — verified); semantics
    // follow Microsoft's documented behaviour.
    // INFO stays #NAME? (P48 record).
    const opt = (index, fallback = null) => (
      index >= args.length || args[index].k === 'missing'
        ? fallback : this.scalar(args[index], sheetIdx));
    const optInt = (index, fallback = null) => {
      const value = opt(index, null);
      return value === null ? fallback
        : Math.trunc(toNumber(value));
    };
    if (name === 'PERCENTOF') {
      if (args.length !== 2) throw new CellError('#VALUE!');
      const sumOf = (list) => this.flat(list, sheetIdx)
        .map(aggNumber).filter((v) => v !== null)
        .reduce((a, b) => a + b, 0);
      const subset = sumOf(args.slice(0, 1));
      const total = sumOf(args.slice(1));
      if (total === 0) throw new CellError('#DIV/0!');
      return guard(subset / total);
    }
    if (name === 'TRIMRANGE') {
      if (args.length < 1 || args.length > 3) {
        throw new CellError('#VALUE!');
      }
      const grid = this.grid(args[0], sheetIdx);
      const trimRows = optInt(1, 3);
      const trimCols = optInt(2, 3);
      if (![0, 1, 2, 3].includes(trimRows)
          || ![0, 1, 2, 3].includes(trimCols)) {
        throw new CellError('#VALUE!');
      }
      const blank = (v) => v === null || v === undefined
        || v === '';
      const filledRows = grid.map((row, r) => r)
        .filter((r) => grid[r].some((v) => !blank(v)));
      const width = grid.length ? grid[0].length : 0;
      const filledCols = Array.from({ length: width },
        (_, c) => c).filter((c) => grid.some(
        (row) => !blank(row[c])));
      if (!filledRows.length || !filledCols.length) {
        if (trimRows === 0 && trimCols === 0) {
          return arrayFromGrid(grid);
        }
        throw new CellError('#CALC!');
      }
      const r1 = [1, 3].includes(trimRows)
        ? filledRows[0] : 0;
      const r2 = [2, 3].includes(trimRows)
        ? filledRows[filledRows.length - 1]
        : grid.length - 1;
      const c1 = [1, 3].includes(trimCols)
        ? filledCols[0] : 0;
      const c2 = [2, 3].includes(trimCols)
        ? filledCols[filledCols.length - 1] : width - 1;
      return arrayFromGrid(grid.slice(r1, r2 + 1)
        .map((row) => row.slice(c1, c2 + 1)));
    }
    const pivot = name === 'PIVOTBY';
    let rowGrid; let colGrid = null; let valGrid;
    let fnNode; let base;
    if (pivot) {
      if (args.length < 4 || args.length > 11) {
        throw new CellError('#VALUE!');
      }
      rowGrid = this.grid(args[0], sheetIdx);
      colGrid = this.grid(args[1], sheetIdx);
      valGrid = this.grid(args[2], sheetIdx);
      fnNode = args[3]; base = 4;
    } else {
      if (args.length < 3 || args.length > 8) {
        throw new CellError('#VALUE!');
      }
      rowGrid = this.grid(args[0], sheetIdx);
      valGrid = this.grid(args[1], sheetIdx);
      fnNode = args[2]; base = 3;
    }
    const grids = pivot
      ? [rowGrid, valGrid, colGrid] : [rowGrid, valGrid];
    if (!rowGrid.length
        || grids.some((g) => g.length !== rowGrid.length)) {
      throw new CellError('#VALUE!');
    }
    const aggregators = this.aggregators(fnNode, sheetIdx);
    const valCols = valGrid[0].length;
    let aggCols;
    if (aggregators.length === 1) {
      aggCols = Array.from({ length: valCols },
        (_, c) => [aggregators[0], c]);
    } else if (valCols === 1) {
      aggCols = aggregators.map((fn) => [fn, 0]);
    } else if (aggregators.length === valCols) {
      aggCols = aggregators.map((fn, c) => [fn, c]);
    } else {
      throw new CellError('#VALUE!');
    }
    const fieldHeaders = optInt(base, null);
    if (fieldHeaders !== null
        && ![0, 1, 2, 3].includes(fieldHeaders)) {
      throw new CellError('#VALUE!');
    }
    const autoHeaders = fieldHeaders === null;
    const headersPresent = [1, 3].includes(fieldHeaders)
      || (autoHeaders && valGrid.length > 1
        && typeof valGrid[0][0] === 'string'
        && valGrid[0][0] !== ''
        && typeof valGrid[1][0] === 'number');
    const rowFields = rowGrid[0].length;
    const colFields = pivot ? colGrid[0].length : 0;
    const showHeaders = [2, 3].includes(fieldHeaders)
      || (autoHeaders && headersPresent
        && (rowFields > 1 || colFields > 1));
    let sourceHeaders = null;
    if (headersPresent) {
      sourceHeaders = [[...rowGrid[0]],
        pivot ? [...colGrid[0]] : [], [...valGrid[0]]];
      rowGrid = rowGrid.slice(1);
      valGrid = valGrid.slice(1);
      if (pivot) colGrid = colGrid.slice(1);
      if (!rowGrid.length) throw new CellError('#CALC!');
    }
    const valueHeader = (aggIndex) => {
      const [[, eta], valCol] = aggCols[aggIndex];
      if (fieldHeaders === 2) {
        return eta && aggCols.length > 1
          ? eta : `Value ${valCol + 1}`;
      }
      if (eta && aggCols.length > 1) return eta;
      if (sourceHeaders) return sourceHeaders[2][valCol];
      return `Value ${valCol + 1}`;
    };
    const fieldHeader = (kind, index) => {
      if (fieldHeaders === 2 || !sourceHeaders) {
        const label = kind === 'row'
          ? 'Row Field' : 'Column Field';
        return `${label} ${index + 1}`;
      }
      return sourceHeaders[kind === 'row' ? 0 : 1][index];
    };
    const filterIndex = base + (pivot ? 5 : 3);
    let kept = rowGrid.map((_, i) => i);
    if (filterIndex < args.length
        && args[filterIndex].k !== 'missing') {
      const maskGrid = this.grid(
        args[filterIndex], sheetIdx);
      if (maskGrid[0].length !== 1) {
        throw new CellError('#VALUE!');
      }
      let mask = maskGrid.map((row) => row[0]);
      if (headersPresent
          && mask.length === rowGrid.length + 1) {
        mask = mask.slice(1);
      }
      if (mask.length !== rowGrid.length) {
        throw new CellError('#VALUE!');
      }
      kept = kept.filter((i) => mask[i] !== null
        && mask[i] !== undefined && toBool(mask[i]));
      if (!kept.length) throw new CellError('#CALC!');
    }
    const groupKey = (row) => JSON.stringify(
      row.map((v) => sortKey(v)));
    const groupsOf = (grid) => {
      const order = [];
      const byKey = new Map();
      for (const i of kept) {
        const key = groupKey(grid[i]);
        if (!byKey.has(key)) {
          byKey.set(key, [grid[i].map(
            (v) => (v === null || v === '' ? null : v)),
            []]);
          order.push(key);
        }
        byKey.get(key)[1].push(i);
      }
      return order.map((key) => byKey.get(key));
    };
    const aggregate = (aggIndex, rows, totalRows) => {
      const [[fn], valCol] = aggCols[aggIndex];
      const subset = makeArray(
        rows.map((i) => valGrid[i][valCol]),
        rows.length, 1);
      let value;
      if (fn.params.length >= 2) {
        const totalset = makeArray(
          totalRows.map((i) => valGrid[i][valCol]),
          totalRows.length, 1);
        value = this.applyLambdaValues(
          fn, [subset, totalset]);
      } else if (fn.params.length === 1) {
        value = this.applyLambdaValues(fn, [subset]);
      } else {
        throw new CellError('#VALUE!');
      }
      return this.helperScalar(value);
    };
    const sortSpecs = (index, fields) => {
      if (index >= args.length
          || args[index].k === 'missing') return null;
      const grid = this.grid(args[index], sheetIdx);
      const specs = grid.flat().map((value) => {
        const number = Math.trunc(toNumber(value));
        if (number === 0
            || Math.abs(number) > fields + valCols) {
          throw new CellError('#VALUE!');
        }
        return number;
      });
      if (specs.length > 1) {
        if (specs.some((s) => Math.abs(s) > fields)) {
          throw new CellError('#VALUE!');
        }
        return specs.map((s) => [Math.abs(s) - 1,
          s > 0 ? 1 : -1]);
      }
      const number = specs[0];
      if (Math.abs(number) <= fields) {
        return [[Math.abs(number) - 1,
          number > 0 ? 1 : -1]];
      }
      return ['values',
        Math.min(Math.abs(number) - fields - 1,
          aggCols.length - 1),
        number > 0 ? 1 : -1];
    };
    const orderGroups = (groups, specs, fields,
      flatValues = false) => {
      if (specs === null) {
        specs = Array.from({ length: fields },
          (_, i) => [i, 1]);
      }
      if (specs[0] === 'values') {
        const [, aggIndex, direction] = specs;
        const aggOf = (rows) => sortKey(
          aggregate(aggIndex, rows, kept));
        const keyOf = (key) => key.map((v) => sortKey(v));
        const compareKeys = (a, b) => {
          for (let i = 0; i < a.length; i += 1) {
            const diff = compareSortKeys(a[i], b[i]);
            if (diff) return diff;
          }
          return 0;
        };
        if (flatValues) {
          const filled = groups.filter(
            (g) => aggOf(g[1])[0] !== 3);
          const blanks = groups.filter(
            (g) => aggOf(g[1])[0] === 3);
          filled.sort((a, b) => compareKeys(
            keyOf(a[0]), keyOf(b[0])));
          filled.sort((a, b) => compareSortKeys(
            aggOf(a[1]), aggOf(b[1]))
            * (direction === -1 ? -1 : 1));
          blanks.sort((a, b) => compareKeys(
            keyOf(a[0]), keyOf(b[0])));
          return [...filled, ...blanks];
        }
        const orderLevel = (items, level) => {
          if (level === fields) return items;
          const buckets = [];
          const seen = new Map();
          for (const item of items) {
            const prefix = groupKey(
              item[0].slice(0, level + 1));
            if (!seen.has(prefix)) {
              seen.set(prefix, []);
              buckets.push(seen.get(prefix));
            }
            seen.get(prefix).push(item);
          }
          const bucketRows = (bucket) => bucket.flatMap(
            ([, rows]) => rows);
          const bucketKey = (bucket) => keyOf(
            bucket[0][0].slice(0, level + 1));
          const filled = buckets.filter(
            (b) => aggOf(bucketRows(b))[0] !== 3);
          const blanks = buckets.filter(
            (b) => aggOf(bucketRows(b))[0] === 3);
          filled.sort((a, b) => compareKeys(
            bucketKey(a), bucketKey(b)));
          filled.sort((a, b) => compareSortKeys(
            aggOf(bucketRows(a)), aggOf(bucketRows(b)))
            * (direction === -1 ? -1 : 1));
          blanks.sort((a, b) => compareKeys(
            bucketKey(a), bucketKey(b)));
          return [...filled, ...blanks].flatMap(
            (bucket) => orderLevel(bucket, level + 1));
        };
        return orderLevel(groups, 0);
      }
      const full = [...specs, ...Array.from(
        { length: fields }, (_, i) => i)
        .filter((i) => !specs.some(([c]) => c === i))
        .map((i) => [i, 1])];
      let ordered = [...groups];
      for (const [column, direction]
        of [...full].reverse()) {
        const filled = ordered.filter(
          (g) => sortKey(g[0][column])[0] !== 3);
        const blanks = ordered.filter(
          (g) => sortKey(g[0][column])[0] === 3);
        filled.sort((a, b) => compareSortKeys(
          sortKey(a[0][column]), sortKey(b[0][column]))
          * (direction === -1 ? -1 : 1));
        ordered = [...filled, ...blanks];
      }
      return ordered;
    };
    const totalDepth = (index, fields) => {
      const value = optInt(index, null);
      if (value === null) return fields >= 2 ? 2 : 1;
      if (value === 0) return 0;
      const capped = Math.min(Math.abs(value),
        Math.max(1, fields));
      return value > 0 ? capped : -capped;
    };
    const entries = (groups, depth, fields,
      subtotals = true) => {
      let levels = Math.abs(depth);
      if (!subtotals) levels = Math.min(levels, 1);
      const out = [];
      const label = (prefix, level) => {
        if (level === 0) {
          const head = levels === 1
            ? 'Total' : 'Grand Total';
          return [head, ...Array(fields - 1).fill(null)];
        }
        return [...prefix,
          ...Array(fields - level).fill(null)];
      };
      const walk = (items, level) => {
        const rows = items.flatMap(([, groupRows]) => groupRows);
        const isTotal = levels >= 1 && level <= levels - 1;
        if (depth < 0 && isTotal) {
          out.push([label(items[0][0].slice(0, level),
            level), rows, true]);
        }
        if (level === fields) {
          for (const [key, groupRows] of items) {
            out.push([[...key], groupRows, false]);
          }
        } else {
          const buckets = [];
          const seen = new Map();
          for (const item of items) {
            const prefix = groupKey(
              item[0].slice(0, level + 1));
            if (!seen.has(prefix)) {
              seen.set(prefix, []);
              buckets.push(seen.get(prefix));
            }
            seen.get(prefix).push(item);
          }
          for (const bucket of buckets) {
            walk(bucket, level + 1);
          }
        }
        if (depth > 0 && isTotal) {
          out.push([label(items[0][0].slice(0, level),
            level), rows, true]);
        }
      };
      walk(groups, 0);
      return out;
    };
    if (!pivot) {
      const relationship = optInt(base + 4, 0);
      if (![0, 1].includes(relationship)) {
        throw new CellError('#VALUE!');
      }
      const groups = orderGroups(groupsOf(rowGrid),
        sortSpecs(base + 2, rowFields), rowFields,
        relationship === 1);
      const depth = totalDepth(base + 1, rowFields);
      const out = [];
      if (showHeaders) {
        out.push([...Array.from({ length: rowFields },
          (_, i) => fieldHeader('row', i)),
          ...aggCols.map((_, a) => valueHeader(a))]);
      }
      for (const [labelCells, rows] of entries(
        groups, depth, rowFields, relationship === 0)) {
        out.push([...labelCells, ...aggCols.map(
          (_, a) => aggregate(a, rows, kept))]);
      }
      return arrayFromGrid(out);
    }
    const relativeTo = optInt(base + 6, 0);
    if (![0, 1, 2, 3, 4].includes(relativeTo)) {
      throw new CellError('#VALUE!');
    }
    const rowGroups = orderGroups(groupsOf(rowGrid),
      sortSpecs(base + 2, rowFields), rowFields);
    const colGroups = orderGroups(groupsOf(colGrid),
      sortSpecs(base + 4, colFields), colFields);
    const rowEntries = entries(rowGroups,
      totalDepth(base + 1, rowFields), rowFields);
    const colEntries = entries(colGroups,
      totalDepth(base + 3, colFields), colFields);
    const out = [];
    for (let level = 0; level < colFields; level += 1) {
      const header = Array.from({ length: rowFields },
        (_, i) => (level === 0 && showHeaders
          ? fieldHeader('row', i) : null));
      for (const [labelCells] of colEntries) {
        header.push(...Array(aggCols.length)
          .fill(labelCells[level]));
      }
      out.push(header);
    }
    if (aggCols.length > 1) {
      out.push([...Array(rowFields).fill(null),
        ...colEntries.flatMap(() => aggCols.map(
          (_, a) => valueHeader(a)))]);
    }
    for (const [rowLabel, rowRows] of rowEntries) {
      const line = [...rowLabel];
      const rowSet = new Set(rowRows);
      for (const [colLabel, colRows] of colEntries) {
        const both = colRows.filter((i) => rowSet.has(i));
        for (let a = 0; a < aggCols.length; a += 1) {
          if (!both.length) {
            line.push(null);
            continue;
          }
          let totalRows;
          if (relativeTo === 0) totalRows = colRows;
          else if (relativeTo === 1) totalRows = rowRows;
          else if (relativeTo === 2) totalRows = kept;
          else if (relativeTo === 3) {
            totalRows = colFields > 1
              ? kept.filter((i) => groupKey(
                colGrid[i].slice(0, colFields - 1))
                === groupKey(
                  colLabel.slice(0, colFields - 1)))
              : kept;
          } else {
            totalRows = rowFields > 1
              ? kept.filter((i) => groupKey(
                rowGrid[i].slice(0, rowFields - 1))
                === groupKey(
                  rowLabel.slice(0, rowFields - 1)))
              : kept;
          }
          line.push(aggregate(a, both, totalRows));
        }
      }
      out.push(line);
    }
    return arrayFromGrid(out);
  }
  p51Call(name, args, sheetIdx) {
    // P51-OFFICE: the recorded pure-local tail,
    // mirroring Python _p51_call exactly — CONCATENATE,
    // PEARSON, GAUSS, PHI, EUROCONVERT, NUMBERSTRING
    // and the FORECAST.ETS family. Spellings verified
    // against LibreOffice 24.2.7.2; ETS is AAA
    // exponential smoothing fitted to the entered
    // series, Sangam's own fit stated plainly.
    // INFO stays #NAME? (P48 record).
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    const opt = (index, fallback = null) => (
      index >= args.length || args[index].k === 'missing'
        ? fallback : this.scalar(args[index], sheetIdx));
    const optInt = (index, fallback = null) => {
      const value = opt(index, null);
      return value === null ? fallback
        : Math.trunc(toNumber(value));
    };
    const gammaP51 = (a, x) => {
      if (x <= 0) return 0;
      if (x < a + 1) {
        let term = 1 / a;
        let total = term;
        for (let n = 1; n < 10000; n += 1) {
          term *= x / (a + n);
          total += term;
          if (Math.abs(term) < Math.abs(total) * 1e-16) break;
        }
        return total * Math.exp(-x + a * Math.log(x)
          - besselLgamma(a));
      }
      return 1 - gammaQ51(a, x);
    };
    const gammaQ51 = (a, x) => {
      if (x <= 0) return 1;
      if (x < a + 1) return 1 - gammaP51(a, x);
      const tiny = 1e-300;
      let b = x + 1 - a;
      let c = 1 / tiny;
      let d = b ? 1 / b : 1 / tiny;
      let h = d;
      for (let i = 1; i < 10000; i += 1) {
        const an = -i * (i - a);
        b += 2;
        d = an * d + b;
        if (Math.abs(d) < tiny) d = tiny;
        c = b + an / c;
        if (Math.abs(c) < tiny) c = tiny;
        d = 1 / d;
        const delta = d * c;
        h *= delta;
        if (Math.abs(delta - 1) < 1e-16) break;
      }
      return Math.exp(-x + a * Math.log(x)
        - besselLgamma(a)) * h;
    };
    const erfc51 = (x) => (x >= 0 ? gammaQ51(0.5, x * x)
      : 2 - gammaQ51(0.5, x * x));
    if (name === 'CONCATENATE') {
      if (!args.length) throw new CellError('#VALUE!');
      const pieces = [];
      for (const arg of args) {
        const grid = this.grid(arg, sheetIdx);
        if (grid.length !== 1 || grid[0].length !== 1) {
          throw new CellError('#VALUE!');
        }
        pieces.push(valueToText(grid[0][0]));
      }
      return guard(pieces.join(''));
    }
    if (name === 'PEARSON') {
      arity(2);
      const yg = this.grid(args[0], sheetIdx);
      const xg = this.grid(args[1], sheetIdx);
      if (yg.length !== xg.length
          || yg.some((row, i) => row.length !== xg[i].length)) {
        throw new CellError('#N/A');
      }
      const ys = []; const xs = [];
      yg.forEach((row, r) => row.forEach((yVal, c) => {
        const yNum = aggNumber(yVal);
        const xNum = aggNumber(xg[r][c]);
        if (yNum !== null && xNum !== null) {
          ys.push(yNum); xs.push(xNum);
        }
      }));
      const count = ys.length;
      if (!count) throw new CellError('#DIV/0!');
      const meanY = ys.reduce((a, b) => a + b, 0) / count;
      const meanX = xs.reduce((a, b) => a + b, 0) / count;
      const sxx = xs.reduce((a, v) => a + (v - meanX) ** 2, 0);
      const syy = ys.reduce((a, v) => a + (v - meanY) ** 2, 0);
      if (sxx === 0 || syy === 0) {
        throw new CellError('#DIV/0!');
      }
      const sxy = ys.reduce(
        (a, v, i) => a + (v - meanY) * (xs[i] - meanX), 0);
      return guard(sxy / Math.sqrt(sxx * syy));
    }
    if (name === 'GAUSS' || name === 'PHI') {
      arity(1);
      const value = num(0);
      if (name === 'PHI') {
        return guard(Math.exp(-value * value / 2)
          / Math.sqrt(2 * Math.PI));
      }
      return guard(0.5 * erfc51(-value / Math.sqrt(2)) - 0.5);
    }
    if (name === 'EUROCONVERT') {
      arity(3, 5);
      const rates = {
        EUR: 1.0, ATS: 13.7603, BEF: 40.3399,
        DEM: 1.95583, ESP: 166.386, FIM: 5.94573,
        FRF: 6.55957, GRD: 340.750, IEP: 0.787564,
        ITL: 1936.27, LUF: 40.3399, NLG: 2.20371,
        PTE: 200.482, SIT: 239.640, CYP: 0.585274,
        MTL: 0.429300, SKK: 30.1260, EEK: 15.6466,
        LVL: 0.702804, LTL: 3.45280, HRK: 7.53450,
      };
      const whole = new Set(['BEF', 'ESP', 'ITL', 'LUF', 'SIT']);
      const amount = num(0);
      const source = valueToText(scalar(1)).trim().toUpperCase();
      const target = valueToText(scalar(2)).trim().toUpperCase();
      if (!(source in rates) || !(target in rates)) {
        throw new CellError('#VALUE!');
      }
      const fullRaw = opt(3, false);
      const full = typeof fullRaw === 'boolean'
        ? fullRaw : toNumber(fullRaw) !== 0;
      const triangulation = optInt(4, null);
      if (triangulation !== null && triangulation < 3) {
        throw new CellError('#VALUE!');
      }
      if (source === target) return guard(amount);
      let euros = amount / rates[source];
      if (triangulation !== null && source !== 'EUR'
          && target !== 'EUR') {
        euros = roundHalfAway(euros, triangulation);
      }
      let result = euros * rates[target];
      if (!full) {
        result = roundHalfAway(
          result, whole.has(target) ? 0 : 2);
      }
      return guard(result);
    }
    if (name === 'NUMBERSTRING') {
      arity(2);
      const value = num(0);
      const kind = Math.trunc(num(1));
      if (![1, 2, 3].includes(kind)
          || !Number.isFinite(value)
          || Math.abs(value) >= 1e16) {
        throw new CellError([1, 2, 3].includes(kind)
          ? '#NUM!' : '#VALUE!');
      }
      const digits = {
        1: '零一二三四五六七八九',
        2: '零壹贰叁肆伍陆柒捌玖',
        3: '零一二三四五六七八九',
      }[kind];
      const whole = Math.trunc(Math.abs(value));
      const fraction = Math.abs(value) - whole;
      const fracText = fraction
        ? fraction.toFixed(10).slice(2).replace(/0+$/, '')
        : '';
      let shown;
      if (kind === 3) {
        shown = [...String(whole)]
          .map((c) => digits[Number(c)]).join('');
      } else {
        const units = kind === 1
          ? ['十', '百', '千'] : ['拾', '佰', '仟'];
        const groups = ['', '万', '亿', '兆'];
        if (whole === 0) {
          shown = digits[0];
        } else {
          const parts = [];
          let rest = whole;
          while (rest) {
            parts.push(rest % 10000);
            rest = Math.trunc(rest / 10000);
          }
          shown = '';
          let zeroGroup = false;
          for (let gi = parts.length - 1; gi >= 0; gi -= 1) {
            const group = parts[gi];
            if (group === 0) {
              if (shown && gi > 0) zeroGroup = true;
              continue;
            }
            if (zeroGroup || (shown && group < 1000)) {
              shown += digits[0];
            }
            zeroGroup = false;
            let started = false;
            let zeroIn = false;
            for (const pos of [3, 2, 1, 0]) {
              const digit = Math.trunc(group / 10 ** pos) % 10;
              if (digit === 0) {
                if (started && pos > 0) zeroIn = true;
                continue;
              }
              if (zeroIn) {
                shown += digits[0];
                zeroIn = false;
              }
              if (!(kind === 1 && digit === 1 && pos === 1
                    && !started
                    && (!shown
                        || groups.slice(1).includes(
                          shown[shown.length - 1])))) {
                shown += digits[digit];
              }
              if (pos > 0) shown += units[pos - 1];
              started = true;
            }
            shown += groups[gi];
          }
        }
      }
      if (fracText) {
        shown += `点${[...fracText]
          .map((c) => digits[Number(c)]).join('')}`;
      }
      return guard(`${value < 0 ? '负' : ''}${shown}`);
    }
    // ---- FORECAST.ETS family ----
    // AAA exponential smoothing, mirroring Python
    // _p51_call step for step so both engines fit the
    // same model: deterministic Nelder-Mead, candidate
    // periods from the detrended autocorrelation peaks,
    // AIC choice against the trend-only model,
    // duplicate aggregation, missing-point completion
    // and a monthly step for a monthly timeline.
    const serialOf = (value) => {
      if (typeof value === 'boolean' || value === null
          || value === undefined) return null;
      if (value instanceof Date) {
        return (value.getTime() - SERIAL_EPOCH) / 86400000;
      }
      return aggNumber(value);
    };
    const dateOf = (serial) => {
      if (serial !== Math.trunc(serial)
          || serial < 1 || serial > 2958465) return null;
      return new Date(SERIAL_EPOCH + serial * 86400000);
    };
    const etsSeries = (valuesArg, timelineArg,
      completion, aggregation) => {
      const vg = this.grid(valuesArg, sheetIdx);
      const tg = this.grid(timelineArg, sheetIdx);
      const vflat = vg.flat();
      const tflat = tg.flat();
      if (vflat.length !== tflat.length) {
        throw new CellError('#N/A');
      }
      let pairs = [];
      vflat.forEach((value, i) => {
        const coord = serialOf(tflat[i]);
        if (coord !== null) pairs.push([coord, value]);
      });
      if (pairs.length < 2) throw new CellError('#NUM!');
      const stamps = pairs.map(([coord]) => dateOf(coord));
      const monthly = stamps.every((d) => d !== null) && (
        new Set(stamps.map((d) => d.getUTCDate())).size === 1
        || stamps.every((d) => new Date(
          d.getTime() + 86400000).getUTCMonth()
          !== d.getUTCMonth()));
      if (monthly) {
        pairs = pairs.map(([_coord, value], i) => [
          stamps[i].getUTCFullYear() * 12
            + stamps[i].getUTCMonth() + 1, value]);
      }
      const grouped = new Map();
      for (const [coord, value] of pairs) {
        if (!grouped.has(coord)) grouped.set(coord, []);
        grouped.get(coord).push(value);
      }
      const coords = [...grouped.keys()].sort((a, b) => a - b);
      if (coords.length < 2) throw new CellError('#NUM!');
      const aggregate = (values) => {
        if (aggregation === 2) {
          return values.filter(
            (v) => aggNumber(v) !== null).length;
        }
        if (aggregation === 3) {
          return values.filter(
            (v) => v !== null && v !== undefined
              && v !== '').length;
        }
        const nums = values.map(aggNumber)
          .filter((v) => v !== null);
        if (!nums.length) return null;
        if (aggregation === 4) return Math.max(...nums);
        if (aggregation === 6) return Math.min(...nums);
        if (aggregation === 7) {
          return nums.reduce((a, b) => a + b, 0);
        }
        if (aggregation === 5) {
          const ordered = [...nums].sort((a, b) => a - b);
          const mid = Math.trunc(ordered.length / 2);
          return ordered.length % 2 ? ordered[mid]
            : (ordered[mid - 1] + ordered[mid]) / 2;
        }
        return nums.reduce((a, b) => a + b, 0) / nums.length;
      };
      let step = Infinity;
      for (let i = 1; i < coords.length; i += 1) {
        step = Math.min(step, coords[i] - coords[i - 1]);
      }
      if (!(step > 0)) throw new CellError('#NUM!');
      const span = (coords[coords.length - 1] - coords[0]) / step;
      if (span > 200000
          || Math.abs(span - Math.round(span)) > 1e-6) {
        throw new CellError('#NUM!');
      }
      const series = new Array(Math.round(span) + 1).fill(null);
      for (const coord of coords) {
        const place = (coord - coords[0]) / step;
        if (Math.abs(place - Math.round(place)) > 1e-6) {
          throw new CellError('#NUM!');
        }
        series[Math.round(place)] = aggregate(grouped.get(coord));
      }
      const known = series.map((v, i) => [i, v])
        .filter(([, v]) => v !== null);
      if (known.length < 2) throw new CellError('#NUM!');
      series.forEach((value, i) => {
        if (value !== null) return;
        if (completion === 0) {
          series[i] = 0;
          return;
        }
        const before = known.filter(([j]) => j < i);
        const after = known.filter(([j]) => j > i);
        if (before.length && after.length) {
          const [i1, v1] = before[before.length - 1];
          const [i2, v2] = after[0];
          series[i] = v1 + (v2 - v1) * (i - i1) / (i2 - i1);
        } else if (before.length) {
          series[i] = before[before.length - 1][1];
        } else {
          series[i] = after[0][1];
        }
      });
      return [series, step, coords[coords.length - 1], monthly];
    };
    const etsFit = (series, period) => {
      const count = series.length;
      const seasonal = period >= 2;
      const m = seasonal ? period : 1;
      let level0; let trend0; let seas0; let start;
      if (seasonal) {
        if (count >= 2 * m) {
          const mean1 = series.slice(0, m)
            .reduce((a, b) => a + b, 0) / m;
          const mean2 = series.slice(m, 2 * m)
            .reduce((a, b) => a + b, 0) / m;
          trend0 = (mean2 - mean1) / m;
          level0 = mean1 + trend0 * (m - 1) / 2;
          seas0 = series.slice(0, m).map((v, i) => v
            - (mean1 + trend0 * (i - (m - 1) / 2)));
        } else {
          const meanX = (count - 1) / 2;
          const meanY = series.reduce((a, b) => a + b, 0)
            / count;
          const sxx = series.reduce(
            (a, _v, i) => a + (i - meanX) ** 2, 0);
          trend0 = sxx ? series.reduce(
            (a, v, i) => a + (i - meanX) * (v - meanY), 0)
            / sxx : 0;
          const base = meanY - trend0 * meanX;
          level0 = base + trend0 * (m - 1);
          seas0 = series.slice(0, m)
            .map((v, i) => v - (base + trend0 * i));
          const centre = seas0.reduce((a, b) => a + b, 0) / m;
          seas0 = seas0.map((s) => s - centre);
          level0 += centre;
        }
        start = m;
      } else {
        level0 = series[0];
        trend0 = count > 1 ? series[1] - series[0] : 0;
        seas0 = [0];
        start = 1;
      }
      const clip = (v) => Math.min(1, Math.max(0, v));
      const run = (params) => {
        const alpha = clip(params[0]);
        const beta = clip(params[1]);
        const gamma = seasonal ? clip(params[2]) : 0;
        let level = level0;
        let trend = trend0;
        const seas = [...seas0];
        const residuals = [];
        for (let t = start; t < count; t += 1) {
          const fitted = level + trend + seas[t % m];
          const error = series[t] - fitted;
          residuals.push([t, series[t], fitted, error]);
          level = level + trend + alpha * error;
          trend = trend + beta * error;
          if (seasonal) seas[t % m] += gamma * error;
        }
        const sse = residuals.reduce(
          (a, [, , , e]) => a + e * e, 0);
        return [sse, residuals, level, trend, seas];
      };
      const optimise = () => {
        const dim = seasonal ? 3 : 2;
        let starts = [[0.1, 0.1, 0.1], [0.5, 0.05, 0.1],
          [0.9, 0.1, 0.5], [0.3, 0.3, 0.3]];
        if (count > 2000) starts = starts.slice(0, 2);
        let best = null;
        for (const seed of starts) {
          let simplex = [seed.slice(0, dim)];
          for (let axis = 0; axis < dim; axis += 1) {
            const point = seed.slice(0, dim);
            point[axis] = Math.min(1, point[axis] + 0.2);
            simplex.push(point);
          }
          let values = simplex.map((p) => run(p)[0]);
          for (let stepI = 0; stepI < 300; stepI += 1) {
            const order = simplex.map((_, i) => i)
              .sort((a, b) => values[a] - values[b]);
            simplex = order.map((i) => simplex[i]);
            values = order.map((i) => values[i]);
            let spread = 0;
            for (let i = 1; i <= dim; i += 1) {
              for (let axis = 0; axis < dim; axis += 1) {
                spread = Math.max(spread, Math.abs(
                  simplex[i][axis] - simplex[0][axis]));
              }
            }
            if (spread < 1e-10) break;
            const centroid = Array.from({ length: dim },
              (_, axis) => simplex.slice(0, dim).reduce(
                (a, p) => a + p[axis], 0) / dim);
            const worst = simplex[dim];
            const reflected = centroid.map((c, axis) => clip(
              c + (c - worst[axis])));
            const refValue = run(reflected)[0];
            if (refValue < values[0]) {
              const expanded = centroid.map((c, axis) => clip(
                c + 2 * (reflected[axis] - c)));
              const expValue = run(expanded)[0];
              if (expValue < refValue) {
                simplex[dim] = expanded;
                values[dim] = expValue;
              } else {
                simplex[dim] = reflected;
                values[dim] = refValue;
              }
            } else if (refValue < values[dim - 1]) {
              simplex[dim] = reflected;
              values[dim] = refValue;
            } else {
              const contracted = centroid.map((c, axis) => clip(
                c + 0.5 * (worst[axis] - c)));
              const conValue = run(contracted)[0];
              if (conValue < values[dim]) {
                simplex[dim] = contracted;
                values[dim] = conValue;
              } else {
                for (let i = 1; i <= dim; i += 1) {
                  simplex[i] = simplex[0].map((c, axis) => c
                    + 0.5 * (simplex[i][axis] - c));
                  values[i] = run(simplex[i])[0];
                }
              }
            }
          }
          const order = simplex.map((_, i) => i)
            .sort((a, b) => values[a] - values[b]);
          const candidate = [values[order[0]],
            simplex[order[0]]];
          if (best === null || candidate[0] < best[0]) {
            best = candidate;
          }
        }
        const params = best[1].map(clip);
        while (params.length < 3) params.push(0);
        return params;
      };
      const params = optimise();
      const [sse, residuals, level, trend, seas] = run(params);
      return { period, m, params, sse, residuals, level,
        trend, seas, start };
    };
    const etsDetect = (series) => {
      const count = series.length;
      if (count < 4) return [];
      const meanX = (count - 1) / 2;
      const meanY = series.reduce((a, b) => a + b, 0) / count;
      const sxx = series.reduce(
        (a, _v, i) => a + (i - meanX) ** 2, 0);
      const slope = sxx ? series.reduce(
        (a, v, i) => a + (i - meanX) * (v - meanY), 0) / sxx
        : 0;
      const base = meanY - slope * meanX;
      const resid = series.map(
        (v, i) => v - (base + slope * i));
      const denom = resid.reduce((a, v) => a + v * v, 0);
      if (denom === 0) return [];
      const top = Math.min(Math.trunc(count / 2), 366);
      const acf = new Array(top + 2).fill(0);
      for (let lag = 1; lag <= top; lag += 1) {
        let total = 0;
        for (let t = lag; t < count; t += 1) {
          total += resid[t] * resid[t - lag];
        }
        acf[lag] = total / denom;
      }
      const candidates = [];
      for (let lag = 2; lag <= top; lag += 1) {
        if (acf[lag] > 0.25 && acf[lag] >= acf[lag - 1]
            && acf[lag] >= acf[lag + 1]) {
          candidates.push(lag);
        }
      }
      return candidates.slice(0, 3);
    };
    const etsModel = (series, seasonality) => {
      if (seasonality === 0) return etsFit(series, 1);
      if (seasonality >= 2) {
        if (seasonality >= series.length) {
          throw new CellError('#VALUE!');
        }
        return etsFit(series, seasonality);
      }
      const candidates = etsDetect(series);
      const plain = etsFit(series, 1);
      if (!candidates.length) return plain;
      const window = series.length - Math.max(...candidates);
      if (window < 1) return plain;
      const ssePlain = plain.residuals
        .filter(([t]) => t >= Math.max(...candidates))
        .reduce((a, [, , , e]) => a + e * e, 0);
      let bestAic = window * Math.log(
        Math.max(ssePlain, 1e-300) / window) + 2 * 4;
      let best = plain;
      for (const candidate of candidates) {
        const seasonal = etsFit(series, candidate);
        const sse = seasonal.residuals
          .filter(([t]) => t >= Math.max(...candidates))
          .reduce((a, [, , , e]) => a + e * e, 0);
        const aic = window * Math.log(
          Math.max(sse, 1e-300) / window)
          + 2 * (5 + candidate);
        if (aic < bestAic) {
          bestAic = aic;
          best = seasonal;
        }
      }
      return best;
    };
    const etsPrepare = (valuesArg, timelineArg,
      seasonality, completion, aggregation) => {
      if (seasonality < 0 || seasonality > 8760) {
        throw new CellError('#NUM!');
      }
      if (![0, 1].includes(completion)
          || aggregation < 1 || aggregation > 7) {
        throw new CellError('#VALUE!');
      }
      const [series, step, last, monthly] = etsSeries(
        valuesArg, timelineArg, completion, aggregation);
      const model = etsModel(series, seasonality);
      return [series, step, last, monthly, model];
    };
    const etsHorizon = (target, step, last, monthly) => {
      let coord = serialOf(target);
      if (coord === null) throw new CellError('#VALUE!');
      if (monthly) {
        let stamp = coord === Math.trunc(coord)
          ? dateOf(coord) : null;
        if (stamp === null) stamp = dateOf(Math.floor(coord));
        if (stamp === null) throw new CellError('#NUM!');
        coord = stamp.getUTCFullYear() * 12
          + stamp.getUTCMonth() + 1
          + (stamp.getUTCDate() - 1) / 31;
      }
      const horizon = (coord - last) / step;
      if (horizon < -1e-9) throw new CellError('#NUM!');
      return Math.max(horizon, 0);
    };
    const etsForecast = (series, model, horizon) => {
      const place = Math.floor(
        series.length - 1 + horizon + 0.5);
      return model.level + horizon * model.trend
        + model.seas[place % model.m];
    };
    if (name === 'FORECAST.ETS') {
      arity(3, 6);
      const [series, step, last, monthly, model] = etsPrepare(
        args[1], args[2], optInt(3, 1), optInt(4, 1),
        optInt(5, 1));
      const horizon = etsHorizon(scalar(0), step, last, monthly);
      return guard(etsForecast(series, model, horizon));
    }
    if (name === 'FORECAST.ETS.CONFINT') {
      arity(3, 7);
      const confidence = toNumber(opt(3, 0.95));
      if (!(confidence > 0 && confidence < 1)) {
        throw new CellError('#NUM!');
      }
      const [series, step, last, monthly, model] = etsPrepare(
        args[1], args[2], optInt(4, 1), optInt(5, 1),
        optInt(6, 1));
      const horizon = etsHorizon(scalar(0), step, last, monthly);
      const rmse = model.residuals.length
        ? Math.sqrt(model.sse / model.residuals.length) : 0;
      const targetP = (1 + confidence) / 2;
      let lo = -10;
      let hi = 10;
      for (let i = 0; i < 100; i += 1) {
        const mid = (lo + hi) / 2;
        const cdf = 0.5 * erfc51(-mid / Math.sqrt(2));
        if (cdf < targetP) lo = mid;
        else hi = mid;
      }
      const zValue = (lo + hi) / 2;
      return guard(zValue * rmse
        * Math.sqrt(Math.max(horizon, 1)));
    }
    if (name === 'FORECAST.ETS.SEASONALITY') {
      arity(2, 4);
      const [, , , , model] = etsPrepare(
        args[0], args[1], 1, optInt(2, 1), optInt(3, 1));
      return model.period;
    }
    if (name === 'FORECAST.ETS.STAT') {
      arity(3, 6);
      const statistic = Math.trunc(num(2));
      if (statistic < 1 || statistic > 8) {
        throw new CellError('#NUM!');
      }
      const [series, step, , , model] = etsPrepare(
        args[0], args[1], optInt(3, 1), optInt(4, 1),
        optInt(5, 1));
      if (statistic <= 3) return guard(model.params[statistic - 1]);
      if (statistic === 8) return guard(step);
      const residuals = model.residuals;
      if (!residuals.length) return 0;
      const mae = residuals.reduce(
        (a, [, , , e]) => a + Math.abs(e), 0) / residuals.length;
      if (statistic === 6) return guard(mae);
      if (statistic === 7) {
        return guard(Math.sqrt(model.sse / residuals.length));
      }
      if (statistic === 5) {
        let total = 0;
        for (const [, actual, fitted, error] of residuals) {
          const denom = Math.abs(actual) + Math.abs(fitted);
          total += denom ? 2 * Math.abs(error) / denom : 0;
        }
        return guard(total / residuals.length);
      }
      const lag = model.m;
      const diffs = [];
      for (let t = lag; t < series.length; t += 1) {
        diffs.push(Math.abs(series[t] - series[t - lag]));
      }
      const scale = diffs.length
        ? diffs.reduce((a, b) => a + b, 0) / diffs.length : 0;
      if (scale === 0) {
        if (mae === 0) return 0;
        throw new CellError('#DIV/0!');
      }
      return guard(mae / scale);
    }
    throw new CellError('#NAME?');
  }
  everydayCall(name0, args, sheetIdx) {
    // P37-OFFICE dotted spellings that are the P36
    // function under its modern name, exactly.
    const name = { 'STDEV.S': 'STDEV', 'STDEV.P': 'STDEVP',
      'VAR.S': 'VAR', 'VAR.P': 'VARP', 'MODE.SNGL': 'MODE',
      'RANK.EQ': 'RANK', 'PERCENTILE.INC': 'PERCENTILE',
      'QUARTILE.INC': 'QUARTILE' }[name0] || name0;
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    const arity = (lo, hi = lo) => {
      if (args.length < lo || args.length > hi) {
        throw new CellError('#VALUE!');
      }
    };
    const numsOf = (list) => this.aggNumbers(list, sheetIdx);
    if (['PRODUCT', 'SUMSQ', 'STDEV', 'STDEVP', 'VAR',
      'VARP', 'GEOMEAN', 'HARMEAN', 'MODE', 'STDEVA',
      'STDEVPA', 'VARA', 'VARPA'].includes(name)) {
      if (!args.length) throw new CellError('#VALUE!');
      const nums = name.endsWith('A')
        ? this.flat(args, sheetIdx).map(aNumber)
          .filter((v) => v !== null)
        : numsOf(args);
      if (name === 'PRODUCT') {
        if (!nums.length) return 0;
        return guard(nums.reduce((a, b) => a * b, 1));
      }
      if (name === 'SUMSQ') {
        return guard(nums.reduce((a, b) => a + b * b, 0));
      }
      if (name === 'MODE') {
        const counts = new Map();
        for (const v of nums) counts.set(v, (counts.get(v) || 0) + 1);
        const best = Math.max(0, ...counts.values());
        if (best < 2) throw new CellError('#N/A');
        return nums.find((v) => counts.get(v) === best);
      }
      if (name === 'GEOMEAN' || name === 'HARMEAN') {
        if (!nums.length || nums.some((v) => v <= 0)) {
          throw new CellError('#NUM!');
        }
        return guard(name === 'GEOMEAN'
          ? Math.exp(nums.reduce((a, v) => a + Math.log(v), 0)
            / nums.length)
          : nums.length
            / nums.reduce((a, v) => a + 1 / v, 0));
      }
      const sample = ['STDEV', 'VAR', 'STDEVA', 'VARA']
        .includes(name);
      if (nums.length < (sample ? 2 : 1)) {
        throw new CellError('#DIV/0!');
      }
      const mean = nums.reduce((a, b) => a + b, 0) / nums.length;
      const variance = nums.reduce(
        (a, v) => a + (v - mean) ** 2, 0)
        / (sample ? nums.length - 1 : nums.length);
      return guard(name.startsWith('STDEV')
        ? Math.sqrt(variance) : variance);
    }
    if (name === 'PERCENTILE' || name === 'QUARTILE') {
      arity(2);
      const nums = numsOf(args.slice(0, 1)).sort((a, b) => a - b);
      if (!nums.length) throw new CellError('#NUM!');
      let fraction;
      if (name === 'PERCENTILE') {
        fraction = num(1);
        if (fraction < 0 || fraction > 1) {
          throw new CellError('#NUM!');
        }
      } else {
        const quart = Math.trunc(num(1));
        if (quart < 0 || quart > 4) throw new CellError('#NUM!');
        fraction = quart / 4;
      }
      const rank = fraction * (nums.length - 1);
      const low = Math.floor(rank);
      const high = Math.min(low + 1, nums.length - 1);
      return guard(nums[low]
        + (nums[high] - nums[low]) * (rank - low));
    }
    if (name === 'PERCENTILE.EXC' || name === 'QUARTILE.EXC') {
      arity(2);
      const nums = numsOf(args.slice(0, 1)).sort((a, b) => a - b);
      let fraction;
      if (name === 'PERCENTILE.EXC') {
        fraction = num(1);
      } else {
        const quart = Math.trunc(num(1));
        if (![1, 2, 3].includes(quart)) {
          // Excel #NUM! (LibreOffice #VALUE!, verified).
          throw new CellError('#NUM!');
        }
        fraction = quart / 4;
      }
      // Exclusive percentile: rank k*(n+1), outside the
      // data is #NUM!, never clamped.
      const rank = fraction * (nums.length + 1);
      if (!nums.length || rank < 1 || rank > nums.length) {
        throw new CellError('#NUM!');
      }
      const low = Math.floor(rank);
      if (low >= nums.length) return guard(nums[nums.length - 1]);
      return guard(nums[low - 1]
        + (nums[low] - nums[low - 1]) * (rank - low));
    }
    if (name === 'MODE.MULT') {
      if (!args.length) throw new CellError('#VALUE!');
      const nums = numsOf(args);
      const counts = new Map();
      for (const v of nums) counts.set(v, (counts.get(v) || 0) + 1);
      const best = Math.max(0, ...counts.values());
      if (best < 2) throw new CellError('#N/A');
      const modes = [];
      for (const v of nums) {
        if (counts.get(v) === best && !modes.includes(v)) {
          modes.push(v);
        }
      }
      return arrayFromGrid(modes.map((v) => [v]));
    }
    if (['SKEW', 'SKEW.P', 'KURT', 'AVEDEV', 'DEVSQ']
      .includes(name)) {
      // Shape/spread statistics (P39-OFFICE), mirroring
      // Python.
      if (!args.length) throw new CellError('#VALUE!');
      const nums = numsOf(args);
      if (name === 'AVEDEV' && !nums.length) {
        throw new CellError('#NUM!');
      }
      if (name === 'DEVSQ' && !nums.length) {
        throw new CellError('#DIV/0!');
      }
      if (name === 'SKEW' && nums.length < 3) {
        throw new CellError('#DIV/0!');
      }
      if (name === 'SKEW.P' && nums.length < 2) {
        throw new CellError('#DIV/0!');
      }
      if (name === 'KURT' && nums.length < 4) {
        throw new CellError('#DIV/0!');
      }
      const count = nums.length;
      const mean = nums.reduce((a, b) => a + b, 0) / count;
      if (name === 'AVEDEV') {
        return guard(nums.reduce(
          (a, v) => a + Math.abs(v - mean), 0) / count);
      }
      const variance = nums.reduce(
        (a, v) => a + (v - mean) ** 2, 0);
      if (name === 'DEVSQ') return guard(variance);
      if (variance === 0) throw new CellError('#DIV/0!');
      if (name === 'SKEW.P') {
        return guard((nums.reduce(
          (a, v) => a + (v - mean) ** 3, 0) / count)
          / (variance / count) ** 1.5);
      }
      const sample = Math.sqrt(variance / (count - 1));
      if (name === 'SKEW') {
        return guard(count / ((count - 1) * (count - 2))
          * nums.reduce(
            (a, v) => a + ((v - mean) / sample) ** 3, 0));
      }
      return guard(count * (count + 1)
        / ((count - 1) * (count - 2) * (count - 3))
        * nums.reduce(
          (a, v) => a + ((v - mean) / sample) ** 4, 0)
        - 3 * (count - 1) ** 2
        / ((count - 2) * (count - 3)));
    }
    if (name === 'TRIMMEAN') {
      arity(2);
      const nums = numsOf(args.slice(0, 1))
        .sort((a, b) => a - b);
      const percent = num(1);
      if (!nums.length || percent < 0 || percent >= 1) {
        throw new CellError('#NUM!');
      }
      const trim = Math.floor(
        Math.trunc(percent * nums.length) / 2);
      const kept = trim
        ? nums.slice(trim, nums.length - trim) : nums;
      return guard(kept.reduce((a, b) => a + b, 0)
        / kept.length);
    }
    if (['PERCENTRANK', 'PERCENTRANK.INC',
      'PERCENTRANK.EXC'].includes(name)) {
      // PERCENTRANK family (P39-OFFICE), mirroring
      // Python: interpolated rank rounded to
      // significance digits; outside the data #N/A.
      arity(2, 3);
      const nums = numsOf(args.slice(0, 1))
        .sort((a, b) => a - b);
      const value = num(1);
      const significance = args.length === 3
        ? Math.trunc(num(2)) : 3;
      if (significance < 1) throw new CellError('#NUM!');
      if (!nums.length || value < nums[0]
        || value > nums[nums.length - 1]) {
        throw new CellError('#N/A');
      }
      let index = nums.indexOf(value);
      if (index < 0) {
        let below = 0;
        nums.forEach((v, i) => { if (v < value) below = i; });
        index = below + (value - nums[below])
          / (nums[below + 1] - nums[below]);
      }
      let rank;
      if (name === 'PERCENTRANK.EXC') {
        rank = (index + 1) / (nums.length + 1);
      } else if (nums.length === 1) {
        rank = 1;
      } else {
        rank = index / (nums.length - 1);
      }
      return guard(roundHalfAway(rank, significance));
    }
    if (['SLOPE', 'INTERCEPT', 'CORREL', 'RSQ', 'STEYX',
      'FORECAST', 'FORECAST.LINEAR', 'TREND', 'GROWTH',
      'LINEST', 'LOGEST', 'COVAR', 'COVARIANCE.P',
      'COVARIANCE.S', 'STANDARDIZE', 'FISHER', 'FISHERINV',
      'SINH', 'COSH', 'TANH', 'ASINH', 'ACOSH', 'ATANH',
      'SEC', 'CSC', 'COT', 'SECH', 'CSCH', 'COTH', 'ACOT',
      'ACOTH', 'SQRTPI', 'FACTDOUBLE', 'MULTINOMIAL',
      'SERIESSUM', 'COMBINA', 'PERMUTATIONA', 'ROMAN',
      'ARABIC', 'BASE', 'DECIMAL', 'BITAND', 'BITOR',
      'BITXOR', 'BITLSHIFT', 'BITRSHIFT', 'UNICHAR',
      'UNICODE'].includes(name)) {
      return this.p40Call(name, args, sheetIdx);
    }
    if (['NORM.DIST', 'NORM.S.DIST', 'NORM.INV',
      'NORM.S.INV', 'LOGNORM.DIST', 'LOGNORM.INV',
      'T.DIST', 'T.DIST.RT', 'T.DIST.2T', 'T.INV',
      'T.INV.2T', 'CHISQ.DIST', 'CHISQ.DIST.RT',
      'CHISQ.INV', 'CHISQ.INV.RT', 'F.DIST', 'F.DIST.RT',
      'F.INV', 'F.INV.RT', 'BINOM.DIST',
      'BINOM.DIST.RANGE', 'BINOM.INV', 'POISSON.DIST',
      'EXPON.DIST', 'GAMMA.DIST', 'GAMMA.INV',
      'GAMMALN.PRECISE', 'GAMMA', 'BETA.DIST', 'BETA.INV',
      'WEIBULL.DIST', 'HYPGEOM.DIST', 'NEGBINOM.DIST',
      'CONFIDENCE.NORM', 'CONFIDENCE.T', 'Z.TEST',
      'T.TEST', 'CHISQ.TEST', 'F.TEST', 'NORMDIST',
      'NORMSDIST', 'NORMINV', 'NORMSINV', 'LOGNORMDIST',
      'LOGINV', 'TDIST', 'TINV', 'CHIDIST', 'CHIINV',
      'FDIST', 'FINV', 'BINOMDIST', 'CRITBINOM',
      'POISSON', 'EXPONDIST', 'GAMMADIST', 'GAMMAINV',
      'GAMMALN', 'BETADIST', 'BETAINV', 'WEIBULL',
      'HYPGEOMDIST', 'NEGBINOMDIST', 'CONFIDENCE',
      'ZTEST', 'TTEST', 'CHITEST', 'FTEST', 'PROB', 'ERF',
      'ERFC', 'ERF.PRECISE', 'ERFC.PRECISE', 'DOLLAR',
      'FIXED'].includes(name)) {
      return this.p41Call(name, args, sheetIdx);
    }
    if (['ACCRINT', 'ACCRINTM', 'COUPDAYBS', 'COUPDAYS',
      'COUPDAYSNC', 'COUPNCD', 'COUPNUM', 'COUPPCD',
      'DURATION', 'MDURATION', 'ODDFPRICE', 'ODDFYIELD',
      'ODDLPRICE', 'ODDLYIELD', 'PRICE', 'PRICEDISC',
      'PRICEMAT', 'YIELD', 'YIELDDISC', 'YIELDMAT']
        .includes(name)) {
      return this.p42Call(name, args, sheetIdx);
    }
    if (['SUBTOTAL', 'AGGREGATE', 'AMORDEGRC',
      'AMORLINC', 'ISERR', 'ERROR.TYPE']
      .includes(name)) {
      return this.p43Call(name, args, sheetIdx);
    }
    if (['DAVERAGE', 'DCOUNT', 'DCOUNTA', 'DGET', 'DMAX',
      'DMIN', 'DPRODUCT', 'DSTDEV', 'DSTDEVP', 'DSUM',
      'DVAR', 'DVARP', 'MMULT', 'MINVERSE', 'MDETERM',
      'MUNIT'].includes(name)) {
      return this.p44Call(name, args, sheetIdx);
    }
    if (['BIN2DEC', 'BIN2HEX', 'BIN2OCT', 'DEC2BIN',
      'DEC2HEX', 'DEC2OCT', 'HEX2BIN', 'HEX2DEC',
      'HEX2OCT', 'OCT2BIN', 'OCT2DEC', 'OCT2HEX',
      'CONVERT', 'COMPLEX', 'IMABS', 'IMAGINARY',
      'IMREAL', 'IMARGUMENT', 'IMCONJUGATE', 'IMEXP',
      'IMLN', 'IMLOG10', 'IMLOG2', 'IMPOWER',
      'IMPRODUCT', 'IMDIV', 'IMQUOTIENT', 'IMSUB',
      'IMSUM', 'IMSIN', 'IMCOS', 'IMTAN', 'IMSINH',
      'IMCOSH', 'IMSEC', 'IMCSC', 'IMCOT', 'IMSECH',
      'IMCSCH', 'IMCOTH', 'IMSQRT'].includes(name)) {
      // P45-OFFICE: engineering conversions.
      return this.p45Call(name, args, sheetIdx);
    }
    if (['SUMX2MY2', 'SUMX2PY2', 'SUMXMY2', 'RANDARRAY',
      'ARRAYTOTEXT', 'VALUETOTEXT', 'NUMBERVALUE']
        .includes(name)) {
      // P46-OFFICE: the recorded tail.
      return this.p46Call(name, args, sheetIdx);
    }
    if (['BESSELI', 'BESSELJ', 'BESSELK', 'BESSELY',
      'DELTA', 'GESTEP', 'FREQUENCY', 'REPLACE',
      'EXPAND', 'ENCODEURL'].includes(name)) {
      // P47-OFFICE: the next recorded family.
      return this.p47Call(name, args, sheetIdx);
    }
    if (['HYPERLINK', 'ISFORMULA', 'FORMULATEXT',
      'SHEET', 'SHEETS', 'AREAS', 'CELL'].includes(name)) {
      // P48-OFFICE: reference inspection.
      return this.p48Call(name, args, sheetIdx);
    }
    if (['LEFTB', 'RIGHTB', 'MIDB', 'LENB', 'FINDB',
      'SEARCHB', 'REPLACEB', 'ASC', 'JIS', 'DBCS',
      'PHONETIC',
      'BAHTTEXT'].includes(name)) {
      // P49-OFFICE: DBCS/width text.
      return this.p49Call(name, args, sheetIdx);
    }
    if (['GROUPBY', 'PIVOTBY', 'PERCENTOF', 'TRIMRANGE']
      .includes(name)) {
      // P50-OFFICE: aggregation family.
      return this.p50Call(name, args, sheetIdx);
    }
    if (['CONCATENATE', 'PEARSON', 'GAUSS', 'PHI',
      'EUROCONVERT', 'NUMBERSTRING', 'FORECAST.ETS',
      'FORECAST.ETS.CONFINT', 'FORECAST.ETS.SEASONALITY',
      'FORECAST.ETS.STAT'].includes(name)) {
      // P51-OFFICE: the pure-local tail.
      return this.p51Call(name, args, sheetIdx);
    }
    if (name === 'RANK' || name === 'RANK.AVG') {
      arity(2, 3);
      const value = num(0);
      const nums = numsOf(args.slice(1, 2));
      const ascending = args.length === 3 && num(2) !== 0;
      const ahead = nums.filter(
        (v) => (ascending ? v < value : v > value)).length;
      if (name === 'RANK') return ahead + 1;
      // RANK.AVG: ties share the average of their ranks.
      const ties = nums.filter((v) => v === value).length;
      return ties ? ahead + 1 + (ties - 1) / 2 : ahead + 1;
    }
    if (['ROUNDUP', 'ROUNDDOWN', 'TRUNC'].includes(name)) {
      arity(1, 2);
      const digits = args.length === 2 ? Math.trunc(num(1)) : 0;
      if (digits < -300 || digits > 300) {
        throw new CellError('#VALUE!');
      }
      const value = num(0);
      const scaled = Number(`${Math.abs(value)}e${digits}`);
      const whole = name === 'ROUNDUP'
        ? Math.ceil(scaled) : Math.floor(scaled);
      return guard(Math.sign(value)
        * Number(`${whole}e${-digits}`));
    }
    if (['CEILING', 'FLOOR', 'MROUND'].includes(name)) {
      if (name === 'MROUND') arity(2); else arity(2, 3);
      const value = num(0); const step = num(1);
      if (step === 0) {
        if (name === 'MROUND') throw new CellError('#DIV/0!');
        return 0;
      }
      if (value !== 0 && (value < 0) !== (step < 0)) {
        throw new CellError('#NUM!');
      }
      const ratio = Math.abs(value) / Math.abs(step);
      const whole = name === 'CEILING'
        ? Math.ceil(ratio - 1e-12)
        : name === 'FLOOR' ? Math.floor(ratio + 1e-12)
          : Math.floor(ratio + 0.5);
      return guard(Math.sign(value) * whole * Math.abs(step));
    }
    if (['CEILING.MATH', 'FLOOR.MATH', 'CEILING.PRECISE',
      'FLOOR.PRECISE', 'ISO.CEILING'].includes(name)) {
      if (name.endsWith('.MATH')) arity(1, 3); else arity(1, 2);
      const value = num(0);
      const step = args.length >= 2 ? Math.abs(num(1)) : 1;
      if (step === 0) return 0;
      // .MATH/.PRECISE round toward +infinity / -infinity
      // whatever the signs; a nonzero .MATH mode flips
      // negative numbers. Verified in LibreOffice.
      const mode = args.length === 3 && num(2) !== 0;
      const ratio = value / step;
      let whole;
      if (name.startsWith('CEILING') || name.startsWith('ISO')) {
        whole = mode && value < 0
          ? Math.floor(ratio + 1e-12)
          : Math.ceil(ratio - 1e-12);
      } else {
        whole = mode && value < 0
          ? Math.ceil(ratio - 1e-12)
          : Math.floor(ratio + 1e-12);
      }
      return guard(whole * step);
    }
    if (name === 'QUOTIENT') {
      arity(2);
      if (num(1) === 0) throw new CellError('#DIV/0!');
      return Math.trunc(num(0) / num(1));
    }
    if (['SIGN', 'EVEN', 'ODD', 'ISEVEN', 'ISODD']
      .includes(name)) {
      arity(1);
      const value = num(0);
      if (name === 'SIGN') return Math.sign(value);
      if (name === 'ISEVEN' || name === 'ISODD') {
        const even = Math.trunc(value) % 2 === 0;
        return name === 'ISEVEN' ? even : !even;
      }
      let whole = Math.ceil(Math.abs(value));
      const wantEven = name === 'EVEN';
      if ((whole % 2 === 0) !== wantEven) whole += 1;
      return value ? Math.sign(value) * whole
        : (wantEven ? 0 : 1);
    }
    if (name === 'PI') { arity(0); return Math.PI; }
    if (name === 'RAND' || name === 'RANDBETWEEN') {
      // Volatile, honestly (P37-OFFICE): a fresh draw on
      // every recalculation (every grid recompute here,
      // every evaluate pass in Python), never a faked
      // fixed value. Within one pass a cell's value is
      // cached like any other, so two cells reading one
      // RAND cell agree, as in Excel; =RAND()=RAND() in
      // one formula draws twice, also as in Excel.
      if (name === 'RAND') { arity(0); return Math.random(); }
      arity(2);
      const low = Math.trunc(num(0));
      const high = Math.trunc(num(1));
      if (low > high) throw new CellError('#NUM!');
      if (high - low > 9007199254740991) {
        throw new CellError('#VALUE!');
      }
      return low + Math.floor(Math.random() * (high - low + 1));
    }
    if (['EXP', 'LN', 'LOG10', 'LOG', 'SIN', 'COS', 'TAN',
      'ASIN', 'ACOS', 'ATAN', 'ATAN2', 'DEGREES', 'RADIANS']
      .includes(name)) {
      if (name === 'LOG') arity(1, 2);
      else if (name === 'ATAN2') arity(2);
      else arity(1);
      const value = num(0);
      if (name === 'EXP') return guard(Math.exp(value));
      if (['LN', 'LOG10', 'LOG'].includes(name)) {
        if (value <= 0) throw new CellError('#NUM!');
        if (name === 'LN') return guard(Math.log(value));
        if (name === 'LOG10') return guard(Math.log10(value));
        const base = args.length === 2 ? num(1) : 10;
        if (base <= 0 || base === 1) throw new CellError('#NUM!');
        return guard(Math.log(value) / Math.log(base));
      }
      if (name === 'ASIN' || name === 'ACOS') {
        if (value < -1 || value > 1) throw new CellError('#NUM!');
        return guard(Math[name.toLowerCase()](value));
      }
      // Excel ATAN2(x, y): the angle to (x, y).
      if (name === 'ATAN2') return guard(Math.atan2(num(1), value));
      if (name === 'DEGREES') return guard(value * 180 / Math.PI);
      if (name === 'RADIANS') return guard(value * Math.PI / 180);
      return guard(Math[name.toLowerCase()](value));
    }
    if (['GCD', 'LCM', 'FACT', 'COMBIN', 'PERMUT']
      .includes(name)) {
      if (name === 'FACT') {
        arity(1);
        const count = Math.trunc(num(0));
        if (count < 0) throw new CellError('#NUM!');
        if (count > 170) throw new CellError('#VALUE!');
        let result = 1;
        for (let i = 2; i <= count; i += 1) result *= i;
        return guard(result);
      }
      if (name === 'COMBIN' || name === 'PERMUT') {
        arity(2);
        const total = Math.trunc(num(0));
        const pick = Math.trunc(num(1));
        if (total < 0 || pick < 0 || pick > total) {
          throw new CellError('#NUM!');
        }
        let result = 1;
        const steps = name === 'COMBIN'
          ? Math.min(pick, total - pick) : pick;
        for (let i = 0; i < steps; i += 1) {
          result = result * (total - i)
            / (name === 'COMBIN' ? i + 1 : 1);
          guard(result);
        }
        return guard(result);
      }
      if (!args.length) throw new CellError('#VALUE!');
      const values = numsOf(args).map((v) => Math.trunc(v));
      if (values.some((v) => v < 0)) throw new CellError('#NUM!');
      const gcd = (a, b) => (b ? gcd(b, a % b) : a);
      if (name === 'GCD') return values.reduce(gcd, 0);
      let result = 1;
      for (const value of values) {
        if (value === 0) return 0;
        result = guard(result * value / gcd(result, value));
      }
      return values.length ? result : 0;
    }
    if (name === 'XOR') {
      if (!args.length) throw new CellError('#VALUE!');
      const vals = this.logicalValues(args, sheetIdx);
      if (!vals.length) throw new CellError('#VALUE!');
      return vals.filter(Boolean).length % 2 === 1;
    }
    if (['ISLOGICAL', 'ISNONTEXT', 'TYPE', 'N', 'T']
      .includes(name)) {
      arity(1);
      if (name === 'TYPE') {
        let value;
        try {
          value = this.node(args[0], sheetIdx);
        } catch (error) {
          if (error instanceof CellError
            && error.code !== '#CALC!') return 16;
          throw error;
        }
        if (value instanceof LambdaValue) {
          throw new CellError('#CALC!');
        }
        if (Array.isArray(value)) return 64;
        if (typeof value === 'boolean') return 4;
        if (typeof value === 'string') return 2;
        return 1;
      }
      if (name === 'ISLOGICAL' || name === 'ISNONTEXT') {
        let value;
        try {
          value = scalar(0);
        } catch (err) {
          // P51B87-F: an error is not logical, not text.
          if (err instanceof CellError) return name === 'ISNONTEXT';
          throw err;
        }
        if (name === 'ISLOGICAL') return typeof value === 'boolean';
        return typeof value !== 'string';
      }
      const value = scalar(0);
      if (name === 'T') {
        return typeof value === 'string' ? value : '';
      }
      if (typeof value === 'boolean') return value ? 1 : 0;
      if (value instanceof Date) {
        return (value.getTime() - SERIAL_EPOCH) / 86400000;
      }
      if (typeof value === 'number') return value;
      return 0;
    }
    if (['CHAR', 'CODE', 'CLEAN'].includes(name)) {
      arity(1);
      if (name === 'CHAR') {
        const code = Math.trunc(num(0));
        if (code < 1 || code > 255) {
          throw new CellError('#VALUE!');
        }
        return String.fromCharCode(code);
      }
      const text = valueToText(scalar(0));
      if (name === 'CODE') {
        if (!text) throw new CellError('#VALUE!');
        return text.codePointAt(0);
      }
      return [...text].filter(
        (ch) => ch.codePointAt(0) >= 32).join('');
    }
    if (name === 'TEXTBEFORE' || name === 'TEXTAFTER') {
      arity(2, 6);
      const text = valueToText(scalar(0));
      const delimiter = valueToText(scalar(1));
      const instance = args.length >= 3 ? Math.trunc(num(2)) : 1;
      const fold = args.length >= 4 && num(3) !== 0;
      const matchEnd = args.length >= 5 && num(4) !== 0;
      if (instance === 0) throw new CellError('#VALUE!');
      if (delimiter === '') {
        return name === 'TEXTBEFORE' ? '' : text;
      }
      const haystack = fold ? text.toLowerCase() : text;
      const needle = fold ? delimiter.toLowerCase() : delimiter;
      const starts = [];
      let at = haystack.indexOf(needle);
      while (at >= 0) {
        starts.push(at);
        at = haystack.indexOf(needle, at + needle.length);
      }
      if (matchEnd) starts.push(text.length);
      const pick = instance > 0
        ? instance - 1 : starts.length + instance;
      if (pick < 0 || pick >= starts.length) {
        if (args.length === 6) return scalar(5);
        throw new CellError('#N/A');
      }
      at = starts[pick];
      if (name === 'TEXTBEFORE') return text.slice(0, at);
      return text.slice(at + (at === text.length
        ? 0 : delimiter.length));
    }
    if (['HOUR', 'MINUTE', 'SECOND', 'TIMEVALUE']
      .includes(name)) {
      arity(1);
      if (name === 'TIMEVALUE') {
        return guard(clockFraction(scalar(0)));
      }
      const value = scalar(0);
      let parts;
      if (value instanceof Date) {
        parts = [value.getUTCHours(), value.getUTCMinutes(),
          value.getUTCSeconds()];
      } else if (typeof value === 'string') {
        const total = Math.trunc(
          clockFraction(value) * 86400 + 1e-6);
        parts = [Math.trunc(total / 3600),
          Math.trunc(total % 3600 / 60), total % 60];
      } else {
        const number = toNumber(value);
        if (number < 0) throw new CellError('#NUM!');
        const total = Math.trunc((number % 1) * 86400 + 1e-6);
        parts = [Math.trunc(total / 3600),
          Math.trunc(total % 3600 / 60), total % 60];
      }
      return parts[['HOUR', 'MINUTE', 'SECOND'].indexOf(name)];
    }
    if (name === 'TEXTSPLIT') {
      return this.textsplitCall(args, sheetIdx);
    }
    if (['REGEXTEST', 'REGEXEXTRACT', 'REGEXREPLACE']
      .includes(name)) {
      return this.regexCall(name, args, sheetIdx);
    }
    if (['DATEDIF', 'DAYS', 'NETWORKDAYS', 'WORKDAY',
      'WEEKNUM', 'ISOWEEKNUM', 'YEARFRAC',
      'NETWORKDAYS.INTL', 'WORKDAY.INTL', 'DAYS360']
      .includes(name)) {
      return this.workdayCall(name, args, sheetIdx);
    }
    if (name === 'XMATCH' || name === 'LOOKUP') {
      return this.xmatchCall(name, args, sheetIdx);
    }
    if (['CHOOSECOLS', 'CHOOSEROWS', 'WRAPROWS', 'WRAPCOLS']
      .includes(name)) {
      return this.shapeCall(name, args, sheetIdx);
    }
    throw new CellError('#NAME?');
  }
  textsplitCall(args, sheetIdx) {
    // TEXTSPLIT (P37-OFFICE), mirroring Python: spills
    // right by columns, down by rows, a grid by both;
    // ragged rows pad #N/A unless a pad is named; an
    // empty-string delimiter means no split on that axis.
    if (args.length < 2 || args.length > 6) {
      throw new CellError('#VALUE!');
    }
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const text = valueToText(scalar(0));
    const delimiters = (index) => {
      if (index >= args.length) return [];
      return this.flat(args.slice(index, index + 1), sheetIdx)
        .map((v) => valueToText(v)).filter((d) => d !== '');
    };
    const colDelims = delimiters(1);
    const rowDelims = delimiters(2);
    if (!colDelims.length && !rowDelims.length) {
      throw new CellError('#VALUE!');
    }
    const ignoreEmpty = args.length >= 4
      && toNumber(scalar(3)) !== 0;
    let fold = false;
    if (args.length >= 5) {
      const mode = Math.trunc(toNumber(scalar(4)));
      if (mode !== 0 && mode !== 1) {
        throw new CellError('#VALUE!');
      }
      fold = mode === 1;
    }
    const pad = args.length === 6 ? scalar(5) : '#N/A';
    const split = (value, delims) => {
      if (!delims.length) return [value];
      const haystack = fold ? value.toLowerCase() : value;
      const pieces = [];
      let start = 0;
      for (;;) {
        let bestAt = null;
        let bestDelim = null;
        for (const delim of delims) {
          const needle = fold ? delim.toLowerCase() : delim;
          const at = haystack.indexOf(needle, start);
          if (at >= 0 && (bestAt === null || at < bestAt
            || (at === bestAt
              && delim.length > bestDelim.length))) {
            bestAt = at;
            bestDelim = delim;
          }
        }
        if (bestAt === null) {
          pieces.push(value.slice(start));
          return pieces;
        }
        pieces.push(value.slice(start, bestAt));
        start = bestAt + bestDelim.length;
        if (pieces.length > MAX_RANGE_CELLS) {
          throw new CellError('#VALUE!');
        }
      }
    };
    let rows = split(text, rowDelims).map((line) => {
      const row = split(line, colDelims);
      return ignoreEmpty
        ? row.filter((piece) => piece !== '') : row;
    });
    if (ignoreEmpty) rows = rows.filter((row) => row.length);
    if (!rows.length || !rows.some((row) => row.length)) {
      throw new CellError('#CALC!');
    }
    const width = Math.max(...rows.map((row) => row.length));
    if (rows.length * width > MAX_RANGE_CELLS) {
      throw new CellError('#VALUE!');
    }
    for (const row of rows) {
      while (row.length < width) row.push(pad);
    }
    return arrayFromGrid(rows);
  }
  regexCall(name, args, sheetIdx) {
    // REGEXTEST / REGEXEXTRACT / REGEXREPLACE (P37-OFFICE)
    // on the bounded Pike-VM engine; case_sensitivity 0
    // (default) is case-sensitive, 1 ignores case.
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const caseFlag = (index) => {
      if (index >= args.length) return false;
      const mode = Math.trunc(toNumber(scalar(index)));
      if (mode !== 0 && mode !== 1) {
        throw new CellError('#VALUE!');
      }
      return mode === 1;
    };
    // Match slots count code points; slice by code points.
    const slice = (text, begin, end) => [...text]
      .slice(begin, end).join('');
    if (name === 'REGEXTEST') {
      if (args.length < 2 || args.length > 3) {
        throw new CellError('#VALUE!');
      }
      const compiled = regexCompile(
        valueToText(scalar(1)), caseFlag(2));
      return regexMatches(compiled,
        valueToText(scalar(0))).length > 0;
    }
    if (name === 'REGEXEXTRACT') {
      if (args.length < 2 || args.length > 4) {
        throw new CellError('#VALUE!');
      }
      const text = valueToText(scalar(0));
      const mode = args.length >= 3
        ? Math.trunc(toNumber(scalar(2))) : 0;
      if (![0, 1, 2].includes(mode)) {
        throw new CellError('#VALUE!');
      }
      const compiled = regexCompile(
        valueToText(scalar(1)), caseFlag(3));
      const found = regexMatches(compiled, text);
      if (!found.length) throw new CellError('#N/A');
      if (mode === 0) return slice(text, found[0][0], found[0][1]);
      if (mode === 1) {
        // All matches spill across the row, as in Excel.
        return arrayFromGrid([found.map(
          ([begin, end]) => slice(text, begin, end))]);
      }
      if (compiled[1] === 0) throw new CellError('#VALUE!');
      const slots = found[0][2];
      const groups = [];
      for (let g = 1; g <= compiled[1]; g += 1) {
        groups.push(slots[2 * g] === null ? ''
          : slice(text, slots[2 * g], slots[2 * g + 1]));
      }
      return arrayFromGrid([groups]);
    }
    // REGEXREPLACE(text, pattern, replacement,
    // [occurrence], [case_sensitivity]); occurrence 0 or
    // omitted replaces every match.
    if (args.length < 3 || args.length > 5) {
      throw new CellError('#VALUE!');
    }
    const text = valueToText(scalar(0));
    const replacement = valueToText(scalar(2));
    const occurrence = args.length >= 4
      ? Math.trunc(toNumber(scalar(3))) : 0;
    if (occurrence < 0) throw new CellError('#VALUE!');
    const compiled = regexCompile(
      valueToText(scalar(1)), caseFlag(4));
    const found = regexMatches(compiled, text);
    if (occurrence > found.length) return text;
    const chosen = occurrence === 0
      ? found : [found[occurrence - 1]];
    const expand = ([begin, end, slots]) => {
      let out = '';
      let i = 0;
      while (i < replacement.length) {
        const ch = replacement[i];
        if (ch !== '$' || i + 1 >= replacement.length) {
          out += ch;
          i += 1;
          continue;
        }
        const nxt = replacement[i + 1];
        if (nxt === '$') { out += '$'; i += 2; } else if (nxt === '&') {
          out += slice(text, begin, end); i += 2;
        } else if (nxt === '`') {
          out += slice(text, 0, begin); i += 2;
        } else if (nxt === "'") {
          out += slice(text, end); i += 2;
        } else if (/\d/.test(nxt)) {
          let digits = nxt;
          if (i + 2 < replacement.length
            && /\d/.test(replacement[i + 2])
            && Number(digits + replacement[i + 2])
              <= compiled[1]) {
            digits += replacement[i + 2];
          }
          const group = Number(digits);
          if (group === 0 || group > compiled[1]) {
            out += '$';
            i += 1;
          } else {
            if (slots[2 * group] !== null) {
              out += slice(text, slots[2 * group],
                slots[2 * group + 1]);
            }
            i += 1 + digits.length;
          }
        } else {
          out += '$';
          i += 1;
        }
      }
      return out;
    };
    const pieces = [];
    let cursor = 0;
    for (const hit of chosen) {
      pieces.push(slice(text, cursor, hit[0]));
      pieces.push(expand(hit));
      cursor = hit[1];
    }
    pieces.push(slice(text, cursor));
    return guard(pieces.join(''));
  }
  workdayIntlCall(name, args, sheetIdx, first) {
    // NETWORKDAYS.INTL / WORKDAY.INTL (P37-OFFICE): the
    // weekend is a code (1-7, 11-17) or a seven-character
    // Monday-first 0/1 string. ODS COM.MICROSOFT.*
    // calculates in LibreOffice 24.2 (verified).
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const dayMs = (d) => Date.UTC(
      d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
    if (args.length < 2 || args.length > 4) {
      throw new CellError('#VALUE!');
    }
    let weekend = new Set([5, 6]); // Monday=0 .. Sunday=6
    if (args.length >= 3) {
      const raw = scalar(2);
      if (typeof raw === 'string'
        && /^[01]{7}$/.test(raw.trim())) {
        weekend = new Set([...raw.trim()]
          .map((mark, day) => (mark === '1' ? day : -1))
          .filter((day) => day >= 0));
      } else if (typeof raw === 'string'
        && raw.trim() !== '' && !NUM_RE.test(raw.trim())) {
        throw new CellError('#VALUE!');
      } else {
        const code = Math.trunc(toNumber(raw));
        const table = { 1: [5, 6], 2: [6, 0], 3: [0, 1],
          4: [1, 2], 5: [2, 3], 6: [3, 4], 7: [4, 5],
          11: [6], 12: [0], 13: [1], 14: [2], 15: [3],
          16: [4], 17: [5] };
        if (!(code in table)) throw new CellError('#VALUE!');
        weekend = new Set(table[code]);
      }
    }
    const holidays = new Set();
    if (args.length === 4) {
      for (const value of this.flat(args.slice(3), sheetIdx)) {
        if (value !== null && value !== undefined
          && value !== '') holidays.add(dayMs(asDate(value)));
      }
    }
    const monday0 = (d) => (d.getUTCDay() + 6) % 7;
    if (name === 'NETWORKDAYS.INTL') {
      let start = first;
      let end = asDate(scalar(1));
      let sign = 1;
      if (dayMs(end) < dayMs(start)) {
        [start, end] = [end, start]; sign = -1;
      }
      const span = Math.round(
        (dayMs(end) - dayMs(start)) / 86400000) + 1;
      let count = Math.floor(span / 7) * (7 - weekend.size);
      for (let extra = 0; extra < span % 7; extra += 1) {
        const day = new Date(dayMs(start)
          + (Math.floor(span / 7) * 7 + extra) * 86400000);
        if (!weekend.has(monday0(day))) count += 1;
      }
      for (const holiday of holidays) {
        const day = new Date(holiday);
        if (holiday >= dayMs(start) && holiday <= dayMs(end)
          && !weekend.has(monday0(day))) count -= 1;
      }
      return sign * count;
    }
    const days = Math.trunc(toNumber(scalar(1)));
    if (Math.abs(days) > 200000) throw new CellError('#NUM!');
    if (days === 0) return first;
    if (weekend.size === 7) throw new CellError('#VALUE!');
    const step = days > 0 ? 1 : -1;
    let remaining = Math.abs(days);
    let day = new Date(dayMs(first));
    while (remaining) {
      day = new Date(day.getTime() + step * 86400000);
      if (!weekend.has(monday0(day))
        && !holidays.has(day.getTime())) remaining -= 1;
    }
    return day;
  }
  workdayCall(name, args, sheetIdx) {
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    const dayMs = (d) => Date.UTC(
      d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
    if (name === 'ISOWEEKNUM') {
      if (args.length !== 1) throw new CellError('#VALUE!');
      return isoWeek(asDate(scalar(0)));
    }
    if (name === 'WEEKNUM') {
      if (args.length < 1 || args.length > 2) {
        throw new CellError('#VALUE!');
      }
      const day = asDate(scalar(0));
      const kind = args.length === 2 ? Math.trunc(num(1)) : 1;
      if (kind === 21) return isoWeek(day);
      const starts = { 1: 6, 2: 0, 11: 0, 12: 1, 13: 2,
        14: 3, 15: 4, 16: 5, 17: 6 };
      if (!(kind in starts)) throw new CellError('#NUM!');
      const jan1 = new Date(Date.UTC(day.getUTCFullYear(), 0, 1));
      const monday0 = (jan1.getUTCDay() + 6) % 7;
      const offset = (monday0 - starts[kind] + 7) % 7;
      const span = Math.round(
        (dayMs(day) - jan1.getTime()) / 86400000);
      return Math.floor((span + offset) / 7) + 1;
    }
    if (args.length < 2) throw new CellError('#VALUE!');
    const first = asDate(scalar(0));
    if (name === 'DAYS') {
      if (args.length !== 2) throw new CellError('#VALUE!');
      return Math.round((dayMs(first)
        - dayMs(asDate(scalar(1)))) / 86400000);
    }
    if (name === 'DATEDIF') {
      if (args.length !== 3) throw new CellError('#VALUE!');
      const end = asDate(scalar(1));
      const unit = valueToText(scalar(2)).trim().toUpperCase();
      if (dayMs(end) < dayMs(first)
        || !['Y', 'M', 'D', 'YM', 'YD', 'MD'].includes(unit)) {
        throw new CellError('#NUM!');
      }
      const span = Math.round(
        (dayMs(end) - dayMs(first)) / 86400000);
      if (unit === 'D') return span;
      const before = end.getUTCMonth() < first.getUTCMonth()
        || (end.getUTCMonth() === first.getUTCMonth()
          && end.getUTCDate() < first.getUTCDate());
      const years = end.getUTCFullYear()
        - first.getUTCFullYear() - (before ? 1 : 0);
      const months = (end.getUTCFullYear()
        - first.getUTCFullYear()) * 12
        + end.getUTCMonth() - first.getUTCMonth()
        - (end.getUTCDate() < first.getUTCDate() ? 1 : 0);
      if (unit === 'Y') return years;
      if (unit === 'M') return months;
      if (unit === 'YM') return months % 12;
      const anchor = unit === 'MD'
        ? addMonths(first, months) : addMonths(first, years * 12);
      return Math.round((dayMs(end) - dayMs(anchor)) / 86400000);
    }
    if (name === 'DAYS360') {
      // DAYS360(start, end, [european]) (P38-OFFICE),
      // mirroring Python: US/NASD by default (February's
      // last day / the 31st start counts as the 30th; an
      // end on the 31st counts as the 30th only when the
      // adjusted start is 30th or later), European caps
      // both at 30; reversed dates answer negative.
      if (args.length < 2 || args.length > 3) {
        throw new CellError('#VALUE!');
      }
      const end = asDate(scalar(1));
      const european = args.length === 3 && toBool(scalar(2));
      let d1 = first.getUTCDate(); let d2 = end.getUTCDate();
      if (european) {
        d1 = Math.min(d1, 30); d2 = Math.min(d2, 30);
      } else {
        const febLast = first.getUTCMonth() === 1
          && new Date(dayMs(first) + 86400000)
            .getUTCMonth() === 2;
        if (febLast || d1 === 31) d1 = 30;
        if (d2 === 31 && d1 >= 30) d2 = 30;
      }
      return (end.getUTCFullYear() - first.getUTCFullYear())
        * 360 + (end.getUTCMonth() - first.getUTCMonth())
        * 30 + d2 - d1;
    }
    if (name === 'YEARFRAC') {
      if (args.length < 2 || args.length > 3) {
        throw new CellError('#VALUE!');
      }
      const basis = args.length === 3
        ? Math.trunc(num(2)) : 0;
      if (![0, 1, 2, 3, 4].includes(basis)) {
        throw new CellError('#NUM!');
      }
      return guard(yearfrac(first, asDate(scalar(1)), basis));
    }
    if (name === 'NETWORKDAYS.INTL'
      || name === 'WORKDAY.INTL') {
      return this.workdayIntlCall(name, args, sheetIdx, first);
    }
    const holidays = new Set();
    if (args.length === 3) {
      for (const value of this.flat(args.slice(2), sheetIdx)) {
        if (value !== null && value !== undefined
          && value !== '') holidays.add(dayMs(asDate(value)));
      }
    } else if (args.length !== 2) {
      throw new CellError('#VALUE!');
    }
    if (name === 'NETWORKDAYS') {
      let start = first;
      let end = asDate(scalar(1));
      let sign = 1;
      if (dayMs(end) < dayMs(start)) {
        [start, end] = [end, start]; sign = -1;
      }
      const span = Math.round(
        (dayMs(end) - dayMs(start)) / 86400000) + 1;
      let count = Math.floor(span / 7) * 5;
      for (let extra = 0; extra < span % 7; extra += 1) {
        const day = new Date(dayMs(start)
          + (Math.floor(span / 7) * 7 + extra) * 86400000);
        if (day.getUTCDay() >= 1 && day.getUTCDay() <= 5) {
          count += 1;
        }
      }
      for (const holiday of holidays) {
        const day = new Date(holiday);
        if (holiday >= dayMs(start) && holiday <= dayMs(end)
          && day.getUTCDay() >= 1 && day.getUTCDay() <= 5) {
          count -= 1;
        }
      }
      return sign * count;
    }
    const days = Math.trunc(num(1));
    if (Math.abs(days) > 200000) throw new CellError('#NUM!');
    const step = days >= 0 ? 1 : -1;
    let remaining = Math.abs(days);
    let day = new Date(dayMs(first));
    while (remaining) {
      day = new Date(day.getTime() + step * 86400000);
      if (day.getUTCDay() >= 1 && day.getUTCDay() <= 5
        && !holidays.has(day.getTime())) remaining -= 1;
    }
    return day;
  }
  xmatchCall(name, args, sheetIdx) {
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    if (name === 'LOOKUP') {
      if (args.length < 2 || args.length > 3) {
        throw new CellError('#VALUE!');
      }
      const grid = this.grid(args[1], sheetIdx, true);
      let line; let values;
      if (args.length === 3) {
        const result = this.grid(args[2], sheetIdx, true);
        line = grid.length > 1
          ? grid.map((r) => r[0]) : [...grid[0]];
        values = result.length > 1
          ? result.map((r) => r[0]) : [...result[0]];
      } else if (grid[0].length > grid.length) {
        line = [...grid[0]]; values = [...grid[grid.length - 1]];
      } else {
        line = grid.map((r) => r[0]);
        values = grid.map((r) => r[r.length - 1]);
      }
      const pos = this.lookupPosition(scalar(0), line, 'floor');
      if (pos === null || pos >= values.length) {
        throw new CellError('#N/A');
      }
      const value = values[pos];
      if (value instanceof CellError) throw value;
      return value === null || value === undefined ? 0 : value;
    }
    if (args.length < 2 || args.length > 4) {
      throw new CellError('#VALUE!');
    }
    const grid = this.grid(args[1], sheetIdx, true);
    if (grid.length > 1 && grid[0].length > 1) {
      throw new CellError('#VALUE!');
    }
    const line = grid.length > 1
      ? grid.map((r) => r[0]) : [...grid[0]];
    const matchMode = args.length >= 3 ? Math.trunc(num(2)) : 0;
    const searchMode = args.length === 4 ? Math.trunc(num(3)) : 1;
    if (![0, -1, 1, 2].includes(matchMode)
      || ![1, -1, 2, -2].includes(searchMode)) {
      throw new CellError('#VALUE!');
    }
    const lookup = scalar(0);
    if (matchMode === 0 || matchMode === 2) {
      const order = line.map((_, i) => i);
      if (searchMode < 0) order.reverse();
      for (const i of order) {
        if (lookupEqual(lookup, line[i], matchMode === 2)) {
          return i + 1;
        }
      }
      throw new CellError('#N/A');
    }
    let best = null;
    for (let i = 0; i < line.length; i += 1) {
      const value = line[i];
      if (value === null || value === undefined
        || value === '' || value instanceof CellError) continue;
      if (lookupEqual(lookup, value)) return i + 1;
      const side = matchMode === -1 ? '<=' : '>=';
      const closer = matchMode === -1 ? '>=' : '<=';
      if (compareValues(side, value, lookup)
        && (best === null
          || compareValues(closer, value, line[best]))) {
        best = i;
      }
    }
    if (best === null) throw new CellError('#N/A');
    return best + 1;
  }
  shapeCall(name, args, sheetIdx) {
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    if (name === 'CHOOSECOLS' || name === 'CHOOSEROWS') {
      if (args.length < 2) throw new CellError('#VALUE!');
      const grid = this.grid(args[0], sheetIdx);
      const lines = name === 'CHOOSECOLS'
        ? grid[0].map((_, c) => grid.map((r) => r[c])) : grid;
      const picked = [];
      for (let i = 1; i < args.length; i += 1) {
        for (const value of this.flat([args[i]], sheetIdx)) {
          const index = Math.trunc(toNumber(value));
          if (index === 0 || Math.abs(index) > lines.length) {
            throw new CellError('#VALUE!');
          }
          picked.push(index > 0
            ? lines[index - 1] : lines[lines.length + index]);
        }
      }
      if (!picked.length) throw new CellError('#VALUE!');
      if (name === 'CHOOSEROWS') return arrayFromGrid(picked);
      return arrayFromGrid(grid.map(
        (_, r) => picked.map((line) => line[r])));
    }
    if (args.length < 2 || args.length > 3) {
      throw new CellError('#VALUE!');
    }
    const values = this.flat(args.slice(0, 1), sheetIdx);
    const wrap = Math.trunc(num(1));
    if (wrap < 1 || !values.length) {
      throw new CellError('#VALUE!');
    }
    const pad = args.length === 3 ? scalar(2) : '#N/A';
    const lines = [];
    for (let i = 0; i < values.length; i += wrap) {
      const line = values.slice(i, i + wrap);
      while (line.length < wrap) line.push(pad);
      lines.push(line);
    }
    if (name === 'WRAPROWS') return arrayFromGrid(lines);
    return arrayFromGrid(Array.from({ length: wrap },
      (_, r) => lines.map((line) => line[r])));
  }
  refArg(node, sheetIdx) {
    // P51B102-F mirroring Python: an @/SINGLE pick of a
    // cell is a reference argument (COUNT/SUM ignore its
    // text/boolean/error); @5/@"x" stay direct scalars
    // and a no-intersection pick stays #VALUE!.
    if (['ref', 'range', 'range3d', 'name', 'spill', 'rangeof',
      'table'].includes(node.k)) return true;
    let operand = null;
    if (node.k === 'implicit') operand = node.v;
    else if (node.k === 'call' && node.name === 'SINGLE'
        && node.args.length === 1) operand = node.args[0];
    if (!operand || this.implicitMulti(operand, sheetIdx)) {
      return false;
    }
    try {
      this.implicitBounds(operand, sheetIdx);
    } catch { return false; }
    return true;
  }
  logicalValues(args, sheetIdx) {
    // P51B88-F: text/empty through a reference, range,
    // name, spill or array are ignored; direct text still
    // #VALUE!s, omitted still FALSE, errors propagate.
    const out = [];
    for (const arg of args) {
      const value = this.node(arg, sheetIdx);
      if (value instanceof LambdaValue) throw new CellError('#CALC!');
      if (Array.isArray(value) || this.refArg(arg, sheetIdx)) {
        const items = Array.isArray(value) ? value : [value];
        for (const item of items) {
          if (item instanceof CellError) throw item;
          if (item instanceof LambdaValue) {
            throw new CellError('#CALC!');
          }
          if (item === null || item === undefined
              || (typeof item === 'string' && !value.isConst)) continue;
          if (typeof item === 'boolean') out.push(item);
          else if (item instanceof Date) out.push(true);
          else if (typeof item === 'number') out.push(item !== 0);
          else if (item === MISSING) out.push(false);
          else out.push(toBool(item));
        }
      } else out.push(toBool(value));
    }
    return out;
  }
  flat(args, sheetIdx) {
    const out = [];
    for (const arg of args) {
      const v = this.node(arg, sheetIdx);
      if (v instanceof LambdaValue) throw new CellError('#CALC!');
      if (Array.isArray(v)) out.push(...v); else out.push(v);
    }
    if (out.some((v) => v instanceof LambdaValue)) {
      throw new CellError('#CALC!');
    }
    return out;
  }
  aggNumbers(args, sheetIdx, strict = true) {
    // P51B86-F mirror of backend agg_numbers: direct
    // scalars coerce/error, reference/range/name/array
    // booleans and text are ignored as before.
    const out = [];
    for (const arg of args) {
      let value;
      if (!strict && this.refArg(arg, sheetIdx)) {
        // P51B87-F: COUNT ignores error cells arriving
        // through a reference; a direct error propagates.
        this.tolerant += 1;
        try {
          value = this.node(arg, sheetIdx);
        } catch (err) {
          if (!(err instanceof CellError)) throw err;
          continue;
        } finally {
          this.tolerant -= 1;
        }
      } else {
        value = this.node(arg, sheetIdx);
      }
      if (value instanceof LambdaValue) throw new CellError('#CALC!');
      if (Array.isArray(value)) {
        for (const item of value) {
          if (item instanceof CellError) {
            if (strict || value.isConst) throw item;
            continue;
          }
          if (value.isConst && typeof item === 'boolean') {
            out.push(item ? 1 : 0); continue;
          }
          if (value.isConst && typeof item === 'string') continue;
          const n = aggNumber(item);
          if (n !== null) out.push(n);
        }
      } else if (this.refArg(arg, sheetIdx)) {
        if (value instanceof CellError) {
          if (strict) throw value;
          continue;
        }
        const n = aggNumber(value);
        if (n !== null) out.push(n);
      } else {
        const n = directNumber(value, strict);
        if (n !== null) out.push(n);
      }
    }
    return out;
  }
  call(node, sheetIdx) {
    const { name, args } = node;
    if (node.sheet !== null && node.sheet !== undefined) {
      return this.callDefinedName(node.sheet, name, args, sheetIdx);
    }
    if (['AVERAGEA', 'MAXA', 'MINA', 'MIRR', 'EFFECT',
      'NOMINAL',
      // P39-OFFICE financial tail, same rule.
      'DOLLARDE', 'DOLLARFR', 'FVSCHEDULE', 'CUMIPMT',
      'CUMPRINC', 'ISPMT', 'PDURATION', 'RRI', 'DB',
      'VDB', 'DISC', 'INTRATE', 'RECEIVED', 'TBILLEQ',
      'TBILLPRICE', 'TBILLYIELD'].includes(name)
      && (this.letEnv.some(
        (frame) => name.toLowerCase() in frame)
        || this.nameEntry(null, name, sheetIdx)[1])) {
      // P38-OFFICE: an existing defined name / LET
      // variable with this spelling keeps calling it,
      // mirroring the Python engine.
      return this.callDefinedName(null, name, args, sheetIdx);
    }
    if (name === 'SINGLE') {
      // P51B102-F legacy implicit intersection.
      if (args.length !== 1) throw new CellError('#VALUE!');
      return this.implicitValue(args[0], sheetIdx);
    }
    if (name === 'LET') return this.letCall(args, sheetIdx);
    if (name === 'LAMBDA') return this.lambdaCall(args, sheetIdx);
    if (['MAP', 'REDUCE', 'SCAN', 'BYROW', 'BYCOL', 'MAKEARRAY']
      .includes(name)) {
      return this.lambdaHelperCall(name, args, sheetIdx);
    }
    if (name === 'ISOMITTED') {
      if (args.length !== 1 || args[0].k !== 'name'
        || args[0].sheet !== null) throw new CellError('#VALUE!');
      let key = args[0].name.toLowerCase();
      if (key.startsWith('_xlpm.')) key = key.slice(6);
      for (let i = this.letEnv.length - 1; i >= 0; i -= 1) {
        if (key in this.letEnv[i]) {
          return this.letEnv[i][key] === OMITTED;
        }
      }
      throw new CellError('#NAME?');
    }
    const scalar = (i) => this.scalar(args[i], sheetIdx);
    const num = (i) => toNumber(scalar(i));
    if (name === 'IF') {
      // P51B105-F branch keeps its shape (SUM(IF(TRUE,
      // A1:B2)) / union / 3D, IF(TRUE,SEQUENCE(3)) spill).
      if (args.length < 2 || args.length > 3) throw new CellError('#VALUE!');
      if (toBool(scalar(0))) return this.node(args[1], sheetIdx);
      return args.length === 3
        ? this.node(args[2], sheetIdx) : false;
    }
    if (name === 'IFERROR') {
      if (args.length !== 2) throw new CellError('#VALUE!');
      try { return this.node(args[0], sheetIdx); } catch (err) {
        if (err instanceof CellError) {
          return this.node(args[1], sheetIdx);
        }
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
      try { return this.node(args[0], sheetIdx); } catch (err) {
        if (err instanceof CellError && err.code === '#N/A') {
          return this.node(args[1], sheetIdx);
        }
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
    if (name === 'NA') {
      if (args.length) throw new CellError('#VALUE!');
      throw new CellError('#N/A');
    }
    if (name === 'IFS') {
      if (args.length < 2 || args.length % 2) throw new CellError('#VALUE!');
      for (let i = 0; i < args.length; i += 2) {
        if (toBool(scalar(i))) return this.node(args[i + 1], sheetIdx);
      }
      throw new CellError('#N/A');
    }
    if (name === 'SWITCH') {
      if (args.length < 3) throw new CellError('#VALUE!');
      const wanted = scalar(0);
      const rest = args.slice(1);
      const pairs = Math.floor(rest.length / 2);
      for (let i = 0; i < pairs; i += 1) {
        if (compareValues('=', wanted, this.scalar(rest[2 * i], sheetIdx))) {
          return this.node(rest[2 * i + 1], sheetIdx);
        }
      }
      if (rest.length % 2) return this.node(rest[rest.length - 1], sheetIdx);
      throw new CellError('#N/A');
    }
    if (name === 'CHOOSE') {
      if (args.length < 2) throw new CellError('#VALUE!');
      const pick = Math.trunc(toNumber(scalar(0)));
      if (pick < 1 || pick > args.length - 1) throw new CellError('#VALUE!');
      return this.node(args[pick], sheetIdx);
    }
    if (name === 'ROW' || name === 'COLUMN') {
      if (!args.length) {
        if (!this.current) throw new CellError('#VALUE!');
        return name === 'ROW' ? this.current.row : this.current.col;
      }
      if (args.length === 1) {
        const bounds = this.refBounds(args[0], sheetIdx);
        // P43-OFFICE: ROW/COLUMN of a range is the
        // array of its row/column numbers, as in
        // Excel; a single cell stays scalar.
        if (name === 'ROW' && bounds.r2 > bounds.r1) {
          const rows = [];
          for (let r = bounds.r1; r <= bounds.r2; r += 1) {
            rows.push(r);
          }
          return makeArray(rows, rows.length, 1);
        }
        if (name === 'COLUMN' && bounds.c2 > bounds.c1) {
          const cols = [];
          for (let c = bounds.c1; c <= bounds.c2; c += 1) {
            cols.push(c);
          }
          return makeArray(cols, 1, cols.length);
        }
        return name === 'ROW' ? bounds.r1 : bounds.c1;
      }
      throw new CellError('#VALUE!');
    }
    if (['AVERAGEA', 'MAXA', 'MINA'].includes(name)) {
      // The A-variants (P38-OFFICE): text/booleans count
      // (see aNumber), empty cells do not.
      if (!args.length) throw new CellError('#VALUE!');
      const nums = this.flat(args, sheetIdx).map(aNumber)
        .filter((v) => v !== null);
      if (name === 'AVERAGEA') {
        if (!nums.length) throw new CellError('#DIV/0!');
        return guard(nums.reduce((a, b) => a + b, 0)
          / nums.length);
      }
      if (!nums.length) return 0;
      return name === 'MAXA' ? Math.max(...nums)
        : Math.min(...nums);
    }
    if (['SUM', 'AVERAGE', 'MIN', 'MAX', 'COUNT', 'COUNTA', 'AND', 'OR', 'CONCAT']
        .includes(name) && args.length === 1
        && (['range', 'table'].includes(args[0].k)
          || this.isTableName(args[0], sheetIdx))) {
      return this.rangeAggregate(name, args[0], sheetIdx);
    }
    if (['SUM', 'AVERAGE', 'MIN', 'MAX', 'COUNT', 'COUNTA'].includes(name)) {
      const large = this.largeAggregate(name, args, sheetIdx);
      if (large !== null) return large;
      if (name === 'COUNTA') {
        // P51B86-F: COUNTA("") is 1 — a written empty
        // string is a value; a blank reference is not.
        let total = 0;
        for (const arg of args) {
          let value;
          if (this.refArg(arg, sheetIdx)) {
            // P51B87-F: COUNTA counts error cells and ""
            // formula cells in a reference.
            this.tolerant += 1;
            try {
              value = this.node(arg, sheetIdx);
            } catch (err) {
              if (!(err instanceof CellError)) throw err;
              total += 1;
              continue;
            } finally {
              this.tolerant -= 1;
            }
          } else {
            value = this.node(arg, sheetIdx);
          }
          if (Array.isArray(value)) {
            total += value.filter(
              (v) => v !== null && v !== undefined).length;
          } else if (this.refArg(arg, sheetIdx)) {
            total += (value !== null && value !== undefined) ? 1 : 0;
          } else total += 1; // omitted slot counts (P38)
        }
        return total;
      }
      const nums = this.aggNumbers(args, sheetIdx, name !== 'COUNT');
      if (name === 'SUM') return guard(nums.reduce((a, b) => a + b, 0));
      if (name === 'COUNT') return nums.length;
      if (!nums.length) throw new CellError(name === 'AVERAGE' ? '#DIV/0!' : '#VALUE!');
      if (name === 'AVERAGE') return guard(nums.reduce((a, b) => a + b, 0) / nums.length);
      return name === 'MIN' ? Math.min(...nums) : Math.max(...nums);
    }
    if (name === 'AND' || name === 'OR') {
      const vals = this.logicalValues(args, sheetIdx);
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
      if (typeof v === 'string') v = indianDate(v) || v;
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
      let value;
      try {
        value = scalar(0);
      } catch (err) {
        // P51B87-F: the IS family answers about an error
        // value, it does not propagate it.
        if (err instanceof CellError) return false;
        throw err;
      }
      if (name === 'ISBLANK') {
        // Only a truly empty cell is blank; "" is text.
        return value === null || value === undefined;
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
      'VALUE', 'TEXT'].includes(name)) {
      return this.textCall(name, args, sheetIdx);
    }
    if (['EDATE', 'EOMONTH', 'WEEKDAY', 'DATEVALUE'].includes(name)) {
      return this.dateCall(name, args, sheetIdx);
    }
    if (['OFFSET', 'INDIRECT', 'ADDRESS', 'ROWS', 'COLUMNS',
      'ISREF'].includes(name)) {
      return this.referenceCall(name, args, sheetIdx);
    }
    if (['PMT', 'PV', 'FV', 'NPER', 'RATE', 'IPMT', 'PPMT',
      'NPV', 'IRR', 'XNPV', 'XIRR', 'SLN', 'SYD', 'DDB',
      'MIRR', 'EFFECT', 'NOMINAL',
      // P39-OFFICE: the classic financial tail.
      'DOLLARDE', 'DOLLARFR', 'FVSCHEDULE', 'CUMIPMT',
      'CUMPRINC', 'ISPMT', 'PDURATION', 'RRI', 'DB',
      'VDB', 'DISC', 'INTRATE', 'RECEIVED', 'TBILLEQ',
      'TBILLPRICE', 'TBILLYIELD'].includes(name)) {
      return this.financialCall(name, args, sheetIdx);
    }
    if (['SORT', 'SORTBY', 'UNIQUE', 'FILTER', 'SEQUENCE',
      'TRANSPOSE', 'TAKE', 'DROP', 'HSTACK', 'VSTACK', 'TOCOL',
      'TOROW'].includes(name)) {
      return this.arrayCall(name, args, sheetIdx);
    }
    if (EVERYDAY_FUNCTIONS.has(name)) {
      // An existing defined name (or LET variable) with
      // this spelling keeps calling it (P36-OFFICE,
      // mirroring the Python engine): Fact the recursive
      // LAMBDA predates FACT the function here.
      const key = name.toLowerCase();
      if (this.letEnv.some((frame) => key in frame)
        || this.nameEntry(null, name, sheetIdx)[1]) {
        return this.callDefinedName(null, name, args, sheetIdx);
      }
      return this.everydayCall(name, args, sheetIdx);
    }
    return this.callDefinedName(null, name, args, sheetIdx);
  }
}

/** Computed value per filled cell, per sheet, plus spilled
 * values in empty cells (P32-OFFICE). Errors are code strings. */
export function evaluateWorkbook(wb) {
  const book = normalizeWorkbook(wb);
  const ev = new Evaluator(book);
  ev.ensureSpills();
  return book.sheets.map((sheet, idx) => {
    const values = {};
    for (const ref of Object.keys(sheet.cells)) {
      try {
        values[ref] = ev.cellValue(idx, ref);
      } catch (err) {
        values[ref] = err instanceof CellError ? err.code : '#VALUE!';
      }
    }
    for (const [ref, value] of ev.spillOverlay[idx]) {
      if (!(ref in values)) {
        values[ref] = value instanceof CellError
          ? value.code : value;
      }
    }
    return values;
  });
}

/** Per sheet, {ref: anchor ref} for spilled cells (P32-OFFICE),
 * so the grid can say where the value comes from. */
export function spillOverlay(wb) {
  const book = normalizeWorkbook(wb);
  const ev = new Evaluator(book);
  ev.ensureSpills();
  return ev.spillAnchorOf.map((m) => Object.fromEntries(m));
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
// A cell reference with its optional sheet prefix, outside
// string literals; the lookahead keeps a defined name that
// starts like a reference (Q1Sales) and a call (LOG10() from
// being read as a reference (P32-OFFICE).
const REF_TOKEN_RE = /"(?:[^"]|"")*"|('(?:[^']|'')+'!|[\p{L}_][\p{L}\p{N}\p{M}_.]*!)?(\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}|\$?\d{1,7}:\$?\d{1,7}|\$?[A-Za-z]{1,3}\$?\d{1,7})(?![\p{L}\p{N}\p{M}_.(])/gu;

export function rewriteFormula(formula, fn) {
  if (!formula.startsWith('=')) return formula;
  return formula.replace(REF_TOKEN_RE,
    (whole, sheet, ref) => (ref ? (sheet || '') + fn(ref) : whole));
}

function rewriteStructural(formula, editedSheet, ownSheet, fn) {
  // Shift only references pointing at the edited sheet
  // (P32-OFFICE): Other!A5 keeps pointing at Other's cells
  // when rows move here.
  if (!formula.startsWith('=')) return formula;
  return formula.replace(REF_TOKEN_RE, (whole, sheet, ref) => {
    if (!ref) return whole;
    if (sheet) {
      let target = sheet.slice(0, -1);
      if (target.startsWith("'")) {
        target = target.slice(1, -1).replaceAll("''", "'");
      }
      if (target.toLowerCase() !== editedSheet) return whole;
    } else if (ownSheet !== editedSheet) return whole;
    return (sheet || '') + fn(ref);
  });
}

function shiftRef(ref, { dRow = 0, dCol = 0, rowAt = null, colAt = null,
  deleteRow = null, deleteCol = null, relativeOnly = false } = {}) {
  if (ref.includes(':')) { // whole column/row (P51B93-F)
    const [left, right] = ref.split(':');
    const isCol = /^[A-Za-z]+$/.test(left.replace('$', ''));
    const sides = [left, right].map((t) => ({
      abs: t.startsWith('$'),
      v: isCol ? lettersToCol(t.replace('$', ''))
        : Number(t.replace('$', '')),
    })).sort((a, b) => a.v - b.v);
    const cap = isCol ? MAX_COLS : MAX_ROWS;
    const del = isCol ? deleteCol : deleteRow;
    const at = isCol ? colAt : rowAt;
    const delta = isCol ? dCol : dRow;
    if (del !== null && sides[0].v === del && sides[1].v === del) {
      return '#REF!';
    }
    const out = sides.map((side, pos) => {
      let { v } = side;
      if (relativeOnly) { if (!side.abs) v += delta; }
      else {
        if (at !== null && v >= at) v += delta;
        if (del !== null && (v > del || (v === del && pos === 1))) {
          v -= 1;
        }
      }
      if (v < 1 || v > cap) return null;
      return (side.abs ? '$' : '')
        + (isCol ? colToLetters(v) : String(v));
    });
    return out.includes(null) ? '#REF!' : out.join(':');
  }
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
  const shift = (ref) => shiftRef(ref, {
    dRow: opts.insertRow ? 1 : 0, dCol: opts.insertCol ? 1 : 0,
    rowAt: opts.insertRow || null, colAt: opts.insertCol || null,
    deleteRow: opts.deleteRow || null, deleteCol: opts.deleteCol || null,
  });
  const editedName = sheet.name.toLowerCase();
  const cells = {};
  for (const [ref, cell] of Object.entries(sheet.cells)) {
    const { row, col } = parseRef(ref);
    const spot = moved(row, col);
    if (spot) {
      cells[makeRef(spot.row, spot.col)] = {
        ...cell,
        v: rewriteStructural(cell.v, editedName, editedName, shift),
      };
    }
  }
  sheet.cells = cells;
  // Formulas on other sheets pointing here shift too; their own
  // references stay put. Defined names follow the same rule.
  book.sheets.forEach((other, idx) => {
    if (idx === sheetIdx) return;
    for (const cell of Object.values(other.cells)) {
      if (cell.v.startsWith('=') && cell.v.includes('!')) {
        cell.v = rewriteStructural(cell.v, editedName, null, shift);
      }
    }
  });
  for (const entry of book.names || []) {
    const own = (entry.sheet || '').toLowerCase() === editedName
      ? editedName : null;
    entry.ref = rewriteStructural(
      `=${entry.ref}`, editedName, own, shift).slice(1);
  }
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
    if (rule.source === 'name') {
      return values[0]
        ? `one of the values in the named range ${values[0]}`
        : 'one of the listed values';
    }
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

/** A defined name as the cells it points at (P33-OFFICE,
 * mirrors backend resolve_defined_name_range):
 * {sheetIdx, sheet, range} or null. */
export function resolveDefinedNameRange(wb, sheetIdx, source) {
  const parsed = parseNameSource(source);
  if (!parsed) return null;
  const [sheetName, name] = parsed;
  try {
    const book = normalizeWorkbook(wb);
    if (!book.sheets[sheetIdx]) return null;
    const ev = new Evaluator(book);
    const b = ev.refBounds(
      { k: 'name', sheet: sheetName, name }, sheetIdx);
    return { sheetIdx: b.idx, sheet: book.sheets[b.idx].name,
      range: `${makeRef(b.r1, b.c1)}:${makeRef(b.r2, b.c2)}` };
  } catch { return null; }
}

export function listOptions(sheet, rule, workbook = null) {
  if (rule.source === 'name' && rule.values?.length) {
    // Choices from a named range, read live (P33-OFFICE);
    // a missing/broken name yields none, never a guess.
    const [wb, sheetIdx] = workbookContext(sheet, workbook);
    const resolved = resolveDefinedNameRange(
      wb, sheetIdx, rule.values[0]);
    if (resolved) {
      return listOptions(sheet, { source: 'range',
        values: [`${quoteSheetName(resolved.sheet)}!`
          + `$${resolved.range.replace(':', ':$')}`] }, wb);
    }
    const parsed = parseNameSource(rule.values[0]);
    if (!parsed) return [];
    let value;
    try {
      value = new Evaluator(wb).nameValue(
        parsed[0], parsed[1], sheetIdx);
    } catch { return []; }
    if (value instanceof LambdaValue || value === OMITTED) {
      return [];
    }
    const items = Array.isArray(value) ? value : [value];
    const options = [];
    for (const item of items) {
      if (item instanceof LambdaValue || item === OMITTED) continue;
      const text = valueToText(item);
      if (text) options.push(text);
      if (options.length >= 100) break;
    }
    return options;
  }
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
      parseFormula(shifted),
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
        return aggNumber(ev.nodeAt(parseFormula(shifted), sheetIdx, r1, c1));
      } catch { return null; }
    }
  }
}

// FIX7-SEC: rule colours come from workbook JSON (model-made or
// imported artifacts) and land inside style="..." attributes in the
// grid and print views. Only a plain colour token may pass — a
// value carrying a quote could break out of the attribute and
// inject an event handler. Anything else is dropped, never escaped
// into a half-valid style.
export function safeColour(value) {
  if (typeof value !== 'string') return null;
  const colour = value.trim();
  if (/^#[0-9a-fA-F]{3,8}$/.test(colour)) return colour;
  if (/^[a-zA-Z]{1,30}$/.test(colour)) return colour; // named colour
  if (/^(?:rgb|rgba|hsl|hsla)\([0-9.,%\s/]+\)$/.test(colour)) return colour;
  return null;
}

function plainRuleStyle(rule) {
  const style = {};
  const fill = safeColour(rule.fill);
  const font = safeColour(rule.font);
  if (fill) style.fill = fill;
  if (font) style.font = font;
  if (rule.bold) style.bold = true;
  if (rule.italic) style.italic = true;
  return style;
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
  const plain = () => plainRuleStyle(rule);
  if (rule.kind === 'colour_scale') {
    const stops = rule.stops.map((stop) => [
      cfvoValue(stop, numbers, rule, ev, sheetIdx), safeColour(stop.colour)]);
    if (stops.some(([at, colour]) => at === null || !colour)) return {};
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
        colour: safeColour(number < 0 && rule.negative_colour
          ? rule.negative_colour : rule.colour) || '#638EC6',
      };
      if (middle) {
        bar.axis = 'middle';
        if (safeColour(rule.axis_colour)) bar.axis_colour = safeColour(rule.axis_colour);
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
          merge(ref, plainRuleStyle(rule));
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

// P36-OFFICE helpers mirroring backend/spreadsheet.py:
// a clock reading as a fraction of a day, and the ISO
// week number (week 1 holds the year's first Thursday).
// YEARFRAC (P37-OFFICE), Excel's five bases, mirroring
// backend/spreadsheet.py _yearfrac; verified against
// LibreOffice values including month-end/February edges.
function yearfrac(start0, end0, basis) {
  let start = start0;
  let end = end0;
  const dayMs = (d) => Date.UTC(
    d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
  if (dayMs(end) < dayMs(start)) [start, end] = [end, start];
  const actual = Math.round(
    (dayMs(end) - dayMs(start)) / 86400000);
  if (basis === 2) return actual / 360;
  if (basis === 3) return actual / 365;
  const leap = (year) => year % 4 === 0
    && (year % 100 !== 0 || year % 400 === 0);
  if (basis === 1) {
    const withinYear = start.getUTCFullYear()
      === end.getUTCFullYear()
      || (end.getUTCFullYear() === start.getUTCFullYear() + 1
        && (start.getUTCMonth() > end.getUTCMonth()
          || (start.getUTCMonth() === end.getUTCMonth()
            && start.getUTCDate() >= end.getUTCDate())));
    if (withinYear) {
      const feb29 = [start.getUTCFullYear(),
        end.getUTCFullYear()].some((year) => leap(year)
        && dayMs(start) <= Date.UTC(year, 1, 29)
        && Date.UTC(year, 1, 29) <= dayMs(end));
      const yearLength = (start.getUTCFullYear()
        === end.getUTCFullYear()
        && leap(start.getUTCFullYear())) || feb29
        ? 366 : 365;
      return actual / yearLength;
    }
    let total = 0;
    let count = 0;
    for (let year = start.getUTCFullYear();
      year <= end.getUTCFullYear(); year += 1) {
      total += leap(year) ? 366 : 365;
      count += 1;
    }
    return actual / (total / count);
  }
  let d1 = start.getUTCDate();
  let d2 = end.getUTCDate();
  if (basis === 4) {
    d1 = Math.min(d1, 30);
    d2 = Math.min(d2, 30);
  } else {
    const febLast = (d) => d.getUTCMonth() === 1
      && new Date(dayMs(d) + 86400000).getUTCMonth() === 2;
    if (d1 === 31) d1 = 30;
    if (d2 === 31 && d1 >= 30) d2 = 30;
    if (febLast(start)) {
      d1 = 30;
      if (febLast(end)) d2 = 30;
    }
  }
  const days360 = (end.getUTCFullYear()
    - start.getUTCFullYear()) * 360
    + (end.getUTCMonth() - start.getUTCMonth()) * 30
    + d2 - d1;
  return days360 / 360;
}
function clockFraction(value) {
  if (value instanceof Date) {
    return (value.getUTCHours() * 3600
      + value.getUTCMinutes() * 60
      + value.getUTCSeconds()) / 86400;
  }
  if (typeof value === 'number') {
    if (value < 0) throw new CellError('#NUM!');
    return value % 1;
  }
  const text = valueToText(value).trim();
  const match = /(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])?$/
    .exec(text);
  if (!match) throw new CellError('#VALUE!');
  let hour = Number(match[1]);
  const minute = Number(match[2]);
  const second = Number(match[3] || 0);
  const marker = match[4];
  if (marker) {
    if (hour < 1 || hour > 12) throw new CellError('#VALUE!');
    if (marker.toLowerCase() === 'pm' && hour !== 12) hour += 12;
    if (marker.toLowerCase() === 'am' && hour === 12) hour = 0;
  }
  if (hour > 23 || minute > 59 || second > 59) {
    throw new CellError('#VALUE!');
  }
  return (hour * 3600 + minute * 60 + second) / 86400;
}
function isoWeek(day) {
  const d = new Date(Date.UTC(day.getUTCFullYear(),
    day.getUTCMonth(), day.getUTCDate()));
  const monday0 = (d.getUTCDay() + 6) % 7;
  d.setUTCDate(d.getUTCDate() - monday0 + 3);
  const firstThursday = new Date(Date.UTC(d.getUTCFullYear(), 0, 4));
  const firstMonday0 = (firstThursday.getUTCDay() + 6) % 7;
  firstThursday.setUTCDate(
    firstThursday.getUTCDate() - firstMonday0 + 3);
  return 1 + Math.round(
    (d.getTime() - firstThursday.getTime()) / (7 * 86400000));
}
const EVERYDAY_FUNCTIONS = new Set(['PRODUCT', 'SUMSQ',
  'ROUNDUP', 'ROUNDDOWN', 'TRUNC', 'SIGN', 'CEILING',
  'FLOOR', 'MROUND', 'QUOTIENT', 'EVEN', 'ODD', 'EXP',
  'LN', 'LOG', 'LOG10', 'PI', 'SIN', 'COS', 'TAN', 'ASIN',
  'ACOS', 'ATAN', 'ATAN2', 'DEGREES', 'RADIANS', 'GCD',
  'LCM', 'FACT', 'COMBIN', 'PERMUT', 'STDEV', 'STDEVP',
  'VAR', 'VARP', 'PERCENTILE', 'QUARTILE', 'RANK', 'MODE',
  'GEOMEAN', 'HARMEAN', 'XOR', 'ISEVEN', 'ISODD',
  'ISLOGICAL', 'ISNONTEXT', 'TYPE', 'N', 'T', 'CHAR',
  'CODE', 'CLEAN', 'HOUR', 'MINUTE', 'SECOND',
  'TIMEVALUE', 'DATEDIF', 'DAYS', 'NETWORKDAYS',
  'WORKDAY', 'WEEKNUM', 'ISOWEEKNUM', 'XMATCH', 'LOOKUP',
  'TEXTBEFORE', 'TEXTAFTER', 'CHOOSECOLS', 'CHOOSEROWS',
  'WRAPROWS', 'WRAPCOLS',
  // P37-OFFICE: dotted spellings, YEARFRAC, TEXTSPLIT,
  // REGEX*, volatile RAND (see everydayCall).
  'STDEV.S', 'STDEV.P', 'VAR.S', 'VAR.P', 'MODE.SNGL',
  'MODE.MULT', 'RANK.EQ', 'RANK.AVG', 'PERCENTILE.INC',
  'PERCENTILE.EXC', 'QUARTILE.INC', 'QUARTILE.EXC',
  'CEILING.MATH', 'FLOOR.MATH', 'CEILING.PRECISE',
  'FLOOR.PRECISE', 'ISO.CEILING', 'NETWORKDAYS.INTL',
  'WORKDAY.INTL', 'YEARFRAC', 'TEXTSPLIT', 'REGEXTEST',
  'REGEXEXTRACT', 'REGEXREPLACE', 'RAND', 'RANDBETWEEN',
  // P38-OFFICE (see everydayCall; AVERAGEA/MAXA/MINA/
  // MIRR/EFFECT/NOMINAL dispatch elsewhere and ride
  // this set so existing defined names keep winning).
  'STDEVA', 'STDEVPA', 'VARA', 'VARPA', 'DAYS360',
  'AVERAGEA', 'MAXA', 'MINA', 'MIRR', 'EFFECT',
  'NOMINAL',
  // P39-OFFICE: statistics dispatch in everydayCall;
  // the financial tail dispatches in financialCall and
  // rides this set so existing defined names win.
  'SKEW', 'SKEW.P', 'KURT', 'AVEDEV', 'DEVSQ',
  'TRIMMEAN', 'PERCENTRANK', 'PERCENTRANK.INC',
  'PERCENTRANK.EXC', 'DOLLARDE', 'DOLLARFR',
  'FVSCHEDULE', 'CUMIPMT', 'CUMPRINC', 'ISPMT',
  'PDURATION', 'RRI', 'DB', 'VDB', 'DISC', 'INTRATE',
  'RECEIVED', 'TBILLEQ', 'TBILLPRICE', 'TBILLYIELD',
  // P40-OFFICE: regression, hyperbolic/reciprocal trig
  // and the math/text tail (see p40Call).
  'SLOPE', 'INTERCEPT', 'CORREL', 'RSQ', 'STEYX',
  'FORECAST', 'FORECAST.LINEAR', 'TREND', 'GROWTH',
  'LINEST', 'LOGEST', 'COVAR', 'COVARIANCE.P',
  'COVARIANCE.S', 'STANDARDIZE', 'FISHER', 'FISHERINV',
  'SINH', 'COSH', 'TANH', 'ASINH', 'ACOSH', 'ATANH',
  'SEC', 'CSC', 'COT', 'SECH', 'CSCH', 'COTH', 'ACOT',
  'ACOTH', 'SQRTPI', 'FACTDOUBLE', 'MULTINOMIAL',
  'SERIESSUM', 'COMBINA', 'PERMUTATIONA', 'ROMAN',
  'ARABIC', 'BASE', 'DECIMAL', 'BITAND', 'BITOR',
  'BITXOR', 'BITLSHIFT', 'BITRSHIFT', 'UNICHAR',
  'UNICODE',
  // P41-OFFICE: the distribution family recorded in
  // P40 (modern and legacy spellings), the test
  // family, ERF/ERFC and DOLLAR/FIXED (see p41Call).
  'NORM.DIST', 'NORM.S.DIST', 'NORM.INV', 'NORM.S.INV',
  'LOGNORM.DIST', 'LOGNORM.INV', 'T.DIST', 'T.DIST.RT',
  'T.DIST.2T', 'T.INV', 'T.INV.2T', 'CHISQ.DIST',
  'CHISQ.DIST.RT', 'CHISQ.INV', 'CHISQ.INV.RT', 'F.DIST',
  'F.DIST.RT', 'F.INV', 'F.INV.RT', 'BINOM.DIST',
  'BINOM.DIST.RANGE', 'BINOM.INV', 'POISSON.DIST',
  'EXPON.DIST', 'GAMMA.DIST', 'GAMMA.INV',
  'GAMMALN.PRECISE', 'GAMMA', 'BETA.DIST', 'BETA.INV',
  'WEIBULL.DIST', 'HYPGEOM.DIST', 'NEGBINOM.DIST',
  'CONFIDENCE.NORM', 'CONFIDENCE.T', 'Z.TEST', 'T.TEST',
  'CHISQ.TEST', 'F.TEST', 'NORMDIST', 'NORMSDIST',
  'NORMINV', 'NORMSINV', 'LOGNORMDIST', 'LOGINV',
  'TDIST', 'TINV', 'CHIDIST', 'CHIINV', 'FDIST', 'FINV',
  'BINOMDIST', 'CRITBINOM', 'POISSON', 'EXPONDIST',
  'GAMMADIST', 'GAMMAINV', 'GAMMALN', 'BETADIST',
  'BETAINV', 'WEIBULL', 'HYPGEOMDIST', 'NEGBINOMDIST',
  'CONFIDENCE', 'ZTEST', 'TTEST', 'CHITEST', 'FTEST',
  'PROB', 'ERF', 'ERFC', 'ERF.PRECISE', 'ERFC.PRECISE',
  'DOLLAR', 'FIXED',
  // P42-OFFICE: the bond-coupon family recorded in
  // P41 (see p42Call). All pre-2007 spellings, bare
  // in XLSX and ODS (verified).
  'ACCRINT', 'ACCRINTM', 'COUPDAYBS', 'COUPDAYS',
  'COUPDAYSNC', 'COUPNCD', 'COUPNUM', 'COUPPCD',
  'DURATION', 'MDURATION', 'ODDFPRICE', 'ODDFYIELD',
  'ODDLPRICE', 'ODDLYIELD', 'PRICE', 'PRICEDISC',
  'PRICEMAT', 'YIELD', 'YIELDDISC', 'YIELDMAT',
  // P43-OFFICE: SUBTOTAL/AGGREGATE, the French
  // depreciation pair recorded in P42, and
  // ISERR/ERROR.TYPE (see p43Call).
  'SUBTOTAL', 'AGGREGATE', 'AMORDEGRC', 'AMORLINC',
  'ISERR', 'ERROR.TYPE',
  // P44-OFFICE: the database and matrix families
  // recorded in P43 (see p44Call).
  'DAVERAGE', 'DCOUNT', 'DCOUNTA', 'DGET', 'DMAX',
  'DMIN', 'DPRODUCT', 'DSTDEV', 'DSTDEVP', 'DSUM',
  'DVAR', 'DVARP', 'MMULT', 'MINVERSE', 'MDETERM',
  'MUNIT',
  // P45-OFFICE: engineering conversions (see
  // p45Call). IMQUOTIENT/IMCOTH calculate in
  // Sangam only; the rest ride bare in files.
  'BIN2DEC', 'BIN2HEX', 'BIN2OCT', 'DEC2BIN',
  'DEC2HEX', 'DEC2OCT', 'HEX2BIN', 'HEX2DEC',
  'HEX2OCT', 'OCT2BIN', 'OCT2DEC', 'OCT2HEX',
  'CONVERT', 'COMPLEX', 'IMABS', 'IMAGINARY',
  'IMREAL', 'IMARGUMENT', 'IMCONJUGATE', 'IMEXP',
  'IMLN', 'IMLOG10', 'IMLOG2', 'IMPOWER',
  'IMPRODUCT', 'IMDIV', 'IMQUOTIENT', 'IMSUB',
  'IMSUM', 'IMSIN', 'IMCOS', 'IMTAN', 'IMSINH',
  'IMCOSH', 'IMSEC', 'IMCSC', 'IMCOT', 'IMSECH',
  'IMCSCH', 'IMCOTH', 'IMSQRT',
  // P46-OFFICE: the recorded tail (see p46Call).
  'SUMX2MY2', 'SUMX2PY2', 'SUMXMY2', 'RANDARRAY',
  'ARRAYTOTEXT', 'VALUETOTEXT', 'NUMBERVALUE',
  // P47-OFFICE: the next recorded family (see
  // p47Call).
  'BESSELI', 'BESSELJ', 'BESSELK', 'BESSELY',
  'DELTA', 'GESTEP', 'FREQUENCY', 'REPLACE',
  'EXPAND', 'ENCODEURL',
  // P48-OFFICE: reference inspection (see p48Call).
  'HYPERLINK', 'ISFORMULA', 'FORMULATEXT',
  'SHEET', 'SHEETS', 'AREAS', 'CELL',
  // P49-OFFICE: DBCS/width text (see p49Call).
  'LEFTB', 'RIGHTB', 'MIDB', 'LENB', 'FINDB',
  'SEARCHB', 'REPLACEB', 'ASC', 'JIS', 'DBCS', 'PHONETIC',
  'BAHTTEXT',
  // P50-OFFICE: aggregation family (see p50Call).
  'GROUPBY', 'PIVOTBY', 'PERCENTOF', 'TRIMRANGE',
  // P51-OFFICE: the pure-local tail (see p51Call).
  'CONCATENATE', 'PEARSON', 'GAUSS', 'PHI',
  'EUROCONVERT', 'NUMBERSTRING', 'FORECAST.ETS',
  'FORECAST.ETS.CONFINT', 'FORECAST.ETS.SEASONALITY',
  'FORECAST.ETS.STAT']);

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
  'EOMONTH', 'WEEKDAY', 'DATEVALUE', 'IFS', 'SWITCH', 'CHOOSE',
  'NA', 'OFFSET', 'INDIRECT', 'ADDRESS', 'ROWS', 'COLUMNS',
  'ISREF', 'TEXT', 'PMT', 'PV', 'FV', 'NPER', 'RATE', 'IPMT',
  'SINGLE', // P51B102-F legacy implicit intersection
  'PPMT', 'NPV', 'IRR', 'XNPV', 'XIRR', 'SLN', 'SYD', 'DDB',
  'SORT', 'SORTBY', 'UNIQUE', 'FILTER', 'SEQUENCE', 'TRANSPOSE',
  'TAKE', 'DROP', 'HSTACK', 'VSTACK', 'TOCOL', 'TOROW', 'LET',
  'LAMBDA', 'ISOMITTED',
  // P34-OFFICE: the LAMBDA helper family evaluates too.
  'MAP', 'REDUCE', 'SCAN', 'BYROW', 'BYCOL', 'MAKEARRAY',
  // P36-OFFICE: the everyday family (see everydayCall).
  'PRODUCT', 'SUMSQ', 'ROUNDUP', 'ROUNDDOWN', 'TRUNC',
  'SIGN', 'CEILING', 'FLOOR', 'MROUND', 'QUOTIENT',
  'EVEN', 'ODD', 'EXP', 'LN', 'LOG', 'LOG10', 'PI',
  'SIN', 'COS', 'TAN', 'ASIN', 'ACOS', 'ATAN', 'ATAN2',
  'DEGREES', 'RADIANS', 'GCD', 'LCM', 'FACT', 'COMBIN',
  'PERMUT', 'STDEV', 'STDEVP', 'VAR', 'VARP',
  'PERCENTILE', 'QUARTILE', 'RANK', 'MODE', 'GEOMEAN',
  'HARMEAN', 'XOR', 'ISEVEN', 'ISODD', 'ISLOGICAL',
  'ISNONTEXT', 'TYPE', 'N', 'T', 'CHAR', 'CODE',
  'CLEAN', 'HOUR', 'MINUTE', 'SECOND', 'TIMEVALUE',
  'DATEDIF', 'DAYS', 'NETWORKDAYS', 'WORKDAY',
  'WEEKNUM', 'ISOWEEKNUM', 'XMATCH', 'LOOKUP',
  'TEXTBEFORE', 'TEXTAFTER', 'CHOOSECOLS',
  'CHOOSEROWS', 'WRAPROWS', 'WRAPCOLS',
  // P37-OFFICE: dotted spellings, YEARFRAC, TEXTSPLIT,
  // REGEX*, volatile RAND (see everydayCall).
  'STDEV.S', 'STDEV.P', 'VAR.S', 'VAR.P', 'MODE.SNGL',
  'MODE.MULT', 'RANK.EQ', 'RANK.AVG', 'PERCENTILE.INC',
  'PERCENTILE.EXC', 'QUARTILE.INC', 'QUARTILE.EXC',
  'CEILING.MATH', 'FLOOR.MATH', 'CEILING.PRECISE',
  'FLOOR.PRECISE', 'ISO.CEILING', 'NETWORKDAYS.INTL',
  'WORKDAY.INTL', 'YEARFRAC', 'TEXTSPLIT', 'REGEXTEST',
  'REGEXEXTRACT', 'REGEXREPLACE', 'RAND', 'RANDBETWEEN',
  // P38-OFFICE: A-variants, MIRR/EFFECT/NOMINAL, DAYS360.
  'AVERAGEA', 'MAXA', 'MINA', 'STDEVA', 'STDEVPA', 'VARA',
  'VARPA', 'MIRR', 'EFFECT', 'NOMINAL', 'DAYS360',
  // P39-OFFICE: classic financial/statistical tail.
  'SKEW', 'SKEW.P', 'KURT', 'AVEDEV', 'DEVSQ',
  'TRIMMEAN', 'PERCENTRANK', 'PERCENTRANK.INC',
  'PERCENTRANK.EXC', 'DOLLARDE', 'DOLLARFR',
  'FVSCHEDULE', 'CUMIPMT', 'CUMPRINC', 'ISPMT',
  'PDURATION', 'RRI', 'DB', 'VDB', 'DISC', 'INTRATE',
  'RECEIVED', 'TBILLEQ', 'TBILLPRICE', 'TBILLYIELD',
  // P40-OFFICE: regression, hyperbolic/reciprocal trig
  // and the math/text tail (see p40Call).
  'SLOPE', 'INTERCEPT', 'CORREL', 'RSQ', 'STEYX',
  'FORECAST', 'FORECAST.LINEAR', 'TREND', 'GROWTH',
  'LINEST', 'LOGEST', 'COVAR', 'COVARIANCE.P',
  'COVARIANCE.S', 'STANDARDIZE', 'FISHER', 'FISHERINV',
  'SINH', 'COSH', 'TANH', 'ASINH', 'ACOSH', 'ATANH',
  'SEC', 'CSC', 'COT', 'SECH', 'CSCH', 'COTH', 'ACOT',
  'ACOTH', 'SQRTPI', 'FACTDOUBLE', 'MULTINOMIAL',
  'SERIESSUM', 'COMBINA', 'PERMUTATIONA', 'ROMAN',
  'ARABIC', 'BASE', 'DECIMAL', 'BITAND', 'BITOR',
  'BITXOR', 'BITLSHIFT', 'BITRSHIFT', 'UNICHAR',
  'UNICODE',
  // P41-OFFICE: the distribution family recorded in
  // P40 (modern and legacy spellings), the test
  // family, ERF/ERFC and DOLLAR/FIXED (see p41Call).
  'NORM.DIST', 'NORM.S.DIST', 'NORM.INV', 'NORM.S.INV',
  'LOGNORM.DIST', 'LOGNORM.INV', 'T.DIST', 'T.DIST.RT',
  'T.DIST.2T', 'T.INV', 'T.INV.2T', 'CHISQ.DIST',
  'CHISQ.DIST.RT', 'CHISQ.INV', 'CHISQ.INV.RT', 'F.DIST',
  'F.DIST.RT', 'F.INV', 'F.INV.RT', 'BINOM.DIST',
  'BINOM.DIST.RANGE', 'BINOM.INV', 'POISSON.DIST',
  'EXPON.DIST', 'GAMMA.DIST', 'GAMMA.INV',
  'GAMMALN.PRECISE', 'GAMMA', 'BETA.DIST', 'BETA.INV',
  'WEIBULL.DIST', 'HYPGEOM.DIST', 'NEGBINOM.DIST',
  'CONFIDENCE.NORM', 'CONFIDENCE.T', 'Z.TEST', 'T.TEST',
  'CHISQ.TEST', 'F.TEST', 'NORMDIST', 'NORMSDIST',
  'NORMINV', 'NORMSINV', 'LOGNORMDIST', 'LOGINV',
  'TDIST', 'TINV', 'CHIDIST', 'CHIINV', 'FDIST', 'FINV',
  'BINOMDIST', 'CRITBINOM', 'POISSON', 'EXPONDIST',
  'GAMMADIST', 'GAMMAINV', 'GAMMALN', 'BETADIST',
  'BETAINV', 'WEIBULL', 'HYPGEOMDIST', 'NEGBINOMDIST',
  'CONFIDENCE', 'ZTEST', 'TTEST', 'CHITEST', 'FTEST',
  'PROB', 'ERF', 'ERFC', 'ERF.PRECISE', 'ERFC.PRECISE',
  'DOLLAR', 'FIXED',
  // P42-OFFICE: the bond-coupon family recorded in
  // P41 (see p42Call). All pre-2007 spellings, bare
  // in XLSX and ODS (verified).
  'ACCRINT', 'ACCRINTM', 'COUPDAYBS', 'COUPDAYS',
  'COUPDAYSNC', 'COUPNCD', 'COUPNUM', 'COUPPCD',
  'DURATION', 'MDURATION', 'ODDFPRICE', 'ODDFYIELD',
  'ODDLPRICE', 'ODDLYIELD', 'PRICE', 'PRICEDISC',
  'PRICEMAT', 'YIELD', 'YIELDDISC', 'YIELDMAT',
  // P43-OFFICE: SUBTOTAL/AGGREGATE, the French
  // depreciation pair recorded in P42, and
  // ISERR/ERROR.TYPE (see p43Call).
  'SUBTOTAL', 'AGGREGATE', 'AMORDEGRC', 'AMORLINC',
  'ISERR', 'ERROR.TYPE',
  // P44-OFFICE: the database and matrix families
  // recorded in P43 (see p44Call).
  'DAVERAGE', 'DCOUNT', 'DCOUNTA', 'DGET', 'DMAX',
  'DMIN', 'DPRODUCT', 'DSTDEV', 'DSTDEVP', 'DSUM',
  'DVAR', 'DVARP', 'MMULT', 'MINVERSE', 'MDETERM',
  'MUNIT',
  // P45-OFFICE: engineering conversions (see
  // p45Call). IMQUOTIENT/IMCOTH calculate in
  // Sangam only; the rest ride bare in files.
  'BIN2DEC', 'BIN2HEX', 'BIN2OCT', 'DEC2BIN',
  'DEC2HEX', 'DEC2OCT', 'HEX2BIN', 'HEX2DEC',
  'HEX2OCT', 'OCT2BIN', 'OCT2DEC', 'OCT2HEX',
  'CONVERT', 'COMPLEX', 'IMABS', 'IMAGINARY',
  'IMREAL', 'IMARGUMENT', 'IMCONJUGATE', 'IMEXP',
  'IMLN', 'IMLOG10', 'IMLOG2', 'IMPOWER',
  'IMPRODUCT', 'IMDIV', 'IMQUOTIENT', 'IMSUB',
  'IMSUM', 'IMSIN', 'IMCOS', 'IMTAN', 'IMSINH',
  'IMCOSH', 'IMSEC', 'IMCSC', 'IMCOT', 'IMSECH',
  'IMCSCH', 'IMCOTH', 'IMSQRT',
  // P46-OFFICE: the recorded tail (see p46Call).
  'SUMX2MY2', 'SUMX2PY2', 'SUMXMY2', 'RANDARRAY',
  'ARRAYTOTEXT', 'VALUETOTEXT', 'NUMBERVALUE',
  // P47-OFFICE: the next recorded family (see
  // p47Call).
  'BESSELI', 'BESSELJ', 'BESSELK', 'BESSELY',
  'DELTA', 'GESTEP', 'FREQUENCY', 'REPLACE',
  'EXPAND', 'ENCODEURL',
  // P48-OFFICE: reference inspection (see p48Call).
  'HYPERLINK', 'ISFORMULA', 'FORMULATEXT',
  'SHEET', 'SHEETS', 'AREAS', 'CELL',
  // P49-OFFICE: DBCS/width text (see p49Call).
  'LEFTB', 'RIGHTB', 'MIDB', 'LENB', 'FINDB',
  'SEARCHB', 'REPLACEB', 'ASC', 'JIS', 'DBCS', 'PHONETIC',
  'BAHTTEXT',
  // P50-OFFICE: aggregation family (see p50Call).
  'GROUPBY', 'PIVOTBY', 'PERCENTOF', 'TRIMRANGE',
  // P51-OFFICE: the pure-local tail (see p51Call).
  'CONCATENATE', 'PEARSON', 'GAUSS', 'PHI',
  'EUROCONVERT', 'NUMBERSTRING', 'FORECAST.ETS',
  'FORECAST.ETS.CONFINT', 'FORECAST.ETS.SEASONALITY',
  'FORECAST.ETS.STAT']);

/** [stored formula, null] or [null, plain error]; the stored
 * form drops the leading "=", as imported rules carry it. */
function authoredFormula(raw, names = null) {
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
  // P32-OFFICE: a bare name the workbook does not carry would
  // never match, so it is refused by name when the caller
  // passes the workbook's names; LET-bound names are in scope.
  const knownNames = Array.isArray(names)
    ? new Set(names.filter((e) => e && typeof e === 'object')
      .map((e) => String(e.name || '').toLowerCase()))
    : null;
  const check = (item, bound) => {
    if (!item || typeof item !== 'object') return null;
    if (item.k === 'name') {
      if (item.sheet === null && bound.has(item.name.toLowerCase())) {
        return null;
      }
      if (knownNames && !knownNames.has(item.name.toLowerCase())) {
        return `This workbook has no name "${item.name}", so `
          + 'that rule would never match — check the spelling, '
          + 'or use a cell reference instead.';
      }
      return null;
    }
    if (item.k === 'call') {
      if (item.name === 'INDIRECT' && item.args.length
          && item.args[0].k === 'str'
          && ['[', '://', '\\'].some((m) => item.args[0].v.includes(m))) {
        return 'That formula points to another file, '
          + 'which Sangam does not open — point it at a cell in '
          + 'this workbook instead.';
      }
      if (!KNOWN_FUNCTIONS.has(item.name)
        && !(knownNames
          && knownNames.has(item.name.toLowerCase()))
        && !bound.has(item.name.toLowerCase())) {
        return `Sangam does not know the ${item.name} `
          + 'function yet, so that rule would never match — use '
          + 'a simpler formula.';
      }
      if (item.name === 'LAMBDA') {
        const inner = new Set(bound);
        for (const param of item.args.slice(0, -1)) {
          if (param.k === 'optional') {
            inner.add(param.name.toLowerCase());
          } else if (param.k === 'name' && param.sheet === null) {
            inner.add(param.name.toLowerCase());
          } else {
            return 'That LAMBDA formula could not be read — '
              + 'write it like =LAMBDA(x,x*2)(21).';
          }
        }
        return item.args.length
          ? check(item.args[item.args.length - 1], inner) : null;
      }
      if (item.name === 'LET') {
        const inner = new Set(bound);
        const { args } = item;
        for (let i = 0; i < Math.max(0, args.length - 1); i += 2) {
          const nameNode = args[i];
          if (nameNode.k !== 'name' || nameNode.sheet !== null) {
            return 'That LET formula could not be read — write '
              + 'it like =LET(x,B1*2,x+1).';
          }
          const problem = check(args[i + 1], inner);
          if (problem) return problem;
          inner.add(nameNode.name.toLowerCase());
        }
        return args.length ? check(args[args.length - 1], inner) : null;
      }
    }
    for (const part of Object.values(item)) {
      if (Array.isArray(part)) {
        for (const sub of part) {
          const problem = check(sub, bound);
          if (problem) return problem;
        }
      } else if (part && typeof part === 'object') {
        const problem = check(part, bound);
        if (problem) return problem;
      }
    }
    return null;
  };
  const problem = check(node, new Set());
  if (problem) return [null, problem];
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
function authoredBound(kind, value, label, names = null) {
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
    const [stored, error] = authoredFormula(text, names);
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
export function buildConditionalRule(spec, names = null) {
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
        const [stored, error] = authoredFormula(text, names);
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
    const [stored, error] = authoredFormula(spec.value, names);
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
        const [stored, error] = authoredFormula(part, names);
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
        boundKind, boundValue, label, names);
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
        spec[typeKey] || fallback, spec[valueKey], label, names);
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
export function buildValidationRule(spec, names = null) {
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
      if (!cleaned && Array.isArray(names)) {
        // A named range as the list source (P33-OFFICE):
        // only a name the workbook carries is accepted.
        const parsed = parseNameSource(source);
        if (parsed) {
          const [wantSheet, wantName] = parsed;
          const carried = names.some((entry) => entry
            && typeof entry === 'object'
            && String(entry.name || '').toLowerCase()
              === wantName.toLowerCase()
            && (!wantSheet || !entry.sheet
              || String(entry.sheet).toLowerCase()
                === wantSheet.toLowerCase()));
          if (!carried) {
            return { error: `There is no named range `
              + `"${wantName}" yet — create it with Named `
              + 'ranges first, or type cells like Lists!A1:A5.' };
          }
          rule.values = [canonicalNameSource(source)];
          rule.source = 'name';
        }
      }
      if (!cleaned && rule.source !== 'name') {
        return { error: 'Type the cells the choices come from, '
          + 'like D1:D5 on this sheet or Lists!A1:A5 on '
          + 'another sheet.' };
      }
      if (cleaned) {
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
      }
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
    const [stored, error] = authoredFormula(spec.value, names);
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
          const [stored, error] = authoredFormula(text, names);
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
    if (rule.source === 'name') {
      spec.sourceRange = String(values[0] || '');
      if (!parseNameSource(spec.sourceRange)) return null;
    } else if (rule.source === 'range') {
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

// ------------------------------------------------- named ranges (P33)
export function definedNameDescription(entry) {
  const where = entry.sheet ? `only on ${entry.sheet}`
    : 'whole workbook';
  return `${entry.name || ''} — ${where} — refers to `
    + `${entry.ref || ''}${entry.hidden ? ' (hidden)' : ''}`;
}

/** Build one defined name from the Named ranges form
 * (P33-OFFICE): {entry} or {error} in plain words. Mirrors
 * defined_name_from_spec in the backend. */
export function buildDefinedName(spec, existing = null,
  sheetNames = null, editingIndex = null) {
  if (!spec || typeof spec !== 'object') {
    return { error: 'That name could not be read.' };
  }
  const rawName = String(spec.name || '').trim();
  if (!rawName) {
    return { error: 'Type a name, like TaxRate or Prices.' };
  }
  const name = validDefinedName(rawName);
  if (!name) {
    if (REF_RE.test(rawName) || R1C1_NAME_RE.test(rawName)) {
      return { error: `"${rawName}" looks like a cell address, `
        + `so it cannot be a name — try ${rawName}Rate or a `
        + 'word that says what it holds.' };
    }
    if (KNOWN_FUNCTIONS.has(rawName.toUpperCase())
      || ['TRUE', 'FALSE'].includes(rawName.toUpperCase())) {
      const title = rawName.charAt(0).toUpperCase()
        + rawName.slice(1).toLowerCase();
      return { error: `"${rawName}" is already a formula word, `
        + `so it cannot be a name — add a word, like `
        + `${title}Value.` };
    }
    return { error: 'A name starts with a letter or _ and then '
      + 'uses letters, numbers, _ or . — no spaces. Like '
      + 'TaxRate or Q1_Sales.' };
  }
  let ref = String(spec.ref || '').trim();
  if (ref.startsWith('=')) ref = ref.slice(1).trim();
  if (!ref) {
    return { error: 'Type what the name refers to, like '
      + 'Data!$B$1, Data!$B$1:$B$4, a number like 0.18, or a '
      + 'formula like LAMBDA(x,x*2).' };
  }
  if (ref.length > 1000) {
    return { error: 'That refers-to formula is too long — '
      + 'shorten it and try again.' };
  }
  try {
    parseFormula(`=${ref}`);
  } catch {
    if (!ref.includes('#REF!') && !ref.includes(']!')
      && !ref.startsWith('[')) {
      return { error: 'That could not be read — check it and '
        + 'try again. Examples: Data!$B$1:$B$4, 0.18, '
        + 'LAMBDA(x,x*2).' };
    }
  }
  const scope = String(spec.scope || '').trim();
  let sheet = null;
  if (scope) {
    const known = Array.isArray(sheetNames) ? sheetNames : [];
    sheet = known.find((candidate) => String(candidate)
      .toLowerCase() === scope.toLowerCase()) || null;
    if (!sheet && known.length) {
      return { error: `There is no sheet called ${scope} — `
        + 'choose the whole workbook or a sheet that exists.' };
    }
    sheet = sheet || scope;
  }
  if (Array.isArray(existing)) {
    const duplicate = existing.some((entry, i) => i !== editingIndex
      && entry && typeof entry === 'object'
      && String(entry.name || '').toLowerCase() === name.toLowerCase()
      && String(entry.sheet || '').toLowerCase()
        === (sheet || '').toLowerCase());
    if (duplicate) {
      const where = sheet ? `on ${sheet}` : 'for the whole workbook';
      return { error: `There is already a name "${name}" `
        + `${where} — edit that one, or choose a different `
        + 'name or scope.' };
    }
  }
  const entry = { name, ref };
  if (sheet) entry.sheet = sheet;
  if (spec.hidden === true) entry.hidden = true;
  return { entry };
}

export function upsertDefinedName(wb, entry, index = null) {
  const book = normalizeWorkbook(JSON.parse(JSON.stringify(wb)));
  const sheetNames = book.sheets.map((sh) => sh.name);
  const cleaned = cleanNames([entry], sheetNames);
  if (!cleaned.length) {
    throw new Error('That name could not be saved.');
  }
  const names = [...(book.names || [])];
  const built = buildDefinedName(
    { name: cleaned[0].name, ref: cleaned[0].ref,
      scope: cleaned[0].sheet || '',
      hidden: cleaned[0].hidden === true },
    names, sheetNames, index);
  if (built.error) throw new Error(built.error);
  if (index === null || index === undefined) {
    if (names.length >= 500) {
      throw new Error('This workbook already has 500 named '
        + 'ranges — delete one first.');
    }
    names.push(cleaned[0]);
  } else if (index >= 0 && index < names.length) {
    names[index] = cleaned[0];
  } else {
    throw new Error('That name no longer exists.');
  }
  book.names = names;
  return normalizeWorkbook(book);
}

export function deleteDefinedName(wb, index) {
  const book = normalizeWorkbook(JSON.parse(JSON.stringify(wb)));
  const names = [...(book.names || [])];
  if (!(index >= 0 && index < names.length)) {
    throw new Error('That name no longer exists.');
  }
  names.splice(index, 1);
  if (names.length) book.names = names;
  else delete book.names;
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
  let range = cleanRange(chart?.range);
  if (!range || !CHART_KINDS.includes(chart?.kind)) {
    throw new Error('That chart is not readable.');
  }
  // A chart reading a defined name follows it live, even
  // onto another sheet (P33-OFFICE); a deleted name leaves
  // the chart drawing its last-known range.
  let sourceIdx = sheetIdx;
  const resolved = chart.name
    ? resolveDefinedNameRange(book, sheetIdx, chart.name) : null;
  if (resolved) {
    sourceIdx = resolved.sheetIdx;
    range = resolved.range;
  } else if (chart.sheet) {
    const found = book.sheets.findIndex((sh) => sh.name.toLowerCase()
      === String(chart.sheet).toLowerCase());
    if (found >= 0) sourceIdx = found;
  }
  const [start, end] = range.split(':');
  const a = parseRef(start); const b = parseRef(end);
  const values = evaluateWorkbook(book)[sourceIdx];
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
  const data = { id: chart.id || '', kind: chart.kind,
    title: title || 'Chart',
    range, multi, labels, values: series[0].values, series };
  if (chart.name || chart.sheet) {
    if (chart.name) data.name = chart.name;
    data.source_sheet = book.sheets[sourceIdx].name;
    data.source_sheet_idx = sourceIdx;
  }
  return data;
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
  const pattern = /"(?:[^"]|"")*"|('(?:[^']|'')+'!|[\p{L}_][\p{L}\p{N}\p{M}_.]*!)?(\$?[A-Za-z]{1,3}\$?\d{1,7}:\$?[A-Za-z]{1,3}\$?\d{1,7})|('(?:[^']|'')+'!|[\p{L}_][\p{L}\p{N}\p{M}_.]*!)?(\$?[A-Za-z]{1,3}\$?\d{1,7})(?![\p{L}\p{N}\p{M}_.(])/gu;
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
