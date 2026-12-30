/**
 * Shortcut action text — labels/descriptions for Settings > Shortcuts
 * (FIX18-SPEED). Split out of shared/shortcuts.js so first load
 * carries only the eager slice (action id + default binding, needed
 * to match keys at boot); this presentation text loads lazily with
 * the Settings page. Ids here must match shortcuts.js — pinned by
 * tests/test_fix18_speed.py.
 */

export const SHORTCUT_ACTION_TEXT = {
  'new-chat': { label: 'New chat', description: 'Start a new chat.' },
  'open-palette': { label: 'Open command palette', description: 'Open the command palette.' },
  'search-content': { label: 'Search everything', description: 'Open the palette in everything search mode.' },
  'open-settings': { label: 'Open settings', description: 'Open Settings.' },
  'switch-model': { label: 'Switch model', description: 'Open the model selector.' },
  'copy-last': { label: 'Copy last response', description: 'Copy the last assistant message.' },
  'regenerate': { label: 'Regenerate last response', description: 'Regenerate the last response.' },
  'toggle-theme': { label: 'Toggle theme', description: 'Cycle through the themes: Dark, Light, System, High contrast.' },
  'toggle-web-search': { label: 'Toggle web search', description: 'Toggle web search for the next reply.' },
  'shortcuts-help': { label: 'Show keyboard shortcuts', description: 'Open the shortcuts help dialog.' },
  'focus-composer': { label: 'Focus message input', description: 'Move focus to the message input.' },
  'toggle-format-bar': { label: 'Toggle formatting bar', description: 'Show or hide the composer formatting bar.' },
  'edit-last-prompt': { label: 'Edit last prompt', description: 'Edit your last message.' },
  'export-chat': { label: 'Export chat', description: 'Download the current chat as Markdown.' },
  'side-chat': { label: 'Side chat', description: 'Ask a side question about the last reply.' },
  'tab-1': { label: 'Go to tab 1', description: 'Switch to the first open tab (Chat).' },
  'tab-2': { label: 'Go to tab 2', description: 'Switch to the second open tab.' },
  'tab-3': { label: 'Go to tab 3', description: 'Switch to the third open tab.' },
  'tab-4': { label: 'Go to tab 4', description: 'Switch to the fourth open tab.' },
  'tab-5': { label: 'Go to tab 5', description: 'Switch to the fifth open tab.' },
  'next-tab': { label: 'Next tab', description: 'Switch to the next open tab.' },
  'prev-tab': { label: 'Previous tab', description: 'Switch to the previous open tab.' },
  'close-tab': { label: 'Close tab', description: 'Close the current tab (Chat stays).' },
  'open-agents': { label: 'Open Agents', description: 'Open the Agent Hub.' },
  'open-skills': { label: 'Open Skills', description: 'Open the Skills library.' },
  'open-library': { label: 'Open Library', description: 'Open the Library.' },
  'open-knowledge': { label: 'Open Knowledge', description: 'Open Knowledge (files and projects).' },
  'open-code': { label: 'Open Code', description: 'Open the Code workspace.' },
  'open-home': { label: 'Open Home', description: 'Open Home.' },
  'focus-search': { label: 'Search chats', description: 'Focus the chat search box.' },
  'stop-generation': { label: 'Stop generating', description: 'Stop the current reply.' },
  'attach-file': { label: 'Attach a file', description: 'Open the file picker for the composer.' },
  'voice-input': { label: 'Dictate', description: 'Start or stop dictation.' },
  'scroll-top': { label: 'Scroll to top', description: 'Scroll the conversation to the top.' },
  'scroll-bottom': { label: 'Scroll to bottom', description: 'Scroll the conversation to the latest message.' },
};
