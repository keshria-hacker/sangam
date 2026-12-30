/**
 * Feature descriptions — lazy catalogue (FIX43-D).
 *
 * The one-line desc + old-term keywords for the tab picker and
 * command palette search. First load keeps only id/dest/title/
 * icon/load (features.js); this loads when the picker or palette
 * first opens. Ids must match FEATURES in features.js.
 */
export const FEATURE_DESCRIPTIONS = {
  'work.agents': ["Choose an agent or build your own."],
  'work.tasks': ["Track tasks across projects and update their status.", "tasks task list"],
  'work.teams': ["Group agents and assign work to a team.", "teams agent teams"],
  'work.compare': ["Send one prompt to several models side by side.", "compare compare models"],
  'work.prompts': ["Test and refine prompts across models.", "prompt studio prompt ide"],
  'work.history': ["Inspect past agent runs and their results.", "agent runs agent history"],
  'work.approvals': ["Review when agents must ask permission.", "approvals agent permissions"],
  'work.spec': ["Turn goals and constraints into a coding brief.", "spec wizard specification spec"],
  'work.code': ["Write and run code or give the code agent a task."],
  'work.workflows': ["Build step-by-step automations and watch each step run."],
  'work.activity': ["Check running and completed jobs.", "runs run history jobs live"],
  'work.artifacts': ["Find, preview and download saved work.", "artifacts outputs files download"],
  'work.security': ["Review approved sites, findings and reports.", "pentest allowlist findings"],
  'work.engineering': ["Plan a build and review each stage.", "pipeline spec grill subagent question design"],
  'work.calendar': ["Manage events, reminders and calendar files.", "import export ics"],
  'work.email': ["Review your inbox and draft replies. You approve each send.", "triage"],
  'work.automations': ["Schedule briefings, messages and backups.", "automation schedule cron trigger briefing backup"],
  'work.night': ["Set limits for overnight jobs and review the morning report.", "night overnight sleep queue morning report suggestions caps budget"],
  'work.devqa': ["Starters, writing checks, security review and service health.", "dev qa developer testing webhook folders"],
  'create.documents': ["Create documents, spreadsheets and slides.", "write export PDF Word Excel PowerPoint"],
  'create.writing': ["Edit text, change tone and build citations.", "writing studio"],
  'create.motion': ["Plan scenes and review storyboard frames.", "motion motion explainers"],
  'create.diagrams': ["Draw and check flowcharts and diagrams.", "import export"],
  'create.image': ["Generate, edit or enlarge an image.", "vary repaint style presets"],
  'create.voice': ["Read text aloud and turn speech into text."],
  'create.design': ["Describe a page and refine its live preview.", "generate"],
  'create.poster': ["Arrange text and images, then export a PNG.", "poster canvas design flyer social image make shapes pictures download"],
  'create.media': ["Create videos, music, voice-overs and transcripts.", "media jobs audio video track"],
  'create.studio': ["Chain image, audio and design steps into one job.", "pipeline studio stages workflow"],
  'create.data': ["Clean, analyze and chart spreadsheet data.", "analyse explore"],
  'knowledge.files': ["Search and inspect uploaded documents."],
  'knowledge.research': ["Start a research report and browse research jobs, sources and cited notes."],
  'knowledge.projects': ["Organize project instructions, conversations and files."],
  'settings.models': ["Browse connected providers and model capabilities."],
  'library.skills': ["Browse skills Sangam can learn, with safety checks first."],
  'library.mcp': ["Connect extra tools your agents can use (MCP).", "mcp servers tools connect"],
  'library.extensions': ["Extra tools and services Sangam can use — status only, managed in Settings → Features."],
  'library.templates': ["Starter templates for documents and prompts."],
  'library.reference': ["Reference entries for tool servers and AI patterns."],
};
