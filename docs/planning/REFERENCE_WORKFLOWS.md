# From references to tasks

In Work or Create, choose **Task guides** and pick a task. Each button opens
the named Sangam tool. A checkmark records the user's decision. Opening a
tool does not submit a prompt, run a job, send a message or mark a step done.
Closing the tab or reloading clears unsaved progress. **Save to Tasks**
copies only the guide title, numbered instructions, tool IDs and checkmarks.
Continue in **Tasks** to change statuses or add follow-ups. **Start over**
resets the local checklist. Neither action transfers drafts or starts a run.

Numbers refer to [the source list](ALL_GIVEN_LINKS.md). These groupings use
the repository's existing [project reviews](requirements/REQ-A-GIVEN-PROJECTS.md)
and follow-up assessments. They record the part of each idea used or set
aside. A guide links existing capabilities. It does not ship the upstream
application or claim feature parity.

## Desktop preview workflow

The landing-page workflow uses the existing design rules from references
5, 94 and 103. Both panels share Sangam’s type, surface and spacing tokens.
A reader can open the HTML demo or preview a chat example. A developer
can inspect the exact source and save a copy to edit in Documents.
No external code or assets are required for the demo.

## Work

| Guide | Source numbers | Decision |
| --- | --- | --- |
| Plan a project | 1, 3, 31, 33, 35, 45 | Put project material before a single next action and a reminder. |
| Choose a local model | 12, 13, 32, 69, 90, 127 | Check memory fit, compare a sample, then explicitly select a model. No model downloads or automatic routing. |
| Review a code change | 4, 9, 17, 18, 39, 40, 49, 50, 51, 52, 59, 66, 123 | Write a failing example, inspect changes and record verification. The browser tests cover a missing match and draft retention. |
| Design a software feature | 14, 19, 56, 58, 84 | Keep constraints, the failure path and implementation review together. |
| Delegate a task | 6, 21, 38, 42, 53, 62, 63, 101 | Separate responsibilities from approval. Repeated sources share one guide. |
| Check a background job | 27, 46, 73, 81, 83 | Separate progress, run history and saved output. Only use the run-history idea. |
| Set up a recurring task | 24, 26, 44, 115, 116 | Try a sample before scheduling and review the first run. Includes the separate OpenUltron link alongside #115. |
| Limit overnight work | 112 | Set limits and inspect the outcome before scheduling more work. |
| Test a prompt | 37, 75 | Compare one changed instruction at a time. |
| Review an integration | 10, 41, 68, 80, 108, 109 | Check for an existing equivalent before granting a server access. |
| Prepare a research brief | 7, 25, 64, 65, 82, 87, 88, 125, 126 | Inspect inputs, check text and sources, then draft. No new browser engine or external crawling. |
| Write a follow-up email | Sangam | Prepare the reply, review its recipient and add a reminder separately. |
| Check a security report | 30, 61, 72, 124, 128 | Existing defensive reports only. Distinguish evidence, remediation and verification. |
| Build a reusable assistant | 47, 97 | Review access and test the assistant on a single example. |

## Create

| Guide | Source numbers | Decision |
| --- | --- | --- |
| Make a presentation | 8, 113 | Outline the explanation before creating and exporting slides. |
| Turn a spreadsheet into a report | Sangam | Compare the chart with the source data. |
| Design a landing page | 5, 57, 94, 103, 120 | Move from content to live preview and a narrow-width check. |
| Create a poster | 22, 85, 89, 95, 99, 106 | Separate image editing from layout and export. No third-party assets. |
| Make a narrated video | 23, 74, 111 | Check the storyboard, narration and timing separately. |
| Turn speech into notes | 11, 48, 98 | Review the transcript before saving. Voice cloning stays outside the guide. |
| Explain a process | 15, 36, 71 | Start with a visual path, check the connections and explain them in words. |
| Plan a media workflow | 79 | Check each input and inspect output after the run. |
| Write a cited article | 2, 70, 114 | Verify a claim against the original source before exporting. |

## Engineering and scope

| Area | Source numbers | Decision |
| --- | --- | --- |
| Interaction design | 28, 29, 92, 93, 96, 117, 118, 119, 121 | Use the existing colour and spacing tokens, native controls, a loading state and keyboard navigation. Check small screens and both themes. |
| Engineering checks | 67, 110, 122 | Measure the existing implementation, migrate a small piece and replay the same searches. Keep the browser package independent of build tools. |
| Collection post | 100 | Source list only. Its five links are covered individually under 101 to 105. |
| Outside this web change | 16, 20, 34, 43, 54, 55, 60, 76, 77, 78, 86, 91, 102, 104, 105, 107 | No OS changes, telemetry, virtual machines, simulation engines, native desktop control, graph enrichment, inference engines, UI generators, deployment services, offensive tooling or safety bypasses. |

The chat and coding references (ChatGPT, Claude, Codex and Muse) inform
the return path. Opening an existing editor focuses its tab and keeps the
draft. Search stays in the current directory. Escape returns focus from
a result or a guide to its initiating control.
