pbik rules (tools/pbik/README.md has every command) and the Desktop and PBIR facts that came with them.

## Running pbik
- Run `python tools/pbik/pbik.py <command>` from the project root (no install), `tools\pbik\pbik.cmd`, or `pbik` after
  `pip install --user -e tools\pbik`.
- Drive builds from layout.json: it carries everything structured (PowerShell 5.1 strips quotes from JSON arguments,
  so never pass JSON on the command line). There is no per-rep build.py since pbik 0.6.
- `pbik build` is idempotent: run it twice and the second run must print "No changes". It writes only files whose content
  changes, so a clean `git diff` after a rerun is the check.
- Visuals without an ID (`P<n>-V<nn>_` folder) are never touched by `pbik build`; `pbik validate` reports them as errors.
- Properties pbik wrote and that left layout.json are removed on the next build, from the list in
  design/specs/visual-map.json (`owned`). Don't edit that file; if it's lost, the next build still sets everything,
  but properties dropped from layout.json in the meantime stay until `--reset`.
- `pbik build --reset` rebuilds each visual from its template, so Desktop-made changes inside ID'd visuals are lost:
  ask first.
- Schema checks use the cache in tools/pbik/schemas/ (`pbik schemas fetch <Report>`, git-ignored). Microsoft doesn't
  publish every version Desktop writes (visualContainer 2.14.0 is a 404); those files get a "not cached" warning.
- The base theme follows the target Desktop too (B-17): taken from a report that Desktop made and saved
  (`pbik desktop observe`, tools/pbik/desktop-observed.json), never from memory; a newer one drew every card blank.
- Calculated tables go into the TMDL with `pbik model table add` (Desktop closed), not through the modeling MCP: added
  there with Desktop open, they didn't appear in Desktop and weren't saved.
