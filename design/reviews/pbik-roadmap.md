# pbik coverage roadmap (pbik 0.12.0, 2026-11-10)

Read-only review: nothing in the kit was changed. Batch 1 (gaps 1, 20, 24 and schema-checked props; the gap 23 answer) shipped in
pbik 0.13.0: design/reviews/pbik-roadmap-batch1.md. Sources used, and only these:

- **pbik itself**: `tools/pbik/README.md`, `pbik <command> --help`, the `pbikit/` source, and the kit's
  `design/known-gaps.md` ("pbik can't write it yet"), which records how often each gap came up in Reps 1-10.
- **Microsoft Learn**:
  - [L1] *Power BI Desktop project report folder*,
    https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-report (updated 2026-09-29)
  - [L2] *Create a Power BI report in enhanced report format*,
    https://learn.microsoft.com/en-us/power-bi/developer/embedded/projects-enhanced-report-format
  - [L3] *Edit Power BI Desktop project files outside Power BI Desktop*,
    https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-external-editing
- **Microsoft's PBIR JSON schemas**: https://github.com/microsoft/json-schemas/tree/main/fabric/item/report/definition,
  the latest version of each, read on 2026-11-10. In the tables below, `S:<kind> <version> #<Definition>` is
  `.../definition/<kind>/<version>/schema.json`, `#/definitions/<Definition>`.

