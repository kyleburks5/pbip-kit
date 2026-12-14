# The made-up model: features matrix (v1.13.15)

What `pbik synth run` does with each kind of thing a model script can hold. Three states, the same words the
pre-check prints (`pbik synth precheck`, counts by kind, no names):

- **supported and proven**: made by the ordered build and covered by a kit test (and, where marked, opened in Desktop);
- **copied, untested**: copied as written and compared by the mirror check, but no kit test builds it;
- **left out on purpose**: never reproduced in a made-up model (said in the pre-check);
- **unsupported**: stops the contract; the stop report names the shape (no names) and writes a made-up fixture of it.

The run's hard rules are named constants in tools/pbik/pbikit/synthpipe.py (changed only by a release): no made-up
table over 10,000 rows (`CEILING`); a table whose size the script fixes is never shrunk and is listed in the approval
window with its rows; every slicer value appears at least 3 times in each fact (`FLOOR_REPEATS`); nothing is decided
by a table or column name; nothing is guessed (a stop report instead).

## Table sources

| Kind | State | How |
|---|---|---|
| Loaded by a query (M) | supported and proven | made-up rows: dimensions first (24 rows), facts after (3,000), every foreign key drawn from its one side's real keys |
| Loaded by a query with an incremental-refresh policy (v1.13.19) | supported, kit-tested | an ordinary query-loaded table: made-up rows within the ceiling in one plain partition; the policy and its range partitions are never copied (the window says "refresh policy not copied" with a count); the RangeStart / RangeEnd expressions are left out |
| Typed in (Enter data) | supported and proven | rows copied as written, converted to each column's type; size fixed by the script |
| DAX table | supported and proven | built in the engine from the made-up tables; shrunk (inputs only) when over the ceiling, unless the script fixes its size |
| Measures only | supported and proven | measures copied; no rows |
| Calculation group | supported and proven | items copied as written; size fixed by the script |
| Power BI's own date tables (auto date/time) | left out on purpose | Desktop makes them again |
| Any other source | unsupported | stops with "unsupported table source" |

## DAX table forms (built in the engine; the size estimate is a fast first guess and a safety check)

| Form | State |
|---|---|
| Named steps (VAR ... RETURN), a named-step join (GENERATE with a variable key) | supported and proven |
| ADDCOLUMNS, SELECTCOLUMNS, SUMMARIZE, SUMMARIZECOLUMNS, GENERATE, CROSSJOIN | supported and proven |
| UNION, EXCEPT, INTERSECT, NATURALINNERJOIN, NATURALLEFTOUTERJOIN | supported and proven |
| FILTER, TOPN, DISTINCT, VALUES, ROW, DATATABLE, table constructors, TREATAS | supported and proven |
| CALENDAR (fixed dates), GENERATESERIES | supported and proven (fixed by the script) |
| Functions the kit's engine knows but no test builds | copied, untested |
| A function the engine doesn't know | unsupported |

## Columns

