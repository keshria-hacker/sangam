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
    input.type = show ? 'text' : 'password';
    btn.textContent = show ? 'Hide' : 'Show';
    btn.setAttribute('aria-label', show ? `Hide ${noun}` : `Show ${noun}`);
    btn.setAttribute('aria-pressed', String(show));
    input.focus({ preventScroll: true });
  });
  wrap.append(btn);
}

/** Wire every password box inside a freshly rendered surface. */
export function addPasswordShowHideAll(root, noun = 'password') {
  root?.querySelectorAll('input[type="password"]')
    .forEach((input) => addPasswordShowHide(input, noun));
}
