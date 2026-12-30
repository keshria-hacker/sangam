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
  'work.code': ["Write code yourself and run it, or ask the code agent."],
  'work.workflows': ["Build step-by-step automations and watch each step run."],
  'work.activity': ["What is running now, and what finished.", "runs run history jobs live"],
  'work.artifacts': ["Browse, preview and download things Sangam made.", "artifacts outputs files download"],
  'work.security': ["Check your own systems only: allowed sites, checks, findings, reports.", "pentest allowlist findings"],
  'work.engineering': ["A guided build process: question, design, plan, build, review.", "pipeline spec grill subagent"],
  'work.calendar': ["Your events and reminders; bring in or take out a calendar file."],
  'work.email': ["Inbox with triage and reply drafts; sending always asks first."],
  'work.automations': ["Scheduled briefings, messages and backups — works without AI.", "automation schedule cron trigger briefing backup"],
  'work.night': ["Queue work for while you sleep, inside caps you set; morning report in the morning.", "night overnight sleep queue morning report suggestions caps budget"],
  'work.devqa': ["Starters, writing checks, security review and service health.", "dev qa developer testing webhook folders"],
  'create.documents': ["Write documents, spreadsheets and slides; export PDF, Word, Excel, PowerPoint."],
  'create.writing': ["Edit text, change tone and build citations.", "writing writing studio"],
  'create.motion': ["Plan scenes and review storyboard frames.", "motion motion explainers"],
  'create.diagrams': ["Draw flowcharts and diagrams, check them, import and export."],
  'create.image': ["Generate images with style presets; vary, enlarge, repaint a part."],
  'create.voice': ["Read text aloud and turn speech into text."],
  'create.design': ["Describe a page, generate it, then refine the live preview."],
  'create.poster': ["Make a poster by hand — words, shapes, pictures; save and download PNG. No AI needed.", "poster canvas design flyer social image make"],
  'create.media': ["Make video, music, voice-overs and transcripts, and track them here.", "media jobs audio video track"],
  'create.studio': ["Chain image, audio and design steps into one job.", "pipeline studio stages workflow"],
  'create.data': ["Explore spreadsheet data — clean it, analyse it and chart it."],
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
