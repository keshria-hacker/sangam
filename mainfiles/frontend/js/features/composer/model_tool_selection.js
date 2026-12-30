const MODEL_TOOLS = [
  { name: 'calculate_arithmetic', label: 'Calculator', chart: false },
  { name: 'create_bar_chart', label: 'Bar chart', chart: true },
  { name: 'create_line_chart', label: 'Line chart', chart: true },
];

export function readModelToolSelection(value) {
  return Array.isArray(value) ? MODEL_TOOLS.map(({ name }) => name).filter((name) => value.includes(name)) : null;
}

export function wireModelToolSelection(root, { read, write, model, available, skipped, focusFallback }) {
  root.classList.add('model-tool-selection');
  root.innerHTML = `
    <label><input type="checkbox" data-restrict-tools> Only selected model tools for next reply</label>
    <fieldset hidden>
      <legend>Allowed model tools</legend>
      ${MODEL_TOOLS.map(({ name, label }) => `
        <label><input type="checkbox" data-model-tool="${name}"> ${label}</label>`).join('')}
    </fieldset>`;

  const restrict = root.querySelector('[data-restrict-tools]');
  const group = root.querySelector('fieldset');
  const choices = [...group.querySelectorAll('[data-model-tool]')];

  function sync() {
    const selected = read();
    const enabled = available();
    const capabilities = model()?.capabilities;
    const focused = root.contains(document.activeElement) ? document.activeElement : null;
    root.hidden = !enabled;
    restrict.checked = selected !== null;
    restrict.disabled = !enabled || skipped();
    group.hidden = selected === null;
    group.disabled = restrict.disabled;
    choices.forEach((input, index) => {
      const supported = capabilities?.tools || (MODEL_TOOLS[index].chart && capabilities?.chart_tools);
      input.disabled = !supported;
      input.parentElement.hidden = !supported;
      input.checked = Boolean(selected?.includes(input.dataset.modelTool));
    });
    if (focused && (root.hidden || focused.matches(':disabled') || focused.closest('[hidden]'))) {
      if (enabled && !restrict.disabled) restrict.focus();
      else focusFallback?.()?.focus();
    }
  }

  restrict.addEventListener('change', () => {
    write(restrict.checked ? [] : null);
    sync();
  });
  group.addEventListener('change', (event) => {
    const { target } = event;
    const name = target.dataset.modelTool;
    const selected = read();
    if (!name || !selected || target.matches(':disabled')) return;
    write(target.checked ? [...selected, name] : selected.filter((item) => item !== name));
    sync();
  });
  sync();
  return sync;
}
