"""The v1.13.9 made-up fixture: a model script with the shapes a real build at work tripped on. Everything here is
invented: no real names, IDs, values or sources.

- Calendar: a month-end ID key (MonthEndID, whole number) and month names beside it;
- Days: a daily ID key named like a day (DayID);
- Plans / Claims: a key typed as a whole number on one side and text on the other (PlanCode);
- Plan Map: a typed-in (Enter data) mapping table of 180 rows, with a key to Plans;
- Map Months: a DAX table built from the map (CROSSJOIN with the month-end calendar);
- Years: a disconnected year table for a year slicer (no relationship);
- Amount Type: a toggle option table; the Region slicer shows items only when a toggle is picked.

    import fixture; fixture.write(folder, map_rows=180) -> the .tmdl script path
"""
import base64, json, pathlib, zlib


def enter_data(rows, cols):
    raw = zlib.compress(json.dumps(rows).encode("utf-8"))[2:-4]           # raw deflate, as Desktop writes it
    b64 = base64.b64encode(raw).decode("ascii")
    header = ", ".join(f"{c} = _t" if c.isidentifier() else f'#"{c}" = _t' for c in cols)
    return ('let Source = Table.FromRows(Json.Document(Binary.Decompress(Binary.FromText("' + b64 + '", '
            'BinaryEncoding.Base64), Compression.Deflate)), let _t = ((type nullable text) meta '
            '[Serialized.Text = true]) in type table [' + header + ']) in Source')


def script(map_rows=180):
    regions = ["North", "South", "East", "West"]
    mp = [[str(k + 1), str(k % 12 + 1), regions[k % 4], f"Group {k % 9 + 1}"] for k in range(map_rows)]
    toggles = [["Paid"], ["Allowed"]]
    T = "\t"
    L = ["createOrReplace", "", T + "database 'Made Up Plans'", T * 2 + "compatibilityLevel: 1604", "",
         T * 2 + "model Model", T * 3 + "culture: en-US", ""]

    def table(name, cols, measures=(), partition=None, calc=None):
        q = name if name.isidentifier() else f"'{name}'"
        L.append(T * 3 + f"table {q}")
        L.append("")
        for cname, typ, extra in cols:
            cq = cname if cname.isidentifier() else f"'{cname}'"
            L.append(T * 4 + f"column {cq}")
            L.append(T * 5 + f"dataType: {typ}")
            if calc is None:
                L.append(T * 5 + f"sourceColumn: {cname}")
            else:
                L.append(T * 5 + f"sourceColumn: [{cname}]")
            for e in extra:
                L.append(T * 5 + e)
            L.append("")
        for mname, expr in measures:
            mq = mname if mname.isidentifier() else f"'{mname}'"
            L.append(T * 4 + f"measure {mq} = {expr}")
            L.append("")
        if calc is not None:
            L.extend([T * 4 + f"partition {q} = calculated", T * 5 + "mode: import", T * 5 + f"source = {calc}", ""])
        else:
            L.extend([T * 4 + f"partition {q} = m", T * 5 + "mode: import",
                  T * 5 + "source = " + (partition or 'let Source = Sql.Database("db.example.invalid", "made_up") in Source'), ""])

    table("Calendar", [("MonthEndID", "int64", []), ("Month End", "dateTime", []),
                       ("Month Name", "string", ["sortByColumn: 'Month No'"]), ("Month No", "int64", []),
                       ("Year", "int64", [])])
    table("Days", [("DayID", "int64", []), ("Day Date", "dateTime", []), ("Day of Month", "int64", [])])
    table("Plans", [("PlanCode", "int64", []), ("Plan Name", "string", [])])
    table("Plan Map", [("MapID", "int64", []), ("PlanCode", "int64", []), ("Region", "string", []),
                       ("Group", "string", [])], partition=enter_data(mp, ["MapID", "PlanCode", "Region", "Group"]))
    table("Map Months", [("MapID", "int64", []), ("MonthEndID", "int64", [])],
          calc="CROSSJOIN ( SELECTCOLUMNS ( 'Plan Map', \"MapID\", 'Plan Map'[MapID] ), "
               "SELECTCOLUMNS ( Calendar, \"MonthEndID\", Calendar[MonthEndID] ) )")
    table("Years", [("Year", "int64", [])])
    table("Amount Type", [("Amount Type", "string", [])], partition=enter_data(toggles, ["Amount Type"]))
    table("Claims", [("ClaimID", "int64", []), ("MonthEndID", "int64", []), ("DayID", "int64", []),
                     ("PlanCode", "string", []), ("MapID", "int64", []), ("Paid Amount", "decimal", []),
                     ("Allowed Amount", "decimal", []), ("Service Date", "dateTime", []), ("Service Year", "int64", [])],
          measures=[("Total Paid", "SUM ( Claims[Paid Amount] )"),
                    ("Total Allowed", "SUM ( Claims[Allowed Amount] )"),
                    ("Claim Count", "COUNTROWS ( Claims )"),
                    ("Selected Year Paid", "CALCULATE ( [Total Paid], TREATAS ( VALUES ( Years[Year] ), Calendar[Year] ) )"),
                    ("Amount", "SWITCH ( SELECTEDVALUE ( 'Amount Type'[Amount Type] ), \"Paid\", [Total Paid], "
                               "\"Allowed\", [Total Allowed] )"),
                    ("Show Region", "IF ( NOT ISBLANK ( SELECTEDVALUE ( 'Amount Type'[Amount Type] ) ), 1 )"),
                    ("Map Rows", "COUNTROWS ( 'Plan Map' )"),
                    ("Map Month Rows", "COUNTROWS ( 'Map Months' )"),
                    ("Paid By Region", "SUMX ( SUMMARIZECOLUMNS ( 'Plan Map'[Region], \"p\", [Total Paid] ), [p] )")])
    rels = [("Claims", "MonthEndID", "Calendar", "MonthEndID"), ("Claims", "DayID", "Days", "DayID"),
            ("Claims", "PlanCode", "Plans", "PlanCode"), ("Claims", "MapID", "Plan Map", "MapID"),
            ("Plan Map", "PlanCode", "Plans", "PlanCode"), ("Map Months", "MonthEndID", "Calendar", "MonthEndID")]
    for k, (ft, fc, tt, tc) in enumerate(rels, 1):
        fq = ft if ft.isidentifier() else f"'{ft}'"
        tq = tt if tt.isidentifier() else f"'{tt}'"
        L += [T * 3 + f"relationship 00000000-0000-4000-8000-{k:012d}", T * 4 + f"fromColumn: {fq}.{fc}",
              T * 4 + f"toColumn: {tq}.{tc}", ""]
    return "\n".join(L) + "\n"


