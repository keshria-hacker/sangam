import { apiFetch } from '../../shared/http.js';
import { setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';

const fields = ['content', 'importance', 'room', 'drawer'];

export function mountMemoryEditor(bodyEl, refresh) {
  const form = bodyEl.querySelector('[data-memory-editor]');
  const target = form.elements.namedItem('id');
  const status = form.querySelector('[role=status]');
  const save = form.querySelector('[type=submit]');
  const clear = form.querySelector('[data-clear-memory-edit]');
  const controls = Object.fromEntries(fields.map((key) => [key, form.elements.namedItem(key)]));
  const read = () => Object.fromEntries(fields.map((key) => [key, controls[key].value]));
  let original = read();
  let originalId = '';
  let editor = 0;

  const isDirty = () => target.value !== originalId || fields.some((key) => controls[key].value !== original[key]);
  const update = () => setWorkspaceDraftStatus(form, isDirty());

  function clearEditor() {
    ++editor;
    form.reset();
    target.readOnly = false;
    originalId = '';
    original = read();
    status.textContent = '';
    update();
    target.focus();
  }

  async function editMemory(record, field = 'content') {
    if (isDirty()) {
      const approvedDiscard = await showConfirmDialog({
        title: 'Discard your unsaved memory edits?',
        message: 'Your unsaved memory edits will be permanently removed.',
        confirmLabel: 'Discard changes',
      });
      if (!approvedDiscard) return;
    }
    ++editor;
    originalId = target.value = record.id;
    target.readOnly = true;
    for (const key of fields) controls[key].value = record[key] ?? '';
    original = read();
    status.textContent = '';
    update();
    // REF-6: the editor is no longer inside a collapsed block — it is
    // the Tools tab, and knowledge.js switches to it before calling here.
    controls[field].focus();
  }

  form.addEventListener('input', update);
  clear.addEventListener('click', clearEditor);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (save.disabled) return;
    const id = target.value.trim();
    if (!id) { status.textContent = 'Enter a memory ID first.'; target.focus(); return; }
    const draft = read();
    const changes = fields.filter((key) => draft[key].trim() && (id !== originalId || draft[key] !== original[key]));
    if (!changes.length) { status.textContent = 'Change a memory field before saving.'; return; }
    const payload = Object.fromEntries(changes.map((key) => [key,
      key === 'importance' ? controls.importance.valueAsNumber : draft[key].trim()]));
    const selection = editor;
    const isCurrent = () => form.isConnected && editor === selection && target.value.trim() === id;
    save.disabled = true;
    form.setAttribute('data-workspace-pending-action', '');
    status.textContent = 'Saving memory…';
    try {
      const response = await apiFetch(`/memory/${encodeURIComponent(id)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const saved = await response.json();
      if (!form.isConnected) return;
      refresh();
      if (!isCurrent()) return;
      originalId = target.value;
      target.readOnly = true;
      for (const key of fields) {
        original[key] = String(saved[key] ?? '');
        if (controls[key].value === draft[key]) controls[key].value = original[key];
      }
      status.textContent = isDirty() ? 'Memory saved. Your newer edits are still in the editor.' : 'Memory saved.';
      update();
    } catch (error) {
      if (isCurrent()) status.textContent = `Could not save memory: ${error.message}`;
    } finally {
      save.disabled = false;
      form.removeAttribute('data-workspace-pending-action');
    }
  });

  return editMemory;
}
