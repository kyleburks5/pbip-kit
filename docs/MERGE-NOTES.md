# Merge notes: v1.5 to v1.13.23

For merging this kit into a work copy that was taken at v1.4 or earlier. One section per batch, oldest first: what
was added or changed, the settings and defaults, what the Copilot files need, and the tests to run before going on.
Merge one batch at a time, run its tests, commit, then start the next. Paths are relative to the kit root. Each
batch below gives the changes with their purpose, settings, Copilot updates and tests; the
[appendix](#appendix-every-file-by-batch) lists every file each batch added, changed or removed, one line each
(v1.12.1).

The quick flow is **/start** in Claude Code and **/kit-start** in GitHub Copilot (.github/prompts/kit-start.prompt.md):
it detects what you give (requirements, a wireframe, a picture, a report), shows the plan as a picture, then builds
guided (a stop after each stage) or quick (stops only at the plan picture and approvals).

**Last work kit version: pbik 0.27.0** (recorded 2026-11-28). The personal core's pbik is always numbered above it
(VERSIONS.md "Releases"; tools/tests/test_kit.py checks it): update this line whenever the work kit releases.

## Before you start

- Tag the work copy (`git tag pre-merge-<date>`) and keep the work kit's own files listed under
  [Known conflicts](#known-conflicts-with-a-work-kit) open beside the diff.
- Python 3.10+, git. From v1.11 the app-visual tools (Node, powerbi-visuals-tools, Playwright) install outside the
  repo with `pbik tools install`; nothing in the repo needs them unless a kit custom visual is built.
- After every batch: `python tools/copilot/sync.py` (rebuilds .github/copilot-instructions.md and .github/prompts
  from CLAUDE.md, .claude/rules and .claude/commands), then the batch's tests, then `python tools/run_tests.py`.

## Work defaults (set once after the merge)

| Default | Where | Value at work |
| --- | --- | --- |
| Build routes: HTML, Deneb, kit custom visuals all on | design/specs/project.json `routes` | `{"html": true, "deneb": true, "customVisual": true}` (custom visuals and Node are allowed at work) |
| Privacy mode on (small counts suppressed) | project.json `honestData` | `{"minSample": 11, "mode": "suppress"}`; `"catalog": "work"` makes `suppress` the default; the threshold is `minSample` |
| Org chart layout d3.tree (ISC only) | each org-chart kit visual: layout props `"tree.layout@none": "d3tree"` | Standard (d3.tree) instead of Compact (d3-flextree, WTFPL), unless legal accepts WTFPL |
| Fonts: Segoe UI family | design/tokens.json `font.weights` (presets already use Segoe UI Regular / Semibold / Light) | keep Segoe UI; no web fonts |
| Left-aligned KPI cards | tokens.json `card.align` | `left` (every preset ships `left`; `pbik layout polish` applies it) |
| Panel style layout palette | design/themes/presets/panel-style.json `memberPalette` | blue, green, teal, red, then purple, amber (a member's own `color` in the spec wins) |
| Desktop target | this machine: `pbik machine set targetDesktop 2.155.756.0` (v1.12.3; project.json `targetDesktop` only for a report that must open on an older Desktop) | 2.155.756.0 until the work Desktop is updated |
| Preview visuals (card charts, Gantt) | this machine: `allowPreviewVisuals` | off (the default) |

## v1.5–v1.6 (pbik 0.15.0–0.16.0): synthetic to live, model packs, roadmap batches 3 and 4

**Added**
- tools/pbik/pbikit/synth.py, synthgen.py: the made-up model (`pbik synth contract / resolve / approve / slice /
  generate / verify`): a contract from the real model's metadata, made-up rows, never real data.
- bind.py, bindrefs.py, names.py: `pbik bind check / prepare / live / local / map`: switch a report from the made-up
  model to the live one and back; design/specs/bind-map.json maps renamed fields.
- packs.py: model packs (`model register / drift / approve`, `project new --from-pack`).
- dataclass_.py: `pbik project class` (public, internal, restricted) and its guards.
- filtertypes.py: filter values typed like the column (`2024L`, `1.5D`, `'text'`).
- kpicards.py, design/scripts/card_space.py, design/templates/cardVisual.kpi-delta-card.json: the KPI card rule
  (cards fill their space; the change line coloured by direction).
- namenew.py: `pbik roundtrip --name-new` (IDs for visuals made in Desktop).
- tools/export_check.py, tools/export_allow.txt: the export check (no personal paths, names or data in the kit).
- Patterns: headline-banner, page-header-stack, ranked-bar-table, tabs-underline, text-link-button, two-kpi-card.
- docs/design/synth-to-live.md; design/reviews/pbik-roadmap-batch3.md, batch4.md.

**Changed**: validate (visual headers off, header-band check, status badges contrast), layout fidelity
(`desktopPosition`, `active: false`, Desktop bookmark groups left alone), button labels as `objects.text.text`.

**Settings**: project.json `class`; bind-map.json; theme `visualHeader` off.

**Copilot**: CLAUDE.md gained the synthetic-to-live and project-class rules: sync. No new prompts.

**Tests**: suites pbik, synth, bind, layout (`python tools/run_tests.py --changed`); then `python tools/export_check.py`.

## v1.7 (pbik 0.19.0): the main flow

**Added**
- .claude/commands/start.md, status.md and their prompts kit-start, kit-status: the main flow and "where am I".
- pbikit: start.py, plan.py (the plan as a picture), polish.py (`pbik layout polish`), score.py (`pbik score`, 15
  checks out of 10), gates.py (approval windows), status.py, steps.py, progress.py, history.py (build history),
  projectsetup.py / projectinit.py (one folder = one project), intake.py (`pbik model intake`, deletes data files
  first), fromreport.py (`layout from-report`), picker.py, newreport.py, rules.py, drops.py, summary.py.
- design/scripts/example_values.py: example numbers in the plan picture.
- docs: PLAIN-WORDS.md, PHASE1-WALKTHROUGH.md, PHASE1-COLLEAGUE-TEST.md, design/phase1-usability.md; starter layouts
  docs/layouts/starters/ (executive-summary, trend-dashboard, detail-table).
- tools/hooks/ (guard_model_folder.py, guard_gates.py, count_messages.py), tools/usage.py, tools/master-only.txt,
  .vscode/tasks.json.

**Changed**: CLAUDE.md rules (chat only, plain words, one folder = one project, Model and Reference folders,
approval gates), the step commands (/brd, /model, /plan, /build) keep their own gates.

**Settings**: design/status.json (stage, mode guided / quick); `%USERPROFILE%\.pbik\builds.jsonl` (build history, no
names or data); hooks in .claude/settings.json.

**Copilot**: new prompts kit-start and kit-status; the instructions file grows the main-flow section: sync, then
check that the work copy's own Copilot additions survived (sync rewrites the generated files).

**Tests**: suites phase1, walkthrough, live, v17 (`python tools/run_tests.py --changed` runs the suites the batch touched).

## v1.8 (pbik 0.20.0): rail + panel, the UDF KPI card toolbelt

**Added**
- docs/patterns/rail-panel.md, panel.md, svg-kpi-card.md; design/themes/presets/rail-panel.json;
  docs/layouts/starters/profile-explorer.json.
- harvestclean.py: `pbik templates harvest --clean` and 13 clean templates in design/templates/ (header-title, rule,
  image-list, image-cards, panel, profile-card, kpi-row-chips, two-kpi-card, tabs-underline, titled image,
  scatter-on-image, svg-kpi-card, svg-kpi-card-buttons).
- udf.py and design/udf/library/park-kpi/ (33 KPI card functions, used with the author's permission; provenance in
  design/udf/udf-kpi-library-provenance.md): `pbik udf list / show / check / render / install / inline / desktop`.
- Lessons C-12, D-10, D-11, B-14.

**Settings**: layout `udfCard` (mode `inline` default, `measure`, `calc`); tokens `font.weights`.

**Copilot**: .claude/rules/svg.md gained the UDF toolbelt section: sync.

**Tests**: suites harvest, udf, pbik (`python tools/run_tests.py --changed` runs the suites the batch touched).

## v1.9 (pbik 0.21.0): UDF card fixes

**Changed**: udf.py and the park-kpi functions K-08 to K-11 (no empty icon tile, "No data" card, arrows); card image
settings as Desktop saved them; automatic lower-is-better colours (`lowerIsBetter`); the model's own date table for
`'Date'`; index `minSize` with a validate warning.

**Settings**: layout `lowerIsBetter` (a measure name list, or set automatically by polish for returns and costs); the
library index `minSize` per chart style (validate warns below it).

**Copilot**: none. **Tests**: suites udf (`python tools/run_tests.py --changed` runs the suites the batch touched).

## v1.10 (pbik 0.22.0): polish score

**Added**: gridsnap.py (build snaps to the grid; hand-placed visuals listed, not moved).
**Changed**: build writes missing alt text; score lists each visual out of line; N/A checks with their reason.
Lessons B-15 new, A-01 every visual, B-02 and B-07 retired. Regression goldens refreshed (alt text, small snaps).

**Settings**: layout `snap: false` or `desktopPosition` to keep a hand-placed visual.

**Copilot**: none. **Tests**: suites v17, pbik, regression (`python tools/run_tests.py --changed` runs the suites the batch touched).

## v1.11–v1.11.1 (pbik 0.23.0): app-like visuals

**Added**
- tools/appvisuals/: the app-visual template (TypeScript; kit/ scene, motion, morph, filter, updates, theme, words,
  patterns), the offline harness (Playwright), Deneb starter, lock.json (pinned tool versions with checksums).
- pbikit: apptools.py (`pbik tools check / install / run`), appvisual.py (`pbik visual new / build / test / add /
  refresh / list / remove / handoff`); deneb.py gained Deneb interactivity.
- docs/design/app-visuals.md, docs/patterns/app-visuals/ (17 patterns: focus-dim, live-headline, kpi-mini-bars,
  map, network-org, morph-layouts, pills-and-badges, unit-chart, 3d-scene, describe-a-visual, ...).
- design/templates/advancedSlicerVisual.button-slicer.json (harvested from a Desktop-made slicer).

**Changed**: build registers kit visuals as Desktop stores a private .pbiviz; NoFilter from kit visuals to slicers;
token names resolved or rejected (build stops on an unknown token: minor, but layouts with unclickable slicers stop);
validate: shapes above clickable visuals, sync groups across fields, kit visual filters reaching slicers.

**Settings**: project.json `routes` (see Work defaults), `exported` pages build native or Deneb; `customVisuals:
false` turns Deneb and kit visuals off. Licences: every kit visual ships NOTICE.md (MIT, ISC, BSD, WTFPL for
d3-flextree) and `pbik visual handoff` writes the IT pack.

**Copilot**: CLAUDE.md "Native first" ladder now names routes 3-4: sync. docs/COPILOT.md: Node is needed only for
`pbik tools`.

**Tests**: `pbik tools check`, suites pbik, patterns, kit (`python tools/run_tests.py --changed`), and `pbik visual test --all` in a project with a kit visual.

## v1.12.0 (pbik 0.24.0): batch studies, house styles

**Added**
- Panel style layout: tools/pbik/pbikit/panelstyle.py (`pbik layout panels`), icons.py (kit-drawn icons),
  design/themes/presets/panel-style.json, docs/patterns/panel-style-layout.md, threshold-histogram.md,
  label-above-bars.md; regression case `panel-style`.
- Dark glass and the spatial canvas: design/themes/presets/dark-glass.json, docs/patterns/spatial-canvas.md,
  honest-data.md, breakdown-wall.md; tools/appvisuals/starters/spatial-canvas (court, pitch, floor plans; Dots /
  Zones / Ranked), template kit/patterns/spatial.ts, honest.ts, quality.ts; design/scripts/space_svg.py.
- honest.py: the small-sample threshold and privacy mode (project.json `honestData`).
- design/reviews/batch-studies-part-d.md (the three rebuilds against their originals).

**Changed**
- `pbik build` makes or updates the made-up model before the first build when the plan changed, and says when a
  changed contract leaves it as it was.
- The plan picture (gen_wireframe_hf.py, example_values.py) computes example values from the model's own DAX and
  draws Desktop's defaults.
- Polish rules: matching and rail pickers (title room from the theme), back buttons, target lines, drill-card
  comparisons, kept picker labels, pill colours on dark themes, sort-by scope, label collisions, tab order set to
  reading order.
- Kit visuals: a column in a value well is summed; capability colours typed as colours; the readout keeps its padding
  inside its width.
- Validate and score: reading order reads the band, then each full-height panel as a column; old layouts (pages as a
  list) are scored; text measures, sentence cards, diverging gradients and left-aligned cards with a comparison line
  are judged correctly.
- House styles: with no look named, /plan picks the panel style layout for 2-6 members side by side, rail + panel or
  dark glass for an explorer page, and names the alternative in one line.

**Settings**: tokens `card.align`, `fontPt` (minimum 10), preset `memberPalette`; generate.json `rowsPerYear`,
`hints` (`weights`, `rates`, `derive`, `points`), `plannedColumns` with `sortBy`; project.json `honestData`.

**Copilot**: .claude/commands/plan.md and start.md changed (house styles, made-up model before the first build):
sync, and check the work copy's own prompt edits.

**Tests**: suites v111, wireframe, design, regression (`python tools/run_tests.py --changed` runs the suites the batch touched), then the whole suite with `--regression`.

## v1.12.2 (pbik 0.24.1): fixes from the work kit's v1.18 Desktop checks

**Added**
- tools/pbik/pbikit/basetheme.py and tools/pbik/desktop-observed.json: the base theme follows the target Desktop,
  from what a Desktop-made report recorded (`pbik desktop observe <Report> --desktop X`, `pbik desktop basetheme`).
- tools/pbik/pbikit/calctable.py: `pbik model table add` writes a calculated table into the TMDL (Desktop closed).
- tools/appvisuals/template/test/scenario-crossfilter.json (clicks on "Cross-highlight this page"),
  tools/appvisuals/harness/neutral-theme.json, tools/pbik/tests/test_v112.py (suite `v112`) and its fixture
  tools/pbik/tests/observed_fixture/.

**Changed**
- The app-visual template's scenario.json checks filters (the default click mode since v1.11); the harness has a
  `minFilters` check.
- `pbik build` and `pbik schemas lower` give a report the target's base theme; `pbik validate` errors and
  tools/doctor.ps1 fails on a newer one; lesson B-17.
- Scenarios with golden screenshots run with the neutral theme (pbikit/appvisual.py `scenario_theme`).
- /model writes calculated tables with `pbik model table add`, never through the modeling MCP.
- `pbik synth slice` records `trendDates`; `pbik synth generate` gives those dates at least 12 months.

**Settings**: generate.json `trendDates` (written by slice); scenario `theme` takes `project` or `neutral`.

**At work, before the first build**: `pbik build` stops when no Desktop release at or below the target is recorded
(2.155 isn't). In the work Desktop, save an empty report as a PBIP, then
`pbik desktop observe <that report>.Report --desktop 2.155.756.0` once and commit tools/pbik/desktop-observed.json
and the theme file it adds to tools/pbik/skeleton/. Goldens of a kit visual recorded with a project theme differ once:
check them, then `pbik visual test <name> --all --update-golden`.

**Copilot**: .claude/commands/model.md and .claude/rules/pbik.md changed: sync.

**Tests**: suites v112, pbik, v111, synth, kit, then the whole suite with `--regression`.

## v1.12.3 (pbik 0.25.0): Power BI Desktop November 2026, the card style library

**Desktop target is a per-machine setting; work stays on 2.155 until updated; allowPreviewVisuals stays off at work by default.**

**Added**
- `pbik machine show | set targetDesktop | set allowPreviewVisuals` (versions.py): this machine's target Desktop and
  preview switch in `~/.pbik/settings.json`, outside the repo. A project.json `targetDesktop` that names a version still
  wins; "latest" or none follows the machine.
- tools/pbik/preview-features.json, pbikit/preview.py: card trend charts and the native Gantt are built only with
  `allowPreviewVisuals` on and a target of 2.160.1151.0 or later; otherwise each visual's `fallback` is built.
- pbikit/cardstyles.py, docs/patterns/card-styles.md: the card style library (`cardStyle`, `pbik cards list`) and the
  card method rule.
- Templates `cardVisual.trend-line / -column / -bar / -map`, `ganttChart.gantt` (and the `ganttChart` default):
  clean harvests from NovReference (Desktop 2.160.1151.0); tools/pbik/skeleton/Fluent2-CY26SU11.json.

**Changed**
- tools/pbik/desktop-observed.json records Desktop 2.160.1151.0; a target newer than Microsoft's list is pinned to
  what that Desktop wrote. New reports declare the target's report schema.
- /plan and docs/design/app-visuals.md: the card method rule for charts inside cards.
- `pbik validate` warns on a Gantt whose progress looks 0-100 (the Gantt reads 0-1); `pbik model check` errors on a
  measure named like a column of its own table, or two measures with one name (Desktop refuses to open the model).
- The home settings catalog has the card trend settings; doctor shows the target Desktop, the preview switch and the
  preview features in use; every test suite runs with its own pbik home (never this machine's settings).
- Lesson C-14 (card method rule).

**Settings**: `~/.pbik/settings.json` `targetDesktop`, `allowPreviewVisuals`; project.json `allowPreviewVisuals: false`
(opt out per project); layout `trend`, `cardStyle`, `type: "ganttChart"` with a `fallback`.

**At work**: run `pbik machine set targetDesktop 2.155.756.0` once on the work laptop. Leave `allowPreviewVisuals`
off: 2.155 has no card charts or Gantt, and each one builds its SVG card or table fallback. The base theme for 2.155
still has to be recorded once (v1.12.2 section).

**Copilot**: .claude/commands/plan.md changed: sync.

**Tests**: suites v112, pbik, kit, then the whole suite with `--regression`.

## v1.12.4 (pbik 0.28.0): numbering above the work kit, the Desktop reference committed

**Changed**: pbik jumps to 0.28.0 so the personal core is never numbered below the work kit (0.27.0); a kit test
fails when it is. reference/desktop-nov-2026 now ships: NovReference (definition only, CSV paths as `<kit folder>`)
and the made-up CSVs. `reference/**/card-references/` is git-ignored: third-party screenshots, local reference only
(THIRD-PARTY.md).

**At work**: keep the work kit's own pbik number; record each new one in the "Last work kit version" line above.

**Tests**: kit, then the whole suite.

## v1.12.5 (pbik 0.28.0): /smoke on Desktop 2.160, the modeling MCP pinned

**Changed**: tools/doctor.ps1 shows the modeling MCP pin ("Modeling MCP pin"); docs/UPDATE-ROUTINE.md has the
deliberate update step and the per-machine target; lesson CH-10 (Desktop 2.160 shows a "Filter (N)" button on tables:
watch it at /review); VERSIONS.md records /smoke on 2.160.1151.0 and the pin.

**At work**: in Claude Code, pin the modeling MCP the same way (the powerbi-authoring plugin's `.mcp.json`,
`@microsoft/powerbi-modeling-mcp@<the version /smoke passed on>`); in VS Code, the Microsoft extension carries its own
version. Doctor shows the pin.

## v1.12.6 (pbik 0.29.0): core and layers (no change in behaviour)

**Added**
- tools/pbik/pbikit/layers.py: company layers (`pbik layer list / show / use / sync / check / new`), kit.local.json
  (this machine's choices), every plug-in point (docs/architecture/core-and-layers.md).
- tools/pbik/pbikit/core.py: `pbik core verify / release / import / source`; core-manifest.json at the kit root.
- layers/example/: a made-up layer that shows every plug-in point (never active unless chosen).
- design/udf/library/PRIVATE.md: the UDF library is private (used with the author's permission, never public).
- docs/architecture/core-and-layers.md; tools/pbik/tests/test_layers.py (suite `layers`).

**Changed** (each hook is off without a layer): machine settings read from kit.local.json first (then
~/.pbik/settings.json); honest.py, build.py, versions.py, dataclass_.py, gates.py, apptools.py and the harness
(run.mjs), appvisual.py, packs.py, catalog.py, gen_tokens.py, gen_wireframe_hf.py, pattern_choices.py and
tools/lessons.py read the active layer; tools/run_tests.py runs the core suites on the core alone and the layer's
suites with it; tools/copilot/sync.py and the kit test leave `layer-*.prompt.md` alone; tools/export_check.py has a
public mode (`--public`, and `--root`); doctor shows the layer, the core check and open bring-home items; CLAUDE.md
has the core-and-layers rule.

**Settings**: kit.local.json (git-ignored): `layer`, `targetDesktop`, `allowPreviewVisuals`, `harnessBrowser`.

**Tests**: every suite and the regression suite, unchanged from v1.12.5 (the new `layers` suite adds 20 tests; 25 from v1.12.7).

## Step 2 for the work kit: a work layer, then this core

Step 1 (this release) built the core/layer system into the personal kit. Step 2 turns the work kit into **the core
plus a work layer**, so later updates are: replace the core, keep the layer, run the tests. Do it on a branch of the
work kit, one part at a time, committing after each. The employer is never named in the core, the bring-home list
or a commit message that comes back home.

1. **Tag the work kit** (`git tag pre-layer-<date>`) and run its full test suite once, so there is a before.
2. **Create the work layer.** The work kit's pbik has no `pbik layer` commands until the import, so make
   `layers/work/` by hand in the shape of `layers/example/` (its folders, a `layer.json` with `"name": "work"`, a
   `bring-home.md` from the example's header), without any of the example's content.
3. **Move the work-only parts into the layer.** For each work-only file or setting, put it where its plug-in point
   is (docs/architecture/core-and-layers.md has the full table):
   - the "Work defaults" above (routes, privacy mode, catalog) -> `layer.json` `projectDefaults`;
   - the org-chart layout choice -> `policy.orgChartLayout: "d3tree"`; the approval window, data classification,
     screenshot policy and the restricted-data list -> the other `policy` keys; the harness browser -> `policy` (or
     each machine's kit.local.json);
   - work-only lessons (the work kit's own IDs) -> `layers/work/lessons/`, renumbered with the layer's
     `lessonPrefix` (for example `W-01`); work rules -> `rules/`; work commands -> `commands/` under work names (a
     work command with a core command's name becomes `work-<name>`, or its extra steps go in `rules/`);
   - work model packs and model notes -> `packs/`; the work settings catalog -> `catalogs/work.json`;
   - work setup guide, IT requests and screenshots -> `docs/`; the work brand preset -> `themes/presets/`; work-only
     templates (such as the work KPI card) -> `templates/`; wireframe additions -> `wireframe/`;
   - work-only tests -> `tests/`; anything else work-only that has no plug-in point: note it, keep it out of the core
     folders, and say so on the bring-home list ("needs a plug-in point for ...").
   Commit after each part (the layer is checked after the import, step 6).
4. **Settle the features built two ways.** Where the work kit and the core each have their own version of the same
   feature (the "Known conflicts" table below lists the known ones: bind maps, model packs, KPI card templates,
   kpicards.py, lessons, the Desktop pin), decide per feature:
   - the core's version does the job: use it, and move any work-only setting into the layer;
   - the work version holds something every company would want: keep the core's version for now, and write the
     difference on the bring-home list as a description, so the core gains it at the next merge;
   - the work version is work-only: it moves into the layer under its own name (a module such as
     `kpicards_work.py` is a layer test or command concern, not a core file).
   Never keep an edited copy of a core file: the next import would remove it.
5. **Get the core onto the work laptop: the GitHub download of the release tag.** Take core **1.12.7** (1.12.6
   can't import from outside a kit or read a tag download). Nothing is uploaded separately: the tag is the release,
   and its committed `core-manifest.json` is the record the download is checked against, file by file.
   1. In a browser signed in to GitHub (an account with access to the maintainer's private `pbip-kit` repository),
      open the repository's **Tags** page, find **v1.12.7** and choose **zip** (or pick the tag in the branch menu,
      then **Code > Download ZIP**). This gives `pbip-kit-1.12.7.zip`.
      (If git can reach GitHub from the laptop, a checkout works the same:
      `git clone --branch v1.12.7 --depth 1 <repository URL> C:\kitcore\pbip-kit-1.12.7`.)
   2. Extract it to a **short** folder, `C:\kitcore` (right-click > Extract All > `C:\kitcore`), giving
      `C:\kitcore\pbip-kit-1.12.7`. A short folder matters: some file names in the core are long, and Windows
      Explorer stops at 260 characters.
   3. Note the core fingerprint: the first 12 characters shown after "fingerprint" by `pbik core verify` on the
      maintainer's machine, also written in the v1.12.7 tag's message on GitHub.
6. **Import it, from the downloaded core into the work kit.** The work kit's own pbik has no `core import` yet, so
   the agent runs the downloaded core's pbik and names the work kit with `--into`:
   - `python C:\kitcore\pbip-kit-1.12.7\tools\pbik\pbik.py core import C:\kitcore\pbip-kit-1.12.7 --into <work kit folder> --first --expect <fingerprint> --dry-run`
   - read the list, then the same command without `--dry-run`.
   It refuses a download that doesn't match its manifest (a changed, missing or extra file) or a different
   fingerprint. `--first` is needed once, because the work kit has no core record yet: every file outside
   `layers/`, `projects/` and kit.local.json is replaced, which is why step 3 comes first. The old files are kept in
   a backup zip in `.pbik/core-backups/` (and in git). The import then runs every test suite and says the result.
   `C:\kitcore` can be deleted afterwards.
7. **Set this machine.** No layer is ever turned on by itself: an imported kit runs as the core alone until a layer
   is chosen, and the made-up example layer is refused in a kit that has a company layer (doctor warns if it is
   on). So, in the work kit: `pbik layer use work`, `pbik machine set targetDesktop 2.155.756.0` (or the work
   Desktop of the day), `pbik machine set allowPreviewVisuals off`. Then `pbik layer check work` (fix what it
   lists), `pbik core verify` (all match, with the fingerprint from step 5), `tools/doctor.ps1`, and
   `python tools/run_tests.py --regression` (core suites on the core alone, then the work layer's tests).
8. **Record the work version** in the "Last work kit version" line above and commit.

**Every later core update** (from the work kit's own pbik, no `--first`): the maintainer releases the core
(`pbik core release`), commits, tags `v<version>` with the fingerprint in the tag's message and pushes the tag. At
work: download that tag's zip and extract it to `C:\kitcore` as above, then
`python tools\pbik\pbik.py core import C:\kitcore\pbip-kit-<version> --expect <fingerprint> --dry-run`, then without
`--dry-run`. It refuses while a core file has a local edit and lists it (move it into the layer or onto the
bring-home list first).

## v1.13.23 (pbik 0.53.0): the fidelity release: the built report looks like the wireframe

A general core change, proven on a made-up wireframe and model (a fictional subscription service; no real data).
Suite: tools/pbik/tests/test_v11323.py; golden build: tools/regression/cases/fidelity-dashboard.

**The wireframe is the spec**
- `pbik wireframe read | layout`: the HTML page is drawn in the computer's own Edge or Chrome (nothing to install) and
  every part is read with its place, colours, fonts, borders, corners and kind: number cards, column, bar and line
  charts, tables, tables with row groups and data bars, chips, year buttons, range sliders, dropdowns drawn by script,
  hidden panels, side bars. A reference picture is kept. Without a browser the page's code is read instead, said
  plainly with its lower precision; parts drawn by a script can't be read that way, and are counted.
- The layout takes the wireframe's places, accent colours, fonts, corners and words; number cards with a change pill and
  a benchmark use the kit's SVG card style; hidden panels start hidden with a button to open and one to close; the page
  is 1920 wide and as tall as its content; dropdowns are at least 76 px tall; headings are the wireframe's, never raw
  field names; any title builds (the kit makes the internal names safe: path characters, quotes and control characters
  never reach a folder name; a visual ID or a report name that holds them is refused; tools/pbik/README.md).
- House rules (design/rules/house-rules.json): they override the wireframe and the agent. "No side navigation" ships
  off; a layer turns it on with `policy.houseRules` (docs/architecture/core-and-layers.md). The build says what it removed.
- A rebuild clears the kit's own leftovers (visuals, pages, bookmarks, interactions) when they are exactly as the kit
  wrote them; anything changed or made by a person is kept and listed. `--prune` still removes changed ones.

**The review and polish loop is part of every build** (`pbik build`, `pbik synth run`; no switch to leave it out)
- Check, show in Desktop, picture, comparison with the wireframe, polish score, fixes: up to 5 rounds, until 90% and
  7/10, or what is left is listed with a reason. A fix is kept only when likeness doesn't drop, polish doesn't drop and
  one of them gains more than noise (0.5 points or 1 point); otherwise it is taken back, and the summary says so. If the
  check breaks after a fix, the fix is taken back and reported too.
- The comparison goes part by part (place, kind, words, text sizes, colours, corners, empty, cut off, missing, extra) and
  draws the wireframe and the build side by side with the differences marked (design/reviews/, in the project only).
- On a Desktop with no page-exact picture (2.155, 2.157) it uses the visible window and finds the page in it. A real
  Desktop 2.157 was never tried.
- One safety gate (pbikit/deskgate.py) before every report file is written and every time a Desktop window is closed or
  reloaded: each window showing this report, or another report on its model, must say "nothing unsaved", this report's own
  window last, or none has it open. Unsaved changes, an error, an unclear answer, or none within 2 minutes: the command
  stops, files it had changed go back as they were, nothing is reloaded or closed, and it says "Desktop has
  unsaved changes. Save, or close without saving, then type continue. Even if you save, the next build puts back whatever the plan sets, so a change made there by hand won't last."
- The one exception is the kit's own unsaved mark (its recalculation or reload), in a window the same run opened and saw
  clean. An edit made there meanwhile can't be told from it, so before Desktop opens every build, review and made-up
  model's run says: "Don't edit the report window the kit opens until the summary appears, or your edits could be lost."
  The summary says it again.
- A Desktop that marks a report unsaved by itself on opening (seen in 2.161 for a report never saved there; 2.157 isn't on
  record, so take it that it may): the kit takes its picture, leaves that window open and says to save once. Fixes still
  worth trying wait for that save.
- A build stopped from outside in the middle of trying a fix: the next build, review or run of the made-up model notices
  it, puts the layout from before that fix back and says so. A layout someone changed since then is left, with the earlier
  copy beside it (layout.before-stopped-fix.json).
- The score reads the layout that was built, and names it (before, always design/specs/layout.json). For a wireframe
  page, alignment and text sizes are judged against the wireframe; the header-band check doesn't apply.
- Every build ends with each step, ran or skipped and why, the rounds, the percentage, the score and what is different.

**Made-up data that fills the visuals**
- Years: the project's own settings (generate.json), else the years the report shows, else one kit default, the last five
  years (the second default, three years, is gone). Values that filters, slicer picks and formulas name are in the data;
  one that can't be added is said. Keys and categories have uneven shares; no "Value 3" beside real labels.
- A visual can declare the data it needs (`expect` in layout.json): a range, a list, or one value per row.
- Warnings: a table whose rows are all the same, a slicer with no path to a visual, a measure no slicer changes.

**Changed behaviour: matrix `expand`**
- `expand: "all"` on a matrix builds again. Since roadmap gap 8 it stopped the build with an error; the form now written
  opened every row group in Desktop 2.160. A layout that has the key and used to fail now builds with its groups open;
  a layout without it is unchanged.

**Fixed after the independent review** (the same version, cut again; it was never sent anywhere; what it says about unsaved
changes is replaced by "Fixed after the third" below)
- The loop kept fixes that gained nothing: now only a real gain with no drop is kept (above). Tested: no gain, +0.1% with
  polish 9 to 3, a real gain, and a check that breaks after the fix.
- A person's unsaved changes could be lost: now every step stops first (above). Tested with a simulated Desktop, and in
  the real one on a made-up report: after a visual was moved by hand, build, reload and close each stopped, with the
  window and the files untouched. One limit: a change made in the kit's own window while the kit works there can't be
  told from the kit's own work, so every build says so before Desktop opens (above).
- New tests: the go-live guard run for real through the loop; "a measure no slicer changes" appears; declared ranges are
  checked in the finished rows.
- Desktop 2.161 (2.161.732.0): its new base theme is recorded. That theme moves a matrix group's totals to a "Total" row
  of their own (three more rows and a scroll bar in the golden build); the wireframe's theme puts them back on the
  group's row, as drawn. The golden build's report check now covers the themes too, so such a change can't pass unseen.
- A page that isn't made from a wireframe says so in its layout (`"wireframe": false`, /smoke's page): before, the loop
  drew the project's wireframe onto it.

**Fixed after the second independent review** (cut again; still never sent anywhere)
- The made-up model's run took "Desktop didn't answer" for "nothing unsaved" and could then close a window with a person's
  edits. Tested with the simulated Desktop: 0, 1, 2, 3, 5, 20 and endless failed checks with an unsaved edit there, for that
  run, build, review, reload and close: never closed or reloaded, the person always told. Tried once in the real Desktop
  2.161 on a made-up report (unsaved changes there, 0, 2, 5 and endless failed checks): the window stayed open, with the
  same sentence. Going on after a save was tested with the simulated Desktop only.
- `pbik desktop reload --force` no longer gets past a Desktop that doesn't say whether it has unsaved changes. The kit's
  window from an earlier run is closed (when clean) and opened again instead of reloaded.

**Fixed after the third independent review** (cut again; still never sent anywhere)
- It found that a build, a theme change and a review could still write under a person's edits: with two Desktop windows open,
  and when a window the person opened answered with an error. The checks were spread over the commands; now there is the one
  gate above, and windows are told apart by the report they show and their process. Commands that never asked before (the
  theme, pictures, measures, page copies, model tables, the switch to live and back, earlier versions, setup's test window,
  the update check) go through it now too.
- A test lists every command the kit has and fails for one that isn't sorted into "changes a report" or not; each of the
  first kind is run against made-up edits. A listener stops any write or window step that didn't ask, tested with 29 ways to
  change a file and 6 to touch a window, and with the commands' own checks taken out. (How often it asks changed again:
  "Fixed after the fourth" below.)
- The warning before Desktop opens came too late through a pipe, and only at the end with `--report json`. It is sent at once
  now, on stderr in that mode; tested with real child processes: the reader has it before Desktop is started, for the made-up
  model's run, build and review.
- No answer from Desktop used to end in a raw error after 15 minutes: now a plain stop after 2.
- A build that meets unsaved changes on its way no longer ends as done (exit 4).
- The sentence no longer suggests that saving keeps a change made by hand: the next build puts the plan back, as before.
  When a save in Desktop replaced the files of the last build, the next run says so once.
- Changed on purpose: a build now also stops for a window the kit didn't open that gives no clear answer (before, it wrote
  the files). Setup leaves its test window open when the gate says no, and says so.

**Fixed after the fourth independent review** (cut again; still never sent anywhere)
- With two windows open and one slow, the report's own window could be edited after it had said "nothing unsaved" and before
  the kit closed it or wrote under it. Now the report's own window is always asked last, right before every close, every
  reload and every single file write, and nothing happens unless that last answer is clean. The rule that one answer counted
  for the next 15 seconds is gone. Tested with two and three simulated windows, one taking from 20 seconds to longer than the
  2-minute limit, and an edit during the wait: closing Desktop, the made-up model's run (and its closing of an earlier run's
  window), build, review, theme change, new measure, new table, reload, setup's test window, the update check.
- A step that changes report files is whole or not at all (pbikit/wholestep.py, new): when the gate says no between two
  files, or at the one more look after the last one, everything goes back byte for byte, the kit's own notes too, and the
  person is told that the files are as they were. Before, a build could leave files rewritten under an edit and then stop.
  When a save in Desktop wrote one of the files meanwhile, that save is kept and it says so.
- The assistant no longer closes Desktop by itself in the main flow: it asks, or says "Save or close Desktop yourself, then
  type continue." This is a rule for the assistant (start.md and the other command files). The commands themselves still close
  a window the kit opened when its last answer is clean; a build needs that for its pictures.
- A window that holds another report on the same model counts too when it was opened through its definition.pbir, and when
  the model has another name than the report.
- The made-up model's run closes an earlier run's window, or stops for a window someone else opened, before it writes
  anything.
- The summary repeats the warning about the window the kit opened, and says "no unsaved changes" only when the last look at
  Desktop saw that. The rules tell the assistant to pass the warning on while the run is going.
- What can still be lost, now in docs/guides/build-guide.md for everyone: an edit in the window the kit opened itself, while
  it works there; and an edit in the moment between the last answer and closing the window (up to about a second). For files
  that moment is well under a second, and the look after the last write still finds the edit.
- Tried with the reviewer's simulated Desktop: 280 cases of windows with edits or no clear answer, 119 of an edit beside a slow
  window, and 578 of an edit at one step after another. Edits were lost only in the window the kit had opened in that same
  run, with the warning given before (46 of the 578); no files were left changed behind an edit, except where a window said
  "nothing unsaved" although it wasn't so (3 of the 280). The simulation was changed in one place: the command that closes a
  window now asks Desktop itself there too, as it does for real.
- Slower when Desktop is open: every file is asked about. Through the Desktop Bridge's pipe that took 12 to 285
  thousandths of a second a question in the real Desktop, so a build with Desktop open takes some seconds more.

**For the reviewer, please confirm**
- Tables: the "Filter (0)" button is turned off through the wireframe's own theme, only where Desktop's base theme has it.

**Desktop check** (2.161.732.0, the second cut): fidelity-dashboard 97.8% like the wireframe, polish 9/10, 1 round, Desktop left
with no unsaved changes; /smoke passed (card, button slicer, table, theme). Tables in the kit's standard theme now show
"Sort (0)" beside "Filter (0)" (Desktop's own buttons).
**Desktop check after the fourth review** (2.161.732.0, this cut, made-up reports only; a recalculation started outside the
kit stood in for the edit, so not a visual moved by hand):
- two windows, the second one's answer held back 20 seconds, the edit made in the report's own window during that wait:
  closing Desktop stopped with the sentence, the window stayed open, no file changed. The same for a build: it stopped
  because Desktop gave no clear answer within 2 minutes, with the same sentence after that reason; no file changed.
- with that edit there: build, review, new measure, theme change, reload and the made-up model's run each stopped; both
  windows stayed open, no file changed.
- another report on the same model, opened through its definition.pbir, with the edit in it: build and new measure stopped.
- the sample report built from start to finish again: 97.8%, polish 9/10, 1 round, the reminder in the summary, then "no unsaved
  changes".
- Simulated Desktop only: three windows, longer waits, the window of an earlier run closed by the made-up model's run,
  setup's test window, the update check, a save while files are written.
**Desktop check after the third review** (2.161.732.0, the cut before, made-up reports only):
- two windows open, unsaved changes in the kit's one: build, theme change, review, the made-up model's run, reload and close
  each stopped with the sentence; both windows stayed open and the files were untouched. (The unsaved changes came from a
  recalculation started outside the kit, not from a visual moved by hand.)
- the warning through a pipe: read about 5 seconds before Desktop started, for a build (plain), and for the made-up model's
  run and review (`--report json`, on stderr).
- review on a window opened by hand that was still loading: it waited, then only looked; no file changed.
- fidelity-dashboard again 97.8%, polish 9/10, 1 round, Desktop left with no unsaved changes.
- Not tried in the real Desktop: a window that answers with an error or never answers, and a save that replaces the files
  (simulated Desktop only).
**Earlier Desktop check** (2.160.1233.0): fidelity-dashboard from wireframe to finished report: 97.8% like the wireframe, polish
9/10, 1 round. The same with the page-exact picture switched off, as on 2.157: 97.8%, 9/10 (that is this
Desktop with the feature off: a real Desktop 2.157 was never tried). Not clicked in Desktop: the
More Filters panel's open and close buttons (their bookmarks are checked in the files, the panel seen open in a picture).

**Older tests changed** (for a reviewer)
- test_pbik.py: five tests that expected the kit's own unchanged leftovers kept without `--prune`, an error for a space in
  a name, and an error for `expand`. test_v11319.py: the run has two more stages (binding check, review).
  test_v17.py and test_v11319.py: the stop for unsaved changes (its sentence, nothing closed or reloaded).
  test_v1131.py: setup no longer ends its test window by force. test_v11316.py: never opens Desktop. regress.py: "case(s) pass" instead of "case(s) unchanged".

**Copilot files**: synced with CLAUDE.md, the rules and the commands.

**Test runner**: the new v1.13.23 suites (v11323, deskgate, gatetime) are in the runner. It hides this computer's own Desktop windows
from the tests.

**At work after the import**: run /smoke (one card, one button slicer, one table) before building anything large.

**Tests**: 41 suites and the regression suite (6 of 6 golden builds).

## v1.13.22 (pbik 0.52.0): the work run's report stage, kit-written measures, and the production check

A general core change, proven on made-up shapes (generic names, no real data). Each point had a failing test first
(tools/pbik/tests/test_v11322.py, 44 tests; shapes in tools/pbik/tests/synth_11322/shapes.py).

**Changed**
- Report-level measures: every one the layout or the project's own report holds is copied into the made-up report as
  it is (same name, table, formula and format; a missing type from its result). Each is evaluated in Desktop with the
  model measures; the run says how many return a value. One that reads what the made-up model doesn't have is listed by
  name (in the list on this computer, never in the report) and its visuals stay; one no visual uses that reads tables
  the report doesn't need is said, not a stop. pbikit/synthreport.py.
- A visual that can't be built is left out with every reference to it (interactions, bookmarks, groups, drill-through
  and any other place), each one removed counted by kind; a group left empty goes too. The rest of the page is built
  and every later stage runs. The person's own layout is never changed (a working copy is used).
- A run that went through every stage with a visual left out is headed "the made-up model was made and every stage
  ran; some parts were left out", not "stopped".
- Kit-written report measures (blind builds): a wireframe field the model has exactly uses the model measure; a close
  match (80% or more alike) is asked in the approval window, "use the model's [X]" by default, never written on its
  own; a missing one is written as a report measure (from the plan's formula, or a plain total, average, minimum,
  maximum or count of the one column its name points to), display folder "Kit-written" and a description that says
  so, never in the model. The window lists each with its formula and the model columns it reads. pbikit/kitmeasures.py.
- Before switching to production (`pbik bind production-check`, and inside the go-live window and `bind live`): every
  reference the report makes (tables, columns with their type, model measures with their result type, report-level
  measures and what they read) is listed and checked against a fresh copy of the production model's definition
  (`--from`, remembered). Anything missing or of another type is named and nothing switches until it is clean. Runs
  after the older checks, which keep their own messages. The fresh copy is required: without one the check stops and
  asks "Export the latest model script and drop it here". Only when the person can't, `gate prepare bind-live
  --use-approved` checks against the approved model description, and the go-live window opens with a warning that the
  production model may have changed (`bind live` on its own never does).
- After switching: `pbik live known-visuals --list` picks up to three key visuals (cards and KPIs on number measures)
  with their filters and asks for the number the original report shows on the same filters; each is compared
  (`live known-visuals <ID>=<number>`, or skip) and only the verdict is said (design/live-check.json). A report-level
  measure is checked by its formula; a filter the check can't repeat is said, to compare by hand.
- `pbik project backup`: a whole copy of the project beside it, "<project>-before-<version>" (never over an earlier
  one); copy only, nothing moved or deleted, allowed by the safety check. docs/guides/project-backup.md says to run
  project steps from a chat opened in the project's own folder.
- From the v1.13.21 review: a count column only summed on a visual isn't offered as a date part (KF-24, first half);
  each table loaded in a way the kit can't make is named in the list on this computer (KF-23); the renamer takes
  `.25` (KF-22); Desktop closed during the check is said as that, and that running it again is enough (KF-20, the
  closed half).

**For the reviewer, please confirm**
- Item 7 finding: before this release the kit already checked every field (columns, model measures, what report-level
  measures read, filter value types) but against the approved model description from intake, not the production
  model at the moment of switching, and measure result types weren't compared. Going live now needs a fresh copy of
  the production model's definition by default (the maintainer's decision); the approved description only after the
  window's warning.

**Desktop check** (2.160.1233.0)
- Large (150 tables; the report needs 58) with the new report-measure page: collect-all 12 of 12 stages, 1 visual left
  out (listed) and its 10 references removed (7 interactions, 2 bookmarks, 1 group). The real run: 12 of 12 stages,
  first open 33 s, 57 tables match the build, 135 relationships with every key found, 55 measures valued, 2 blank with
  nothing picked, 0 fail; report-level measures: 4 return a value, 0 fail; 47 slicers: 43 change a number, 4 have no
  measure on their page that depends on them. The page showed a value in every text card, KPI card and table.
- Small star and wide snowflake: collect-all clean, 12 of 12 stages.

**Older tests changed** (for a reviewer)
- tools/pbik/tests/test_bind.py `BindBase` (also used by test_live): going live gives the sample production model's
  script as the fresh copy; `rename_contract` gives a copy with the same made-up renames, as the production model those
  tests describe has them. No assertion changed.
- tools/tests/test_kit.py `test_related_suites`: a change to bind.py also runs the new suite (it tests the production
  check).
- tools/pbik/tests/synth_11315/acceptance.py (the acceptance shapes, not a test): the large model gets the
  report-measure page.

**Copilot files**: .github/copilot-instructions.md changed with CLAUDE.md (synced).

**Test runner**: the new v1.13.22 suite is in the runner.

**At work after the import**: run /smoke (one card, one button slicer, one table) before building anything large.

**Tests**: 39 suites and the regression suite (5 of 5 golden builds unchanged).

## v1.13.21 (pbik 0.51.0): the work collect-all's findings, and the outside-the-project check

A general core change, proven on made-up shapes (generic names, no real data). Each point had a failing test first
(tools/pbik/tests/test_v11321.py, 67 tests; shapes in tools/pbik/tests/synth_11321/shapes.py).

**Changed**
- Sort order: a label repeated under different order numbers is accepted, as Desktop accepts it. Refused, as Desktop
  refuses them: a sort column that isn't there, a column sorted by itself, two columns that sort each other. A sort
  column worked out from the label it sorts stops with its reason (Desktop opens the model but the table never fills).
  The five Desktop tests are in docs/design/desktop-refusals.md.
- Whole number joined to text: the text codes are plain digits equal to the number side's values (no letters, no ".0",
  no leading zeros), also when the number side is a summarised fact.
- Never a silent placeholder row: a table that can't be made stops the run by name; `--collect-all` leaves it empty and
  lists it.
- The collect-all copy has everything the report stage needs: the project's themes folder and colour settings. A layout
  kept outside design/specs finds its theme too.
- Every stage failure, an exit too, is caught, logged and reported, and collect-all goes on to the next stage.
- The report's format and base theme are the ones the project's Desktop reads (the oldest it names; a 2.155 target gets
  a 2.155 format).
- The window asks only about columns something groups by: a group-by, slicer, sort-by, relationship key, axis, or shown
  in the layout. A count or flag column that measures only add up or compare isn't offered. **For the reviewer**: a column
  a formula sets equal to a shown column of another table (Date[Year] = the year picked in a slicer) counts as a key and
  is asked; a plain limit (>) doesn't count.
- The report's slice: with a layout, only the tables the report needs and what they depend on are built; without one,
  the whole model, and the run says so. The contract keeps the whole model. A date-part column brings its date column.
- The name-free copy replaces decimal numbers too (order and size kept). Also fixed: a formula table that copies whole
  tables kept its columns' names in the copy; the check refused that copy, so nothing got out.
- A model with a small option table asked for approval again on every run: the approval now holds until a label changes.
- Generator version 25.

**The check for edits outside the project (KF-18; tools/hooks/shell_changes.py, guard_user_files.py)**
- It reads what each command does to files, not its words: a redirection, sed -i, Set-Content, git writes, typed-in
  Python and a script file that is run are covered; "del" or "move" in a search or a text being saved raises no alarm.
- **For the reviewer, please confirm**: a path or folder the command itself doesn't tell is refused, never guessed, with
  its own message: write every path out in full and run the same step again. It first stopped a harmless acceptance run
  in the temp folder, because a shortened folder name couldn't be worked out. Looking into that showed a hole: after
  moving to an unknown folder the check judged a change as made in the project. Both are refused now. Paths set earlier in
  the same step are followed (names, written-out loop lists, mktemp, what a listing gives). Over 12,697 past commands, 15
  are refused for this (9 different ones).
- Known gap, kept on purpose: in Python (typed or saved) and other saved scripts, a path worked out as they run is judged
  only by the outside paths the step names; none named: it passes. KF-19 is the follow-up (list changed files outside the
  project after each run).
- After a block the agent stops and asks, never another way (CLAUDE.md, the hook's message).

**Desktop check** (2.160.1233.0, `pbik synth run`)
- Large (147 tables, 443 relationships, 1,064 measures; the report needs 56 tables): collect-all clean, 12 of 12 stages,
  the report built. Then the real run: 213 s, no stops, 12 of 12 stages, first open 25 s (75 s in v1.13.20); 55 tables
  match the build, 134 relationships with every key found, 53 measures valued, 2 blank with nothing picked, 0 fail; 47
  slicers: 43 change a number, 4 have no measure on their page that depends on them. The window asked about 3 columns, none a count
  or flag. All 24 text codes are plain digits and match. Without a layout (collect-all, not opened in Desktop): 147
  tables, clean.
- Small star (5 tables): 51 s, first open 18 s, 4 measures valued, 2 slicers change a number.
- Wide snowflake (15 of 26 tables): 59 s, first open 17 s, 18 relationships with every key found, 2 measures valued, 8
  slicers change a number. Two earlier tries stopped for reasons outside the model: the full tests ran at the same time
  (Desktop took 6 minutes to load), and Desktop was closed during the last check. The report named both wrongly (KF-20).

**Older tests changed** (for a reviewer; each in tools/pbik/tests/)
- test_v1135 `made_up`: the contract is made with the layout (what the report shows decides what is asked).
- test_v11312 `test_a_property_pointing_outside_the_model_stops_by_name`: a missing sort column is refused already at the
  approval, still by name.
- test_v11315 `test_r06_sort_order`: a repeated label passes, a column sorted by itself is refused. `test_a_supported_
  model...`, `test_a_violation_stops...`, `test_problems_in_three_stages...`: the layout shows the extra tables, since only
  the report's slice is built.
- test_v11316 `test_the_run_goes_on_and_the_warning...`: the layout shows the calculated table, for the same reason.
- test_v11318 `days_model`: its measures group by the columns, since only grouped columns are asked.
- test_v11319 `broken_model` shows the table with the fault; `test_a_date_as_number_of_another_date` shows its column in a
  slicer; the stop report's words are "sort column Desktop refuses".
- test_v11320 `check` compares the columns in use and the columns asked separately; `wheel_model` and `query_days` use
  SELECTEDVALUE; the large-shape test adds a slicer.

**Copilot files**: .github/copilot-instructions.md changed with CLAUDE.md (synced).

**Test runner**: the new v1.13.21 suite is in the runner; a change to tools/hooks runs v1132 and v11321 too.

**At work after the import**: run /smoke (one card, one button slicer, one table) before building anything large.

**Tests**: 39 suites and the regression suite (5 of 5 golden builds unchanged); skipped tests each named in the log.

## v1.13.20 (pbik 0.50.0): the v1.13.19 review's five points

A general core change, proven on made-up shapes (generic names, no real data). The new tests (tools/pbik/tests/
test_v11320.py, 33) were shown failing first on v1.13.19: 80 failures and 3 errors across all five points.

**Changed**
- The approval window's lists ignore the mouse wheel, for real this time. The v1.13.19 guard named a type that
  doesn't exist (ComponentModel instead of Windows.Forms), errored on every turn, and the wheel still changed picks.
  The window also recorded "leave as is" as a pick: it compared the option's number with the word "leave". Option
  0 is now always "leave as is" and is never recorded. The test opens the window's own code, sends real mouse-wheel
  messages over a list left on "leave as is" and over one clicked to a pick, then presses Yes. The picks don't move,
  a click still changes a pick, and Yes records only the clicked pick.
- "Read by something" follows DAX's own name rules (pbikit/synthreads.py):
  - A column named without its table, inside a row context, is resolved by that row context's table, for example
    FILTER ( Days, [Year] = 2024 ), SUMX, nested iterators, TOPN, a variable holding a table, or a calculated
    column's own table. A measure of the same name is the measure.
  - A DAX table that copies a table (FILTER, CALCULATETABLE, SELECTCOLUMNS, ADDCOLUMNS, UNION, copies of copies,
    renamed columns) passes a read of its column on to the column it copies.
  - A format formula (formatStringDefinition, any DAX property), a hierarchy level and a group-by count as reads.
  - A reference that can't be resolved counts every column of that name as read: ask rather than skip.
  - The window's count line now names hierarchies and copies.
- The table's query decides a column only when the step is exactly one date part of a date column: Date.Year,
  Date.Month, Date.QuarterOfYear or Date.Day; year x 100 + month; year x 10000 + month x 100 + day; a yyyyMM or
  yyyyMMdd date text turned into a number; a month name. It matches by the column's source name, after comments are
  removed. Anything else ("+ 1", offsets, conditions, a later step that changes or renames the column) is a hint
  only: left as is unless the person picks, and the window shows no query text. A number column that sorts a month
  label is a hint too; left as is, it gets one plain value per label (Desktop's rule), never the month.
- Result types follow DAX's own tables:
  - A whole number with a fixed decimal gives a fixed decimal; with a decimal number, a decimal number.
  - Fixed decimal times decimal number stays fixed decimal.
  - Division gives a decimal number unless a fixed decimal is divided by a whole number.
  - MOD, MAX and MIN take the type their arguments share.
  - TRUNC and ROUND with digits keep the argument's type; CURRENCY is a fixed decimal; FIRSTNONBLANK and
    LASTNONBLANK give their column's type.
  - SELECTEDVALUE, LOOKUPVALUE and DIVIDE share the type with their alternate result.
  - If any branch of an IF, SWITCH or COALESCE can't be typed, the column stops, named, as in v1.13.18. BLANK ()
    says nothing.
- The name-free twin's numbers keep their order and never equal a number the script writes, so the check compares
  every number again. A leaked 500 (or any multiple of 100) is caught. The twin's generic labels still never clash
  with a literal.
- Generator version 24 (the made-up rows change where a sort column or a type changed).

**Desktop check** (2.160.1233.0, `pbik synth run`): the large model has a new measure that reads the month table's
Year without its table name, inside FILTER (Months Of 2024, on a card). The window asked about Month List[Year] (10
read columns, 61 unread, counted). The person picked year of Month End for it, and year for the date table's Year.
Results:
- Done in one run, 432 s, no stops, 12 of 12 stages; first open 75 s (a warning over the 60 s target).
- 140 tables match the build, 441 relationships with every key found.
- 1,048 measures valued, 2 couldn't be checked with nothing picked, 0 fail.
- 45 slicers: 42 change a number; 3 have no measure on their page that depends on them.
- On all 24 month rows the year equals the year of the month end, the yyyymm column agrees, the years run 2020-2025,
  and the new measure (4) equals the direct count.
Small star (5 tables, 73 s, first open 20 s) and wide snowflake (26 tables, 97 s, first open 22 s): no stops, every
key found, every measure valued, every slicer changes a number.

**Older tests changed** (for a reviewer; each in tools/pbik/tests/)
- test_v11318 `test_a_label_computed_from_the_date_and_sorted_by_a_column_is_evidence`, renamed `..._is_a_hint`: a
  number column sorting a FORMAT ( [Date], "mmm" ) label was decided as the month. Point 3 makes only an exact date
  part decide, so it is now a hint, left as is unless picked, with one plain sort value per label.

**Not changed (known)**: a decimal number typed into the script (a typed-in list, a DATATABLE value) is copied into
the name-free twin as it is; whole numbers are replaced. To look at next.

**Test runner**: the new v1.13.20 suite is in the runner.

**At work after the import**: run /smoke (one card, one button slicer, one table) before building anything large.

**Tests**: 38 suites and the regression suite (5 of 5 golden builds unchanged); skipped tests each named in the log.

## v1.13.19 (pbik 0.49.0): what a work collect-all found

A general core change, proven on made-up shapes (generic names, no real data), the new tests shown failing first on
v1.13.18 (32 of the first 34 fail there; the 2 that pass check that a real leaked name or text is still caught).

**Changed**
- An incremental-refresh fact (a basic policy, a rolling window, a source that reads RangeStart / RangeEnd, turns
  them into date text and sends a native query; TMDL or model.bim) is an ordinary query-loaded table: made-up rows
  within the ceiling, one plain partition, the policy and its range partitions never copied. The approval window
  says "refresh policy not copied: N tables", like the data-source links; the RangeStart / RangeEnd expressions are
  left out.
- A column with no stated type takes the type of the column or value it comes from, before the first check
  (pbikit/synthtypes.py, from the formula's parse): a field parameter's table constructor (label text, fields text
  as Desktop writes them, order whole number), SELECTCOLUMNS over GENERATEALL of SUMMARIZECOLUMNS with a named-step
  join (sums decimal, the key text from the typed-in map), display rows from a UNION of two CROSSJOINs (the first
  branch's columns, widened by the second; DATATABLE's stated types), and a calculated column (a whole number times
  100 plus a month number is a whole number). A type that truly can't be worked out still stops, named.
- Columns beside dates, on any table with a date column (not only a marked date table, never by a name): each
  whole-number or text column something reads (a measure, a DAX table, a sort-by, a relationship, a visual) is one
  row in the approval window, left as is unless the person picks a part of a date column they choose: year, month
  number, quarter, day of month, year-month number (yyyymm), date as number (yyyymmdd); month name for text. A
  calculated column that combines the column with a date part is shown as a hint ("year of Month End: Month Sort
  multiplies it by 100 and adds the month of Month End"), never picked for the person. Unread columns are left as is
  and counted. Picks are recorded as part and date column (`year@Month End`); date keys are spread over the dates so
  a month table's years cover the range. Generator version 23.
- The name-free twin's check compares whole names as names, texts and numbers in their own positions; a DAX function
  call is never a name, and the twin's generic labels never reuse a number the script writes. "Field 0032" beside a
  literal 32, or a column named like a DAX function, is no longer a false alarm; a leaked name, number or text is
  still caught, also in a comment or description line.
- When the approval window finds a problem in the rows step, the stop report lists it too, with the same count.
- `synth run --collect-all` reaches every stage: mirror check, bind map, the report build (in the diagnostic
  folder; a visual the build refuses is left out and listed), Desktop open and the slicer checks. A column with no
  type gets a labelled stand-in type (text) so later stages run, and is listed once. The summary says "Stages: N of
  M ran" with each skipped stage and why; the diagnostic Desktop window is closed when the run opened it and nothing
  in it changed.
- Found in the Desktop acceptance runs and fixed: the approval window's lists changed their pick when the mouse
  wheel scrolled the rows over them (a year pick became a month number); the lists now ignore the wheel and the rows
  scroll instead. The run's wait read the window's answer while it was being written (empty) and stopped with a
  JSON error; it now looks again until the answer is whole.

**Desktop check** (2.160.1233.0): the large model with every new shape (141 tables, 441 relationships, 1,049
measures, 16 incremental-refresh facts, a field parameter, a summarised table, a display-rows table, a month table
and a reporting-period table not marked as date tables, a year slicer on the month table's year).
`pbik synth run --collect-all`: diagnostic clean, 12 of 12 stages ran, the diagnostic window closed. `pbik synth
run`: done in one run, 409 s, no stops, first open 74 s (a warning over the 60 s target), 140 tables match the build,
441 relationships with every key found, 1,047 measures valued, 2 couldn't be checked with nothing picked, 0 fail; 45
slicers: 42 change a number, 3 have no measure on their page that depends on them. The window asked only about the
10 read columns beside dates (61 unread, counted); the person picked Month List[Year] = year of Month End (and the
date table's Year = year): the year slicer's column holds 2020-2025, and on all 24 month rows the year equals the year
of the month end and the yyyymm column (Month Sort) agrees with it. The 16 refresh facts were written with one plain
partition each and no policy. Small star (5 tables, 129 s, first open 24 s) and wide snowflake (26 tables, 110 s,
first open 23 s): no stops, every key found, every measure valued, every slicer changes a number.

**Older tests changed** (for a reviewer; each in tools/pbik/tests/)
- test_v11311 `test_a_type_that_cant_be_found_stops_and_names_the_column` and `test_never_text_by_default`: their
  column was `SELECTEDVALUE ( [Date] )`, which now takes the date column's type; it is now a number on one branch and
  text on the other, a type that truly can't be worked out. Same checks.
- test_v11318 `days_model`: the fixture's fact reads each date-table column with a measure, because a column nothing
  reads is now counted, not asked; `test_no_evidence_...` expects the two new options (yyyymm, yyyymmdd).
- The window's older test stand-ins (test_live, test_phase1) are unchanged: the run gives a stand-in without the date
  rows argument its details again.

**Test runner**: the new v1.13.19 suite is in the runner.

**At work after the import**: run /smoke (one card, one button slicer, one table) before building anything large.

**Tests**: 37 suites and the regression suite (5 of 5 golden builds unchanged); skipped tests each named in the log.

## v1.13.18 (pbik 0.48.0): the v1.13.17 review's four points

A general core change, proven on made-up fixtures (generic names, no real data), the new tests shown failing first on
v1.13.17.

**Changed**
- Every hard error together again (as in v1.13.16): the rows step, the load check, the approval refusal, the approval
  window and `synth run`'s stop report run every check, collect every problem and list them all, numbered, with
  counts by kind: "3 problems (1 column with no type, 2 joins across types)". A column with no type hides nothing.
  A one-row stand-in for a table that stopped no longer adds a floor problem of its own.
- A made-up date table's columns are never filled by their position or their name. The approval window shows one
  row per whole-number or text column of the date table, each with its own list: leave as is (the default), year,
  month number, month name (text columns only), quarter, day of month. Nothing is filled unless the person picks it.
  Where the script gives evidence (the query computes the column from the date, a label made from the date is sorted
  by it, a text column is sorted by a column filled from the date) the row is shown as already decided, with the
  reason. The picks are recorded in the contract (`dateChoices`) before the approval and kept on the next run;
  `synth run` makes the rows again with them and checks every invariant again ("date picks" stage). The one box of
  v1.13.16 and its "yes+fill" answer are gone.
- The slice check leaves the date table's open columns as they are (it has no person to pick) and says so; a
  measure left blank because it compares such a column with a year or month says which column, never "cause
  couldn't be determined".
- Default row counts said as they are: a fact gets 3,000 rows in total by default (not per year), within the 10,000
  ceiling and the slicer floor; a lookup 24, a map 2 per key, a typed-in table its own rows; `rowsPerYear` or a
  table's `rows` hint sets a fact's size.
- Removed: the label list (tools/pbik/rules/labels.json) and the value helper's name code (pool_for, label_entry,
  is_flag), the writer's name patterns (ID_RE, DATEID_RE, YEAR_RE, END_RE, START_RE, FACT_ROWS_PER_YEAR). A field
  parameter's roles come from its source columns (`[ValueN]`), not from names. A test reads every value module and
  fails on any match of a column name.
- Generator version 22: a made-up model made by an older kit is made again on the next build.

**Desktop check** (2.160.1233.0, `pbik synth run`, one run): the large model (111 tables, 39,587 rows), done in
421 s with no stops, first open 57 s, 110 tables match the build, 404 relationships with every key found, 1,019
measures valued, 0 fail, 43 slicers: 41 change a number, 2 have no measure on their page that depends on them. The
person picked Year = year, Month Number = month number, Month = month name in the window: the Year slicer lists
2020-2025, Month Number holds 1 to 12, Month the month names, and all 2,192 date rows agree with their date.

**Older tests changed** (for a reviewer; each in tools/pbik/tests/)
- test_v11314 `test_the_hard_error_is_listed_and_the_others_never_happen`: restored as
  `test_three_errors_are_listed_together` at full strength (3 problems, counts by kind, every one numbered, no
  "more"); its fixture (synth_11314/fixtures.py `three_errors`) has a second join across types and a column with no
  type. The approve and window tests in the same class say "3 problems".
- test_v11314 `test_nothing_is_written`: it only refused because nothing was approved; it now also checks the rows
  step itself refuses with all three.
- test_v11316 date-value tests (the one grouped box, filled in script order): retired with the box; every case is
  tested again in test_v11318 `DateChoicesPickedOnly`.
- test_v1135 `made_up`: the fixture's approval picks Year = year and Month Number = month number, as a person
  would; `test_years_and_date_ids` checks Month follows as month names, and its two lines on DATEID_RE (removed) are
  gone. `test_option_tables_get_real_labels`: the three checks of the removed label list are gone.
- test_v1139 `test_default_rows_per_year`: renamed `test_rows_per_year_sets_the_fact_size`; the default itself is
  checked in test_v11318 `DefaultRows` without the test setting it.
- test_v1136 `test_three_forms_same_slice_and_results`: "Selected Year Paid" is blank in the slice check (Date[Year]
  left as is); the other 12 measures still have values.
- test_walkthrough `test_the_window_script`: checks the window's date rows (each starts at "leave as is") instead of
  the one box.

**Test runner**: the new v1.13.18 suite is in the runner.

**At work after the import**: run /smoke (one card, one button slicer, one table) before building anything large.

**Tests**: 36 suites and the regression suite (5 of 5 golden builds unchanged); 2 skipped, each named in the log.

## v1.13.17 (pbik 0.47.0): one route for made-up models

A general core change, proven on made-up fixtures (generic names, no real data), the new tests shown failing first on
v1.13.16.

**Changed**
- One route: every made-up model's rows come from the one-run pipeline (synthpipe.build), whichever step writes it:
  `pbik synth run`, `pbik build` keeping the model up to date with the plan, go-live prep, model packs, the slice
  check and the measure and load checks. `pbik synth make`, `synth generate` and `synth check` refuse (exit 2) and
  point to `pbik synth run`.
- No route fills a column from its name. The older name-based helpers are gone (a date table's year, month and day
  columns by name, yyyymmdd keys by name, labels picked by a column's name). Generator version 21: a made-up model
  made by an older kit is made again on the next build.
- The instructions, the Copilot copy, the main flow's build step and the pbik guide name `pbik synth run` for
  "make the made-up model".
- The kit's own date table (route C) works out Year, Month No, Month and Month Start from the date by formula.

**The pipeline took on the plan's settings** (all by type, format or formula, never by name)
- Planned measures and columns (a planned column carries `PBIK_Planned`, like a planned measure), the layout's filter
  values, a table's `values`, `rows`, `rowsPerYear`, `trend`, `seasonality` and `monthEnd`, facts joined only through
  automatic date tables, and whole-year date ranges.
- A value the formulas compare a column with ("Drug") is kept at a realistic share beside neutral values of the same
  type, never on every row, and never a word in a number column.
- A date column whose format shows a time gets times of day.
- A query-loaded table on the many side only, with no numbers or dates of its own and no measure counting it, is a
  map (2 rows per key of its lookup, said), not a fact.
- A fact short of the slicer floor grows straight to 3 x its one side's rows.
- The same named stops as `synth run` before building (a column whose type the script doesn't give; keys joined
  across types) and the same invariants after it, naming the table and column.
- The slice check checks as if the date box were ticked when the script leaves it open, and says so; the approval
  window still asks.

**Test runner**: the v1.13.16 suite and the new v1.13.17 suite are in the runner; a test fails if any test file is
missing from it; the log names every skipped test with its reason.

**Fixtures corrected** (they held what Desktop refuses, which the older route let through): a calculated table's
column sources written as Desktop writes them (`[Name]`, or `Table[Column]` for a column taken as is), a date table
with a real formula, a declared type that matches its DATATABLE.

**Older tests changed** (for a reviewer; each in tools/pbik/tests/)
- Checked name-based behaviour (rewritten to check what holds without names, or retired with the helper):
  - test_v1139 A1 `test_month_end_id_keys_are_yyyymmdd_on_both_sides`: now
    `test_month_end_id_keys_are_unique_and_found_never_read_from_the_name`.
  - test_v1139 A1 `test_the_type_decides_never_the_name`: retired (date_part, is_date_id, id_day are gone;
    test_v11317 checks they're gone).
  - test_v1139 A2 `test_a_daily_id_key_is_unique`: unique and found; no longer one row per day or a day of month
    because of the name.
  - test_v1139 A4 `test_year_is_the_dates_year_even_with_a_fixed_year_list`: now
    `test_the_plans_year_values_are_in_the_rows`.
  - test_v1139 A4 `test_disconnected_year_table_has_each_year_once`: now `test_disconnected_year_table_is_whole_numbers`.
  - test_v1135 `test_years_and_date_ids`: DateKey is a unique key (not yyyymmdd by name); Year comes from the ticked
    date box, which the fixture's approval (`made_up`) now records, as a person would.
  - test_v1135 `test_option_tables_get_real_labels`: the formulas' labels are present with one label per ID (no label
    list picked by a column's name; group labels need not be unique).
  - test_v1135 `test_values_present_in_realistic_shares`: "Y" at a realistic share beside other values (no "N"
    guessed from it).
  - test_v111 `test_month_number_is_no_id`: retired (consistent_rows is gone).
  - test_v1137 `test_model_rules`: the check that fact date keys are yyyymmdd numbers is removed (the relationship
    check in the same test still finds every key).
- Fixture Desktop refuses (corrected; the tests themselves unchanged unless named):
  - synth_sample Calendar.tmdl: a calculated table's column sources as `[Date]`, `[Year]`, ... (synth, bind, live,
    v112, walkthrough).
  - big_model.py: the calendar's column sources the same way (live, phase1).
  - synth_11314/fixtures.py: group_join and cross_join columns taken as is written `Table[Column]` (v11314).
  - test_v111 `_desk_project`: the date table's formula named a table that doesn't exist (now a CALENDAR formula),
    and Channel[SLA Days] was declared text while its DATATABLE makes whole numbers (now whole number);
    `test_ensure_makes_then_keeps_the_model` expects the kept CALENDAR formula and any ID, not 1000 and up.
- Other (older-route behaviour the one route replaces):
  - test_v1137 `test_make_is_one_command_with_one_short_line`: `synth make` refuses (exit 2) and points to `synth run`.
  - test_v1135 `test_blank_measure_fixed_before_approval`: "Drug" is kept from the start, so no later fix is needed.
  - test_v1139 A5 `test_a_model_desktop_would_refuse_is_never_written` and `test_the_check_runs_before_approval_and_is_said`:
    now `test_a_repeated_plan_value_never_repeats_a_key` (a repeated plan value can no longer make a duplicate key).
  - test_v1139 B6 `test_a_dax_table_over_the_cap_is_refused_by_name`: now `test_a_dax_table_stays_within_the_ceiling`
    (`maxTableRows` gave way to the pipeline's ceiling, which shrinks instead of refusing).
  - test_v1139 B6 `test_estimates`: expected sizes from the made-up row counts, not fixed numbers.
  - test_v1139 B7 `test_default_rows_per_year`: sets rowsPerYear (the pipeline's default fact is 3,000 rows).
  - test_v11311 `test_a_type_that_cant_be_found_stops_and_names_the_column` and `test_never_text_by_default`: the
    named stop comes at approval, before building, instead of at the slice.
  - test_v11314 `test_three_errors_are_listed_together`: now `test_the_hard_error_is_listed_and_the_others_never_happen`
    (an oversized DAX table is shrunk and a word never reaches a number column, so one error is left);
    `test_nothing_is_written` (the writer refuses), `test_approve_refuses_when_the_model_wont_load` and
    `test_the_window_offers_no_yes` expect that one problem.

**Known issues** (docs/design/synth-features.md)
- The kit can't close Desktop after a run: close it yourself (File > Close, Don't save) before the next run.
- A lookup table may be shrunk when it didn't need to be (cause not pinned down yet).
- A DAX table that groups a fact and then joins row by row is built by the kit's own evaluator before it is shrunk
  to the ceiling: slow on big inputs (minutes). Unchanged from v1.13.15; now also on the build step.

**Copilot**: CLAUDE.md and the main flow changed; the Copilot copy is synced (`python tools/copilot/sync.py`).

**At work after the import**: a made-up model made by v1.13.16 or older is made again on the next build (generator
version 21). Run /smoke (one card, one button slicer, one table) before building anything large.

**Tests**: 34 suites and the regression suite (5 of 5 golden builds unchanged); 2 skipped, each named in the log (the missing-bridge test while Desktop was open; the installed-Node test, which needs PBIK_REAL_MACHINE=1). New suite v11317 (one route, the runner, the docs), shown failing first on v1.13.16 (13 of 13). The kit suite's version check reads the core manifest, so it passes once the core is released. Desktop 2.160.1233.0: the small star by `pbik synth run`, one run, approved in the window: 84 s, first open 25 s, 4 relationships with every key found, 4 measures valued, 2 of 2 slicers change a number.

## v1.13.16 (pbik 0.46.0): the independent review's five points

A general core fix, proven on made-up fixtures (generic names, no real data), each shown failing first, then the three
acceptance models opened in Desktop 2.160.1233.0.

**Fixed**
- `pbik synth run --layout` never changes a file outside the project: a layout from outside is copied into the project
  (design/specs/synth-layout.json) and the run works on the copy; the visual map is always the project's own. A test
  checks the original is byte-for-byte unchanged and nothing is added beside it.
- A relationship whose many-side key the engine builds (a calculated column, or a calculated table's column) may have
  keys the one side lacks: a counted warning ("N keys don't match; Desktop adds a blank row") in the approval window,
  the summary and the Desktop check, not a stop. Keys the kit makes must all match: still a hard rule.
- A made-up date table's whole-number columns are never decided by name. Filled from the date on the script's evidence
  (the table's query computes them with Date.Year / Date.Month / Date.QuarterOfYear / Date.Day, or a label computed
  from the date with a one-part format string is sorted by them). With no evidence, the approval window shows one
  unticked box: "fill these whole-number columns from the date column's year and month numbers?", the columns offered
  in script order (no typed code for it). Both answers are checked against every invariant before the window opens;
  the answer is recorded in the contract (`datePlaceholders.choice`), covered by the approval and kept on the next run.
- A clean `--collect-all` says "diagnostic clean (not usable, cannot be approved)" (exit 5), never ok.
- The open-time note (docs/design/synth-features.md) says only what was measured, the run's own clock; the earlier
  estimate of where the time goes inside Desktop is withdrawn (no trace of it was saved).

**Known issues** (docs/design/synth-features.md)
- The kit can't close Desktop after a run: the recalculation leaves unsaved changes, so close it yourself (File >
  Close, Don't save) before the next run.
- A lookup table may be shrunk when it didn't need to be (cause not pinned down yet).
- The older `pbik synth make` route still picks a date table's year, month and day columns by name; `pbik synth run`
  never does.

**Copilot**: no CLAUDE.md, rules or command changes.

**At work after the import**: nothing to redo. Run /smoke (one card, one button slicer, one table) before building
anything large.

**Tests**: all suites (new suite v11316: outside layout, engine keys, date values, collect-all wording; the
walkthrough window-script test follows the new box) and the regression suite (5 of 5 unchanged).

## v1.13.15 (pbik 0.45.0): the made-up model works in one run

A general core change, proven on made-up fixtures (generic names, no real data), each bug shown failing first.

**Added**
- `pbik synth run`: the model script to the report open in Desktop in one command (pre-check, contract, ordered
  build, invariants, approval, write, mirror check, report, bind map, open, known-number check), one summary with each
  stage's time and a run log with no names. A stop writes a stop report with no names and a made-up fixture of the
  shape that stopped (`pbik synth stop-report`).
- The ordered build (synthpipe.py): tables classified by how the script defines them, ordered by what reads what,
  dimensions before facts, every foreign key from its one side's real keys, DAX tables built in the engine and
  shrunk through their inputs when over the ceiling. Hard rules as named constants: 10,000 rows per made-up table,
  script-fixed tables never shrunk (listed in the approval window), every slicer value at least 3 times per fact,
  nothing decided by a name, nothing guessed.
- The invariants (synthinvariants.py), checked together before approval; any violation means no Yes.
- `--collect-all` (diagnostic only), `pbik synth pieces`, `pbik synth precheck`, `pbik synth shapes`,
  `pbik synth twin`.
- The Desktop refusal catalogue (refusals.py, docs/design/desktop-refusals.md: 9 kinds, a test each) and the features
  matrix (docs/design/synth-features.md).

**Changed**
- The local DAX engine: a table constructor of several columns in DATATABLE, NATURALINNERJOIN and
  NATURALLEFTOUTERJOIN, GENERATE over an empty table, TOPN by text, a DAX table with two columns of one name or
  without a declared column now stops by kind; relationship lookups cached (a 98-table build 32 s to 4 s).
- A quoted one-word table name in a formula is found (a circle of DAX tables went unseen).
- The slicer check gives one reason per slicer that changes nothing, with counts.

**Found in Desktop (2.160.1233.0) and fixed, each with a test first**
- DAX table column source names follow Desktop's rule exactly (Table[Column] for a column taken as is, [Name] for
  one the formula makes, case ignored); a wrong one is refusal R-09, caught before the model is written.
- `pbik synth run` stops with a stop report when Desktop refuses the model or stops answering within a set time,
  instead of waiting.
- The engine rejects what DAX rejects: UNION, INTERSECT and EXCEPT over different column counts, and a natural join
  of columns from different tables (also when SELECTCOLUMNS renamed them).
- The first-open time is a recorded result with a warning above 60 s, not a stop; real stops stay stops.
- An empty table counts 0 rows in the Desktop check (Desktop answers blank).

**Copilot**: no CLAUDE.md, rules or command changes.

**At work after the import**: nothing to redo. `pbik synth make` still works as before; `pbik synth run` is the new
one-command route. Run /smoke (one card, one button slicer, one table) before building anything large.

**Tests**: all suites (new suite v11315: ordered build, invariants, refusal catalogue, shapes, pre-check and stop
report, one run, collect-all, pieces, twin, slicer reasons) and the regression suite.

## v1.13.14 (pbik 0.44.0): the made-up model's load check, rebuilt on a large model

A general core fix, proven on made-up fixtures (generic names, no real data), each shown failing on v1.13.13 first
and then opened in Desktop 2.160.1233.0, plus a 98-table scale rehearsal.

**Changed**
- Size estimate: a group-then-join is sized by the average matches per key and a grouping by its home table's rows
  (a calculated table estimated at 96,000 rows built 10,447 in Desktop, under the new estimate of 16,000). A real
  cross join is still refused. NATURALINNERJOIN and a map read through SELECTCOLUMNS are sized too.
- Keys before dates: a many-side key copies the one side's keys before any date-part rule, and a table is a date table
  only by its marking or a date join, never by its name (a calendar-named query table with month keys found none of
  its 1,826 keys before; all now).
- The slicer check compares only measures that depend on the slicer's field; a page with none says "couldn't be
  checked" with a count, not "may not work".
- Approval: every load problem is listed at once with counts; the approve step refuses while any is left, and the
  approval window shows them with no Yes (only Close) and records "declined".
- Sweep fixes: a query-loaded map table gets two rows per key (it was sized like a fact and refused); the type hint
  fixer never puts text into a number or a one-side key; a cross-type join no longer stops the other checks.
- Speed: the measure engine skips relationship work when no filter is set (the scale load check 340 s to 29 s).
- Made-up rows version 20: existing made-up models are made again on next use (said first).

**Copilot**: no CLAUDE.md, rules or command changes.

**At work after the import**: nothing to redo; a made-up model refused before for size can now be made
(`pbik synth make`). Run /smoke (one card, one button slicer, one table) before building anything large.

**Tests**: all suites (new suite v11314: size estimate, keys first, slicer check, won't-load approval, sweep fixes)
and the regression suite (5 of 5 unchanged). Lesson D-13 updated (no new lesson; dax.md shorter).

## v1.13.13 (pbik 0.43.0): join keys across number types

A general core fix, proven on made-up fixtures (generic names, no real data), each shown failing on v1.13.12 first
and then opened in Desktop 2.160.1151.0.

**Changed**
- A whole-number key and a decimal-number key now join (synthload.cross_type): before, the load check accepted only a
  whole number with its text, so a model whose fact table has a decimal key on a whole-number dimension key was
  refused and never written, though the real model loads. Each side keeps its type as written; the made-up keys are
  equal whole numbers (`3` on one side, `3.0` on the other). A key with a fraction on a whole-number side stops by name.
- A fixed-decimal key joins only a fixed-decimal key: in Desktop a fixed decimal joined to a whole or a decimal number
  matched no key at all, so those pairs stay refused, now with that reason. A date with a text, or a number with a
  date, stays refused; both columns are named.
- A calculated table's key with no type in the script takes its source column's type (as before). An IF, SWITCH or
  COALESCE whose branches are a number and a text no longer takes the type of a same-named column: the slice stops and
  names the column.
- Tests: the layers suite's no-layer test accepts the automatic Edge fallback on a laptop without the downloaded
  browser, and compares only the browser choice, so a failure never prints the machine's settings.

**Copilot**: no CLAUDE.md, rules or command changes.

**At work after the import**: nothing to redo; a made-up model refused before for a decimal-on-whole join can now be
made (`pbik synth make`). Run /smoke (one card, one button slicer, one table) before building anything large.

**Tests**: all suites (new suite v11313: number-key joins, the refused pairs, an untyped calculated key) and the
regression suite. Lesson D-13 updated (join keys keep their types). Roadmap KF-16 left open (not reproduced).

## v1.13.12 (pbik 0.42.0): the made-up model copies every property

A general core fix, proven on made-up fixtures (generic names, no real data), each shown failing on v1.13.11 first
and then opened in Desktop 2.160.1151.0.

**Changed**
- Copy by default (pbikit/synthprops.py): `synth contract` records every property of every table, column, measure,
  hierarchy, level, relationship, the model and the database as the script writes it, descriptions too (contract
  version 2), and `synth generate` writes them back as written. Before, a fixed list was copied: formats were lost
  when a contract came from an older kit (three `#,0` columns), calculation-group formats, descriptions, display
  folders, KPIs, detail rows, dynamic formats, calendars and DAX functions were dropped, and some properties were
  invented (a date format, summarize-by, measure formats).
- One EXCEPTIONS list says what is left out and why (lineage tags, the query partition, query and connection text,
  model-level roles, perspectives, cultures, expressions and data sources, what lies outside the slice, functions
  nothing calls). A property the kit doesn't know is copied as written and said. A property that points at a column
  pulls it into the slice, or stops and names it.
- The mirror check compares every property against the script, read again on its own, and names table, column and
  property. On the kitchen-sink fixture the old output had 52 findings under the new check and 1 under the old one.
- `pbik synth props` prints the inventory: every property per object kind, read, copied, compared, or why not.
- The kit's own planned measures still get thousands separators; a real measure keeps exactly its own format.

**Copilot**: no CLAUDE.md, rules or command changes.

**At work after the import**: an approved contract made by an older kit is refused with "make the contract again":
run `pbik synth contract` and approve it again (it now carries every property). Made-up rows version 19: each
project's made-up model is made again on its next use. Run /smoke (one card, one button slicer, one table) before
building anything large.

**Tests**: all suites (new suite v11312: every format kind, the three-column case, the kitchen sink, copy rules,
any single property removed is named) and the regression suite. Lessons D-13 and D-17 rewritten (copy by default;
the mirror check compares everything).

## v1.13.11 (pbik 0.41.0): the made-up model mirrors the real model script

A general core fix, proven on five made-up fixture models (generic names, no real data), each shown failing on
v1.13.10 first and then opened in Desktop 2.160.1151.0.

**Changed**
- Types: every column keeps the type the script writes; nothing is unified across a relationship or guessed. A
  missing type is worked out from where the column comes from (a DAX table's source column, a constructor's
  literals, a VAR's RETURN); otherwise the slice stops and names the column. Keys of different types (a whole number
  and text) are matched by value, as Desktop does; other pairs are an error.
- Structure copied from the script: hidden tables and columns, keys, data categories, format strings, summarize-by,
  annotations (never ones holding query or connection text), hierarchies, sort-by only where the script has one,
  date-part joins. A calculated table that reads other tables keeps them and its own DAX and column sources.
- The mirror check (pbikit/synthmirror.py) runs after `synth generate`, `synth make` and `synth verify`: the written
  model against the script, types, structure and every relationship; any difference fails the step.
- Automatic date/time: its tables are never copied (Desktop doesn't rebuild them in a made-up model). Each date
  column whose levels a visual uses gets one hidden date table joined on the date part; time-of-day rows find their
  date. Layout binding `{dateLevel: "Table[Date]", level: "Year"}` binds it (on a live model the automatic
  hierarchy form, unverified: roadmap gap 39, known-gaps Q-6).
- Measures-only tables: one hidden placeholder column, no rows, no query copied.
- A calculated lookup with an extra row ("Others"): every member once plus the extra row once; a clashing member is
  renamed and said; the selections check picks a member and the extra row.
- Date/time columns whose format shows a time get times of day.
- A table visual bound to hierarchy levels marks no level active (Desktop showed only the active one).
- KF-13: the radial clock's slices are centred on their hour labels (committed after v1.13.10, released here).

**Copilot**: no CLAUDE.md, rules or command changes.

**At work after the import**: made-up rows version 18: each project's made-up model is made again on its next use,
and an approved contract shows changes since approval (it now carries the structure): approve it again. Run /smoke
(one card, one button slicer, one table) before building anything large.

**Tests**: all suites (new suite v11311: five fixture shapes, the no-unify and no-guess rules, the mirror check) and
the regression suite. Lessons D-13 to D-17.

## v1.13.10 (pbik 0.40.0): the radial clock, light glass, custom cards and card text sizes

From a public-data demo build (a one-day-in-the-sky report). Every fix is general; nothing is specific to that build.

**Added**
- tools/appvisuals/starters/radial-clock (`pbik visual new <name> --from radial-clock`): a 24-hour dial, slice
  length a count and colour a rate in six fixed steps; sweep and two-dial split openings, a busiest-hour pulse, click
  to filter with a Clear chip, keyboard, report-page tooltips, reduce motion. Harness scenarios on made-up rows with
  golden screenshots. docs/patterns/radial-clock.md, in the pattern indexes, app-visuals.md and /plan.
- design/themes/presets/light-glass.json (pale sky-to-white gradient canvas, frosted white panels, navy text, one
  amber accent; every pair AA) and design/scripts/gen_wallpaper.py (the gradient wallpaper from tokens
  `canvasGradient`); gen_tokens copies a preset's glass and gradient.
- Card style `custom`: a project's own SVG card measure (`cardStyle.expression`) through the card path, checked for
  an SVG data URI and `%23` colours.
- SVG card text sizes (`cardstyles.TEXT_PX`, KF-11): title 16 px, subtitle 13, main value 34, A-vs-B values 28,
  comparison and change lines 13, axis and peak labels 12, nothing under 12. Every style redrawn to fit (ranked bars
  limit their rows to the chart's height, labelled charts get a label row). `pbik validate` warns on any card image
  measure, a custom style's too, with text under 12 px.

**Changed**
- Data classification: public and internal data (route A or live) allow screenshots and number checks; restricted
  and unknown don't. A layer can narrow the list (`dataClassification.realDataScreenshots`).
- Harness: the run.mjs error split's line break (a v1.13.9 regression); a test that every harness script parses.
- Roadmap: kit fixes KF-1 to KF-12 from the build, KF-4 (model check passed two TMDL layouts Desktop refused) first.

**Copilot**: .claude/commands/start.md and plan.md changed; synced.

**At work after the import**: SVG cards built before this release draw their small text larger on the next build;
check that long titles still fit. Run /smoke (one card, one button slicer, one table) before building anything large.

**Tests**: all suites (new tests in v113: card text sizes, radial clock starter, harness scripts parse) and the
regression suite.

## v1.13.9 (pbik 0.39.0): made-up models that load, open fast and click

From a real made-up model build on a large restricted model at work. Every fix is general; nothing is specific to
that model.

**Added**
- tools/pbik/pbikit/synthload.py: the load check before a made-up model is written and before its approval (values of
  the column's type, one key type per relationship, unique and non-blank keys on the one side, keys found on both
  sides, one sort value per label, a 500,000-row cap per table refused by name, `maxTableRows` in generate.json), and
  the expected open size with a slow-open warning (never queries Desktop while it opens, never runs a trace).
- tools/pbik/pbikit/synthselect.py: the selections check: every slicer lists values under the report, page and
  visual filters, and picking one changes a number on its page.
- `pbik synth after-write --add "<pbik command>"`: a step run after every write of the made-up model.
- design/specs/contract.approved.json: the last approved model description, so the approval window and
  `synth contract` list what changed since.

**Changed**
- Made-up values (generator 17): the column's type decides (a month name never in a whole-number ID; date IDs are
  yyyymmdd; a foreign key copies the other side); a "Day" key is never a day of month; a year is its row's date's
  year; a typed-in table keeps its row count; 1,200 fact rows per year (`rowsPerYear`), and changing it rewrites the
  model; the values the layout's filters keep (a toggle) are in the rows.
- pbik build: every button slicer starts from the clean button-slicer template; the named template's saved
  selection, filters and sync group are dropped (Desktop test: a leftover hidden filter on a table the model doesn't
  have broke every click). A filter whose value is still to be asked for is left out.
- `pbik from-report`: report and page filters come along (option values only; other values asked for by field), and
  report-level measures (reportExtensions.json) are followed into the model, here and in `synth slice-check`.
- The measure check: SUMMARIZECOLUMNS is worked out; a condition across two tables is "not checked" with the reason.
- `pbik references`: every filter and bookmark value and bookmark name becomes a placeholder, unless it is an option
  label of the approved model.
- A rewrite of the made-up model is said first, with the reason (build and `synth make`).
- The engine dependency route: the time limit scales with the model (`PBIK_ENGINE_TIMEOUT`), says "timed out after
  N s", and removes its temporary model when stopped; it never asks while Desktop is still opening.
- A build from a side layout (the smoke page) adds its fields to the project's layout: the made-up model keeps every
  page's tables.
- The harness gets the installed browser by its own path (Chrome under Program Files (x86)); a browser policy block
  is said plainly. svg_to_png finds Edge or Chrome in either Program Files folder.
- Tests: the Chrome lookup uses a temp folder for the drive; the full app-visual route test runs only with
  PBIK_REAL_MACHINE=1.

**Copilot**: .claude/rules/pbik.md has one new paragraph (button slicer clicks); synced.

**At work after the import**: made-up models are made again on next use (generator 17), said first. A model whose
approval was given before asks once more only if its description changed; the window lists what changed. Run /smoke
(one card, one button slicer, one table) before building anything large.

**Tests**: all suites (new suite v1139) and the regression suite.

## v1.13.8 (pbik 0.38.1): the dependency model only on Desktop's own local engine

**Changed**
- tools/pbik/pbikit/enginedeps.py: the engine route uses only the Analysis Services engines a running Power BI
  Desktop started on this machine (msmdsrv.exe whose parent is PBIDesktop.exe, listening on 127.0.0.1 / ::1). Never
  a port file a closed Desktop left, a port a caller names, or another Analysis Services install. Published and
  live-connected models are reached by a URL, which this route never builds (enginedeps.ps1 connects to
  `localhost:<number>` only).
- enginedeps.ps1: when the engine holds no local model (a live-connected report), it refuses (exit 4) before
  creating anything; pbik reads the DAX text instead and says why ("the open report has no local model, likely
  live-connected").
- tools/pbik/tests/test_v1137.py: four tests (refusal and its text fallback, no Desktop engine, only engines Desktop
  started, localhost only and refusal before creating).

**Copilot**: nothing to sync.

**At work after the import**: nothing to approve again; no made-up model is made again. The refusal was tested with a
simulated script result: if a live-connected report is open at work, "check slice <script> for <measures>" should end
in a "dependencies: DAX text" line naming the live connection.

**Tests**: v1137, v1136, v1135, synth and the regression suite.

## v1.13.7 (pbik 0.38.0): made-up model generation for any model, fast and cheap

**Added**
- `pbik synth make --layout <layout.json> --name <Report>` ("make the made-up model"): slice, check, fix and write
  as one step; the agent reads only its result (one line, plus one line per failure and per limit reached).
- tools/pbik/pbikit/enginedeps.py and enginedeps.ps1: the slice follows the Power BI engine's own dependency map.
  With Desktop open, a copy of the model's definition (names, types, DAX, relationships, calculation groups; every
  table empty, no data source, no refreshable partition) is made as a separate temporary database on Desktop's engine
  (`PBIK_Deps_...`), recalculated (Calculate only), asked for INFO.CALCDEPENDENCY (else the DISCOVER_CALC_DEPENDENCY
  view, said) and deleted at once; the person's own model is never touched. Objects the engine can't resolve, and
  every object when Desktop is closed, are read from the DAX text (said). `PBIK_ENGINE_DEPS=off` turns it off.
- tools/pbik/tests/synth_zoo/zoo.py: the pattern zoo (bridge, role-playing dates, many-to-many, calculation group,
  field parameter, TREATAS, time intelligence, selections); tools/pbik/tests/test_v1137.py (suite `v1137`).

**Changed**
- Blank reasons are honest: a cause is named only when the rows show it; otherwise "cause couldn't be determined".
- A limit far outside a column's made-up range (> 1,000,000 on amounts, = -999,999,999) is left unmet and its
  measure listed as possibly blank with that reason; the column keeps realistic values (made-up rows change:
  generator 15).
- Date tables keep their date column, run whole years with every day, and are marked (`dataCategory: Time`,
  `isKey`). Calculation groups and field-parameter markers are read (TMDL and model.bim), kept in the contract,
  written back as is, and applied by the local check (`SELECTEDMEASURE`).
- The check: a key per measure (only changed measures run again), hard limits (3 fix rounds, 5-minute cap, 3,000
  selection combinations a measure; reached limits listed, never looped). The build path checks and fixes before it
  writes the made-up model, so it is written once.
- `.pbik/log.jsonl`: every line has the seconds the command took; `synth make` adds its counts.

**Copilot**: `python tools/copilot/sync.py` (CLAUDE.md gained the "make the made-up model" phrase).

**At work after the import**: a contract made before 1.13.7 from a model with a calculation group, a field parameter or hidden
columns in a DAX table changes (those are now kept), so it asks for one new approval. Then "continue my report": the made-up model is made
again (generator 15: whole-year date table, far-off limits). Check the engine route once on Desktop 2.155: with a report open, "check slice <script> for <measures>" must end in "dependencies: engine"; if it says DAX text, the reason line says why (the fallback still works).

**Tests**: every suite and the regression suite; the new `v1137` suite (its live engine tests run only while Desktop
is open).

## v1.13.6 (pbik 0.37.0): made-up model gaps from a rebuild at work

Gaps found rebuilding a real made-up model on 1.13.5 at work, rebuilt generally in the core (no work content).

**Added**: `pbik synth slice-check <script> --measures ... | --wireframe <file>` ("check slice <script> for <measures
or wireframe>"): builds only the slice those measures need, checks each (pass / blank / error with the likely cause
and the time), no report needed, nothing written, no values shown; tools/pbik/tests/test_v1136.py and
tools/pbik/tests/synth_whole/forms.py (the made-up fixture as a .SemanticModel folder and a model.bim; suite `v1136`).

**Changed**:
- A calculated column's bare names (`[Num] & " - " & [Name]`) are its own table's columns first: they come into the
  made-up model with it, so it no longer looks like it depends on itself.
- The measure check, after single selections, picks one value on 2 or 3 selector columns together (columns with 12
  values or fewer: toggles, slicers, headers); the result names the picks.
- Every measure the check skips is listed with its reason (not used by the report; its table left out), never
  confused with blank.
- Never silent: measures still without a value after the automatic fixes are listed in the made-up model approval
  window ("N measures may show blank: X, Y. Reason: ..."; also "may not work", "couldn't be checked here").
- Model input routes: a single TMDL script, a saved project's .SemanticModel folder (definition/ with many files; also
  one saved as model.bim) and a model.bim give the same contract, slice and measure results. Data caches
  (.pbi/cache.abf and other data files) are found by name, never read, and one line says they were ignored; a
  restricted project given a saved project with a data cache is warned to give restricted models as a script only.

**Copilot**: `python tools/copilot/sync.py` (CLAUDE.md gained the "check slice" phrase).

**At work after the import**: nothing to approve again for a model given as a TMDL script or folder. A model given as
a model.bim whose measures have a dataCategory asks for one new approval (the category is now kept). Then "continue
my report": the made-up model is made again if its slice gained the columns behind a calculated column.

**Tests**: every suite and the regression suite; the new `v1136` suite.

## v1.13.5 (pbik 0.36.0): the made-up model mirrors the real model

From a real build on a large restricted model, where most problems came from making the made-up model. Rebuilt
generally in the core (no work content). The rule: when a real model definition is given, its structure is copied
exactly and only the values are invented.

**Added**: tools/pbik/pbikit/synthvalues.py (filter values, real labels, years), tools/pbik/rules/labels.json (label
library for small option tables; anything that looks personal is refused), tools/pbik/pbikit/daxeval.py (a local DAX
evaluator for the made-up model), tools/pbik/pbikit/synthcheck.py and `pbik synth check` (every measure the report
uses run against the made-up model before the approval window); tools/pbik/tests/test_v1135.py and the made-up
fixture tools/pbik/tests/synth_whole/ (suite `v1135`).

**Changed**:
- Reading the script: any TMDL layout, including a whole-model script (`createOrReplace` > `database` > `model` >
  tables), tabs or four spaces per level. A script read as 0 tables stops with a plain error.
- Build notes, descriptions, alt text and other prose (keys ending in note, text, description, reason, caption ...)
  are never read as field references.
- Only the tables the report uses, plus what they depend on: bridge tables on the relationship path between used
  tables, tables measures and calculated columns read, sort-by columns, relationship keys.
- Every relationship keeps its direction (single / both), active or inactive state and cardinality.
- Data types kept; a DAX-built table's column without a stated type takes its source column's type. Date tables keep
  their dataCategory.
- Calculated columns kept with every column they read; a multi-line formula is written under the column, never on
  its own line.
- DAX-built tables (year lists, column-header tables, DISTINCT lists) keep their own DAX instead of placeholder rows.
- Sort-by IDs stay unique, one label per ID; the sort step never rewrites IDs.
- Values the measures filter on (`"Y"`, `"Drug"`, `"Female"`, thresholds) appear in the made-up rows in realistic
  shares; small option tables (gender, relationship, age band, HCC type, risk band ...) get real labels.
- Years are real years (the last 5 full years by default, widened to the years the DAX names); date ID columns are
  yyyymmdd numbers whatever their name, consistent across fact, bridge and date tables.
- Before the approval window: every measure the report uses is run on the made-up model on this machine; a blank or
  failing one is fixed in the made-up data and checked again (up to 3 rounds), and the window shows one line: tables
  built, relationships copied, measures checked, time taken.
- The approved made-up model is kept per real model with its check, and reused next time; only what changed is made
  again. The made-up rows' version is 13: an existing made-up model is made again on its next use.
- Fixed a mistyped pattern in the TMDL reader (which tables a measure counts or filters): slicer warnings "no
  relationship path" no longer appear when the visual's measure reads a table the slicer filters (the regression
  golden panel-style changed for that alone: 4 warnings to 0).
- A model folder given one level too high (the folder around `<Name>/definition`) is read as the model inside it.

**Copilot**: nothing to sync (no CLAUDE.md, rules or command changes).

**At work after the import**: a real model whose approved description had DAX-built tables without types, a date
table, or both-way / inactive relationships asks for one new approval (what is stored changed). Then "continue my
report": the made-up model is made again and checked.

**Tests**: every suite and the regression suite; the new `v1135` suite.

## v1.13.4 (pbik 0.35.0): fixes found in a real build at work

Fixes from a real build at work, rebuilt generally in the core (no work content). The made-up model generator
redesign is the next release.

**Added**: tools/pbik/pbikit/agenthook.py (`pbik hook check`: the VS Code safety hook run as VS Code runs it),
units.py (whole numbers on cards; the Desktop 2.155 card-label check), design/scripts/project_root.py (design scripts
write into the project), `pbik project refresh` ("refresh project"); tools/pbik/tests/test_v1134.py (suite `v1134`).

**Changed**:
- Safety hook: every VS Code "windows" hook command (.github/hooks/pbik-guards.json, and the one a linked project
  gets) is `& 'tools\hooks\agent_hook.cmd' <check>; if ($null -eq $LASTEXITCODE) { exit 2 }; exit $LASTEXITCODE`:
  Windows PowerShell 5.1 -Command turned exit 2 (block) into 1, a warning, and a missing script into 0.
- Doctor and setup show "Safety hook: active / not active (reason)", checked through `powershell -NoProfile -Command`
  with a step that must be blocked.
- The test browser finds Chrome under Program Files (x86) before falling back to Edge.
- Alt text, build notes and other prose in layout.json are never read as field references (synth.layout_refs).
- Polish rewrites only the measures it made (`madeBy: "polish"` in generate.json, or a colour measure in its exact
  shape from before); never a model's or report's own measure, and never a planned measure of the same name.
- Design and layout scripts write into the project whatever folder they run from: PBIK_PROJECT, else the project
  around the current folder (a linked project's .pbik/kit.json, a *.pbip, design/specs/layout.json); outside any
  project a script refuses with the reason.
- "refresh project": a project copied from the kit before v1.13.2 becomes a linked project (its copies of kit files
  set aside in .pbik/old-kit-copy/<date>/, nothing deleted; changed ones listed); a linked project gets its safety
  hooks and agent files again. Setup records where the installed kit is.
- New cards show whole numbers (display units None on the value and the reference-label values); validate warns on a
  card that abbreviates a count, or abbreviates without its label naming the unit ("Revenue ($M)").
- The plan-picture renderer and the build take a container or page background (and border) of "on" / true (the
  scheme's colour) or "off" / false; nothing crashes on them.
- The plan picture's readability (contrast) check opens a window as tall as the tallest page, not 1200px.
- Desktop 2.155 limits written down (design/known-gaps.md D155-1 to 3, .claude/rules/pbik.md): screenshots fall back
  to the visible canvas and say "not page-exact"; no error log (ask the person to copy Desktop's message); a card
  label can't be bound to a measure (subtitle or a text box; validate warns on a 2.155 target).
- Going live: after the first switch that works, the published model's address (workspace, model, ID: identifiers
  only) is saved in the model pack (pack.json `published`, outside every repository) and used next time; when it
  isn't known, the kit asks for the workspace and model names in plain words, never for a blank live-connected
  report. The model ID is optional in the connection.

**Copilot**: `python tools/copilot/sync.py` (CLAUDE.md "refresh project", the 2.155 rule, the go-live step in start.md).

**At work after the import**: say "refresh project" in each existing project (older copied ones become linked; linked
ones get the fixed hook), then "check my setup": "Safety hook: active" must show.

**Tests**: every suite and the regression suite; the new `v1134` suite.

## v1.13.3 (pbik 0.34.0): from a report polished by hand

**Added**: tools/pbik/pbikit/handpolish.py (polish rules and validate checks); `bookmarkGroup` on a bookmark navigator;
`container: "panel"`; run-dax.ps1 `-Measure -Known -Name` (the known-number check); tools/pbik/tests/test_v1133.py
(suite `v1133`).

**Changed**:
- Text on a wide canvas: tokens fontPt `visualTitle` 14, `tableHeader` 14, `control` 12 (slicers, pills), `comparison`
  12, `chip` 11; the theme (gen_theme.py) uses them, matrix headers and button-slicer pills included.
- Switching views: a row of bookmark buttons becomes one bookmark navigator over a bookmark group (`pbik layout polish`;
  validate warns); confirm the group binding in Desktop (known-gaps Q-5).
- Panels: a shape behind one visual goes; the visual draws its own background, border and shadow, the shadow colour from
  the scheme (`colors.shadow`, else the container shadow's colour).
- Never written: the outline colour on button-slicer pills, `isPersistentUserStateDisabled`, and visuals that no longer
  exist inside bookmarks.
- Tables and matrices fill their width by default (tokens `table.fitColumns`, on in the kit's tokens: older reps build
  as before); a matrix width that names a year is refused (only fixed columns such as YoY, CAGR, Historical).
- Filter pills (`pattern: "filter-pills"`) get a "Filtered by" label in front.
- `pbik roundtrip` ends with the WCAG AA contrast check on the report as Desktop saved it.
- Every test reads the kit's sample tokens and theme, never a project's own (test_kit checks every test file).
- The known-number check runs after going live on restricted data: the lock lets exactly this through (one measure
  reference, compared inside run-dax.ps1, the value only in a window on the person's screen, only the verdict printed).

**Tests**: every suite and the regression suite; the new `v1133` suite.

## v1.13.2 (pbik 0.33.0): fixes learned at work

Fixes the work kit found, rebuilt generally in the core (no work content). The work templates, patterns and lessons
are a separate later batch.

**Added**: tools/pbik/pbikit/references.py (`pbik references`: references cleaned, never refused),
request.py (`pbik start request`: a plain-words request is enough), personal.py (what looks like personal data);
tools/hooks/agent_hook.py and agent_hook.cmd (the safety checks for every agent session type),
guard_user_files.py (never move a person's files); .github/hooks/pbik-guards.json (VS Code Copilot);
`pbik script`, `pbik desktop port` and `desktop --pid`, `pbik tools ready`, `project init --copy`, intake
`--leave-data`; tools/pbik/tests/test_v1132.py (suite `v1132`).

**Changed**:
- Safety: any agent's or editor's terminal is an agent's (VS Code, Copilot, Cursor ...), empty input is "no", and no
  test reads the terminal (PBIK_NO_PROMPT, empty stdin); the approval code can't be switched off by any variable while
  screen control is on or the layer asks for it always; a push to a remote not listed as internal (kit.local.json
  `internalRemotes`, layer `policy.internalRemotes`) is blocked if it carries a company layer, in any mode; after going
  live on guarded data the project is locked (no queries, audits or screenshots) until a person switches back;
  an unclassified project refuses every step with one plain question; model intake lists data files and asks, never
  deletes them; layer `policy.warningNames` (e.g. `*Member*`, `*PMPM*`) shows matching field names in the window when
  a model is classed internal; a layer may add export-check allow-list entries in layers/<name>/export_allow.txt (each
  with its reason; listed in every gate output; still the maintainer's yes).
- Restricted data designs on made-up data only but CAN go live through the person-only windows; "never goes live"
  wording removed.
- Desktop: 2.155.756.0 is in tools/pbik/desktop-observed.json (base theme Fluent2-CY26SU05, its schema caps, the theme
  file's size and checksums; the file is the one Desktop ships, content-checked); every recorded theme has its
  checksums; the custom theme's stamp follows the base theme's; the build says when a made-up model opened by hand
  needs one Refresh.
- App visuals: the installed Node is used when the kit's own isn't there (or kit.local.json `node: "installed"`, IT-
  managed), and then nothing is downloaded; project.json `routes.customVisual: "auto"` turns the route on when ready;
  doctor and "set me up" say "App visuals: ready (installed Node X)" or the exact reason; the harness uses the
  installed Edge or Chrome when Playwright's Chromium isn't there, keeps reference screenshots per browser, skips
  (never fails) with no browser, and times out.
- Projects: new projects are linked (only their own files; pbik, scripts, templates and Desktop scripts come from the
  installed kit; `.pbik/kit.json` records the kit, its layer and target Desktop); copied projects get the machine's
  kit.local.json; every approved model is kept per model in ~/.pbik/packs; option-table labels that look personal
  are refused; going live inlines planned measures first.
- Tools: run-dax.ps1 finds Desktop itself (no port), always asks pbik first and checks the open model is the made-up
  one when it must be; temp files in ~/.pbik/tmp (never a session's own TEMP); a lesson search before adding one
  (`tools/lessons.py search`); kit tests fail on merge markers and on Python files that warn when loaded (the bad
  escape in the new-project message is fixed); core tests run as if no layer is active.
- Quality: KPI rows hold the same number of cards; a card much taller than its text, and a label very small next to
  its value, are flagged; the wireframe draws line shapes as lines and the navigator's outline and underline, and
  matches selectors whatever their spacing.
- Rules: temp folders, two Desktops, the screenshot fallback and HTML Content in .claude/rules/pbik.md; four open
  Desktop questions with test steps in design/known-gaps.md (Q-1 to Q-4); never move a person's files (CLAUDE.md).

**Settings at work**: kit.local.json `"node": "installed"` (the IT-managed Node), `"internalRemotes": ["<the work
git host>/*"]` (or the layer's `policy.internalRemotes`), and the layer's `policy.warningNames`. VS Code reads the
hooks from .github/hooks (`chat.hookFilesLocations` in .vscode/settings.json).

**Copilot**: `python tools/copilot/sync.py` (CLAUDE.md, start.md, wrapup.md and the rules changed).

**Tests**: every suite and the regression suite; the new `v1132` suite (its full app-visual route test runs only where
Node and the route's packages are installed).

## v1.13.1 (pbik 0.32.0): fixes from the Desktop checklist

The v1.13.0 Desktop checklist, walked as a brand-new user on made-up data (setup, routes A to D, unclassified data,
history, self-help, the example layer), found 63 things that failed, confused, were wordy or slow. This release fixes
them; going live and the known-number check weren't tried (no published test model).

**Added**: `pbik start brief "<text>"` (a brief typed in the chat is saved in the Reference folder) and `pbik start
model --table ... --measure ...` (route C: the made-up model from the requirements in one step, with a Date table and
a month-start column; no model window, the plan OK is the approval); .claude/scripts/calc-model.ps1 (a Calculate-only
recalculation of the kit's own made-up model right after Desktop opens it, so no "needs refresh" bar);
tools/pbik/pbikit/briefmodel.py; tools/pbik/tests/test_v1131.py (suite `v1131`).

**Changed**:
- Setup: the build test waits until Desktop answers through the Bridge and always closes the window it opened; the
  Bridge is green when Desktop answered; "check my setup" doesn't open Desktop (it reuses the last full check); VS
  Code's built-in Copilot counts; "fix my setup" installs Copilot Chat without admin rights and says when there was
  nothing it could fix; plain wording; in the kit's own source, changed core files are expected (green); the
  reports folder and the last setup report are per person, so every project sees them.
- Projects: a new project takes the data class it was asked for; the kit's own Desktop sample, the merge notes and
  the kit's development notes stay in the kit (tools/master-only.txt); the route lines name the found project and
  say how to set an unknown data class; the "Loosen the data class" window says what really changes.
- Show, don't ask: no build-option or layout question before the plan picture; the starters fill only the KPIs given
  (each compared with last year), title the page with the report's name and run trends by month.
- Build output: the bar and column templates no longer carry a typed red or forced decimals (the theme's colours and
  the measure's format); small charts sit side by side with their names; line-end labels are drawn in the text
  colour; example sums in the plan picture look like totals; housekeeping lines are no longer shown.
- Route D: an existing report keeps its visual IDs, titles, text, card comparisons and small multiples when read,
  so a polish no longer loses them; no second header band; the score says how unchecked items count.
- History and self-help: a version at the plan OK; undoing the first build removes its .pbip too and says so;
  "continue my report" in the kit carries on the last project (and writes nothing in the kit); a failure that worked
  on a later try isn't reported as the problem; "something's wrong" reads the kit's setup; the problem report says
  where it is, keeps dates and times, and always has its last failure.
- Layers: turning a layer on or off says in plain words what changes and rewrites the guides at once.

**Tests**: every suite and the regression suite; the new `v1131` suite.

## v1.13.0 (pbik 0.31.0): the pilot flow

**Added**: tools/pbik/pbikit/setup.py (setup framework), projects.py (projects area, reference safety, routes),
asks.py (start context, question cap, model notes), knownnumber.py, selfhelp.py (log, progress, continue,
diagnose, health, fix, problem report), versioning.py (saved versions), updates.py (update check, "update
framework"), guides.py; docs/guides/setup-guide.md and build-guide.md; tools/pbik/tests/test_v113.py (suite
`v113`); the "Add to the model's notes" window (`model-notes`).

**Changed**: the screenshot guard follows the layer's screenshot policy (real data only for the classes the layer
lists; core: none) after the class guard, which keeps its own words; privacy mode (route A) refuses screenshots,
values and queries; no approval windows on route A; going live is refused for restricted or unknown data; the
approval window reads What happens / What's safe / Check these, with Yes and No (cancel), and records the Windows
sign-in; every pbik command is logged per project (no data values); a version is saved after every build and
approval (data caches always left out); the plan gets a Key choices box; /kit-start runs the route first; CLAUDE.md
has the plain phrases.

**Settings**: kit.local.json `reportsFolder` (the one setup question) and `coreSource`; layer policy
`dataClassification.realDataScreenshots`, `updateSource`.

**Tests**: every suite and the regression suite, unchanged; the new `v113` suite.

### The work layer: setup screenshots, ticket text and screenshot policy

All three go in the work layer, never in the core (step 2 above made `layers/work/`):

1. **Setup screenshots**: take them on a work laptop (the work Desktop's Preview features page, the company portal
   page for Python and Git, VS Code's Extensions view with the work extensions). Remove anything personal or
   internal from them. Save them as `layers/work/docs/screenshots/<name>.png`, and write the slot
   `layers/work/docs/slots/setup-screenshots.md`: a sentence or two and `![what it shows](../screenshots/<name>.png)`
   per picture. Do the same for `build-screenshots.md` (a finished work report page, with made-up or public data
   only).
2. **Ticket text**: write `layers/work/docs/slots/it-ticket.md` in the work service desk's own words (queue,
   category, the approved-software reference). Put `{items}` where the list of blocked items should go: setup fills
   it in and saves the request text for the person. Add `setup-intro.md` for anything a work user must know first
   (who to ask, which laptop image).
3. **Screenshot policy**: in `layers/work/layer.json`, set `policy.dataClassification.realDataScreenshots` to the
   classes the work data policy allows screenshots of (often none: `[]`), and write
   `layers/work/docs/slots/screenshot-policy.md` saying it in the policy's own words. Restricted data is always
   guarded, whatever the layer says; a report whose classification isn't known never uses real data.
4. **Model notes**: one `layers/work/packs/<Model>/model-notes.md` per work model (what it is, its owner, its
   quirks). Corrections people repeat are offered for these notes; the model's owner approves each in a window.
5. **Updates**: set `policy.updateSource` to the git URL the work kit takes core releases from, so "update
   framework" finds them.
6. Check: `pbik layer check work`, then `pbik guide setup` and `pbik guide build` and read both guides as a new
   user would; then "set me up" on a work laptop.

## Known conflicts with a work kit

| Work kit file | Kit file it meets | What to do |
| --- | --- | --- |
| its own bind map | design/specs/bind-map.json, bind.py (v1.5) | Keep the work map as the source. bind.py reads `bind-map.json` (renamed columns and measures, `acceptDax`): convert the work map to that shape, or point bind.py's `self.map` at the work file. Run `pbik bind check` on one work project before switching any live. |
| the MEE model pack, modelpack.py | packs.py, `model register / drift / approve` (v1.5) | Two pack mechanisms. Keep modelpack.py for MEE; don't register MEE through packs.py until both agree on the fingerprint. They share no file names; `project new --from-pack` uses packs.py only. |
| cardVisual.kpi-card.json | cardVisual.kpi-delta-card.json, kpi-row-chips, svg-kpi-card (v1.5, v1.8) | No name clash. Keep the work template for work reports (`template: "cardVisual.kpi-card"` in layout.json); the kit's polish sets card alignment and comparison lines on any card. Check C-07/C-10 (validate) against the work card once. |
| kpicards.py | tools/pbik/pbikit/kpicards.py (v1.5; v1.12 skips panel-style panels) | **Same file name.** Diff function by function: validate imports the kit's `check` and panel helpers. Move work-only functions into a new module (for example kpicards_work.py) and keep the kit's file. |
| audit_kpi_fill.py | design/scripts/card_space.py, score check 3 "KPI cards filled" | No clash; both can run. Keep the work audit in the /review step. |
| lessons C26 / B22 | docs/lessons cards.md (C-01 to C-12), build.md (B-01 to B-16) | Kit IDs are `C-NN` / `B-NN` and `python tools/lessons.py check` enforces the format and budgets. Renumber the work lessons as the next free IDs (C-13, B-17), or keep them in a work-only lessons file the check skips. |
| Desktop 2.155 pin | project.json `targetDesktop`, tools/pbik/schema-support.json | Set `targetDesktop` to the work version (2.155.756.0): pbik then caps every `$schema` to what 2.155 supports and validate errors on newer ones. See below for what is confirmed only on 2.159. |

## Desktop versions

Everything pbik writes is capped by `targetDesktop`, so builds open on 2.155. What has been confirmed in Desktop so far
was confirmed on **2.159** (2.159.883.0 and 2.159.1231.0):

| Needs 2.159+ or is confirmed only there | Works on 2.155 by design |
| --- | --- |
| UDFs on by default (no preview switch): `udfCard` modes `measure` and `calc`, `pbik udf install` (2.155: verify the preview switch first; `inline` works anywhere) | native visuals, theme, layout keys, bookmarks, drill-through, filters (schemas capped) |
| visualContainer 2.13.0 features (September 2026 schemas): pbik lowers them when the target is older | the made-up model (calculated tables, TMDL) |
| The Desktop Bridge (`pbik desktop open / reload / screenshot`, capture v2 regions); without it the manual steps in .claude/rules/pbik.md apply | the plan picture, score, validate, regression (no Desktop) |
| Kit custom visuals and Deneb 2.0.1.0 were reviewed on 2.159.1231.0; API 5.11 visuals should load on 2.155, but run `/smoke` there first | panel style layout, rail + panel, dark glass (native only, except the spatial canvas) |
| The new card's reference label titles (`referenceLabelTitle`), confirmed on 2.159.1231 | button slicers from the harvested template |

On a 2.155 machine: set `targetDesktop`, run `/smoke` (one card, one button slicer, one table), then one kit visual.

## After the last batch

1. `python tools/run_tests.py --regression` (all suites and the five regression cases).
2. `python tools/export_check.py` and `python tools/lessons.py check`.
3. `python tools/copilot/sync.py`, then confirm the work copy's Copilot additions are still there.
4. Set the work defaults above (from v1.12.6: in the work layer, step 2), then `/start` on one small work report end to end.

## Appendix: every file by batch

Status, path and one line on what the file is for (from its own description), for each batch in the order above. Folders of many like files are one row. `git diff --stat <old tag> <new tag>` shows the line counts.

### v1.5–v1.6 (v1.4 → v1.6): 86 rows

| Status | File | Purpose |
| --- | --- | --- |
| changed | `.claude/commands/plan.md` | /plan: design ambition, patterns, tokens, layout.json, spec and audit |
| changed | `.claude/commands/review.md` | /review: Desktop is reopened |
| changed | `.claude/commands/smoke.md` | /smoke: Smoke test after a tool or plugin update |
| changed | `.claude/scripts/run-dax.ps1` | runs a DAX query against Desktop's model (the numbers audit and measure checks) |
| changed | `.github/prompts/kit-plan.prompt.md` | Copilot mirror of /plan |
| changed | `.github/prompts/kit-review.prompt.md` | Step 4: screenshot the report, compare with the wireframe and checks, run the numbers audit |
| changed | `.github/prompts/kit-smoke.prompt.md` | After a tool, plugin or Desktop update |
| changed | `.gitignore` | files git never tracks (data, caches, tool folders, builds) |
| changed | `README.md` | the kit's front page |
| changed | `VERSIONS.md` | pinned versions, releases and the changelog |
| changed | `design/known-gaps.md` | Known gaps: Things Desktop (or PBIR) can't do the way the design needs, and what pbik can't write yet, with the workaround and any |
| changed | `design/reference/layout-schema.md` | layout.json schema and visual IDs |
| changed | `design/reviews/pbik-roadmap-batch1.md` | pbik roadmap batch 1 (pbik 0.13.0, 2026-11-10) |
| changed | `design/reviews/pbik-roadmap-batch2.md` | pbik roadmap batch 2 (bulk run, 2026-11-10) |
| added | `design/reviews/pbik-roadmap-batch3.md` | pbik roadmap batch 3 (2026-11-13) |
| added | `design/reviews/pbik-roadmap-batch4.md` | pbik roadmap batch 4 (2026-11-13) |
| changed | `design/scripts/audit_ids.py` | Visual ID audit: every visual has one stable ID (P<page>-V<nn>) that the layout, wireframe, spec, review, fix, visual-map and report folders all agree on |
| added | `design/scripts/card_space.py` | Polish-loop screenshot check |
| changed | `design/scripts/gen_theme.py` | Generate design/themes/pbip-polish.json (Power BI report theme) from design/tokens.json |
| changed | `design/scripts/gen_tokens.py` | /theme: build design/tokens.json from brand colours, a reference (image or HTML) or a preset, with every text and state colour moved until it passes WCAG 2.1 AA |
| added | `design/scripts/pattern_choices.py` | The spec's "Pattern choices" section (batch 3 items 13-14), checked by audit_ids.py |
| changed | `design/scripts/ref_layout.py` | /plan from a reference of any layout style |
| changed | `design/scripts/test_design.py` | Design-flexibility tests |
| changed | `design/scripts/test_wireframe.py` | Tests for the high-fidelity wireframe (gen_wireframe_hf.py) and its data step (wireframe_data.py) |
| added/changed | `design/templates/*.json` | visual templates harvested from Desktop-saved files |
| changed | `design/themes/pbip-polish.json` | the kit's report theme, generated from tokens.json (gen_theme.py) |
| changed | `design/tokens.json` | the kit's default design tokens (colours, fonts, sizes) |
| changed | `docs/IT-REQUEST.md` | Request to IT: tools for building Power BI reports with pbip-kit |
| added | `docs/design/synth-to-live.md` | Synthetic to live (design, batch 3) |
| changed | `docs/it-security.md` | IT and security notes |
| changed | `docs/lessons/README.md` | Lessons: format, placement and upkeep |
| changed | `docs/lessons/build.md` | Build method: Read by /plan (layout.json keys), /build and /fix |
| changed | `docs/lessons/cards.md` | Shapes, containers and new cards |
| changed | `docs/patterns/README.md` | the pattern library index (Use when, Avoid when, Styles) |
| changed | `docs/patterns/brushed-range.md` | Brushed range selection |
| changed | `docs/patterns/direct-labels.md` | Direct labels instead of legends |
| changed | `docs/patterns/dumbbell.md` | Dumbbell rows with change labels |
| changed | `docs/patterns/exception-list.md` | Exception list: **Question it answers:** which members need attention, worst first? |
| changed | `docs/patterns/freshness-line.md` | Data freshness line: **Question it answers:** how current is this, and can I trust it today? |
| added | `docs/patterns/headline-banner.md` | Headline banner: **Question it answers:** what is the one thing to know on this page right now? |
| added | `docs/patterns/page-header-stack.md` | Page header stack: **Question it answers:** where am I, what is this page for, and what should I read first? |
| changed | `docs/patterns/partial-period.md` | Partial-period markers (hollow point) |
| changed | `docs/patterns/range-band.md` | Range band with current-period dots |
| added | `docs/patterns/ranked-bar-table.md` | Ranked bar table: **Question it answers:** who ranks where, by how much, which way are they moving, and are they OK? |
| changed | `docs/patterns/small-multiples-expected.md` | Small multiples against an expected line |
| added | `docs/patterns/tabs-underline.md` | Tabs with underline: **Question it answers:** which view am I on, and what else is there? |
| added | `docs/patterns/text-link-button.md` | Text link button: **Question it answers:** where do I go for more? |
| added | `docs/patterns/two-kpi-card.md` | Two-KPI tinted card: **Question it answers:** how do two related numbers stand against each other (actual and target, this year and last)? |
| added | `tools/export_allow.txt` | export check allow-list (each entry with its reason) |
| added | `tools/export_check.py` | Clean-export check: run it before every push (README "Before you push") |
| changed | `tools/pbik/README.md` | every pbik command, its options and what it writes |
| changed | `tools/pbik/pbikit/__init__.py` | pbik's version number |
| added | `tools/pbik/pbikit/bind.py` | bind: move a report from its synthetic model to the published one and back (docs/design/synth-to-live.md) |
| added | `tools/pbik/pbikit/bindrefs.py` | Every place a PBIR report references a model field, found and rewritten through a name map (docs/design/synth-to-live.md) |
| changed | `tools/pbik/pbikit/bookmarks.py` | Bookmarks from layout.json (pbik build), in the shape Power BI Desktop saved them in Rep 5 |
| changed | `tools/pbik/pbikit/build.py` | `pbik build`: layout.json to PBIR files (idempotent) |
| changed | `tools/pbik/pbikit/cli.py` | pbik's command line: every command and option |
| added | `tools/pbik/pbikit/dataclass_.py` | Project data classes (public / internal / restricted), the restricted guard, and person-only confirmation |
| changed | `tools/pbik/pbikit/deprecations.py` | Retiring and deprecated visuals and options (roadmap gap 20) |
| changed | `tools/pbik/pbikit/desktop.py` | pbik desktop state / reload / screenshot |
| added | `tools/pbik/pbikit/filtertypes.py` | Filter values typed against the model's column types (batch 3 item 5) |
| added | `tools/pbik/pbikit/kpicards.py` | KPI card rule (batch 3 item 10, docs/lessons/cards.md C-10) |
| added | `tools/pbik/pbikit/namenew.py` | Visuals Desktop added without a pbik ID (batch 3 item 11) |
| added | `tools/pbik/pbikit/names.py` | Name comparison the way DAX does it |
| added | `tools/pbik/pbikit/packs.py` | Model packs (batch 3 item 15) |
| changed | `tools/pbik/pbikit/roundtrip.py` | pbik roundtrip: after a report pbik built is saved once in Desktop, list what Desktop rewrote, by visual ID, as proposed pbik fixes |
| added | `tools/pbik/pbikit/synth.py` | Synthetic models: the contract, its approval, the slice, generation and verification (docs/design/synth-to-live.md) |
| added | `tools/pbik/pbikit/synthgen.py` | Generate and verify a synthetic model from the approved contract and generate.json (docs/design/synth-to-live.md) |
| changed | `tools/pbik/pbikit/tmdl.py` | Read a semantic model's TMDL folder (tables, columns, measures, relationships) and check DAX references |
| changed | `tools/pbik/pbikit/validate.py` | `pbik validate`: schema, catalog, layout, accessibility and lesson checks |
| changed | `tools/pbik/setup.cfg` | pbik package metadata and version (pip install -e) |
| added | `tools/pbik/tests/bind_sample.py` | A made-up PBIR report on the synthetic sample model, referencing fields everywhere a report can |
| added | `tools/pbik/tests/synth_sample/` | invented "Example Live" model for the synth and bind tests |
| added | `tools/pbik/tests/test_bind.py` | bind tests (docs/design/synth-to-live.md) on the made-up sample model and report (bind_sample.py) |
| added | `tools/pbik/tests/test_layout_rules.py` | Layout rules (batch 3 items 10, 11 and 14) on made-up sample pages |
| changed | `tools/pbik/tests/test_pbik.py` | pbik tests on a scratch copy of a saved PBIP (never the original) |
| added | `tools/pbik/tests/test_synth.py` | Synthetic-to-live tests (docs/design/synth-to-live.md) on made-up sample data only |
| changed | `tools/regression/cases/rep4-parity/` | regression case rep4-parity: inputs and golden build |
| changed | `tools/regression/cases/rep5-parity-overview/` | regression case rep5-parity-overview: inputs and golden build |
| changed | `tools/regression/cases/rep5-parity-workforce-mix/` | regression case rep5-parity-workforce-mix: inputs and golden build |
| changed | `tools/regression/cases/rep8/` | regression case rep8: inputs and golden build |
| changed | `tools/run_tests.py` | Run the kit test suites, then (with --regression) the golden builds |
| added | `tools/tests/sample/README.md` | Sample design files the kit tests read instead of the project's own (batch 3 item 17) |
| added | `tools/tests/sample/pbip-polish.json` | a copy of the default theme for the tests |
| added | `tools/tests/sample/tokens.json` | Neutral starting tokens for pbip-kit v0.2 |
| changed | `tools/tests/test_kit.py` | Kit tests outside pbik |

### v1.7 (v1.6 → v1.7): 89 rows

| Status | File | Purpose |
| --- | --- | --- |
| changed | `.claude/commands/plan.md` | /plan: design ambition, patterns, tokens, layout.json, spec and audit |
| added | `.claude/commands/start.md` | the main flow (/start): detect inputs, plan picture, guided or quick build, polish score |
| added | `.claude/commands/status.md` | /status: where the project is, in plain words |
| changed | `.claude/commands/theme.md` | /theme: Make the colour scheme for this rep |
| changed | `.claude/settings.json` | Claude Code project settings: hooks (model-folder guard, gates, message count) and permissions |
| changed | `.github/copilot-instructions.md` | Copilot instructions generated from CLAUDE.md and .claude/rules (tools/copilot/sync.py) |
| changed | `.github/prompts/kit-plan.prompt.md` | Copilot mirror of /plan |
| added | `.github/prompts/kit-start.prompt.md` | Copilot mirror of /start (/kit-start) |
| added | `.github/prompts/kit-status.prompt.md` | Copilot mirror of /status |
| changed | `.github/prompts/kit-theme.prompt.md` | The colour scheme: brand colours, a reference or a preset, every text and state WCAG AA |
| changed | `.gitignore` | files git never tracks (data, caches, tool folders, builds) |
| added | `.vscode/tasks.json` | VS Code tasks for the main pbik steps |
| changed | `CLAUDE.md` | the kit's rules for the agent |
| changed | `VERSIONS.md` | pinned versions, releases and the changelog |
| changed | `design/checks.md` | Common defects to check on every review |
| changed | `design/reviews/pbik-roadmap-batch4.md` | pbik roadmap batch 4 (2026-11-13) |
| changed | `design/scripts/audit_ids.py` | Visual ID audit: every visual has one stable ID (P<page>-V<nn>) that the layout, wireframe, spec, review, fix, visual-map and report folders all agree on |
| changed | `design/scripts/edge_page.py` | Headless Edge for pages the kit draws |
| added | `design/scripts/example_values.py` | Example values for the fast HTML preview (the plan picture and quick changes) |
| changed | `design/scripts/fidelity_check.py` | Fidelity check: does the high-fidelity wireframe draw what Power BI Desktop shows? |
| changed | `design/scripts/gen_theme.py` | Generate design/themes/pbip-polish.json (Power BI report theme) from design/tokens.json |
| changed | `design/scripts/gen_wireframe_hf.py` | High-fidelity wireframe (the kit default) |
| changed | `design/scripts/ref_layout.py` | /plan from a reference of any layout style |
| changed | `design/scripts/svg_to_png.py` | Render SVG files to transparent PNGs with headless Edge (no image library needed) |
| changed | `design/themes/pbip-polish.json` | the kit's report theme, generated from tokens.json (gen_theme.py) |
| changed | `design/tokens.json` | the kit's default design tokens (colours, fonts, sizes) |
| changed | `docs/COPILOT.md` | Running the kit in VS Code Copilot Chat |
| added | `docs/PHASE1-COLLEAGUE-TEST.md` | Colleague test (v1.7) |
| added | `docs/PHASE1-WALKTHROUGH.md` | Walkthrough (v1.7): one folder per project, guided build, quick build, and no wireframe |
| added | `docs/PLAIN-WORDS.md` | Plain words: What the agent says to the user, so Claude Code and GitHub Copilot say the same thing |
| changed | `docs/QUICKSTART.md` | Quickstart: From a copy of the kit to a finished report |
| added | `docs/design/phase1-usability.md` | Phase 1: usability (design) |
| changed | `docs/it-security.md` | IT and security notes |
| changed | `docs/layouts/README.md` | Layout styles: Small HTML references, one per layout style, that `/plan` maps to layout.json with design/scripts/ref_layout.py |
| added | `docs/layouts/starters/detail-table.json` | starter layout: a detail table page with pickers |
| added | `docs/layouts/starters/executive-summary.json` | starter layout: KPI cards, a trend and a breakdown |
| added | `docs/layouts/starters/trend-dashboard.json` | starter layout: trends over time with comparisons |
| changed | `tools/copilot/sync.py` | Keep the GitHub Copilot files in step with the Claude Code ones (work laptops may have Copilot only) |
| changed | `tools/export_check.py` | Clean-export check: run it before every push (README "Before you push") |
| added | `tools/hooks/count_messages.py` | Claude Code UserPromptSubmit hook |
| added | `tools/hooks/guard_gates.py` | Claude Code PreToolUse hook for the approval window (docs/design/phase1-usability.md, A8) |
| added | `tools/hooks/guard_model_folder.py` | Claude Code PreToolUse hook |
| added | `tools/master-only.txt` | files only the master kit needs (left out of project copies) |
| changed | `tools/pbik/README.md` | every pbik command, its options and what it writes |
| changed | `tools/pbik/pbikit/__init__.py` | pbik's version number |
| changed | `tools/pbik/pbikit/bind.py` | bind: move a report from its synthetic model to the published one and back (docs/design/synth-to-live.md) |
| changed | `tools/pbik/pbikit/build.py` | `pbik build`: layout.json to PBIR files (idempotent) |
| changed | `tools/pbik/pbikit/catalog.py` | Settings catalog: every formatting property, value type and selector shape found in files Power BI Desktop saved |
| changed | `tools/pbik/pbikit/cli.py` | pbik's command line: every command and option |
| changed | `tools/pbik/pbikit/desktop.py` | pbik desktop state / reload / screenshot |
| added | `tools/pbik/pbikit/drops.py` | The project's two drop folders (one folder = one project, v1.7) |
| added | `tools/pbik/pbikit/fromreport.py` | `pbik layout from-report <X.Report> [--out F]` |
| added | `tools/pbik/pbikit/gates.py` | Person-only gates: an approval window the agent opens itself (docs/design/phase1-usability.md, A8 and B2) |
| added | `tools/pbik/pbikit/history.py` | Build history and the build option (docs/design/phase1-usability.md, A4) |
| added | `tools/pbik/pbikit/intake.py` | `pbik model intake`: the model drop folder (docs/design/phase1-usability.md, section 3) |
| added | `tools/pbik/pbikit/newreport.py` | A clean, empty report folder for a new project (walkthrough fix 1, v1.7) |
| changed | `tools/pbik/pbikit/packs.py` | Model packs (batch 3 item 15) |
| added | `tools/pbik/pbikit/picker.py` | Desktop as the model picker for bind live (docs/design/phase1-usability.md, section 5) |
| added | `tools/pbik/pbikit/plan.py` | The plan as a picture (docs/design/phase1-usability.md, A3) |
| added | `tools/pbik/pbikit/polish.py` | `pbik layout polish` |
| added | `tools/pbik/pbikit/progress.py` | Plain progress lines during long waits (walkthrough fix 4, v1.7) |
| added | `tools/pbik/pbikit/projectinit.py` | `pbik project init <name>` |
| added | `tools/pbik/pbikit/projectsetup.py` | One folder = one project (v1.7) |
| changed | `tools/pbik/pbikit/recolour.py` | Template colours to the current palette (pbik build, when tokens.json has theme.recolourTemplates) |
| added | `tools/pbik/pbikit/rules.py` | Flag grouping and plain-language explanations (docs/PLAIN-WORDS.md) |
| added | `tools/pbik/pbikit/score.py` | `pbik score`: the polish score, on every build's final screen and in the wrap-up (phase1-usability.md, A6) |
| added | `tools/pbik/pbikit/start.py` | The start of a build |
| added | `tools/pbik/pbikit/status.py` | `pbik status`: where a project is, in one plain line (docs/design/phase1-usability.md, A7) |
| added | `tools/pbik/pbikit/steps.py` | `pbik step start/end <step>` |
| added | `tools/pbik/pbikit/summary.py` | `pbik --report json <command>` |
| changed | `tools/pbik/pbikit/synth.py` | Synthetic models: the contract, its approval, the slice, generation and verification (docs/design/synth-to-live.md) |
| changed | `tools/pbik/pbikit/synthgen.py` | Generate and verify a synthetic model from the approved contract and generate.json (docs/design/synth-to-live.md) |
| changed | `tools/pbik/pbikit/validate.py` | `pbik validate`: schema, catalog, layout, accessibility and lesson checks |
| changed | `tools/pbik/pbikit/versions.py` | Power BI Desktop version targets |
| added | `tools/pbik/rules/library.json` | Generic flag rules (docs/design/phase1-usability.md, section 4) |
| changed | `tools/pbik/setup.cfg` | pbik package metadata and version (pip install -e) |
| added | `tools/pbik/skeleton/Fluent2-CY26SU09.json` | Fluent2-CY26SU09 |
| added | `tools/pbik/tests/big_model.py` | A large made-up semantic model for the Phase 1 tests |
| changed | `tools/pbik/tests/test_bind.py` | bind tests (docs/design/synth-to-live.md) on the made-up sample model and report (bind_sample.py) |
| added | `tools/pbik/tests/test_live.py` | The switch to live and back (v1.7 live walkthrough, CRITICAL 1-4), made-up model and report only |
| changed | `tools/pbik/tests/test_pbik.py` | pbik tests on a scratch copy of a saved PBIP (never the original) |
| added | `tools/pbik/tests/test_phase1.py` | Phase 1 usability tests (docs/design/phase1-usability.md) on made-up data only |
| changed | `tools/pbik/tests/test_synth.py` | Synthetic-to-live tests (docs/design/synth-to-live.md) on made-up sample data only |
| added | `tools/pbik/tests/test_v17.py` | v1.7 tests (docs/design/phase1-usability.md, Part A) on made-up data only |
| added | `tools/pbik/tests/test_walkthrough.py` | Walkthrough fixes (v1.7, Phase 1 walkthrough of 2026-11-14), made-up data only |
| changed | `tools/run_tests.py` | Run the kit test suites, then (with --regression) the golden builds |
| changed | `tools/tests/test_kit.py` | Kit tests outside pbik |
| added | `tools/usage.py` | Tokens per build step (docs/design/phase1-usability.md, section 6) |
| added | `tools/walkthrough/make_inputs.py` | The walkthrough's made-up inputs, made to work together (v1.7 walkthrough fix 11) |

### v1.8 (v1.7 → v1.8): 68 rows

| Status | File | Purpose |
| --- | --- | --- |
| changed | `.claude/commands/plan.md` | /plan: design ambition, patterns, tokens, layout.json, spec and audit |
| changed | `.claude/commands/start.md` | the main flow (/start): detect inputs, plan picture, guided or quick build, polish score |
| changed | `.claude/commands/theme.md` | /theme: Make the colour scheme for this rep |
| changed | `.claude/rules/svg.md` | Static SVG images (icons, court lines, wallpaper) |
| changed | `.github/copilot-instructions.md` | Copilot instructions generated from CLAUDE.md and .claude/rules (tools/copilot/sync.py) |
| changed | `.github/prompts/kit-plan.prompt.md` | Copilot mirror of /plan |
| changed | `.github/prompts/kit-start.prompt.md` | Copilot mirror of /start (/kit-start) |
| changed | `.github/prompts/kit-theme.prompt.md` | The colour scheme: brand colours, a reference or a preset, every text and state WCAG AA |
| changed | `VERSIONS.md` | pinned versions, releases and the changelog |
| changed | `design/reference/layout-schema.md` | layout.json schema and visual IDs |
| added | `design/reviews/harvest-udf-kpi.md` | Clean harvest: udf-kpi-study |
| changed | `design/reviews/pbik-roadmap.md` | the pbik coverage roadmap, gap status and release roadmap |
| changed | `design/scripts/gen_theme.py` | Generate design/themes/pbip-polish.json (Power BI report theme) from design/tokens.json |
| changed | `design/scripts/gen_wireframe_hf.py` | High-fidelity wireframe (the kit default) |
| changed | `design/scripts/test_wireframe.py` | Tests for the high-fidelity wireframe (gen_wireframe_hf.py) and its data step (wireframe_data.py) |
| added/changed | `design/templates/*.json` | visual templates harvested from Desktop-saved files |
| changed | `design/themes/presets/README.md` | theme presets and the Styles table (house styles) |
| added | `design/themes/presets/rail-panel.json` | Rail + panel preset (study 2026-11-15, GENERIC) |
| changed | `design/tokens.json` | the kit's default design tokens (colours, fonts, sizes) |
| changed | `design/udf/README.md` | DAX functions: DAX Lib packages |
| added | `design/udf/library/index_udf.py` | Rebuild a kit UDF library's index.json from its files (UDF KPI card study, 2026-11-15 |
| added | `design/udf/library/park-kpi/CHANGES.md` | Kit changes to the author's functions |
| added | `design/udf/library/park-kpi/Park.*.tmdl` | the park-kpi UDF functions (KPI cards, micro charts, helpers), kit copies used with the author's permission |
| added | `design/udf/library/park-kpi/README.md` | UDF KPI card library (Park.*) — kit copy |
| added | `design/udf/library/park-kpi/index.json` | UDF KPI card library, kit copy (study 2026-11-15) |
| added | `design/udf/udf-kpi-library-provenance.md` | Provenance: UDF KPI card library (study 2026-11-15) |
| changed | `docs/layouts/README.md` | Layout styles: Small HTML references, one per layout style, that `/plan` maps to layout.json with design/scripts/ref_layout.py |
| added | `docs/layouts/starters/profile-explorer.json` | starter layout: rail with two pickers, tabs, one panel (rail + panel) |
| changed | `docs/lessons/README.md` | Lessons: format, placement and upkeep |
| changed | `docs/lessons/build.md` | Build method: Read by /plan (layout.json keys), /build and /fix |
| changed | `docs/lessons/cards.md` | Shapes, containers and new cards |
| changed | `docs/lessons/dax.md` | Model and DAX: Read by /model (proposing and applying measures), /plan (audit states) and /fix (measure fixes) |
| changed | `docs/patterns/README.md` | the pattern library index (Use when, Avoid when, Styles) |
| changed | `docs/patterns/gallery-layout.json` | the pattern gallery page's layout (every pattern on one report) |
| changed | `docs/patterns/gallery.html` | the pattern gallery page: every pattern drawn as the plan picture draws it |
| changed | `docs/patterns/page-header-stack.md` | Page header stack: **Question it answers:** where am I, what is this page for, and what should I read first? |
| added | `docs/patterns/panel.md` | Shared panel: **Question it answers:** which numbers and charts belong together? |
| added | `docs/patterns/rail-panel.md` | Rail + panel layout: **Question it answers:** which member am I looking at, and what is its whole story? |
| added | `docs/patterns/svg-kpi-card.md` | SVG KPI card: design/reviews/pbik-roadmap.md) |
| changed | `docs/patterns/tabs-underline.md` | Tabs with underline: **Question it answers:** which view am I on, and what else is there? |
| changed | `docs/patterns/two-kpi-card.md` | Two-KPI tinted card: **Question it answers:** how do two related numbers stand against each other (actual and target, this year and last)? |
| changed | `tools/pbik/README.md` | every pbik command, its options and what it writes |
| changed | `tools/pbik/pbikit/__init__.py` | pbik's version number |
| changed | `tools/pbik/pbikit/bind.py` | bind: move a report from its synthetic model to the published one and back (docs/design/synth-to-live.md) |
| changed | `tools/pbik/pbikit/build.py` | `pbik build`: layout.json to PBIR files (idempotent) |
| changed | `tools/pbik/pbikit/cli.py` | pbik's command line: every command and option |
| added | `tools/pbik/pbikit/harvestclean.py` | pbik templates harvest --clean |
| changed | `tools/pbik/pbikit/kpicards.py` | KPI card rule (batch 3 item 10, docs/lessons/cards.md C-10) |
| changed | `tools/pbik/pbikit/plan.py` | The plan as a picture (docs/design/phase1-usability.md, A3) |
| changed | `tools/pbik/pbikit/score.py` | `pbik score`: the polish score, on every build's final screen and in the wrap-up (phase1-usability.md, A6) |
| changed | `tools/pbik/pbikit/start.py` | The start of a build |
| changed | `tools/pbik/pbikit/synth.py` | Synthetic models: the contract, its approval, the slice, generation and verification (docs/design/synth-to-live.md) |
| changed | `tools/pbik/pbikit/synthgen.py` | Generate and verify a synthetic model from the approved contract and generate.json (docs/design/synth-to-live.md) |
| added | `tools/pbik/pbikit/udf.py` | Kit UDF libraries: an optional toolbelt of DAX user-defined functions (UDF KPI card study, 2026-11-15) |
| changed | `tools/pbik/pbikit/unverified.py` | Features pbik writes that no Desktop save has confirmed yet |
| changed | `tools/pbik/pbikit/validate.py` | `pbik validate`: schema, catalog, layout, accessibility and lesson checks |
| changed | `tools/pbik/setup.cfg` | pbik package metadata and version (pip install -e) |
| added | `tools/pbik/tests/test_harvestclean.py` | pbik templates harvest --clean |
| changed | `tools/pbik/tests/test_layout_rules.py` | Layout rules (batch 3 items 10, 11 and 14) on made-up sample pages |
| changed | `tools/pbik/tests/test_pbik.py` | pbik tests on a scratch copy of a saved PBIP (never the original) |
| added | `tools/pbik/tests/test_udf.py` | UDF toolbelt tests (UDF KPI card study, 2026-11-15) |
| changed | `tools/pbik/tests/test_v17.py` | v1.7 tests (docs/design/phase1-usability.md, Part A) on made-up data only |
| changed | `tools/regression/cases/rep4-parity/` | regression case rep4-parity: inputs and golden build |
| changed | `tools/regression/cases/rep5-parity-overview/` | regression case rep5-parity-overview: inputs and golden build |
| changed | `tools/regression/cases/rep5-parity-workforce-mix/` | regression case rep5-parity-workforce-mix: inputs and golden build |
| changed | `tools/regression/cases/rep8/` | regression case rep8: inputs and golden build |
| changed | `tools/run_tests.py` | Run the kit test suites, then (with --regression) the golden builds |
| changed | `tools/tests/test_kit.py` | Kit tests outside pbik |

### v1.9 (v1.8 → v1.9): 20 rows

| Status | File | Purpose |
| --- | --- | --- |
| changed | `.claude/rules/svg.md` | Static SVG images (icons, court lines, wallpaper) |
| changed | `.github/copilot-instructions.md` | Copilot instructions generated from CLAUDE.md and .claude/rules (tools/copilot/sync.py) |
| changed | `VERSIONS.md` | pinned versions, releases and the changelog |
| changed | `design/reviews/pbik-roadmap.md` | the pbik coverage roadmap, gap status and release roadmap |
| changed | `design/udf/library/index_udf.py` | Rebuild a kit UDF library's index.json from its files (UDF KPI card study, 2026-11-15 |
| changed | `design/udf/library/park-kpi/CHANGES.md` | Kit changes to the author's functions |
| changed | `design/udf/library/park-kpi/Park.*.tmdl` | the park-kpi UDF functions (KPI cards, micro charts, helpers), kit copies used with the author's permission |
| changed | `design/udf/library/park-kpi/index.json` | UDF KPI card library, kit copy (study 2026-11-15) |
| changed | `docs/lessons/cards.md` | Shapes, containers and new cards |
| changed | `docs/patterns/svg-kpi-card.md` | SVG KPI card: design/reviews/pbik-roadmap.md) |
| changed | `tools/pbik/README.md` | every pbik command, its options and what it writes |
| changed | `tools/pbik/pbikit/__init__.py` | pbik's version number |
| changed | `tools/pbik/pbikit/build.py` | `pbik build`: layout.json to PBIR files (idempotent) |
| changed | `tools/pbik/pbikit/cli.py` | pbik's command line: every command and option |
| changed | `tools/pbik/pbikit/polish.py` | `pbik layout polish` |
| changed | `tools/pbik/pbikit/synthgen.py` | Generate and verify a synthetic model from the approved contract and generate.json (docs/design/synth-to-live.md) |
| changed | `tools/pbik/pbikit/udf.py` | Kit UDF libraries: an optional toolbelt of DAX user-defined functions (UDF KPI card study, 2026-11-15) |
| changed | `tools/pbik/pbikit/validate.py` | `pbik validate`: schema, catalog, layout, accessibility and lesson checks |
| changed | `tools/pbik/setup.cfg` | pbik package metadata and version (pip install -e) |
| changed | `tools/pbik/tests/test_udf.py` | UDF toolbelt tests (UDF KPI card study, 2026-11-15) |

### v1.10 (v1.9 → v1.10): 21 rows

| Status | File | Purpose |
| --- | --- | --- |
| changed | `VERSIONS.md` | pinned versions, releases and the changelog |
| changed | `design/scripts/test_wireframe.py` | Tests for the high-fidelity wireframe (gen_wireframe_hf.py) and its data step (wireframe_data.py) |
| changed | `docs/PLAIN-WORDS.md` | Plain words: What the agent says to the user, so Claude Code and GitHub Copilot say the same thing |
| changed | `docs/lessons/README.md` | Lessons: format, placement and upkeep |
| changed | `docs/lessons/_retired.md` | Retired lessons: Lessons /tidy took out of the topic files |
| changed | `docs/lessons/accessibility.md` | Accessibility: Read by /plan (alt text, colours), /build and /fix |
| changed | `docs/lessons/build.md` | Build method: Read by /plan (layout.json keys), /build and /fix |
| changed | `tools/pbik/README.md` | every pbik command, its options and what it writes |
| changed | `tools/pbik/pbikit/__init__.py` | pbik's version number |
| changed | `tools/pbik/pbikit/a11y.py` | Accessibility checks for pbik validate (warnings |
| changed | `tools/pbik/pbikit/build.py` | `pbik build`: layout.json to PBIR files (idempotent) |
| added | `tools/pbik/pbikit/gridsnap.py` | The layout grid: which visuals are out of line and by how much, and the snap `pbik build` makes before the score (v1.10) |
| changed | `tools/pbik/pbikit/score.py` | `pbik score`: the polish score, on every build's final screen and in the wrap-up (phase1-usability.md, A6) |
| changed | `tools/pbik/setup.cfg` | pbik package metadata and version (pip install -e) |
| changed | `tools/pbik/tests/test_pbik.py` | pbik tests on a scratch copy of a saved PBIP (never the original) |
| changed | `tools/pbik/tests/test_v17.py` | v1.7 tests (docs/design/phase1-usability.md, Part A) on made-up data only |
| changed | `tools/pbik/tests/test_walkthrough.py` | Walkthrough fixes (v1.7, Phase 1 walkthrough of 2026-11-14), made-up data only |
| changed | `tools/regression/cases/rep4-parity/` | regression case rep4-parity: inputs and golden build |
| changed | `tools/regression/cases/rep5-parity-overview/` | regression case rep5-parity-overview: inputs and golden build |
| changed | `tools/regression/cases/rep5-parity-workforce-mix/` | regression case rep5-parity-workforce-mix: inputs and golden build |
| changed | `tools/regression/cases/rep8/` | regression case rep8: inputs and golden build |

### v1.11–v1.11.1 (v1.10 → v1.11.1): 83 rows

| Status | File | Purpose |
| --- | --- | --- |
| changed | `.claude/commands/plan.md` | /plan: design ambition, patterns, tokens, layout.json, spec and audit |
| changed | `.claude/rules/pbik.md` | Running pbik: pbik rules (tools/pbik/README.md has every command) and the Desktop and PBIR facts that came with them |
| changed | `.github/copilot-instructions.md` | Copilot instructions generated from CLAUDE.md and .claude/rules (tools/copilot/sync.py) |
| changed | `.github/prompts/kit-plan.prompt.md` | Copilot mirror of /plan |
| changed | `.gitignore` | files git never tracks (data, caches, tool folders, builds) |
| changed | `VERSIONS.md` | pinned versions, releases and the changelog |
| changed | `design/reviews/pbik-roadmap.md` | the pbik coverage roadmap, gap status and release roadmap |
| changed | `design/scripts/gen_wireframe_hf.py` | High-fidelity wireframe (the kit default) |
| changed | `design/specs/project.json` | project settings: target Desktop, catalog, build routes |
| changed | `design/templates/*.json` | visual templates harvested from Desktop-saved files |
| changed | `docs/PLAIN-WORDS.md` | Plain words: What the agent says to the user, so Claude Code and GitHub Copilot say the same thing |
| changed | `docs/PLAYBOOK.md` | Playbook: How the kit works, step by step |
| changed | `docs/WORK-SETUP.md` | Work setup: VS Code with GitHub Copilot |
| added | `docs/design/app-visuals.md` | App visuals (v1.11): Design note for teaching pbik to build reports that feel like an app |
| changed | `docs/lessons/README.md` | Lessons: format, placement and upkeep |
| changed | `docs/lessons/build.md` | Build method: Read by /plan (layout.json keys), /build and /fix |
| changed | `docs/lessons/cards.md` | Shapes, containers and new cards |
| changed | `docs/lessons/dax.md` | Model and DAX: Read by /model (proposing and applying measures), /plan (audit states) and /fix (measure fixes) |
| changed | `docs/lessons/slicers.md` | Slicers and navigation |
| changed | `docs/patterns/README.md` | the pattern library index (Use when, Avoid when, Styles) |
| added | `docs/patterns/app-visuals/*.md` | app-visual pattern pages (Use when, build route, settings) |
| added | `tools/appvisuals/deneb/starter.test.json` | Made-up categories for the Deneb starter (pbik visual test) |
| added | `tools/appvisuals/deneb/starter.vl.json` | the Deneb starter spec (Vega-Lite) pbik copies for a new Deneb visual |
| added | `tools/appvisuals/harness/` | the offline harness: a fake Power BI host, page and runner (Playwright) |
| added | `tools/appvisuals/lock.json` | The app-visual toolchain, pinned (docs/design/app-visuals.md) |
| added | `tools/appvisuals/package-lock.json` | pbik-appvisual-tools |
| added | `tools/appvisuals/package.json` | The kit's app-visual toolchain (docs/design/app-visuals.md) |
| added | `tools/appvisuals/template/NOTICE.md` | Notices: The pbip-kit app-visual template started from Microsoft's Dot Plot visual |
| added | `tools/appvisuals/template/assets/icon.png` | the default icon of a kit custom visual |
| added | `tools/appvisuals/template/capabilities.json` | the app-visual template's data roles, objects and settings |
| added | `tools/appvisuals/template/eslint.config.mjs` | ", "dist/**", ".vscode/**", ".tmp/**"], |
| added | `tools/appvisuals/template/package.json` | pbip-kit app visual. Packages come from the kit tools folder (pbik visual build links them) |
| added | `tools/appvisuals/template/pbiviz.json` | the app-visual template's package metadata (placeholder author and support link) |
| added | `tools/appvisuals/template/src/kit/data.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/filter.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/fonts.generated.ts` | Placeholder: `pbik visual build` replaces this file in the build copy with the bundled fonts (base64) |
| added | `tools/appvisuals/template/src/kit/fonts.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/icons.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/interaction.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/layers.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/morph.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/motion.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/patterns/drill.ts` | pbip-kit pattern modules |
| added | `tools/appvisuals/template/src/kit/patterns/emphasis.ts` | pbip-kit pattern modules |
| added | `tools/appvisuals/template/src/kit/patterns/headline.ts` | pbip-kit pattern modules |
| added | `tools/appvisuals/template/src/kit/patterns/layouts.ts` | pbip-kit pattern modules |
| added | `tools/appvisuals/template/src/kit/patterns/range.ts` | pbip-kit pattern modules |
| added | `tools/appvisuals/template/src/kit/perf.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/scene.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/settings.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/state.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/theme.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/updates.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/kit/vendor-types.d.ts` | Morph one SVG path into another |
| added | `tools/appvisuals/template/src/kit/words.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/src/visual.ts` | pbip-kit app-visual template |
| added | `tools/appvisuals/template/stringResources/en-US/resources.resjson` | display strings |
| added | `tools/appvisuals/template/style/visual.less` | the frame meter (debug |
| added | `tools/appvisuals/template/test/` | harness scenarios for the app-visual template |
| added | `tools/appvisuals/template/tsconfig.json` | TypeScript settings for kit custom visuals |
| changed | `tools/doctor.ps1` | checks the machine: tools, versions, the Desktop Bridge and the Copilot mirror |
| changed | `tools/export_check.py` | Clean-export check: run it before every push (README "Before you push") |
| changed | `tools/pbik/README.md` | every pbik command, its options and what it writes |
| changed | `tools/pbik/pbikit/__init__.py` | pbik's version number |
| added | `tools/pbik/pbikit/apptools.py` | `pbik tools`: the app-visual toolchain (docs/design/app-visuals.md), installed without admin rights into the kit tools folder outside the repo (%USERPROFILE%\.pbik-tools,… |
| added | `tools/pbik/pbikit/appvisual.py` | `pbik visual`: kit custom visuals (.pbiviz from the app-visual template) and Deneb specs (docs/design/app-visuals.md) |
| changed | `tools/pbik/pbikit/build.py` | `pbik build`: layout.json to PBIR files (idempotent) |
| changed | `tools/pbik/pbikit/cli.py` | pbik's command line: every command and option |
| changed | `tools/pbik/pbikit/deneb.py` | Deneb visuals (visual-method ladder step 3) |
| changed | `tools/pbik/pbikit/desktop.py` | pbik desktop state / reload / screenshot |
| changed | `tools/pbik/pbikit/gridsnap.py` | The layout grid: which visuals are out of line and by how much, and the snap `pbik build` makes before the score (v1.10) |
| changed | `tools/pbik/pbikit/score.py` | `pbik score`: the polish score, on every build's final screen and in the wrap-up (phase1-usability.md, A6) |
| changed | `tools/pbik/pbikit/status.py` | `pbik status`: where a project is, in one plain line (docs/design/phase1-usability.md, A7) |
| changed | `tools/pbik/pbikit/templates.py` | pbik templates harvest |
| changed | `tools/pbik/pbikit/tmdl.py` | Read a semantic model's TMDL folder (tables, columns, measures, relationships) and check DAX references |
| changed | `tools/pbik/pbikit/unverified.py` | Features pbik writes that no Desktop save has confirmed yet |
| changed | `tools/pbik/pbikit/validate.py` | `pbik validate`: schema, catalog, layout, accessibility and lesson checks |
| changed | `tools/pbik/setup.cfg` | pbik package metadata and version (pip install -e) |
| added | `tools/pbik/tests/sample/templates/advancedSlicerVisual.json` | button slicer template for the pbik tests |
| changed | `tools/pbik/tests/test_pbik.py` | pbik tests on a scratch copy of a saved PBIP (never the original) |
| added | `tools/pbik/tests/test_v111.py` | v1.11 tests (app-like visuals, the Desktop review of 2026-11-17) on made-up data only |
| changed | `tools/run_tests.py` | Run the kit test suites, then (with --regression) the golden builds |
| changed | `tools/tests/test_kit.py` | Kit tests outside pbik |

### v1.12.0 (v1.11.1 → v1.12.0): 83 rows

| Status | File | Purpose |
| --- | --- | --- |
| changed | `.claude/commands/plan.md` | /plan: design ambition, patterns, tokens, layout.json, spec and audit |
| changed | `.claude/commands/start.md` | the main flow (/start): detect inputs, plan picture, guided or quick build, polish score |
| changed | `.github/prompts/kit-plan.prompt.md` | Copilot mirror of /plan |
| changed | `.github/prompts/kit-start.prompt.md` | Copilot mirror of /start (/kit-start) |
| added | `MERGE-NOTES.md` | these merge notes (also docs/MERGE-NOTES.md) |
| changed | `VERSIONS.md` | pinned versions, releases and the changelog |
| added | `design/reviews/batch-studies-part-d.md` | Batch studies, Part D |
| changed | `design/reviews/pbik-roadmap.md` | the pbik coverage roadmap, gap status and release roadmap |
| changed | `design/scripts/ambition.py` | Design ambition checks (/plan step 1, before choosing visuals) |
| changed | `design/scripts/check_contrast.py` | WCAG 2.1 AA contrast of every text on the drawn wireframe (design/wireframes/wireframe.html), as a viewer sees it |
| changed | `design/scripts/edge_page.py` | Headless Edge for pages the kit draws |
| changed | `design/scripts/example_values.py` | Example values for the fast HTML preview (the plan picture and quick changes) |
| changed | `design/scripts/fidelity_check.py` | Fidelity check: does the high-fidelity wireframe draw what Power BI Desktop shows? |
| changed | `design/scripts/gen_theme.py` | Generate design/themes/pbip-polish.json (Power BI report theme) from design/tokens.json |
| changed | `design/scripts/gen_tokens.py` | /theme: build design/tokens.json from brand colours, a reference (image or HTML) or a preset, with every text and state colour moved until it passes WCAG 2.1 AA |
| changed | `design/scripts/gen_wireframe_hf.py` | High-fidelity wireframe (the kit default) |
| changed | `design/scripts/pattern_choices.py` | The spec's "Pattern choices" section (batch 3 items 13-14), checked by audit_ids.py |
| added | `design/scripts/space_svg.py` | Pictures of the spatial canvas's built-in spaces, for the native route (docs/patterns/spatial-canvas.md, step 1) |
| changed | `design/scripts/test_wireframe.py` | Tests for the high-fidelity wireframe (gen_wireframe_hf.py) and its data step (wireframe_data.py) |
| changed | `design/themes/presets/README.md` | theme presets and the Styles table (house styles) |
| changed | `design/themes/presets/bento.json` | Bento preset: tiles of mixed spans on a warm canvas, large corners, no borders, near-flat shadow |
| changed | `design/themes/presets/clean.json` | The default preset (/theme with no brand colours or reference) |
| changed | `design/themes/presets/corporate.json` | Corporate preset: navy and blue, square-ish corners, 1px borders instead of shadows |
| added | `design/themes/presets/dark-glass.json` | Dark glass preset (the maintainer's house style, study 2026-11-18, GENERIC) |
| added | `design/themes/presets/panel-style.json` | Panel style layout preset (the maintainer's house style, learned from Rep 9, v1.12, GENERIC) |
| changed | `design/themes/presets/rail-panel.json` | Rail + panel preset (study 2026-11-15, GENERIC) |
| changed | `design/tokens.json` | the kit's default design tokens (colours, fonts, sizes) |
| added | `docs/MERGE-NOTES.md` | these merge notes |
| changed | `docs/design/app-visuals.md` | App visuals (v1.11): Design note for teaching pbik to build reports that feel like an app |
| changed | `docs/lessons/build.md` | Build method: Read by /plan (layout.json keys), /build and /fix |
| changed | `docs/patterns/README.md` | the pattern library index (Use when, Avoid when, Styles) |
| changed | `docs/patterns/app-visuals/*.md` | app-visual pattern pages (Use when, build route, settings) |
| added | `docs/patterns/breakdown-wall.md` | Breakdown wall: **Question it answers:** for the measure I pick, how does every way of slicing it compare with last year? |
| changed | `docs/patterns/exception-list.md` | Exception list: **Question it answers:** which members need attention, worst first? |
| changed | `docs/patterns/gallery-layout.json` | the pattern gallery page's layout (every pattern on one report) |
| added | `docs/patterns/honest-data.md` | Honest data: **Question it answers:** can I trust this number, and is it good for its kind? |
| added | `docs/patterns/label-above-bars.md` | Label-above bars: **Question it answers:** which few items are biggest, with room for their full names? |
| added | `docs/patterns/panel-style-layout.md` | Panel style layout: GENERIC) |
| changed | `docs/patterns/rail-panel.md` | Rail + panel layout: **Question it answers:** which member am I looking at, and what is its whole story? |
| added | `docs/patterns/spatial-canvas.md` | Spatial canvas: **Question it answers:** where in a space do things happen, and which areas run hot or cold? |
| added | `docs/patterns/threshold-histogram.md` | Threshold histogram: **Question it answers:** how is a duration or amount spread out, and how much of it is inside the limit? |
| changed | `tools/appvisuals/harness/` | the offline harness: a fake Power BI host, page and runner (Playwright) |
| added | `tools/appvisuals/starters/spatial-canvas/capabilities.json` | the spatial canvas starter's data roles (X, Y, Item, Zone, Outcome, Benchmark) and settings |
| added | `tools/appvisuals/starters/spatial-canvas/src/settings.ts` | Spatial canvas: formatting pane |
| added | `tools/appvisuals/starters/spatial-canvas/src/visual.ts` | Spatial canvas (kit proof visual) |
| added | `tools/appvisuals/starters/spatial-canvas/test/` | harness scenarios and goldens for the spatial-canvas starter |
| changed | `tools/appvisuals/template/src/kit/interaction.ts` | pbip-kit app-visual template |
| changed | `tools/appvisuals/template/src/kit/layers.ts` | pbip-kit app-visual template |
| changed | `tools/appvisuals/template/src/kit/motion.ts` | pbip-kit app-visual template |
| changed | `tools/appvisuals/template/src/kit/patterns/headline.ts` | pbip-kit pattern modules |
| added | `tools/appvisuals/template/src/kit/patterns/honest.ts` | pbip-kit pattern modules |
| added | `tools/appvisuals/template/src/kit/patterns/spatial.ts` | pbip-kit pattern modules |
| added | `tools/appvisuals/template/src/kit/quality.ts` | pbip-kit app-visual template |
| changed | `tools/appvisuals/template/src/kit/scene.ts` | pbip-kit app-visual template |
| changed | `tools/appvisuals/template/src/visual.ts` | pbip-kit app-visual template |
| changed | `tools/appvisuals/template/style/visual.less` | the frame meter (debug |
| changed | `tools/export_check.py` | Clean-export check: run it before every push (README "Before you push") |
| changed | `tools/pbik/README.md` | every pbik command, its options and what it writes |
| changed | `tools/pbik/pbikit/__init__.py` | pbik's version number |
| changed | `tools/pbik/pbikit/a11y.py` | Accessibility checks for pbik validate (warnings |
| changed | `tools/pbik/pbikit/appvisual.py` | `pbik visual`: kit custom visuals (.pbiviz from the app-visual template) and Deneb specs (docs/design/app-visuals.md) |
| changed | `tools/pbik/pbikit/build.py` | `pbik build`: layout.json to PBIR files (idempotent) |
| changed | `tools/pbik/pbikit/catalog.py` | Settings catalog: every formatting property, value type and selector shape found in files Power BI Desktop saved |
| changed | `tools/pbik/pbikit/cli.py` | pbik's command line: every command and option |
| changed | `tools/pbik/pbikit/gridsnap.py` | The layout grid: which visuals are out of line and by how much, and the snap `pbik build` makes before the score (v1.10) |
| added | `tools/pbik/pbikit/honest.py` | Honest data settings (docs/patterns/honest-data.md) |
| added | `tools/pbik/pbikit/icons.py` | The kit's own icons (v1.12, panel style layout) |
| changed | `tools/pbik/pbikit/kpicards.py` | KPI card rule (batch 3 item 10, docs/lessons/cards.md C-10) |
| added | `tools/pbik/pbikit/panelstyle.py` | `pbik layout panels` |
| changed | `tools/pbik/pbikit/plan.py` | The plan as a picture (docs/design/phase1-usability.md, A3) |
| changed | `tools/pbik/pbikit/polish.py` | `pbik layout polish` |
| changed | `tools/pbik/pbikit/score.py` | `pbik score`: the polish score, on every build's final screen and in the wrap-up (phase1-usability.md, A6) |
| changed | `tools/pbik/pbikit/synth.py` | Synthetic models: the contract, its approval, the slice, generation and verification (docs/design/synth-to-live.md) |
| changed | `tools/pbik/pbikit/synthgen.py` | Generate and verify a synthetic model from the approved contract and generate.json (docs/design/synth-to-live.md) |
| changed | `tools/pbik/pbikit/tmdl.py` | Read a semantic model's TMDL folder (tables, columns, measures, relationships) and check DAX references |
| changed | `tools/pbik/pbikit/validate.py` | `pbik validate`: schema, catalog, layout, accessibility and lesson checks |
| changed | `tools/pbik/setup.cfg` | pbik package metadata and version (pip install -e) |
| changed | `tools/pbik/tests/test_v111.py` | v1.11 tests (app-like visuals, the Desktop review of 2026-11-17) on made-up data only |
| changed | `tools/pbik/tests/test_walkthrough.py` | Walkthrough fixes (v1.7, Phase 1 walkthrough of 2026-11-14), made-up data only |
| changed | `tools/regression/cases.json` | Golden builds (tools/regression/regress.py) |
| added | `tools/regression/cases/panel-style/` | regression case panel-style: inputs and golden build |
| changed | `tools/regression/regress.py` | Regression suite: golden builds of the Rep 4 parity, Rep 5 parity (two pages), Rep 8 and panel style layouts |
| changed | `tools/tests/sample/tokens.json` | Neutral starting tokens for pbip-kit v0.2 |

### v1.12.2 (v1.12.1 → v1.12.2): 21 rows

| Status | File | Purpose |
| --- | --- | --- |
| changed | `.claude/commands/model.md` | /model: calculated tables through `pbik model table add`, not the modeling MCP |
| changed | `.claude/rules/pbik.md` | pbik rules: base theme from a Desktop-made report, calculated tables in the TMDL |
| changed | `.github/copilot-instructions.md`, `.github/prompts/kit-model.prompt.md` | Copilot mirror (sync.py) |
| changed | `MERGE-NOTES.md`, `docs/MERGE-NOTES.md` | this section |
| changed | `VERSIONS.md` | v1.12.2 and pbik 0.24.1 |
| changed | `docs/lessons/README.md`, `docs/lessons/build.md` | lesson B-17 (base theme) |
| changed | `tools/appvisuals/harness/README.md`, `run.mjs` | `minFilters` check; the neutral theme for goldens |
| added | `tools/appvisuals/harness/neutral-theme.json` | the harness's neutral theme (no colours set) |
| changed | `tools/appvisuals/template/test/scenario.json` | "Filter the page" checks |
| added | `tools/appvisuals/template/test/scenario-crossfilter.json` | "Cross-highlight this page" checks |
| changed | `tools/doctor.ps1` | base theme check |
| changed | `tools/pbik/README.md` | `model table add`, `desktop observe`, `desktop basetheme` |
| added | `tools/pbik/desktop-observed.json` | what each Desktop release wrote, from Desktop-made reports |
| added | `tools/pbik/pbikit/basetheme.py` | base theme follows the target Desktop |
| added | `tools/pbik/pbikit/calctable.py` | calculated tables written into the TMDL |
| changed | `tools/pbik/pbikit/__init__.py`, `tools/pbik/setup.cfg` | pbik 0.24.1 |
| changed | `tools/pbik/pbikit/appvisual.py` | `scenario_theme`: goldens run neutral |
| changed | `tools/pbik/pbikit/build.py`, `newreport.py`, `versions.py`, `validate.py`, `cli.py` | base theme wiring, commands |
| changed | `tools/pbik/pbikit/synth.py`, `synthgen.py` | `trendDates`, at least 12 periods |
| added | `tools/pbik/tests/test_v112.py`, `tools/pbik/tests/observed_fixture/` | suite v112 and its made-up record of older releases |
| changed | `tools/pbik/tests/test_pbik.py`, `tools/run_tests.py`, `tools/tests/test_kit.py` | fixture for pinned-target tests; suite v112 |

### v1.12.3 (v1.12.2 → v1.12.3): 18 rows

| Status | File | Purpose |
| --- | --- | --- |
| changed | `.claude/commands/plan.md`, `.github/prompts/kit-plan.prompt.md` | /plan: the card method rule and named card styles |
| changed | `MERGE-NOTES.md`, `docs/MERGE-NOTES.md`, `VERSIONS.md` | this section, Desktop 2.160.1151.0, pbik 0.25.0 |
| changed | `design/reference/layout-schema.md` | `cardStyle`, `trend`, `ganttChart`, preview gating |
| added | `design/templates/cardVisual.trend-{line,column,bar,map}.json`, `ganttChart.gantt.json`, `ganttChart.json` | card charts and the Gantt, clean harvests from NovReference |
| changed | `design/templates/index.json` | the new templates (marked `preview`) |
| added | `docs/patterns/card-styles.md` | the card style library and the card method rule |
| changed | `docs/design/app-visuals.md` | charts inside a card in the routes |
| changed | `docs/lessons/cards.md`, `docs/lessons/README.md` | lesson C-14 |
| changed | `tools/doctor.ps1` | target Desktop, preview switch, preview features in use |
| changed | `tools/pbik/README.md` | `machine`, `cards list` |
| changed | `tools/pbik/catalogs/home.json` | card trend settings from NovReference |
| changed | `tools/pbik/desktop-observed.json` | Desktop 2.160.1151.0 |
| added | `tools/pbik/skeleton/Fluent2-CY26SU11.json` | Desktop 2.160's base theme |
| added | `tools/pbik/preview-features.json`, `tools/pbik/pbikit/preview.py` | preview visuals and their gating |
| added | `tools/pbik/pbikit/cardstyles.py` | card styles: native trend cards and SVG cards |
| changed | `tools/pbik/pbikit/versions.py`, `build.py`, `cli.py`, `newreport.py`, `udf.py`, `validate.py`, `modelcheck.py`, `__init__.py`, `tools/pbik/setup.cfg` | machine target, wiring, Gantt warning, name clash check, pbik 0.25.0 |
| renamed | `tools/pbik/tests/observed_sample/` → `observed_fixture/` | the export check reads "sample" folders as scratch |
| changed | `tools/pbik/tests/test_v112.py`, `test_pbik.py`, `tools/regression/regress.py`, `tools/run_tests.py` | v1.12.3 tests; suites isolated from this machine's settings |
