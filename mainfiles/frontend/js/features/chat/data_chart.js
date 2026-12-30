import { downloadCsv } from '../../shared/downloads.js';

const CHART_TYPES = new Set(['application/vnd.sangam.bar-chart+json', 'application/vnd.sangam.line-chart+json']);
export const isDataChartMime = (mime) => CHART_TYPES.has(mime);

const MAX_ROWS = 20;
const MAX_VALUE = 1e12;
const SVG_NS = 'http://www.w3.org/2000/svg';
const axisFormat = new Intl.NumberFormat(undefined, { maximumSignificantDigits: 4 });
const shortAxisFormat = new Intl.NumberFormat(undefined, { notation: 'compact', maximumSignificantDigits: 4 });
const smallAxisFormat = new Intl.NumberFormat(undefined, { notation: 'scientific', maximumSignificantDigits: 3 });

function readChart(content) {
  try {
    const chart = JSON.parse(content);
    if (typeof chart?.title !== 'string' || !chart.title.trim() || chart.title.length > 240
        || !Array.isArray(chart.rows) || !chart.rows.length || chart.rows.length > MAX_ROWS) return null;
    if (chart.kind !== undefined && chart.kind !== 'bar' && chart.kind !== 'line') return null;
    if (chart.kind === 'line' && chart.rows.length < 2) return null;
    return chart.rows.every((row) => typeof row?.label === 'string' && row.label.trim()
      && row.label.length <= 160 && Number.isFinite(row.value) && Math.abs(row.value) <= MAX_VALUE)
      ? chart : null;
  } catch {
    return null;
  }
}

export function renderDataChart(container, content) {
  const chart = readChart(content);
  container.replaceChildren();
  if (!chart) {
    container.textContent = 'Chart data is unavailable.';
    return null;
  }
  if (chart.kind === 'line') {
    renderLineChart(container, chart);
  } else {
    renderBarChart(container, chart);
  }
  const download = document.createElement('button');
  download.type = 'button';
  download.className = 'btn-secondary btn-sm chart-csv';
  download.textContent = 'Download chart data (CSV)';
  download.addEventListener('click', () => {
    const base = chart.title.replace(/[^\p{L}\p{N}_-]+/gu, '-').replace(/^-+|-+$/g, '').slice(0, 80) || 'chart';
    const rows = [['Category', 'Value'], ...chart.rows.map(({ label, value }) => [label, value])];
    downloadCsv(rows, `${base}.csv`);
  });
  container.append(download);
  return chart;
}

function dataTable(chart, className, addBar) {
  const table = document.createElement('table');
  table.className = className;
  table.createCaption().textContent = chart.title;
  const headings = table.createTHead().insertRow();
  for (const label of addBar ? ['Category', 'Value', 'Bar'] : ['Category', 'Value']) {
    const heading = document.createElement('th');
    heading.scope = 'col';
    heading.textContent = label;
    if (label === 'Bar') heading.setAttribute('aria-hidden', 'true');
    headings.append(heading);
  }
  const body = table.createTBody();
  for (const { label, value } of chart.rows) {
    const row = body.insertRow();
    const title = document.createElement('th');
    title.scope = 'row';
    title.textContent = label;
    row.append(title);
    row.insertCell().textContent = String(value);
    if (addBar) addBar(row, value);
  }
  return table;
}

function chartControls(chart, rows, { controlsClass, selectLabel, applyHighlight }) {
  const controls = document.createElement('div');
  controls.className = controlsClass;
  const selectLabelElement = document.createElement('label');
  selectLabelElement.textContent = selectLabel;
  const select = document.createElement('select');
  select.className = 'provider-key-input';
  select.add(new Option('None', ''));
  chart.rows.forEach(({ label, value }, index) => select.add(new Option(`${label}: ${value}`, String(index))));
  selectLabelElement.append(select);
  const detail = document.createElement('p');
  detail.className = 'chart-status';
  detail.setAttribute('role', 'status');
  const filterLabel = document.createElement('label');
  filterLabel.textContent = 'Filter chart data';
  const filter = document.createElement('input');
  filter.type = 'search';
  filter.className = 'provider-key-input';
  filterLabel.append(filter);
  controls.append(selectLabelElement, filterLabel);
  const filterStatus = document.createElement('p');
  filterStatus.className = 'chart-status';
  filterStatus.setAttribute('role', 'status');
  select.addEventListener('change', () => {
    const index = select.value === '' ? -1 : Number(select.value);
    applyHighlight(index);
    const selected = chart.rows[index];
    detail.textContent = selected ? `${selected.label}: ${selected.value}` : '';
  });
  filter.addEventListener('input', () => {
    const query = filter.value.trim().toLocaleLowerCase();
    let count = 0;
    chart.rows.forEach(({ label, value }, index) => {
      const match = label.toLocaleLowerCase().includes(query) || String(value).includes(query);
      rows[index].hidden = !match;
      if (match) count += 1;
    });
    filterStatus.textContent = query ? `${count} of ${chart.rows.length} values` : '';
  });
  return { controls, detail, filterStatus };
}

