# Sangam changelog

## Unreleased

### Release checks

- The browser release command and CI job cover streaming, workspace restoration, tabs, attachments and provider switching. Failed or skipped checks fail the gate.
- Chat has reviewed visual baselines at desktop, tablet and mobile widths in dark, light and high contrast.
- The sign-in screen keeps the saved session through temporary startup errors and offers keyboard retry. A session that the server rejects still returns to sign-in.

### Model discovery, Chat and History

- OpenRouter uses advertised Tune controls. Ollama reads installed-model metadata and supports a native chart tool round.
- DeepSeek Flash and Pro publish their thinking and generation limits in Tune. Chat reserves reply space for the selected thinking mode.
- DeepSeek Flash can describe uploaded images. Earlier image attachments stay scoped to compatible conversations with the same provider.
- Model lists retain earlier entries after an incomplete provider refresh and label them Last listed.
- Local and hosted model lists refresh concurrently. Mistral uses published context limits and hides archived and non-chat entries.
- Mistral Small 4, Medium 3.5 and Large 4 use their model-specific Tune controls and stream native thinking and reply text. At temperature zero, top-p uses 1 or Auto.
- Groq GPT-OSS 20B and 120B use model-specific Tune controls and native text replies. Usage comes from the provider stream.
- Chat no longer offers reasoning-effort choices for a model that only advertises reasoning without listing its effort levels, and the server drops any such unmapped effort before sending it to the provider, so Think is unavailable for those models instead of sending a made-up effort. Models with published effort choices are unaffected.
- Chat respects the reduced-motion preference (or the in-app reduce-motion setting) while a reply streams: the chat view jumps to the latest message instantly instead of smooth-scrolling, and scrolling up mid-reply is honoured immediately instead of being pulled back down.
- Agent and Council are only offered for models that support tool calling, and switching to a model that does not returns the composer to Chat; the server also refuses an Agent run for such a model before it starts. Tune in Agent and Council now states the fixed settings that actually run instead of saying the mode uses its own settings, and the Default max steps setting now controls how many tool steps an Agent run takes (up to 15).
- Chat explains when Think or Research is unavailable. Additional Chat supports keyboard commands for those modes and for opening Code while keeping its draft.
- Chat distinguishes a provider rate limit from an API quota or billing limit and shows a supplied retry delay. Compare also keeps upstream account details out of these messages.
- A browser run in flight can be cancelled from the Runs centre: the Cancel button stops the run after the current action, keeps the partial results and screenshots, and reports the run as cancelled while the run itself stays executed; a later browser run starts a fresh action list.
- Chat previews the data categories sent to the selected provider. A model change during routing keeps the draft and attachment.
- Tool selection uses the submitted message, and models can invoke only tools offered for the reply.
- Both Chat composers can restrict the next reply to available calculator and chart tools with web search controlled separately. Draft recovery, retry and regeneration keep both choices.
- History combines project, date, model, tag and source filters with retry for project choices.
- History keeps the last confirmed results when a refresh fails and offers a keyboard-accessible retry for both the main list and filtered searches.
- History can load older conversations in the main list, archives and filtered searches after the first 100 results.
- Streaming code keeps its selection and horizontal reading position. Final formatting preserves focus and scroll.
- The Settings reset-all confirm dialog now traps Tab focus inside it and returns focus to Reset all when it closes, whether dismissed or confirmed.
- Scrolling triggered from Agents, Automations, Knowledge, Library and Settings now jumps instantly instead of animating when reduced motion is preferred (system setting or the in-app reduce-motion setting); chat streaming scroll is unchanged.
- Design Studio announces a finished or failed design ("Design ready" / "Design failed: …") to screen readers, without announcing each step along the way.
- The Runs centre announces live-run changes to screen readers: a run that needs attention, finishes, fails, or is cancelled is announced once with its name and status, while routine list refreshes stay silent.
- Wide inline equations in rich replies scroll by keyboard at narrow widths and carry an equation-specific name, and each Copy LaTeX button names its own equation and copies that equation's source.
- Bar charts now match line charts: a Highlight bar control, a persistent highlighted bar, a spoken selection, and a data filter with a count announcement. Markdown tables whose first column is a label gain row headers; numeric or date-like first columns stay plain data. Compare and Analytics leaderboards mark their column and model headers.
- Mermaid flowchart diagrams now offer the same keyboard-accessible text view as saved flow diagrams: a "Read diagram" disclosure listing nodes (decision nodes marked) and labeled connections, in rich replies and in the Diagrams workspace, built from the same source as the preview so the two stay in sync. Other Mermaid diagram types keep the source view only.
- Citation excerpts are now keyboard-accessible everywhere they are rendered: the Inspector shows each cited excerpt behind a "Preview source" disclosure, and the Compare conversations dialog shows the differing citations' excerpts in the difference evidence; Chat, Research and Knowledge already exposed them, and a citation with no excerpt text shows no disclosure.
- At 200% zoom, Library, Research, Analytics, the Runs centre, Settings and Knowledge keep working without sideways scrolling, with their main controls reachable by keyboard; Knowledge graph labels that would run off the right edge now draw to the left of their node instead of being cut off.
- In the Library, arrow keys now switch sections as well as moving between them: the section whose tab receives focus is shown at once, since its content is already loaded. Work, Agents, Code Agent and Create keep the previous two-step behaviour (arrow to move, Enter or Space to open), because their sections load on demand and Create can ask before discarding an unsaved document.
- Web pages ingested into Knowledge, pages found by a deep crawl, notebook URL sources and files/webpages restored by a project import now belong to the account that created them: another account can no longer read, download or delete them, and the owner can delete an ingested page (which has no original file to remove) instead of hitting a cleanup error. Deleting a URL-ingested page also removes the owner's notebook sources that were backed by it, so no dangling source is left behind. Older ownerless uploads are unchanged and stay readable as before.
- Live hosted-provider acceptance now has an opt-in procedure instead of fixture-only claims: an audit document records per-requirement verdicts and grounded probe models for SG-0040–SG-0054, and an opt-in test harness can prove catalog, temperature-0, and reasoning-effort acceptance against a real provider when its key is provided. Nothing about Chat behaviour changes, and no live provider claim is made — acceptance stays blocked until a live account per provider is available.
- Streamed chart controls, source previews and tool details keep their state when the reply finishes. Tool activity shows each call's input and outcome.
- A streamed Thinking section now stays visible after the reply finishes, keeping its open or closed state, keyboard focus and its finalised tables and equations, instead of disappearing when the reply finalised. The Natural rewrite panel now formats its rewritten text the same way as a finished reply (row headers and scroll regions for tables, focusable scroll regions for wide equations), while the original reply stays unchanged. Reasoning is still shown only in the current session — it is not saved with the conversation, so a reload has no Thinking section to show.
- A Research cited report with long unbroken lines is now a focusable, named scroll region ("Scrollable cited report"): Tab reaches it from the opened report section and arrow keys scroll it at narrow widths, instead of the lines running past the viewport with no keyboard path to them.
- The Knowledge graph now offers a keyboard path: a "Read graph" disclosure under the graph lists every node and connection, with a button per node that selects it and opens its details and a button per connection that opens its provenance detail, and closing a detail returns focus to the button that opened it. The zoom buttons now have accessible names. The graph drawing itself is still mouse-only.
- The Analytics Activity chart now offers a keyboard path: a "Read activity" disclosure under the bars lists every day and its request count in a table, built from the same data as the bars and rebuilt with them on refresh, so the two stay in sync. The visual bars are unchanged.
- Inspector shows an interrupted reply’s status, keeps completed reply timing consistent after reload, and returns keyboard focus to the selected reply’s More button.
- Opted-in Usage shows observed Chat stream gaps and counts visible reply updates that take at least 16 ms.
- Usage counts delayed next-frame callbacks during visible Chat replies.
- Prompt actions share a compact keyboard-accessible More control. The composer resizes when a draft wraps in a narrower pane.
- Fenced Chat code opens as an editable Document with its original language. Conversation comparison moves keyboard focus to the first changed or added message.
- History validates and serializes saved replies in batches, reducing the data held at once for large conversations.
- Conversation comparison previews the first changed message's attachments and opens saved evidence in its own tab.
- New conversations and branches belong to the signed-in account, including project restores. New chat and message timestamps use their creation time.
- Chat saves tool-generated images with the reply and offers an attachment tab for reopening and downloading them.
- Saved conversations export as Markdown or portable JSON. JSON includes message roles, dates and attachment references.
- The command palette restores Sangam JSON transcripts in new private Chat tabs and preserves drafts in existing tabs.
- Chat opens saved files, images and audio in dedicated tabs that can sit beside Chat. Opted-in workspaces restore these tabs for the same account.
- Generated charts and source artifacts keep their original saved revision when reopened from a conversation or branch.
- Documents opens a saved revision read-only and compares its source with another saved revision.
- Documents History supports keyboard navigation. A source restore can be staged, undone and saved as a new version.
- The Inspector shows an account's last failed regeneration alongside the original saved reply.
- The Inspector also retains the latest failed first turn or follow-up. The failed prompt stays out of the saved conversation.
- Chat and Projects reopen the same saved reply document. Documents created from reply text or fenced code keep their edits and original revision across reloads and new conversation branches.
- Supported image and audio output from Chat saves scoped attachments that reopen and download from their own tabs. Branches share the same stored media.
- Chat offers image replies for eligible OpenRouter models and spoken WAV replies for OpenAI GPT Audio 1.5. Each reply requires an explicit format choice. Eligible OpenRouter models also accept pasted or uploaded reference images.
- Inspector displays an OpenRouter media reply's reported cost when the provider supplies it.
- Spoken replies can load a player beside their transcript. Chat also lets users correct an uploaded audio transcript before sending it.
- OpenAI GPT Audio 1.5 can receive an original PCM WAV after explicit confirmation. Sangam saves the reply and transcript without storing the source recording.
- Project conversation sharing previews the exact text-only snapshot before publication. Published links expire, and Privacy & Data lists active links and lets the owner revoke them.
- A saved message in an owned project can also publish a text-only snapshot with its own link and revoke control.
- Files and saved Chat attachments can download the original bytes of new owner-scoped uploads. Files can also delete an owned upload and retry incomplete storage or search cleanup.
- Projects previews affected items before deletion and requires the current project name. The owner's conversations stay private in History, original files remain available, and project plan items, source links and public links are removed.
- Settings imports preview the preferences that will change and require a fresh review when those preferences change elsewhere. Settings exports retain the existing JSON format.
- New saved memories are scoped to the account. Rolling summaries use the latest 20 messages, preserve newer saved changes and honor the conversation’s saved-memory setting.
- Closing a Chat tab during a submitted save asks whether to leave it running. A completed save keeps focus in the remaining workspace after close.
- Large conversation responses stream in bounded JSON chunks.
- Deleting a chat also removes your notebook sources that pointed at that chat, so they no longer show a stale "Chat not found" note in notebook retrieve; notebook sources another account added for the same chat are untouched.

