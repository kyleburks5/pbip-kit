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
| Sort-by columns | supported and proven (one sort value per value) |
| Field-parameter columns | supported and proven |
| Group-by columns (relatedColumnDetails) | copied, untested |
| A column whose type the script doesn't state | unsupported |

## Relationships

| Kind | State |
|---|---|
| Many to one, single or both directions, active or not | supported and proven |
| Whole number with decimal number, whole number with text, same types | supported and proven |
| One to one | copied, untested |
| Fixed decimal with anything but fixed decimal; text with a decimal number; a date with text | unsupported (refusal R-03) |

## Features

| Kind | State |
|---|---|
| Calculation groups, field parameters | supported and proven |
| Hierarchies, the model's own DAX functions | copied, untested (compared by the mirror check) |
| Security roles (row filters) | left out on purpose |

## What Desktop refuses

The refusal catalogue (docs/design/desktop-refusals.md, 8 kinds): every one is checked before the model is written,
each with its own test.

## The one run, and its helpers

| Command | What it does |
|---|---|
| `pbik synth run` | pre-check, contract, ordered build, invariants, approval (a person's window), write, mirror check, report, bind map, open in Desktop, known-number check; one summary with stage times; stops with a stop report on the first problem |
| `pbik synth run --collect-all` | every stage, every problem in one list, stand-ins for failed tables; diagnostic only (never approved, never a usable model) |
| `pbik synth pieces` | each table built alone with only what it reads: pass or fail per table, with reasons |
| `pbik synth precheck` | counts by kind as above |
| `pbik synth stop-report` | the last stop report (no names) and its made-up fixture |
| `pbik synth shapes` | a seeded run of varied DAX table shapes, the estimate against the engine |
| `pbik synth twin` | a renamed twin of a script (generic names, neutral literals, same structure), checked for leaks |
