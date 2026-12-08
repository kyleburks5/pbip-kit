"""The v1.13.12 made-up fixtures: number formats on columns, and the kitchen sink (every property of the TMDL format
used at least once). Everything here is invented: generic names (fact table, date table, lookup table), no real
names, IDs, values or sources.

    import fixtures12 as FX; FX.write(folder, "formats") -> (script path, layout path)

Shapes: formats (a whole-number "#,0", a decimal, a currency-style and a percent format on columns, plus three whole
number columns with "#,0", the v1.13.11 refusal), calcgroup (a calculation group whose columns carry a format and a
sort-by), sink (the kitchen sink).
"""
import json, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "synth_11311"))
from fixtures import Script, _layout, _q, T  # noqa: E402,F401  (the v1.13.11 script writer)

CURRENCY = '\\$#,0.00;(\\$#,0.00);\\$#,0.00'


def formats():
    s = Script()
    s.table("Date Table", [("Date", "dateTime", ["formatString: Short Date"]), ("Year", "int64", ["formatString: 0"])],
            lines=["dataCategory: Time"])
    s.table("Fact Table", [("Order Date", "dateTime", []),
                           ("Units", "int64", ["formatString: #,0"]), ("Visits", "int64", ["formatString: #,0"]),
                           ("Calls", "int64", ["formatString: #,0"]),
                           ("Weight", "double", ["formatString: #,0.000"]),
                           ("Amount", "decimal", ["formatString: " + CURRENCY]),
                           ("Rate", "double", ["formatString: 0.0%"])],
            measures=[("Total Units", "SUM ( 'Fact Table'[Units] )")])
    s.rel("Fact Table", "Order Date", "Date Table", "Date")
    lay = _layout([("cardVisual", {"Data": ["[Total Units]"]}),
                   ("tableEx", {"Values": ["'Date Table'[Year]", "'Fact Table'[Units]", "'Fact Table'[Visits]",
                                           "'Fact Table'[Calls]", "'Fact Table'[Weight]", "'Fact Table'[Amount]",
                                           "'Fact Table'[Rate]"]})])
    return s.text(), lay


def calcgroup():
    s = Script()
    s.table("Fact Table", [("Order Date", "dateTime", []), ("Units", "int64", ["formatString: #,0"])],
            measures=[("Total Units", "SUM ( 'Fact Table'[Units] )")])
    s.L += [T * 3 + "table 'Time Calc'", T * 4 + "calculationGroup", T * 5 + "precedence: 1", "",
            T * 5 + "calculationItem Current = SELECTEDMEASURE ()", T * 6 + "ordinal: 0", "",
            T * 5 + "calculationItem Doubled = SELECTEDMEASURE () * 2", T * 6 + "ordinal: 1", "",
            T * 4 + "column Name", T * 5 + "dataType: string", T * 5 + "sourceColumn: Name",
            T * 5 + "sortByColumn: Ordinal", "",
            T * 4 + "column Ordinal", T * 5 + "dataType: int64", T * 5 + "formatString: #,0",
            T * 5 + "sourceColumn: Ordinal", "",
            T * 4 + "partition 'Time Calc' = calculationGroup", T * 5 + "mode: import", ""]
    lay = _layout([("tableEx", {"Values": ["'Time Calc'[Name]", "[Total Units]"]})])
    return s.text(), lay


# ---------------------------------------------------------------- the kitchen sink: every property at least once
SQL = 'let Source = Sql.Database("db.example.invalid", "made_up") in Source'

