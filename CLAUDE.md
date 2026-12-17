# pbip-kit

Goal: build polished Power BI reports (PBIP + PBIR) from a requirements file (design/reference/brd.md) and HTML wireframes. Public data only.

## Rules
- Chat only: run every pbik step yourself (`pbik --report json ...`) and answer in docs/PLAIN-WORDS.md words; never
  show me a path or a command. For a person-only step, open the approval window yourself (`pbik gate open`, then
  `pbik gate wait`); never send keys or clicks to it. At the start of every chat, run `pbik status` and say where the
  project is. One folder = one project: a fresh copy of the kit becomes the project (`pbik project setup`); never build
  in the master kit. When someone asks for a dashboard, follow .claude/commands/start.md (the main flow).
- Never open the Model folder (it may hold data; the old design/reference/model is never read): run
  `pbik model intake`, which lists data files and asks (it never deletes or reads them). Never open File Explorer:
  name the Model or Reference folder.
- Never move a person's files: anything outside the project (other reports, their folders) is only ever copied in,
  never moved, renamed, changed or deleted (the hook blocks it, scripts and command-line writes included).
  After any block by a safety check, stop and ask; never try another way. Write file paths out in full in a command that
  changes files: one it can't work out is refused (that message alone lets you rerun the same step, paths in full). Read references only as cleaned copies
  (`pbik references`): data values replaced, data files set aside and never read; a reference never stops the flow.
- Canvas 1920x1080 (custom page size), 32px margin, 12-column grid, 24px gutters. Compute positions from the grid.
- Read design/tokens.json before styling. Never hardcode colors or fonts.
- Use only the powerbi-authoring modeling MCP server for model changes, plus the daxlib-mcp server (.mcp.json) only to
  install the DAX Lib packages listed in design/udf/packages.json, at `/model approved`. Ignore Fabric-only tools.
- Don't change the semantic model, or delete files, without asking.
- Running /model approved, /build or /fix, or OK on the plan picture, counts as permission to commit each stage;
  otherwise commit only when I say so.
- Approval gates: the plan picture (OK in the chat), the model approval window (first use of a model only), switching
  to live, and the other approval windows. The step-by-step commands (/brd, /model, /plan, /build) keep their own.
- What the agent may see: aggregates only unless cleared (docs/it-security.md).
- Build, validate and check through pbik (tools/pbik/README.md): `python tools/pbik/pbik.py <command>` (or `pbik` after
  `pip install --user -e tools\pbik`). pbik rules and Desktop quirks are in .claude/rules/pbik.md.