LAYOUT = {
    "pages": {"P1": {"displayName": "Plans"}},
    "report": {"filters": [{"field": "'Amount Type'[Amount Type]", "values": ["Paid"]}]},
    "retired": [],
    "visuals": [
        {"id": "P1-V01", "name": "year-buttons", "page": "P1", "type": "advancedSlicerVisual", "x": 32, "y": 32,
         "w": 600, "h": 64, "bindings": {"Values": ["Years[Year]"]}, "build": {"method": "native"},
         "template": "advancedSlicerVisual.button-slicer-single"},
        {"id": "P1-V02", "name": "region-buttons", "page": "P1", "type": "advancedSlicerVisual", "x": 656, "y": 32,
         "w": 600, "h": 64, "bindings": {"Values": ["'Plan Map'[Region]"]}, "build": {"method": "native"},
         "filters": [{"field": "[Show Region]", "op": "=", "value": 1}]},
        {"id": "P1-V03", "name": "year-cards", "page": "P1", "type": "cardVisual", "x": 32, "y": 128, "w": 600,
         "h": 200, "bindings": {"Data": ["[Selected Year Paid]", "[Amount]"]}, "build": {"method": "native"}},
        {"id": "P1-V04", "name": "totals", "page": "P1", "type": "cardVisual", "x": 656, "y": 128, "w": 1232,
         "h": 200, "bindings": {"Data": ["[Total Paid]", "[Claim Count]", "[Map Rows]", "[Map Month Rows]",
                                         "[Paid By Region]"]}, "build": {"method": "native"}},
        {"id": "P1-V05", "name": "detail", "page": "P1", "type": "tableEx", "x": 32, "y": 360, "w": 1856, "h": 688,
         "bindings": {"Values": ["Calendar[Month Name]", "Days[Day of Month]", "Plans[Plan Name]", "[Total Paid]"]},
         "build": {"method": "native"}}]}


def write(folder, map_rows=180):
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / "plans.tmdl"
    f.write_text(script(map_rows), encoding="utf-8")
    lay = folder / "layout.json"
    lay.write_text(json.dumps(LAYOUT, indent=1), encoding="utf-8")
    return f, lay
