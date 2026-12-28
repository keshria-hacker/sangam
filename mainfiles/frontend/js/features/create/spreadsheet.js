/**
 * Spreadsheet grid (P10-SHEET) — a real editable grid, no AI needed.
 *
 * Keyboard navigation, in-cell + formula-bar editing, copy/paste,
 * fill handle + fill down/right, insert/delete rows and columns
 * (formulas follow), column widths, number/currency/percent/date
 * formats, multiple sheets, undo, CSV/Excel import, and plain
 * highlight/checking-rule authoring (P26/P27-OFFICE). The model and
 * formula engine live in spreadsheet_core.js (mirrors the backend).
 * Every change serializes the workbook and hands it to onChange, so
 * the existing artifact save/version/draft flow owns persistence.
 */
import { copyTextToClipboard, escapeHtml, plural } from '../../shared/utils.js';
import {
  armInlineEditorBack, disarmInlineEditorBack, editorVisible,
} from '../../shared/inline_editor_back.js';
import {
  buildConditionalRule, buildDefinedName, buildValidationRule,
  chartData, chartSvg,
  colToLetters, conditionalDescription, conditionalRuleSpec,
  conditionalStyles, definedNameDescription, deleteCol,
  deleteConditionalRule, deleteDefinedName, deleteRow,
  deleteValidationRule, evaluateWorkbook, fillRange, formatValue,
  insertCol, insertRow, lettersToCol, listOptions, makeRef,
  mergeAt, normalizeWorkbook, parseCsv, parseWorkbook,
  rangeBounds, replaceInSheet, resolveDefinedNameRange,
  rewriteFormula, rowHiddenByFilter,
  serializeWorkbook, sortRange, spillOverlay,
  upsertDefinedName,
  upsertConditionalRule,
  upsertValidationRule, validationAt, validationCheck,
  validationDescription, validationRuleSpec, validationWarning,
  valueToText,
} from './spreadsheet_core.js';


const ERROR_WORDS = {
  '#DIV/0!': 'This formula divides by zero — check the '
    + 'number it divides by',
  '#VALUE!': 'This formula could not use one of its '
    + 'values — check the cells it reads',
  '#NAME?': 'This formula uses a name Sangam does not '
    + 'know — check its spelling',
  '#REF!': 'This formula points at a cell that no '
    + 'longer exists',
  '#NUM!': 'This formula made a number that cannot '
    + 'exist — check its values',
  '#N/A': 'This formula found no matching value',
  '#NULL!': 'This formula asks for cells that do not '
    + 'overlap',
  '#CIRC!': 'This formula reads itself, directly or '
    + 'through other cells',
  '#SPILL!': 'This formula makes more values than fit '
    + 'here — clear the cells below or beside it so '
    + 'they can spill',
};

const RENDER_ROW_CAP = 300;
const FORMAT_OPTIONS = [
  ['general', 'General'], ['number', 'Number'], ['currency', 'Currency (₹)'],
  ['percent', 'Percent'], ['date', 'Date'],
];