SINK = """createOrReplace

    database 'Kitchen Sink'
        compatibilityLevel: 1702

        model Model
            culture: en-US
            defaultPowerBIDataSourceVersion: powerBI_V3
            sourceQueryCulture: en-GB
            discourageImplicitMeasures
            valueFilterBehavior: independent
            dataAccessOptions
                legacyRedirects
                returnErrorValuesAsNull

            annotation PBI_ProTooling = ["DevMode"]

            annotation __PBI_TimeIntelligenceEnabled = 0

            annotation PBI_QueryOrder = ["Fact Table","Product Lookup","Hidden Helper"]

            annotation Sink_Note = made up for the kit's tests

            /// Calendar dates, one row per day.
            table 'Date Table'
                lineageTag: 00000000-0000-4000-8000-000000000101
                dataCategory: Time

                /// The day.
                column Date
                    dataType: dateTime
                    isKey
                    formatString: Long Date
                    lineageTag: 00000000-0000-4000-8000-000000000102
                    summarizeBy: none
                    sourceColumn: [Date]

                    annotation SummarizationSetBy = Automatic

                column Year
                    dataType: int64
                    formatString: 0
                    displayFolder: Calendar
                    lineageTag: 00000000-0000-4000-8000-000000000103
                    summarizeBy: none
                    sourceColumn: [Year]

                column 'Month Number'
                    dataType: int64
                    isHidden
                    formatString: 0
                    lineageTag: 00000000-0000-4000-8000-000000000104
                    summarizeBy: none
                    sourceColumn: [Month Number]

                    changedProperty = IsHidden

                column 'Month Name'
                    dataType: string
                    displayFolder: Calendar
                    lineageTag: 00000000-0000-4000-8000-000000000105
                    summarizeBy: none
                    sourceColumn: [Month Name]
                    sortByColumn: 'Month Number'
                    dataCategory: Months

                column 'Is Weekend'
                    dataType: boolean
                    lineageTag: 00000000-0000-4000-8000-000000000106
                    summarizeBy: none
                    sourceColumn: [Is Weekend]

                /// Year, then month.
                hierarchy Calendar
                    displayFolder: Calendar
                    lineageTag: 00000000-0000-4000-8000-000000000107

                    /// The year.
                    level Year
                        lineageTag: 00000000-0000-4000-8000-000000000108
                        column: Year

                    level 'Month Name'
                        lineageTag: 00000000-0000-4000-8000-000000000109
                        column: 'Month Name'

                calendar Gregorian
                    lineageTag: 00000000-0000-4000-8000-000000000110

                    calendarColumnGroup = year
                        primaryColumn: Year

                    calendarColumnGroup = month
                        primaryColumn: 'Month Number'
                        associatedColumn: 'Month Name'

                    calendarColumnGroup = date
                        primaryColumn: Date

                    calendarColumnGroup
                        column: 'Is Weekend'

                partition 'Date Table' = calculated
                    mode: import
                    source = ```
                            ADDCOLUMNS (
                                CALENDAR ( DATE ( 2022, 1, 1 ), DATE ( 2026, 12, 31 ) ),
                                "Year", YEAR ( [Date] ),
                                "Month Number", MONTH ( [Date] ),
                                "Month Name", FORMAT ( [Date], "mmm" ),
                                "Is Weekend", WEEKDAY ( [Date], 2 ) > 5
                            )
                            ```

                annotation PBI_Id = made-up-0101

            /// One row per made-up order.
            table 'Fact Table'
                lineageTag: 00000000-0000-4000-8000-000000000201

                /// When the order was placed.
                column 'Order Date'
                    dataType: dateTime
                    formatString: Short Date
                    lineageTag: 00000000-0000-4000-8000-000000000202
                    summarizeBy: none
                    sourceColumn: Order Date

                column 'Ship Date'
                    dataType: dateTime
                    formatString: yyyy-mm-dd
                    lineageTag: 00000000-0000-4000-8000-000000000203
                    summarizeBy: none
                    sourceColumn: Ship Date

                column 'Product Key'
                    dataType: int64
                    isHidden
                    isAvailableInMdx: false
                    formatString: 0
                    lineageTag: 00000000-0000-4000-8000-000000000204
                    summarizeBy: none
                    sourceColumn: Product Key

                column Units
                    dataType: int64
                    formatString: #,0
                    displayFolder: Numbers
                    lineageTag: 00000000-0000-4000-8000-000000000205
                    summarizeBy: sum
                    sourceColumn: Units

                column Visits
                    dataType: int64
                    formatString: #,0
                    displayFolder: Numbers
                    lineageTag: 00000000-0000-4000-8000-000000000206
                    summarizeBy: sum
                    sourceColumn: Visits

                column Calls
                    dataType: int64
                    formatString: #,0
                    displayFolder: Numbers
                    lineageTag: 00000000-0000-4000-8000-000000000207
                    summarizeBy: average
                    sourceColumn: Calls

                /// What the order paid.
                column Amount
                    dataType: decimal
                    formatString: \\$#,0.00;(\\$#,0.00);\\$#,0.00
                    lineageTag: 00000000-0000-4000-8000-000000000208
                    summarizeBy: sum
                    sourceColumn: Amount

                    annotation PBI_FormatHint = {"currencyCulture":"en-US"}

                column Rate
                    dataType: double
                    formatString: 0.0%
                    lineageTag: 00000000-0000-4000-8000-000000000209
                    summarizeBy: none
                    sourceColumn: Rate

                column Weight
                    dataType: double
                    formatString: #,0.000
                    encodingHint: Value
                    alignment: Right
                    lineageTag: 00000000-0000-4000-8000-000000000210
                    summarizeBy: max
                    sourceColumn: Weight

                /// High above 50 units.
                column 'Units Band' = IF ( 'Fact Table'[Units] > 50, "High", "Low" )
                    dataType: string
                    displayFolder: Bands
                    lineageTag: 00000000-0000-4000-8000-000000000211
                    summarizeBy: none

                /// Every unit sold.
                measure 'Total Units' = SUM ( 'Fact Table'[Units] )
                    formatString: #,0
                    displayFolder: Numbers
                    lineageTag: 00000000-0000-4000-8000-000000000212

                    annotation PBI_FormatHint = {"isGeneralNumber":false}

                measure 'Total Amount' = SUM ( 'Fact Table'[Amount] )
                    formatString: \\$#,0.00;(\\$#,0.00);\\$#,0.00
                    displayFolder: Numbers\\Money
                    lineageTag: 00000000-0000-4000-8000-000000000213

                measure 'Average Rate' = AVERAGE ( 'Fact Table'[Rate] )
                    formatString: 0.0%
                    lineageTag: 00000000-0000-4000-8000-000000000214

                measure 'Dynamic Units' = [Total Units]
                    lineageTag: 00000000-0000-4000-8000-000000000215

                    formatStringDefinition = IF ( [Total Units] > 1000, "#,0,K", "#,0" )

                measure 'Hidden Helper Count' = COUNTROWS ( 'Fact Table' )
                    isHidden
                    formatString: 0
                    lineageTag: 00000000-0000-4000-8000-000000000216

                    changedProperty = IsHidden

                measure 'Units Detail' = [Total Units]
                    formatString: #,0
                    lineageTag: 00000000-0000-4000-8000-000000000217

                    detailRowsDefinition = SELECTCOLUMNS ( 'Fact Table', "Units", 'Fact Table'[Units], "Weight", 'Fact Table'[Weight] )

                measure 'Units Goal' = [Total Units]
                    formatString: #,0
                    lineageTag: 00000000-0000-4000-8000-000000000218

                    kpi
                        statusGraphic: Traffic Light - Single

                        targetExpression = 1000

                        statusExpression = IF ( [Total Units] >= 1000, 1, -1 )

                measure 'Units Doubled' = Sink.Twice ( [Total Units] )
                    formatString: #,0
                    dataType: int64
                    lineageTag: 00000000-0000-4000-8000-000000000219

                partition 'Fact Table' = m
                    mode: import
                    source = SQLSRC

                annotation PBI_ResultType = Table

            table 'Product Lookup'
                lineageTag: 00000000-0000-4000-8000-000000000301

                column 'Product Key'
                    dataType: int64
                    isKey
                    isHidden
                    formatString: 0
                    lineageTag: 00000000-0000-4000-8000-000000000302
                    summarizeBy: none
                    sourceColumn: Product Key

                /// The product's name.
                column Product
                    dataType: string
                    isDefaultLabel
                    lineageTag: 00000000-0000-4000-8000-000000000303
                    summarizeBy: none
                    sourceColumn: Product

                column Category
                    dataType: string
                    lineageTag: 00000000-0000-4000-8000-000000000304
                    summarizeBy: none
                    sourceColumn: Category
                    sortByColumn: 'Category Order'

                column 'Category Order'
                    dataType: int64
                    isHidden
                    formatString: 0
                    lineageTag: 00000000-0000-4000-8000-000000000305
                    summarizeBy: none
                    sourceColumn: Category Order

                hierarchy 'Product Tree'
                    hideMembers: hideBlankMembers
                    lineageTag: 00000000-0000-4000-8000-000000000306

                    level Category
                        lineageTag: 00000000-0000-4000-8000-000000000307
                        column: Category

                    level Product
                        lineageTag: 00000000-0000-4000-8000-000000000308
                        column: Product

                partition 'Product Lookup' = m
                    mode: import
                    source = SQLSRC

            /// Codes used only behind the scenes.
            table 'Hidden Helper'
                isHidden
                lineageTag: 00000000-0000-4000-8000-000000000401

                column Category
                    dataType: string
                    isHidden
                    lineageTag: 00000000-0000-4000-8000-000000000402
                    summarizeBy: none
                    sourceColumn: Category

                column Code
                    dataType: string
                    isHidden
                    lineageTag: 00000000-0000-4000-8000-000000000403
                    summarizeBy: none
                    sourceColumn: Code

                partition 'Hidden Helper' = m
                    mode: import
                    source = SQLSRC

            table 'Sink Measures'
                lineageTag: 00000000-0000-4000-8000-000000000501

                /// Units per order.
                measure 'Units per Order' = DIVIDE ( [Total Units], [Hidden Helper Count] )
                    formatString: #,0.00
                    displayFolder: Ratios
                    lineageTag: 00000000-0000-4000-8000-000000000502

                partition 'Sink Measures' = m
                    mode: import
                    source = SQLSRC

            table 'Time Calc'
                lineageTag: 00000000-0000-4000-8000-000000000601

                calculationGroup
                    precedence: 2

                    /// The measure as it is.
                    calculationItem Current = SELECTEDMEASURE ()
                        ordinal: 0

                    calculationItem Share = DIVIDE ( SELECTEDMEASURE (), CALCULATE ( SELECTEDMEASURE (), ALL ( 'Product Lookup' ) ) )
                        ordinal: 1

                        formatStringDefinition = "0.0%"

                column Name
                    dataType: string
                    lineageTag: 00000000-0000-4000-8000-000000000602
                    summarizeBy: none
                    sourceColumn: Name
                    sortByColumn: Ordinal

                column Ordinal
                    dataType: int64
                    isHidden
                    formatString: #,0
                    lineageTag: 00000000-0000-4000-8000-000000000603
                    summarizeBy: sum
                    sourceColumn: Ordinal

                partition 'Time Calc' = calculationGroup
                    mode: import

            table 'Metric Picker'
                lineageTag: 00000000-0000-4000-8000-000000000701

                column Metric
                    dataType: string
                    lineageTag: 00000000-0000-4000-8000-000000000702
                    summarizeBy: none
                    sourceColumn: [Value1]
                    sortByColumn: 'Metric Order'

                    relatedColumnDetails
                        groupByColumn: 'Metric Fields'

                column 'Metric Fields'
                    dataType: string
                    isHidden
                    lineageTag: 00000000-0000-4000-8000-000000000703
                    summarizeBy: none
                    sourceColumn: [Value2]

                    extendedProperty ParameterMetadata =
                            {
                              "version": 3,
                              "kind": 2
                            }

                column 'Metric Order'
                    dataType: int64
                    isHidden
                    lineageTag: 00000000-0000-4000-8000-000000000704
                    summarizeBy: sum
                    sourceColumn: [Value3]

                partition 'Metric Picker' = calculated
                    mode: import
                    source = { ( "Units", NAMEOF ( 'Fact Table'[Total Units] ), 0 ), ( "Amount", NAMEOF ( 'Fact Table'[Total Amount] ), 1 ) }

            relationship 00000000-0000-4000-8000-000000000801
                crossFilteringBehavior: bothDirections
                securityFilteringBehavior: bothDirections
                relyOnReferentialIntegrity
                fromColumn: 'Fact Table'.'Product Key'
                toColumn: 'Product Lookup'.'Product Key'

                annotation Sink_Join = products

            relationship 00000000-0000-4000-8000-000000000802
                joinOnDateBehavior: datePartOnly
                fromColumn: 'Fact Table'.'Order Date'
                toColumn: 'Date Table'.Date

            relationship 00000000-0000-4000-8000-000000000803
                isActive: false
                fromColumn: 'Fact Table'.'Ship Date'
                toColumn: 'Date Table'.Date

            relationship 00000000-0000-4000-8000-000000000804
                fromCardinality: many
                toCardinality: many
                fromColumn: 'Hidden Helper'.Category
                toColumn: 'Product Lookup'.Category

            role 'Category Reader'
                modelPermission: read

                tablePermission 'Product Lookup' = [Category] = "Alpha"

            perspective 'Sales View'
                perspectiveTable 'Fact Table'
                    perspectiveMeasure 'Total Units'

            expression 'Server Name' = "db.example.invalid" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]
                lineageTag: 00000000-0000-4000-8000-000000000901

            function 'Sink.Twice' = (amount : NUMERIC) => amount * 2
                lineageTag: 00000000-0000-4000-8000-000000000902

            function 'Sink.Unused' = () => 1
                lineageTag: 00000000-0000-4000-8000-000000000903
""".replace("SQLSRC", SQL)