- design/specs/project.json `targetDesktop` caps the `$schema` versions pbik writes to what that Desktop supports
  (Microsoft's published schema CHANGELOGs, tools/pbik/schema-support.json); validate errors on newer ones. Its
  `catalog` names the settings catalog validate warns from. Never change the target without asking
  (docs/UPDATE-ROUTINE.md).
- `pbik desktop reload` refuses while Desktop has unsaved changes and reloads the report only, never the model
  (`reloadModelDefinition` false). Exit code 3 means the bridge isn't available: that is "not checked", not "clean".

## When the Desktop Bridge is missing (exit 3; tools/doctor.ps1 says so)
- Nothing else changes: build and validate run on disk. Put the reload in the numbered Desktop click list as manual
  steps instead of running `pbik desktop reload`: 1. In Desktop, File > Close (don't save). 2. Open
  `<Report>.pbip` again from File Explorer. 3. Check the title bar shows no unsaved mark before going on.
- Screenshots: ask me for one PNG per page at 100% zoom (View > Page view > Actual size; Win+Shift+S), saved to
  `_snapshots/<page>.png`, instead of `pbik desktop screenshot`. Note "screenshots by hand, not page-exact" in
  review.md. The build's own comparison with the wireframe then reads the report's files only, and says so.

## Desktop and PBIR facts
- One safety gate (v1.13.23, pbikit/deskgate.py): before every single file is written and every time a window is closed or
  reloaded, each Desktop window showing this report, or another report on its model (its .pbip or its definition.pbir), must
  say "nothing unsaved"; this report's own window is asked last, right before. Unsaved, an error, or no clear answer within
  2 minutes: the step stops, and what it had changed is put back, so nothing is written. Say its sentence in full
  ("Desktop has unsaved changes. Save, or close without saving, then type continue. Even if you save, the next build puts
  back whatever the plan sets ...") and wait. The one exception: the kit's own mark (its recalculation or reload) in a window
  the same run opened and saw clean; so pass on its line "Don't edit the report window the kit opens until the summary appears, or your edits could be
  lost." while the step runs, and the summary's reminder after it. Never close or reopen a window without asking the person
  first (start.md). Two limits (docs/guides/build-guide.md): an edit in the split second between the last answer and the
  write, and edits in the kit's own window. Seen in 2.161: a report never saved in that Desktop can say
  "unsaved" by itself on opening; a recalculation always does; a reload and a picture don't.
- Page-only screenshots: `pbik desktop screenshot --report <Report> --page <display name> --out <png> --region 0,0,1920,1080`
  (bridge capture v2), no Filters strip.
- Page-navigation buttons target the page **name** (the page.json `name`, a hex id), not the display name; pbik writes
  the name and `pbik validate` flags a display name.
- Filter values must be typed like the column: `2024L` (whole number), `1.5D` (decimal number), `'text'`. A number
  written as text never matches; pbik types values from the TMDL and validate flags text numbers.
- Desktop test round 1 (2026-10-17), from the Rep 4-7 files Desktop saved: button `text` / `fill` / `outline` / `icon`
  formatting sits on `{id: default}` with `show` selector-less, or Desktop ignores it (pbik does this for `props`); a
  bar chart's fx colour is per data point (data wildcard, no column metadata); a horizontal bar chart's value-axis line
  is `y1AxisReferenceLine`; table column widths are `columnWidth` on the column's metadata; the theme's slicer
  `data.mode` Dropdown needs `slicerMode` on the visual for a list. On save Desktop adds `active: true` to the first
  category field and drops `isDefaultSort: false`; pbik writes both the same way.
- Bookmarks (Rep 5, as Desktop saved them): `options.targetVisualNames` with `applyOnlyToTargetVisuals`, and
  `suppressActiveSection` so applying one doesn't switch page; display bookmarks add `suppressData`, a reset of the
  pane slicers is a data bookmark with `suppressDisplay` and nothing saved. A hidden visual is
  `singleVisual.display.mode: "hidden"` under its page's section. A button's bookmark is the bookmark id, not its
  display name.
- Report extension measures (reportExtensions.json) are bound with `SourceRef.Schema = "extension"`; an ImageUrl measure
  needs `dataType` Text.
- No PBIR property hides the table sort indicator; it sits at the left edge of a right-aligned sorted column.
- cardVisual per-field objects in the theme need `"$id": "default"`; set `layout.calloutSize` (75) or the aboveValue
  label clips.
- A conditional-formatting rule on a cardVisual `referenceLabelDetail.detailFontColor` with a wildcard selector doesn't
  render (tables render the same rules fine). Use a hex-returning measure on the detail colour instead (the measure must
  be in the TMDL first).
- Table per-column header alignment: `columnFormatting` on the field's `metadata` selector with `alignment` and
  `styleHeader: true`; `columnHeaders` per field is ignored. Theme `total.totals: false` didn't hide totals; set it on
  the visual (`props: {"total.totals": false}`).
- A theme change shows in Desktop after a report reload; there is no need to reopen.
- report.json (layout `report`: filter pane, report settings) isn't applied by Desktop's reload during the preview
  (Learn, external editing, 2026-09-29): close without saving and reopen; `pbik build` says so when it changed.
  Automatic filters reach visual.json only after the filter pane has been opened once, so with a collapsed pane
  they may never be saved: expected, and `pbik roundtrip` labels them `pane`, not as fixes. Desktop saves them with
  no `howCreated` and no condition (name, field, type), not `howCreated: Auto` (smoke save, 2026-11-10).
- Deneb (Patterns page save, 2026-10-24): `visualType` deneb7E15AEF80B9E4D4F8E12924291ECE89A, fields on the
  `dataset` role, the spec as one string in `vega.jsonSpec`, `stateManagement` beside it, and report.json
  `publicCustomVisuals` listing the visual. Deneb 2.0.1.0 (scratch save, 2026-11-16) also saves `developer.version`
  ('2.0.1.0') and `vega.version` (the Vega-Lite version, '6.4.3'); still no provider or config. pbik writes Vega-Lite
  specs only. Cross-filtering is off until `vega.enableSelection` is true (Deneb's editor: Project setup >
  Cross-filtering, not the Format pane), with `selectionMode` simple and `selectionMaxDataPoints` (default 50, max
  250); in simple mode Deneb handles the clicks and the spec styles rows by the `__selected__` field (on/off/neutral).
- A private .pbiviz (scratch save, 2026-11-16): the package unzipped into `<Report>/CustomVisuals/<guid>/`
  (`package.json` and `resources/<guid>.pbiviz.json`, same content, re-indented with CRLF) and a report.json
  `resourcePackages` entry `{name: <guid>, type: CustomVisual, items: [{name/path: <guid>.pbiviz.json, type:
  CustomVisualMetadata}]}`; the visual.json `visualType` is the guid and its roles are the visual's own.
- Kit custom visuals in Desktop (v1.11 reviews, 2026-11-17): a visual's own filter (`applyJsonFilter`) doesn't
  filter the visual itself but makes Desktop re-query and redraw the rest of the page on the thread the visual
  animates on, and it also filters the page's slicers (pbik build writes NoFilter from kit visuals to slicers);
  Desktop sends an empty update (no data view) while it loads, before the rows; selections alone left cards and
  tables unchanged, real filters work. The new card scales an image to the tile's width, not to fit inside it.
- Button slicers (2026-11-17): a slicer whose formatting held text where Desktop saves a number (an unresolved token
  name, `'control.tileRadius'`) took no clicks, and a template's leftover `syncGroup` tied slicers on different
  fields together; the button-slicer template is now a clean harvest of one made in Desktop (no formatting), pbik
  build resolves or rejects token names, and validate flags both.
- Button slicer clicks (v1.13.9 Desktop test, a made-up model, year buttons on a disconnected year table): a
  template's leftover hidden visual filter (filterConfig on Date[Year], a table the model doesn't have) makes Desktop
  show "Something's wrong with one or more filters" and no buttons, so clicks change nothing. A leftover saved
  selection on another field, a saved selection on the slicer's own field, and a "show items when the value is 1"
  measure filter all kept working. pbik build starts every button slicer from the clean template and drops the
  named template's filters, saved selection and sync group.
- Temp files (v1.13.2, work laptop): an agent's shell may have its own per-session TEMP that PowerShell, Desktop and
  later sessions can't see (and that is cleared when the session ends). pbik writes query files and other temp files
  in the kit's own temp folder (`~/.pbik/tmp`, PBIK_TEMP; `pbikit.slicerfit.kit_temp()`), never `tempfile.gettempdir()`.
- Two Desktops open (v1.13.2): the bridge and the DAX runner can't guess which one: `pbik desktop --pid <id> ...`
  (the PBIDesktop.exe id from Task Manager > Details), `pbik desktop port --pid <id>`, run-dax.ps1 `-ProcessId <id>`.
  The port comes from the running Analysis Services process, never from a port file (a closed Desktop leaves one).
- The review loop (v1.13.23, pbikit/reviewloop.py) runs in every `pbik build` and `synth run`; `pbik review` runs it
  again. It never forces a reload, keeps a fix only when neither likeness nor
  polish drops and one gains more than noise (0.5 points or 1), else takes it back and says so (the layout before the first fix is kept as layout.before-fixes.json), and never
  removes a visual. Closing and reopening happens by itself when report.json or the theme changed.
- Tables on Desktop 2.160 (seen 2026-12-15): the theme's `actionButtonSection` `show: false` per table type hides the
  "Filter (0)" button; the same on the visual is outside the schema.
- Screenshot fallback (v1.13.2): page-exact screenshots need the bridge's capture v2 (`--region`). When it isn't
  there (an older Desktop, or the bridge is off), capture v1 gives the visible canvas with the Filters strip, and
  without any bridge the person takes one PNG per page by hand (see "When the Desktop Bridge is missing"); either
  way review.md says "not page-exact". The build's comparison still runs (v1.13.23): it finds the page in the
  visible canvas (the page set to fit the window, pictured at twice its size).
- Desktop 2.155 limits (v1.13.4, work; design/known-gaps.md D155-1 to 3): no page-exact screenshots (`--region` falls
  back to the visible canvas and says "not page-exact": note it in review.md; the comparison with the wireframe still runs); no error log
  the agent can read (ask the person to copy Desktop's error message, Copy details, into the chat); a card's label
  can't be bound to a measure (put the year in the subtitle or a text box; validate warns on a 2.155 target).
- HTML Content (v1.13.2, from the kit's own build rules, still "verify in Desktop"): it is a custom visual (ladder
  step 4: the IT check and the fallback register first); its measure returns HTML as Text; pbik turns on
  `compatibility.legacyRendering`; under 43px tall it shows nothing (build and validate warn); a page exported to PDF
  or PowerPoint draws only certified visuals, so it needs a fallback there.
