/**
 * Feature descriptions — lazy catalogue (FIX43-D).
 *
 * The one-line desc + old-term keywords for the tab picker and
 * command palette search. First load keeps only id/dest/title/
 * icon/load (features.js); this loads when the picker or palette
 * first opens. Ids must match FEATURES in features.js.
 */
export const FEATURE_DESCRIPTIONS = {
  'work.agents': ["Choose an agent or build your own.", "assistant custom agent instructions specialist"],
  'work.tasks': ["Track tasks across projects and update their status.", "tasks task list to-do todo checklist kanban project board next action"],
  'work.teams': ["Group agents and assign work to a team.", "teams agent delegate handoff roles collaboration"],
  'work.compare': ["Send one prompt to several models side by side.", "compare models side by answers model comparison evaluate"],
  'work.prompts': ["Test and refine prompts across models.", "prompt studio ide test variants template playground"],
  'work.history': ["Inspect past agent runs and their results.", "agent runs history task log trace results previous"],
  'work.approvals': ["Review when agents must ask permission.", "approvals agent permissions review permission rules human approval"],
  'work.spec': ["Turn goals and constraints into a coding brief.", "spec wizard specification requirements acceptance criteria project plan"],
  'work.code': ["Write and run code or give the code agent a task.", "repository file editor diff patch pull request review python typescript"],
  'work.workflows': ["Build step-by-step automations and watch each step run.", "visual automation builder nodes chain steps"],
  'work.activity': ["Check running and completed jobs.", "runs run history jobs live job status progress running"],
  'work.artifacts': ["Find, preview and download saved work.", "artifacts outputs files download generated exports saved results"],
  'work.security': ["Review approved sites, findings and reports.", "pentest allowlist findings defensive security report audit evidence"],
  'work.engineering': ["Plan a build and review each stage.", "pipeline spec grill subagent question design build plan implementation stages"],
  'work.calendar': ["Manage events, reminders and calendar files.", "import export ics meeting event reminder agenda"],
  'work.email': ["Review your inbox and draft replies. You approve each send.", "triage mail draft reply inbox"],
  'work.automations': ["Schedule briefings, messages and backups.", "automation schedule cron trigger briefing backup scheduled daily digest recurring reminders"],
  'work.night': ["Set limits for overnight jobs and review the morning report.", "night overnight sleep queue morning report suggestions caps budget background tasks"],
  'work.devqa': ["Starters, writing checks, security review and service health.", "dev qa developer testing webhook folders unit tests diagnostics service status"],
  'create.documents': ["Create documents, spreadsheets and slides.", "write export PDF Word Excel PowerPoint presentation slide deck report spreadsheet text editor docx xlsx pptx"],
  'create.writing': ["Edit text, change tone and build citations.", "writing studio rewrite proofread proofreading grammar edit text tone citations"],
  'create.motion': ["Plan scenes and review storyboard frames.", "motion explainers animation scene storyboard"],
  'create.diagrams': ["Draw and check flowcharts and diagrams.", "import export architecture diagram flow chart flowchart mermaid"],
  'create.image': ["Generate, edit or enlarge an image.", "vary repaint style presets photo editor generate picture upscale resize"],
  'create.voice': ["Read text aloud and turn speech into text.", "text to speech dictation transcription speak read aloud tts"],
  'create.design': ["Describe a page and refine its live preview.", "generate website landing page web design prototype live preview"],
  'create.poster': ["Arrange text and images, then export a PNG.", "poster canvas design flyer social image make shapes pictures download banner thumbnail"],
  'create.media': ["Create videos, music, voice-overs and transcripts.", "media jobs audio video track transcript narration voice over"],
  'create.studio': ["Chain image, audio and design steps into one job.", "pipeline studio stages workflow media multiple steps"],
  'create.data': ["Clean, analyze and chart spreadsheet data.", "analyse explore csv chart graph clean table"],
  'knowledge.files': ["Search and inspect uploaded documents.", "uploaded files search documents pdf"],
  'knowledge.research': ["Start a research report and browse research jobs, sources and cited notes.", "web search references cited sources report"],
  'knowledge.projects': ["Organize project instructions, conversations and files.", "project workspace context instructions"],
  'settings.models': ["Browse connected providers and model capabilities.", "local model memory fit ollama provider vision"],
  'library.skills': ["Browse skills Sangam can learn, with safety checks first.", "agent skill packs"],
  'library.mcp': ["Connect extra tools your agents can use (MCP).", "mcp servers tools connect integrations tool"],
  'library.extensions': ["Extra tools and services Sangam can use — status only, managed in Settings → Features.", "integration status"],
  'library.templates': ["Starter templates for documents and prompts.", "prompt templates starters"],
  'library.reference': ["Reference entries for tool servers and AI patterns.", "reference catalogue patterns"],
};
