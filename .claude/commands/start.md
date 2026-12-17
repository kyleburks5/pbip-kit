Start or continue a report (the main flow, docs/design/phase1-usability.md Part A): $ARGUMENTS
Follow this whenever someone asks for a dashboard or report; nobody needs to type this command. Talk only in
docs/PLAIN-WORDS.md words: no slash commands, paths, commands, flags, IDs or JSON; after every step one line saying
what happens next. Run every pbik command with `--report json` and answer from its facts, needs and next. Mark each
stage with `pbik step start|end <stage>`. Interactions count themselves: each message the person sends (the chat
app's hook) and each approval window answer (the window). Without the hook (Copilot), mark each message with
`pbik step note message --interaction`; never mark a window answer.

Never wait in silence: before any step that can take longer than 30 seconds (the plan picture, opening Desktop, a
large build), say in one line what it is; run it so its "Still ..." lines reach you (in the background, reading its
output) and pass one on at least every minute ("Still drawing the plan picture (1 min so far)."). If a step fails, say
the plain reason it gives; never leave a reply empty.

## 0. Where are we (one folder = one project)
Run `pbik status`. In a project, say its line ("You're past the plan picture; next is the colours") and carry on from
there. In a fresh copy of the kit, make this folder the project: `pbik project setup` (data class restricted unless
the person said otherwise; the folder's name unless they gave one) and say its lines: the project's name and its two
folders, Model and Reference. Once the Reference folder holds something, `pbik project name` gives the report a
sensible name (the wireframe's title, the requirements' heading or the model's name, never just the folder's): say it
in the plan list and use it for the build; the person can change it (`--set`). In the kit itself (v1.13): "new project <name>" is `pbik projects new <name>` (in the projects area chosen at setup;
"set me up" first if it isn't chosen), then work in it with `pbik --in <name> ...` in the same chat; never build in
the kit folder itself.

## 0b. The route (v1.13, before anything else in a project)
When the person's first words are a request ("build a report on <model> from this wireframe, use my earlier report
for measures"), run `pbik start request "<their words>"` first (v1.13.2): it saves the brief, copies (never moves)
any report or file they name into the Reference folder, cleans every reference, finds the model's pack (and says
plainly when it needs registering again: then open that one window), picks the route, reads the earlier report's
measures, and raises the live-connection choice; say its lines as they are, put its Key choice in the plan
(`pbik plan show --key`), and go on to the plan picture.
`pbik start route`: say its one line as it is. References never stop the flow (v1.13.2): it cleans them
(`pbik references`) and sets data files aside unread; pass its lines on and carry on. Read references only from
.pbik/references, never the Reference folder itself. Its QUESTION ("What's this report for?", only for an empty project) is the one question
allowed before the plan picture. When the person types what the report is for in the chat, save it as the brief
(`pbik start brief "<their words>"`); never ask them to make a file. Route A (their own project with its data): no
approval windows; public and internal data may be screenshotted and checked (the screenshot policy, v1.13.10), any
other class is privacy mode: no screenshots, no data values, no queries; adding a measure to their model is one line in the
chat, not a window; skip the model intake. Route B: the made-up copy of their model, live later. Route C: the made-up
model from the requirements in one step, `pbik start model --table "Sales: Order Date date, Region text, Amount
number" --measure "Sales: Total Sales = SUM ( Sales[Amount] )"` (tables, columns and measures read from the brief; a
Date table with a month-start column is added); no model approval window (nothing real to approve: the plan OK is the
approval). Route D: `pbik layout from-report` on the report in the Reference folder, then `pbik score` on that report
with that layout, then ask "polish or redesign?" with polish as the default.

## 1. Start (stage "start")
1. `pbik start check`, at the start of every build: one line for each folder, what it holds and what is missing,
   and pass them on as they are. Never open File Explorer. If something is missing, ask the person to put a copy in
   the named folder (Model: the semantic model export; Reference: a wireframe, screenshots, requirements or an
   existing report's folder), then say done. A picture pasted in the chat: read it there.
2. `pbik start detect`: it names the path. Say what you got in one line. Never read a refused file. With Reference
   empty: ask the one open question ("What should this report help people decide?") and offer the starter layouts.
3. The model: `pbik model intake` (it reads the Model folder, deleting data files first). Say its grouped lines. A model approved before is recognised (no approval needed). Otherwise
   the items that need the person are the only model questions; then prepare and open the approval window
   (`pbik gate prepare synth-approve`, `pbik gate open synth-approve`, `pbik gate wait synth-approve`). Mark stage
   "model" done (`pbik status --done model`).
4. Build option: `pbik mode` records the default and says it; never ask before the plan picture (v1.13.1). If the
   person already said it ("quick build"), record it (`pbik mode guided|quick`). The plan list says which one and
   why. They can switch any time ("switch to guided", "finish the rest quickly"): record it and go on. Group like
   questions: one question for all the typed-in tables of one kind, never one per table.
5. The path:
   - from report: `pbik layout from-report <the .Report folder in Reference> --out design/specs/layout.json`
   - from wireframe (HTML; v1.13.23, the wireframe is the spec): `pbik wireframe layout Reference/<file>.html`
     (`--model <the model script>`): its places, colours, fonts and words as design/specs/layout.json. Never draw that
     layout by hand. A heading it can't match to a field is listed: name it in design/specs/wireframe-fields.json, run again
   - from picture: design/scripts/ref_layout.py (write the image's boxes file first), into design/specs/layout.json
   - starter layouts: take what the report is for from the requirements, the brief or the model (never ask; the
     empty project's one question is the route's). Then `pbik start starters --kpi <measure> ... --date <field>
     --category <field>` (and `--detail <field>`, the field inside the category, for the profile explorer) with
     names from the model: only the KPIs given get a card, each compared with last year, and a trend runs by month
     when the date table has a month-start column. Pick the starter that fits best yourself, copy it to
     design/specs/layout.json, and name the others in the Key choices ("Layout: Trend dashboard | Executive summary;
     Detail table"); offer the profile explorer when the question is about one member at a time.
   Mark "start" done.

## 2. Plan as a picture (stages "page purpose" and "plan")
1. Fill what the layout needs (bindings from the model, alt text, build reasons; tokens and theme as /plan does),
   choosing defaults for everything only the person doesn't need to decide: which total measure, colour rules,
   default filters. Each default goes in the list as an assumption (`--assume`). Every headline number needs a
   comparison. A fallback (CLAUDE.md "Native first") goes in the list with the native option tried.
2. `pbik layout polish`: the kit's polish defaults (each KPI's change beside last year's value, ▲ / ▼ in green or
   red; "vs" columns coloured; a header band with the filter in it) go into the layout, so the picture shows them;
   say any "couldn't" note as an assumption. Then
   `pbik plan show --purpose "P1=<what the page helps decide>" --assume "..."` (pass every assumption each time: the
   list replaces the last one). The picture is the fast preview: the theme, tokens and the templates' look with
   example values (never data). Show the pictures: in the Claude desktop app in the chat; in VS Code (Copilot or
   Claude Code) `pbik plan open` opens them beside the chat. Give the short list from design/plan/plan.md in plain
   words. If it lists a text too faint to read, fix it in layout.json and show the plan again before asking for the OK.
3. Guided build: stop after the page purpose and after the plan for an OK. Quick build: this is the only stop.
4. Changes in plain words: update layout.json or the plan, show it again. On OK: `pbik plan approve`. An OK is a
   clear yes ("OK", "yes", "go", "looks good", a one-letter slip of "OK" such as "OJ"); anything else, or a yes with a
   change in it, isn't: make the change or ask once "Build it as shown?".

## 3. Build (stages "theme", "build", "checks", "polish", "result")
Run `pbik project check` first: if it says Desktop changed since the kit was last tested, run the after-update
checks without asking (record the version, `pbik schemas support --refresh`, the regression suite, a changelog row in
VERSIONS.md) and list the Desktop smoke test as not done yet in the result. Run `pbik plan check`: it fails only when
what the person approved changed (which visuals, what they show, where they sit); the kit's own fixes and polish
after the OK (a taller slicer, number formats, column widths, a legend) need no new OK, so never stop for them in a
quick build; list them in the result. If it fails, show the plan again. Then, as /theme, /build, /review and /fix
do (their files say how), with a check after each step and one fix and recheck when a check fails:
- theme (the colours: every build applies the project's theme, and the plan names it); the made-up model, when the
  report runs on one (v1.13.17, the one route): `pbik synth run <the model script from pbik model intake> --layout
  design/specs/layout.json --name "<report name from pbik project name>"` (the one run: build, checks, the approval
  window, write, report, open, Desktop check; say its summary lines; the older make, generate and check commands
  refuse); build (`pbik build "<report name from pbik project name>" design/specs/layout.json`: the first build makes
  a clean, empty report folder itself; never copy another report); checks (`pbik validate`, audit_layout.py, audit_ids.py). Build, checks and the final score mark their
  stages in the status file themselves;
- the review and polish loop (v1.13.23) runs inside `pbik build` and `pbik synth run`, never as your own step: picture
  in Desktop, comparison with the wireframe, polish score, fixes, up to 5 rounds. Say its closing summary in plain words:
  every step that ran or was skipped and why, the percentage, the score, what is still different. If it ends with
  "Desktop has unsaved changes. Save, or close without saving, then type continue. ...", say all of it and wait; then
  `pbik continue` says what to run;
- before further screenshots: open the report in Desktop (`pbik desktop open`: it waits until Desktop answers, saying "still
  opening" meanwhile; it never opens a second window: when another Desktop window is open it asks the person to close
  it), reload (`pbik desktop reload`: it refuses while Desktop has unsaved changes), screenshot each page (`pbik desktop screenshot`); polish: up to two rounds of review and fix against
  the approved picture and design/checks.md; after screenshots;
- never close or reopen Desktop without asking (v1.13.23): when a report window is open and the next step would close or
  reopen it (a build, a review, the made-up model's run, a reload, `pbik desktop close`), ask first: "The report is open in
  Desktop. May I close it and open it again when a step needs that? I stop if anything there is unsaved." A yes holds for
  this chat. On no, or without a clear yes, say "Save or close Desktop yourself, then type continue." and wait. If a step
  leaves Desktop open, say what it said and wait;
- while a step runs that opens the report window, say "Don't edit the report window the kit opens until the summary appears,
  or your edits could be lost." as soon as the step prints it (stderr with `--report json`), not only at the end; say it
  again if the step takes more than a few minutes, and pass on the summary's reminder.
- Guided build: stop after each stage, show what changed, wait for an OK. Quick build: don't stop, except when
  unsure: a check still failing after its fix, a fallback not in the plan, a measure the plan didn't name, two
  measures that fit one KPI, an approval window, a Desktop or bridge failure. Then ask one plain question with the
  default you would take.
- UDF KPI cards (`udfCard` in layout.json, only when the plan or the person picked one): one step builds the
  function call, its measure, the visual and its image settings. Run `pbik udf desktop` first and say its result in
  plain words (the preview switch on 2.155 and 2.159 is still "verify in Desktop"). Guided build: the card is in the
  plan picture and stopped on like any visual. Quick build: no extra stop, unless the card's mode is `calc` or
  `measure` and the model lacks the function: then ask one question, defaulting to inline (the card then works on
  any model). On the synthetic model, `pbik udf install <function>` is always allowed; the person's own model only
  when they ask.
- The kit does these itself, without asking: months sort by month number (the made-up model gets the sort-by column;
  a live model: say why not and give the Desktop clicks), number columns' headers right-aligned, thousands
  separators in the made-up model's number formats. `pbik build` keeps the made-up model up to date with the plan
  through the same one-run pipeline as `pbik synth run`, first (new fields, planned measures and columns; never the person's own model), keeping the labels an option table
  writes in its DAX (pickers, field parameters) and filling a calculated date table from the date range; say "made"
  or "updated" in the result when it does. Polish (before the plan picture) adds a Back button to each drill-through
  header, gives side-by-side pickers one row count, compares a card that has only a target with last year (the
  target as a plain line under it), and keeps an option table's labels on its picker.
- Two renderers: the plan picture is the fast preview; after the build, `pbik plan compare` puts the real Desktop
  screenshot beside the approved preview and lists what differs (positions, kinds, titles; never the example
  numbers). Fix what differs, or say why it must.
- Score: `pbik score --item 1=<pass when plan compare finds nothing left to fix, with your own look at the screenshots> --item 3=<every
  card's measure returns a value: DAX query> --item 7=pass:<what you clicked in Desktop and what changed> --final`.
  Item 7 counts only when you really clicked the slicers and buttons; without the words after "pass:" it stays "not
  checked". The score also fails item 1 itself when something in the approved plan was lost (a visual, a total row, a
  comparison line), and item 11 when a card compares with last year but no year is chosen on the page.
Result: the before and after screenshots (shown or opened as the plan pictures), the polish score, and what you
couldn't fix with its Desktop click steps (design/known-gaps.md). Then offer "Switch to live?". With a person's yes:
1. Prepare first: `pbik gate prepare bind-live --from picked` (a Desktop model pick, else the published model's
   address the pack saved at the first go-live). If it says it doesn't know where the published model is, ask for the
   workspace and the model's name in plain words (one question) and run `pbik gate prepare bind-live --workspace <w>
   --model <m>`; never ask for a blank live-connected report. It moves the report-only measures into the report and
   runs the bind check; if anything would fail it says why and opens no window: say that reason plainly and stop
   there (never open the window anyway).
2. Open the window and wait (`pbik gate open`, then `pbik gate wait` in the background, passing on its "Still ..."
   lines). After the answer, say within a minute what happened: done and checked, not approved, or failed with its
   reason and "the report is exactly as it was". Never say "done" from anything but the wait's result.
"Back to the synthetic model" is the same two steps with `bind-local`.

## 4. Wrap-up
Ask once, optionally: "How many minutes did you spend tidying it in Desktop?" (`pbik score --hand-minutes N`).
Then as /wrapup does, with the polish score and the page purpose.
