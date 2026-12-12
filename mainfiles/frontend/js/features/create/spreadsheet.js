/**
 * Spreadsheet grid (P10-SHEET) — a real editable grid, no AI needed.
 *
 * Keyboard navigation, in-cell + formula-bar editing, copy/paste,
 * fill handle + fill down/right, insert/delete rows and columns
 * (formulas follow), column widths, number/currency/percent/date
 * formats, multiple sheets, undo, CSV/Excel import. The model and
 * formula engine live in spreadsheet_core.js (mirrors the backend).
 * Every change serializes the workbook and hands it to onChange, so
 * the existing artifact save/version/draft flow owns persistence.
 */
import { escapeHtml } from '../../shared/utils.js';
import {
  colToLetters, deleteCol, deleteRow, evaluateWorkbook, fillRange,
  formatValue, insertCol, insertRow, lettersToCol, makeRef,
  normalizeWorkbook, parseCsv, parseWorkbook, rewriteFormula,
  serializeWorkbook, valueToText,
} from './spreadsheet_core.js';

console.log('[Module] create/spreadsheet.js loaded');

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
  let internalClip = null;             // {text, cells, fromRow, fromCol}

  const sheet = () => wb.sheets[sheetIdx];
  const cellAt = (row, col) => sheet().cells[makeRef(row, col)] || { v: '' };
  const range = () => ({
    r1: Math.min(sel.row, anchor.row), r2: Math.max(sel.row, anchor.row),
    c1: Math.min(sel.col, anchor.col), c2: Math.max(sel.col, anchor.col),
  });

  function commit(nextWb, { keepHistory = true } = {}) {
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
    const next = JSON.parse(serializeWorkbook(wb));
    const ref = makeRef(row, col);
    const entry = { v: raw };
    const keepFmt = fmt ?? next.sheets[sheetIdx].cells[ref]?.fmt;
    if (keepFmt && keepFmt !== 'general') entry.fmt = keepFmt;
    if (raw === '' && !entry.fmt) delete next.sheets[sheetIdx].cells[ref];
    else next.sheets[sheetIdx].cells[ref] = entry;
    next.sheets[sheetIdx].rows = Math.max(next.sheets[sheetIdx].rows, row);
    next.sheets[sheetIdx].cols = Math.max(next.sheets[sheetIdx].cols, col);
    commit(next);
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
        <button type="button" class="btn-secondary btn-sm" data-sheet-act="undo" title="Undo (Ctrl+Z)">Undo</button>
        <label class="btn-secondary btn-sm sheet-import-label">
          Import CSV or Excel
          <input type="file" class="sheet-import" accept=".csv,.tsv,.xlsx" hidden>
        </label>
      </div>
      <div class="sheet-formula-bar">
        <span class="sheet-ref" aria-hidden="true">A1</span>
        <label class="sheet-formula-label" for="">Formula</label>
        <input class="provider-key-input sheet-formula" type="text" spellcheck="false"
          aria-label="Formula bar — type a value or a formula like =SUM(B2:B5)"
          placeholder="Type a value, or a formula like =SUM(B2:B5)">
      </div>
      <p class="settings-hint sheet-hint">Click a cell and type. Start with = for a formula
        (SUM, AVERAGE, IF, ROUND…). Arrow keys move, Enter confirms, Ctrl+D fills down.
        Works fully without AI.</p>
      <div class="sheet-scroll">
        <table class="sheet-grid" role="grid" aria-label="Spreadsheet grid"></table>
      </div>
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
  if (readOnly) {
    container.querySelectorAll('button, select, input').forEach((el) => { el.disabled = true; });
  }

  function render() {
    const current = sheet();
    const values = evaluateWorkbook(wb)[sheetIdx];
    const { r1, r2, c1, c2 } = range();
    const rowsShown = Math.min(current.rows, renderRows);
    let html = '<thead><tr><th class="sheet-corner" aria-hidden="true"></th>';
    for (let col = 1; col <= current.cols; col += 1) {
      const letters = colToLetters(col);
      const width = current.col_widths[letters] || 120;
      html += `<th class="sheet-colhead${col >= c1 && col <= c2 ? ' sheet-head-active' : ''}"
        style="width:${width}px;min-width:${width}px" data-col="${col}">
        <span>${letters}</span><span class="sheet-col-resize" data-resize="${col}"
        title="Drag to change column width" aria-hidden="true"></span></th>`;
    }
    html += '</tr></thead><tbody>';
    for (let row = 1; row <= rowsShown; row += 1) {
      html += `<tr><th class="sheet-rowhead${row >= r1 && row <= r2 ? ' sheet-head-active' : ''}"
        data-row="${row}">${row}</th>`;
      for (let col = 1; col <= current.cols; col += 1) {
        const ref = makeRef(row, col);
        const cell = current.cells[ref];
        const value = values[ref];
        const text = cell ? formatValue(value, cell.fmt || 'general') : '';
        const numeric = typeof value === 'number';
        const isError = typeof value === 'string' && value.startsWith('#');
        const selected = row >= r1 && row <= r2 && col >= c1 && col <= c2;
        const active = row === sel.row && col === sel.col;
        html += `<td class="sheet-cell${selected ? ' sheet-selected' : ''}${active ? ' sheet-active' : ''}"
          role="gridcell" aria-selected="${active}" data-row="${row}" data-col="${col}"
          tabindex="${active ? '0' : '-1'}">
          <span class="sheet-cell-text${numeric ? ' sheet-num' : ''}${isError ? ' sheet-error' : ''}">${escapeHtml(text)}</span>
          ${active && !readOnly ? '<span class="sheet-fill-handle" title="Drag to fill" aria-hidden="true"></span>' : ''}
        </td>`;
      }
      html += '</tr>';
    }
    grid.innerHTML = `${html}</tbody>`;
    container.querySelector('.sheet-more').hidden = current.rows <= rowsShown;

    refLabel.textContent = makeRef(sel.row, sel.col);
    if (document.activeElement !== formulaInput) {
      formulaInput.value = cellAt(sel.row, sel.col).v || '';
    }
    formatSelect.value = cellAt(sel.row, sel.col).fmt || 'general';

    // Status: honest summary of the selection.
    const nums = [];
    for (let row = r1; row <= r2; row += 1) {
      for (let col = c1; col <= c2; col += 1) {
        const v = values[makeRef(row, col)];
        if (typeof v === 'number') nums.push(v);
      }
    }
    statusEl.textContent = nums.length
      ? `Sum ${formatValue(nums.reduce((a, b) => a + b, 0), 'number')} · Average ${
        formatValue(nums.reduce((a, b) => a + b, 0) / nums.length, 'number')} · ${nums.length} numbers`
      : '';

    tabsEl.innerHTML = wb.sheets.map((s, i) => `
      <button type="button" role="tab" class="sheet-tab${i === sheetIdx ? ' active' : ''}"
        aria-selected="${i === sheetIdx}" data-sheet-tab="${i}"
        title="Double-click to rename">${escapeHtml(s.name)}</button>`).join('')
      + (wb.sheets.length > 1 && !readOnly
        ? '<button type="button" class="btn-secondary btn-sm" data-sheet-act="delete-sheet">Delete sheet</button>' : '');
  }

  function focusCell() {
    grid.querySelector(`td[data-row="${sel.row}"][data-col="${sel.col}"]`)?.focus();
  }

  function move(row, col, extend = false) {
    sel = {
      row: Math.max(1, Math.min(sheet().rows, row)),
      col: Math.max(1, Math.min(sheet().cols, col)),
    };
    if (!extend) anchor = { ...sel };
    if (sel.row > renderRows) renderRows = sel.row + 50;
    render();
    focusCell();
  }

  // -------------------------------------------------------------- editing
  function startEdit(row, col, initial = null) {
    if (readOnly) return;
    editing = { row, col };
    const td = grid.querySelector(`td[data-row="${row}"][data-col="${col}"]`);
    if (!td) return;
    const input = document.createElement('input');
    input.className = 'sheet-cell-editor';
    input.value = initial ?? (cellAt(row, col).v || '');
    input.setAttribute('aria-label', `Edit cell ${makeRef(row, col)}`);
    td.replaceChildren(input);
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
    formulaInput.value = input.value;
    input.addEventListener('input', () => { formulaInput.value = input.value; });
    input.addEventListener('keydown', (event) => {
      event.stopPropagation();
      if (event.key === 'Enter') { finishEdit(input.value); move(sel.row + 1, sel.col); }
      else if (event.key === 'Tab') {
        event.preventDefault();
        finishEdit(input.value);
        move(sel.row, sel.col + (event.shiftKey ? -1 : 1));
      } else if (event.key === 'Escape') { editing = null; render(); focusCell(); }
    });
    input.addEventListener('blur', () => {
      if (editing) finishEdit(input.value);
    });
  }

  function finishEdit(raw) {
    if (!editing) return;
    const { row, col } = editing;
    editing = null;
    if (raw !== (cellAt(row, col).v || '')) setCell(row, col, raw);
    else render();
  }

  formulaInput.addEventListener('keydown', (event) => {
    if (readOnly) return;
    if (event.key === 'Enter') {
      setCell(sel.row, sel.col, formulaInput.value);
      move(sel.row + 1, sel.col);
    } else if (event.key === 'Escape') {
      formulaInput.value = cellAt(sel.row, sel.col).v || '';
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
    const key = event.key;
    const mod = event.ctrlKey || event.metaKey;
    if (mod && key.toLowerCase() === 'z') { event.preventDefault(); undo(); return; }
    if (mod && key.toLowerCase() === 'd') { event.preventDefault(); fillDown(); return; }
    if (mod && key.toLowerCase() === 'r') { event.preventDefault(); fillRight(); return; }
    if (mod && key.toLowerCase() === 'c') { copySelection(); return; }
    if (mod && key.toLowerCase() === 'x') { copySelection(); clearSelection(); return; }
    // Paste arrives through the paste event below.
    if (key === 'ArrowDown') { event.preventDefault(); move(sel.row + 1, sel.col, event.shiftKey); }
    else if (key === 'ArrowUp') { event.preventDefault(); move(sel.row - 1, sel.col, event.shiftKey); }
    else if (key === 'ArrowRight') { event.preventDefault(); move(sel.row, sel.col + 1, event.shiftKey); }
    else if (key === 'ArrowLeft') { event.preventDefault(); move(sel.row, sel.col - 1, event.shiftKey); }
    else if (key === 'Tab') {
      event.preventDefault();
      move(sel.row, sel.col + (event.shiftKey ? -1 : 1));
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
    navigator.clipboard?.writeText(internalClip.text).catch(() => {});
  }

  grid.addEventListener('paste', (event) => {
    if (readOnly || editing) return;
    const text = event.clipboardData?.getData('text') || '';
    if (!text) return;
    event.preventDefault();
    pasteText(text);
  });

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
        if (raw === '' && !entry.fmt) delete target.cells[makeRef(row, col)];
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
    wb = parseWorkbook(history.pop());
    sheetIdx = Math.min(sheetIdx, wb.sheets.length - 1);
    onChange(serializeWorkbook(wb));
    render();
    focusCell();
  }

  // -------------------------------------------------------------- toolbar
  container.addEventListener('click', (event) => {
    const tab = event.target.closest('[data-sheet-tab]');
    if (tab) {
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

  tabsEl.addEventListener('dblclick', (event) => {
    const tab = event.target.closest('[data-sheet-tab]');
    if (!tab || readOnly) return;
    const idx = Number(tab.dataset.sheetTab);
    const input = document.createElement('input');
    input.className = 'sheet-tab-rename';
    input.value = wb.sheets[idx].name;
    input.setAttribute('aria-label', 'Sheet name');
    tab.replaceChildren(input);
    input.focus();
    input.select();
    const done = (save) => {
      if (save && input.value.trim()) {
        const next = JSON.parse(serializeWorkbook(wb));
        next.sheets[idx].name = input.value.trim().slice(0, 31);
        commit(next);
      } else render();
    };
    input.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Enter') done(true);
      if (e.key === 'Escape') done(false);
    });
    input.addEventListener('blur', () => done(true));
  });

  container.querySelector('.sheet-import').addEventListener('change', async (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file || readOnly) return;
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