function renderBarChart(container, chart) {
  const values = chart.rows.map(({ value }) => value);
  const lower = Math.min(0, ...values);
  const upper = Math.max(0, ...values);
  const domain = upper - lower || 1;
  const zero = (-lower / domain) * 100;
  const table = dataTable(chart, 'response-bar-chart', (row, value) => {
    const graphical = row.insertCell();
    graphical.className = 'chart-plot';
    graphical.setAttribute('aria-hidden', 'true');
    const track = document.createElement('div');
    track.className = 'chart-track';
    const bar = document.createElement('div');
    bar.className = 'chart-bar';
    bar.classList.toggle('negative', value < 0);
    bar.style.left = `${((Math.min(value, 0) - lower) / domain) * 100}%`;
    bar.style.width = `${(Math.abs(value) / domain) * 100}%`;
    track.append(bar);
    graphical.append(track);
  });
  table.style.setProperty('--chart-zero', `${zero}%`);
  const rows = table.tBodies[0].rows;
  const bars = Array.from(table.querySelectorAll('.chart-bar'));
  const { controls, detail, filterStatus } = chartControls(chart, rows, {
    controlsClass: 'chart-bar-controls',
    selectLabel: 'Highlight bar',
    applyHighlight: (index) => bars.forEach((bar, position) => bar.classList.toggle('selected', index === position)),
  });
  container.append(table, controls, detail, filterStatus);
}

function svgNode(name, attributes, label) {
  const element = document.createElementNS(SVG_NS, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  if (label !== undefined) element.textContent = label;
  return element;
}

function renderLineChart(container, chart) {
  const chartView = document.createElement('div');
  chartView.className = 'response-line-chart';
  const values = chart.rows.map(({ value }) => value);
  const lower = Math.min(0, ...values);
  const upper = Math.max(0, ...values);
  const range = upper - lower || 1;
  const xAt = (index) => 80 + 532 * index / (values.length - 1);
  const yAt = (value) => 182 - 159 * (value - lower) / range;
  const svg = svgNode('svg', { viewBox: '0 0 640 218', 'aria-hidden': 'true' });
  const increments = upper === lower ? [] : [0, 0.25, 0.5, 0.75, 1].map((fraction) => lower + fraction * range);
  const ticks = new Set([0, ...increments]);
  for (const value of ticks) {
    const y = yAt(value);
    svg.append(svgNode('line', { x1: 80, x2: 612, y1: y, y2: y,
      class: value === 0 ? 'chart-line-baseline' : 'chart-line-guide' }));
    const magnitude = Math.abs(value);
    const formatter = magnitude >= 10_000 ? shortAxisFormat
      : magnitude > 0 && magnitude < 0.001 ? smallAxisFormat : axisFormat;
    svg.append(svgNode('text', { x: 71, y: y + 4, 'text-anchor': 'end' }, formatter.format(value)));
  }
  const coordinates = values.map((value, index) => [xAt(index), yAt(value)]);
  svg.append(svgNode('polyline', { points: coordinates.map((pair) => pair.join(',')).join(' '), class: 'chart-line-series' }));
  const markers = coordinates.map(([cx, cy], index) => {
    const marker = svgNode('circle', { cx, cy, r: 3.5, class: 'chart-line-point' });
    marker.append(svgNode('title', {}, `${chart.rows[index].label}: ${chart.rows[index].value}`));
    svg.append(marker);
    return marker;
  });
  const last = chart.rows.length - 1;
  const displayed = Math.min(4, last);
  for (let tick = 0; tick <= displayed; tick += 1) {
    const index = Math.round(tick * last / displayed);
    const label = chart.rows[index].label;
    const short = [...label].length > 14 ? `${[...label].slice(0, 13).join('')}…` : label;
    const align = index === 0 ? 'start' : index === last ? 'end' : 'middle';
    svg.append(svgNode('text', { x: xAt(index), y: 204, 'text-anchor': align }, short));
  }

  const plot = document.createElement('div');
  plot.className = 'chart-line-scroll';
  plot.setAttribute('role', 'region');
  plot.setAttribute('aria-label', 'Scrollable line chart');
  plot.tabIndex = 0;
  plot.append(svg);
  const table = dataTable(chart, 'response-line-data');
  const rows = table.tBodies[0].rows;
  const { controls, detail, filterStatus } = chartControls(chart, rows, {
    controlsClass: 'chart-line-controls',
    selectLabel: 'Highlight point',
    applyHighlight: (index) => {
      markers.forEach((marker, position) => marker.classList.toggle('selected', index === position));
      const selected = chart.rows[index];
      if (selected && plot.scrollWidth > plot.clientWidth) {
        const marker = markers[index].getBoundingClientRect();
        const viewport = plot.getBoundingClientRect();
        if (marker.left < viewport.left || marker.right > viewport.right) {
          plot.scrollLeft += marker.left + marker.width / 2 - viewport.left - viewport.width / 2;
        }
      }
    },
  });
  chartView.append(plot, controls, detail, filterStatus, table);
  container.append(chartView);
}
