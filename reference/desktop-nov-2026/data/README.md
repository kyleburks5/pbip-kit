# Desktop reference test data

All data in this folder is **made up**. It describes no real company, product or person.

| File | What it is | Used for |
|---|---|---|
| Sales.csv | One row per month per category, Jan 2025 to Dec 2026 (24 months x 6 categories = 144 rows). Columns: Month (first day of the month, yyyy-mm-dd), Category, Sales, Orders, Quantity. Gentle upward trend, some seasonality and a few clear spikes and dips so the highest and lowest months stand out. | Cards, line and bar charts, tables, slicers |
| Tasks.csv | 10 project tasks across 3 phases (Plan, Build, Launch), Jan to Jun 2026, some overlapping. Columns: Task, Phase, Owner, Start, End, PercentComplete (0-1: the native Gantt reads progress as a fraction, checked in Desktop 2.160.1151.0 on 2026-11-28; 0-100 drew every bar full). A mix of finished, in-progress and not-started tasks. | The native Gantt chart |
| StateSales.csv | Made-up sales for each of the 50 US states (full state names). Columns: State, Sales (50,000 to 900,000, roughly bigger for bigger states). | The card shape-map test |

## NovReference

`../NovReference/` is the report and model Power BI Desktop 2.160.1151.0 (November 2026) made by hand on these files:
cards with line, column and bar trend charts, a shape-map card from StateSales.csv, and a native Gantt from Tasks.csv.
pbik learned its base theme, schema versions, the card trend settings and the Gantt from it (`pbik desktop observe`,
`pbik templates harvest --clean`). The definition only is kept: no cache or local settings. The model's CSV paths are
written as `<kit folder>eference\...`: to open it, put the kit folder's own path back (Desktop: Transform data, Data
source settings), then refresh. Tasks.csv now holds PercentComplete as 0-1; the copy Desktop loaded was 0-100.

`../card-references/` (screenshots of card designs, if present) is a local reference only: third-party images, git-ignored.
