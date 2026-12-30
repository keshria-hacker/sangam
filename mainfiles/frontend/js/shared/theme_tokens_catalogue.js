/**
 * Theme token catalogue — labels, groups and descriptions for the
 * Theme Studio editor (FIX18-SPEED).
 *
 * Split out of shared/theme_tokens.js so first load carries only the
 * eager slice (token name + kind, needed to validate and apply stored
 * overrides at boot); this presentation data loads lazily with the
 * Settings page. Name/kind pairs here must match theme_tokens.js —
 * pinned by tests/test_fix18_speed.py.
 */

export const THEME_TOKEN_GROUPS = [
  { id: 'accent', label: 'Accent' },
  { id: 'surfaces', label: 'Surfaces' },
  { id: 'text', label: 'Text' },
  { id: 'borders', label: 'Borders' },
  { id: 'semantic', label: 'Semantic' },
  { id: 'code', label: 'Code chrome' },
  { id: 'radius', label: 'Corner radius' },
];

export const THEME_TOKENS = [
  // Accent (D-FIN-1-2: --accent-soft / --on-accent are auto-derived from
  // --accent when not explicitly overridden).
  { name: '--accent', label: 'Accent', kind: 'color', group: 'accent', description: 'Actions, links and selected states.' },
  { name: '--accent-soft', label: 'Accent (soft)', kind: 'color', group: 'accent', description: 'Softer accent for secondary emphasis. Derived from the accent unless set here.' },
  { name: '--on-accent', label: 'Text on accent', kind: 'color', group: 'accent', description: 'Text placed on the accent color. Derived from the accent unless set here.' },
  // Surfaces
  { name: '--bg-base', label: 'Page background', kind: 'color', group: 'surfaces', description: 'The page ground.' },
  { name: '--bg-surface', label: 'Panel background', kind: 'color', group: 'surfaces', description: 'Sidebar, topbar and panels.' },
  { name: '--bg-elevated', label: 'Raised background', kind: 'color', group: 'surfaces', description: 'Cards, popovers, dropdowns and modals.' },
  { name: '--bg-elevated-2', label: 'Sunken background', kind: 'color', group: 'surfaces', description: 'Wells, active rows and inset fields.' },
  { name: '--bg-elevated-3', label: 'Raised background (deeper)', kind: 'color', group: 'surfaces', description: 'Deeper raised layer, e.g. nested cards.' },
  { name: '--bg-hover', label: 'Hover background', kind: 'color', group: 'surfaces', description: 'Hover state for rows and buttons.' },
  { name: '--bg-active', label: 'Active background', kind: 'color', group: 'surfaces', description: 'Pressed / active state for rows and buttons.' },
  // P38-CUSTOMIZE: visible surfaces that were fixed colours before.
  { name: '--input-bg', label: 'Typing box background', kind: 'color', group: 'surfaces', description: 'Background of text fields and dropdowns.' },
  { name: '--user-bubble', label: 'Your message background', kind: 'color', group: 'surfaces', description: 'Background of your own messages in a chat.' },
  { name: '--composer-bg', label: 'Message box background', kind: 'color', group: 'surfaces', description: 'Background of the box you type your message in.' },
  { name: '--glass-bg', label: 'Floating panel background', kind: 'color', group: 'surfaces', description: 'Background of floating panels and popovers.' },
  // Text
  { name: '--text-primary', label: 'Primary text', kind: 'color', group: 'text', description: 'Main body text.' },
  { name: '--text-secondary', label: 'Secondary text', kind: 'color', group: 'text', description: 'Supporting text.' },
  { name: '--text-tertiary', label: 'Tertiary text', kind: 'color', group: 'text', description: 'Muted text.' },
  { name: '--text-disabled', label: 'Disabled text', kind: 'color', group: 'text', description: 'Disabled / unavailable text.' },
  // Borders
  { name: '--border', label: 'Border', kind: 'color', group: 'borders', description: 'Default borders and dividers.' },
  { name: '--border-strong', label: 'Strong border', kind: 'color', group: 'borders', description: 'Emphasised borders.' },
  { name: '--border-control', label: 'Field border', kind: 'color', group: 'borders', description: 'Outline around boxes you type or choose in. Keep it clearly visible against the background.' },
  { name: '--border-soft', label: 'Soft border', kind: 'color', group: 'borders', description: 'Subtle borders and dividers.' },
  { name: '--focus-ring', label: 'Keyboard focus outline', kind: 'color', group: 'borders', description: 'Outline shown around the control you reached with the keyboard.' },
  { name: '--scrollbar', label: 'Scrollbar', kind: 'color', group: 'borders', description: 'The scrollbar thumb colour.' },
  // Semantic
  { name: '--success', label: 'Success', kind: 'color', group: 'semantic', description: 'Success states and confirmations.' },
  { name: '--success-soft', label: 'Success (soft)', kind: 'color', group: 'semantic', description: 'Soft success background tint.' },
  { name: '--warning', label: 'Warning', kind: 'color', group: 'semantic', description: 'Warning states.' },
  { name: '--warning-soft', label: 'Warning (soft)', kind: 'color', group: 'semantic', description: 'Soft warning background tint.' },
  { name: '--danger', label: 'Danger', kind: 'color', group: 'semantic', description: 'Errors and destructive actions.' },
  { name: '--danger-soft', label: 'Danger (soft)', kind: 'color', group: 'semantic', description: 'Soft danger background tint.' },
  { name: '--danger-strong', label: 'Delete button background', kind: 'color', group: 'semantic', description: 'Background of strong destructive buttons.' },
  { name: '--on-danger', label: 'Text on delete button', kind: 'color', group: 'semantic', description: 'Text placed on the delete button background.' },
  { name: '--info', label: 'Info', kind: 'color', group: 'semantic', description: 'Informational states.' },
  { name: '--info-soft', label: 'Info (soft)', kind: 'color', group: 'semantic', description: 'Soft info background tint.' },
  { name: '--reasoning', label: 'Reasoning', kind: 'color', group: 'semantic', description: 'Thinking / reasoning states.' },
  { name: '--reasoning-soft', label: 'Reasoning (soft)', kind: 'color', group: 'semantic', description: 'Soft reasoning background tint.' },
  // Code chrome (the syntax-highlight palette itself stays preset-linked
  // to the code theme — D-FIN-2 — and is NOT overridable).
  { name: '--code-block-bg', label: 'Code block background', kind: 'color', group: 'code', description: 'Code block background.' },
  { name: '--code-block-border-hover', label: 'Code block hover border', kind: 'color', group: 'code', description: 'Code block border on hover.' },
  { name: '--code-block-header-bg', label: 'Code block header', kind: 'color', group: 'code', description: 'Code block header background.' },
  { name: '--code-block-header-border', label: 'Code block header border', kind: 'color', group: 'code', description: 'Code block header divider.' },
  { name: '--code-block-btn-hover-bg', label: 'Code block button hover', kind: 'color', group: 'code', description: 'Code block button background on hover.' },
  // Corner radius
  { name: '--radius-xs', label: 'Corner radius (extra small)', kind: 'length', group: 'radius', description: 'Smallest corner radius.' },
  { name: '--radius-sm', label: 'Corner radius (small)', kind: 'length', group: 'radius', description: 'Small corner radius.' },
  { name: '--radius-md', label: 'Corner radius', kind: 'length', group: 'radius', description: 'Medium corner radius for cards and buttons.' },
  { name: '--radius-lg', label: 'Corner radius (large)', kind: 'length', group: 'radius', description: 'Large corner radius.' },
  { name: '--radius-xl', label: 'Corner radius (extra large)', kind: 'length', group: 'radius', description: 'Largest corner radius.' },
  { name: '--radius-4', label: 'Corner radius (4px step)', kind: 'length', group: 'radius', description: 'Inline code and chip radius.' },
  { name: '--radius-10', label: 'Corner radius (10px step)', kind: 'length', group: 'radius', description: 'Card and panel radius step.' },
  { name: '--radius-12', label: 'Corner radius (12px step)', kind: 'length', group: 'radius', description: 'Card and panel radius step.' },
  { name: '--radius-pill', label: 'Corner radius (pill)', kind: 'length', group: 'radius', description: 'Pill and badge radius.' },
];