| Kind | State |
|---|---|
| Whole number, decimal, fixed decimal, text, date, true/false | supported and proven (values from the type and the format string: a percent 0 to 1, a currency positive, a count small and positive) |
| Calculated columns | supported and proven (worked out by the engine) |
| Sort-by columns | supported and proven, with a label repeated under different sort values too (v1.13.21, as Desktop accepts it); a sort column that isn't there, the column itself, or two columns that sort each other is refused (R-06); a sort column made from its label stops (the table would never fill) |
| A made-up date table's whole-number columns (v1.13.16) | supported, kit-tested: filled from the date only on the script's evidence (the table's query computes the column with Date.Year / Date.Month / Date.QuarterOfYear / Date.Day, or a label computed from the date with a one-part format string is sorted by it); with no evidence, one grouped choice in the approval window, unticked (plain numbers) by default, recorded in the contract; never by name. Desktop check: see the v1.13.16 release row |
| Field-parameter columns | supported and proven |
| Group-by columns (relatedColumnDetails) | copied, untested |
| A column whose type the script doesn't state (v1.13.19) | supported, kit-tested: it takes the type of the column or value it comes from, worked out from the formula before the first check (a table constructor's values, SELECTCOLUMNS / ADDCOLUMNS / SUMMARIZECOLUMNS expressions, a UNION's first branch widened by the others, DATATABLE's stated types, a calculated column's arithmetic); a type that truly can't be worked out still stops, named |
| Whole-number or text columns beside a date on any table (v1.13.19) | supported, kit-tested: on any table with a date column, not only a marked date table, each such column something groups by (v1.13.21: a group-by in a measure or a DAX table, a slicer, an axis or any other place in the layout, a sort-by, a relationship key) is one row in the approval window; a count or flag column that measures only add up, count or compare is left as is and counted, never asked: leave as is (default), or a part of a date column the person picks (year, month number, quarter, day of month, year-month number yyyymm, date as number yyyymmdd; month name for text); a calculated column that combines it with a date part is shown as a hint, never picked for the person; unread columns are left as is and counted |

## Relationships

| Kind | State |
|---|---|
| Many to one, single or both directions, active or not | supported and proven |
| A many-side key the engine builds (a calculated column, or a calculated table's column) with keys the one side lacks (v1.13.16) | supported, kit-tested: a counted warning ("N keys don't match; Desktop adds a blank row"), in the approval window, the summary and the Desktop check, never a stop. Keys the kit makes must all match: a hard rule |
| Whole number with decimal number, same types | supported and proven |
| Whole number with text (v1.13.21) | supported and proven: the text side's codes are plain digits ("1", "2", no letters, no ".0", no leading zeros) equal to the number side's values, also when the number side is a summarised DAX table; Desktop itself also matches "02" and "3.0" (typed-in rows keep them), never a code with letters |
| One to one | copied, untested |
| Fixed decimal with anything but fixed decimal; text with a decimal number; a date with text | unsupported (refusal R-03) |

## Features

| Kind | State |
|---|---|
| Calculation groups, field parameters | supported and proven |
| Hierarchies, the model's own DAX functions | copied, untested (compared by the mirror check) |
| Security roles (row filters) | left out on purpose |

## What Desktop refuses

The refusal catalogue (docs/design/desktop-refusals.md, 9 kinds): every one is checked before the model is written,
each with its own test.

## The one run, and its helpers

| Command | What it does |
|---|---|
| `pbik synth run` | pre-check, contract, ordered build, invariants, approval (a person's window), write, mirror check, report, bind map, open in Desktop, known-number check; one summary with stage times; stops with a stop report on the first problem. v1.13.21: with `--layout` it builds only the report's slice (the tables its visuals use and everything those depend on) and says "N of the model's M tables"; without one it builds the whole model and says so. The report is made for the Desktop the project names (the oldest, when it names more). Any failure in a stage, an exit too, is caught, written to the run log and reported |
| `pbik synth run --collect-all` | every stage, every problem in one list, a table that failed left empty and listed (v1.13.21: never a placeholder row); diagnostic only (never approved, never a usable model) |
| `pbik synth pieces` | each table built alone with only what it reads: pass or fail per table, with reasons |
| `pbik synth precheck` | counts by kind as above |
| `pbik synth stop-report` | the last stop report (no names) and its made-up fixture |
| `pbik synth shapes` | a seeded run of varied DAX table shapes, the estimate against the engine |
| `pbik synth twin` | a renamed twin of a script (generic names, neutral literals, same structure), checked for leaks |

## The v1.13.15 sweep: formulas the kit's engine accepted that DAX rejects

Fixed, each with a test that failed first (tools/pbik/tests/test_v11315.py):
- DAX table column source names: Desktop's rule exactly (Table[Column] for a column taken as is, [Name] for a
  column the formula makes, case ignored). Refusal R-09.
- UNION, INTERSECT and EXCEPT over tables with different numbers of columns (DAX: the same number is required).
- A natural join of two model tables on a same-named column from different tables (DAX joins only columns of
  the same source table).
- A natural join of two SELECTCOLUMNS that copy plain columns of different tables under one name: found in
  Desktop on the large acceptance model ("An incompatible join column ... different data types or lineage").

Open (each needs evidence from Desktop before the kit may refuse it; until then the kit accepts it). Four remain;
a fifth (renamed columns in a natural join) was proven in Desktop and fixed:
- A wrongly named DAX table column with no relationship on it: the kit stops (its values could not match), but
  whether Desktop refuses the model or only marks the column is not checked.
- A DAX table column with no source name written: the kit matches it by its own name.
- A natural join on columns of different types: DAX rejects it; the kit doesn't track column types there.
- A declared column type the formula doesn't give (text declared as a whole number): the kit keeps the values.

## First-open time (what was measured)

A recorded result with a warning above 60 s, never a stop. What `pbik synth run` measures: the seconds from starting
Desktop on the report to the model's first answer to a one-line query (asked every 2 s, so to the nearest few
seconds). Measured on Desktop 2.160.1233.0, one machine: the small star 47 s, the wide snowflake 46 s, the large model
(111 tables, 404 relationships, 1,019 measures) 63 s in the release run; two other opens of the large model took 54 s
and 96 s, so the time varies widely from one open to the next on the same machine.

Not measured: where the time goes inside Desktop. No engine trace of an open was saved, so the kit makes no claim
about which step is slow (v1.13.16 withdrew an earlier unsaved estimate). Until a trace is saved as evidence, the
only open-time figures are the run's own clock above.

## Found in the v1.13.15 Desktop runs, still open
- (Answered in v1.13.16.) The large model's date table had a Year and a Month Number from 1 to 18 beside dates
  from 2020 to 2025: the script says nothing that ties them to the date. They are now the one grouped choice in
  the approval window (see Columns).
- The name-free copy a stop report writes is refused when the script itself uses the copy's own placeholder
  words ("made up") or a plain number such as 50: safe (nothing written), but no fixture for that stop.

## Known issues (v1.13.16)
- The kit can't close Desktop after a run: the Calculate-only recalculation the run makes after opening leaves
  Desktop with unsaved changes, so Desktop asks before closing. Close it yourself: File > Close, Don't save.
- A lookup table may be shrunk when it didn't need to be (seen in the v1.13.15 runs; the cause isn't pinned down
  yet). The invariants still hold for it, but it has fewer rows than it could.