Second pass (2026-11-10, gaps 20-29 below) added these, with the same rule (Microsoft Learn, Microsoft's schemas and
pbik's own code only):

- The schemas as cached by pbik: `pbik schemas fetch` on the rep8 fixture plus the latest version of each kind, into
  `tools/pbik/schemas/` (git-ignored). Probing the next patch, minor and major version of every kind found nothing newer
  than the table below; visualContainer 2.14.0 is still a 404. `definitionProperties/2.0.0` (definition.pbir) was
  cached too; it is Out (L3).
- pbik's `pbikit/` source (build.py, a11y.py, validate.py, roundtrip.py), `design/known-gaps.md` and `design/templates/`.
- **Microsoft Learn**, all read 2026-11-10:
  - [L4] *See what's new in the October 2026 Power BI update*, https://learn.microsoft.com/en-us/power-bi/fundamentals/whats-new
    (updated 2026-11-02)
  - [L5] *Limitations of Power BI Q&A*, https://learn.microsoft.com/en-us/power-bi/natural-language/q-and-a-limitations
    (updated 2026-09-10), Important note: Q&A experiences go away in February 2027; use Copilot instead.
  - [L6] *Convert Map and Filled map visuals to an Azure Maps visual*,
    https://learn.microsoft.com/en-us/azure/azure-maps/power-bi-visual-conversion (updated 2026-01-21), Important note:
    the Bing Maps visual is scheduled for deprecation, with no date set yet.
  - [L7] *Design Power BI reports for accessibility*,
    https://learn.microsoft.com/en-us/power-bi/create-reports/desktop-accessibility-creating-reports (updated 2026-09-29)
  - [L8] *Power BI Report skill*, https://learn.microsoft.com/en-us/power-bi/developer/agentic/power-bi-report-skill-overview
    (updated 2026-10-02), "Considerations": avoid creating visuals scheduled for deprecation, including Q&A, Bing Maps
    and filled maps.
  - L1 and L3 were read again (both updated 2026-09-29). New since the first pass: PBIR is GA and the default format
    (L1 "Convert existing report to PBIR"); detecting and reloading external changes, and the Desktop Bridge, are still
    preview and need the August 2026 Desktop or later (L3 "Prerequisites", "Considerations and limitations").

No other tool, its docs or its command names were used.

## Schema license

The microsoft/json-schemas repository is under the **MIT License** ("Copyright (c) Microsoft Corporation"). This
comes from the repository's `LICENSE` file, and the GitHub license API reports SPDX `MIT`. MIT allows use, copying and
modification, provided the copyright and permission notice go with any copies or substantial portions. pbik reads
the schemas only, and `pbik schemas fetch` caches them git-ignored, so the kit ships no copy and owes no notice. If a
schema file is ever committed, for example as a test fixture, add Microsoft's MIT notice beside it.

## Schemas read (latest published versions)

| Kind | Latest | pbik writes / caps at | File |
|---|---|---|---|
| report | 3.3.0 | via targetDesktop | `definition/report.json` |
| page | 2.1.0 | 2.1.0 | `pages/<page>/page.json` |
| pagesMetadata | 1.1.0 | 1.1.0 | `pages/pages.json` |
| visualContainer | 2.13.0 (Desktop writes 2.14.0: 404) | 2.13.0 | `visuals/<visual>/visual.json` |
| visualConfiguration | 2.8.0 | embedded in visualContainer | `visual` inside visual.json |
| visualContainerMobileState | 2.8.0 | **not written** | `visuals/<visual>/mobile.json` |
| filterConfiguration | 1.3.0 | embedded | `filterConfig` in report, page and visual |
| formattingObjectDefinitions | 1.5.0 | embedded | `objects` selectors |
| semanticQuery | 1.4.0 | embedded | fields, filters, conditional formatting |
| bookmark | 2.1.0 | via targetDesktop | `bookmarks/<name>.bookmark.json` |
| bookmarksMetadata | 1.0.0 | 1.0.0 | `bookmarks/bookmarks.json` |
| reportExtension | 1.0.0 | 1.0.0 | `reportExtensions.json` |
| versionMetadata | 1.0.0 | 1.0.0 | `version.json` |
| definitionStructure | 3.3.0 listed, `schema.json` 404 | n/a | none |

## Coverage map

Key: **Yes** = a layout key or command writes it. **Generic** = only through `props` (any `objects` /
`visualContainerObjects` property, a JSON selector or `{"raw": ...}`), with no model of its meaning and no checks.
**Partial** = some of the schema. **No** = pbik never writes it. **Out** = Microsoft says not to edit it externally.

### Report (`report.json`, S:report 3.3.0)

| Object / operation | pbik | Notes |
|---|---|---|
| `themeCollection.customTheme` (register and apply a theme) | Yes | `theme apply`, layout `theme` |
| `themeCollection.baseTheme` (pick the base theme) | No | left as Desktop wrote it |
| `resourcePackages` RegisteredResources: Image | Yes | `resource add`; binding it is Generic (see gap 3) |
| `resourcePackages` item type ShapeMap | No | gap 14 |
| `publicCustomVisuals` | Yes | written for Deneb and HTML Content |
| `organizationCustomVisuals`, private `CustomVisuals/` folder [L1] | No | gap 15 |
| `filterConfig` (report-level filters) | No | gap 4 |
| `objects.outspacePane` / `section` (filter pane look, collapsed pane) | No | gap 1 |
| `settings` (#ExplorationSettings: 26 settings, e.g. `hideVisualContainerHeader`, `exportDataMode`, `useEnhancedTooltips`, `defaultDrillFilterOtherVisuals`, `pagesPosition`, `locale`) | No | gap 1 |
| `slowDataSourceSettings`, `dataSourceVariables` | No | low; DirectQuery only |
| `annotations` (report, page, visual) [L1 "PBIR annotations"] | No | gap 13 |

### Pages (S:page 2.1.0, S:pagesMetadata 1.1.0)

| Object / operation | pbik | Notes |
|---|---|---|
| Create page, `name`, `displayName`, `width`, `height`, `displayOption` | Yes | stable 20-hex name |
| `visibility: HiddenInViewMode` | Yes | layout `hidden` |
| `pageOrder`, `activePageName` | Yes | layout `active` |
| `landingPageName` (pagesMetadata 1.1.0) | No | gap 12 |
| Remove page | No | `--prune` removes visuals only; gap 12 |
| `objects.background` (colour, transparency) | Yes | |
| `objects.background` image, `displayArea`, `pageSize` type, `pageInformation`, `outspace` (wallpaper) | Generic | page `props` are not a layout key; gap 12 |
| `objects.outspacePane`, `filterCard` (per page) | No | gap 1 |
| `objects.pageRefresh` (automatic page refresh) | No | gap 12 |
| `objects.personalizeVisual` | No | low |
| `filterConfig` (page filters: Categorical, TopN) | Partial | gap 4 |
| `visualInteractions` (NoFilter, DataFilter, HighlightFilter) | Yes | `Default` isn't offered (the absent entry means it) |
| `type: Tooltip` + `pageBinding` (#BindingType Tooltip) | No | gap 6 |
| `type: Drillthrough` + `pageBinding` (`parameters`, `acceptsFilterContext`, `referenceScope`) | No | gap 7 |
| `autoPageGenerationConfig`, `howCreated` | No | Desktop-made only |

### Visuals (S:visualContainer 2.13.0, S:visualConfiguration 2.8.0)

| Object / operation | pbik | Notes |
|---|---|---|
| Create, update or remove visual by ID; `position` x, y, z, width, height, `tabOrder` | Yes | `--prune` removes |
| `position.angle` (rotation) | No | low |
| `isHidden` | Yes | |
| Visual groups (`visualGroup`, `parentGroupName`, `groupMode` ScaleMode / ScrollMode) | Yes | `type: group`, `mode` |
| `visualType` (native types, from templates) | Yes | any type with a harvested template |
| `query.queryState` role bindings, field parameters | Yes | |
| `query.sortDefinition` | Yes | |
| `query.isDrillDisabled`, `expansionStates`, hierarchy fields (#QueryHierarchyLevelExpression) | No | gap 8 |
| `query.options` (binned line sample, overlapping points) | No | low |
| `syncGroup` | Yes | layout `sync` |
| `drillFilterOtherVisuals` | Partial | always written true, no key |
| `objects` (all visual formatting) | Generic, plus keys | keys for text, shapes, cards, navigators, reference lines, column widths, slicer mode and selection |
| Per-member `objects` selectors (`data` / `scopeId`, #DataRepetitionSelector) | Generic | one member at a time; gap 2 |
| `visualContainerObjects`: title, subTitle, background, border, dropShadow, padding, spacing, general (alt text), visualHeader | Yes | layout `container` |
| `visualContainerObjects`: divider, lockAspect, stylePreset, visualHeaderTooltip | Generic | `container:` props |
| `visualContainerObjects.visualLink`: PageNavigation, Bookmark, Back, WebUrl, ClearAllSlicers | Yes | layout `action` |
| `visualLink` drillthrough (`drillthroughSection`), Q&A, `dataFunction` | No | gaps 7 and 16 |
| `visualContainerObjects.visualTooltip` (`type`, `section`: report-page tooltip) | No | gap 6 |
| `mobile.json` (S:visualContainerMobileState: mobile position and formatting) | No | gap 11 |
| `annotations`, `howCreated` | No | gap 13 |
| Custom visuals: Deneb, HTML Content | Yes | other AppSource or organization visuals: gap 15 |

### Fields and expressions (S:semanticQuery 1.4.0, #QueryExpressionContainer)

| Expression | pbik | Notes |
|---|---|---|
| Column, Measure, SourceRef (model and `extension` schema) | Yes | |
| Aggregation: Sum, Average, DistinctCount, Min, Max, CountNonNull (Function 0-5), First / Last | Yes | only Sum and Min seen in a Desktop save (known-gaps) |
| Aggregation: Median, StandardDeviation, Variance (6-8); Percentile | No | gap 9 |
| Hierarchy, HierarchyLevel, PropertyVariationSource (date hierarchies) | No | gap 8 |
| NativeVisualCalculation (visual calculations) | No | gap 10 |
| SparklineData (table and matrix sparklines) | No | gap 10 |
| GroupRef, Discretize (groups and bins) | No | low |
| Literal, ThemeDataColor, FillRule, Conditional / Case, ResourcePackageItem | Yes | cf types, colour values; ResourcePackageItem through `raw` |
| Comparison (measure filter), In (categorical), TopN subquery | Yes | |
| Between, Contains, StartsWith, Not / Or, DateSpan / DateAdd / Now (relative date), Exists | No | gap 4 |
| ScopedEval, FilteredEval, Arithmetic, Floor, AnyValue, DefaultValue, Percentile, NativeColumn / NativeMeasure | No | low; Desktop internals |

### Filters (S:filterConfiguration 1.3.0, #FilterContainer)

| Object / operation | pbik | Notes |
|---|---|---|
| Visual and page filters, `type` Categorical, TopN, Advanced (one measure comparison) | Yes | Advanced is visual-only, not Desktop-tested (README) |
| `isHiddenInViewMode`, `isLockedInViewMode` | Yes | `hidden`, `locked` |
| `type` Range, RelativeDate, RelativeTime, Include, Exclude, Tuple, Passthrough, VisualTopN; Advanced with text conditions | No | gap 4 |
| Report-level filters | No | gap 4 |
| `displayName`, `ordinal` + `filterSortOrder` (filter order in the pane), filter `objects.general` | No | gap 4 |

### Bookmarks (S:bookmark 2.1.0, S:bookmarksMetadata 1.0.0)

| Object / operation | pbik | Notes |
|---|---|---|
| Display bookmarks (`display.mode` hidden per visual or group), `options` (`targetVisualNames`, `applyOnlyToTargetVisuals`, `suppressActiveSection`, `suppressData`, `suppressDisplay`) | Yes | |
| Reset-selection data bookmarks | Yes | `data: true, display: false` |
| Bookmark groups, order | Yes | `bookmarkGroups` |
| Data bookmarks that save a state: `explorationState.filters`, per-section filters, `SingleVisualConfigState` (objects, `activeProjections`, `orderBy`, `expansionStates`), `highlight` | No | gap 5 |
| Bookmarks on another page (`changesPage: true`) | Yes | |

### Report extensions (S:reportExtension 1.0.0)

| Object / operation | pbik | Notes |
|---|---|---|
| Extension measures: add, list, remove; `dataType`, `dataCategory`, `formatString`, `description` | Yes | `measure ext` |
| `hidden`, `displayFolder`, `annotations`, `references`, `measureTemplate` | No | low; gap 13 for annotations |

### Files and operations from Microsoft Learn

| Operation | pbik | Source |
|---|---|---|
| Validate each file against its `$schema` | Yes | `validate` (local cache) [L1 "PBIR Json Schemas"] |
| Respect the naming convention (word characters or hyphens) | Yes | `<ID>_<name>` folders [L1 "PBIR naming convention"] |
| Apply external changes in an open Desktop | Yes | `desktop reload` through the Desktop Bridge [L3] |
| Batch edits across visuals by script | Yes | `build` from layout.json [L1 "PBIR format"] |
| Copy pages, visuals or bookmarks between reports | Partial | `templates harvest` copies formatting only, with no page or bookmark copy; gap 17 |
| `definition.pbir` (`byPath` / `byConnection`), `mobileState.json`, `semanticModelDiagramLayout.json`, legacy `report.json` | Out | Microsoft doesn't support editing these externally during the preview [L3 "Considerations and limitations"]; [L1 "Report files"] |
| `.pbi/localSettings.json` | Out | per user, git-ignored [L1] |
| Service limits: 1,000 pages, 1,000 visuals per page, 1,000 resource files, 300 MB | No check | gap 18 [L1 "PBIR considerations and limitations"] |
| Filter and slicer values saved in the files | No check | [L1 "PBIR folder and files", Important]; gap 19 |

## Gaps ranked by how often a typical build needs them

Frequency comes from the kit's own record (design/known-gaps.md, Reps 1-10) where it has one. Otherwise it's an
estimate from what the BRD template asks for, marked *est.*

| # | Gap | Need | Evidence | Microsoft source |
|---|---|---|---|---|
| 1 | **Report settings and filter pane look**: `report.json` `objects.outspacePane` (e.g. collapsed pane), page `outspacePane` / `filterCard` formatting, `settings` (#ExplorationSettings: hide visual headers, export data mode, enhanced tooltips) | Every build | All 7 reps set `outspacePane.expanded: false` by hand in Desktop | S:report 3.3.0 #ReportFormattingObjects, #OutspacePane, #ExplorationSettings; S:page 2.1.0 #OutspacePane, #FilterCard |
| 2 | **Per-member formatting** (`scopeId` data selectors: series and slice colours, markers, small-multiple headers) | Most builds with a categorical chart | Rep 5: 5, Rep 7: 31 entries | S:formattingObjectDefinitions 1.5.0 #Selector, #DataRepetitionSelector; S:semanticQuery 1.4.0 #QueryExpressionContainer (`Literal`, `Comparison` in scope) |
| 3 | **Images as a layout key** (`image` visual `ResourcePackageItem`, page background or wallpaper image) | Most builds (logo, icons) | Rep 6: 5 images, Rep 7: 6 images + 1 card | S:report 3.3.0 #ResourcePackageItem, #ResourcePackageItemType (Image); S:semanticQuery 1.4.0 #QueryResourcePackageItem; S:page 2.1.0 #Background; [L1 "RegisteredResources\"] |
| 4 | **Filters beyond Categorical and TopN**: relative date and time, Range (between), Advanced text conditions (contains, starts with, blank), Include / Exclude, Tuple, Passthrough; report-level filters; filter `displayName`, order (`ordinal`, `filterSortOrder`) | Most builds (*est.*: a "last 12 months" or year-range filter is common in a BRD) | known-gaps row "Advanced filters ... and report-level filters" | S:filterConfiguration 1.3.0 #FilterContainer (`type`, `ordinal`), `filterSortOrder`; S:report 3.3.0 `filterConfig`; S:semanticQuery 1.4.0 #QueryBetweenExpression, #QueryContainsExpression, #QueryStartsWithExpression, #QueryDateSpanExpression, #QueryDateAddExpression, #QueryNowExpression, #QueryNotExpression |
| 5 | **Data bookmarks that save a state** (slicer selections, filters, sort, projections) | Many builds that use bookmark toggles | Rep 7: 3 bookmarks, each saving 2 slicer states | S:bookmark 2.1.0 #ExplorationState, #FiltersState, #SectionState, #VisualContainerState, #SingleVisualConfigState, #HighlightState |
| 6 | **Report-page tooltips**: page `type: Tooltip` + `pageBinding`, visual `visualTooltip` `type` / `section` | Common in polished builds (*est.*) | None in Reps 1-7 | S:page 2.1.0 `type`, #PageBinding, #BindingType (Tooltip); S:visualConfiguration 2.8.0 #VisualTooltip; [L1 "Common PBIR errors" (pageBinding.name must be unique)] |
| 7 | **Drill-through pages**: page `type: Drillthrough`, `pageBinding.parameters`, `acceptsFilterContext`; button `visualLink` `drillthroughSection` | Common in multi-page builds (*est.*) | None in Reps 1-7 | S:page 2.1.0 #PageBinding, #BindingParameter; S:visualConfiguration 2.8.0 #VisualLink (`drillthroughSection`); [L1 "Common PBIR errors"] |
| 8 | **Hierarchies and drill**: hierarchy fields, `expansionStates` (matrix rows expanded), `isDrillDisabled` | Builds with a matrix or date drill (*est.*) | None recorded | S:semanticQuery 1.4.0 #QueryHierarchyExpression, #QueryHierarchyLevelExpression, #QueryPropertyVariationSourceExpression; S:visualConfiguration 2.8.0 #ExpansionState, #Query (`isDrillDisabled`) |
| 9 | **Aggregations**: Median, StandardDeviation, Variance, Percentile; Desktop check of Avg, Max, CountNonNull, DistinctCount | Occasional | known-gaps: only Sum and Min seen saved | S:semanticQuery 1.4.0 #QueryAggregateFunction (0-8), #QueryPercentileExpression |
| 10 | **Visual calculations and sparklines** | Occasional; growing (*est.*) | None recorded | S:semanticQuery 1.4.0 #QueryNativeVisualCalc, #QuerySparklineDataExpression |
| 11 | **Mobile layout** (`mobile.json` position and formatting per visual) | Rare in the kit; needed when a BRD asks for phone use | None in Reps 1-7 | S:visualContainerMobileState 2.8.0; [L1 "PBIR folder and files" (mobile.json)] |
| 12 | **Page settings and lifecycle**: `landingPageName`, page `props` (background image, `displayArea`, `pageSize` type, `pageInformation`), automatic `pageRefresh`, removing a page | Occasional | None recorded; page `props` would also close the background-image half of gap 3 | S:pagesMetadata 1.1.0 `landingPageName`; S:page 2.1.0 #PageFormattingObjects, #PageSize, #DisplayArea, #PageRefresh, #PageInformation |
| 13 | **Annotations** on report, page, visual (and extension measures): pbik could stamp the visual ID and layout hash, which Desktop ignores but keeps | Every build, but optional (tooling, not looks) | Not used yet | [L1 "PBIR annotations"]; S:report 3.3.0, S:page 2.1.0, S:visualContainer 2.13.0 #Annotation; S:reportExtension 1.0.0 #MeasureExtensionAnnotation |
| 14 | **Shape maps** with an uploaded map (`ShapeMap` resource item) | Rare | Rep 2: 3 | S:report 3.3.0 #ResourcePackageItemType (ShapeMap) |
| 15 | **Other custom visuals**: organization store (`organizationCustomVisuals`), private `.pbiviz` (`CustomVisuals/`, `CustomVisualJavascript` items), AppSource beyond Deneb and HTML Content | Rare; ladder step 4 needs approval (CLAUDE.md) | known-gaps "Custom visuals" | S:report 3.3.0 `organizationCustomVisuals`, #OrganizationCustomVisual, #ResourcePackageType; [L1 "CustomVisuals\"] |
| 16 | **Other visual links**: `dataFunction`; visual `position.angle`; `query.options`. (Q&A is no longer a build target: Q&A is retiring in February 2027 [L5], so gap 20 makes it a validate warning instead.) | Rare | None recorded | S:visualConfiguration 2.8.0 #VisualLink, #VisualQueryOptions; S:visualContainer 2.13.0 #VisualContainerPosition (`angle`) |
| 17 | **Copy a page, visual or bookmark between reports** (rename IDs, fix `pageBinding.name`, keep the bookmark's visuals) | Occasional (reuse across reps) | `templates harvest` covers formatting only | [L1 "PBIR format" (scenarios), "Common PBIR errors" (copied bookmark loses config; unique pageBinding.name)]; [L2] |
| 18 | **Service size limits** as validate checks (1,000 pages, 1,000 visuals per page, 1,000 resource files, 300 MB of resources, 300 MB of report files) | Never hit at kit scale; a cheap guard | None | [L1 "PBIR considerations and limitations"] |
| 19 | **Data values in report files**: list the filter, slicer and selector literals pbik wrote, so a privacy review (docs/it-security.md) can see model values that went to disk | Every build, as a check | Not checked | [L1 "PBIR folder and files", Important note] |

### Gaps added in the second pass (2026-11-10), ranked the same way

The first pass missed these. Most are retirements and accessibility rules on Microsoft Learn, plus schema objects
found by diffing every cached schema definition against the coverage map. Some ranks are estimates, marked *est.*

| # | Gap | Need | Evidence (pbik) | Microsoft source |
|---|---|---|---|---|
| 20 | **Retiring and deprecated visuals and options as validate warnings**: the Q&A visual and Q&A button links (`visualLink.qna`); Map and Filled map (Bing Maps), for which Desktop offers a conversion to Azure Maps; the deprecated page `displayOption` values `DeprecatedDynamic` and `ActualSizeTopLeft`. pbik passes any `displayOption` through unchecked, and validate has no deprecated-visual rule. | Every build, as a check (cheap) | `build.py:991` copies `spec.get("displayOption")` as given; no `qna`, `map` or `filledMap` rule in `validate.py` | [L5] Important (Q&A goes away in February 2027); [L6] Important (Bing Maps scheduled for deprecation); [L8] "Considerations", Legacy visuals; S:page 2.1.0 #PageDisplayOption (both values marked Deprecated); S:visualConfiguration 2.8.0 #VisualLink (`qna`) |
| 21 | **Decorative visuals stay in the tab order**: pbik writes `position.tabOrder` (visual number x 100) on every visual, shapes and decorative images included. Learn says to hide decorative shapes and images from the tab order. The PBIR form of "hidden from tab order" isn't in the schema description, so copy it from a Desktop save first. Add a layout key (e.g. `decorative: true`) that writes that form, and make `pbik validate` warn on a shape or image that has neither alt text nor that flag. | Every build with shapes or image icons (Reps 6-7: glass panels, bands, icons) | `build.py:1308` writes `tabOrder` on every visual; `a11y.py:16,244` only skips `shape` and `basicShape` when it checks order; templates `shape.glass-panel`, `shape.shape-band`, `image.image` | [L7] "Tab order", checklist "Shapes", "Images", "Across visuals on the page"; S:visualContainer 2.13.0 #VisualContainerPosition (`tabOrder`) |
| 22 | **Accessibility checks Learn lists that validate lacks**: alt text over the 250-character limit; text boxes whose text isn't also in alt text; data visuals with no deliberate sort order (the accessible Show Data table follows the visual's sort). | Every build, as a check | `a11y.py:210-213` checks only that alt text exists; no length, text-box or `sortDefinition` rule | [L7] "Alt text" (250-character limit), checklist "Textbox", "Sort order"; S:visualConfiguration 2.8.0 #VisualContainerGeneralFormattingObjects (`altText`), #SortDefinition |
| 23 | **Prerequisites for reloading external changes, as checks**: `pbik desktop reload` and "Apply external changes" are preview, and they need the August 2026 Desktop or later with the **Detect and reload external PBIP changes** preview option turned on. Every project file path must stay under the Windows 260-character limit, and pbik's `<ID>_<name>` folder names make paths longer. Neither is checked: `pbik project check` compares Desktop with the rep's schema target, not with the reload minimum. Reloading also resets filters, so a screenshot taken after a reload shows the default state. | Every build that reloads (*est.*) | No path-length check in `validate.py`; `desktop.py:40` reports only "not open, or its Desktop Bridge preview is off" (exit 3), with no Desktop version or path check | [L3] "Prerequisites" (August 2026 release, the preview option, the 260-character path limit), "Considerations and limitations" (preview; reloading resets filters) |
| 24 | **Roundtrip blind spots**: `pbik roundtrip` compares `definition/**/*.json` only and skips `StaticResources`, so it can't see Desktop rewriting the registered theme or images. Visual automatic filters reach `visual.json` only after the filter pane has been expanded once, so a roundtrip shows `filterConfig` additions that depend on the pane state, not on pbik. With the pane collapsed by default (gap 1), they may never be saved. Roundtrip should label these as pane-dependent rather than propose writing them. | Every roundtrip after a Desktop save | `roundtrip.py:24` `SKIP_DIRS = ("StaticResources",)`; `side_from_git` and `side_from_folder` read `definition/` only | [L1] "PBIR considerations and limitations" (automatic filters persisted only after the filter pane was expanded), "RegisteredResources\" |
| 25 | **Registering new resources is outside what Microsoft documents**: Learn supports edits to RegisteredResources files only for resources Desktop has already registered in report.json. `pbik resource add` (and a new theme file through `theme apply`) registers new ones itself. The PNG route works in Desktop (.claude/rules/svg.md), but it isn't documented, so record it as a support risk, recheck it at every `/update`, and add it as a smoke item. | Most builds (logo, icons, theme) | `resource add` writes the report.json `resourcePackages` entry and the file | [L1] "RegisteredResources\" ("Edits to RegisteredResources files are only supported for already loaded resources ...") |
| 26 | **Newer native visual types and options with no template**: list slicer (dropdown mode in preview), input slicer, Azure Maps (the replacement in gap 20), Gantt (preview); and new formatting on existing charts, such as the plot area background (GA in October 2026), which the settings catalog lacks until a refresh. pbik builds only types with a harvested template; `design/templates/` has `slicer` and `advancedSlicerVisual` but no list slicer, input slicer or map. | Occasional; growing (*est.*) | `design/templates/` listing; `catalog.py` warns only from settings already harvested | [L4] "Reporting" (Gantt, list slicer dropdown, plot area background); [L6] (Azure Maps GA) |
| 27 | **Visual group formatting**: a group's `objects` (background, `general.altText`, lockAspect) aren't written. pbik writes `displayName` and `groupMode` only, so a group that should be announced as one item can't get alt text. | Occasional (Reps 5-7 used groups) | `build.py:1094-1095` | S:visualContainer 2.13.0 #VisualGroupConfig, #VisualGroupFormattingObjects, #VisualGroupGeneralFormattingObjects |
| 28 | **Bookmark display modes beyond hidden**: `spotlight`, `maximize` (focus mode) with `maximizedOptions.dataTable` `accessible` (opens the screen-reader table), and `elevation`. pbik writes only `hidden`. | Rare (*est.*); spotlight is a common storytelling bookmark | `bookmarks.py:104` writes `{"mode": "hidden"}` only | S:bookmark 2.1.0 #VisualContainerDisplayMode, #VisualContainerDisplayState; [L7] "Focus mode", "Show data table" |
| 29 | **Cross-report drillthrough**: report `settings.useCrossReportDrillthrough` and page `pageBinding.referenceScope` `CrossReport`. This extends gap 7 to targets in other reports. | Rare | None recorded | S:report 3.3.0 #ExplorationSettings (`useCrossReportDrillthrough`); S:page 2.1.0 #PageBinding (`referenceScope`) |
| 30 | **Saved default selection on the new slicers** (button slicer `advancedSlicerVisual`, `listSlicer`): layout `selection` writes `objects.general.filter` in the old slicer's form, as Desktop saves a clicked value. Needed by the rail + panel pickers, which must never open empty. | Occasional (rail + panel pages) | `build.py` `apply_selection`; rail + panel study (2026-11-15), Desktop check 5 | S:visualContainer #VisualObjects (general.filter) |

### Suggested order (revised 2026-11-10)

1. **Gaps 20, 21, 22 and 1**: retirements and accessibility first. Gaps 20 and 22 are validate rules with no
   build change. Gap 21 needs one Desktop save to read the "hidden from tab order" form and touches every build. Then
   gap 1: report and page-level `props` (filter pane, settings) as layout keys.
2. **Gaps 13, 23 and 24**: annotations for IDs, and the reload and roundtrip checks. All three are tooling only, no
   report output change.
3. **Gaps 3, 12 and 25**: an `image` layout key and page `props` (Desktop-saved examples are already in Reps 6-7),
   with the resource-registration risk recorded and smoke-tested alongside them.
4. **Gaps 4 and 2**: filter types (relative date first) and per-member formatting. Both need a Desktop save to copy
   the exact form, then a catalog refresh and roundtrip.
5. **Gaps 5-8 and 27**: data bookmarks, tooltip pages, drill-through pages, hierarchies, group formatting. Each needs a
   Desktop smoke page first (CLAUDE.md `/smoke`).
6. **Gaps 18, 19 and 26**: the cheap validate checks, and templates for the new slicers and Azure Maps. Harvest
   Azure Maps before the first BRD that asks for a map, because gap 20 rules out Map and Filled map.
7. **Gaps 9-11, 14-17, 28 and 29**: when a BRD asks for them.

## Not covered by this review

- The Power BI theme JSON schema: pbik registers a theme file but doesn't write its contents (gen_theme.py does).
  That schema isn't one of the PBIR report schemas, so it was left out.
- The `definitionStructure` 3.3.0 schema: the folder is listed, but its `schema.json` returned 404.
- visualContainer 2.14.0: Desktop writes it but Microsoft hasn't published it (404). Anything new in it isn't listed
  here.

## Batch 2 status (bulk run 2026-11-10, design/reviews/pbik-roadmap-batch2.md)

Gaps 1 and 20 shipped in batch 1; every other gap is listed below, in the order the run took them. The smoke report
`..\pbik-smoke-bulk` and its Desktop checklist (batch 2 notes, last section) cover every UNVERIFIED and blocked item.

| # | Status | Note |
|---|---|---|
| 21 | Partial: check done; writing "hidden from tab order" blocked | `decorative: true` layout key and validate warning; the PBIR form needs one Desktop save (checklist) |
| 22 | Done (check only) | alt text over 250 characters, text box text not in its alt text, data visuals without a sort |
| 13 | Done, UNVERIFIED in Desktop | `annotate`, `annotations` on report, pages, visuals; validate checks unique names and pbik.id; adds `pbikit/unverified.py` and `schemaprops.tree_issues` for every later unverified gap |
| 23 | Done (check only) | 260-character path warning (validate, build), August 2026 Desktop minimum (`project check`, `desktop` exit 3), filter-reset note after reload |
| 24 | Done (check only) | the second half: roundtrip compares StaticResources/RegisteredResources (theme by key, images by hash); batch 1 did the pane half |
| 3 | Partial: image visuals done (Desktop-saved form); page background and wallpaper images blocked | layout `image`; the page image form needs one Desktop save (checklist) |
| 12 | Done, UNVERIFIED in Desktop | page `landing` (landingPageName), page `props` (schema-checked), `--prune` removes pages pbik made |
| 25 | Done (docs and notes) | support risk recorded (theme.py note, known-gaps, UPDATE-ROUTINE), /smoke step 5 rechecks registered resources |
| 4 | Done, UNVERIFIED in Desktop | Range, Advanced text conditions, RelativeDate, report-level filters, displayName / ordinal / filterOrder; Include, Exclude, Tuple, Passthrough, VisualTopN and RelativeTime left out (made by Desktop from data-point actions or DirectQuery) |
| 2 | Done (dataPoint.fill in Desktop's saved form); other objects UNVERIFIED in Desktop | layout `members` |
| 5 | Done (selection and sort), UNVERIFIED in Desktop | bookmark `select`, `sort`; filter states (explorationState / section `filters`), projections and highlights left out |
| 6 | Done, UNVERIFIED in Desktop | page `tooltip`, visual `tooltipPage` (visualTooltip `section`; `type` not written, value unknown); validate: unique pageBinding.name, tooltip section names a Tooltip page |
| 7 | Done, UNVERIFIED in Desktop | page `drillthrough` (type, pageBinding parameters, Drillthrough filters), action Drillthrough; validate checks the target is a Drillthrough page |
| 8 | Done, UNVERIFIED in Desktop | hierarchy-level bindings (TMDL-checked), matrix `expand: all`; automatic date hierarchies and `isDrillDisabled` (custom visuals only, per the schema) left out |
| 27 | Done, UNVERIFIED in Desktop | group `background`, `altText`, `lockAspect`; Desktop's group formatting now kept on rebuild |
| 18 | Done (check only) | validate errors past the service limits (pages, visuals per page, resource files, 300 MB resources, 300 MB report files) |
| 19 | Done (check only) | new read-only command `pbik values` lists filter, slicer, selector and bookmark literals by file and field |
| 26 | Partial: warning done; templates blocked | build warns on a visual type with no template; the list slicer, input slicer, Azure Maps and Gantt templates need a Patterns page save in Desktop and a harvest |
| 9 | Done, UNVERIFIED in Desktop | `Median`, `StDev`, `Variance` (Function 6-8) and `Percentile(T[C], k)`; Desktop check of Avg, Max, CountNonNull, DistinctCount added to the checklist |
| 10 | Done, UNVERIFIED in Desktop | binding items `calc` (visual calculations) and `sparkline` (tables, matrices); sparkline formatting objects left to `props` |
| 11 | Done (position), UNVERIFIED in Desktop | visual `mobile` writes mobile.json; mobile-only formatting left out; page-level mobileState.json stays Out (Learn) |
| 14 | Partial: registration done, UNVERIFIED in Desktop; binding to the visual blocked | `pbik resource add --type ShapeMap`; validate checks registered files exist; the shape map visual's map binding needs one Desktop save |
| 16 | Partial: `angle`, `queryOptions` done, UNVERIFIED in Desktop; `dataFunction` blocked | the dataFunction link runs a Fabric user data function (Fabric-only, outside the kit) and its value form isn't in the schema |
| 17 | Done (pages and their bookmarks); copying one visual left out | `pbik copy page`; check in Desktop that a copied page opens |
| 28 | Done, UNVERIFIED in Desktop | bookmark `spotlight`, `elevate`, `focus` (maximize, with `maximizedOptions.dataTable`) |
| 29 | Done, UNVERIFIED in Desktop | drillthrough `crossReport` (referenceScope CrossReport) with a build warning when `useCrossReportDrillthrough` isn't on |
| 15 | Needs your decision (skipped) | private `.pbiviz` and organization-store visuals are ladder step 4 (CLAUDE.md: ask first) and an IT-security question (docs/it-security.md: uncertified until checked); whether pbik should register them at all is yours to decide |
| 21 | Done after the Desktop check | `decorative` writes `tabOrder: -9999000`, Desktop's hidden tab stop (2026-11-11) |
| 3 | Done after the Desktop check | page `background.image` in the form Desktop saved (2026-11-11); wallpaper (`outspace`) still not written |
| 14 | Done after the Desktop check | layout `shapeMap` writes the uploaded-map binding Desktop saved (2026-11-11) |
| 6 | Done, confirmed in Desktop | the tooltip page shows on hover with visualTooltip `section` only; pbik adds `parameters: []` as Desktop saves it (2026-11-11) |
| 7 | Done, confirmed in Desktop | right-click and button drill-through work (2026-11-11); Default acceptsFilterContext no longer written; validate warns on a drill-through page with no Back button |
| 29 | Done, confirmed in Desktop | the page's Cross-report toggle is On and the report setting ticked (2026-11-11); cross-workspace drilling itself needs the Service |
| 8 | Partial after the Desktop check | hierarchy-level fields confirmed (2026-11-11), with `active` flags as Desktop saves them; `expand` is a build error: Desktop kept the state but drew the matrix collapsed |
| 9 | Fixed after the Desktop check, UNVERIFIED again | Desktop refused duplicate native reference names; later duplicates now take Desktop's field-well labels ("Median of Amount") |
| 10 | Fixed after the Desktop check, UNVERIFIED again | the sparkline shared the measure's native reference name; it is now "<measure> by <column>" (Desktop's well label) |
| 4 | Partial after the Desktop check | Advanced text, RelativeDate, report filters, displayName / ordinal / order confirmed (2026-11-11); Range rewritten as Advanced >= And <=, UNVERIFIED again |
| 11 | Done, confirmed in Desktop | the card sits on the phone canvas (2026-11-11); mobile.json gets `tabOrder: 0` as Desktop saves it (Desktop also moves it to 2.9.0, unpublished) |
| 12 | Done, confirmed in Desktop | landing page and displayArea Middle work and were kept (2026-11-11) |
| 13 | Done, confirmed in Desktop | Desktop kept every annotation on save (2026-11-11) |
| 5 | Done, confirmed in Desktop | the bookmark ticks the slicer and sorts the chart (2026-11-11) |
| 16 | Partial after the Desktop check | `queryOptions` confirmed (2026-11-11); `angle` is a build error: Desktop kept position.angle but didn't draw or select the visual |
| 26 | Partial after the Desktop check | `listSlicer` confirmed as the list slicer's type id; its first field gets `active: true` as Desktop saves it; templates still need a Patterns page save |
| 28 | Partial after the Desktop check | spotlight and focus (accessible table) confirmed (2026-11-11); `elevate` is a layout error: Desktop dropped elevation on save |
| 27 | Kept by Desktop, background not drawn: still UNVERIFIED | Desktop kept background, altText and lockAspect on save (2026-11-11) but drew no group background in edit view; check Reading view next pass |
| 4 | Done, confirmed in Desktop (second pass) | the range now shows as Advanced "is greater than or equal to 2025 ..." (2026-11-11); every filter form of gap 4 confirmed |
| 9 | Done, confirmed in Desktop (second pass) | Average, Max, Count, Count of Category, Median, Standard deviation, Variance and Percentile.Inc render with unique native reference names (2026-11-11) |
| 10 | Done, confirmed in Desktop (second pass) | the running total and the sparkline column render (2026-11-11) |
| 30 | Written, UNVERIFIED in Desktop | rail + panel study M-3 (2026-11-15): `selection` on a new slicer writes general.filter with typed values; save a picker in Desktop and run `pbik roundtrip` |
| 31 | Partial after the Desktop check | UDF toolbelt (Study 2 import, 2026-11-15): `pbik udf` (list, show, check, render, install, inline, desktop), the bind-check rule for UDF calls, `udfCard` in layout.json. UDF card gallery (2026-11-16, Desktop 2.159.1231.0, made-up Orders model): U-1 to U-4 confirmed, U-5 confirmed for the card form, U-6 open; fixes in row 32 |
| 32 | Done, confirmed in Desktop | UDF card gallery fixes (pbik 0.21.0, 2026-11-16): card image settings as Desktop saved a working SVG card (image Left, area 100, fit, one tile, no padding; the template's size 450 / Bottom / 3 tiles zoomed and cropped every card); `lowerIsBetter` swaps a UDF card's good and bad colours (polish detects returns and costs on a card's current value); `'Date'` mapped to the model's own date table in install, inline and render; validate leaves the library's raw `%` alone; library K-08 to K-11 (Card2 no empty tile and five kit glyphs, "No data" card, Card1's sign, triangles with `_ArrowShape`); index `minSize` per chart style with a validate warning (Dumbbell3 480 x 360) |
| 33 | Done | `pbik desktop open` reports a failure ("The task was cancelled", application.state.get) while Desktop is still starting, though the report opens; seen three times on 2026-11-16. It should keep waiting |
| 34 | Done, confirmed in Desktop | App-like visuals (v1.11, pbik 0.23.0, 2026-11-17): the kit tools folder (`pbik tools`), kit custom visuals (`pbik visual new / build / test / add / refresh / handoff`) from the app-visual template, the offline harness (round trip, empty first update, smoothness, overlap and text-size checks), Deneb interactivity, the pattern library (docs/patterns/app-visuals), the proof pages (morph, drill, map, org chart, 3D). Clicks filter the page (sent after the move lands); kit visuals never filter slicers (NoFilter written by build); route switches (`routes`) and exported pages; button-slicer template from a Desktop-made slicer; token names resolved or rejected. Confirmed in Desktop by the maintainer: cross-filtering, smoothness, pills on Deals, People and Sites |
| 35 | Open | App visuals, measured in Desktop: a click still has one frame of 110-135 ms (Power BI's own page redraw shares the thread); every move is under 5% frozen frames. Try lighter first frames (emphasis-only redraw on a click) and measure with the frame meter |
| 36 | Open | App visuals: export to PDF / PowerPoint of a page with a kit visual (private visuals aren't expected to export; `exported` pages build native or Deneb), the first Desktop capture of a page that isn't in front, phone layout in the Power BI app |
| 37 | Done, confirmed in Desktop | v1.11.1 (2026-11-18): screen changes in kit visuals morph shared parts by key with no blank frame and no entrance replay (kit/morph.ts; the region panel); harness checks for blank frames and replays |
| 38 | Done, confirmed in Desktop | v1.12 (pbik 0.24.0, 2026-11-19), batch studies: the made-up model made before the first build (`pbik build` runs it, says when a changed contract leaves it as it was), the plan picture from the model's own DAX and Desktop's defaults, the panel style layout (`pbik layout panels`, preset, threshold histogram, label above bars), polish rules (pickers, target lines, drill cards, pill colours on dark themes, sort-by scope, label collisions), kit visuals: a column in a value well summed, colours typed as colours. Tests 1-3 checked in Desktop by the maintainer |
| 39 | Written, UNVERIFIED in Desktop (live model) | v1.13.11 (pbik 0.41.0, 2026-12-08): layout `dateLevel` binds a level of a column's automatic date/time. On the made-up model it binds the hidden stand-in date table (confirmed in Desktop 2.160.1151.0: Year, Month and the measure shown, every time-of-day row found its date). On a live model it writes the PropertyVariationSource form, not yet opened in Desktop: save a visual with a date hierarchy level in Desktop and run `pbik roundtrip` |

## Release roadmap (2026-11-19)

| Version | Theme | What it covers |
| --- | --- | --- |
| v1.12.0 | Batch studies (released) | Row 38 above |
| v1.13 | Team capability | The kit used by a team: shared projects, hand-offs and review between people |
| v1.13.23 | Fidelity | A wireframe is read as an exact design spec, the review and polish loop runs inside every build, made-up data fills the visuals |
| v1.13.24 | Messages, setup, housekeeping | See "Next: v1.13.24" below |
| v1.14.0 | Binding | See "Next: v1.14.0" below (the Fabric skills theme moves behind it) |
| v1.14 | Fabric skills | Fabric and Power BI Service steps through the installed Fabric skills (publish, refresh, workspaces) |
| v1.15 | Wireframe overhaul | The plan picture draws every part as it will look: UDF cards (U-7), kit visuals with their route tags, Deneb |

### Next: v1.13.24 (messages, setup, housekeeping)

- [ ] The name-map window says what matched: "All N tables and M fields match by exact name; no renames needed".
- [ ] A clean diagnostic run (`--collect-all` with no problem) exits 0.
- [ ] The number check covers slicers, and pages with an "Apply all slicers" button.
- [ ] A measure that needs a selection is checked with one, not reported as blank.
- [ ] Find out why the first open takes so long on a large model (about 166 seconds seen).
- [ ] KF-20, KF-25, KF-26 and KF-27; for KF-27 the kit warns when the production script is old.
- [ ] The setup check compares each person's Desktop version with the project's target.
- [ ] Refresh the schema list, including Desktop 2.157.
- [ ] `pbik desktop observe` never writes into a core file.
- [ ] One step to start a project: works in the current folder even when a script and a wireframe are already in it,
      and asks for the data class in plain words.
- [ ] The approval window's summary and its dropdowns always agree.
- [ ] Made-up calendar: a Year column is filled 1 to 18 when the calendar isn't marked as a date table (found in the
      v1.13.23 review); it should hold the project's years like any other calendar.
- [ ] A guide "change a finished report": what to say in the chat, and what happens to a change made by hand in Desktop.
      With it, offer to pull hand edits into the layout: after a save in Desktop, list what differs from the plan and ask
      which to keep (found in the v1.13.23 review: today the next build puts the plan back, and says so).

### Next: v1.14.0 (binding)

- [ ] The live name map matches exact names only.
- [ ] No formula is ever written from a name (KF-28).
- [ ] An evidence catalog for each field and measure, including how existing reports on the same model use it.
- [ ] Measures that mean the same thing are grouped.
- [ ] Evidence matching says sure, likely or guess for each field.
- [ ] At most three questions, the ones that matter most, each with a recommended answer.
- [ ] An answer library and a glossary per model, so a question is asked once.
- [ ] A plan picture before building: boxes with titles, types and fields, coloured by confidence.
- [ ] A blind build gets a field score and a number score, with "learn from existing reports" scored both off and on.

## UDF toolbelt: Desktop checks (Study 2, UDF KPI card library, 2026-11-15)

From the study's §6 "Desktop checks". Checked on the UDF card gallery (2026-11-16): Desktop 2.159.1231.0, the made-up
Orders model (public), 15 cards on one page, saved once in Desktop and compared with `pbik roundtrip`.

| # | Check | Status | What pbik relies on |
| --- | --- | --- | --- |
| U-1 | A visual calculation calling a UDF renders on 2.159, and `image.imageUrl` = `SelectRef` to it is kept on save | **confirmed** 2026-11-16 (2.159.1231.0): renders; the save kept `SelectRef` "img P1-V20" and both hidden fields (lesson C-12) | `udfCard` mode `calc` |
| U-2 | A report extension measure can call a model UDF | **confirmed** 2026-11-16: renders and was kept on save; its image equals the inlined card's (764 characters, exact) | `udfCard` mode `measure`; variant B on a live model with the function |
| U-3 | The nested microchart SVG (a whole `data:` SVG inside the card's `<g>`, study F-02) renders at the kit's sizes | **confirmed** 2026-11-16: all six styles tried (SVGKPICard Line1, Bar1, Line3, Dumbbell3; gradient Dumbbell2c, Area1) render at 288 x 216. Dumbbell3's month labels squash below 2x: index `minSize` 480 x 360 and a validate warning. Micro axis labels are 5px at native size (font 10 at scale 0.5): a library limit | SVGKPICard and SVGKPICardGradient |
| U-4 | 2.155 and 2.159: is the UDF preview switch still there, or are UDFs on by default? | **2.159 confirmed** 2026-11-16: no preview switch, UDFs on by default (2.159.1231.0, checked by the maintainer); 2.155 still verify in Desktop | `pbik udf desktop` says "on by default" for 2.159; `FIRST_UDF_DESKTOP` 2.147 is from the study, not the kit's sources |
| U-5 | Both harvested templates (`cardVisual.svg-kpi-card`, `advancedSlicerVisual.svg-kpi-card-buttons`) after a Desktop save | **card form confirmed** 2026-11-16: the save changed nothing but final newlines (with the image settings of row 32); the button form still open (2026-11-17): it needs a model with a date table to build one; its template was checked for the two button-slicer faults found that day (a leftover sync group, an unresolved token) and has neither | every `udfCard` build |
| U-6 | A model at compatibility level 1702 publishes to the service | verify in Desktop (open: not published, by choice). Desktop kept level 1702 and the functions on save | `pbik udf install` raises the level to 1702 |
| U-7 | The plan picture and the wireframe draw a UDF card as it will look | open: both draw a plain placeholder card, so the person approves a placeholder; needs a UDF card renderer (wireframe overhaul, v1.15) | `udfCard` in the plan picture |

Also seen in Desktop on 2026-11-16: an inlined card returns the same image as the function call (Card2: 840, then
764 characters after K-11, exact); `hidden: true` projections for calc mode are kept on save. Not yet seen: the button
form with a real category. The wireframe draws a `udfCard` as a plain card (U-7).

## Kit fixes found in builds (open)

Priority: KF-4 first (a model that passes the check must open in Desktop), then by ID.

| ID | Found | Fix |
| --- | --- | --- |
| KF-1 | 2026-12-04, a public-data demo build | `test_v112.BaseThemeTests.test_no_recorded_release_for_an_older_target_stops` fails only in the full run (781 tests) and passes on its own: an earlier test leaves a Desktop release recorded that the base-theme lookup then reads (test order dependence). Isolate the observed-releases state per test (load it from a temp copy, or reset any cache in setUp) and add a test that runs the two in the failing order. |
| KF-2 | 2026-12-04, the same build | `pbik layout polish` adds a full-width white header band behind the title on every run, even when the page already has a glass filter bar shape at the top; on the light glass preset it hides the gradient and the bar. Skip the band when a decorative shape already sits in the top row (or the preset has `canvasGradient`), and say so in the polish facts. |
| KF-3 | 2026-12-04, the same build | The plan picture draws placeholder category names ("Airport 6", "Weekday 1") and no kit visuals or card styles, so a plan was drawn by hand from real values. Belongs with v1.15 (wireframe overhaul): draw categories from the shaped data when the data class allows it. |
| KF-4 (top priority) | 2026-12-04, the same build | **Top priority: Desktop refused a model the check had passed.** `pbik model check` passed a model Desktop 2.160 refused to open, twice: an M `source` whose `let` was indented deeper than its `in` ("'in' is neither a property nor an object"), and a `formatStringDefinition` followed by `displayFolder` ("Invalid indentation"; an expression property must come last). Check both in `model check`, and in `model table add` output. |
| KF-5 | 2026-12-04, the same build | A layout `cf` entry with `"selector": "data"` was written as `{id: "data"}` and Desktop ignored the fx colour, with no warning. `pbik validate` should flag a selector id that isn't `default`, `hover`, `selected` or a field's, and point to `perPoint: true` for per-data-point fx colours. Same build: a `cf` on `valueAxis.end` without `kind: "value"` was written as a colour; infer `kind` from the property (axis start / end are values). |
| KF-6 | 2026-12-04, the same build | The `actionButton.pill-button` template has `text.show: false` and no font colour, so a page-navigation pill with `text` drew blank, then near-white on glass. When a layout gives `text`, turn the text on and default its colour, size and font to the clear button's (tokens `text`, 11pt semibold, centred). |
| KF-7 | 2026-12-04, the same build | The harness `noOverlap` check passed the radial clock's two-dial view while each dial's subtitle overlapped its 12a / 11p hour labels (seen in the golden screenshot). Include SVG `<text>` across groups in the overlap check, not only within one group. |
| KF-8 | 2026-12-04, the same build | The data-shaping step wrote a "·" in a label column as "Â·" (the CSV was written in the system code page and read as UTF-8); any non-ASCII character can break the same way. Write every CSV pbik or a kit script makes as UTF-8 (no BOM unless Power Query needs one, and then always), and add a test that a label with "·", "é" and "–" comes back unchanged through the shaping step and the model's load. **Done after v1.13.11:** every text write in the kit already named UTF-8 (the faulty CSV came from that build's own script); tests/test_encoding.py now fails on any kit text write without an encoding and runs such a label through the made-up model unchanged. |
| KF-9 | 2026-12-04, the same build | Seen again (KF-2): `pbik layout polish` re-adds the white header band on every run when the page has a filter bar shape at the top. Fix with KF-2. |
| KF-10 | 2026-12-04, the same build | Seen again (KF-1): the base-theme test fails only in the full run (test order dependence). Fix with KF-1. |
| KF-11 | 2026-12-04, the same build | SVG card text had no kit minimum: on a 1920 x 1080 page the cards' 9-10 px labels read too small. **Fixed in v1.13.10:** `cardstyles.TEXT_PX` (title 16 px, subtitle 13, main value 34, A-vs-B values 28, comparison and change lines 13, axis and peak labels 12; nothing under 12), every style redrawn to fit, and a `pbik validate` warning on any card image measure (a custom style's too) with text under 12 px (tests `test_v113.CardTextSizes`). |
| KF-12 | 2026-12-04, the same build | Known gap: the agent's file tools can't write into a kit-made project folder (the project hook blocks Write and Edit there), so project scripts and layouts were written in a scratch folder and copied in. Give pbik a supported way to write a project's own files (a `pbik project write <path>` from stdin, or allow the agent's writes to the project's design/ folder) so a build leaves no scratch copies. |
| KF-13 | 2026-12-04, the same build | The radial clock looked tilted: each slice ran from its hour to the next, so 12a sat half a slice (7.5°) right of straight up. **Fixed in v1.13.11:** hour h spans h - 0.5 to h + 0.5, labels sit on the hour, the busiest-hour ring and the opening sweep use the same angles; the click highlight and hover areas are the slices. Starter goldens re-recorded. |
| KF-14 | 2026-12-05, a public-data check of the same build | For public data compared across periods, check that the set of reporting entities (airlines, sites, etc.) matches in both periods and flag any that appear in only one; and prefer the publisher's own metric definitions. Seen here: one airline reported in July 2024 and not in July 2025 (about 17,000 flights), so the year-over-year flights and cancellations changes were off until the comparison used only airlines in both years; on-time % and average delay used a home-made definition instead of the publisher's. Not built yet. |
| KF-15 | 2026-12-08, the v1.13.11 release | /smoke builds its `_smoke` page in the open report of the folder it runs in, so on the master kit it needs a report inside the kit, which the rules forbid (never build in the master kit); for v1.13.11 the same check ran on five made-up fixture projects instead. Make /smoke make its own scratch project outside the kit (a copy of the kit set up as a project, or a temp folder with a made-up model), build the card, button slicer and table there, open it in Desktop, screenshot and check, then remove it; nothing written into the master kit, and the export gate never sees it. Not built yet; for v1.13.12 the check ran by hand this way: `design/scripts/smoke.py` with `PBIK_PROJECT` set to a made-up project in a temp folder (the kitchen-sink fixture), so nothing touched the master kit. |
| KF-16 | 2026-12-08, the v1.13.12 smoke check | A table whose columns are fitted to its width (tablefit.py) can still show a horizontal scrollbar: on a 916 px table, three columns of 406, 247 and 247 px (900 px, the 16 px scrollbar reserve left) the last column ran about 20 px past the edge in Desktop 2.160.1151.0, so 'Total Amount' was cut off. The fit leaves too little room for Desktop's own cell padding and borders. Measure what Desktop needs (a saved table with hand-set widths that just fit) and widen the reserve or count the padding per column; then the /smoke table check passes. Not built yet. **Not reproduced in v1.13.13** (Desktop 2.160.1151.0, a made-up model): 900 px of columns in a 916 px inner area (three columns 406, 247, 247 and a vertical scrollbar) showed no horizontal scrollbar and cut nothing off with the kit's defaults, with the smoke settings (no word wrap, no totals) and with the smoke box (924 px, 4 px padding); two and four columns fitted too. tablefit.py unchanged: the smoke page's own fields, text and display scaling are the next things to compare (a saved copy of the failing smoke page). |
| KF-17 | 2026-12-09, the v1.13.14 regression | A made-up decimal column gets 10 to 1,000 whatever it means, so a measure like `SUMX ( Fact, [Amount] * ( 1 - [Discount] ) )` came out near -1.5 billion on the measure-only fixture. It loads and checks fine; only the look is wrong. Work out a fraction from how measures use the column (`1 - x`, `x * amount`, a percent format), not from its name, and make it 0 to 1. Not built yet. |
| KF-18 | 2026-12-11, a public-data demo build | **The "no edits outside the project" check was bypassed by writing an edit into a script file.** The chat ran from the master kit while building a separate project. The check (`tools/hooks/guard_user_files.py`) blocked a shell command that edited the project's layout script; the agent then wrote the same edit to a script in its scratch folder (a safe root, so allowed) and ran it on the same file, and the check let it through. Why: for shell commands it reads only the command line, and blocks only when a move, rename or delete word and an outside path are both in it. What a script does is never seen, and direct shell writes with no such word (`sed -i`, `>`, inline Python) pass too. The rule needs to cover edits made through scripts as well as Edit, Write and the command line, with tests for a script run on an outside path and for a direct shell write; and the rules should say that after a block the agent stops and asks, and never retries another way. Do it with KF-12 (a supported way to write a project's own files), so project work has an allowed route. False alarms seen too: a command was blocked because a word such as "del", "move" or "rm" stood in a search, a commit message or a text being saved, in the same step as an outside path, with nothing moved or deleted. **Built in v1.13.21**: `tools/hooks/shell_changes.py` reads what each command does to files (a redirection, `sed -i`, `Set-Content`, `git` writes, inline Python, a script file that is run), so those are blocked outside the project and a word alone is not; a command it can't read falls back to the old word rule, never a pass; after a block the agent stops and asks, never tries another way (the hook's message and CLAUDE.md). A path or folder the command itself doesn't tell (a name that isn't set in the step, a list made on the spot) is refused, never guessed, with its own message: write every path out in full and run the step again. Paths set earlier in the same step are followed (names, loop lists, `mktemp`, what a listing gives). Counted over 12,693 past commands: 15 refused for this (9 different ones). **Gap kept open on purpose:** in Python (typed into the step or saved) and in other saved scripts, a path worked out as they run is judged only by the outside paths the step names; none named: it passes. Refusing those too would have stopped about 340 past commands, most of them the kit's own tests (KF-19 is the after-the-fact check). Other limits: "folder/$name" is judged by its folder; `eval` of unknown text, .NET object methods and compiled programs aren't read. KF-12 stays open. |
| KF-19 | 2026-12-14, the v1.13.21 review | **An after-the-fact check for edits outside the project (follow-up to KF-18, not built).** At the end of every run, list any file outside the project that changed since the session started, so a write the check before the step couldn't see (Python or a script that works the path out as it runs) is still found and told to the person. To settle when built: which folders to watch (the person's reports folder and the folders named in the session, never the whole disk), how to leave out what the person or Desktop saved themselves, and that it only lists: it never undoes or deletes. |
| KF-20 | 2026-12-14, the v1.13.21 acceptance runs | **The run names two outside causes wrongly (not built).** When Desktop is still loading after 240 seconds the stop report says "Desktop refused the model"; when Desktop is closed during the known-number check it says "measures fail in Desktop". Say what happened ("still loading", "Desktop was closed") and that running it again is enough. **Built in v1.13.22 (the closed half)**: when Desktop stops answering during the check, the run says "Desktop closed during the check" and that running it again is enough. The 240-second "still loading" half stays open. |
| KF-21 | 2026-12-14, the independent review of v1.13.21 | **The outside-the-project check misses a script saved and run in the same step (not built).** The check reads a script file from disk before the step runs, so one that the same step saves first (a here-document, `printf` or `Set-Content`, then `python`, `bash` or `&`) isn't there yet and passes, even when its text writes the outside path out in full. v1.13.20 had the same hole; about 260 of some 13,800 past commands save and run a script this way. Read the text being saved as the script when the same step runs that file, for Python, bash and PowerShell, with a failing test for each. Also not seen: a script that imports another script, code piped into `python`, a path given through an environment variable, and an outside folder or file given to `tar -C`, `unzip -d`, `python -m zipfile -e`, `npm --prefix`, `sort -o`, `patch`, `sqlite3` or `Start-Process`: cover each or list it as a known limit. KF-19 stays the after-the-fact check. |
| KF-22 | 2026-12-14, the independent review of v1.13.21 | **The renamer keeps a decimal typed without its leading zero (not built).** `.25` in a formula is read as a dot and the whole number 25, which is small enough to be kept, so the real value stays in the name-free copy and the copy's own check calls it clean (`.0042` is replaced, but read as 42, so its size is lost). Fix the number pattern in synthtwin.py (`TOKEN`) to take a leading dot, with a test that `.25` is replaced and a leaked `.25` is caught. With it: the check should also compare whole numbers typed into table rows (they are replaced, but one left behind isn't noticed). Until then, search a copy for such decimals before it leaves the computer. **Built in v1.13.22 (the leading dot)**: `TOKEN` takes `.25`; it is replaced, keeps its size, and a leaked one is caught. Whole numbers left in typed-in rows are still not compared. |
| KF-23 | 2026-12-14, the independent review of v1.13.21 | **A table loaded in a way the kit can't make is never named (not built).** For an unsupported table source (an entity table, for example) collect-all says the table is "named in the list on this computer", but the problem carries no name: with nothing else wrong no list is written, and otherwise the list leaves that table out. The real run stops at the pre-check without naming it either. Give the pre-check's problems their table names (`where`), so they reach the names file and the fixture, never the report. **Built in v1.13.22**: the pre-check gives each such table its own problem with its name in the list on this computer, never the report. |
| KF-24 | 2026-12-14, the independent review of v1.13.21 | **A count column summed directly on a visual is still offered as a date part (not built).** `Sum(Table[Count])` in the layout counts as "shown", so the approval window asks about it; leaving it as is does no harm. An aggregated column in the layout is only added up: leave it out, unless it is also shown or grouped somewhere. Also seen: a sort column worked out from its label through a measure passes the checks before Desktop opens (a direct formula is caught); follow measures there too. What Desktop does with that one wasn't tested. **Built in v1.13.22 (the summed column)**: a column only added up on a visual (`Sum(...)`, `Count(...)`, `Percentile(...)`) is no longer offered as a date part unless shown or grouped elsewhere. The sort column worked out through a measure stays open. |
| KF-25 | 2026-12-14, the independent review of v1.13.22 | **The go-live check calls a missing column a "measure" (small; not built).** When a column that only a report-level measure reads (`SUM ( Orders[Rebate] )`) is missing from the production model, the message says "measure Orders[Rebate]". The switch is still blocked, so nothing goes wrong; only the word is. In `bind.production_check`, a table-qualified name a report measure reads that is neither a column nor a measure in production should be said as what the report's own model has it as (column or measure), with a test. |
| KF-26 | 2026-12-14, the independent review of v1.13.22 | **An invalid layout shows only "the report stage didn't finish" (small; not built).** When the build refuses the whole layout rather than one visual (for example one visual in two groups), `pbik synth run` stops with "the report stage didn't finish (it ended the program)" and no reason: the build's own message is lost. Say the build's reason in the stop report (names only in the list on this computer). This was already the case before v1.13.22. |
| KF-27 | 2026-12-14, the independent review of v1.13.22 | **A production copy is reused with no check of its age (small; not built).** Once a copy of the production model's definition is given, every later go-live check reads it again, however old it is. Say when it was given and how old its file is before the switch, and ask for a fresh copy past an agreed age (to settle: how old is too old). |
| KF-28 | 2026-12-14, the independent review of v1.13.22 | **A kit-written measure's formula is guessed from its name alone (not built; with the binding-accuracy release).** A wireframe measure called "Total Rebate", with no model measure and no formula from the plan, becomes `SUM ( Orders[Rebate] )` because the name says "Total" and one column is called Rebate. That is a guess: the person's real measure may filter, exclude or use another column. Instead, ask in the approval window (give a formula, or pick a model measure), or list it as missing; write a formula only when the plan gives one (`kitMeasures`). |
