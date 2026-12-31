<div align="center">

<img src="docs/header.webp" alt="Sangam — All-in-one AI workspace" width="100%" />

**One app. Every model. Every task. Your tabs.**

Sangam is a local-first, all-in-one workspace for one person.

Chat, agents, code, research, documents, design, voice, images,
calendar, email, automations and everyday tools live in one calm
interface, on your own computer.

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

</div>

---

## What Sangam is

The idea is simple: **install only Sangam, use everything.**

- It runs on your computer first. Your account, chats, files and
  settings stay with you.
- You can use a free local model, your own provider keys, or
  **no model at all**. The non-AI tools stay useful on a weak
  laptop with no money spent and no key added.
- You can tell Sangam what you want in plain words, and it does
  the work inside Sangam — visibly, step by step, with undo.
- Sangam also tells you: it reports what it finished, reminds
  you, and warns you when something needs your decision.
- Plain language comes first. Developer depth is one click deeper,
  never in your face.

Sangam is built for a single person, not a team. That choice keeps
it simple: one owner, one account on this computer, your phone
linked by QR code when you want it.

> **Honest note, before anything else:** Sangam is not claimed
> perfect. The full, dated state — counts, open checks, and what
> still needs proof on a real Windows laptop — is in
> [Honest state](#honest-state) below. Nothing in this README
> should be read as "everything is finished."

---

## How to start

You need **Python 3.11–3.14** and a modern browser.
No API key is needed to open Sangam or use the no-AI tools.

Get the code on the `development` branch:

```bash
git clone -b development https://github.com/keshria-hacker/sangam.git
cd sangam
```

### Windows — in your browser

1. Install Python 3.11–3.14 from
   [python.org](https://www.python.org/downloads/).
   During install, tick **"Add python.exe to PATH"**.
2. Open the Sangam folder and double-click **`start.bat`**.
3. Keep that black window open while you use Sangam.
   Your browser opens by itself when Sangam is ready.

The first start takes longer: Sangam sets up its own Python
environment (`venv`) and installs its packages. Later starts
are much quicker.

### Linux and macOS — in your browser

```bash
./start.sh
```

`start.sh` finds a supported Python (3.11–3.14) for you, sets
Sangam up the same way, and opens your browser when ready.
Keep that terminal open while you use Sangam.

You can also run `python start.py` directly on any system
where `python` is a supported version.

### Addresses and ports

| Service | Address |
|---|---|
| Sangam app | `http://127.0.0.1:5500` |
| Backend API | `http://127.0.0.1:8001` |
| API docs | `http://127.0.0.1:8001/docs` |

These addresses are on your own computer only. Sangam is not
put on the internet by starting it.

### Stop Sangam

- In the `start.bat` window or terminal, press **`Ctrl+C`**.
- Closing the browser tab does not stop Sangam; the window
  or terminal is the switch.
- Starting Sangam again while it is already running does not
  restart it or end your chat — it reuses the running copy.

### After updating Sangam

- Press **`Ctrl+Shift+R`** once in the Sangam browser tab.
  This forces the browser to load the new page instead of an
  old saved copy.
- Keep your **`SangamData`** folder and **`.env`** file.
  They hold your data and your key that protects stored
  provider keys. Updating the program must never delete them.

---

## Your first five minutes

1. **Welcome.** The first screen is a calm welcome page.
   Tap **Begin**.
2. **Your account.** Create your local account. It lives only
   on this computer — there is no Sangam cloud account.
3. **Overview.** You land on your home view: your day, your
   work, and quick ways into every tool.
4. **Try it with no model.** In chat, type `10 + 5` or
   `open calendar`. Sangam handles plain commands like these
   itself, even with no model connected.
5. **Add a model when you are ready** — see the next section.
   Everything else already works without one.

---

## Add a model

Sangam works with local models and with cloud providers.
You choose; Sangam does not force one.

### Free local model — Ollama

1. Install [Ollama](https://ollama.com).
2. Pull a small model, for example:

   ```bash
   ollama pull qwen2.5:0.5b
   ```

3. In Sangam, open **Settings → Models** and pick the local
   model. Small models are fast but simple; bigger models
   answer better and need a stronger computer. Sangam says
   this plainly instead of pretending a tiny model is a big one.

A local model runs on your computer. Your chats with it do not
leave your computer.

### Cloud provider key

Open **Settings → Provider API Keys** and paste your own key
there yourself. **Never send a key in chat, email, or a file
you share.**

Supported providers:

- OpenAI
- Anthropic
- Gemini
- Groq
- OpenRouter
- DeepSeek
- Mistral
- NVIDIA
- Together

Keys you save are encrypted on your computer (see
[Safety](#safety)). A provider only sees what you send to
that provider's model.

### Auto, budget, and one Sangam key

- **Auto** — let Sangam pick a suitable model from the ones
  you have connected, instead of choosing every time.
- **Budget** — set a spending limit for provider use, so a
  long task cannot quietly spend more than you allowed.
- **Gateway key** — Sangam can give your other tools one
  Sangam key, so they call your connected models through
  Sangam, under your budget and your rules, instead of each
  tool holding your provider keys.

---

## Link your phone (QR code)

1. Put your phone and computer on the **same Wi-Fi**.
2. In Sangam, open **Settings → Devices** → **Link your phone**.
3. The first time, turning phone linking on needs **one restart**
   of Sangam. Sangam tells you this plainly.
4. Scan the QR code with your phone and approve the phone
   in Sangam.

QR pairing has worked on a real phone (first success
2026-12-16). A full mobile quality and speed retest is still
owed, so mobile is not claimed finished.

A linked phone gets a limited scope. It cannot mint new
credentials or act as the full account.

---

## Desktop app (Windows)

Sangam can also open in **its own window**, like other desktop
apps. The browser does not open. A small splash window shows
first while Sangam starts; the main window appears only when
Sangam is ready, so you never stare at a blank white window.
(The splash paint itself still needs its proof on a real
Windows laptop — see the Windows-unproven label below.)

### Build it — one line

Open a terminal in the Sangam folder and run:

```text
desktop\build-desktop.bat
```

- Needs **Python 3.11 or 3.12** and about **4 GB** of free disk.
- The first build downloads packages, so it needs internet and
  takes a while.
- When it finishes, your app is `dist\Sangam\Sangam.exe`.
  Double-click it and Sangam opens in its own window.
- The window stays open at the end, success or failure, so you
  can read the result. The full log is saved as
  **`desktop-build.log`** in the Sangam folder.

The `.exe` must be built on Windows; it cannot be built on
Linux or macOS and copied over. No ready-made `.exe` is faked.

The window uses Microsoft's **WebView2** runtime. Windows 11
includes it, and Windows 10 usually has it through Edge, but
not always. If it is missing, Sangam and the installer say so
plainly; Microsoft's free WebView2 Runtime installer is the
one extra step.

> **Windows-unproven label:** the desktop build and installer
> are tested by contract tests and by frozen-app proof on
> Linux, and the owner confirmed the desktop app and chat
> working on 2026-12-20. The full Windows flow — build,
> install, Windows Search finds Sangam, update keeps data,
> uninstall keeps data, taskbar and microphone behaviour —
> still needs its proof run on a real Windows laptop.
> Treat this section as the expected flow, not a proved one.

### Install it like other apps

After building, double-click:

```text
desktop\install\install-sangam.bat
```

- Installs for your Windows user only. No admin rights needed.
- Adds a **Start menu** shortcut, a **Desktop** shortcut when
  Windows allows one, and an entry in
  **Windows Settings → Apps**.
- Press the Windows key, type **Sangam**, and Windows Search
  finds it.
- **Updating:** close Sangam, build the new version, run the
  installer again. Your `SangamData` and `.env` are kept —
  the installer never overwrites or deletes those two.
- **Uninstalling:** use Windows Settings → Apps, or
  `uninstall-sangam.bat` in the install folder. Uninstall
  removes the program and shortcuts but **keeps your data**
  unless you clearly choose to delete it.

Full guide: [desktop/README.md](desktop/README.md)

---

## Docker

Docker is an option for people who already use it.
**Create your `.env` file first** — Docker will not start
Sangam correctly without it.

```bash
cp .env.example .env
```

Then edit `.env`:

- Set a real `MASTER_KEY`. The example file shows the one
  command that generates one.
- Remove or replace every placeholder key. Add only the
  provider keys you actually use — or none.

Then start the single-container version (app + backend):

```bash
docker compose -f docker-compose.all.yml up -d
```

Open `http://127.0.0.1:5500`. Stop it with:

```bash
docker compose -f docker-compose.all.yml down
```

Never commit or share your `.env` file.

---

## What Sangam can do

Every feature below carries an honest tag:

- **[Works without AI]** — no model, no key, no internet needed.
- **[Needs a model]** — a local model or a provider model.
- **[Needs a key or engine]** — a provider key, or an extra
  engine/service you connect yourself.
- **[Parked]** — decided, recorded, and deliberately not built
  or not shipped yet. Sangam labels these honestly in the app
  instead of faking them.

The full capability map, with evidence, is in
[docs/ALL_IN_ONE_COVERAGE.md](docs/ALL_IN_ONE_COVERAGE.md).

### Welcome, account, and Overview

- **Welcome** — a pure, calm welcome first: artwork, a daily
  shloka, and a Namaste greeting, sized for desktop and phone.
  Click to continue. **[Works without AI]**
- **Account** — a local account on this computer only.
  Sign in, sign out, and your work stays yours.
  **[Works without AI]**
- **Overview** — your home: today, recent work, reminders,
  and one clear way into every area of Sangam.
  **[Works without AI]**
- **Tabs** — work in tabs inside Sangam, like a browser, with
  a clean tab row. Removed destinations always keep a working
  path somewhere you can find. **[Works without AI]**

### Desktop sidebars

Pause the pointer at the left edge for chats or the right edge for
artifacts. Move back to your work to dismiss a hover panel. The buttons
at the ends of the tab strip work with a mouse or keyboard. To turn off
automatic opening, search Settings for **Sidebar controls** and choose
**Button only**. Right-to-left layouts mirror the two edges.

Try **Artifacts → HTML demo** and click **Add one**. **View source**
shows the code. In a chat reply, choose **Preview** on an HTML code
block to try it without saving. **Save and edit** creates an HTML page
in Documents. Return to Chat to keep writing. In Documents, **Preview
draft** shows the current text without saving changes.

### Chat

- **Streaming replies** — answers appear word by word,
  directly on the background. No white box, no black box.
  **[Needs a model]**
- **Thinking, shown honestly** — expand Thinking to see the
  real steps Sangam is taking: what it opened, searched, or
  ran. Never fake reasoning dressed up as thought.
  **[Needs a model]**
- **Your draft is never lost** — if a send fails or the page
  reloads, your typed words are still there. The box clears
  only after a successful send. **[Works without AI]**
- **Plain commands** — sums, opening tools, and other direct
  commands are handled by Sangam itself, model or no model.
  **[Works without AI]**
- **Voice dictation** — tap the visible mic beside Send,
  speak, and your words become English text you can edit
  before sending. **[Needs a key or engine]** for the speech
  engine you connect; the mic and text box always work.
- **Speak replies** — Sangam can read an answer aloud.
  **[Needs a key or engine]**
- **Real-time voice conversation** — **[Parked]** in part:
  requirement SG-0676 stays Partial until a live real-time
  voice engine is proved. Dictation is the shipped path.
- **Wake word** — **[Parked]**: proved in a lab, **not shipped**.
  Sangam does not pretend to listen for one.

### Models

In the model catalogue, combine part of the name with a capability such as
`vision` or `tools`. For local models, **Fits this computer** shows models
estimated to fit in memory. It leaves the current chat model unchanged.

- **Ollama local models** — free, private, on your computer.
  Quality depends on the model size your computer can run.
  **[Needs a model]**
- **Providers** — OpenAI, Anthropic, Gemini, Groq, OpenRouter,
  DeepSeek, Mistral, NVIDIA, and Together, with your own keys.
  **[Needs a key or engine]**
- **Auto** — Sangam picks a suitable connected model for the
  task. **[Needs a model]**
- **Budget** — a spending ceiling for provider use, checked
  before work runs away with your money.
  **[Works without AI]** to set; it guards model use.
- **Gateway key** — one Sangam key for your other tools,
  under your budget and rules. **[Needs a model]** behind it.
- **Honest labels** — a council of "three lenses" is one model
  looking three ways, and Sangam says exactly that. Small
  local models are labelled small. Nothing is dressed up.

### Jarvis — tell Sangam, and Sangam tells you

Jarvis is the heart of Sangam: one place where you say what
you want, and Sangam does it anywhere inside Sangam.

- **Tell it anything** — "make a poster", "open my notes and
  summarise them", "build this page", "remind me tomorrow".
  It opens the right tab, does the work where you can see it,
  and reports back. **[Needs a model]** for open-ended asks;
  plain commands work without one.
- **Approvals** — delete, publish, spend, and send always ask
  first. There is no "always allow" for those. You see what
  will happen before you say yes. **[Works without AI]**
- **Undo** — agent actions are visible in Activity and can be
  undone where undo is possible. **[Works without AI]**
- **Sangam tells you** — it reports finished work, reminds
  you of what is due, and warns you early instead of failing
  silently. **[Works without AI]** for reminders and reports.
- **Night work** — Sangam can prepare work overnight within
  the limits and approvals you set, then report in the
  morning. Anything that needs a yes waits for you.
  **[Needs a model]** for the work itself.

### Work

Open **Work → Task guides → Review a code change** for a checklist.
Choose a tool beside a step to open it. Return to Work and check off
the step yourself. Choose **Save to Tasks** to keep a copy of the steps
and checkmarks as a new goal. Use **Open in Tasks** to continue, open a
step’s tool or add follow-up tasks. **Start over** clears the guide and
leaves the saved goal alone. Unsaved checks last until you close Work or reload.
To jump straight to a tool, search for `pull request` or `scheduled backup`.
Use the arrow keys to move between results and Enter to open one.

- **Agents** — give an agent a goal; it plans, acts in the
  open, asks before risky steps, and shows its work.
  **[Needs a model]**
- **Code** — write, edit, and run code, with AI help or fully
  by hand. **[Works without AI]** by hand;
  **[Needs a model]** for AI help.
- **Workflows** — a plain-language automation builder:
  when this happens, do that. **[Works without AI]** to build
  and run your own; **[Needs a model]** for AI drafting.
- **Activity** — one honest record of what Sangam and its
  agents did, with undo where possible.
  **[Works without AI]**
- **Artifacts** — documents, pages, and results open in a
  side panel beside the chat, ready to edit and keep.
  **[Works without AI]**
- **Security, defensive only** — check your own system,
  test Sangam's own guardrails with red-team probes, and
  analyse suspicious material safely. Sangam does not build
  tools for harming others. **[Works without AI]** for checks;
  **[Needs a model]** for guided analysis.
- **Engineering** — planning, requirements, design notes,
  code review, and quality checks for building software
  properly. **[Works without AI]** for the records;
  **[Needs a model]** for AI review.
- **Calendar** — events and reminders, in Sangam and in
  Overview. **[Works without AI]**
- **Email** — read your inbox and draft replies with help.
  **Email never auto-sends.** You read every draft and press
  send yourself. **[Works without AI]** to read and write;
  **[Needs a model]** for AI drafts; connecting a mailbox
  **[Needs a key or engine]** (your mailbox settings).
- **Automations** — scheduled and triggered work you design.
  **AI-drafted automations are never auto-activated.** You
  review and switch them on yourself. A disabled automation
  stays disabled on every path, including restore.
  **[Works without AI]** to run; **[Needs a model]** to draft.
- **Night** — overnight preparation and reports, inside your
  approvals. **[Needs a model]**
- **Quality** — checks that keep answers and documents clean:
  plain formatting, no filler walls, and honest "not verified"
  labels where proof is missing. **[Works without AI]**

### Create

Try **Create → Task guides → Make a presentation** to move from an
outline to slides. The guide opens tools without sending your work
anywhere. You choose what to copy into each editor.

Most creating works with no AI at all. AI help is an extra,
never a gate.

- **Documents** — write and edit documents, export and share
  files. **[Works without AI]**; AI drafting
  **[Needs a model]**.
- **Sheets** — spreadsheets with formulas and tidy tables.
  **[Works without AI]**
- **Slides** — presentations you build slide by slide.
  **[Works without AI]**; AI outlines **[Needs a model]**.
- **Diagrams** — flowcharts and diagrams from plain text or
  by hand. **[Works without AI]**
- **Image** — edit and design images by hand
  **[Works without AI]**; generating images
  **[Needs a key or engine]**.
- **Voice** — dictation to text and spoken replies.
  **[Needs a key or engine]**. Voice cloning is
  **[Parked]** — it waits for the owner's explicit decision.
- **Design** — layouts, colours, and type for your pages and
  documents. **[Works without AI]**
- **Poster** — posters and social images from templates and
  your own words. **[Works without AI]**; AI artwork
  **[Needs a key or engine]**.
- **Video and audio** — work with your video and audio files:
  organise, trim, transcribe, and prepare them.
  **[Works without AI]** for file work; transcription and
  generation **[Needs a key or engine]**. Generating video
  from nothing is not built and is not claimed.
- **Data** — tables, charts, and simple analysis of your
  numbers. **[Works without AI]**; AI explanation
  **[Needs a model]**.

### Knowledge

- **Files** — your files live in Sangam, organised and
  searchable. **[Works without AI]**
- **Research with citations** — deep-research reports where
  claims carry their sources. Uncited claims are refused,
  not presented as fact. **[Needs a model]** and web access.
- **Projects** — group chats, files, and work by project.
  **[Works without AI]**
- **Memory** — Sangam remembers what you ask it to remember,
  scoped to you, and you can inspect it.
  **[Works without AI]** to store and view.
- **Notebooks** — notes that can hold text, results, and
  working material together. **[Works without AI]**
- **Learn** — study tools: explain, practise, and revise a
  topic step by step. **[Works without AI]** for your notes
  and cards; **[Needs a model]** for tutoring.
- **Search your knowledge (RAG)** — ask questions over your
  own files and get answers grounded in them, with sources.
  **[Needs a model]** for answers; indexing your files works
  locally. **[Works without AI]** for plain file search.

### Library

- **Skills** — ready-made abilities Sangam can use, each one
  inspectable before it runs. **[Works without AI]** to browse;
  a skill may **[Needs a model]** when it runs.
- **MCP** — connect external tools through the Model Context
  Protocol. Untrusted tool definitions are checked, not
  trusted blindly. **[Needs a key or engine]** for the server
  you connect.
- **Extensions** — add abilities through a defined contract.
  See [docs/extensions/CONTRACT.md](docs/extensions/CONTRACT.md).
  **[Works without AI]** to install and manage.
- **Prompts** — a library of prompts you can reuse and edit.
  **[Works without AI]**
- **Reference** — the reference projects and links Sangam was
  built from are recorded and credited, with their names and
  branding kept out of Sangam itself. See
  [docs/planning/ALL_GIVEN_LINKS.md](docs/planning/ALL_GIVEN_LINKS.md).
  **[Works without AI]**

### Everyday tools, tasks, goals, budgets

- **Everyday no-AI tools** — calculator, timers, converters,
  notes, and other small tools that just work offline.
  **[Works without AI]**
- **Tasks** — your to-do list, with due dates and reminders.
  **[Works without AI]**
- **Goals** — longer aims, tracked over time, with progress
  you can see. **[Works without AI]**
- **Budgets** — plan and watch everyday spending, separate
  from the model-spending budget in Settings.
  **[Works without AI]**

### Phone, themes, and your data

- **Phone by QR** — link your phone on the same Wi-Fi and use
  Sangam there, with a limited, safe scope.
  **[Works without AI]**
- **Themes** — light paper theme by default, dark and custom
  themes, artwork choices including the Devotional welcome.
  The theme reaches every corner, including the desktop
  window frame. **[Works without AI]**
- **Design your Sangam** — one calm place for theme, artwork,
  layout, and type. Make it yours without breaking it.
  **[Works without AI]**
- **Your data and backup** — your data lives in `SangamData`
  with your `.env` beside it. Back both up together; restore
  brings your work back, and restored automations come back
  quarantined, never silently live. **[Works without AI]**

---

## Safety

In plain words:

- **Local first.** Your account, data, and settings live on
  your computer. Sangam does not upload them by itself.
- **Keys stay protected.** Provider keys you save in Settings
  are encrypted on your computer. Paste keys there yourself;
  never send a key in chat.
- **Nothing dangerous is automatic.** Email never auto-sends.
  AI-drafted automations never auto-activate. Delete, publish,
  spend, and send always ask you first — there is no
  "always allow" for those.
- **You can see and undo.** Agent work shows in Activity,
  step by step, with undo where undo is possible.
- **Your phone is limited.** A QR-linked phone cannot mint
  credentials or act as your full account.
- **Do not expose Sangam to the public internet** without
  reading the deployment notes first. Sangam is built for
  your computer and your home network.

Full policy, including how to report a security problem
privately: [SECURITY.md](SECURITY.md)

---

## Honest state

This box is the truth as recorded. It is updated when evidence
changes, and it never claims more than the evidence shows.

> **Version 1.0.0 — not perfect, and never claimed perfect.**
>
> - **Requirements:** 729 Implemented / 4 Partially implemented /
>   0 Not implemented, of **733**.
> - **The 4 Partial requirements stay Partial, honestly:**
>   SG-0095 (Partial by re-decision), SG-0184 and SG-0189
>   (need live-provider runs), and SG-0676 (needs a live
>   real-time voice engine).
> - **Wake word:** proved in a lab, **not shipped**.
> - **Companion count:** a second, stricter count reads
>   726 Implemented / 4 Partially / 3 Not Verified.
> - **Requirement registry:** **1,132 rows** in total —
>   733 core requirements + 122 given entries + 240 big-app
>   and other requirements + 37 programme and safety rows
>   (registry as built; given entries #123, #124 and #125 arrived
>   2026-12-27, after the registry and recount).
>   See [docs/planning/REQUIREMENT_REGISTRY.md](docs/planning/REQUIREMENT_REGISTRY.md).
> - **The 125 given entries** (119 URL rows, 118 unique URLs,
>   6 name-only — never "125 unique projects"). The first 122
>   were recounted 2026-12-23 at freeze `84258f4a`: have 15,
>   partial 84, missing 5, flagged 7, not-required 5,
>   unverified 6 — quotable only with that date and freeze;
>   entries #123, #124 and #125 (given 2026-12-27) are
>   post-recount; #124 was adapted defensive-only and #125
>   legitimate-browser-mechanisms-only (no anti-detect/stealth;
>   see SECURITY.md).
> - **Latest local gate:** Gate R6, 2026-12-25, local run —
>   14,383 collected / 14,270 passed / 0 failed / 113 skipped.
>   These are **reconciled shards, not one single green run**,
>   and the gate is not claimed passed.
> - **Windows proof is still owed.** The desktop build,
>   installer, Windows Search, taskbar, microphone, real
>   providers, and phone quality need their proof on the
>   owner's real Windows laptop and phone. That retest is
>   the real proof — local numbers alone never are.

> - **2026-12-26, local only:** the owner's 14 screenshot
>   defects and four refine lanes (chat, top bar/tabs,
>   Settings, speed/accessibility) are fixed and merged
>   locally, and the CI failures on the pushed branch are
>   fixed locally — CI is not green until GitHub reruns,
>   and nothing here is pushed or merged without the
>   owner's fresh word.
>
Live detail, kept current:
[docs/planning/CURRENT_STATE.md](docs/planning/CURRENT_STATE.md)
and [docs/TEST_EVIDENCE.md](docs/TEST_EVIDENCE.md).

---

## Troubleshooting

**"Python is not recognised", or the Microsoft Store opens.**

That is the Microsoft Store stub, not real Python. Install
Python 3.11–3.14 from python.org and tick
**"Add python.exe to PATH"**, then double-click `start.bat`
again. `start.bat` already looks for a real Python first and
refuses the stub; if it still cannot find one, it says so
plainly and changes nothing.

**"Port 5500 / 8001 is already in use."**

Another program is using Sangam's port. Close that program,
or close an old Sangam window you forgot, then start again.
Sangam will not kill your other programs to take a port.

**The browser did not open.**

Sangam may still be starting — the first start installs
packages and takes longer. Wait for the ready message in the
window, then open `http://127.0.0.1:5500` yourself.
If the window shows an error, that message says why.

**The page looks old or broken after an update.**

Press `Ctrl+Shift+R` once in the Sangam tab. This loads the
new page instead of the browser's saved copy.

**The desktop build failed.**

Read the message in the build window first — it says what
happened and what to do next. The full log is
`desktop-build.log` in the Sangam folder; send that file if
you need help. Common causes: Python is not 3.11/3.12, less
than about 4 GB of free disk, or no internet for the first
build's downloads. A build refused before it started (for
example a misspelled option) writes no new log — the window
message is the whole story.

**Sangam says its environment may be damaged.**

Delete the `venv` folder inside the Sangam folder and start
again. Sangam rebuilds it. Your `SangamData` and `.env` are
separate and are not touched.

**I updated and my data seems gone.**

Check that `SangamData` and `.env` from your old copy are
beside the new program, together. They are your data and the
key that protects it. The installer and the build scripts
keep both for you; a manual copy must keep both too.

---

## Testing

Tests use temporary data only and refuse to touch your real
data. Backend tests run through the isolated runner, which
copies the project into a scratch folder first.

**Always use a fresh, unique scratch folder for every run.**
Never reuse an old scratch folder, and never point two runs
at the same one.

Linux / macOS, from the Sangam folder:

```bash
venv/bin/python scripts/run_isolated_tests.py \
  --cached-embeddings \
  --scratch-dir /tmp/sangam-test-scratch-$(date +%Y%m%d-%H%M%S) \
  -- tests -q
```

Windows, from the Sangam folder (PowerShell):

```powershell
venv\Scripts\python.exe scripts\run_isolated_tests.py `
  --cached-embeddings `
  --scratch-dir "$env:TEMP\sangam-test-scratch-$(Get-Date -Format yyyyMMdd-HHmmss)" `
  -- tests -q
```

Notes for people working on Sangam:

- Stage new files in git before an isolated run; the runner
  copies tracked files only.
- Test the built/frozen app's first open and main journeys
  before any "ready" claim. Passing unit tests alone have
  hidden a broken first experience before.
- Recorded evidence lives in
  [docs/TEST_EVIDENCE.md](docs/TEST_EVIDENCE.md).

---

## Learn more

| You want | Read |
|---|---|
| Everything Sangam can do, with evidence | [docs/ALL_IN_ONE_COVERAGE.md](docs/ALL_IN_ONE_COVERAGE.md) |
| Current state and next steps | [docs/planning/CURRENT_STATE.md](docs/planning/CURRENT_STATE.md) |
| All documentation, mapped | [docs/README.md](docs/README.md) |
| Run and operate Sangam | [docs/OPERATOR_RUNBOOK.md](docs/OPERATOR_RUNBOOK.md) |
| Desktop app build and install | [desktop/README.md](desktop/README.md) |
| How Sangam is built | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Design and themes | [DESIGN.md](DESIGN.md) |
| Requirements | [docs/planning/requirements/README.md](docs/planning/requirements/README.md) |
| Requirement registry (1,132 rows) | [docs/planning/REQUIREMENT_REGISTRY.md](docs/planning/REQUIREMENT_REGISTRY.md) |
| User journeys | [docs/planning/EPICS.md](docs/planning/EPICS.md) |
| All 125 given entries | [docs/planning/ALL_GIVEN_LINKS.md](docs/planning/ALL_GIVEN_LINKS.md) |
| Feature-by-feature status | [docs/planning/FEATURE_TRACEABILITY.json](docs/planning/FEATURE_TRACEABILITY.json) |
| Test evidence | [docs/TEST_EVIDENCE.md](docs/TEST_EVIDENCE.md) |
| Security | [SECURITY.md](SECURITY.md) |
| Changes | [CHANGELOG.md](CHANGELOG.md) |
| Working on Sangam (agents) | [AGENTS.md](AGENTS.md) |

---

## Repository layout:

```text
start.py / start.bat / start.sh   one-command launcher
desktop/                          desktop app (own window, Windows build)
mainfiles/backend/                FastAPI backend
mainfiles/frontend/               vanilla-JS frontend (no build step)
mainfiles/config/                 provider config + skill packs
tests/                            test suite
scripts/                          verification and maintenance scripts
docs/                             documentation (start: docs/README.md)
ARCHITECTURE.md                   system design
DESIGN.md                         visual language
```

Runtime data (`.env`, database, uploads, `SangamData/`) is
never in git and must never be committed.

---

## License and credits

Sangam is MIT licensed — see [LICENSE](LICENSE).

Reference projects that Sangam learned from are credited in
[THIRD_PARTY_CREDITS.md](THIRD_PARTY_CREDITS.md) and
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), with the
per-entry record in
[docs/planning/ALL_GIVEN_LINKS.md](docs/planning/ALL_GIVEN_LINKS.md).
Their names and branding do not appear inside Sangam.
Runtime libraries keep their own upstream licenses; see
[NOTICE](NOTICE).

<div align="center">

**Sangam — One app. Every model. Every task. Your tabs.**

</div>
