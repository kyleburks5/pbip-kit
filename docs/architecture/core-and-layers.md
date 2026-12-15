# Core and layers

From v1.12.6 the kit comes in two parts:

- **the core**: everything general, usable at any company. It is made in one place (the maintainer's kit), released
  as a whole, and replaced as a whole.
- **a layer**: one company's own content (its defaults, rules, lessons, commands, packs, docs, themes and policies)
  in `layers/<name>/`. A layer adds to the core and never edits a core file.

Updating a company's kit is then three steps: replace the core wholesale, keep the layer, run the tests.

## What goes where

Ask one question: **would this be useful at any company?**

- **Yes**: it belongs in the core. In the place the core is made, change the core. In a company kit, don't edit the
  core: write the improvement on the layer's bring-home list as a description, and it reaches the core at the next
  merge.
- **No**: it belongs in the layer.

| Kind of thing | Core | Layer |
| --- | --- | --- |
| pbik, the scripts, templates, presets, patterns, lessons that hold everywhere | yes | |
| A company's privacy threshold, routes it allows, data classes, restricted names | | `layer.json` |
| House rules, company-only lessons, company slash commands | | `rules/`, `lessons/`, `commands/` |
| The company's model packs and notes about its models | | `packs/` |
| Setup guide, IT requests, screenshots of the company's own screens | | `docs/` |
| The company's brand preset, its own visual templates | | `themes/presets/`, `templates/` |
| The company's settings catalog (what its Desktop saved) | | `catalogs/` (written there by `pbik catalog refresh --name <n>` while the layer is active) |
| A fix or idea that would help anyone | yes (bring-home list in a company kit) | |

## The folders

```
<kit>/                       the core (core-manifest.json records every core file)
  layers/
    example/                 the example layer: ships with the core, made-up content, never active by default
    <company>/               a company layer: kept by every core import, never part of a core release
  projects/                  never touched by an update (and never inside the master kit)
  kit.local.json             this machine's choices (git-ignored, never touched by an update)
  releases/                  core release output (git-ignored)
  .pbik/                     local state: core backups, markers (git-ignored)
```

`kit.local.json` holds what differs per machine: `layer` (the active layer), `targetDesktop`, `allowPreviewVisuals`,
`harnessBrowser`, and from v1.13 `reportsFolder` (where projects are saved, outside the kit and OneDrive) and
`coreSource` (where updates come from). The agent sets them: `pbik layer use <name>`, `pbik machine set <key> <value>`. A key it doesn't
hold still comes from the per-person settings file (where v1.12.3 kept them; `pbik machine move` copies them over),
then the default. Model pack folders stay in the per-person file, so every project on the machine finds them.

## Plug-in points

Each one is off unless the active layer provides it: with no layer the kit behaves exactly as before.

| Plug-in point | In the layer | What the core does with it |
| --- | --- | --- |
| Project defaults | `layer.json` `projectDefaults`: `honestData`, `routes`, `customVisuals`, `catalog`, `dataClass` | used for a key a project's project.json doesn't set (project.json always wins) by build, validate and the honest-data rule |
| Lessons | `lessons/*.md`, IDs with `lessonPrefix` | read after the core lessons; `tools/lessons.py check` checks their format and that none repeats a core rule |
| Rules | `rules/*.md` | `pbik layer sync` writes them for Claude Code (`.claude/rules/layer/`) and Copilot (`.github/instructions/layer.instructions.md`) |
| Commands | `commands/<name>.md` | `/<name>` in Claude Code (`.claude/commands/layer/`), `/layer-<name>` in Copilot; a name the core already has is refused |
| Model packs and notes | `packs/<Model>/pack.json`, `model-notes.md` | listed as a team pack folder |
| Docs | `docs/` | listed by `pbik layer show` and in the generated rules |
| Themes | `themes/presets/<name>.json` | `/theme` and gen_tokens.py offer it; a name the core also has is the layer's |
| Templates | `templates/<type or type.style>.json` | `pbik build` uses it; a name the core also has is the layer's |
| Settings catalog | `catalogs/<name>.json` | validate reads it; `pbik catalog refresh --name <name>` writes a new one there |
| Approval window | `policy.approvalWindow.code`: `screen-control` (core) or `always` | the window asks for the typed code always, or only while screen control is on |
| Data classification and screenshots | `policy.dataClassification`: `defaultClass`, `screenshotGuard` (classes) | a project without a class gets the default; screenshots and live DAX of the listed classes run on the made-up model only (restricted is always listed) |
| Restricted-data list | `policy.restrictedData`: name globs (`*Salary*`) | a model with a matching table, column or measure is guarded as restricted, whatever its class |
| Harness browser | `policy.harnessBrowser`: `chromium` (core), `msedge`, `chrome` | the app-visual harness launches it; this machine's kit.local.json `harnessBrowser` wins |
| Org-chart layout | `policy.orgChartLayout`: `flextree` (core) or `d3tree` | written into org-chart kit visuals that declare it, unless layout.json sets it |
| House rules (v1.13.23) | `policy.houseRules`: `{"no-side-nav": true}` (ids from design/rules/house-rules.json, all off in the core) | every build obeys them whatever the wireframe or the agent drew, and its summary says what each one removed; a project can turn one on too (project.json `houseRules`), never off |
| Wireframe extras | `wireframe/extra.css`, `wireframe/extra.html` | drawn into every high-fidelity wireframe |
| Guide slots (v1.13) | `docs/slots/<slot>.md`: setup-intro, it-ticket, setup-screenshots, setup-after, build-intro, model-notes, build-screenshots, screenshot-policy | `pbik guide setup` / `build` and setup fill them into the guides; `it-ticket` (with `{items}`) is the IT request text setup writes |
| Real-data screenshots (v1.13) | `policy.dataClassification.realDataScreenshots`: classes | screenshots and checks of real data only for these classes (core, v1.13.10: public and internal; the layer's list replaces it; made-up data always; restricted and not known: never) |
| Update source (v1.13) | `policy.updateSource`: a git URL | where `update check` and "update framework" find new core releases (kit.local.json `coreSource` wins) |
| Layer tests | `tests/test_*.py` | run by `tools/run_tests.py` while the layer is active (the core suites run on the core alone) |
| Bring-home list | `bring-home.md` | `pbik layer show` and doctor count the open items |

`pbik layer new <name>` makes an empty layer with every folder; `pbik layer check` checks it; `layers/example/`
shows each point with made-up content.

## Where the core still decides

These can't be changed from a layer without editing the core, on purpose or for now:

- **A core slash command can't be replaced.** A layer adds its own commands and extends a core one through its rules
  ("at /plan, after the core's steps, also ..."). Replacing one would leave two commands with one name.
- **The core's own docs don't change.** docs/WORK-SETUP.md and docs/IT-REQUEST.md stay general; the layer ships its
  own setup guide and IT requests in `docs/`, and the generated rules point to them.
- **Copilot's main instructions file stays the core's.** Layer rules reach Copilot through
  `.github/instructions/layer.instructions.md` (VS Code reads every instructions file there).
- **Lesson indexes**: docs/lessons/README.md lists the core lessons only; a layer's lesson file carries its own index.
- **A layer can add guards, never lift one**: restricted stays guarded, and project.json always wins over a default.
- **Template colours**: the recolour palette (design/templates/palette.json) and the templates index stay the
  core's; a layer template is used as it is.
- **Records about Power BI Desktop are core files**: `pbik desktop observe` (tools/pbik/desktop-observed.json),
  `pbik schemas support --refresh` (schema-support.json) and `pbik templates harvest` write core files, because what
  a Desktop release writes is the same at every company. In a company kit, write what was learned on the
  bring-home list; it is recorded where the core is made.

## The core fingerprint

`core-manifest.json` at the kit root records the core version, pbik's version, the release date and the SHA-256 of
every core file (text read with LF line ends, so a checkout's line endings don't count). Core files are every file of
the kit except `layers/<name>/` (but `layers/example/` is core), `projects/`, `releases/`, `.pbik/`,
`kit.local.json`, the files `pbik layer sync` writes, and the Model and Reference drop folders.

`pbik core verify` compares the working core with it and lists every core file that changed, was removed or was
added, in plain words. The kit test fails on any difference and says the change belongs in the layer or on the
bring-home list. The one exception is the place the core is made (marked once with `pbik core source --here`): there,
differences are unreleased core edits, listed but not failed, until the next release records them.

## Release and import

**Release** (only where the core is made): `pbik core release`

1. Checks pbik's version is above the last work kit version recorded in MERGE-NOTES.md, and the kit version (the
   newest row in VERSIONS.md) isn't below the last release.
2. Writes core-manifest.json, then `releases/pbip-kit-core-<version>.zip` with every core file, the manifest, the
   version and the changelog (VERSIONS.md's release rows), plus the manifest and changelog beside the zip.
3. Says when the release holds the private UDF library (it always does today): share it only with kits allowed to
   have it, never publicly.
4. Then commit, tag `v<version>` (annotated, with the core fingerprint in its message) and push the tag. **The tag
   is how the core travels**: a company kit takes GitHub's download of the tag (zip or extracted folder) or a checkout
   of it. The download carries the committed core-manifest.json, and the import checks every file against it. The
   zip in `releases/` is the same core for a machine that can't reach GitHub; it isn't committed.

**Import** (in a company kit): `pbik core import <download, folder or zip>` (`--dry-run` to see first)

1. Refuses in a report project, and refuses while the working core has edits its release doesn't have: it lists
   each one (move it into the layer, write it on the bring-home list, undo it, import again).
2. Checks every file of the source against its manifest (a changed, missing or extra file refuses), shows the core
   fingerprint and refuses a different one than `--expect` names, and refuses unsafe paths, a source that isn't a
   core, and an older core (unless `--allow-older`). A kit whose own pbik has no `core import` yet runs the
   downloaded core's pbik with `--into <kit>`.
3. Saves the old core as a backup zip in `.pbik/core-backups/` (import it with `--allow-older` to go back).
4. Removes every old core file and writes the new ones: never a blend. `layers/`, `projects/` and `kit.local.json`
   are kept.
5. Syncs the active layer, runs every test suite and reports the result in plain words.

**No layer is ever turned on by itself.** A release never carries kit.local.json, an import never chooses a layer,
and a new kit runs as the core alone until `pbik layer use <name>`. The made-up example layer is refused in a kit
that has a company layer (`--example` tries it on purpose), and `pbik layer show` and doctor warn when it is on there,
or when a kit's only company layer is left off.

A kit that has never had a core release record (the work kit before step 2 of MERGE-NOTES.md) imports with
`--first`: every kit file outside `layers/`, `projects/` and the local settings is then replaced, so every
company-only part must be in the layer first.

## The UDF library

design/udf/library/ (the park-kpi KPI card functions) is used with the author's permission. It stays in the core,
in its own folder marked by PRIVATE.md ("used with the author's permission; private; never public"). The export
check's public mode (`--public`, and `--root` for another repository such as the examples) fails on any file from
it, any copy of one of its files, and any of its function names; no allow-list entry lets them through.
