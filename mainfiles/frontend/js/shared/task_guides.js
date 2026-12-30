// Generated from scripts/frontend/task_guides.ts. See scripts/frontend/README.md.
/** Keep progress on this directory mount only. Opening a tool never marks a step done. */
export function mountTaskGuides(panel, guides, titleOf, openTool) {
    const label = document.createElement('label');
    const selector = document.createElement('select');
    const progress = document.createElement('output');
    const list = document.createElement('ol');
    const checks = guides.map(() => new Set());
    label.append('Choose a task', selector);
    guides.forEach(([title], index) => selector.add(new Option(title, String(index))));
    panel.append(label, progress, list);
    function render() {
        const guide = guides[selector.selectedIndex];
        const done = checks[selector.selectedIndex];
        if (!guide || !done)
            return;
        const [, ...steps] = guide;
        const report = () => { progress.value = `${done.size} of ${steps.length} complete`; };
        list.replaceChildren(...steps.map(([tool, instruction], index) => {
            const item = document.createElement('li');
            const step = document.createElement('label');
            const check = document.createElement('input');
            const link = document.createElement('button');
            check.type = 'checkbox';
            check.checked = done.has(index);
            check.addEventListener('change', () => {
                if (check.checked)
                    done.add(index);
                else
                    done.delete(index);
                report();
            });
            step.append(check, instruction);
            link.type = 'button';
            link.className = 'btn-secondary btn-sm';
            link.textContent = titleOf(tool);
            link.setAttribute('aria-label', `Open ${link.textContent} for step ${index + 1}`);
            link.addEventListener('click', () => openTool(tool));
            item.append(step, link);
            return item;
        }));
        report();
    }
    selector.addEventListener('change', render);
    render();
}
