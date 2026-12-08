"""v1.13.7 pattern zoo: invented models, one per modelling pattern the made-up model must handle.

Every model here is invented (no real names, IDs, values or sources). Each fixture is a TMDL script built from a
small description, so a new one is a few lines: `ZOO["name"] = model(...)`. Every measure of every fixture must
return a value on the made-up rows (tools/pbik/tests/test_v1137.py, ZooTests).

Adding one: when a real model shows a gap (a pattern the made-up model gets wrong), write the smallest invented model
that shows the same pattern here, with its measures, and fix the kit until its test passes. Name it for the pattern,
never for the model it came from.
"""

TAB = "\t"


def q(name):
    return name if name.replace("_", "").isalnum() else "'" + name.replace("'", "''") + "'"


def _expr(lines, depth):
    text = lines.strip("\n")
    if "\n" not in text:
        return " " + text.strip()
    pad = TAB * depth
    return "\n" + "\n".join(pad + ln.strip() for ln in text.splitlines() if ln.strip())


def table(name, columns=(), measures=None, calc=None, dax=None, calc_group=None, data_category=None, extra=None):
    """columns: [(name, type)] or [(name, type, {"sortBy": .., "source": .., "hidden": True, "groupBy": ..,
    "param": True})]; calc: {column: (type, DAX)}; dax: a calculated table's DAX; calc_group: (precedence,
    [(item, DAX, ordinal)])."""
    L = [f"{TAB * 3}table {q(name)}"]
    if data_category:
        L.append(f"{TAB * 4}dataCategory: {data_category}")
    L.append("")
    if calc_group:
        prec, items = calc_group
        L += [f"{TAB * 4}calculationGroup", f"{TAB * 5}precedence: {prec}", ""]
        for item, expr, ordinal in items:
            L.append(f"{TAB * 5}calculationItem {q(item)} =" + _expr(expr, 7))
            L.append(f"{TAB * 6}ordinal: {ordinal}")
            L.append("")
    for col in columns:
        cname, ctype, opts = (list(col) + [{}])[:3]
        L += [f"{TAB * 4}column {q(cname)}", f"{TAB * 5}dataType: {ctype}"]
        src = opts.get("source") or (cname if not dax and not calc_group else f"[{cname}]")
        L.append(f"{TAB * 5}sourceColumn: {src}")
        if opts.get("sortBy"):
            L.append(f"{TAB * 5}sortByColumn: {q(opts['sortBy'])}")
        if opts.get("key"):                         # v1.13.11: a marked date table's date column, as Desktop writes it
            L.append(f"{TAB * 5}isKey")
        if opts.get("hidden"):
            L.append(f"{TAB * 5}isHidden")
        if opts.get("groupBy"):
            L += ["", f"{TAB * 5}relatedColumnDetails", f"{TAB * 6}groupByColumn: {q(opts['groupBy'])}"]
        if opts.get("param"):
            L += ["", f'{TAB * 5}extendedProperty ParameterMetadata =', f"{TAB * 7}{{",
                  f'{TAB * 8}"version": 3,', f'{TAB * 8}"kind": 2', f"{TAB * 7}}}"]
        L.append("")
    for cname, (ctype, expr) in (calc or {}).items():
        L += [f"{TAB * 4}column {q(cname)} =" + _expr(expr, 6), f"{TAB * 5}dataType: {ctype}", ""]
    for mname, expr in (measures or {}).items():
        L += [f"{TAB * 4}measure {q(mname)} =" + _expr(expr, 6), ""]
    if calc_group:
        L += [f"{TAB * 4}partition {q(name)} = calculationGroup", f"{TAB * 5}mode: import", ""]
    elif dax:
        L += [f"{TAB * 4}partition {q(name)} = calculated", f"{TAB * 5}mode: import",
              f"{TAB * 5}source =" + _expr(dax, 7), ""]
    elif columns:
        L += [f"{TAB * 4}partition {q(name)} = m", f"{TAB * 5}mode: import",
              f"{TAB * 5}source = let Source = #table({{}}, {{}}) in Source", ""]
    return "\n".join(L + (extra or []))