- A DAX table that groups a fact and then joins row by row (GENERATE over SUMMARIZE with a FILTER per row) is
  built by the kit's own evaluator before it is shrunk to the ceiling: minutes on big inputs (a v1.13.14 fixture
  took 3 minutes before its map was sized as a map). Since v1.13.17 the build step runs it too.
- (Fixed in v1.13.17.) The older one-step route (`pbik synth make`) picked a date table's year, month and day
  columns by their names. It now refuses and points to `pbik synth run`; `pbik build`, go-live prep and model packs
  write through the same pipeline, so no route fills a column by its name.

## v1.13.19: what a work collect-all found
- Collect-all reaches every stage: the mirror check, the bind map, the report build (in the diagnostic folder, a
  visual the build refuses is left out and listed), Desktop open and the slicer checks. A column with no type gets a
  labelled stand-in type (text) so the later stages run; the summary says how many stages ran and why any were
  skipped. When the run opened the diagnostic Desktop window and nothing changed it, the run closes it.
- When the approval window finds a problem in the rows step, the stop report lists the same problem with the same
  count.
- The name-free twin's check compares whole names as names and numbers and texts in their own positions (function
  calls are not names), and its labels never reuse a number the script itself writes: a generic label with the
  digits of a literal, or a column named like a DAX function, is no longer a false alarm; a real leaked name, number
  or text is still caught.
