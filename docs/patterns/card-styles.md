# Card styles

`pattern: "card-styles"`: the card style library (v1.12.3). One layout key, `cardStyle`, builds a named card;
`pbik cards list` prints every style. /plan offers them by name.

**Question it answers:** how is one number doing, and what shape did it take over the period?

- **Use when:** a headline number needs its comparison and a small chart in the same tile.
- **Avoid when:** the chart is the point (use a full chart), or the card needs more than one small chart.

## Header pattern (`py-header`, every card)
Title; subtitle with the unit and the period ("USD | Jan-Dec 2026"); the big value; where a comparison applies, the
previous year's value, an up / down arrow, the absolute change and the % change in the good or bad colour (lower is
better swaps them: `cardStyle.lowerIsBetter`, or layout `lowerIsBetter`). Native cards: the title as the card's own
label, the value, and a reference label (`PY`, its value, the change text and its colour as report measures); no
container title or subtitle, which left the chart no room (Desktop collapsed it to a line, 2026-11-28), so the
subtitle goes into the alt text. Desktop draws a card chart as a short strip under the value at any card height.
A native card chart keeps the PY line only from two grid rows tall (464 px): at 224 px the reference label took the
chart's room; the build leaves it out below that and says so (use the SVG twin when the comparison must show).
SVG cards draw the whole header.

**SVG text sizes (1920 x 1080 page, v1.13.11):** title 16 px, subtitle 13, main value 34, A-vs-B values 28,
comparison and change lines 13, axis and peak labels 12; nothing under 12 (`cardstyles.TEXT_PX`). When text won't
fit, shorten the words or trim the chart, never the size. `pbik validate` warns on any card image measure (a custom
style's too) with text under 12 px.

## Card method rule
Native first stays the rule (CLAUDE.md "Native first"). For a chart inside a card:

| Case | Method | How |
| --- | --- | --- |
| A simple trend, bars or a comparison; the target Desktop supports card charts and preview visuals are allowed | native card chart (ladder step 1) | `trend: {chart: line / column / bar / map, axis}` on a new card (pbikit/preview.py) |
| Native can't draw it (a bullet, custom shapes, per-column highlight colours or labels, markers, a second series, axes, a chart beside the value), or the target Desktop is older, or preview visuals are off | SVG card (step 2) | an image card: one report measure draws header and chart (pbikit/cardstyles.py) |
| A complex chart inside a card | Deneb (step 3) | a Deneb visual over a card frame, with a native or SVG `fallback` |
| Animation or app-style interaction, only when asked | kit custom visual (step 4) | `type: "custom"` (docs/design/app-visuals.md) |

"Native can't draw it" means no report that Desktop made and saved has shown the setting yet: the kit never invents
a property name. Card charts are a preview feature (Desktop 2.160.1151.0, November 2026): pbik builds one only when
this machine's `allowPreviewVisuals` is on and the target Desktop is that release or later; otherwise it builds the
style's SVG twin in the same folder. To move an SVG style to native: style one card in Desktop (labels, colours,
markers), save, and run `pbik templates harvest` and `pbik catalog refresh` on it; then the setting has been seen.

## Styles

| Style | Method | Draws |
| --- | --- | --- |
| `column-trend` | native (SVG twin) | columns over the months |
| `line-trend` | native (SVG twin) | a line over the months |
| `ranked-bars` | native (SVG twin) | bars by a category; native keeps Desktop's order (check it ranks) |
| `shape-map` | native (SVG twin: ranked bars) | a shape map by US state |
| `py-paired-columns` | SVG | this year dark, last year grey, side by side per month, with a legend |
| `variance-columns` | SVG | the change against last year per month, good colour up, bad colour down |
| `highest-lowest-columns` | SVG | grey columns, the highest and lowest coloured and labelled |
| `labelled-columns` | SVG | every column labelled, the last highlighted |
| `line-py-markers` | SVG | this year and last year as lines with markers |
| `line-average-legend` | SVG | the monthly line and its 3-month average (dashed), with a legend |
| `area-last-value` | SVG | a shaded area, the last value marked and labelled |
| `line-high-low` | SVG | a line with the highest and lowest points marked and labelled |
| `line-axes-markers` | SVG | a line with markers, value gridlines and month labels |
| `chart-beside-value` | SVG | the value, change and % change stacked on the left, the line on the right |
| `custom` | SVG | the project's own card: `expression` is its DAX returning a `data:image/svg+xml;utf8,` URI with `%23` colours from tokens; pbik writes it as the card's report measure through the same image-card path (v1.13.10) |

## Layout

```json
{"id": "P1-V05", "type": "cardVisual", "x": 972, "y": 96, "w": 446, "h": 224,
 "container": {"altText": "Revenue this year, 940K, up 88% on last year, with each month as a column"},
 "cardStyle": {"style": "highest-lowest-columns", "measure": "[Sales]", "compare": "[Sales PY]",
               "period": "'Calendar'[Month Start]", "title": "Revenue", "subtitle": "USD | Jan-Dec 2026"}}
```

`category` (ranked bars, shape map: the bars' labels or the state column), `average` (`line-average-legend`), `top`
(ranked bars, default 8), `lowerIsBetter`, `name` (the report measure, default `img <ID>`). An SVG card needs alt
text that says the number and the change in words (A-01). `period` is a month start date column; the card reads the
months in its filter context (a page filter on the year).

## Build
- pbik build expands `cardStyle` into plain keys: a native style becomes a new card with `trend`, the header as
  container title / subtitle and a reference label, and its SVG twin as `fallback`; an SVG style becomes an image
  card (template `cardVisual.svg-kpi-card`, the UDF cards' image settings) with its report measure.
- Templates `cardVisual.trend-line / -column / -bar / -map` and `ganttChart.gantt`: clean harvests of the cards and
  the Gantt Desktop 2.160.1151.0 made in NovReference (design/reference/desktop-nov-2026).
- The SVG drawing is hand-written: DaxLib.SVG has no labelled or highlighted column card and the park-kpi cards draw
  a fixed 240 x 180 layout without a subtitle. Colours come from tokens.json as `%23` hex; text never holds a raw `%`.

## Not yet
- Desktop check of every style (v1.12.3 showcase); the native trend card's own settings beyond chart type (labels,
  colours, markers, axes, a second series) until a Desktop-made card shows them.
