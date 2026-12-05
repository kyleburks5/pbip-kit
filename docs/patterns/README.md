# Pattern library

Patterns for reports that answer "compared with what?" and "is anything wrong?" rather than only "how much?".
`/plan` records the design ambition first (spec.md: baseline, normal, exceptions, partial or stale data per key
number), then picks patterns from here and names them on each visual in layout.json (`pattern`).

| Pattern (`pattern` key) | Question it answers | Native build | Lowest step that draws it all |
| --- | --- | --- | --- |
| [Range band with current-period dots](range-band.md) (`range-band`) | Is this period inside its usual range? | Line chart: min / max lines + current as dots | 1 native (band shading: error bars, to harvest) |
| [Dumbbell rows with change labels](dumbbell.md) (`dumbbell`) | How far did each member move between two points, and which way? | none (two marker-only series have no connector) | 2 SVG measure in a table |
| [Small multiples against an expected line](small-multiples-expected.md) (`small-multiples-expected`) | Which members are off their expected path? | Line chart with small multiples + an expected series | 1 native |
| [Brushed range selection](brushed-range.md) (`brushed-range`) | What happens in the period I pick? | Between slicer on the date above the chart | 1 native (brushing on the chart itself: 3 Deneb) |
| [Partial-period markers](partial-period.md) (`partial-period`) | Is the last point complete, or still filling up? | Separate "partial" series, lighter, marker only | 1 native (a true hollow point: 3 Deneb) |
| [Data freshness line](freshness-line.md) (`freshness-line`) | How current is this, and can I trust it today? | Text measure in a card + category-axis reference line | 1 native |
| [Exception list](exception-list.md) (`exception-list`) | Which members need attention, worst first? | Table whose measures are blank for normal rows | 1 native |
| [Direct labels instead of legends](direct-labels.md) (`direct-labels`) | Which line or bar is which, without a lookup? | Legend off; series / category labels on the marks | 1 native (line-end labels: series labels, to harvest) |
| [Page header stack](page-header-stack.md) (`page-header-stack`) | Where am I, what is this page for, and what should I read first? | stub: title card + rule (description line still to do) | 1 native (`cardVisual.header-title`, `shape.rule`: clean harvest, confirm in Desktop) |
| [Headline banner](headline-banner.md) (`headline-banner`) | What is the one thing to know on this page right now? | stub: see the page | 1 native (template needs a Desktop-saved sample) |
| [Ranked bar table](ranked-bar-table.md) (`ranked-bar-table`) | Who ranks where, by how much, which way are they moving, and are they OK? | stub: see the page | 1 native (template needs a Desktop-saved sample) |
| [Two-KPI tinted card](two-kpi-card.md) (`two-kpi-card`) | How do two related numbers stand against each other (actual and target, this year and last)? | stub: new card, two small-multiple tiles | 1 native (`cardVisual.two-kpi-card`: clean harvest, confirm in Desktop) |
| [Tabs with underline](tabs-underline.md) (`tabs-underline`) | Which view am I on, and what else is there? | stub: page navigator, or bookmark navigator + display-only bookmarks | 1 native (`bookmarkNavigator.tabs-underline`: clean harvest, confirm in Desktop) |
| [Text link button](text-link-button.md) (`text-link-button`) | Where do I go for more? | stub: see the page | 1 native (template needs a Desktop-saved sample) |
| [SVG KPI card](svg-kpi-card.md) (`svg-kpi-card`) | What is the headline number, how did it change, and what is its trend? | stub: new card with a reference label first | 2 SVG (optional: a card function from the kit UDF library as a `udfCard`, inline by default; `cardVisual.svg-kpi-card`: clean harvest, confirm in Desktop) |
| [Shared panel](panel.md) (`panel`) | Which numbers and charts belong together? | One shape; the visuals on it have no background of their own | 1 native (`shape.panel`: clean harvest, confirm in Desktop) |
| [Rail + panel layout](rail-panel.md) (`rail-panel`, a layout style) | Which member am I looking at, and what is its whole story? | Rail shape at the page edge with pickers; one panel; tabs | 1 native (preset `rail-panel`, optional) |
| [Spatial canvas](spatial-canvas.md) (`spatial-canvas`) | Where in a space (court, body, floor plan, pathway, service areas) do things happen, and which areas run hot or cold? | Scatter over a kit-drawn picture of the space; areas in a table | 4 kit custom visual for clickable areas (`--from spatial-canvas`); 1 native for points only |
| [Radial clock](radial-clock.md) (`radial-clock`) | When in the day does the volume come, and when does it go wrong? | Column chart by hour, colour from an fx step measure | 4 kit custom visual for the dial, motion and click filter (`--from radial-clock`); 1 native for exported pages |
| [Honest data](honest-data.md) (`honest-data`) | Can I trust this number, and is it good for its kind? | Measures blank or faded under the small-sample threshold, colour within the group's own band, shape as well as colour | 1 native (kit visuals: `honest.ts`) |
| [Panel style layout](panel-style-layout.md) (`panel-style-layout`, a layout style; house style) | How do these few members compare, each telling the same story side by side? | Header band; one full-height panel per member (2-6): share bar, big number with a change chip, quarterly mini columns, threshold histogram, top N | 1 native (`pbik layout panels`, preset `panel-style`; icons step 2, kit-drawn) |
| [Threshold histogram](threshold-histogram.md) (`threshold-histogram`) | How is a duration spread out, and how much is inside the limit? | Column chart on a continuous axis, per-point colour by the threshold, dashed average line | 1 native |
| [Label-above bars](label-above-bars.md) (`label-above-bars`) | Which few items are biggest, with room for their names? | Bar chart with a zero spacer series carrying the name as its label detail | 1 native |
| [Breakdown wall](breakdown-wall.md) (`breakdown-wall`) | For the measure I pick, how does every way of slicing it compare with last year? | Metric picker + SWITCH measures with a dynamic format string, one table per dimension | 1 native |

