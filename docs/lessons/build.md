# Build method

Read by /plan (layout.json keys), /build and /fix. Format and placement: docs/lessons/README.md.

## Index
<!-- lessons:index -->
| ID | Lesson | Enforced by |
| --- | --- | --- |
| B-01 | Build through the kit, never by hand | – |
| B-03 | Build the first repeated unit first | – |
| B-04 | Copy a setting Desktop saved instead of guessing | `pbik validate` warns on settings outside the catalog (`pbik catalog show`) |
| B-05 | A template's reference lines are dropped, so give the visual its own | pbik build drops a field-bound template line (since 0.6.1) |
| B-06 | Measure-driven text is an expression, not a literal | – |
| B-08 | Field parameters bind every underlying field | pbik build writes every field in parameter order plus `fieldParameters` (since 0.3) |
| B-09 | Every Deneb visual names a fallback | `pbik validate` errors on a Deneb visual without one |
| B-10 | Record the build method of every visual | design/scripts/audit_ids.py flags a visual without one |
| B-11 | Filter on a measure only at visual level | pbik build stops with an error on a page measure filter |
| B-12 | HTML Content visuals use legacy rendering and room to draw | pbik build sets `compatibility.legacyRendering` and warns under 43px; `pbik validate` warns too |
| B-13 | Roundtrip after every hand polish, then update layout.json | – |
| B-14 | Image cards get no saved sort | `pbik build` drops `sort` from a `udfCard` (tools/pbik/tests/test_udf.py) |
| B-15 | Build snaps to the grid and writes missing alt text; N/A never covers a "no" | `pbik build` (gridsnap.py, auto alt text); `pbik score` (mark_na); tests/test_v17.py PolishV110Tests |
| B-16 | Kit visuals send their click filter after the move lands | the kit template (scene.ts `Later`, updates.ts `UpdateGate`); the harness simulates the round trip and the empty update (`roundTrip`, `emptyFirst`) and checks `smooth`; validate warns on a missing NoFilter |
| B-17 | The base theme follows the target Desktop, from a Desktop-made report | `pbik build` gives a report the target's base theme; `pbik validate` errors and doctor fails on a newer one (pbikit/basetheme.py, tools/pbik/desktop-observed.json) |
<!-- /lessons:index -->

## B-01 Build through the kit, never by hand
- **Rule:** Run gen_theme.py, then `pbik build` from layout.json alone (theme, opening page, navigator states and
  every setting are layout keys); what it can't express, even with `{"raw": ...}`, is a pbik gap: report it by ID.
- **Why:** per-rep build.py scripts and patches drifted from layout.json and couldn't be rerun safely.
- **Enforced by:** not enforced (read at /build, which forbids build code)
- **Source:** pbik 0.6 (kit v0.3)

## B-03 Build the first repeated unit first
- **Rule:** Build the first card (or any repeated unit), screenshot it, and only then repeat it.
- **Why:** a mistake in a repeated unit is repeated in every copy before anyone sees it.
- **Enforced by:** not enforced (read at /build)
- **Source:** CLAUDE.md before v0.5 (rep not recorded)

## B-04 Copy a setting Desktop saved instead of guessing
- **Rule:** Look up object, property and enum names in a Desktop-saved visual.json (Patterns page, templates, an
  earlier rep). For a Desktop-only fix, save once, diff against an untouched sibling, copy the exact JSON into layout
  `props` (`{"raw": ...}`); a setting worth reusing goes into a template (`pbik templates harvest`).
- **Why:** guessed names validate but Desktop ignores them.
- **Enforced by:** `pbik validate` warns on settings outside the catalog (`pbik catalog show`)
- **Source:** Rep 7

## B-05 A template's reference lines are dropped, so give the visual its own
- **Rule:** Put reference lines in the visual's own `referenceLines` in layout.json.
- **Why:** a template line bound to a field drew at 0 with the template's old label ("Company: 0").
- **Enforced by:** pbik build drops a field-bound template line (since 0.6.1)
- **Source:** Rep 9

## B-06 Measure-driven text is an expression, not a literal
- **Rule:** Bind measure-driven titles, subtitles and axis ends with a `cf` entry (`kind: "value"`) or
  `container.title: {measure}`, and set no literal on the same property after it. On a gauge, put colour measures on
  the objects without a selector.
- **Why:** a literal set after the measure replaces it.
- **Enforced by:** not enforced (read at /build)
- **Source:** CLAUDE.md before v0.5 (rep not recorded)

## B-08 Field parameters bind every underlying field
- **Rule:** Bind a field parameter as a `fieldParameter` item in layout.json.
- **Why:** binding only the display column drew one bar named after the selected field.
- **Enforced by:** pbik build writes every field in parameter order plus `fieldParameters` (since 0.3)
- **Source:** Rep 5