def sink():
    lay = _layout([
        ("cardVisual", {"Data": ["[Total Units]", "[Total Amount]", "[Average Rate]", "[Dynamic Units]"]}),
        ("cardVisual", {"Data": ["[Units Detail]", "[Units Goal]", "[Units Doubled]", "[Units per Order]"]}),
        ("tableEx", {"Values": ["'Date Table'[Year]", "'Date Table'[Month Name]", "'Date Table'[Is Weekend]",
                                "'Fact Table'[Units]", "'Fact Table'[Visits]", "'Fact Table'[Calls]",
                                "'Fact Table'[Amount]", "'Fact Table'[Rate]", "'Fact Table'[Weight]",
                                "'Fact Table'[Units Band]", "'Fact Table'[Ship Date]"]}),
        ("tableEx", {"Values": ["'Product Lookup'[Category]", "'Product Lookup'[Product]", "'Hidden Helper'[Code]",
                                "[Total Units]"]}),
        ("tableEx", {"Values": ["'Time Calc'[Name]", "'Metric Picker'[Metric]", "[Total Units]"]})])
    return SINK, lay


def sink_formats_only():
    """The second variant: only the step-1 case, three whole-number columns with "#,0"."""
    s = Script()
    s.table("Fact Table", [("Order Date", "dateTime", []), ("Units", "int64", ["formatString: #,0"]),
                           ("Visits", "int64", ["formatString: #,0"]), ("Calls", "int64", ["formatString: #,0"])],
            measures=[("Total Units", "SUM ( 'Fact Table'[Units] )")])
    lay = _layout([("tableEx", {"Values": ["'Fact Table'[Units]", "'Fact Table'[Visits]", "'Fact Table'[Calls]",
                                           "[Total Units]"]})])
    return s.text(), lay


SHAPES = {"formats": formats, "calcgroup": calcgroup, "sink": sink, "threecols": sink_formats_only}


def write(folder, shape):
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    text, lay = SHAPES[shape]()
    f = folder / f"{shape}.tmdl"
    f.write_text(text, encoding="utf-8")
    lp = folder / "layout.json"
    lp.write_text(json.dumps(lay, indent=1), encoding="utf-8")
    return f, lp