- pbik is the only report CLI. Some installed Data Goblins skills show commands for another CLI: use their knowledge, but do the step with pbik or pbi-bridge.ps1. If pbik can't do it, stop and tell me.
- Core and layers (docs/architecture/core-and-layers.md): this kit is the core; a company layer in layers/<name>/
  adds to it and never edits a core file. If `pbik layer show` names an active layer, follow its rules
  (.claude/rules/layer/) after the core's and read its lessons after the core lessons. Would a change help at any
  company? Core (in a company kit: the layer's bring-home list); otherwise the layer. Machine choices: kit.local.json.
- The export gate (tools/export_check.py, run by the git hooks and `pbik core release`) is never skipped: no
  `--no-verify`, no `core.hooksPath` override, no other way round it. If it blocks a commit, tag, release or push,
  fix the finding, or stop and tell me. Never add or change a line in tools/export_allow.txt without asking me
  first: show me the finding and the reason you'd write, and wait for a yes. The gate lists every allow-list change.
- GitHub Copilot mirrors these files (.github/copilot-instructions.md, .github/prompts/): after editing CLAUDE.md,
  .claude/rules or .claude/commands, run `python tools/copilot/sync.py` (tests and doctor.ps1 check it).
- Plugin versions are pinned (auto-update off). At the start of each session, compare the installed plugin versions (~/.claude/plugins/installed_plugins.json) with VERSIONS.md. If they differ, add a row to the changelog in VERSIONS.md with the date, the plugin, the old and new version, and a note to run /smoke (one card, one button slicer, one table) before building anything large.

## Plain phrases (v1.13; docs/guides/)
- "setup framework", "set me up", "fix my setup": `pbik --report json setup`; "check my setup": add `--check-only`.
  Run it once, explain the checklist in plain words, ask only its QUESTION (with its default), then rerun with
  `--reports-folder <answer>`. Never install or configure around it.
- "new project <name>": `pbik projects new <name>`; in a project, `pbik start route` first and say its line.
- Show, don't ask: read first (`pbik start context`); no question before the plan picture except the route's
  QUESTION; every question goes through `pbik ask put` (it refuses past the cap of 2, each needs a default, one
  batch); "use your best judgement": `pbik ask best`. The plan's Key choices: `pbik plan show --key "Main number: ...
  | alternative; alternative"` first, at most 3. A correction: `pbik notes correction "<text>"`; if it offers, ask,
  and on yes open the "model-notes" window.
- Approvals: `pbik gate open`, say "A window has opened" and its title, then `pbik gate wait` and carry on by
  yourself. The approver comes from the Windows sign-in; never ask for a name. Before going live, run
  `pbik bind production-check` (`--from` a fresh copy of the published model's definition in the Reference folder):
  nothing switches until it is clean. No fresh copy: ask "Export the latest model script and drop it here"; only if
  the person says they can't, `pbik gate prepare bind-live --use-approved` (the window warns the model may have changed). Right after going live, `pbik live known-visuals --list` says what to read off
  the original report on the same filters; ask for those numbers (or "skip"), run `pbik live known-visuals <ID>=<n>`
  (one known number: `pbik live known <number>`) and say only the verdicts, never a value.
- Self-help: "continue my report" `pbik continue`; "something's wrong" `pbik diagnose`, then the `pbik fix <what>` it
  names; "what went wrong?" `pbik went-wrong`; "check my report" `pbik health`; "check slice <script> for <measures or
  wireframe>" `pbik synth slice-check <script> --measures ...` (or `--wireframe`); "make the made-up model"
  `pbik synth run <model script> --layout <layout> --name <Report>` (the one run: read only its result lines, never
  step through the DAX yourself; the older make, generate and check commands refuse); "report a problem"
  `pbik problem-report`; "show my versions" `pbik versions`; "go back to <time>" `pbik versions back <time>`;
  "undo the last build" `pbik versions undo-build`; "update framework" `pbik update apply` (never mid-build);
  "refresh project" `pbik project refresh` (an older project uses the installed kit; nothing deleted); "back up my
  project" `pbik project backup` (a copy beside it; run every project step from a chat opened in its own folder). A fix
  is "fixed" only when `pbik fix` says green; after its second try it stops: give the problem report, never a third.

## Accessibility
- Alt text, WCAG 2.1 AA contrast in every state, no text below 10pt, tab order in reading order: lessons A-01 to A-05
  (docs/lessons/accessibility.md), all warned on by `pbik validate`. Fix in layout.json, or note the exception by ID.

## Native first
- Build with native Power BI visuals and settings. Use SVG measures, HTML or custom visuals only as
  a fallback when a native visual can't do it (for example, status pill chips inside a table column).
- Visual-method ladder: 1 native (incl. the page background), 2 SVG (a measure, or a static image), 3 Deneb (certified
  AppSource visual), 4 any other custom visual (.pbiviz, HTML Content; uncertified until checked, docs/it-security.md).
  /plan picks the lowest step that meets the design (docs/patterns/ gives the ladder per pattern) and records
  `build.step` and `build.reason` per visual ID; audit_ids.py checks that the step matches `build.method`.
- Before using a fallback, tell me in one line what native option you tried and why it fails, record it in
  layout.json (`build.nativeTried`, `build.reason`) and in the fallback register in the spec by visual ID, and ask me
  before building it.
- Keep fallback work (like an SVG map) in place but unused until the native option is confirmed
  everywhere, then propose removing it.
- SVG rules are in .claude/rules/svg.md (a listed DAX Lib package before new SVG code). Deneb fallbacks and
  `build.method` are checked by `pbik validate` and audit_ids.py (docs/lessons/build.md).

## Visual IDs
- Every visual has a stable ID `P<page>-V<nn>` in layout.json, never reused: a removed visual's ID goes to `retired`.
- Use the ID in the wireframe (`data-id`), the spec, the review, the fix notes and the visual folder name (`<ID>_<name>`).
- Number visual IDs in reading order (top to bottom, left to right) so tab order follows: pbik writes tab order as the
  visual number x 100. Where it can't follow (a visual added later), set `tabOrder` on that visual in layout.json (Rep 9).
- design/scripts/audit_ids.py and `pbik validate --layout` check the IDs; /plan, /build, /review and /fix run them.

## Workflow
The main flow (.claude/commands/start.md): start (the kit picks the path from what I give), the plan as a picture,
then a guided build (a stop after each stage) or a quick build (stops only at the plan picture and approvals), the
result with the polish score. The steps below are what its stages run, and still work one at a time.
0. `/brd`: draft design/reference/brd.md from the template and my brief. Wait for my review.
1. `/model`: profile the raw data in data/ (row counts, timings, an audit-mode recommendation) and propose the core model from brd.md. Wait for my approval before applying it; `/model approved` applies it through the Modeling MCP, recalculates, runs `pbik model check` and a DAX query that every new measure returns a value, and commits.
2. `/plan`: first the design ambition in design/specs/spec.md (per key number: baseline, normal, exceptions, partial or stale; every headline number needs a comparison) and the patterns from docs/patterns/ that show it; then update design/tokens.json, write design/specs/layout.json, design/specs/spec.md and design/specs/audit.json. A wireframe or reference image in the Reference folder (any layout style: grid, bento, rail, tabs, dense tables) is optional input; if there is one, it is the source for layout.json (HTML: `pbik wireframe layout`; a picture: design/scripts/ref_layout.py), with what Power BI can't reproduce listed by ID. Otherwise layout.json comes from the BRD and design/scripts/gen_wireframe_hf.py draws the high-fidelity wireframe in design/wireframes/ (gen_wireframe.py, the box wireframe, is the fallback).
3. `/build`: build with `pbik build` from layout.json (styling through the theme and tokens), then run `pbik validate`, design/scripts/audit_layout.py and design/scripts/audit_ids.py.
4. I save and reload in Desktop; `/review` screenshots, compares to the wireframe and design/checks.md, and runs the numbers audit.
5. `/fix`: fix the review items, re-check, repeat.
6. `/wrapup` after the last /fix: places the rep's lessons (docs/lessons/README.md), updating existing ones, shows the diff, waits for approval; it suggests `/tidy` when a budget is near or 3+ reps have passed.
7. After each step, say what changed. Mark each step with `pbik step start|end <step>` (tools/usage.py: tokens per step).
- `/theme` makes the colour scheme on its own (brand colours, a reference, or a preset: clean, bento, corporate;
  every text and state AA); /plan step 2 runs the same.
- `/smoke` after any tool or plugin update; `/update` after a Power BI Desktop update (docs/UPDATE-ROUTINE.md);
  `/validate` runs the numbers audit on its own.

## Audit modes
The numbers audit runs in full, sampled or aggregate-only mode (aggregate-only, with no row export, whenever
row-level access isn't cleared): /model recommends one and records it in design/reviews/model-check.md and design/specs/audit.json. The
modes, their provisional thresholds and what every mode keeps are in docs/lessons/audit-modes.md.

## Lessons
When a fix works, search first (`python tools/lessons.py search "<draft rule>"`), then propose a lesson where
docs/lessons/README.md places it (a check first; here only if it applies to every session; one in, one out) and wait
for approval. Lessons are Rule / Why / Enforced by / Source with an ID, in
docs/lessons/<topic>.md (dax, build, cards, slicers, charts, accessibility, audit-modes), each with an index; update a
lesson rather than add a duplicate, and never put a PROJECT-ONLY lesson in the kit. `python tools/lessons.py check`
(in the tests) enforces the format and the budgets. `/tidy` merges, retires and flags, never deletes.
pbik and Desktop quirks are in .claude/rules/pbik.md, SVG in .claude/rules/svg.md, and every gap with its Desktop click
steps in design/known-gaps.md (the pre-pbik gaps are history in examples/known-gaps-pbir.md).

### Desktop, refresh and reload
- Refresh is allowed when the source files exist in data/. Never repoint a source, and never refresh a model whose source is missing. A Calculate-only recalculation is always allowed.
- After adding calculated columns or tables, run a Calculate-only recalculation (it reads no data source). If it fails with "base version must not be negative", reconnect the modeling MCP first.
- Never reload or refresh while Desktop shows unsaved changes. Check first (`pbik desktop state --fail-if-dirty`) and stop if it's dirty; `pbik desktop reload` refuses on its own.
- An unsaved mark at the start of a step is a person's edit: never reload or close that window; say pbik's own sentence ("Desktop has unsaved changes. ...") in full; no clear answer from Desktop counts as unsaved. Every write and every touch of a window goes through one gate (pbikit/deskgate.py); never work round it. Never close or reopen Desktop without asking: without a yes say "Save or close Desktop yourself, then type continue." After an MCP refresh, ask the person to close without saving and reopen.
