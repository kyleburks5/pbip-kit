# Shapes, containers and new cards

Read by /plan, /build and /fix. Format and placement: docs/lessons/README.md. Showing an image from a measure:
.claude/rules/svg.md.

## Index
<!-- lessons:index -->
| ID | Lesson | Enforced by |
| --- | --- | --- |
| C-01 | Shapes need their fill set explicitly | – |
| C-02 | A text card on a coloured background turns every layer off | – |
| C-03 | Rounded new cards need tileShape rectangleRoundedByPixel | design/scripts/gen_theme.py writes it in the theme |
| C-04 | A reference label without detail needs its detail hidden | – |
| C-05 | Reference-label settings go on the label's own entry | pbik build merges them into the `id`'d entry (`objects.ref_labels`) |
| C-06 | Reference labels in the sentence style | – |
| C-07 | Card padding may be ignored: move content with the callout area | – |
| C-08 | Small multiples grid settings | – |
| C-09 | Colour small multiples through the header, not the accent bar | – |
| C-10 | The KPI card is its own container, or sits on a shared panel | `pbik validate` warns (pbikit/kpicards.py); design/scripts/card_space.py flags empty space |
| C-11 | Background shapes keep their layer order | `pbik validate` warns (pbikit/kpicards.py `layer_order`) |
| C-12 | An SVG image card can take a Text visual calculation | `pbik build` writes it for a `udfCard` in mode `calc` (tools/pbik/tests/test_udf.py) |
| C-13 | Size an SVG card image to its tile | `pbik validate` warns (pbikit/validate.py `check_card_images`) and says the size to draw |
| C-14 | A chart inside a card follows the card method rule, from settings Desktop has s… | `cardStyle` / `trend` in pbik build (pbikit/cardstyles.py, preview.py: the SVG twin as fallback); tests/test_v112.py CardStyleTests, PreviewTests |
<!-- /lessons:index -->

## C-01 Shapes need their fill set explicitly
- **Rule:** Set a shape's fill, outline and corners from the tokens, with fill colour, transparency and line colour on
  `selector: {id: default}` and `show` selector-less (layout.json `style`, or `pbik_helpers.shape_objects`).
- **Why:** shapes ignore the theme fill; Desktop drew the theme's first data colour.
- **Enforced by:** not enforced (layout.json `style` writes it this way)
- **Source:** Rep 7

## C-02 A text card on a coloured background turns every layer off
- **Rule:** Turn off the container background, `fillCustom`, `cardCalloutArea`, the `layout` background, `outline` and
  `shadowCustom` (`pbik_helpers.card_layers_off`).
- **Why:** any layer left on shows as a white box.
- **Enforced by:** not enforced (read at /build)
- **Source:** CLAUDE.md before v0.5 (rep not recorded)

## C-03 Rounded new cards need tileShape rectangleRoundedByPixel
- **Rule:** Set the corner radius with `rectangleRoundedCurve` and `shapeCustomRectangle.tileShape`
  `rectangleRoundedByPixel`.
- **Why:** with any other tile shape the radius doesn't render.
- **Enforced by:** design/scripts/gen_theme.py writes it in the theme
- **Source:** CLAUDE.md before v0.5 (rep not recorded)

## C-04 A reference label without detail needs its detail hidden
- **Rule:** Add a `referenceLabelDetail` entry with `show: false` to every reference label that has no detail.
- **Why:** an empty detail shows "--".
- **Enforced by:** not enforced (read at /build)
- **Source:** CLAUDE.md before v0.5 (rep not recorded)

## C-05 Reference-label settings go on the label's own entry
- **Rule:** Write reference labels with the layout.json `referenceLabels` key (one or several labels per value).
- **Why:** settings on metadata-only selectors are ignored once the label has an `id`'d entry.
- **Enforced by:** pbik build merges them into the `id`'d entry (`objects.ref_labels`)
- **Source:** CLAUDE.md before v0.5 (rep not recorded)

## C-06 Reference labels in the sentence style
- **Rule:** Use the "sentence" style, centred, below the value, with `referenceLabel.backgroundShow` for a tinted strip.
- **Why:** "Tabular" splits each row into fixed columns that clip titles and deltas in narrow tiles.
- **Enforced by:** not enforced (card templates use it)
- **Source:** Rep 7

## C-07 Card padding may be ignored: move content with the callout area
- **Rule:** Don't place card content with card or container padding; move it with the callout area
  (`layout.calloutSize`, alignment) and the reference-label insets and layout.
- **Why:** Desktop drew a new card's content from the top whatever its padding (Rep 7); whether padding ever works is
  still open (design/known-gaps.md).