## B-09 Every Deneb visual names a fallback
- **Rule:** Give each Deneb visual a native or SVG `fallback` in layout.json.
- **Why:** where custom visuals are blocked, `--no-custom-visuals` (or project.json `customVisuals: false`) builds it.
- **Enforced by:** `pbik validate` errors on a Deneb visual without one
- **Source:** kit v0.4

## B-10 Record the build method of every visual
- **Rule:** Set `build.method`, `build.step` and `build.reason` per visual ID (design/reference/layout-schema.md).
- **Why:** the visual-method ladder can only be checked against what was recorded.
- **Enforced by:** design/scripts/audit_ids.py flags a visual without one
- **Source:** kit v0.4

## B-11 Filter on a measure only at visual level
- **Rule:** Put measure filters (`{field: "[M]", op: ">", value: 0}`) in a visual's `filters`, never a page's.
- **Why:** Power BI filters on a measure only per visual; a page filter on one does nothing useful.
- **Enforced by:** pbik build stops with an error on a page measure filter
- **Source:** kit v1.2

## B-12 HTML Content visuals use legacy rendering and room to draw
- **Rule:** Keep HTML Content visuals (any `htmlContent<GUID>` type) at least 43px tall.
- **Why:** shorter, the visual has no room to draw its content.
- **Enforced by:** pbik build sets `compatibility.legacyRendering` and warns under 43px; `pbik validate` warns too
- **Source:** kit v1.2 (not Desktop-tested yet)

## B-13 Roundtrip after every hand polish, then update layout.json
- **Rule:** After polishing in Desktop and saving, run `pbik roundtrip <Report>` and carry what it lists into
  layout.json (`desktopPosition`, props, IDs for new visuals with `--name-new`) until a rebuild prints "No changes".
- **Why:** a polish that only lives in the report files is undone or fought over by the next build.
- **Enforced by:** not enforced (read after every hand polish; `pbik build` prints "No changes" when done)
- **Source:** batch 3 item 12 (2026-11-13)

## B-14 Image cards get no saved sort
- **Rule:** Write no saved sort on a card whose only output is an image (an SVG measure or calculation).
- **Why:** the saved sort keeps the old expression text; after a rename the study's card still named the old function.
- **Enforced by:** `pbik build` drops `sort` from a `udfCard` (tools/pbik/tests/test_udf.py)
- **Source:** UDF KPI card study, Study 2 (2026-11-15), F-05

## B-15 Build snaps to the grid and writes missing alt text; N/A never covers a "no"
- **Rule:** Let `pbik build` snap layout.json (column edges, tops and bottoms on the 8 px line, a row's bottoms level)
  and write alt text where none was written; mark a hand-placed visual with `desktopPosition` or `snap: false`.
- **Why:** the UDF card gallery lost alignment and accessibility to 1-8 px slips and text boxes without alt text.
- **Enforced by:** `pbik build` (gridsnap.py, auto alt text); `pbik score` (mark_na); tests/test_v17.py PolishV110Tests
- **Source:** kit v1.10 (2026-11-16)

## B-16 Kit visuals send their click filter after the move lands
- **Rule:** A kit visual shows a click at once and sends its filter (and its saved view) after the move lands; an
  update that brings the same rows draws nothing again; new rows morph by key; the empty update Desktop sends while
  loading never removes a layer; kit visuals never filter the page's slicers (NoFilter, written by pbik build);
  screens change through `Morpher` (shared parts morph by key, no blank frame, no entrance replay).
- **Why:** Desktop redraws the rest of the page on the thread the visual animates on when a filter or a save
  arrives: 30-46% frozen frames on clicks, a blank org chart after the empty update, pills shrinking to the click.
- **Enforced by:** the kit template (scene.ts `Later`, updates.ts `UpdateGate`); the harness simulates the round
  trip and the empty update (`roundTrip`, `emptyFirst`) and checks `smooth`; validate warns on a missing NoFilter
- **Source:** v1.11 Desktop reviews, 2026-11-17

## B-17 The base theme follows the target Desktop, from a Desktop-made report
- **Rule:** A report's base theme is the one the target Desktop itself writes, recorded from a report that Desktop
  made and saved (`pbik desktop observe`), never a name from memory; a target with no recorded release stops the
  build until one is recorded.
- **Why:** a report carried a base theme from a newer Desktop than its target, and every card drew blank there,
  while the `$schema` versions were already capped.
- **Enforced by:** `pbik build` gives a report the target's base theme; `pbik validate` errors and doctor fails on
  a newer one (pbikit/basetheme.py, tools/pbik/desktop-observed.json)
- **Source:** work kit v1.18 Desktop checks, rebuilt in v1.12.2 (2026-11-28)