export function mountSpreadsheet(container, { content = '', readOnly = false,
  onChange = () => {}, onImport = null } = {}) {
  let wb;
  try {
    wb = parseWorkbook(content);
  } catch {
    wb = parseWorkbook('');
  }
  let sheetIdx = wb.active || 0;
  let sel = { row: 1, col: 1 };       // active cell
  let anchor = { row: 1, col: 1 };    // range anchor
  let editing = null;                  // {row, col} while in-cell editing
  let renderRows = RENDER_ROW_CAP;
  const history = [];
  let flashStatus = '';  // one plain message kept across a render
  let keepFlashOnce = false;  // a warning survives the Enter-move
  let internalClip = null;             // {text, cells, fromRow, fromCol}
  // The row filter is saved on the sheet (P12): sheet().filter.

  const sheet = () => wb.sheets[sheetIdx];
  const cellAt = (row, col) => sheet().cells[makeRef(row, col)] || { v: '' };
  const range = () => ({
    r1: Math.min(sel.row, anchor.row), r2: Math.max(sel.row, anchor.row),
    c1: Math.min(sel.col, anchor.col), c2: Math.max(sel.col, anchor.col),
  });

  function commit(nextWb, { keepHistory = true } = {}) {
    flashStatus = '';
    if (keepHistory) {
      history.push(serializeWorkbook(wb));
      if (history.length > 100) history.shift();
    }
    wb = normalizeWorkbook(nextWb);
    sheetIdx = Math.min(sheetIdx, wb.sheets.length - 1);
    wb.active = sheetIdx;
    onChange(serializeWorkbook(wb));
    render();
  }

  function setCell(row, col, raw, fmt) {
    // Checking rules are enforced, plainly: the typed value is not
    // saved and the message says what the cell must be. A
    // warn-but-allow rule saves the value and shows its warning
    // (P28-OFFICE).
    const problem = validationCheck(sheet(), makeRef(row, col),
      raw, wb);
    if (problem) {
      flashStatus = problem;
      render();
      focusCell();
      return false;
    }
    const warning = validationWarning(sheet(), makeRef(row, col),
      raw, wb);
    const next = JSON.parse(serializeWorkbook(wb));
    const ref = makeRef(row, col);
    const entry = { v: raw };
    const before = next.sheets[sheetIdx].cells[ref];
    const keepFmt = fmt ?? before?.fmt;
    if (keepFmt && keepFmt !== 'general') entry.fmt = keepFmt;
    // Editing the words never drops the cell's link or note.
    if (before?.link) entry.link = before.link;
    if (before?.note) entry.note = before.note;
    if (raw === '' && !entry.fmt && !entry.link && !entry.note) delete next.sheets[sheetIdx].cells[ref];
    else next.sheets[sheetIdx].cells[ref] = entry;
    next.sheets[sheetIdx].rows = Math.max(next.sheets[sheetIdx].rows, row);
    next.sheets[sheetIdx].cols = Math.max(next.sheets[sheetIdx].cols, col);
    commit(next);
    if (warning) {
      flashStatus = warning;
      keepFlashOnce = true;
      render();
    }
    return true;
  }

  // ------------------------------------------------------------ rendering
  container.innerHTML = `
    <div class="sheet-wrap">
      <div class="sheet-toolbar" role="toolbar" aria-label="Spreadsheet tools">
        <label class="settings-hint">Format
          <select class="provider-key-input sheet-format" aria-label="Cell format">
            ${FORMAT_OPTIONS.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}
          </select>
        </label>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="insert-row">Insert row</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="delete-row">Delete row</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="insert-col">Insert column</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="delete-col">Delete column</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="fill-down" title="Copy the top cell down (Ctrl+D)">Fill down</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="fill-right" title="Copy the left cell right (Ctrl+R)">Fill right</button>
        <button type="button" class="btn-secondary btn-sm sheet-undo" data-sheet-act="undo" disabled title="Undo — available after you make a change">Undo</button>
      </div>
      <details class="sheet-more-tools">
        <summary>More tools <span class="settings-hint">import, charts, sort, filter, print, rules, find</span></summary>
      <div class="sheet-toolbar sheet-import-row" role="toolbar" aria-label="Import">
        <label class="btn-secondary btn-sm sheet-import-label">
          Import CSV, Excel or ODS
          <input type="file" class="sheet-import sr-only" accept=".csv,.tsv,.xlsx,.ods">
        </label>
      </div>
      <div class="sheet-toolbar sheet-toolbar-2" role="toolbar" aria-label="Charts, sort and print">
        <label class="settings-hint">Chart
          <select class="provider-key-input sheet-chart-kind" aria-label="Chart kind">
            <option value="bar">Bar chart</option>
            <option value="line">Line chart</option>
            <option value="pie">Pie chart</option>
          </select>
        </label>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="add-chart"
          title="Select labels and numbers first, then add the chart">Add chart from selection</button>
        <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-chart-multi" checked> Compare all number columns</label>
        <label class="settings-hint">Only columns
          <input class="provider-key-input sheet-chart-cols" type="text" size="8"
            aria-label="Only these columns in the chart, like B, D"
            placeholder="e.g. B, D">
        </label>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="freeze"
          title="Keep the rows above and columns left of the active cell on screen">Freeze here</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="unfreeze">Unfreeze</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="sort-asc"
          title="Sort the selected rows by the active column">Sort A to Z</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="sort-desc">Sort Z to A</button>
        <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-sort-header" checked> First row is a heading</label>
        <label class="settings-hint">Show rows with
          <input class="provider-key-input sheet-filter" type="text" size="10"
            aria-label="Filter text for the active column" placeholder="filter text">
        </label>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="filter-apply">Filter</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="filter-clear">Show all rows</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="print-area"
          title="Print and PDF then cover only the selected cells">Print only selection</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="print-area-add"
          title="Add the selected cells as another print area">Add print area</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="print-area-clear">Clear print area</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="print">Print</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="merge"
          title="Join the selected cells into one">Merge cells</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="unmerge"
          title="Split merged cells in the selection back apart">Unmerge</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="hide-row"
          title="Hide the selected rows (the data stays)">Hide row</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="hide-col"
          title="Hide the selected columns (the data stays)">Hide column</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="show-hidden"
          title="Bring back every hidden row and column">Show hidden rows/columns</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="highlight-rules"
          aria-expanded="false"
          title="Add, edit or delete highlight rules (conditional formatting) for the selected cells">Highlight rules</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="checking-rules"
          aria-expanded="false"
          title="Add, edit or delete checking rules (data validation) for the selected cells">Checking rules</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="named-ranges"
          aria-expanded="false"
          title="Name a cell, a range or a formula — like TaxRate — then use the name in formulas, lists and charts">Named ranges</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="remove-conditional"
          title="Remove every highlight rule (colour scales, data bars, icons, top-10) from this sheet; Undo brings them back">Remove highlight rules</button>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="remove-validations"
          title="Remove every checking rule (data validation) from this sheet; Undo brings them back">Remove checking rules</button>
      </div>
      <div class="sheet-toolbar sheet-toolbar-3" role="toolbar" aria-label="Find and replace">
        <label class="settings-hint">Find
          <input class="provider-key-input sheet-find" type="text" size="14"
            aria-label="Find text in this sheet" placeholder="find text">
        </label>
        <label class="settings-hint">Replace with
          <input class="provider-key-input sheet-replace" type="text" size="14"
            aria-label="Replacement text" placeholder="new text">
        </label>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="replace-all"
          title="Replace in typed values only — formulas are not changed">Replace all</button>
        <span class="settings-hint">Typed values only — formulas are not changed.</span>
      </div>
      </details>
      <div class="sheet-formula-bar">
        <span class="sheet-ref" aria-hidden="true">A1</span>
        <label class="sheet-formula-label" for="">Formula</label>
        <input class="provider-key-input sheet-formula" type="text" spellcheck="false"
          aria-label="Formula bar — type a value or a formula like =SUM(B2:B5)"
          placeholder="Type a value, or a formula like =SUM(B2:B5)">
        <select class="provider-key-input sheet-valid-list"
          aria-label="Choose a value for this cell" hidden></select>
      </div>
      <p class="settings-hint sheet-hint">Arrow keys move, Tab moves across, Escape leaves the grid, Enter confirms, Ctrl+D fills down, Ctrl+F finds text. For a chart, select the labels and numbers (heading row included), then Add chart — bar and line charts can compare every number column, or only the columns you name in Only columns; a pie chart uses the last number column. The filter is saved with the sheet: filter one column, then another, and rows must match every filter. Print areas can be added one selection at a time. Merged cells, hidden rows and checking/highlight rules from Excel or ODS files are kept — the status line names anything hidden, and Show hidden rows/columns brings it back. Select cells, then Highlight rules or Checking rules, to add your own.</p>
      <div class="sheet-toolbar sheet-rules-panel" hidden role="region" aria-label="Highlight rules">
        <label class="settings-hint">Cells
          <input class="provider-key-input sheet-rule-range" type="text" size="10"
            aria-label="Cells this rule covers, like A1:A20" placeholder="A1:A20">
        </label>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="rule-use-selection"
          title="Use the cells selected in the grid">Use selected cells</button>
        <label class="settings-hint">Highlight
          <select class="provider-key-input sheet-rule-kind" aria-label="Kind of highlight rule">
            <option value="cell_is">Number or date is…</option>
            <option value="text">Text…</option>
            <option value="duplicate">Duplicate values</option>
            <option value="unique">Values that appear once</option>
            <option value="top10">Top or bottom values</option>
            <option value="average">Above or below average</option>
            <option value="colour_scale">Colour scale (low to high)</option>
            <option value="data_bar">Data bars</option>
            <option value="formula">Formula is true…</option>
            <option value="icon_set">Icons (traffic lights, arrows…)</option>
          </select>
        </label>
        <label class="settings-hint" data-rule-field="operator"><span class="sheet-rule-operator-label">When it</span>
          <select class="provider-key-input sheet-rule-operator" aria-label="How the rule matches"></select>
        </label>
        <label class="settings-hint" data-rule-field="value"><span class="sheet-rule-value-label">Value</span>
          <input class="provider-key-input sheet-rule-value" type="text" size="18"
            aria-label="Value to compare with">
        </label>
        <label class="settings-hint" data-rule-field="value2">and
          <input class="provider-key-input sheet-rule-value2" type="text" size="10"
            aria-label="Second value">
        </label>
        <label class="settings-hint" data-rule-field="top10">How many
          <input class="provider-key-input sheet-rule-rank" type="number" min="1" max="1000" size="5"
            aria-label="How many values to highlight" value="10">
        </label>
        <label class="settings-hint sheet-check" data-rule-field="top10"><input type="checkbox" class="sheet-rule-percent"> percent of the values</label>
        <label class="settings-hint sheet-check" data-rule-field="average"><input type="checkbox" class="sheet-rule-equal"> include values equal to the average</label>
        <span data-rule-field="style">
          <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-rule-use-fill" checked> Fill
            <input type="color" class="sheet-rule-fill" value="#ffc7ce" aria-label="Fill colour"></label>
          <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-rule-use-font"> Text colour
            <input type="color" class="sheet-rule-font" value="#9c0006" aria-label="Text colour"></label>
          <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-rule-bold"> Bold</label>
          <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-rule-italic"> Italic</label>
        </span>
        <span data-rule-field="scale">
          <label class="settings-hint">Low
            <input type="color" class="sheet-rule-low" value="#f8696b" aria-label="Colour for low values"></label>
          <label class="settings-hint">at <select class="provider-key-input sheet-rule-low-type" aria-label="How the low end is measured"><option value="min" selected>lowest value</option><option value="max">highest value</option><option value="num">a number</option><option value="percent">percent of the span</option><option value="percentile">percentile</option><option value="formula">a formula</option></select> <input class="provider-key-input sheet-rule-low-value" type="text" size="10" aria-label="Value for the low end" placeholder="value or =formula"></label>
          <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-rule-use-mid" checked> Middle
            <input type="color" class="sheet-rule-mid" value="#ffeb84" aria-label="Colour for middle values"></label>
          <label class="settings-hint">at <select class="provider-key-input sheet-rule-mid-type" aria-label="How the middle is measured"><option value="min">lowest value</option><option value="max">highest value</option><option value="num">a number</option><option value="percent">percent of the span</option><option value="percentile" selected>percentile</option><option value="formula">a formula</option></select> <input class="provider-key-input sheet-rule-mid-value" type="text" size="10" aria-label="Value for the middle" placeholder="value or =formula" value="50"></label>
          <label class="settings-hint">High
            <input type="color" class="sheet-rule-high" value="#63be7b" aria-label="Colour for high values"></label>
          <label class="settings-hint">at <select class="provider-key-input sheet-rule-high-type" aria-label="How the high end is measured"><option value="min">lowest value</option><option value="max" selected>highest value</option><option value="num">a number</option><option value="percent">percent of the span</option><option value="percentile">percentile</option><option value="formula">a formula</option></select> <input class="provider-key-input sheet-rule-high-value" type="text" size="10" aria-label="Value for the high end" placeholder="value or =formula"></label>
        </span>
        <span data-rule-field="bar">
          <label class="settings-hint">Bar colour
            <input type="color" class="sheet-rule-bar" value="#638ec6" aria-label="Data bar colour"></label>
          <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-rule-use-negative"> Negative bars
            <input type="color" class="sheet-rule-negative" value="#ff0000" aria-label="Colour for negative bars"></label>
          <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-rule-show-value" checked> Show the number</label>
          <label class="settings-hint">Shortest bar at <select class="provider-key-input sheet-rule-bar-min-type" aria-label="How the shortest bar is measured"><option value="min" selected>lowest value</option><option value="max">highest value</option><option value="num">a number</option><option value="percent">percent of the span</option><option value="percentile">percentile</option><option value="formula">a formula</option></select> <input class="provider-key-input sheet-rule-bar-min-value" type="text" size="10" aria-label="Value for the shortest bar" placeholder="value or =formula"></label>
          <label class="settings-hint">Longest bar at <select class="provider-key-input sheet-rule-bar-max-type" aria-label="How the longest bar is measured"><option value="min">lowest value</option><option value="max" selected>highest value</option><option value="num">a number</option><option value="percent">percent of the span</option><option value="percentile">percentile</option><option value="formula">a formula</option></select> <input class="provider-key-input sheet-rule-bar-max-value" type="text" size="10" aria-label="Value for the longest bar" placeholder="value or =formula"></label>
          <label class="settings-hint">Bars start
            <select class="provider-key-input sheet-rule-axis" aria-label="Where data bars start">
              <option value="automatic" selected>automatically (middle line below zero)</option>
              <option value="middle">from a middle line</option>
              <option value="">from the left</option>
            </select></label>
          <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-rule-use-axis-colour"> Middle line colour
            <input type="color" class="sheet-rule-axis-colour" value="#000000" aria-label="Colour for the middle line"></label>
          <label class="settings-hint">Bar fill
            <select class="provider-key-input sheet-rule-gradient" aria-label="Data bar fill">
              <option value="solid" selected>Solid</option>
              <option value="gradient">Fading (gradient)</option>
            </select></label>
          <label class="settings-hint">Shortest length %
            <input class="provider-key-input sheet-rule-min-length" type="number" min="0" max="100" size="4" aria-label="Shortest bar length, percent of the cell" placeholder="auto"></label>
          <label class="settings-hint">Longest length %
            <input class="provider-key-input sheet-rule-max-length" type="number" min="0" max="100" size="4" aria-label="Longest bar length, percent of the cell" placeholder="auto"></label>
        </span>
        <span data-rule-field="icons">
          <label class="settings-hint">Icons
            <select class="provider-key-input sheet-rule-icon-set" aria-label="Icon set">
              <option value="3TrafficLights1">Traffic lights (3)</option>
              <option value="3TrafficLights2">Traffic lights, rimmed (3)</option>
              <option value="3Arrows">Arrows (3)</option>
              <option value="3ArrowsGray">Grey arrows (3)</option>
              <option value="3Flags">Flags (3)</option>
              <option value="3Signs">Signs (3)</option>
              <option value="3Symbols">Symbols (3)</option>
              <option value="3Symbols2">Symbols, circled (3)</option>
              <option value="4TrafficLights">Traffic lights (4)</option>
              <option value="4Arrows">Arrows (4)</option>
              <option value="4ArrowsGray">Grey arrows (4)</option>
              <option value="4Rating">Rating (4)</option>
              <option value="4RedToBlack">Red to black (4)</option>
              <option value="5Arrows">Arrows (5)</option>
              <option value="5ArrowsGray">Grey arrows (5)</option>
              <option value="5Quarters">Quarters (5)</option>
              <option value="5Rating">Rating (5)</option>
              <option value="3Stars">Stars (3)</option>
              <option value="3Triangles">Triangles (3)</option>
              <option value="5Boxes">Boxes (5)</option>
            </select>
          </label>
          <label class="settings-hint">Thresholds are
            <select class="provider-key-input sheet-rule-threshold-type" aria-label="How icon thresholds are measured">
              <option value="percent">percent of the range</option>
              <option value="num">numbers</option>
              <option value="percentile">percentiles</option>
              <option value="formula">formulas, separated by semicolons</option>
            </select>
          </label>
          <label class="settings-hint">Thresholds
            <input class="provider-key-input sheet-rule-thresholds" type="text" size="14"
              aria-label="Icon thresholds, smallest first, separated by commas" value="0, 50, 80">
          </label>
          <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-rule-reverse"> Reverse the order</label>
          <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-rule-icon-show" checked> Show the number</label>
        </span>
        <label class="settings-hint sheet-check" data-rule-field="stop"><input type="checkbox" class="sheet-rule-stop"> Stop checking lower rules when this matches</label>
        <button type="button" class="btn-secondary btn-sm sheet-rule-save" data-sheet-act="rule-save">Add rule</button>
        <button type="button" class="btn-secondary btn-sm sheet-rule-cancel" data-sheet-act="rule-cancel" hidden>Cancel edit</button>
        <span class="settings-hint sheet-rule-message" role="status"></span>
        <p class="settings-hint" style="flex-basis:100%;margin:0">Rules are checked from the top of the list down; the first rule that matches a cell decides its colour. A new rule goes to the top. A formula rule is written for the first cell of its range — other cells adjust, so =MOD(ROW(),2)=0 bands every second row and =$B1="Paid" follows column B. A value typed with = is a formula bound, like =$B$1. Colour-scale ends and bar lengths can be measured by the lowest or highest value, a number, a percent of the span, a percentile or a formula. A rule from a file that is too detailed for this editor keeps working; you can delete it.</p>
        <div class="sheet-rule-list" style="flex-basis:100%"></div>
      </div>
      <div class="sheet-toolbar sheet-checking-panel" hidden role="region" aria-label="Checking rules">
        <label class="settings-hint">Cells
          <input class="provider-key-input sheet-valid-range" type="text" size="10"
            aria-label="Cells this checking rule covers, like A1:A20" placeholder="A1:A20">
        </label>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="valid-use-selection"
          title="Use the cells selected in the grid">Use selected cells</button>
        <label class="settings-hint">Must be
          <select class="provider-key-input sheet-valid-kind" aria-label="Kind of checking rule">
            <option value="list">Choose from a list</option>
            <option value="whole">Whole number</option>
            <option value="decimal">Number</option>
            <option value="date">Date</option>
            <option value="time">Time</option>
            <option value="text_length">Text length</option>
            <option value="custom">Formula is true…</option>
          </select>
        </label>
        <label class="settings-hint" data-valid-field="choices">Choices, one per line
          <textarea class="provider-key-input sheet-valid-choices" rows="3" cols="16"
            aria-label="Choices, one per line" placeholder="Yes&#10;No"></textarea>
        </label>
        <label class="settings-hint" data-valid-field="choices">or choices from cells or a named range
          <input class="provider-key-input sheet-valid-source" type="text" size="14"
            aria-label="Cells or named range the choices come from, like D1:D5, Lists!A1:A5 or Cities" placeholder="D1:D5, Lists!A1:A5 or Cities">
        </label>
        <label class="settings-hint" data-valid-field="operator">When it
          <select class="provider-key-input sheet-valid-operator" aria-label="How the value is compared"></select>
        </label>
        <label class="settings-hint" data-valid-field="value"><span class="sheet-valid-value-label">Value</span>
          <input class="provider-key-input sheet-valid-value" type="text" size="18"
            aria-label="Value to compare with">
        </label>
        <label class="settings-hint" data-valid-field="value2">and
          <input class="provider-key-input sheet-valid-value2" type="text" size="12"
            aria-label="Second value">
        </label>
        <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-valid-allow-blank" checked> Empty cells are allowed</label>
        <label class="settings-hint">When a value breaks it
          <select class="provider-key-input sheet-valid-error-style" aria-label="What happens when a value breaks the rule">
            <option value="stop">Stop it — do not save</option>
            <option value="warning">Warn but allow</option>
            <option value="information">Just tell me</option>
          </select>
        </label>
        <label class="settings-hint">Message when selected
          <input class="provider-key-input sheet-valid-prompt" type="text" size="16"
            aria-label="Message shown when a checked cell is selected" placeholder="optional">
        </label>
        <label class="settings-hint">Message when wrong
          <input class="provider-key-input sheet-valid-error" type="text" size="16"
            aria-label="Message shown when a value breaks the rule" placeholder="optional">
        </label>
        <button type="button" class="btn-secondary btn-sm sheet-valid-save" data-sheet-act="valid-save">Add rule</button>
        <button type="button" class="btn-secondary btn-sm sheet-valid-cancel" data-sheet-act="valid-cancel" hidden>Cancel edit</button>
        <span class="settings-hint sheet-valid-message" role="status"></span>
        <p class="settings-hint" style="flex-basis:100%;margin:0">A value that breaks its checking rule is not saved, and the message says what the cell must be. Untick “Empty cells are allowed” and the cell cannot be left empty. A formula rule is written for the first cell of its range; other cells adjust. A bound can be a formula too, like =$B$1 or =TODAY(). Choices can come from another sheet, like Lists!A1:A5, or from a named range, like Cities — editing the named cells changes the list. A new rule goes to the end of the list, so an older rule on the same cells keeps deciding.</p>
        <div class="sheet-valid-list-rules" style="flex-basis:100%"></div>
      </div>
      <div class="sheet-toolbar sheet-names-panel" hidden role="region" aria-label="Named ranges">
        <label class="settings-hint">Name
          <input class="provider-key-input sheet-name-name" type="text" size="16"
            aria-label="Name, like TaxRate or Prices" placeholder="TaxRate">
        </label>
        <label class="settings-hint">Refers to
          <input class="provider-key-input sheet-name-ref" type="text" size="24"
            aria-label="What the name refers to, like Data!$B$1, 0.18 or LAMBDA(x,x*2)"
            placeholder="Data!$B$1 or LAMBDA(x,x*2)">
        </label>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="name-use-selection"
          title="Use the cells selected in the grid">Use selected cells</button>
        <label class="settings-hint">Where it works
          <select class="provider-key-input sheet-name-scope" aria-label="Where this name works"></select>
        </label>
        <label class="settings-hint sheet-check"><input type="checkbox" class="sheet-name-hidden"> Hide it in name lists</label>
        <button type="button" class="btn-secondary btn-sm sheet-name-save" data-sheet-act="name-save">Add name</button>
        <button type="button" class="btn-secondary btn-sm sheet-name-cancel" data-sheet-act="name-cancel" hidden>Cancel edit</button>
        <span class="settings-hint sheet-name-message" role="status"></span>
        <p class="settings-hint" style="flex-basis:100%;margin:0">A named range gives cells or a formula a plain name: name the tax cell TaxRate, then write =B2*TaxRate anywhere. A name for the whole workbook works on every sheet; a name for one sheet works only there (and shadows a workbook name of the same spelling there). Refers to can be cells, a number like 0.18, a formula, or your own function like LAMBDA(x,x*2) — then call it by name, like DoubleIt(21). A named range can also feed a checking-rule list (type its name as the choices source) and a chart (Chart beside its name below). MAP, REDUCE, SCAN, BYROW, BYCOL and MAKEARRAY run a LAMBDA over cells — like =MAP(B1:B3,LAMBDA(x,x*2)) to double each number.</p>
        <div class="sheet-name-list" style="flex-basis:100%"></div>
      </div>
      <div class="sheet-scroll">
        <table class="sheet-grid" role="grid" aria-label="Spreadsheet grid"></table>
      </div>
      <div class="sheet-charts" role="group" aria-label="Charts"></div>
      <div class="sheet-more" hidden>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="more-rows">Show more rows</button>
      </div>
      <div class="sheet-foot">
        <div class="sheet-tabs" role="tablist" aria-label="Sheets"></div>
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="add-sheet">Add sheet</button>
        <span class="settings-hint sheet-status" role="status"></span>
      </div>
    </div>`;

  const grid = container.querySelector('.sheet-grid');
  const scrollEl = container.querySelector('.sheet-scroll');
  const formulaInput = container.querySelector('.sheet-formula');
  const refLabel = container.querySelector('.sheet-ref');
  const formatSelect = container.querySelector('.sheet-format');
  const statusEl = container.querySelector('.sheet-status');
  const tabsEl = container.querySelector('.sheet-tabs');
  const rulesPanel = container.querySelector('.sheet-rules-panel');
  // FIX10-UI: the three rule toggles carried aria-expanded with no
  // aria-controls; point each at its panel.
  for (const [act, panel] of [['highlight-rules', rulesPanel],
      ['checking-rules', container.querySelector('.sheet-checking-panel')],
      ['named-ranges', container.querySelector('.sheet-names-panel')]]) {
    const btn = container.querySelector(`[data-sheet-act="${act}"]`);
    if (btn && panel) {
      if (!panel.id) panel.id = `sheet-${act}-panel`;
      btn.setAttribute('aria-controls', panel.id);
    }
  }
  const ruleEl = (name) => rulesPanel.querySelector(`.sheet-rule-${name}`);
  let editingRule = null;  // index into sheet().conditional, or null
  const checkingPanel = container.querySelector(
    '.sheet-checking-panel');
  const validEl = (name) => checkingPanel.querySelector(
    `.sheet-valid-${name}`);
  let editingValid = null;  // index into sheet().validations
  const namesPanel = container.querySelector('.sheet-names-panel');
  const nameEl = (name) => namesPanel.querySelector(
    `.sheet-name-${name}`);
  let editingName = null;  // index into wb.names, or null
  if (readOnly) {
    container.querySelectorAll('button, select, input').forEach((el) => { el.disabled = true; });
  }

  // P24-OFFICE: merged cells, hidden rows/columns, checking rules
  // (data validation) and highlight rules (conditional formatting)
  // render honestly; hidden things are always named in the status
  // line and Show hidden rows/columns brings them back.
  const hiddenRowSet = () => new Set(sheet().hidden_rows || []);
  const hiddenColSet = () => new Set(sheet().hidden_cols || []);

  function normalizeSel() {
    const current = sheet();
    const area = mergeAt(current, sel.row, sel.col);
    if (area) {
      const { r1, c1 } = rangeBounds(area);
      sel = { row: r1, col: c1 };
    }
    const hiddenRows = hiddenRowSet();
    const hiddenCols = hiddenColSet();
    if (hiddenRows.has(sel.row)) {
      let row = sel.row;
      while (row <= current.rows && hiddenRows.has(row)) row += 1;
      if (row > current.rows) {
        row = sel.row;
        while (row >= 1 && hiddenRows.has(row)) row -= 1;
      }
      if (row >= 1) sel = { ...sel, row };
    }
    if (hiddenCols.has(sel.col)) {
      let col = sel.col;
      while (col <= current.cols && hiddenCols.has(col)) col += 1;
      if (col > current.cols) {
        col = sel.col;
        while (col >= 1 && hiddenCols.has(col)) col -= 1;
      }
      if (col >= 1) sel = { ...sel, col };
    }
    const area2 = mergeAt(current, sel.row, sel.col);
    if (area2) {
      const { r1, c1 } = rangeBounds(area2);
      sel = { row: r1, col: c1 };
    }
  }

  // P25-OFFICE: data bars and icon sets draw in the grid (and in
  // print) the way Excel/LibreOffice show them — a bar behind the
  // value, a small shape beside it. No emoji: plain SVG shapes in
  // the set's own red/amber/green order.
  function barBackground(bar) {
    // Lengths are percent of the cell (P29-OFFICE); a middle
    // axis gives each side half the cell. A fading bar lightens
    // towards its end; the middle line draws in its colour.
    const minLen = bar.min_length ?? 0;
    const maxLen = bar.max_length ?? 92;
    const width = minLen + Math.abs(bar.fraction)
      * (maxLen - minLen);
    const end = bar.gradient && /^#[0-9a-fA-F]{6}$/.test(bar.colour)
      ? `${bar.colour}66` : bar.colour;
    const axisLine = bar.axis === 'middle'
      ? `linear-gradient(to right, transparent 0 49.8%, `
        + `${bar.axis_colour || '#000000'} 49.8% 50.2%, `
        + 'transparent 50.2%), '
      : '';
    if (bar.axis === 'middle') {
      const half = Math.round(width / 2);
      if (bar.fraction >= 0) {
        return axisLine + 'linear-gradient(to right, '
          + `transparent 0 50%, ${bar.colour} 50%, `
          + `${end} ${50 + half}%, transparent ${50 + half}%)`;
      }
      const from = 50 - half;
      return axisLine + 'linear-gradient(to right, '
        + `transparent 0 ${from}%, ${end} ${from}%, `
        + `${bar.colour} 50%, transparent 50%)`;
    }
    const pct = Math.round(width);
    return `linear-gradient(to right, ${bar.colour} 0, `
      + `${end} ${pct}%, transparent ${pct}%)`;
  }

  function iconSvg(icon) {
    const at = icon.count > 1 ? icon.index / (icon.count - 1) : 1;
    // Meaning colours come from the theme tokens so the
    // colour-vision palettes reach these icons too.
    const colour = at < 0.34 ? 'var(--danger,#c0392b)'
      : at < 0.67 ? 'var(--warning,#d48806)' : 'var(--success,#2e7d32)';
    const name = String(icon.set || '');
    let shape;
    if (/arrow/i.test(name)) {
      const turn = at < 0.34 ? 180 : at < 0.67 ? 90 : 0;
      shape = `<path d="M7 1 L12 11 L2 11 Z" style="fill:${colour}" `
        + `transform="rotate(${turn} 7 7)"/>`;
    } else if (/rating|quarter/i.test(name)) {
      shape = `<circle cx="7" cy="7" r="5.5" fill="none" `
        + `style="stroke:${colour}" stroke-width="1.6"/>`
        + `<path d="M7 7 L7 1.5 A5.5 5.5 0 0 1 `
        + `${7 + 5.5 * Math.sin(at * 6.283)} `
        + `${7 - 5.5 * Math.cos(at * 6.283)} Z" style="fill:${colour}"/>`;
    } else if (/flag/i.test(name)) {
      shape = `<path d="M3 13 L3 1 L12 4 L3 7" style="fill:${colour}"/>`;
    } else if (/star/i.test(name)) {
      shape = `<path d="M7 1 L9 5.5 L13.5 6 L10 9 L11 13.5 `
        + `L7 11 L3 13.5 L4 9 L0.5 6 L5 5.5 Z" style="fill:${colour}"/>`;
    } else if (/triangle/i.test(name)) {
      shape = `<path d="M7 2 L13 12 L1 12 Z" style="fill:${colour}"/>`;
    } else if (/box|sign|symbol/i.test(name)) {
      shape = `<rect x="2.5" y="2.5" width="9" height="9" `
        + `style="fill:${colour}"/>`;
    } else {
      shape = `<circle cx="7" cy="7" r="5.5" style="fill:${colour}"/>`;
    }
    return `<svg width="14" height="14" viewBox="0 0 14 14" `
      + `aria-hidden="true" style="vertical-align:middle">${shape}</svg> `;
  }

  // P26/P27-OFFICE: highlight-rule authoring. The form speaks
  // plain words; buildConditionalRule (core, mirrored in the
  // backend) turns it into the stored rule or one plain refusal.
  // Imported detail beyond the form is listed and deletable but
  // not editable here — flattening it would lose detail.
  const RULE_OPERATOR_OPTIONS = {
    cell_is: [['equal', 'is equal to'], ['not_equal', 'is not equal to'],
      ['greater_than', 'is greater than'],
      ['greater_than_or_equal', 'is at least'],
      ['less_than', 'is less than'],
      ['less_than_or_equal', 'is at most'],
      ['between', 'is between'], ['not_between', 'is outside']],
    text: [['contains', 'contains'], ['not_contains', 'does not contain'],
      ['begins_with', 'begins with'], ['ends_with', 'ends with']],
    top10: [['top', 'the top values'], ['bottom', 'the bottom values']],
    average: [['above', 'values above average'],
      ['below', 'values below average']],
  };
  const RULE_FIELDS = {
    cell_is: ['operator', 'value', 'style'],
    text: ['operator', 'value', 'style'],
    formula: ['value', 'style'],
    duplicate: ['style'], unique: ['style'],
    top10: ['operator', 'top10', 'style'],
    average: ['operator', 'average', 'style'],
    colour_scale: ['scale'], data_bar: ['bar'],
    icon_set: ['icons'],
  };

  function selectionRangeText() {
    const { r1, r2, c1, c2 } = range();
    return r1 === r2 && c1 === c2 ? makeRef(r1, c1)
      : `${makeRef(r1, c1)}:${makeRef(r2, c2)}`;
  }

  function syncRuleForm(keepOperator = null) {
    const kind = ruleEl('kind').value;
    const operator = ruleEl('operator');
    const options = RULE_OPERATOR_OPTIONS[kind] || [];
    const wanted = keepOperator || operator.value;
    operator.innerHTML = options.map(([value, label]) =>
      `<option value="${value}">${label}</option>`).join('');
    if (options.some(([value]) => value === wanted)) {
      operator.value = wanted;
    }
    ruleEl('operator-label').textContent = kind === 'text'
      ? 'When the text' : kind === 'cell_is' ? 'When it' : 'Highlight';
    ruleEl('value-label').textContent = kind === 'text'
      ? 'Text' : kind === 'formula' ? 'Formula' : 'Value';
    ruleEl('value').placeholder = kind === 'formula'
      ? '=MOD(ROW(),2)=0'
      : kind === 'cell_is' ? 'a value, or =formula like =$B$1' : '';
    const shown = new Set(RULE_FIELDS[kind] || []);
    shown.add('stop');
    if (kind === 'cell_is'
      && ['between', 'not_between'].includes(operator.value)) {
      shown.add('value2');
    }
    rulesPanel.querySelectorAll('[data-rule-field]').forEach((el) => {
      el.hidden = !shown.has(el.dataset.ruleField);
    });
    syncBoundInputs();
  }

  // A lowest/highest bound needs no value; the middle bound
  // needs the middle colour switched on (P29-OFFICE).
  function syncBoundInputs() {
    for (const end of ['low', 'mid', 'high',
      'bar-min', 'bar-max']) {
      const type = ruleEl(`${end}-type`);
      const value = ruleEl(`${end}-value`);
      if (!type || !value) continue;
      value.disabled = ['min', 'max'].includes(type.value)
        || (end === 'mid' && !ruleEl('use-mid').checked);
      type.disabled = end === 'mid'
        && !ruleEl('use-mid').checked;
    }
  }

  function renderRuleList() {
    if (rulesPanel.hidden) return;
    const rules = sheet().conditional || [];
    const list = ruleEl('list');
    if (!rules.length) {
      list.innerHTML = '<p class="settings-hint" style="margin:0">'
        + 'No highlight rules on this sheet yet.</p>';
      return;
    }
    list.innerHTML = rules.map((rule, index) => {
      const editable = conditionalRuleSpec(rule) !== null;
      return `<div class="sheet-toolbar" style="margin-top:var(--space-2)">
        <span class="settings-hint">${index + 1}. `
        + `${escapeHtml(conditionalDescription(rule))}`
        + `${rule.stop_if_true ? ' (stops lower rules)' : ''}</span>
        <button type="button" class="btn-secondary btn-sm" `
        + `data-rule-edit="${index}"${editable && !readOnly ? '' : ' disabled'} aria-label="Edit highlight rule ${index + 1}" `
        + `title="${editable ? 'Edit this rule'
          : 'This imported rule is too detailed for the simple editor — it keeps working, and you can delete it'}">Edit</button>
        <button type="button" class="btn-secondary btn-sm" `
        + `data-rule-delete="${index}"${readOnly ? ' disabled' : ''} aria-label="Delete highlight rule ${index + 1}" `
        + `title="Delete this rule; Undo brings it back">Delete</button>
      </div>`;
    }).join('');
  }

  function stopEditingRule(message = '') {
    editingRule = null;
    ruleEl('save').textContent = 'Add rule';
    ruleEl('cancel').hidden = true;
    ruleEl('message').textContent = message;
  }

  function editRule(index) {
    const rule = (sheet().conditional || [])[index];
    const spec = rule && conditionalRuleSpec(rule);
    if (!spec) {
      ruleEl('message').textContent = 'That rule is too detailed '
        + 'for the simple editor — it keeps working, and you can '
        + 'delete it.';
      return;
    }
    editingRule = index;
    ruleEl('range').value = spec.range;
    ruleEl('kind').value = spec.kind;
    syncRuleForm(spec.kind === 'top10'
      ? (spec.bottom ? 'bottom' : 'top')
      : spec.kind === 'average'
        ? (spec.above ? 'above' : 'below') : spec.operator);
    ruleEl('value').value = spec.value || '';
    ruleEl('value2').value = spec.value2 || '';
    ruleEl('rank').value = spec.rank || 10;
    ruleEl('percent').checked = spec.percent === true;
    ruleEl('equal').checked = spec.equal === true;
    ruleEl('use-fill').checked = Boolean(spec.fill);
    if (spec.fill) ruleEl('fill').value = spec.fill;
    ruleEl('use-font').checked = Boolean(spec.font);
    if (spec.font) ruleEl('font').value = spec.font;
    ruleEl('bold').checked = spec.bold === true;
    ruleEl('italic').checked = spec.italic === true;
    if (spec.lowColour) ruleEl('low').value = spec.lowColour;
    if (spec.lowType) ruleEl('low-type').value = spec.lowType;
    ruleEl('low-value').value = spec.lowValue || '';
    ruleEl('use-mid').checked = spec.useMid !== false;
    if (spec.midColour) ruleEl('mid').value = spec.midColour;
    if (spec.midType) ruleEl('mid-type').value = spec.midType;
    ruleEl('mid-value').value = spec.midValue ?? '50';
    if (spec.highColour) ruleEl('high').value = spec.highColour;
    if (spec.highType) ruleEl('high-type').value = spec.highType;
    ruleEl('high-value').value = spec.highValue || '';
    if (spec.barColour) ruleEl('bar').value = spec.barColour;
    ruleEl('use-negative').checked = Boolean(spec.negativeColour);
    if (spec.negativeColour) {
      ruleEl('negative').value = spec.negativeColour;
    }
    if (spec.barMinType) {
      ruleEl('bar-min-type').value = spec.barMinType;
    }
    ruleEl('bar-min-value').value = spec.barMinValue || '';
    if (spec.barMaxType) {
      ruleEl('bar-max-type').value = spec.barMaxType;
    }
    ruleEl('bar-max-value').value = spec.barMaxValue || '';
    ruleEl('axis').value = spec.axisPosition || '';
    ruleEl('use-axis-colour').checked = Boolean(spec.axisColour);
    if (spec.axisColour) {
      ruleEl('axis-colour').value = spec.axisColour;
    }
    ruleEl('gradient').value = spec.gradient
      ? 'gradient' : 'solid';
    ruleEl('min-length').value = spec.minLength ?? '';
    ruleEl('max-length').value = spec.maxLength ?? '';
    ruleEl('show-value').checked = spec.showValue !== false;
    syncBoundInputs();
    if (spec.iconSet) ruleEl('icon-set').value = spec.iconSet;
    if (spec.thresholdType) {
      ruleEl('threshold-type').value = spec.thresholdType;
    }
    if (spec.thresholds) {
      ruleEl('thresholds').value = spec.thresholds;
    }
    ruleEl('reverse').checked = spec.reverse === true;
    ruleEl('stop').checked = spec.stopIfTrue === true;
    ruleEl('icon-show').checked = spec.showValue !== false;
    ruleEl('save').textContent = 'Save rule';
    ruleEl('cancel').hidden = false;
    ruleEl('message').textContent = `Editing rule ${index + 1}: `
      + conditionalDescription(rule);
    ruleEl('range').focus();
  }

  function saveRule() {
    const kind = ruleEl('kind').value;
    const operator = ruleEl('operator').value;
    const spec = {
      range: ruleEl('range').value, kind,
      operator: ['cell_is', 'text'].includes(kind)
        ? operator : undefined,
      value: ruleEl('value').value,
      value2: ruleEl('value2').value,
      rank: ruleEl('rank').value,
      percent: ruleEl('percent').checked,
      bottom: operator === 'bottom',
      above: operator !== 'below',
      equal: ruleEl('equal').checked,
      fill: ruleEl('use-fill').checked ? ruleEl('fill').value : '',
      font: ruleEl('use-font').checked ? ruleEl('font').value : '',
      bold: ruleEl('bold').checked,
      italic: ruleEl('italic').checked,
      lowColour: ruleEl('low').value,
      lowType: ruleEl('low-type').value,
      lowValue: ruleEl('low-value').value,
      useMid: ruleEl('use-mid').checked,
      midColour: ruleEl('mid').value,
      midType: ruleEl('mid-type').value,
      midValue: ruleEl('mid-value').value,
      highColour: ruleEl('high').value,
      highType: ruleEl('high-type').value,
      highValue: ruleEl('high-value').value,
      barColour: ruleEl('bar').value,
      negativeColour: ruleEl('use-negative').checked
        ? ruleEl('negative').value : '',
      barMinType: ruleEl('bar-min-type').value,
      barMinValue: ruleEl('bar-min-value').value,
      barMaxType: ruleEl('bar-max-type').value,
      barMaxValue: ruleEl('bar-max-value').value,
      axisPosition: ruleEl('axis').value,
      axisColour: ruleEl('use-axis-colour').checked
        ? ruleEl('axis-colour').value : '',
      gradient: ruleEl('gradient').value === 'gradient',
      minLength: ruleEl('min-length').value,
      maxLength: ruleEl('max-length').value,
      showValue: kind === 'icon_set'
        ? ruleEl('icon-show').checked
        : ruleEl('show-value').checked,
      iconSet: ruleEl('icon-set').value,
      thresholdType: ruleEl('threshold-type').value,
      thresholds: ruleEl('thresholds').value,
      reverse: ruleEl('reverse').checked,
      stopIfTrue: ruleEl('stop').checked,
    };
    const built = buildConditionalRule(spec, wb.names || []);
    if (built.error) {
      ruleEl('message').textContent = built.error;
      return;
    }
    const wasEditing = editingRule !== null;
    try {
      commit(upsertConditionalRule(wb, sheetIdx, built.rule,
        editingRule));
    } catch (err) {
      ruleEl('message').textContent = err.message;
      return;
    }
    stopEditingRule(wasEditing ? 'Rule saved.' : 'Rule added.');
    flashStatus = `${wasEditing ? 'Highlight rule saved'
      : 'Highlight rule added'}: `
      + `${conditionalDescription(built.rule)} — Undo undoes it.`;
    render();
  }

  // P27-OFFICE: checking-rule authoring, the same plain-words
  // pattern as highlight rules. buildValidationRule (core,
  // mirrored in the backend) builds the stored rule or refuses
  // plainly; detail beyond the form stays uneditable.
  const VALID_OPERATOR_OPTIONS = [
    ['equal', 'is equal to'], ['not_equal', 'is not equal to'],
    ['greater_than', 'is greater than'],
    ['greater_than_or_equal', 'is at least'],
    ['less_than', 'is less than'],
    ['less_than_or_equal', 'is at most'],
    ['between', 'is between'], ['not_between', 'is outside'],
  ];
  const VALID_FIELDS = {
    list: ['choices'],
    whole: ['operator', 'value'], decimal: ['operator', 'value'],
    date: ['operator', 'value'], time: ['operator', 'value'],
    text_length: ['operator', 'value'], custom: ['value'],
  };

  function syncValidForm(keepOperator = null) {
    const kind = validEl('kind').value;
    const operator = validEl('operator');
    const wanted = keepOperator || operator.value;
    operator.innerHTML = VALID_OPERATOR_OPTIONS.map(
      ([value, label]) =>
        `<option value="${value}">${label}</option>`).join('');
    if (VALID_OPERATOR_OPTIONS.some(([value]) => value === wanted)) {
      operator.value = wanted;
    }
    validEl('value-label').textContent = kind === 'custom'
      ? 'Formula' : kind === 'date' ? 'Date (2026-01-31)'
        : kind === 'time' ? 'Time (09:00)'
          : kind === 'text_length' ? 'Characters' : 'Value';
    validEl('value').placeholder = kind === 'custom'
      ? '=A1>0' : kind === 'text_length' ? 'or =formula'
        : 'empty for any, or =formula';
    const shown = new Set(VALID_FIELDS[kind] || []);
    if (['between', 'not_between'].includes(operator.value)
      && shown.has('operator')) {
      shown.add('value2');
    }
    checkingPanel.querySelectorAll('[data-valid-field]')
      .forEach((el) => {
        el.hidden = !shown.has(el.dataset.validField);
      });
  }

  function renderValidList() {
    if (checkingPanel.hidden) return;
    const rules = sheet().validations || [];
    const list = validEl('list-rules');
    if (!rules.length) {
      list.innerHTML = '<p class="settings-hint" style="margin:0">'
        + 'No checking rules on this sheet yet.</p>';
      return;
    }
    list.innerHTML = rules.map((rule, index) => {
      const editable = validationRuleSpec(rule) !== null;
      const empty = rule.allow_blank === false
        ? ' (cannot be left empty)' : '';
      const warn = rule.error_style === 'warning'
        ? ' (warn but allow)' : rule.error_style
          ? ' (just tells you)' : '';
      return `<div class="sheet-toolbar" style="margin-top:var(--space-2)">
        <span class="settings-hint">${index + 1}. `
        + `${escapeHtml(rule.range)} must be `
        + `${escapeHtml(validationDescription(rule))}${empty}${warn}</span>
        <button type="button" class="btn-secondary btn-sm" `
        + `data-valid-edit="${index}"${editable && !readOnly ? '' : ' disabled'} aria-label="Edit checking rule ${index + 1} for ${escapeHtml(rule.range)}" `
        + `title="${editable ? 'Edit this rule'
          : 'This imported rule is too detailed for the simple editor — it keeps working, and you can delete it'}">Edit</button>
        <button type="button" class="btn-secondary btn-sm" `
        + `data-valid-delete="${index}"${readOnly ? ' disabled' : ''} aria-label="Delete checking rule ${index + 1} for ${escapeHtml(rule.range)}" `
        + `title="Delete this rule; Undo brings it back">Delete</button>
      </div>`;
    }).join('');
  }

  function stopEditingValid(message = '') {
    editingValid = null;
    validEl('save').textContent = 'Add rule';
    validEl('cancel').hidden = true;
    validEl('message').textContent = message;
  }

  function editValid(index) {
    const rule = (sheet().validations || [])[index];
    const spec = rule && validationRuleSpec(rule);
    if (!spec) {
      validEl('message').textContent = 'That rule is too detailed '
        + 'for the simple editor — it keeps working, and you can '
        + 'delete it.';
      return;
    }
    editingValid = index;
    validEl('range').value = spec.range;
    validEl('kind').value = spec.kind;
    syncValidForm(spec.operator);
    validEl('choices').value = spec.choices || '';
    validEl('source').value = spec.sourceRange || '';
    validEl('value').value = spec.value || '';
    validEl('value2').value = spec.value2 || '';
    validEl('allow-blank').checked = spec.allowBlank !== false;
    validEl('error-style').value = spec.errorStyle || 'stop';
    validEl('prompt').value = spec.prompt || '';
    validEl('error').value = spec.error || '';
    validEl('save').textContent = 'Save rule';
    validEl('cancel').hidden = false;
    validEl('message').textContent = `Editing rule ${index + 1}: `
      + `${rule.range} must be ${validationDescription(rule)}`;
    validEl('range').focus();
  }

  function saveValid() {
    const spec = {
      range: validEl('range').value,
      kind: validEl('kind').value,
      operator: validEl('operator').value,
      value: validEl('value').value,
      value2: validEl('value2').value,
      choices: validEl('choices').value,
      sourceRange: validEl('source').value,
      allowBlank: validEl('allow-blank').checked,
      errorStyle: validEl('error-style').value,
      sheetName: sheet().name,
      sheetNames: wb.sheets.map((s) => s.name),
      prompt: validEl('prompt').value,
      error: validEl('error').value,
    };
    // Titles from an imported rule ride through an edit even
    // though the form only shows the messages.
    if (editingValid !== null) {
      const before = (sheet().validations || [])[editingValid];
      if (before?.prompt_title) {
        spec.promptTitle = before.prompt_title;
      }
      if (before?.error_title) spec.errorTitle = before.error_title;
    }
    const built = buildValidationRule(spec, wb.names || []);
    if (built.error) {
      validEl('message').textContent = built.error;
      return;
    }
    const wasEditing = editingValid !== null;
    try {
      commit(upsertValidationRule(wb, sheetIdx, built.rule,
        editingValid));
    } catch (err) {
      validEl('message').textContent = err.message;
      return;
    }
    stopEditingValid(wasEditing ? 'Rule saved.' : 'Rule added.');
    flashStatus = `${wasEditing ? 'Checking rule saved'
      : 'Checking rule added'}: ${built.rule.range} must be `
      + `${validationDescription(built.rule)} — Undo undoes it.`;
    render();
  }

  // P33-OFFICE: named ranges (defined names) authoring, the
  // same plain-words pattern as the rule panels. Names arrive
  // by import too; every one lists here with its scope, and a
  // name pointing at cells can become a chart in one click.
  function syncNameScope() {
    const scope = nameEl('scope');
    const wanted = scope.value;
    scope.innerHTML = '<option value="">Whole workbook</option>'
      + wb.sheets.map((sh) => `<option value="${escapeHtml(sh.name)}">`
        + `Only on ${escapeHtml(sh.name)}</option>`).join('');
    if ([...scope.options].some((o) => o.value === wanted)) {
      scope.value = wanted;
    }
  }

  function renderNameList() {
    if (namesPanel.hidden) return;
    syncNameScope();
    const names = wb.names || [];
    const list = nameEl('list');
    if (!names.length) {
      list.innerHTML = '<p class="settings-hint" style="margin:0">'
        + 'No named ranges yet. Select some cells, type a name '
        + 'like Prices, and Add name — then =SUM(Prices) works '
        + 'in any formula.</p>';
      return;
    }
    const shown = names.slice(0, 100);
    list.innerHTML = shown.map((entry, index) => (
      `<div class="sheet-toolbar" style="margin-top:var(--space-2)">
        <span class="settings-hint">${index + 1}. `
        + `${escapeHtml(definedNameDescription(entry))}</span>
        <button type="button" class="btn-secondary btn-sm" `
        + `data-name-chart="${index}"${readOnly ? ' disabled' : ''} aria-label="Chart named range ${index + 1}" `
        + `title="Add a chart of the cells this name points at">Chart</button>
        <button type="button" class="btn-secondary btn-sm" `
        + `data-name-edit="${index}"${readOnly ? ' disabled' : ''} aria-label="Edit named range ${index + 1}" `
        + `title="Edit this name">Edit</button>
        <button type="button" class="btn-secondary btn-sm" `
        + `data-name-delete="${index}"${readOnly ? ' disabled' : ''} aria-label="Delete named range ${index + 1}" `
        + `title="Delete this name; Undo brings it back">Delete</button>
      </div>`)).join('')
      + (names.length > shown.length
        ? `<p class="settings-hint" style="margin:var(--space-2) 0 0">`
          + `Showing ${shown.length} of ${names.length} named `
          + 'ranges.</p>' : '');
  }

  function stopEditingName(message = '') {
    editingName = null;
    nameEl('save').textContent = 'Add name';
    nameEl('cancel').hidden = true;
    nameEl('message').textContent = message;
  }

  function editName(index) {
    const entry = (wb.names || [])[index];
    if (!entry) return;
    editingName = index;
    syncNameScope();
    nameEl('name').value = entry.name;
    nameEl('ref').value = entry.ref;
    nameEl('scope').value = entry.sheet || '';
    nameEl('hidden').checked = entry.hidden === true;
    nameEl('save').textContent = 'Save name';
    nameEl('cancel').hidden = false;
    nameEl('message').textContent = `Editing `
      + definedNameDescription(entry);
    nameEl('name').focus();
  }

  function saveName() {
    const spec = {
      name: nameEl('name').value,
      ref: nameEl('ref').value,
      scope: nameEl('scope').value,
      hidden: nameEl('hidden').checked,
    };
    const built = buildDefinedName(spec, wb.names || [],
      wb.sheets.map((sh) => sh.name), editingName);
    if (built.error) {
      nameEl('message').textContent = built.error;
      return;
    }
    const wasEditing = editingName !== null;
    try {
      commit(upsertDefinedName(wb, built.entry, editingName));
    } catch (err) {
      nameEl('message').textContent = err.message;
      return;
    }
    stopEditingName(wasEditing ? 'Name saved.' : 'Name added.');
    if (!wasEditing) {
      nameEl('name').value = '';
      nameEl('ref').value = '';
      nameEl('hidden').checked = false;
    }
    flashStatus = `${wasEditing ? 'Named range saved'
      : 'Named range added'}: `
      + `${definedNameDescription(built.entry)} — Undo undoes it.`;
    render();
  }

  function chartFromName(index) {
    const entry = (wb.names || [])[index];
    if (!entry) return;
    const source = entry.sheet
      ? `${entry.sheet}!${entry.name}` : entry.name;
    const resolved = resolveDefinedNameRange(wb, sheetIdx, source);
    if (!resolved) {
      nameEl('message').textContent = `${entry.name} does not `
        + 'point at cells, so there is nothing to chart — a '
        + 'name referring to cells like Data!$A$1:$B$6 can be '
        + 'charted.';
      return;
    }
    const { r1, r2, c1, c2 } = rangeBounds(resolved.range);
    if (r2 - r1 < 1) {
      nameEl('message').textContent = `${entry.name} points at `
        + 'one row — a chart needs labels and numbers in at '
        + 'least two rows.';
      return;
    }
    const next = JSON.parse(serializeWorkbook(wb));
    const charts = next.sheets[sheetIdx].charts || [];
    if (charts.length >= 12) {
      nameEl('message').textContent = 'This sheet already has '
        + '12 charts — remove one first.';
      return;
    }
    const kind = container.querySelector('.sheet-chart-kind').value;
    const chart = { id: `chart${Date.now().toString(36)}`, kind,
      title: '', range: resolved.range, name: source };
    if (resolved.sheetIdx !== sheetIdx) chart.sheet = resolved.sheet;
    const compareAll = container.querySelector(
      '.sheet-chart-multi')?.checked;
    if (compareAll && kind !== 'pie' && c2 - c1 >= 2) {
      chart.multi = true;
    }
    charts.push(chart);
    next.sheets[sheetIdx].charts = charts;
    commit(next);
    flashStatus = `Chart added from the named range `
      + `${entry.name} (${resolved.sheet}!${resolved.range}) `
      + '— it follows the name if the name moves. Undo undoes it.';
    render();
  }

  function render() {
    normalizeSel();
    const current = sheet();
    const values = evaluateWorkbook(wb)[sheetIdx];
    // P32-OFFICE: which empty cells show a spilled value, and
    // the formula cell it spills from.
    const spillFrom = spillOverlay(wb)[sheetIdx];
    const { r1, r2, c1, c2 } = range();
    const rowsShown = Math.min(current.rows, renderRows);
    const hiddenRows = hiddenRowSet();
    const hiddenCols = hiddenColSet();
    const visibleCols = [];
    for (let col = 1; col <= current.cols; col += 1) {
      if (!hiddenCols.has(col)) visibleCols.push(col);
    }
    const visibleRows = [];
    for (let row = 1; row <= rowsShown; row += 1) {
      if (!hiddenRows.has(row)) visibleRows.push(row);
    }
    const condStyles = conditionalStyles(current, values, wb);
    // Cells whose value breaks their checking rule get a marker;
    // only rule ranges are scanned, never the whole grid.
    const invalid = {};
    for (const rule of current.validations || []) {
      const b = rangeBounds(rule.range);
      if ((b.r2 - b.r1 + 1) * (b.c2 - b.c1 + 1) > 10000) continue;
      for (let row = b.r1; row <= b.r2; row += 1) {
        for (let col = b.c1; col <= b.c2; col += 1) {
          const ref = makeRef(row, col);
          const cell = current.cells[ref];
          if (!cell?.v) {
            // An empty cell that cannot be left empty is marked.
            if (rule.allow_blank === false) {
              invalid[ref] = validationCheck(current, ref, '', wb);
            }
            continue;
          }
          const raw = cell.v.startsWith('=')
            ? valueToText(values[ref]) : cell.v;
          const problem = raw && !String(raw).startsWith('#')
            ? validationCheck(current, ref, raw, wb) : null;
          if (problem) invalid[ref] = problem;
        }
      }
    }
    // Merged display: the first visible cell of a merge carries the
    // value and spans the visible part; covered cells are not drawn.
    const mergeRender = new Map();
    const coveredVisible = new Set();
    for (const area of current.merges || []) {
      const b = rangeBounds(area);
      const rows = visibleRows.filter((r) => r >= b.r1 && r <= b.r2);
      const cols = visibleCols.filter((c) => c >= b.c1 && c <= b.c2);
      if (!rows.length || !cols.length) continue;
      mergeRender.set(`${rows[0]},${cols[0]}`, {
        area, colspan: cols.length, rowspan: rows.length,
        topRow: b.r1, topCol: b.c1,
      });
      for (const r of rows) {
        for (const c of cols) {
          if (r !== rows[0] || c !== cols[0]) {
            coveredVisible.add(`${r},${c}`);
          }
        }
      }
    }
    const freezeRows = current.freeze_rows || 0;
    const freezeCols = current.freeze_cols || 0;
    const colWidth = (col) => current.col_widths[colToLetters(col)] || 120;
    const colLeft = (col) => {
      let left = 44;
      for (const c of visibleCols) {
        if (c >= col) break;
        left += colWidth(c);
      }
      return left;
    };
    const frozenRowIndex = new Map(
      visibleRows.filter((r) => r <= freezeRows)
        .map((r, i) => [r, i]));
    let html = '<thead><tr><th class="sheet-corner" aria-hidden="true"></th>';
    for (const col of visibleCols) {
      const letters = colToLetters(col);
      const width = colWidth(col);
      const frozenCol = col <= freezeCols;
      html += `<th class="sheet-colhead${col >= c1 && col <= c2 ? ' sheet-head-active' : ''}${frozenCol ? ' sheet-frozen' : ''}"
        style="width:${width}px;min-width:${width}px${frozenCol ? `;left:${colLeft(col)}px` : ''}" data-col="${col}">
        <span>${letters}</span><span class="sheet-col-resize" data-resize="${col}"
        title="Drag to change column width" aria-hidden="true"></span></th>`;
    }
    html += '</tr></thead><tbody>';
    const filter = current.filter || null;
    const filterInput = container.querySelector('.sheet-filter');
    if (filterInput && document.activeElement !== filterInput) {
      // Show this column's own condition, if it has one.
      filterInput.value = filter?.find((c) => c.col === sel.col)?.text || '';
    }
    let filterHiddenRows = 0;
    for (const row of visibleRows) {
      if (filter && row > Math.max(1, freezeRows)
        && rowHiddenByFilter(current, values, row)) {
        filterHiddenRows += 1; continue;
      }
      const frozenRow = row <= freezeRows;
      const frozenTop = 31 + (frozenRowIndex.get(row) || 0) * 31;
      html += `<tr><th class="sheet-rowhead${row >= r1 && row <= r2 ? ' sheet-head-active' : ''}${frozenRow ? ' sheet-frozen' : ''}"
        ${frozenRow ? `style="top:${frozenTop}px"` : ''}
        data-row="${row}">${row}</th>`;
      for (const col of visibleCols) {
        if (coveredVisible.has(`${row},${col}`)) continue;
        const merge = mergeRender.get(`${row},${col}`);
        const cellRow = merge ? merge.topRow : row;
        const cellCol = merge ? merge.topCol : col;
        const ref = makeRef(cellRow, cellCol);
        const cell = current.cells[ref];
        const value = values[ref];
        const spilled = !cell?.v && spillFrom[ref];
        const text = cell || spilled
          ? formatValue(value, cell?.fmt || 'general') : '';
        const numeric = typeof value === 'number';
        // P51B122-F: only a real formula error code is styled
        // as an error — a typed "#hashtag" is just text — and
        // the cell title says in plain words what the code
        // means (the code itself stays Excel-true in the cell).
        const errorWords = ERROR_WORDS[value];
        const isError = Boolean(errorWords);
        const selected = cellRow >= r1 && cellRow <= r2
          && cellCol >= c1 && cellCol <= c2;
        const active = cellRow === sel.row && cellCol === sel.col;
        const frozen = row <= freezeRows || col <= freezeCols;
        const cond = condStyles[ref] || {};
        const rule = validationAt(current, cellRow, cellCol);
        const styleParts = [];
        if (row <= freezeRows) styleParts.push(`top:${frozenTop}px`);
        if (col <= freezeCols) styleParts.push(`left:${colLeft(col)}px`);
        if (cond.fill) styleParts.push(`background:${cond.fill}`);
        if (cond.bar) {
          styleParts.push(`background:${barBackground(cond.bar)}`);
        }
        if (cond.font) styleParts.push(`color:${cond.font}`);
        if (cond.bold) styleParts.push('font-weight:700');
        if (cond.italic) styleParts.push('font-style:italic');
        const hideValue = cond.bar?.show_value === false
          || cond.icon?.show_value === false;
        const cellTitle = [
          invalid[ref] || '',
          rule ? `Rule: ${validationDescription(rule)}` : '',
          ...(current.conditional || [])
            .filter((r) => {
              const b = rangeBounds(r.range);
              return cellRow >= b.r1 && cellRow <= b.r2
                && cellCol >= b.c1 && cellCol <= b.c2;
            })
            .map((r) => `Highlight: ${conditionalDescription(r)}`),
          merge ? `Merged cells ${merge.area}` : '',
          spilled ? `Spilled from ${spillFrom[ref]} — edit `
            + `${spillFrom[ref]} to change these values` : '',
          errorWords || '',
          cell?.note ? `Note: ${cell.note}` : '',
          cell?.link || '',
        ].filter(Boolean).join(' · ');
        html += `<td class="sheet-cell${selected ? ' sheet-selected' : ''}${active ? ' sheet-active' : ''}${frozen ? ' sheet-frozen' : ''}${cond.fill || cond.font ? ' sheet-cond' : ''}${invalid[ref] ? ' sheet-invalid' : ''}${merge ? ' sheet-merged' : ''}"
          role="gridcell" aria-selected="${active}" data-row="${cellRow}" data-col="${cellCol}"
          ${merge ? `colspan="${merge.colspan}" rowspan="${merge.rowspan}" data-merge="${escapeHtml(merge.area)}"` : ''}
          ${styleParts.length ? `style="${styleParts.join(';')}"` : ''}
          ${cellTitle ? `title="${escapeHtml(cellTitle)}"` : ''}
          tabindex="${active ? '0' : '-1'}">
          <span class="sheet-cell-text${numeric && !merge ? ' sheet-num' : ''}${isError ? ' sheet-error' : ''}${spilled ? ' sheet-spill' : ''}">${cond.icon ? iconSvg(cond.icon) : ''}${hideValue ? '' : escapeHtml(text)}${cell?.note ? ' <span role="img" aria-label="has a note">•</span>' : ''}</span>
          ${active && !readOnly ? '<span class="sheet-fill-handle" title="Drag to fill" aria-hidden="true"></span>' : ''}
        </td>`;
      }
      html += '</tr>';
    }
    grid.innerHTML = `${html}</tbody>`;
    container.querySelector('.sheet-more').hidden = current.rows <= rowsShown;
    // P51B103-C: Undo sat enabled on a fresh sheet and clicking
    // it silently did nothing. It tells the truth now — disabled
    // with the reason until the first change, and again once the
    // last change is undone.
    const undoBtn = container.querySelector('.sheet-undo');
    if (undoBtn) {
      undoBtn.disabled = readOnly || !history.length;
      undoBtn.title = undoBtn.disabled
        ? 'Undo — available after you make a change' : 'Undo (Ctrl+Z)';
    }

    refLabel.textContent = makeRef(sel.row, sel.col);
    if (document.activeElement !== formulaInput) {
      formulaInput.value = cellAt(sel.row, sel.col).v || '';
    }
    formatSelect.value = cellAt(sel.row, sel.col).fmt || 'general';
    // Choice-list picker for the active cell, when its rule has one.
    const listSelect = container.querySelector('.sheet-valid-list');
    if (listSelect) {
      const rule = validationAt(current, sel.row, sel.col);
      if (rule?.kind === 'list' && !readOnly) {
        const options = listOptions(current, rule, wb);
        const currentValue = cellAt(sel.row, sel.col).v || '';
        listSelect.innerHTML = '<option value="">Choose…</option>'
          + options.map((option) => `<option value="${escapeHtml(option)}"${option === currentValue ? ' selected' : ''}>${escapeHtml(option)}</option>`).join('');
        listSelect.hidden = false;
      } else {
        listSelect.hidden = true;
        listSelect.innerHTML = '';
      }
    }

    // Status: honest summary of the selection and the layout.
    const nums = [];
    for (let row = r1; row <= r2; row += 1) {
      for (let col = c1; col <= c2; col += 1) {
        const v = values[makeRef(row, col)];
        if (typeof v === 'number') nums.push(v);
      }
    }
    const activeRule = validationAt(current, sel.row, sel.col);
    const layoutNotes = [];
    if (current.hidden_rows?.length || current.hidden_cols?.length) {
      layoutNotes.push(
        `Hidden: ${plural(current.hidden_rows?.length, 'row')}, `
        + `${plural(current.hidden_cols?.length, 'column')} — `
        + 'Show hidden rows/columns brings them back');
    }
    if (current.merges?.length) {
      layoutNotes.push(plural(current.merges.length, 'merged area'));
    }
    if (current.conditional?.length) {
      const shown = current.conditional.slice(0, 3)
        .map(conditionalDescription).join(', ');
      const more = current.conditional.length > 3
        ? `, and ${current.conditional.length - 3} more` : '';
      layoutNotes.push(
        `Highlight rules: ${shown}${more} — `
        + 'the Highlight rules button edits them');
    }
    if (current.validations?.length) {
      layoutNotes.push(
        `${plural(current.validations.length, 'checking rule')} — `
        + 'the Checking rules button edits them');
    }
    if (wb.names?.length) {
      layoutNotes.push(
        `${plural(wb.names.length, 'named range')} — `
        + 'the Named ranges button edits them');
    }
    const activeRef = makeRef(sel.row, sel.col);
    if (spillFrom[activeRef] && !current.cells[activeRef]?.v) {
      layoutNotes.push(
        `${activeRef} is spilled from ${spillFrom[activeRef]} `
        + `— edit ${spillFrom[activeRef]} to change it`);
    }
    if (values[activeRef] === '#SPILL!') {
      layoutNotes.push(
        `${activeRef} makes more values than fit here — clear `
        + 'the cells below or beside it so they can spill');
    }
    if (activeRule) {
      layoutNotes.push(
        `${makeRef(sel.row, sel.col)} must be `
        + validationDescription(activeRule));
    }
    if (Object.keys(invalid).length) {
      layoutNotes.push(
        `${plural(Object.keys(invalid).length, 'cell')} `
        + `${Object.keys(invalid).length === 1 ? 'does' : 'do'} not match `
        + 'their checking rule');
    }
    const summary = (nums.length
      ? `Sum ${formatValue(nums.reduce((a, b) => a + b, 0), 'number')} · Average ${
        formatValue(nums.reduce((a, b) => a + b, 0) / nums.length, 'number')} · ${nums.length} numbers`
      : '')
      + (filter ? `${nums.length ? ' · ' : ''}Saved filter (${
        filter.map((c) => `${colToLetters(c.col)} has “${c.text}”`).join(', ')
      }): ${filterHiddenRows} rows hidden` : '')
      + (current.print_areas?.length
        ? ` · Print area${current.print_areas.length > 1 ? 's' : ''} ${
          current.print_areas.join(', ')}` : '')
      + ((current.freeze_rows || current.freeze_cols)
        ? ` · Frozen: ${plural(current.freeze_rows, 'row')}, ${plural(current.freeze_cols, 'column')}` : '')
      + (layoutNotes.length
        ? `${nums.length || filter ? ' · ' : ''}${layoutNotes.join(' · ')}`
        : '');
    statusEl.textContent = flashStatus
      ? flashStatus + (summary ? ` · ${summary}` : '')
      : summary;

    renderRuleList();
    renderValidList();
    renderNameList();
    const chartsEl = container.querySelector('.sheet-charts');
    chartsEl.innerHTML = (current.charts || []).map((chart) => {
      let svg = ''; let seriesNote = '';
      try {
        const data = chartData(wb, sheetIdx, chart);
        svg = chartSvg(data);
        if (data.series.length > 1) {
          seriesNote = ` · comparing ${data.series.map((x) => x.name).join(', ')}`;
        }
      } catch { svg = ''; }
      return `<figure class="sheet-chart">${svg}
        <figcaption><span class="settings-hint">${escapeHtml(chart.kind)} chart · ${escapeHtml(chart.name ? `${chart.name} (${chart.range})` : chart.range)}${escapeHtml(seriesNote)}</span>
        ${readOnly ? '' : `<button type="button" class="btn-secondary btn-sm" data-chart-delete="${escapeHtml(chart.id)}">Remove chart</button>`}
        </figcaption></figure>`;
    }).join('');

    tabsEl.innerHTML = wb.sheets.map((s, i) => `
      <button type="button" role="tab" class="sheet-tab${i === sheetIdx ? ' active' : ''}"
        aria-selected="${i === sheetIdx}" data-sheet-tab="${i}"
        aria-label="${escapeHtml(s.name)}${s.hidden ? ' (hidden)' : ''}${readOnly ? '' : ' — press F2 or double-click to rename'}"
        title="${s.hidden ? 'Hidden in the file it came from; ' : ''}${readOnly ? 'Sheet' : 'Press F2 or double-click to rename'}">${escapeHtml(s.name)}${s.hidden ? ' (hidden)' : ''}</button>`).join('')
      + (wb.sheets.length > 1 && !readOnly
        ? '<button type="button" class="btn-secondary btn-sm" data-sheet-act="delete-sheet">Delete sheet</button>' : '');
  }

  function focusCell() {
    const exact = grid.querySelector(
      `td[data-row="${sel.row}"][data-col="${sel.col}"]`);
    if (exact) { exact.focus(); return; }
    const area = mergeAt(sheet(), sel.row, sel.col);
    if (area) {
      grid.querySelector(`td[data-merge="${area}"]`)?.focus();
    }
  }

  function move(row, col, extend = false) {
    if (keepFlashOnce) keepFlashOnce = false;
    else flashStatus = '';
    const current = sheet();
    const dRow = Math.sign(row - sel.row);
    const dCol = Math.sign(col - sel.col);
    let target = {
      row: Math.max(1, Math.min(current.rows, row)),
      col: Math.max(1, Math.min(current.cols, col)),
    };
    // Arrow keys step over hidden rows/columns and across merged
    // areas instead of landing where nothing can be seen or edited.
    for (let guard = 0; guard < 10000; guard += 1) {
      if ((current.hidden_rows || []).includes(target.row) && dRow) {
        target = { ...target, row: target.row + dRow };
        if (target.row < 1 || target.row > current.rows) {
          target = { ...target, row: sel.row };
          break;
        }
        continue;
      }
      if ((current.hidden_cols || []).includes(target.col) && dCol) {
        target = { ...target, col: target.col + dCol };
        if (target.col < 1 || target.col > current.cols) {
          target = { ...target, col: sel.col };
          break;
        }
        continue;
      }
      const area = mergeAt(current, target.row, target.col);
      if (area && !extend) {
        const b = rangeBounds(area);
        const inside = sel.row >= b.r1 && sel.row <= b.r2
          && sel.col >= b.c1 && sel.col <= b.c2;
        if (inside && (dRow || dCol)) {
          target = dCol
            ? { ...target, col: dCol > 0 ? b.c2 + 1 : b.c1 - 1 }
            : { ...target, row: dRow > 0 ? b.r2 + 1 : b.r1 - 1 };
          if (target.row < 1 || target.row > current.rows
            || target.col < 1 || target.col > current.cols) {
            target = { row: b.r1, col: b.c1 };
            break;
          }
          continue;
        }
        target = { row: b.r1, col: b.c1 };
      }
      break;
    }
    sel = target;
    if (!extend) anchor = { ...sel };
    if (sel.row > renderRows) renderRows = sel.row + 50;
    render();
    focusCell();
  }

  // -------------------------------------------------------------- editing
  function startEdit(row, col, initial = null) {
    if (readOnly) return;
    editing = { row, col };
    const area = mergeAt(sheet(), row, col);
    const td = grid.querySelector(
      `td[data-row="${row}"][data-col="${col}"]`)
      || (area
        ? grid.querySelector(`td[data-merge="${area}"]`) : null);
    if (!td) { editing = null; return; }
    const input = document.createElement('input');
    input.className = 'sheet-cell-editor';
    input.value = initial ?? (cellAt(row, col).v || '');
    input.setAttribute('aria-label', `Edit cell ${makeRef(row, col)}`);
    td.replaceChildren(input);
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
    formulaInput.value = input.value;
    // RX-B: phone Back cancels the cell edit like Escape —
    // the typed value is not committed and the formula bar
    // goes back to the cell's own words.
    armInlineEditorBack(input, {
      visible: () => editorVisible(input),
      close: () => {
        editing = null;
        formulaInput.value = cellAt(row, col).v || '';
        render(); focusCell();
      },
    });
    input.addEventListener('input', () => { formulaInput.value = input.value; });
    input.addEventListener('keydown', (event) => {
      event.stopPropagation();
      if (event.key === 'Enter') {
        if (finishEdit(input.value)) move(sel.row + 1, sel.col);
      } else if (event.key === 'Tab') {
        event.preventDefault();
        if (finishEdit(input.value)) {
          move(sel.row, sel.col + (event.shiftKey ? -1 : 1));
        }
      } else if (event.key === 'Escape') {
        editing = null;
        formulaInput.value = cellAt(row, col).v || '';
        render(); focusCell();
      }
    });
    input.addEventListener('blur', () => {
      disarmInlineEditorBack(input);
      if (editing) finishEdit(input.value);
    });
  }

  function finishEdit(raw) {
    if (!editing) return true;
    const { row, col } = editing;
    editing = null;
    if (raw !== (cellAt(row, col).v || '')) {
      return setCell(row, col, raw);
    }
    render();
    return true;
  }

  formulaInput.addEventListener('keydown', (event) => {
    if (readOnly) return;
    if (event.key === 'Enter') {
      if (setCell(sel.row, sel.col, formulaInput.value)) {
        move(sel.row + 1, sel.col);
      }
    } else if (event.key === 'Escape') {
      formulaInput.value = cellAt(sel.row, sel.col).v || '';
      focusCell();
    }
  });

  container.querySelector('.sheet-valid-list')
    ?.addEventListener('change', (event) => {
      if (readOnly || !event.target.value) return;
      if (setCell(sel.row, sel.col, event.target.value)) {
        focusCell();
      }
    });

  formatSelect.addEventListener('change', () => {
    if (readOnly) return;
    const { r1, r2, c1, c2 } = range();
    const next = JSON.parse(serializeWorkbook(wb));
    for (let row = r1; row <= r2; row += 1) {
      for (let col = c1; col <= c2; col += 1) {
        const ref = makeRef(row, col);
        const cell = next.sheets[sheetIdx].cells[ref] || { v: '' };
        if (formatSelect.value === 'general') delete cell.fmt;
        else cell.fmt = formatSelect.value;
        if (cell.v === '' && !cell.fmt) delete next.sheets[sheetIdx].cells[ref];
        else next.sheets[sheetIdx].cells[ref] = cell;
      }
    }
    commit(next);
    focusCell();
  });

  // ----------------------------------------------------------- grid input
  grid.addEventListener('click', (event) => {
    const td = event.target.closest('td.sheet-cell');
    if (td) {
      sel = { row: Number(td.dataset.row), col: Number(td.dataset.col) };
      if (!event.shiftKey) anchor = { ...sel };
      render();
      focusCell();
      return;
    }
    const colHead = event.target.closest('th.sheet-colhead');
    if (colHead) {
      const col = Number(colHead.dataset.col);
      anchor = { row: 1, col };
      sel = { row: sheet().rows, col };
      render();
      return;
    }
    const rowHead = event.target.closest('th.sheet-rowhead');
    if (rowHead) {
      const row = Number(rowHead.dataset.row);
      anchor = { row, col: 1 };
      sel = { row, col: sheet().cols };
      render();
    }
  });
  grid.addEventListener('dblclick', (event) => {
    const td = event.target.closest('td.sheet-cell');
    if (td) startEdit(Number(td.dataset.row), Number(td.dataset.col));
  });

  grid.addEventListener('keydown', (event) => {
    if (editing) return;
    // P51B103-C: keys act on the focused cell. Focus and the
    // selection can drift apart (a re-render, a Tab landing), and
    // then Tab-at-the-edge judged the wrong column.
    const focusedCell = event.target.closest?.('td.sheet-cell');
    if (focusedCell) {
      const row = Number(focusedCell.dataset.row);
      const col = Number(focusedCell.dataset.col);
      if (row !== sel.row || col !== sel.col) {
        sel = { row, col };
        anchor = { ...sel };
      }
    }
    const key = event.key;
    const mod = event.ctrlKey || event.metaKey;
    if (mod && key.toLowerCase() === 'f') {
      event.preventDefault();
      container.querySelector('.sheet-find')?.focus();
      return;
    }
    if (mod && key.toLowerCase() === 'z') { event.preventDefault(); undo(); return; }
    if (mod && key.toLowerCase() === 'd') { event.preventDefault(); fillDown(); return; }
    if (mod && key.toLowerCase() === 'r') { event.preventDefault(); fillRight(); return; }
    if (mod && key.toLowerCase() === 'c') { copySelection(); return; }
    if (mod && key.toLowerCase() === 'x') { copySelection(); clearSelection(); return; }
    // Paste arrives through the paste event below.
    if (key === 'ArrowDown') { event.preventDefault(); move(sel.row + 1, sel.col, event.shiftKey); }
    else if (key === 'ArrowUp') { event.preventDefault(); move(sel.row - 1, sel.col, event.shiftKey); }
    // RTL: columns mirror, so ArrowRight goes to the cell on the
    // right (the previous column). Tab stays logical-next.
    else if (key === 'ArrowRight' || key === 'ArrowLeft') {
      event.preventDefault();
      const rtl = getComputedStyle(grid).direction === 'rtl' ? -1 : 1;
      move(sel.row, sel.col + (key === 'ArrowRight' ? rtl : -rtl), event.shiftKey);
    }
    else if (key === 'Tab') {
      // P51B103-C: Tab moves across cells, but at the first/last
      // column it used to stay put forever — the keyboard could
      // never leave the grid. At the edge, Tab leaves naturally.
      if (event.shiftKey ? sel.col <= 1 : sel.col >= sheet().cols) return;
      event.preventDefault();
      move(sel.row, sel.col + (event.shiftKey ? -1 : 1));
    } else if (key === 'Escape') {
      // The other way out, from any cell: back to the formula bar
      // (Escape there returns to the cell).
      event.preventDefault();
      formulaInput.focus();
    } else if (key === 'Enter' || key === 'F2') {
      event.preventDefault();
      startEdit(sel.row, sel.col);
    } else if ((key === 'Delete' || key === 'Backspace') && !readOnly) {
      event.preventDefault();
      clearSelection();
    } else if (key === 'Home') { event.preventDefault(); move(sel.row, 1); }
    else if (key === 'End') { event.preventDefault(); move(sel.row, sheet().cols); }
    else if (key.length === 1 && !mod && !event.altKey && !readOnly) {
      event.preventDefault();
      startEdit(sel.row, sel.col, key);
    }
  });

  function clearSelection() {
    if (readOnly) return;
    const { r1, r2, c1, c2 } = range();
    const next = JSON.parse(serializeWorkbook(wb));
    for (let row = r1; row <= r2; row += 1) {
      for (let col = c1; col <= c2; col += 1) {
        delete next.sheets[sheetIdx].cells[makeRef(row, col)];
      }
    }
    commit(next);
    focusCell();
  }

  function selectionText() {
    const values = evaluateWorkbook(wb)[sheetIdx];
    const { r1, r2, c1, c2 } = range();
    const lines = [];
    for (let row = r1; row <= r2; row += 1) {
      const cells = [];
      for (let col = c1; col <= c2; col += 1) {
        cells.push(valueToText(values[makeRef(row, col)]));
      }
      lines.push(cells.join('\t'));
    }
    return lines.join('\n');
  }

  function copySelection() {
    const { r1, r2, c1, c2 } = range();
    const cells = [];
    for (let row = r1; row <= r2; row += 1) {
      const line = [];
      for (let col = c1; col <= c2; col += 1) line.push({ ...cellAt(row, col) });
      cells.push(line);
    }
    internalClip = { text: selectionText(), cells, fromRow: r1, fromCol: c1 };
    // Internal paste always works; say so when the system clipboard
    // is unavailable (plain-HTTP LAN) or refuses, instead of leaving
    // the user to paste stale text into another app.
    copyTextToClipboard(internalClip.text).catch(() => {
      statusEl.textContent = 'Copied inside Sangam — the system clipboard refused, but paste inside Sangam still works.';
    });
  }

  grid.addEventListener('paste', (event) => {
    if (readOnly || editing) return;
    const text = event.clipboardData?.getData('text') || '';
    if (!text) return;
    event.preventDefault();
    pasteText(text);
  });

  function checkChanged(next, r1, r2, c1, c2) {
    const target = next.sheets[sheetIdx];
    for (let row = r1; row <= r2; row += 1) {
      for (let col = c1; col <= c2; col += 1) {
        const raw = target.cells[makeRef(row, col)]?.v || '';
        const problem = validationCheck(
          target, makeRef(row, col), raw, next);
        if (problem) return problem;
      }
    }
    return null;
  }

  function pasteText(text) {
    const next = JSON.parse(serializeWorkbook(wb));
    const target = next.sheets[sheetIdx];
    if (internalClip && text === internalClip.text) {
      // Copied inside Sangam: formulas adjust like a fill.
      internalClip.cells.forEach((line, dr) => line.forEach((cell, dc) => {
        const row = sel.row + dr;
        const col = sel.col + dc;
        const raw = rewriteFormula(cell.v || '', (ref) => {
          const m = /^(\$?)([A-Za-z]{1,3})(\$?)(\d+)$/.exec(ref);
          const newCol = m[1] ? lettersToCol(m[2]) : lettersToCol(m[2]) + (sel.col - internalClip.fromCol);
          const newRow = m[3] ? Number(m[4]) : Number(m[4]) + (sel.row - internalClip.fromRow);
          return newRow < 1 || newCol < 1 ? '#REF!' : `${m[1]}${colToLetters(newCol)}${m[3]}${newRow}`;
        });
        const entry = { v: raw };
        if (cell.fmt) entry.fmt = cell.fmt;
        if (cell.link) entry.link = cell.link;
        if (cell.note) entry.note = cell.note;
        if (raw === '' && !entry.fmt && !entry.link && !entry.note) delete target.cells[makeRef(row, col)];
        else target.cells[makeRef(row, col)] = entry;
        target.rows = Math.max(target.rows, row);
        target.cols = Math.max(target.cols, col);
      }));
    } else {
      const rows = text.includes('\t') || text.includes('\n')
        ? text.replace(/\r\n/g, '\n').replace(/\n$/, '').split('\n').map((l) => l.split('\t'))
        : parseCsv(text);
      rows.forEach((line, dr) => line.forEach((value, dc) => {
        const row = sel.row + dr;
        const col = sel.col + dc;
        if (value === '') delete target.cells[makeRef(row, col)];
        else target.cells[makeRef(row, col)] = { v: value };
        target.rows = Math.max(target.rows, row);
        target.cols = Math.max(target.cols, col);
      }));
    }
    const problem = checkChanged(next, sel.row,
      next.sheets[sheetIdx].rows, sel.col,
      next.sheets[sheetIdx].cols);
    if (problem) {
      flashStatus = `Nothing was pasted — ${problem}`;
      render();
      focusCell();
      return;
    }
    commit(next);
    focusCell();
  }

  // -------------------------------------------------------- fill + resize
  function fillDown() {
    if (readOnly) return;
    const { r1, r2, c1, c2 } = range();
    let next = wb;
    for (let col = c1; col <= c2; col += 1) {
      next = fillRange(next, sheetIdx, makeRef(r1, col),
        `${makeRef(r1, col)}:${makeRef(Math.max(r2, r1 + 1), col)}`);
    }
    const problem = checkChanged(next, r1, Math.max(r2, r1 + 1), c1, c2);
    if (problem) {
      flashStatus = `Nothing was filled — ${problem}`;
      render();
      focusCell();
      return;
    }
    commit(next);
    focusCell();
  }

  function fillRight() {
    if (readOnly) return;
    const { r1, r2, c1, c2 } = range();
    let next = wb;
    for (let row = r1; row <= r2; row += 1) {
      next = fillRange(next, sheetIdx, makeRef(row, c1),
        `${makeRef(row, c1)}:${makeRef(row, Math.max(c2, c1 + 1))}`);
    }
    const problem = checkChanged(next, r1, r2, c1, Math.max(c2, c1 + 1));
    if (problem) {
      flashStatus = `Nothing was filled — ${problem}`;
      render();
      focusCell();
      return;
    }
    commit(next);
    focusCell();
  }

  grid.addEventListener('pointerdown', (event) => {
    const handle = event.target.closest('.sheet-fill-handle');
    const resize = event.target.closest('.sheet-col-resize');
    if (resize && !readOnly) {
      event.preventDefault();
      const col = Number(resize.dataset.resize);
      const startX = event.clientX;
      const startWidth = sheet().col_widths[colToLetters(col)] || 120;
      const onMove = (e) => {
        const width = Math.max(48, Math.min(480, startWidth + e.clientX - startX));
        const th = grid.querySelector(`th[data-col="${col}"]`);
        if (th) { th.style.width = `${width}px`; th.style.minWidth = `${width}px`; }
        resize.dataset.width = String(width);
      };
      const onUp = () => {
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', onUp);
        const next = JSON.parse(serializeWorkbook(wb));
        next.sheets[sheetIdx].col_widths[colToLetters(col)] =
          Math.round(Number(resize.dataset.width || startWidth));
        commit(next);
      };
      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
      return;
    }
    if (!handle || readOnly) return;
    event.preventDefault();
    const source = { ...sel };
    const onMove = (e) => {
      const td = document.elementFromPoint(e.clientX, e.clientY)?.closest?.('td.sheet-cell');
      if (!td) return;
      anchor = { ...source };
      sel = { row: Number(td.dataset.row), col: Number(td.dataset.col) };
      render();
    };
    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      const { r1, r2, c1, c2 } = range();
      if (r1 === r2 && c1 === c2) { render(); return; }
      // Fill from the source cell across the dragged range.
      const fromRow = Math.min(source.row, r1) === source.row ? source.row : r2;
      const fromCol = Math.min(source.col, c1) === source.col ? source.col : c2;
      commit(fillRange(wb, sheetIdx, makeRef(fromRow, fromCol),
        `${makeRef(r1, c1)}:${makeRef(r2, c2)}`));
      focusCell();
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  });

  function undo() {
    if (readOnly || !history.length) return;
    stopEditingRule();
    stopEditingValid();
    stopEditingName();
    wb = parseWorkbook(history.pop());
    sheetIdx = Math.min(sheetIdx, wb.sheets.length - 1);
    onChange(serializeWorkbook(wb));
    render();
    focusCell();
  }

  // ------------------------------------------------- charts/sort/print
  function addChart() {
    const { r1, r2, c1, c2 } = range();
    if (r2 - r1 < 1) {
      statusEl.textContent = 'Select the labels and numbers first (at least two rows), then add the chart.';
      return;
    }
    const kind = container.querySelector('.sheet-chart-kind').value;
    const next = JSON.parse(serializeWorkbook(wb));
    const charts = next.sheets[sheetIdx].charts || [];
    if (charts.length >= 12) {
      statusEl.textContent = 'This sheet already has 12 charts — remove one first.';
      return;
    }
    const compareAll = container.querySelector('.sheet-chart-multi')?.checked;
    const chart = { id: `chart${Date.now().toString(36)}`, kind, title: '',
      range: `${makeRef(r1, c1)}:${makeRef(r2, c2)}` };
    const onlyText = container.querySelector('.sheet-chart-cols')?.value.trim();
    if (onlyText && kind !== 'pie') {
      // "B, D" — compare exactly those columns of the selection.
      const picked = onlyText.split(/[\s,]+/).filter(Boolean)
        .map((letters) => (/^[A-Za-z]{1,3}$/.test(letters)
          ? lettersToCol(letters) : NaN));
      if (picked.some((col) => !(col > c1 && col <= c2))) {
        statusEl.textContent = `Only columns must name columns inside `
          + `the selection, after the labels — like ${colToLetters(c1 + 1)}, `
          + `${colToLetters(Math.min(c2, c1 + 2))}.`;
        return;
      }
      chart.cols = [...new Set(picked)];
      if (chart.cols.length > 1) chart.multi = true;
    } else if (compareAll && kind !== 'pie' && c2 - c1 >= 2) {
      chart.multi = true;
    }
    charts.push(chart);
    next.sheets[sheetIdx].charts = charts;
    commit(next);
  }

  function printSheet() {
    const current = sheet();
    // RAU-D: printing an empty sheet opened a blank page in
    // silence; exports refuse empty plainly.
    const hasWords = Object.values(current.cells || {}).some(
      (cell) => String(cell?.v ?? '').trim() || cell?.note || cell?.link);
    if (!hasWords && !(current.charts || []).length) {
      statusEl.textContent = 'There is nothing to print yet — '
        + 'write something in the sheet first. No print window was opened.';
      return;
    }
    const values = evaluateWorkbook(wb)[sheetIdx];
    const refs = Object.keys(current.cells);
    const usedRow = refs.length
      ? Math.max(...refs.map((r) => Number(r.replace(/^[A-Z]+/, '')))) : 1;
    const usedCol = refs.length
      ? Math.max(...refs.map((r) => lettersToCol(r.replace(/[0-9]+$/, '')))) : 1;
    // Every saved print area prints as its own table (P13); with no
    // area, the whole used sheet prints, as before.
    const areas = (current.print_areas?.length ? current.print_areas
      : [`A1:${makeRef(usedRow, usedCol)}`]).map((area) => {
      const [a, b] = area.split(':');
      return {
        r1: Number(a.replace(/^[A-Z]+/, '')),
        c1: lettersToCol(a.replace(/[0-9]+$/, '')),
        r2: Number((b || a).replace(/^[A-Z]+/, '')),
        c2: lettersToCol((b || a).replace(/[0-9]+$/, '')),
      };
    });
    const cells = areas.reduce(
      (n, a) => n + (a.r2 - a.r1 + 1) * (a.c2 - a.c1 + 1), 0);
    if (cells > 250000) {
      // One far-corner cell must not build a million-cell print page
      // (same cap as the backend rectangle exports).
      statusEl.textContent = 'This sheet spans too wide an area to '
        + 'print in one page — export as Excel instead.';
      return;
    }
    // Print follows the grid (P24-OFFICE): hidden rows/columns and
    // filter-hidden rows stay out, merged cells span, highlight
    // rules colour their cells.
    const condStyles = conditionalStyles(current, values, wb);
    const tables = areas.map(({ r1, c1, r2, c2 }) => {
      const rows = [];
      for (let row = r1; row <= r2; row += 1) {
        if ((current.hidden_rows || []).includes(row)) continue;
        if (row > r1 && rowHiddenByFilter(current, values, row)) {
          continue;
        }
        rows.push(row);
      }
      const cols = [];
      for (let col = c1; col <= c2; col += 1) {
        if (!(current.hidden_cols || []).includes(col)) cols.push(col);
      }
      const cellHtml = (row, col, tag) => {
        const area = mergeAt(current, row, col);
        let span = '';
        let cellRow = row;
        let cellCol = col;
        if (area) {
          const b = rangeBounds(area);
          const spanRows = rows.filter(
            (r) => r >= b.r1 && r <= b.r2);
          const spanCols = cols.filter(
            (c) => c >= b.c1 && c <= b.c2);
          if (row !== spanRows[0] || col !== spanCols[0]) return '';
          span = ` colspan="${spanCols.length}"`
            + ` rowspan="${spanRows.length}"`;
          cellRow = b.r1;
          cellCol = b.c1;
        }
        const ref = makeRef(cellRow, cellCol);
        const numeric = typeof values[ref] === 'number' && !area;
        const cond = condStyles[ref] || {};
        const style = [
          cond.fill ? `background:${cond.fill}` : '',
          cond.bar ? `background:${barBackground(cond.bar)}` : '',
          cond.font ? `color:${cond.font}` : '',
          cond.bold ? 'font-weight:700' : '',
          cond.italic ? 'font-style:italic' : '',
        ].filter(Boolean).join(';');
        const hideValue = cond.bar?.show_value === false
          || cond.icon?.show_value === false;
        return `<${tag}${numeric ? ' class="num"' : ''}${span}`
          + `${style ? ` style="${style}"` : ''}>`
          + `${cond.icon ? iconSvg(cond.icon) : ''}${escapeHtml(
            hideValue ? '' : formatValue(values[ref],
              current.cells[ref]?.fmt || 'general'))}</${tag}>`;
      };
      let table = '<table><thead><tr>';
      if (rows.length) {
        for (const col of cols) table += cellHtml(rows[0], col, 'th');
      }
      table += '</tr></thead><tbody>';
      for (const row of rows.slice(1)) {
        table += '<tr>';
        for (const col of cols) table += cellHtml(row, col, 'td');
        table += '</tr>';
      }
      return `${table}</tbody></table>`;
    }).join('');
    const charts = (current.charts || []).map((chart) => {
      try { return chartSvg(chartData(wb, sheetIdx, chart)); }
      catch { return ''; }
    }).join('');
    // RAU-D: print covers only this sheet and drops cell
    // notes/links — that was silent, so the page passed as
    // the whole workbook. Name what is left out, in print.
    const otherSheets = wb.sheets.filter((s) => s !== current)
      .map((s) => s.name);
    const notedCells = Object.values(current.cells || {})
      .filter((cell) => cell?.note || cell?.link).length;
    // RAV-D: hidden/filter-hidden rows and columns and
    // cells outside the saved print areas also stay out —
    // that was silent beside the notes above.
    const hiddenRows = (current.hidden_rows || []).length
      + Object.keys(current.cells || {}).filter((ref) => {
        const row = Number(ref.replace(/^[A-Z]+/, ''));
        return row > 1 && rowHiddenByFilter(current, values, row)
          && !(current.hidden_rows || []).includes(row);
      }).length;
    const hiddenCols = (current.hidden_cols || []).length;
    const outsideArea = current.print_areas?.length
      ? Object.entries(current.cells || {}).filter(([ref, cell]) => {
        if (!String(cell?.v ?? '').trim() && !cell?.note
            && !cell?.link) return false;
        const row = Number(ref.replace(/^[A-Z]+/, ''));
        const col = lettersToCol(ref.replace(/[0-9]+$/, ''));
        return !areas.some((a) => row >= a.r1 && row <= a.r2
          && col >= a.c1 && col <= a.c2);
      }).length : 0;
    const leftOut = [
      hiddenRows
        ? `${hiddenRows} hidden row${hiddenRows === 1 ? '' : 's'}`
        : '',
      hiddenCols
        ? `${hiddenCols} hidden column${hiddenCols === 1 ? '' : 's'}`
        : '',
      outsideArea
        ? `${outsideArea} filled cell${outsideArea === 1 ? '' : 's'} `
          + 'outside the print area'
        : '',
      otherSheets.length
        ? `the other sheet${otherSheets.length === 1 ? '' : 's'} `
          + `(${otherSheets.join(', ')})` : '',
      notedCells
        ? `cell notes and links on ${notedCells} `
          + `cell${notedCells === 1 ? '' : 's'}` : '',
    ].filter(Boolean);
    const printNote = leftOut.length
      ? `<p>Not in this print: ${escapeHtml(leftOut.join('; '))}. `
        + 'Export as Excel or PDF for the whole workbook.</p>'
      : '';
    const win = window.open('', '_blank');
    if (!win) {
      statusEl.textContent = 'The print window was blocked — allow pop-ups for Sangam, or Export as PDF.';
      return;
    }
    win.document.write(`<!DOCTYPE html><html><head><meta charset="utf-8">
      <title>${escapeHtml(current.name)}</title><style>
      body{font-family:system-ui,sans-serif;color:#262019;margin:24px}
      h1{font-size:18px} table{border-collapse:collapse;width:100%;page-break-after:always}
      table:last-of-type{page-break-after:auto}
      th,td{border:1px solid #CBBFA5;padding:5px 8px;text-align:left;font-size:13px}
      th{background:#F3EDE0} td.num{text-align:right}
      thead{display:table-header-group} figure{margin:18px 0}
      @page{margin:14mm} @media print{body{margin:0}}
      </style></head><body><h1>${escapeHtml(current.name)}</h1>${tables}${charts}${printNote}
      </body></html>`);
    // FIX6-SEC: no inline script in the print document (it
    // inherits this page's CSP); the opener arms print itself.
    win.onload = () => win.print();
    win.document.close();
  }


  function layoutAction(act) {
    const { r1, r2, c1, c2 } = range();
    const next = JSON.parse(serializeWorkbook(wb));
    const target = next.sheets[sheetIdx];
    const refuse = (message) => {
      flashStatus = message;
      render();
      focusCell();
    };
    if (act === 'merge') {
      if (r1 === r2 && c1 === c2) {
        refuse('Select two or more cells first, then Merge cells.');
        return;
      }
      const area = `${makeRef(r1, c1)}:${makeRef(r2, c2)}`;
      const overlap = (target.merges || []).find((existing) => {
        const b = rangeBounds(existing);
        return b.r1 <= r2 && r1 <= b.r2 && b.c1 <= c2 && c1 <= b.c2;
      });
      if (overlap) {
        refuse(`Cells ${overlap} are already merged — unmerge `
          + 'them first.');
        return;
      }
      // Only the top-left value can show in a merge; never discard
      // the others silently.
      for (let row = r1; row <= r2; row += 1) {
        for (let col = c1; col <= c2; col += 1) {
          if (row === r1 && col === c1) continue;
          if (target.cells[makeRef(row, col)]?.v) {
            refuse(`${makeRef(row, col)} has a value that would `
              + 'be hidden inside the merge — clear it first, or '
              + 'move it to the top-left cell.');
            return;
          }
        }
      }
      target.merges = [...(target.merges || []), area];
      sel = { row: r1, col: c1 };
      anchor = { ...sel };
      commit(next);
    } else if (act === 'unmerge') {
      const kept = (target.merges || []).filter((existing) => {
        const b = rangeBounds(existing);
        return !(b.r1 <= r2 && r1 <= b.r2 && b.c1 <= c2 && c1 <= b.c2);
      });
      if (kept.length === (target.merges || []).length) {
        refuse('No merged cells in the selection to unmerge.');
        return;
      }
      target.merges = kept;
      commit(next);
    } else if (act === 'hide-row' || act === 'hide-col') {
      const key = act === 'hide-row' ? 'hidden_rows' : 'hidden_cols';
      const total = act === 'hide-row' ? target.rows : target.cols;
      const picked = [];
      for (let n = act === 'hide-row' ? r1 : c1;
        n <= (act === 'hide-row' ? r2 : c2); n += 1) picked.push(n);
      const hidden = new Set([...(target[key] || []), ...picked]);
      if (hidden.size >= total) {
        refuse('That would hide every '
          + `${act === 'hide-row' ? 'row' : 'column'} — keep at `
          + 'least one visible.');
        return;
      }
      target[key] = [...hidden].sort((a, b) => a - b);
      commit(next);
    } else if (act === 'remove-conditional'
      || act === 'remove-validations') {
      const key = act === 'remove-conditional'
        ? 'conditional' : 'validations';
      const label = act === 'remove-conditional'
        ? 'highlight' : 'checking';
      if (!target[key]?.length) {
        refuse(`No ${label} rules on this sheet.`);
        return;
      }
      const count = target[key].length;
      delete target[key];
      commit(next);
      flashStatus = `${plural(count, `${label} rule`)} removed — `
        + 'Undo brings them back.';
      render();
    } else if (act === 'show-hidden') {
      const count = (target.hidden_rows?.length || 0)
        + (target.hidden_cols?.length || 0);
      if (!count) {
        refuse('No hidden rows or columns on this sheet.');
        return;
      }
      delete target.hidden_rows;
      delete target.hidden_cols;
      commit(next);
      flashStatus = 'Hidden rows and columns are shown again.';
      render();
    }
    focusCell();
  }

  // -------------------------------------------------------------- toolbar
  container.addEventListener('click', (event) => {
    const ruleEdit = event.target.closest('[data-rule-edit]');
    if (ruleEdit && !readOnly) {
      editRule(Number(ruleEdit.dataset.ruleEdit));
      return;
    }
    const ruleDelete = event.target.closest('[data-rule-delete]');
    if (ruleDelete && !readOnly) {
      const index = Number(ruleDelete.dataset.ruleDelete);
      const gone = (sheet().conditional || [])[index];
      try {
        commit(deleteConditionalRule(wb, sheetIdx, index));
      } catch (err) {
        ruleEl('message').textContent = err.message;
        return;
      }
      if (editingRule === index) stopEditingRule();
      else if (editingRule !== null && editingRule > index) {
        editingRule -= 1;
      }
      flashStatus = `Highlight rule deleted: `
        + `${gone ? conditionalDescription(gone) : ''} `
        + '— Undo brings it back.';
      render();
      return;
    }
    const validEdit = event.target.closest('[data-valid-edit]');
    if (validEdit && !readOnly) {
      editValid(Number(validEdit.dataset.validEdit));
      return;
    }
    const validDelete = event.target.closest(
      '[data-valid-delete]');
    if (validDelete && !readOnly) {
      const index = Number(validDelete.dataset.validDelete);
      const gone = (sheet().validations || [])[index];
      try {
        commit(deleteValidationRule(wb, sheetIdx, index));
      } catch (err) {
        validEl('message').textContent = err.message;
        return;
      }
      if (editingValid === index) stopEditingValid();
      else if (editingValid !== null && editingValid > index) {
        editingValid -= 1;
      }
      flashStatus = `Checking rule deleted: `
        + `${gone ? `${gone.range} must be `
          + validationDescription(gone) : ''} `
        + '— Undo brings it back.';
      render();
      return;
    }
    const nameEdit = event.target.closest('[data-name-edit]');
    if (nameEdit && !readOnly) {
      editName(Number(nameEdit.dataset.nameEdit));
      return;
    }
    const nameChart = event.target.closest('[data-name-chart]');
    if (nameChart && !readOnly) {
      chartFromName(Number(nameChart.dataset.nameChart));
      return;
    }
    const nameDelete = event.target.closest('[data-name-delete]');
    if (nameDelete && !readOnly) {
      const index = Number(nameDelete.dataset.nameDelete);
      const gone = (wb.names || [])[index];
      try {
        commit(deleteDefinedName(wb, index));
      } catch (err) {
        nameEl('message').textContent = err.message;
        return;
      }
      if (editingName === index) stopEditingName();
      else if (editingName !== null && editingName > index) {
        editingName -= 1;
      }
      flashStatus = `Named range deleted: `
        + `${gone ? definedNameDescription(gone) : ''} `
        + '— formulas, lists and charts using it keep their '
        + 'last cells where they can. Undo brings it back.';
      render();
      return;
    }
    const chartDelete = event.target.closest('[data-chart-delete]');
    if (chartDelete && !readOnly) {
      const next = JSON.parse(serializeWorkbook(wb));
      next.sheets[sheetIdx].charts = (next.sheets[sheetIdx].charts || [])
        .filter((c) => c.id !== chartDelete.dataset.chartDelete);
      commit(next);
      return;
    }
    const tab = event.target.closest('[data-sheet-tab]');
    if (tab) {
      stopEditingRule();
      stopEditingValid();
      stopEditingName();
      sheetIdx = Number(tab.dataset.sheetTab);
      wb.active = sheetIdx;
      sel = { row: 1, col: 1 };
      anchor = { ...sel };
      render();
      return;
    }
    const btn = event.target.closest('[data-sheet-act]');
    if (!btn || readOnly) return;
    const act = btn.dataset.sheetAct;
    if (act === 'insert-row') commit(insertRow(wb, sheetIdx, sel.row));
    else if (act === 'delete-row') commit(deleteRow(wb, sheetIdx, sel.row));
    else if (act === 'insert-col') commit(insertCol(wb, sheetIdx, sel.col));
    else if (act === 'delete-col') commit(deleteCol(wb, sheetIdx, sel.col));
    else if (act === 'add-chart') { addChart(); return; }
    else if (act === 'freeze') {
      const next = JSON.parse(serializeWorkbook(wb));
      next.sheets[sheetIdx].freeze_rows = sel.row - 1;
      next.sheets[sheetIdx].freeze_cols = sel.col - 1;
      commit(next);
    } else if (act === 'unfreeze') {
      const next = JSON.parse(serializeWorkbook(wb));
      next.sheets[sheetIdx].freeze_rows = 0;
      next.sheets[sheetIdx].freeze_cols = 0;
      commit(next);
    } else if (act === 'sort-asc' || act === 'sort-desc') {
      const { r1, r2, c1, c2 } = range();
      const hasHeader = container.querySelector('.sheet-sort-header').checked;
      try {
        commit(sortRange(wb, sheetIdx,
          `${makeRef(r1, c1)}:${makeRef(r2, c2)}`, sel.col,
          { descending: act === 'sort-desc', hasHeader }));
      } catch (err) { statusEl.textContent = err.message; return; }
    } else if (act === 'filter-apply') {
      // Add/replace this column's condition; other columns' filters
      // stay, and a row must match every one (P13). Empty text
      // removes this column's condition.
      const text = container.querySelector('.sheet-filter').value.trim();
      const next = JSON.parse(serializeWorkbook(wb));
      const kept = (next.sheets[sheetIdx].filter || [])
        .filter((c) => c.col !== sel.col);
      if (text) kept.push({ col: sel.col, text });
      next.sheets[sheetIdx].filter = kept.length ? kept : null;
      commit(next);
      return;
    } else if (act === 'filter-clear') {
      const next = JSON.parse(serializeWorkbook(wb));
      next.sheets[sheetIdx].filter = null;
      commit(next);
      return;
    } else if (act === 'print-area' || act === 'print-area-add') {
      const { r1, r2, c1, c2 } = range();
      const area = `${makeRef(r1, c1)}:${makeRef(r2, c2)}`;
      const next = JSON.parse(serializeWorkbook(wb));
      const areas = act === 'print-area-add'
        ? [...(next.sheets[sheetIdx].print_areas || []), area] : [area];
      next.sheets[sheetIdx].print_areas = [...new Set(areas)].slice(0, 8);
      commit(next);
      return;
    } else if (act === 'print-area-clear') {
      const next = JSON.parse(serializeWorkbook(wb));
      next.sheets[sheetIdx].print_areas = [];
      commit(next);
      return;
    } else if (act === 'replace-all') {
      const find = container.querySelector('.sheet-find').value;
      const replacement = container.querySelector('.sheet-replace').value;
      if (!find.trim()) {
        statusEl.textContent = 'Type the text to find first.';
        return;
      }
      const [next, changed] = replaceInSheet(wb, sheetIdx, find, replacement);
      if (changed) commit(next);
      statusEl.textContent = changed
        ? `Replaced in ${changed} cell${changed === 1 ? '' : 's'}. `
          + 'Formulas were not changed.'
        : `No typed cell contains “${find}” — formulas are not searched.`;
      return;
    } else if (act === 'merge' || act === 'unmerge'
      || act === 'hide-row' || act === 'hide-col'
      || act === 'show-hidden' || act === 'remove-conditional'
      || act === 'remove-validations') {
      layoutAction(act);
      return;
    } else if (act === 'highlight-rules') {
      rulesPanel.hidden = !rulesPanel.hidden;
      btn.setAttribute('aria-expanded',
        String(!rulesPanel.hidden));
      if (!rulesPanel.hidden) {
        if (editingRule === null) {
          ruleEl('range').value = selectionRangeText();
        }
        syncRuleForm(ruleEl('operator').value);
        render();
        ruleEl('kind').focus();
      }
      return;
    } else if (act === 'rule-use-selection') {
      ruleEl('range').value = selectionRangeText();
      ruleEl('message').textContent = '';
      return;
    } else if (act === 'rule-save') { saveRule(); return; }
    else if (act === 'checking-rules') {
      checkingPanel.hidden = !checkingPanel.hidden;
      btn.setAttribute('aria-expanded',
        String(!checkingPanel.hidden));
      if (!checkingPanel.hidden) {
        if (editingValid === null) {
          validEl('range').value = selectionRangeText();
        }
        syncValidForm(validEl('operator').value);
        render();
        validEl('kind').focus();
      }
      return;
    } else if (act === 'valid-use-selection') {
      validEl('range').value = selectionRangeText();
      validEl('message').textContent = '';
      return;
    } else if (act === 'valid-save') { saveValid(); return; }
    else if (act === 'named-ranges') {
      namesPanel.hidden = !namesPanel.hidden;
      btn.setAttribute('aria-expanded',
        String(!namesPanel.hidden));
      if (!namesPanel.hidden) {
        syncNameScope();
        render();
        nameEl('name').focus();
      }
      return;
    } else if (act === 'name-use-selection') {
      const { r1, r2, c1, c2 } = range();
      const sheetName = sheet().name;
      const quoted = /^[A-Za-z][A-Za-z0-9_]*$/.test(sheetName)
        ? sheetName : `'${sheetName.replace(/'/g, "''")}'`;
      nameEl('ref').value = `${quoted}!$${colToLetters(c1)}$${r1}`
        + (r1 === r2 && c1 === c2 ? ''
          : `:$${colToLetters(c2)}$${r2}`);
      nameEl('message').textContent = '';
      nameEl('name').focus();
      return;
    } else if (act === 'name-save') { saveName(); return; }
    else if (act === 'name-cancel') {
      stopEditingName('Edit cancelled — the name is unchanged.');
      return;
    }
    else if (act === 'valid-cancel') {
      stopEditingValid('Edit cancelled — the rule is unchanged.');
      return;
    }
    else if (act === 'rule-cancel') {
      stopEditingRule('Edit cancelled — the rule is unchanged.');
      return;
    } else if (act === 'print') { printSheet(); return; }
    else if (act === 'fill-down') { fillDown(); return; }
    else if (act === 'fill-right') { fillRight(); return; }
    else if (act === 'undo') { undo(); return; }
    else if (act === 'more-rows') { renderRows += RENDER_ROW_CAP; render(); return; }
    else if (act === 'add-sheet') {
      const next = JSON.parse(serializeWorkbook(wb));
      next.sheets.push({
        name: `Sheet${next.sheets.length + 1}`, cells: {}, col_widths: {},
        rows: 50, cols: 12,
      });
      sheetIdx = next.sheets.length - 1;
      sel = { row: 1, col: 1 };
      anchor = { ...sel };
      commit(next);
      return;
    } else if (act === 'delete-sheet') {
      if (wb.sheets.length <= 1) return;
      const next = JSON.parse(serializeWorkbook(wb));
      next.sheets.splice(sheetIdx, 1);
      sheetIdx = Math.max(0, sheetIdx - 1);
      commit(next);
      return;
    } else return;
    focusCell();
  });

  ruleEl('kind').addEventListener('change', () => syncRuleForm());
  for (const end of ['low', 'mid', 'high', 'bar-min', 'bar-max']) {
    ruleEl(`${end}-type`).addEventListener(
      'change', syncBoundInputs);
  }
  ruleEl('use-mid').addEventListener('change', syncBoundInputs);
  ruleEl('operator').addEventListener('change',
    () => syncRuleForm(ruleEl('operator').value));
  syncRuleForm();
  validEl('kind').addEventListener('change',
    () => syncValidForm());
  validEl('operator').addEventListener('change',
    () => syncValidForm(validEl('operator').value));
  syncValidForm();

  // FIX40-C: rename was double-click only (title-only hint) — no
  // keyboard or touch path, and focus fell to <body> after saving.
  // F2 on the focused tab renames; focus returns to the tab.
  const renameSheetTab = (tab) => {
    if (!tab || readOnly) return;
    const idx = Number(tab.dataset.sheetTab);
    const input = document.createElement('input');
    input.className = 'sheet-tab-rename';
    input.value = wb.sheets[idx].name;
    input.setAttribute('aria-label', 'Sheet name');
    tab.replaceChildren(input);
    input.focus();
    input.select();
    let finished = false;
    const done = (save, refocus = false) => {
      if (finished) return;
      finished = true;
      if (save && input.value.trim()) {
        const next = JSON.parse(serializeWorkbook(wb));
        next.sheets[idx].name = input.value.trim().slice(0, 31);
        commit(next);
      } else render();
      if (refocus) tabsEl.querySelector(`[data-sheet-tab="${idx}"]`)?.focus();
    };
    input.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Enter') done(true, true);
      if (e.key === 'Escape') done(false, true);
    });
    input.addEventListener('blur', () => done(true));
  };
  tabsEl.addEventListener('dblclick', (event) => {
    renameSheetTab(event.target.closest('[data-sheet-tab]'));
  });
  tabsEl.addEventListener('keydown', (event) => {
    if (event.key !== 'F2') return;
    const tab = event.target.closest('[data-sheet-tab]');
    if (!tab) return;
    event.preventDefault();
    renameSheetTab(tab);
  });

  container.querySelector('.sheet-import').addEventListener('change', async (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file || readOnly) return;
    // RAT-D: an empty file committed over the sheet in silence;
    // the hosted import refuses it plainly.
    if (file.size === 0) {
      statusEl.textContent = 'That file is empty, so nothing was imported. Your sheet is unchanged.';
      return;
    }
    if (onImport) { await onImport(file); return; }
    // No host handler: CSV can still come in locally.
    if (/\.csv$|\.tsv$|\.txt$/i.test(file.name)) {
      commit(parseWorkbook(await file.text()));
    }
  });

  render();
  return {
    getContent: () => serializeWorkbook(wb),
    focus: focusCell,
    scrollEl,
  };
}
