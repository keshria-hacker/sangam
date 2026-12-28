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
  // RAY-B: tapping Show before ever tapping the box (390px)
  // read caret 0, so the next typed characters prepended
  // and mangled the secret. Remember at mousedown (before
  // the button takes focus) whether the box was focused;
  // never-focused means the caret belongs at the end.
  let boxWasFocused = false;
  // RBA-B: last caret the box held when it blurred, and
  // the Caps painter (defined below) for Show clicks.
  let lastCaret = null;
  let paintCaps = () => {};
  const rememberFocus = () => {
    boxWasFocused = document.activeElement === input;
  };
  btn.addEventListener('mousedown', rememberFocus);
  // RAZ-B: a touch tap fires pointerdown, not always
  // mousedown — tapping Show with the caret at position 0
  // read as never-focused and jumped the caret to the end.
  btn.addEventListener('pointerdown', (event) => {
    rememberFocus();
    // RBA-B: Caps Lock toggled while blurred left the
    // note stale on Show — the tap/click can read it.
    if (event?.getModifierState) paintCaps(event);
  });
  btn.addEventListener('click', (event) => {
    if (event?.getModifierState) paintCaps(event);
    const show = input.type === 'password';
    // RAW-B: keep caret/selection (focus alone dropped it).
    // RAX-B: direction + horizontal scroll too — a backwards
    // selection or a long key checked in the middle jumped.
    // Keyboard activation has no mousedown; a kept
    // selection still counts as focused.
    const hadCaret = boxWasFocused
      || input.selectionStart || input.selectionEnd;
    boxWasFocused = false;  // RAZ-B: consume, never stale
    // RBA-B: keyboard activation after tabbing out of the
    // box (caret at 0, no mousedown) jumped to the end —
    // the caret the box held on blur is the real one.
    const kept = hadCaret ? null : lastCaret;
    const start = hadCaret
      ? input.selectionStart
      : kept ? kept.start : input.value.length;
    const end = hadCaret
      ? input.selectionEnd
      : kept ? kept.end : input.value.length;
    const direction = hadCaret
      ? input.selectionDirection
      : kept ? kept.direction : undefined;
    const scrollLeft = kept && !hadCaret
      ? kept.scrollLeft : input.scrollLeft;
    input.type = show ? 'text' : 'password';
    btn.textContent = show ? 'Hide' : 'Show';
    btn.setAttribute('aria-label', show ? `Hide ${noun}` : `Show ${noun}`);
    btn.setAttribute('aria-pressed', String(show));
    input.focus({ preventScroll: true });
    if (typeof start === 'number' && typeof end === 'number') {
      try {
        input.setSelectionRange(start, end, direction || undefined);
      } catch { /* ok */ }
    }
    if (typeof scrollLeft === 'number') {
      input.scrollLeft = scrollLeft;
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
  // RAX-B: clicking Show blurs the box and hid the note for
  // good, though Caps Lock was still on — remember the last
  // seen state and restore the note on refocus; the next
  // key press re-reads the real state either way.
  let capsOn = false;
  paintCaps = (event) => {
    capsOn = Boolean(event.getModifierState?.('CapsLock'));
    capsNote.classList.toggle('hidden', !capsOn);
  };
  input.addEventListener('keydown', paintCaps);
  input.addEventListener('keyup', paintCaps);
  // RAZ-B: clicking/tapping into the box reads Caps Lock
  // before typing — the note used to appear only after
  // the first capital was already typed.
  input.addEventListener('click', paintCaps);
  input.addEventListener('pointerdown', paintCaps);
  input.addEventListener('focus', () => {
    capsNote.classList.toggle('hidden', !capsOn);
  });
  input.addEventListener('blur', () => {
    capsNote.classList.add('hidden');
    // RBA-B: remember the caret for keyboard Show (above).
    if (typeof input.selectionStart === 'number') {
      lastCaret = { start: input.selectionStart,
        end: input.selectionEnd,
        direction: input.selectionDirection,
        scrollLeft: input.scrollLeft };
    }
  });
}

/** Wire every password box inside a freshly rendered surface. */
export function addPasswordShowHideAll(root, noun = 'password') {
  root?.querySelectorAll('input[type="password"]')
    .forEach((input) => addPasswordShowHide(input, noun));
}