### Workspace reliability

- Code and Design apply the signed-in account's approval preferences, including optional review before reading a local file. Pending agent and skill approvals belong to their originating account. Skill approvals keep the reviewed script and arguments.
- A change to a reviewed Skill script invalidates the prior approval, including after reinstalling a new version.
- Expired tool reviews close their own controls. Keyboard focus stays on a retry or moves to the decision result. New audit rows store argument field names and counts, and redact known credential patterns in decision reasons.
- Design can preview phone, tablet and desktop widths without reloading the prototype. The workspace stacks its controls and preview in narrow panes.
- Design reports missing preview files in the workspace and lets users retry by keyboard. A failed refresh keeps the last loaded preview visible.
- Sandboxed Design previews display linked local stylesheets, classic scripts and images, including image and font references inside stylesheets. They also work when the session cookie is unavailable. Download HTML saves the exact original file.
- Documents and Artifacts flow diagrams have a keyboard-accessible text view of their nodes and connections.
- Design restores the account's last completed preview, keeps preview files out of the browser cache and downloads the original HTML. A local frontend on a different port can open the signed-in preview after login.
- Generated Design projects belong to the account that created them: previews, downloads, and linked assets are served only to that account, and a Code Agent write or read of another account's design is denied. Designs created before ownership stay readable by any signed-in account until the first account claims one explicitly or generates into it, and the Design workspace says plainly when a design belongs to another account. A real claim is also recorded in the audit log (`design.claim`), so no design claim is silent; re-claiming your own design writes no second entry.
- A read-only inventory now reports how many legacy uploads, attachments, generated media and Design projects have a known, inferable or unknown owner, and a reversible migration plan is recorded for them; no historic file or record is changed by the inventory.
- Security allowlist, run and scope-check inputs show an unsaved-change indicator on their tab and warn before closing; a successful save clears only its own form, and a failed save keeps the typed text. A Media tab warns before closing while its job is still running after submission, and closing never cancels that job; a Workflows tab warns while a run request is in flight.
- A security browser run now stops when it hits a login, CAPTCHA, or access-denied page instead of carrying on: the run reports the barrier and hands off to the user, and the event is recorded in the run audit. It never tries to log in, bypass the challenge, or retry past it.
- A security browser run can now download authorized files: every navigate and download address is checked against the allowlist before anything runs, downloads are saved server-side under the run (25 MB per file, documents/images/audio only — no executables, scripts, or archives), and saved files are listed and served only to the account that owns the run.
- While a security browser run is in flight, the Runs centre shows a live badge and the latest browser screenshot, refreshed by its normal poll. The live view shows only that a browser run is running, which mode it is in, and screenshots as they appear — never the page text, typed text, or current address. Screenshots are visible only to the account that owns the run.
- A Media tab announces when a job succeeds, fails, or awaits approval, naming the job and its kind in both the status region and a toast, and a list refresh keeps keyboard focus on the same job.

