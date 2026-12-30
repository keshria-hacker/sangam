/**
 * Progressive-disclosure primitive (P8-UI-1).
 *
 * One quiet expander for developer depth: a plain "Show details: …"
 * summary, native <details> semantics (keyboard + screen-reader support
 * for free, no JS state to drift), calm styling via .sg-disclosure.
 * Use it instead of a prose paragraph or an always-open dense panel:
 * the surface stays readable for a beginner, the depth is one click
 * away for a developer, and nothing is removed.
 */
import { escapeHtml } from './utils.js';

/**
 * HTML for a disclosure. `summary` is plain text (escaped here);
 * `bodyHtml` is trusted markup built by the caller (escape user data
 * before interpolating, as everywhere else). `attrs` is a raw attribute
 * string for hooks such as data-* selectors the caller wires later.
 */
export function disclosureHtml({ summary, bodyHtml = '', open = false, attrs = '' }) {
  const label = /^show details/i.test(summary) ? summary : `Show details: ${summary}`;
  return `<details class="sg-disclosure"${open ? ' open' : ''}${attrs ? ` ${attrs}` : ''}>`
    + `<summary>${escapeHtml(label)}</summary>${bodyHtml}</details>`;
}