def rel(name, frm, to, active=True, both=False, many_many=False):
    (ft, fc), (tt, tc) = frm, to
    L = [f"{TAB * 3}relationship {name}"]
    if not active:
        L.append(f"{TAB * 4}isActive: false")
    if both:
        L.append(f"{TAB * 4}crossFilteringBehavior: bothDirections")
    if many_many:
        L += [f"{TAB * 4}fromCardinality: many", f"{TAB * 4}toCardinality: many"]
    L += [f"{TAB * 4}fromColumn: {q(ft)}.{q(fc)}", f"{TAB * 4}toColumn: {q(tt)}.{q(tc)}", ""]
    return "\n".join(L)


def model(name, tables, rels=()):
    head = ["createOrReplace", "", f"{TAB}database {q(name)}", f"{TAB * 2}compatibilityLevel: 1604", "",
            f"{TAB * 2}model Model", f"{TAB * 3}culture: en-US", ""]
    return "\n".join(head + list(tables) + list(rels)) + "\n"


DATE = table("Date", [("DateKey", "int64"), ("Date", "dateTime", {"key": True}), ("Year", "int64"), ("Month Number", "int64"),
                      ("Month", "string", {"sortBy": "Month Number"})], data_category="Time")
SALES_COLS = [("OrderID", "int64"), ("OrderDateKey", "int64"), ("ProductKey", "int64"), ("Amount", "decimal"),
              ("Quantity", "int64")]
PRODUCT = table("Product", [("ProductKey", "int64"), ("Category", "string"), ("Colour", "string")])
SALES_TOTAL = {"Total Sales": "SUM ( Sales[Amount] )"}

ZOO = {}

# a bridge table: customers in many groups, filtered both ways through the bridge
ZOO["bridge"] = model("Zoo Bridge", [
    table("Visits", [("VisitID", "int64"), ("PatientKey", "int64"), ("Cost", "decimal")],
          measures={"Total Cost": "SUM ( Visits[Cost] )",
                    "Patients in Programs": "CALCULATE ( DISTINCTCOUNT ( Patient[PatientKey] ), 'Program Link' )",
                    "Cost in Programs": "CALCULATE ( [Total Cost], 'Program Link' )"}),
    table("Patient", [("PatientKey", "int64"), ("Age Group", "string")]),
    table("Program Link", [("PatientKey", "int64"), ("ProgramKey", "int64")]),
    table("Program", [("ProgramKey", "int64"), ("Program Name", "string")])], [
    rel("v_p", ("Visits", "PatientKey"), ("Patient", "PatientKey")),
    rel("l_p", ("Program Link", "PatientKey"), ("Patient", "PatientKey"), both=True),
    rel("l_g", ("Program Link", "ProgramKey"), ("Program", "ProgramKey"))])

# role-playing dates: an inactive relationship turned on with USERELATIONSHIP
ZOO["roleplay"] = model("Zoo Roles", [
    table("Sales", SALES_COLS + [("ShipDateKey", "int64")],
          measures=dict(SALES_TOTAL, **{
              "Sales by Ship Date": "CALCULATE ( [Total Sales], USERELATIONSHIP ( Sales[ShipDateKey], 'Date'[DateKey] ) )",
              "Shipped This Year": "CALCULATE ( [Sales by Ship Date], 'Date'[Year] = MAX ( 'Date'[Year] ) )"})),
    DATE], [
    rel("s_d", ("Sales", "OrderDateKey"), ("Date", "DateKey")),
    rel("s_ship", ("Sales", "ShipDateKey"), ("Date", "DateKey"), active=False)])

# many-to-many on a shared attribute (both sides many)
ZOO["manymany"] = model("Zoo Many", [
    table("Sales", SALES_COLS + [("Region", "string")], measures=dict(SALES_TOTAL)),
    table("Targets", [("Region", "string"), ("Target", "decimal")],
          measures={"Total Target": "SUM ( Targets[Target] )",
                    "Sales vs Target": "DIVIDE ( [Total Sales], [Total Target] )"})], [
    rel("s_t", ("Sales", "Region"), ("Targets", "Region"), both=True, many_many=True)])

