/**
 * Show/Hide beside a secret box (RAH-B).
 *
 * Sign-in passwords (RAC-B), Settings passwords (RAD-B) and
 * provider keys (RAE-B) each grew their own copy; the remaining
 * secret boxes a beginner pastes into — email app password,
 * two-factor password, notification secrets, image/media keys —
 * stayed blind. One shared helper for those lazy surfaces:
 * plain Show/Hide words, 44px target (the auth-pw classes),
 * value and focus kept, never wired twice on one input, and a
 * stored secret is never shown back (the box starts empty).
 */
export function addPasswordShowHide(input, noun = 'password') {
  if (!input || input.dataset.pwToggle) return;
  input.dataset.pwToggle = '1';
  const wrap = document.createElement('span');
  wrap.className = 'auth-pw-wrap';
  input.replaceWith(wrap);
  wrap.append(input);
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'auth-pw-toggle';
  btn.textContent = 'Show';
  btn.setAttribute('aria-label', `Show ${noun}`);
  btn.setAttribute('aria-pressed', 'false');
  btn.addEventListener('click', () => {
    const show = input.type === 'password';
    // RAW-B: keep caret/selection (focus alone dropped it).
    const start = input.selectionStart;
    const end = input.selectionEnd;
    input.type = show ? 'text' : 'password';
    btn.textContent = show ? 'Hide' : 'Show';
    btn.setAttribute('aria-label', show ? `Hide ${noun}` : `Show ${noun}`);
    btn.setAttribute('aria-pressed', String(show));
    input.focus({ preventScroll: true });
    if (typeof start === 'number' && typeof end === 'number') {
      try { input.setSelectionRange(start, end); } catch { /* ok */ }
    }
  });
  wrap.append(btn);
  // RAQ-B: Caps Lock hint only existed on sign-in; Settings
  // password/secret boxes typed capitals silently and the
  // save only said "not right". Say so while typing; the
  // note clears itself and never touches the typed words.
  const capsNote = document.createElement('p');
  capsNote.className = 'auth-note hidden';
  capsNote.setAttribute('role', 'status');
  capsNote.textContent = 'Caps Lock is on — letters you type '
    + 'will be capitals, so it may not match.';
  wrap.after(capsNote);
  const paintCaps = (event) => {
    const on = Boolean(event.getModifierState?.('CapsLock'));
    capsNote.classList.toggle('hidden', !on);
  };
  input.addEventListener('keydown', paintCaps);
  input.addEventListener('keyup', paintCaps);
  input.addEventListener('blur', () => capsNote.classList.add('hidden'));
}

/** Wire every password box inside a freshly rendered surface. */
export function addPasswordShowHideAll(root, noun = 'password') {
  root?.querySelectorAll('input[type="password"]')
    .forEach((input) => addPasswordShowHide(input, noun));
}