- **Enforced by:** not enforced (read at /plan and /build)
- **Source:** Rep 7; batch 3 (2026-11-13)

## C-08 Small multiples grid settings
- **Rule:** Set `smallMultiplesLayout.orientation` 0 (Grid; 2 is one row, 1 vertical) and `style` "Cards" (one tile per
  cell) before `rowCount` / `columnCount` (`pbik_helpers.small_multiples_grid`).
- **Why:** row and column counts apply only to a Grid of Cards.
- **Enforced by:** not enforced (read at /build)
- **Source:** Rep 7

## C-09 Colour small multiples through the header, not the accent bar
- **Rule:** Set `smallMultiplesHeader.backgroundColor` to the measure on the `{data: [{roles: ["Rows"]}]}` selector
  (`pbik_helpers.small_multiples_header_colour`).
- **Why:** `smallMultiplesAccentBar` coloured by a measure doesn't render.
- **Enforced by:** not enforced (read at /build)
- **Source:** Rep 7

## C-10 The KPI card is its own container, or sits on a shared panel
- **Rule:** Either put background, radius, border and shadow on the KPI card's own container formatting, with no
  shape behind it (unless it matches within 1px); or place the card on a shared panel (pattern `panel`: a shape with
  `pattern: "panel"` or "panel" in its name) with no background of its own and one inset on the panel's left, right
  and top. Label, value and change line fill the card; cards in a row have equal width, height and gaps, span the
  content width (on a panel: the same inset left and right) and line up with the row below (templates
  `cardVisual.kpi-delta-card`, `shape.panel`).
- **Why:** a loose shape behind a card drifts from it on every polish, and uneven rows or empty cards read as
  unfinished; a named panel holds a group of cards on one surface by design.
- **Enforced by:** `pbik validate` warns (pbikit/kpicards.py); design/scripts/card_space.py flags empty space
- **Source:** batch 3 item 10 (2026-11-13); panel form: rail + panel study (2026-11-15)

## C-11 Background shapes keep their layer order
- **Rule:** Set `container.keepLayerOrder: true` on every shape that sits behind other visuals.
- **Why:** without it, clicking the shape in the report brings it to the front over the visuals it backs.
- **Enforced by:** `pbik validate` warns (pbikit/kpicards.py `layer_order`)
- **Source:** batch 3 item 12 (2026-11-13)

## C-12 An SVG image card can take a Text visual calculation
- **Rule:** For an SVG card from a model function, a new card can show a visual calculation that calls it, with
  `DataType` Text, the measures it uses as hidden fields, and `image.imageUrl` pointing at the calculation
  (`udfCard` mode `calc`). Confirmed in Desktop 2.159.1231.0 (U-1, 2026-11-16): it renders, and a save keeps the
  `SelectRef` image link and the hidden fields.
- **Why:** no report-level measure is needed for each card; the image comes straight from the visual.
- **Enforced by:** `pbik build` writes it for a `udfCard` in mode `calc` (tools/pbik/tests/test_udf.py)
- **Source:** UDF KPI card study, Study 2 (2026-11-15); confirmed on the UDF card gallery (2026-11-16, U-1)

## C-13 Size an SVG card image to its tile
- **Rule:** Draw an SVG card image with the tile's width:height (`_W = _H x tile width / tile height`).
- **Why:** the new card scales its image to the tile's width, not to fit inside it: 160x44 bars in a 571x48 tile
  were drawn 571x156 and cut top and bottom.
- **Enforced by:** `pbik validate` warns (pbikit/validate.py `check_card_images`) and says the size to draw
- **Source:** v1.11 Desktop review, 2026-11-17

## C-14 A chart inside a card follows the card method rule, from settings Desktop has shown
- **Rule:** Native card chart for a simple trend, bars or a comparison when the target Desktop supports it and
  preview visuals are allowed; an SVG card for what no Desktop-made file has shown yet (per-column colours or labels,
  markers, a second series, axes) or an older target; Deneb for a complex chart; a kit visual only when asked.
- **Why:** the November 2026 card charts are a preview with only chart type and map zoom seen in Desktop's files;
  an invented property would be dropped or break the card, and a work Desktop (2.155) has no card charts at all.
- **Enforced by:** `cardStyle` / `trend` in pbik build (pbikit/cardstyles.py, preview.py: the SVG twin as fallback);
  tests/test_v112.py CardStyleTests, PreviewTests
- **Source:** v1.12.3 card style library, NovReference (Desktop 2.160.1151.0, 2026-11-28)