# a calculation group with time items, picked by a measure
ZOO["calcgroup"] = model("Zoo Calc", [
    table("Sales", SALES_COLS, measures=dict(SALES_TOTAL, **{
        "Sales YTD (item)": "CALCULATE ( [Total Sales], 'Time Calc'[Calc] = \"YTD\" )",
        "Sales PY (item)": "CALCULATE ( [Total Sales], 'Time Calc'[Calc] = \"PY\" )"})),
    DATE,
    table("Time Calc", [("Calc", "string", {"source": "Name", "sortBy": "Ordinal"}),
                        ("Ordinal", "int64", {"source": "Ordinal", "hidden": True})],
          calc_group=(10, [("Current", "SELECTEDMEASURE ( )", 0),
                           ("YTD", "CALCULATE ( SELECTEDMEASURE ( ), DATESYTD ( 'Date'[Date] ) )", 1),
                           ("PY", "CALCULATE ( SELECTEDMEASURE ( ), SAMEPERIODLASTYEAR ( 'Date'[Date] ) )", 2)]))], [
    rel("s_d", ("Sales", "OrderDateKey"), ("Date", "DateKey"))])

# a field parameter: pick which measure a visual shows
ZOO["fieldparam"] = model("Zoo Params", [
    table("Sales", SALES_COLS, measures=dict(SALES_TOTAL, **{
        "Total Quantity": "SUM ( Sales[Quantity] )",
        "Picked Measure": "SELECTEDVALUE ( 'Show Measure'[Show Measure] )"})),
    table("Show Measure", [("Show Measure", "string", {"source": "[Value1]", "groupBy": "Show Measure Fields"}),
                           ("Show Measure Fields", "string", {"source": "[Value2]", "hidden": True, "param": True}),
                           ("Show Measure Order", "int64", {"source": "[Value3]", "hidden": True})],
          dax='{ ( "Sales", NAMEOF ( [Total Sales] ), 0 ), ( "Quantity", NAMEOF ( [Total Quantity] ), 1 ) }')])

# TREATAS: a budget at category level, no relationship
ZOO["treatas"] = model("Zoo Treatas", [
    table("Sales", SALES_COLS, measures=dict(SALES_TOTAL)),
    PRODUCT,
    table("Budget", [("Category", "string"), ("Budget Amount", "decimal")],
          measures={"Total Budget": "SUM ( Budget[Budget Amount] )",
                    "Budget for Sold Categories": "CALCULATE ( [Total Budget], TREATAS ( VALUES ( 'Product'[Category] ), Budget[Category] ) )",
                    "Sales vs Budget": "DIVIDE ( [Total Sales], [Budget for Sold Categories] )"})], [
    rel("s_p", ("Sales", "ProductKey"), ("Product", "ProductKey"))])

# time intelligence: year to date, prior year, change
ZOO["timeintel"] = model("Zoo Time", [
    table("Sales", SALES_COLS, measures=dict(SALES_TOTAL, **{
        "Sales YTD": "TOTALYTD ( [Total Sales], 'Date'[Date] )",
        "Sales PY": "CALCULATE ( [Total Sales], SAMEPERIODLASTYEAR ( 'Date'[Date] ) )",
        "Sales YoY %": "DIVIDE ( [Total Sales] - [Sales PY], [Sales PY] )",
        "Sales Last 3 Months": "CALCULATE ( [Total Sales], DATESINPERIOD ( 'Date'[Date], MAX ( 'Date'[Date] ), -3, MONTH ) )"})),
    DATE], [
    rel("s_d", ("Sales", "OrderDateKey"), ("Date", "DateKey"))])

# measures that need one selection, and one that needs two at once
ZOO["selections"] = model("Zoo Picks", [
    table("Sales", SALES_COLS, measures=dict(SALES_TOTAL, **{
        "Picked Colour Sales": "IF ( HASONEVALUE ( 'Product'[Colour] ), [Total Sales] )",
        "Category Share": "IF ( ISFILTERED ( 'Product'[Category] ), DIVIDE ( [Total Sales], CALCULATE ( [Total Sales], ALL ( 'Product'[Category] ) ) ) )",
        "Picked Pair": "IF ( HASONEVALUE ( 'Product'[Colour] ) && HASONEVALUE ( 'Product'[Category] ), [Total Sales] )"})),
    PRODUCT], [
    rel("s_p", ("Sales", "ProductKey"), ("Product", "ProductKey"))])


def write(folder, name):
    """Write one fixture as <folder>/<name>.tmdl; returns the path."""
    import pathlib
    p = pathlib.Path(folder) / f"{name}.tmdl"
    p.write_text(ZOO[name], encoding="utf-8")
    return p