- Artifacts and Activity keep the previous artifact results if a search or refresh fails. Their artifact lists and previews can retry by keyboard.
- Activity confirms bulk pruning and named artifact deletion. A failed prune keeps the open preview, and closing during a submitted delete warns that the request can continue.
- Devices settings keep a pairing-name draft and live pairing code during Settings navigation, and warn before closing while a device request is pending.
- Automations waits for the refreshed list before closing a saved form, preventing a fast reopen from showing the previous message.
- Code protects pending spec builds and symbol lookups, retains the last result through a failed retry, and previews each task brief before staging it.
- Research names the search service before submission and stops if its destination or the account's search setting changes. Search failures keep raw request URLs out of user-visible errors.
- Settings identifies the recipient of a test search and keeps previous results when a new attempt fails or the query changes.
- Doctor previews the exact diagnostic JSON before copy or download. The report contains version numbers, check results and provider counts.

### Files and writing preview

- Files export keeps stable pages when older upload records use a different timestamp precision from current uploads.
- Files uses stable cursors for Next and Previous. A failed page read keeps the current file list visible and can retry the same page.

- Knowledge bundles record which sections are included, unavailable or partial. Successful upload pages remain in the bundle if a later page fails, and a saved-memory store failure reports an error.
- The standalone saved-memory download includes all visible records, including inventories over 200 entries. An interrupted download can be retried from the same control.
- Knowledge export keeps its place when uploads are added or removed during pagination. New uploads record their own creation times.
- Image and audio uploads belong to the signed-in account. Media jobs check the owner's access before transcribing and keep generated audio in that account.
- A legacy upload with no recorded owner can now be claimed by a signed-in account: after the claim it is visible, previewable, downloadable (when its original bytes exist) and deletable only by the claimer, and the claim is recorded in the audit log as well as on the row. A row already owned by another account is refused and unchanged.
- A legacy media file with no recorded owner can now be claimed by a signed-in account: after the claim it is served only to the claimer, and the claim is recorded in the audit log as well as in the media sidecar. A sidecar already owned by another account is refused and unchanged; media with no sidecar cannot be claimed.
- A legacy chat-generated image or audio blob with no recorded owner can now be claimed by a signed-in account, but only when that account owns every chat referencing it: after the claim its bytes serve only to the claimer, and the claim is recorded in the audit log as well as in a new ownership record (the blob itself is never altered). A blob referenced by another account's chat, or by chats of different owners, is refused and stays legacy; an unreferenced blob, or one referenced only by an ownerless chat, cannot be claimed.
- A legacy chat with no recorded owner can now be claimed by a signed-in account: after the claim a chat with no project is listed, read and deleted only by the claimer, and its messages and attachments inherit the chat owner for access; a chat effectively owned by another account — directly, or via its project — is refused and unchanged, and an ownerless chat in the claimer's own project records the claimer as its direct owner. The claim is recorded in the audit log as well as on the row, and a chat-generated-media blob referenced only by the newly claimed chat becomes claimable afterwards. This completes the Phase 2 claim endpoints; the next steps are inferable auto-adoption (dry-run first), quarantine, and enforcement.
- Inferable legacy ownership can now be adopted by an operator, dry-run first: a read-only report lists exactly which legacy uploads, chats and chat-generated-media blobs would be adopted and by whom (with the foreign-key chain for each row), and adoption is a separate explicit step that writes an audit record for every row before setting its owner in a single transaction, with a rollback that restores exactly those rows to ownerless. Rows whose owner cannot be inferred unambiguously — linked to projects of different owners, referenced by chats of different owners, unreferenced, or already effectively owned — are listed as excluded and never adopted. Adoption runs only as an operator command against a copy of the database; there is no web endpoint for it. This completes Phase 3; the next steps are quarantine of unknown rows and enforcement.
- Unknown legacy rows are now quarantined, not deleted: a read-only operator retention review lists exactly the inventory-unknown rows with their retention clock (creation time plus the operator-set retention period) and eligibility, and removal is a separate explicit per-row action (reviewed report + confirmation + matching retention period) that deletes exactly that row in one transaction with an audit record written first. Quarantined rows stay legacy-readable, are not hidden, and keep their (absent) owner. Removable: ownerless uploads, chats (with their own messages), ownerless media sidecars with a timestamp, and ownerless design rows with a creation timestamp (row plus its design directory under the review's designs directory, removed after the commit; a row whose directory is already missing still succeeds). Never removable here: messages (with their chat), generated-media blobs (prune-only, no timestamp), disk directories with no design row (no timestamp, no row), and anything with no timestamp. Removal runs only as an operator command against a copy of the database; there is no web endpoint for it. This completes Phase 4; the next step is enforcement.
- Quarantine removal of an ownerless upload or chat now also deletes the notebook sources backed by it (file sources via their file reference, URL-ingested sources via their stored file id, chat sources via their chat reference), in the same transaction, so no dangling source is left behind — including sources another account added, since the operator command has no signed-in account to scope to. Sources pointing at other files or chats, and the notebooks themselves, are untouched. The count of removed sources is reported with the removal result.
- Deleting a file no longer leaves a dead attachment behind: the file's reference is removed from every message that mentioned it, on both delete paths (your own file delete and the operator's quarantine removal), including messages in another account's chats — the message text itself is untouched, only the broken attachment button goes away. Project links to the deleted file are removed the same way. A message left with no attachments stays valid, and attachments that pointed at files deleted before this change still show the file as unavailable instead of breaking the conversation.
- Enforcement is now the last completed migration phase: legacy original files stay un-downloadable and un-deletable by every account while remaining listable and previewable; the system-backup download endpoint is removed (it exported the whole database plus uploads to any authenticated user, bypassing per-file ownership — backup is now the operator command-line backup only); and media serving now defaults to owner-required, so a legacy media file is no longer served to any account that merely knows its address, while it stays reachable through a message that references it, in chat pipelines, and in its owner's own media jobs. Owned and claimed media are unchanged. No legacy row is deleted, quarantined or re-owned by enforcement. This completes Phase 5 and the migration plan; the affected requirements stay partially implemented (the single-owner-legacy end state is now decided — see below — and the remaining items are the deliberate residuals).
- A legacy chat can no longer be deleted by any account that can see it: deleting a chat now requires being its effective owner — directly, or via its project — so a chat owned by another account returns a refusal instead of being deleted, and an ownerless chat with no project must be claimed first. A successful delete is recorded in the audit log. Reading, renaming and claiming a legacy chat are unchanged.
- Retrieval no longer returns passages from a legacy file with no recorded owner to an account with no link to it: a file's passages are retrievable only by its owner, or — while it stays ownerless — by an account linked to it through one of their projects or a chat they can see. An unlinked legacy file stays listable and previewable, and a legacy file used in your own project or chat keeps working in retrieval.
- Exports no longer silently hand ownership to the importer: chat and project exports now record who owned the content, so importing a chat or conversation that belonged to no one (or to someone else) brings it in ownerless instead of making it yours — an ownerless chat in your project stays visible to you and can be claimed — and a legacy file excerpt in an imported project stays ownerless while a legacy document, note or web page is left out with a warning rather than re-owned. Old exports without that record still import as yours, as before. Saved-memory exports no longer include memories with no recorded owner, and memories can now be imported (legacy ones stay legacy, another account's are refused) and a legacy memory can be claimed, like a legacy file or chat.
- Provider API keys are now per-account instead of shared: each signed-in account stores, lists and deletes only its own keys, and chat, agents, teams, workflows and model listing all use the signed-in account's key. When an account has no key of its own, the operator's environment key is used as an explicit fallback. Keys saved before this change have no recorded owner: they are never used for anyone, appear in Settings only as "Legacy key — re-enter to use" with no part of the key shown, can be removed by any signed-in account, and are replaced by an owned key when an account re-enters the key. Saving or deleting a key is recorded in the audit log. OAuth-connected services and the Smart gateway follow the same per-account rule.
- The single-owner question for legacy content is now decided: the end state is that every legacy row ends up owned by exactly one account — through claiming it, operator adoption of inferable rows, or quarantine removal — while a row nobody has claimed stays readable by the accounts that legitimately use it, and merely opening or previewing it never claims it for the reader. Ownerless forever is the accepted outcome only where single ownership is impossible or meaningless: generated-media blobs referenced by chats of different owners, legacy provider keys (never used for anyone), disk files and design folders with no database record, and inert search-index leftovers. Retrieval keeps the owner-or-linked rule: a legacy file you use in your own project or a chat you can see keeps working in retrieval. Importing a project still leaves out legacy documents, notes and web pages with a warning instead of re-owning them or hiding them in a place no account can open.
- A disk file with no record in the quarantine review (media bytes with no sidecar, a malformed sidecar, or a sidecar with no creation date) can now be given a review date by the operator: the new set-review-date command records an effective creation date in an operator-side dates file, the review then applies the normal retention period to it, and removal follows the usual reviewed, confirmed per-row path with an audit record written first. The date can be changed or cleared (clear-review-date), future dates are refused, and no date is ever guessed from the file's modification time. Generated-media blobs, orphan design folders and unlisted files with no database record stay out of scope.
- Image Studio, image edits, media jobs and media graphs store their generated images in the submitting account.

- Files can upload documents, filter by project, and add or remove project links. File search and extracted text previews offer keyboard retry.
- Files keeps a selected upload pointed at its chosen destination while the file list is filtered. Projects preserves upload, new conversation and snapshot drafts until the user submits or discards them.
- Settings writing preview keeps pasted text across workspace switches and shows results for the latest check.
- Chat and Inspector distinguish files and other supplied context from numbered citations. Overlapping replies keep separate source records.
- Model Fit retries the same Ollama download after a status error and asks before deleting a model. Local benchmark selections use the Ollama provider, while remote benchmarks need explicit consent.
- Saved-content search retains available results and retries sources that timed out or failed.
- Settings presets report submitted changes and show any failure beside the controls.

### Study, Teams and Library

- Study generates lessons from edited outlines. Topic, answer, outline and quiz drafts belong to their originating workspace. Suggested answers are available through an explicit reveal control.
- Study can prepare narration for the visible lesson or scene. The inline player supports pause and replay. Suggested answers stay out of the narration request, and the lesson remains readable when audio is unavailable.
- Study can also narrate selected text within the visible lesson, including shorter selections from passages that exceed the voice limit.
- Study warns before closing during submitted narration preparation. Temporary player sessions leave memory after playback or expiry.
- Study scenes keep the introduction, later sections and fenced code. Returning to the full lesson warns about unfinished answers.
- Teams keeps a specialist retry tied to its original task and warns before closing while the request is pending. The account that started the run owns specialist cancellation.
- Study and Teams render rich Markdown and let users scroll wide tables with the keyboard. Teams keeps partial specialist output through failures and replaces it when a retry succeeds.
- Skill Import keeps text after a failed browser save and preserves newer edits when a URL or file finishes loading.
- Library keeps unsaved skill and pack versions across section switches. Pack controls and skill details load independently of recommendations.

### Routing, connected services and model comparison

- Routing rules can be edited and reordered with the keyboard. The new priority applies immediately while Settings saves it.
- The unused enhanced provider-routing prototype's LiteLLM fallback, stream wrappers, event conversion and saved-config reload are fixed, and the prototype now defaults to disabled; it is still not connected to Chat, so Chat routing behaviour is unchanged.
- Connected Services offers retryable loading and disconnect actions. Gateway configuration keeps later endpoint and key edits when a submitted save finishes.
- Compare preserves the prompt after an interrupted stream and makes model provider labels visible in the pickers. A submitted Arena vote can retry as the same vote.
- Compare lists which providers receive the prompt and retains earlier model entries after a partial refresh.
- Documents and Compare show Markdown tables and code samples with keyboard scrolling. Markdown diagram previews can be retried, expanded and collapsed.
- Conversation actions support arrow-key navigation. Restoring an archived conversation cancels the older history search before refreshing the list.

### Upgrade notes

- The existing Files API accepts an optional `project_id` filter for projects owned by the signed-in account.
- Saved reply evidence can carry a `prompt_context` purpose in the existing citations field. Earlier saved file and memory evidence remains readable.
- The canonical provider error event can include `retry_after_seconds` when the upstream response supplies a usable delay.
- Model catalog records can include the provider's display name in `provider_label`.

- The lesson API accepts an optional `outline` array. Existing lesson requests can continue to send the topic and an optional model.
- The Arena vote API accepts an optional 32-character hexadecimal retry key. It scopes that key to the signed-in account and uses the existing vote ID column. Saved votes from older clients still appear in that account's leaderboard.
- Routing priority uses the existing order of the saved `routingRules` array. The first enabled rule with a matching keyword selects the model.
- Earlier implementation and schema notes are linked from the [checkpoint](docs/planning/CODEX_PROGRESS.md) and [architecture reference](ARCHITECTURE.md).
