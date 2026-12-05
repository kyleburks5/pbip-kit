# Radial clock

`pattern: "radial-clock"`

**Question it answers:** when in the day does the volume come, and when does it go wrong?

- **Use when:** each row has an hour of the day (0-23), a count (departures, calls, visits, orders) and a rate or
  average that can go bad (delay, wait, abandon rate), and the story is how the bad part builds through the day.
  Clicking an hour filters the page.
- **Avoid when:** the hours are a minor detail next to dates or places (a column chart by hour reads faster), the
  page is exported to PDF or PowerPoint (custom visuals don't draw there: use the fallback), or the measure has no
  "bad" direction (one colour step tells nothing).

## Examples
- Transport: departures by scheduled hour, coloured by average departure delay; two airports face to face.
- Contact centre: calls by hour, coloured by average wait; two sites.
- Clinics: visits by appointment hour, coloured by the share seen late.

## Design
- **24 slices, one per hour, each centred on its hour label, 12a straight up.** Slice length is the count; colour is the rate in fixed steps
  (`scale.step1..6` with `scale.bins`, the lower edges), never a gradient: each step 3:1 on the background and the
  step names in the legend. A natural threshold (on time at 15 minutes) is a step edge.
- The summary line names the busiest hour and the worst one; the centre names the busiest hour (one dial) or the
  site and its total (two dials). The worst hour's text is the accent colour; the busiest hour gets a ring.
- **Motion (all off with Reduce motion, and when the system asks for reduced motion):** one dial opens with a clock
  hand sweeping the day while the slices grow behind it; two dials (`Departures2`, `Delay2`, `Label2`) open as one
  dial that splits into two; the busiest hour pulses once.
- Click an hour (or Enter on it): the page filters to that hour and a chip "7 PM selected · Clear" shows; Escape or
  Clear removes the filter. Arrows move between hours. Hours under `interaction.minShare` % of the total don't count
  as busiest or worst.
- Tooltips: the report-page tooltip (a tooltip page) gets the hour's identity, so an SVG tooltip card can name it.

## Build (visual-method ladder)
| Step | How | Draws | Pick it when |
| --- | --- | --- | --- |
| 1 native | Clustered column chart by hour (sorted by the hour number), colour by an fx measure returning the step colour | the same 24 numbers, no dial or motion | an exported page, or kit visuals not allowed |
| 3 Deneb | `arc` marks with `theta` by hour and `radius` by count, colour by step | a static dial, simple-mode cross-filter | no kit visuals (routes), no motion wanted |
| 4 kit custom visual (pick for the app-like page) | `pbik visual new <name> --from radial-clock` | dial(s), sweep and split, pulse, filter with Clear chip, keyboard, report-page tooltips | the normal pick |

The kit visual's fallback is the step 1 column chart (layout `fallback`).

## Measures and model
- An Hour table (Hour 0-23 and a label sorted by it) related to the fact table; the visual's roles: `Hour`,
  `HourLabel`, `Departures`, `Delay` (and `Departures2`, `Delay2`, `Label`, `Label2` for two dials). Any count and
  rate fit: the role names are the starter's.
- Set the colour steps from tokens in layout.json (`props: {"scale.step1": "<token>", ...}`); pbik resolves token
  names for kit visual colours.

## Checks
The starter's harness scenarios (made-up rows, `test/data/make_rows.py`): the sweep frames, a click on 7 PM filters
`[19]` and shows the chip, Clear removes the filter, the split opening with two dials, reduced motion ends at once,
no data shows "No flights for this selection"; golden screenshots on the harness's neutral theme. In Desktop (first
built 2026-12-04, Desktop 2.160): the sweep and split play, the click filters the page, Clear restores it, and the
tooltip page shows on hover.