## App-visual patterns (v1.11)

Moves that make a page feel like an app (morph between layouts, unit charts, drill zoom, view pills, range select,
live headline, focus and dim) and the page polish around them (KPI cards with mini bars, forecast bullets, context
strip, pills and badges) are in [app-visuals/](app-visuals/README.md), with the route pbik picks for each and the
[how to describe a visual](app-visuals/describe-a-visual.md) guide.

## Styles: choosing the layout and preset

/plan picks one style per page by its **Use when** / **Avoid when** lines in design/themes/presets/README.md
("Styles"), names its preset in the Pattern choices row, and uses the style's layout pattern where it has one
(`rail-panel`). Studies of other reports add styles here (from a project's design/reviews/WRAPUP-study-*.md).

## How a pattern page is laid out

- **The question it answers** (one sentence a reader would ask), then a **Use when** and an **Avoid when** line
  (/plan quotes them as the reason for each pattern it picks), then **When to use** in more detail.
- **Design**: what is drawn and what each mark means, with the colours as token names.
- **Build**: the visual-method ladder for this pattern (CLAUDE.md "Visual-method ladder"): what each step draws, and
  the step `/plan` should normally pick. Record the step and reason in layout.json `build`.
- **Measures**: the DAX the pattern needs, as a sketch to adapt (test it query-scoped first, docs/lessons/dax.md).
- **layout.json example**: pbik keys only (tools/pbik/README.md). Properties marked *harvest* are not yet in the
  settings catalog (`pbik catalog show`): set them once on the Patterns page in Desktop, save, and copy the saved
  JSON (docs/lessons/build.md), or pick the lower-fidelity native form until then. `pbik validate` warns on any
  property outside the catalog.
- **Wireframe**: what `gen_wireframe_hf.py` draws for `pattern` (one renderer per pattern).
- **Audit**: what goes into design/specs/audit.json for the pattern's numbers.

## Rules shared by every pattern

- Every headline number has a comparison (a baseline: prior period, target, expected or peer), drawn next to it.
- Normal is drawn quietly (light tokens: `border`, `slateLight`, `neutralTint`); exceptions take the accent colour.
- Partial or stale data is marked where the number is, not only in a footnote.
- Colour is never the only signal: pair it with a label, a symbol or position (CLAUDE.md "Accessibility").
- Measures a pattern adds as report extension measures are self-contained: one extension measure never references
  another (docs/lessons/dax.md; the visuals failed in Desktop). Repeat shared logic in VARs, or ask for the
  measures in the model.
- Aggregates only (docs/it-security.md): no pattern needs row-level data; Deneb datasets are the visual's own
  aggregated query, like any other visual.
