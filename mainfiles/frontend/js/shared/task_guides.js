// Generated from scripts/frontend/task_guides.ts. See scripts/frontend/README.md.
/** Progress stays on this mount until the user explicitly saves a copy. */
export function mountTaskGuides(panel, guides, titleOf, openTool, actions) {
    const label = document.createElement('label');
    const selector = document.createElement('select');
    const progress = document.createElement('output');
    const list = document.createElement('ol');
    const states = guides.map(() => ({ done: new Set() }));
    const footer = document.createElement('footer');
    const note = document.createElement('span');
    const action = document.createElement('button');
    const reset = document.createElement('button');
    note.setAttribute('aria-live', 'polite');
    action.type = reset.type = 'button';
    action.className = 'btn-primary btn-sm';
    reset.className = 'btn-secondary btn-sm';
    reset.textContent = 'Start over';
    footer.append(note, reset, action);
    label.append('Choose a task', selector);
    guides.forEach(([title], index) => selector.add(new Option(title, String(index))));
    panel.append(label, progress, list);
    if (actions)
        panel.append(footer);
    function update(state) {
        if (states[selector.selectedIndex] !== state)
            return;
        const { pending, savedId, key } = state;
        list.querySelectorAll('input').forEach(check => { check.disabled = !!(pending || savedId); });
        reset.hidden = !savedId;
        action.setAttribute('aria-disabled', String(!!pending));
        action.setAttribute('aria-busy', String(!!pending));
        action.textContent = pending ? 'Saving…' : savedId ? 'Open in Tasks' : key ? 'Retry save' : 'Save to Tasks';
        note.textContent = pending ? 'Saving your checklist…'
            : savedId ? 'Saved a copy. Update its progress in Tasks.'
                : key ? 'Couldn’t confirm the save. Retry or check Tasks before changing steps.'
                    : 'Save these steps and checkmarks as a new goal.';
    }
    action.addEventListener('click', async () => {
        const index = selector.selectedIndex;
        const state = states[index];
        const guide = guides[index];
        if (!actions || !state || !guide || state.pending)
            return;
        const [title, ...steps] = guide;
        if (state.savedId)
            return actions.open(state.savedId, title);
        state.pending = true;
        state.key ??= globalThis.crypto?.randomUUID?.()
            || `guide-${Date.now()}-${Math.random().toString(36).slice(2)}`;
        update(state);
        try {
            state.savedId = await actions.save({
                title,
                checklist: {
                    idempotency_key: state.key,
                    steps: steps.map(([tool, instruction], i) => ({
                        tool, title: `${i + 1}. ${instruction}`, done: state.done.has(i),
                    })),
                },
            });
        }
        catch {
            // Keep the key for a retry when the response was lost.
        }
        finally {
            state.pending = false;
            update(state);
        }
    });
    reset.addEventListener('click', () => {
        states[selector.selectedIndex] = { done: new Set() };
        render();
        list.querySelector('input')?.focus();
    });
    function render() {
        const guide = guides[selector.selectedIndex];
        const state = states[selector.selectedIndex];
        if (!guide || !state)
            return;
        const { done } = state;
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
                state.key = undefined;
                update(state);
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
        update(state);
    }
    selector.addEventListener('change', render);
    render();
}
