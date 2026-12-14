# Desktop refusals (v1.13.15)

Every kind of thing Power BI Desktop has refused to load in this kit's tests, in plain words, with the check that
finds it before the made-up model is written. The list in the kit (tools/pbik/pbikit/refusals.py) is the same; a
test keeps the two in step and gives each entry its own made-up case. The one-run build looks every problem up
here and says its ID.

| ID | What Desktop refuses | Caught by | Found in |
|---|---|---|---|
| R-01 | a DAX table formula that gives two columns the same name (CROSSJOIN, GENERATE or ADDCOLUMNS of tables that share a column name) | the ordered build stops when the engine's result has a repeated column name | v1.13.14 scale rehearsal; v1.13.15 formula shapes |
| R-02 | a table too big to open (a DAX table of millions of rows built from made-up tables) | the size invariant: no made-up table over the ceiling unless the script fixes its size | v1.13.9 (a DAX table of 45 million rows); v1.13.15 ceiling 10,000 |
| R-03 | a relationship between column types Desktop doesn't join (fixed decimal with anything but fixed decimal, text with a decimal number, a date with text) | the key-types invariant | v1.13.11 and v1.13.13 Desktop tests (whole number with text joins; 3 matches 3.0) |
| R-04 | a many-to-one relationship whose one side has a repeated or blank key | the one-side-unique invariant | v1.13.9 load check |
| R-05 | a value that doesn't fit its column's type (month names in a whole-number column) | the column-types invariant | v1.13.9 load check |
| R-06 | a column sorted by a column that isn't there, by itself, or by a column it sorts in turn (a label repeated with different sort values is accepted) | the sort-order invariant | v1.13.21 Desktop tests (five made-up tables) |
| R-07 | a circular dependency: tables that depend on each other through formulas and relationships (a sort column made from the column it sorts is the same circle, lesson D-05, but Desktop opens that model and the table never fills: the run stops on it under its own name) | the build order stops on a circle | Rep 7 (lesson D-05); v1.13.15 build order |
| R-08 | a DAX table that doesn't give a column the script declares for it | the DAX-table-columns invariant | v1.13.11 bridge and template fixtures |
| R-09 | a relationship on a DAX table column whose written source name isn't the one Desktop gives it (Table[Column] for a column the formula takes as is, [Name] for one it makes; case ignored): Desktop marks the column invalid and refuses the model | the pre-check and the ordered build (the engine's source names, Desktop's rule exactly) | v1.13.11 (a calculated lookup) and the v1.13.15 large acceptance model |

## Sort-by columns, as tested in Desktop (v1.13.21, Desktop 2.160.1233.0, made-up tables)

Until v1.13.20 the kit refused a label with more than one sort value. Desktop doesn't:

| Shape | Desktop | The kit |
|---|---|---|
| The same label several times, each with another sort number (typed in, and loaded by a query) | opens, refreshes, no error | accepts it |
| A sort column that isn't in the table | refuses the model ("refers to an object which cannot be found") | refuses (R-06) |
| A column sorted by itself | refuses ("refers to itself, which is not supported") | refuses (R-06) |
| Two columns that sort each other | refuses ("a circular dependency was detected") | refuses (R-06) |
| A sort column worked out from the label it sorts | opens, but the table never fills ("needs to be recalculated or refreshed") | stops ("sort made from its label"), with that reason |

Add an entry when Desktop refuses something new: the refusal in plain words, a check that finds it before
writing, and a made-up test case (tools/pbik/tests/test_v11315.py, RefusalCatalogueTests and SourceNameTests).
