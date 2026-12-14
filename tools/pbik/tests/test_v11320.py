"""v1.13.20 tests (the independent review of v1.13.19): the window's lists ignore the mouse wheel (driven for real),
columns in use are never counted as unused, query evidence only when exact, DAX's own result types, and the renamer
catches every number. Made-up shapes only.

    python tools/pbik/tests/test_v11320.py

Every model here is invented: generic names, no real names, IDs, values or sources.
"""
import ctypes, datetime as dt, json, os, pathlib, re, sys, tempfile, threading, time, unittest
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings
os.environ.setdefault("PBIK_DESKTOP_PIDS", "")                              # no Desktop window, ever

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE / "synth_11311"))
sys.path.insert(0, str(HERE / "synth_11319"))

from pbikit import synth as S, synthpipe as SP, synthrun as SR, synthstop as ST, synthdates as SD  # noqa: E402
from fixtures import Script, _layout, _typed_in  # noqa: E402
import shapes as SH  # noqa: E402

TODAY = dt.date(2026, 12, 10)
SQL = 'let Source = Sql.Database("db.example.invalid", "made_up") in Source'


def folder_with(text, lay=None):
    root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11320_"))
    (root / "design" / "specs").mkdir(parents=True)
    src = root / "model.tmdl"
    src.write_text(text, encoding="utf-8")
    lp = None
    if lay is not None:
        lp = root / "design" / "specs" / "layout.json"
        lp.write_text(json.dumps(lay), encoding="utf-8")
    return root, src, lp


def contract_of(text, lay=None):
    root, src, lp = folder_with(text, lay)
    c, _ = S.contract(str(src), str(root), layout=lay or {})
    return root, src, lp, c


def quiet(*a, **k):
    return None


def asked(c):
    return sorted(r["field"] for r in SD.rows_of(c) if not r["decided"])


def row(c, field):
    return next((r for r in SD.rows_of(c) if r["field"] == field), None)


def picker(picks):
    def approve(root, out):
        cf = S.specs(root) / "contract.json"
        S.write_json(cf, SD.record_picks(S.read_json(cf), picks))
        return True
    return approve


def run(text, lay, approve=None):
    root, src, lp = folder_with(text, lay)
    return root, SR.run(src, root, layout=lp, approve=approve or (lambda r, o: True), open_desktop=False,
                        today=TODAY, out=quiet)


# ---------------------------------------------------------------- 1. the mouse wheel, driven for real
WM_MOUSEWHEEL, WM_LBUTTONDOWN, WM_LBUTTONUP = 0x020A, 0x0201, 0x0202
CB_GETCURSEL, CB_GETCOMBOBOXINFO, LB_GETITEMHEIGHT, BM_CLICK = 0x0147, 0x0164, 0x01A1, 0x00F5


class _Driver:
    """Finds the window this test opened (by its own unique title) and sends it real window messages: mouse-wheel
    turns over a list, a click that opens a list and a click on one of its items, and a click on Yes."""

    def __init__(self):
        from ctypes import wintypes as W
        self.W, self.u = W, ctypes.WinDLL("user32", use_last_error=True)
        self.u.FindWindowW.restype = W.HWND
        self.u.SendMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
        self.u.SendMessageW.restype = ctypes.c_ssize_t
        self.u.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]

    def find(self, title, timeout=40):
        end = time.time() + timeout
        while time.time() < end:
            h = self.u.FindWindowW(None, title)
            if h:
                time.sleep(1.0)                           # the window's lists are filled before it is shown
                return h
            time.sleep(0.2)
        return None

    def children(self, top):
        out, W = [], self.W
        proc = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)

        def each(h, _):
            cls, txt, rc = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256), W.RECT()
            self.u.GetClassNameW(h, cls, 256)
            self.u.GetWindowTextW(h, txt, 256)
            self.u.GetWindowRect(h, ctypes.byref(rc))
            out.append((h, cls.value, txt.value, rc.top, rc.left, rc.bottom, rc.right))
            return True
        self.u.EnumChildWindows(top, proc(each), 0)
        return out

    def combos(self, top):
        return [c for c in sorted(self.children(top), key=lambda c: c[3]) if "COMBOBOX" in c[1].upper()]

    def selected(self, h):
        return self.u.SendMessageW(h, CB_GETCURSEL, 0, 0)

    def wheel(self, c, delta):
        h, top, left, bottom, right = c[0], c[3], c[4], c[5], c[6]
        x, y = (left + right) // 2, (top + bottom) // 2     # the pointer over the list (screen coordinates)
        self.u.SendMessageW(h, WM_MOUSEWHEEL, (delta & 0xFFFF) << 16, ((y & 0xFFFF) << 16) | (x & 0xFFFF))

    def click_item(self, c, k):
        h = c[0]
        self.u.PostMessageW(h, WM_LBUTTONDOWN, 1, (8 << 16) | 8)     # a click opens the list
        self.u.PostMessageW(h, WM_LBUTTONUP, 0, (8 << 16) | 8)
        time.sleep(0.6)

        class INFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint32), ("rcItem", self.W.RECT), ("rcButton", self.W.RECT),
                        ("stateButton", ctypes.c_uint32), ("hwndCombo", self.W.HWND), ("hwndItem", self.W.HWND),
                        ("hwndList", self.W.HWND)]
        info = INFO()
        info.cbSize = ctypes.sizeof(INFO)
        self.u.SendMessageW(h, CB_GETCOMBOBOXINFO, 0, ctypes.addressof(info))
        lst = info.hwndList
        ih = self.u.SendMessageW(lst, LB_GETITEMHEIGHT, 0, 0) or 16
        y = k * ih + ih // 2                                  # a click on item k of the open list
        self.u.PostMessageW(lst, WM_LBUTTONDOWN, 1, (y << 16) | 10)
        self.u.PostMessageW(lst, WM_LBUTTONUP, 0, (y << 16) | 10)
        time.sleep(0.6)

    def click_yes(self, top):
        b = next(c for c in self.children(top) if "BUTTON" in c[1].upper() and c[2] == "Yes")
        self.u.PostMessageW(b[0], BM_CLICK, 0, 0)


def wheel_model():
    s = Script()
    s.table("Days", [("Day", "dateTime", []), ("Alpha", "int64", []), ("Beta", "int64", [])])
    s.table("Facts", [("Day", "dateTime", []), ("Amount", "decimal", [])],
            measures=[("Total", "SUM ( Facts[Amount] )"), ("A", "SELECTEDVALUE ( Days[Alpha] )"),    # v1.13.21: a
                      ("B", "SELECTEDVALUE ( Days[Beta] )")])                        # column only added up isn't asked
    s.rel("Facts", "Day", "Days", "Day")
    return s.text()


@unittest.skipUnless(sys.platform == "win32", "the approval window is a Windows window: runs on Windows only")
class WheelNeverChangesAPick(unittest.TestCase):
    """The window's own code, opened as the kit opens it, driven with real window messages: the wheel over a list left
    on "leave as is" changes nothing and Yes records "leave as is"; a click still changes a pick, and the wheel over
    that list afterwards doesn't undo it."""

    @classmethod
    def setUpClass(cls):
        from pbikit import gates as GT
        root, src, lp, c = contract_of(wheel_model())
        cls.choices = SD.window_rows(c)
        assert [r["field"] for r in cls.choices] == ["Days[Alpha]", "Days[Beta]"], cls.choices
        title = f"pbik wheel test {os.getpid()} {time.time():.0f}"
        got, cls.seen = {}, {}

        def window():
            got["answer"] = GT.windows_dialog(title, "A test window: nothing is approved here.", choices=cls.choices)
        th = threading.Thread(target=window, daemon=True)
        th.start()
        d = _Driver()
        top = d.find(title)
        if not top:
            th.join(5)
            raise unittest.SkipTest("no desktop to open a window on (a service or locked session)")
        alpha, beta = d.combos(top)[:2]
        cls.seen["start"] = (d.selected(alpha[0]), d.selected(beta[0]))
        for delta in (-120, -120, -360, 120, -120, -240, 120, 120, -120):
            d.wheel(alpha, delta)
        cls.seen["alpha after wheel"] = d.selected(alpha[0])
        d.click_item(beta, 2)
        cls.seen["beta after click"] = d.selected(beta[0])
        for delta in (-120, -120, 120, -240):
            d.wheel(beta, delta)
        cls.seen["beta after wheel"] = d.selected(beta[0])
        d.click_yes(top)
        th.join(30)
        cls.answer = got.get("answer")

    def test_the_wheel_over_a_list_left_as_is_changes_nothing(self):
        self.assertEqual(self.seen["start"], (0, 0))
        self.assertEqual(self.seen["alpha after wheel"], 0)

    def test_a_click_still_changes_a_pick_and_the_wheel_doesnt_undo_it(self):
        self.assertEqual(self.seen["beta after click"], 2)
        self.assertEqual(self.seen["beta after wheel"], 2)

    def test_yes_records_leave_as_is_for_the_wheeled_list_and_the_clicked_pick(self):
        self.assertIsInstance(self.answer, tuple, self.answer)
        ans, picked = self.answer
        self.assertEqual(ans, "yes")
        self.assertEqual(picked.get("Days[Alpha]", SD.LEAVE), SD.LEAVE)    # left as is
        self.assertNotIn("Days[Alpha]", picked)                       # (nothing recorded for it)
        beta = next(r for r in self.choices if r["field"] == "Days[Beta]")
        self.assertEqual(picked, {"Days[Beta]": beta["options"][2][0]})


class WheelGuardNames(unittest.TestCase):
    def test_the_guard_names_a_type_windows_has(self):
        from pbikit import gates as GT
        self.assertIn("[Windows.Forms.HandledMouseEventArgs]", GT.DIALOG_PS)
        self.assertNotIn("ComponentModel.HandledMouseEventArgs", GT.DIALOG_PS)


# ---------------------------------------------------------------- 2. columns in use are never counted as unused
def days_with(measures=(), extra_tables=(), hierarchies=(), lay_extra=(), marked=True, cols=None,
              fact_measures=()):
    """A query-loaded day table (marked or not) with two whole-number columns, and a fact on its day."""
    s = Script()
    s.table("Days", cols or [("Day", "dateTime", []), ("Alpha", "int64", []), ("Beta", "int64", [])],
            measures=list(measures), lines=["dataCategory: Time"] if marked else [], hierarchies=hierarchies)
    s.table("Facts", [("Day", "dateTime", []), ("Amount", "decimal", [])],
            measures=[("Total", "SUM ( Facts[Amount] )")] + list(fact_measures))
    for name, cols_, dax in extra_tables:
        s.table(name, cols_, calc=dax)
    s.rel("Facts", "Day", "Days", "Day")
    return s.text(), _layout([("cardVisual", {"Data": ["[Total]"]})] + list(lay_extra))


class ColumnsInUseAreAsked(unittest.TestCase):
    """The review's three misses, and the rule that an unresolvable reference counts as read."""

    def check(self, text, lay, want=("Days[Alpha]",), asks=()):
        """v1.13.21: `want`, the columns in use (the slice keeps them); `asks`, those of them the window asks about (one
        only added up or compared isn't)."""
        from pbikit import synthreads as RD
        root, src, lp, c = contract_of(text, lay)
        read = RD.reads(c, S.layout_refs(lay))
        self.assertEqual(sorted(f"{t}[{x}]" for t, x in read if t == "Days" and x not in ("Day", "Gamma")), sorted(want))
        self.assertEqual(asked(c), sorted(asks))
        self.assertEqual(SD.unread(c), 2 - len(asks))
        return c

    def test_unqualified_inside_filter_on_a_marked_date_table(self):
        self.check(*days_with(fact_measures=[("Y", "CALCULATE ( [Total], FILTER ( Days, [Alpha] = 2024 ) )")]))

    def test_unqualified_inside_filter_on_any_table_with_a_date(self):
        self.check(*days_with(marked=False, fact_measures=[("Y", "COUNTROWS ( FILTER ( Days, [Alpha] = 2024 ) )")]))

    def test_unqualified_inside_iterators_and_nested_row_contexts(self):
        self.check(*days_with(fact_measures=[("Y", "SUMX ( Days, [Alpha] )")]))
        self.check(*days_with(fact_measures=[("Y", "SUMX ( Facts, MAXX ( FILTER ( Days, [Day] = Facts[Day] ), "
                                                   "[Alpha] ) )")]))
        self.check(*days_with(fact_measures=[("Y", "MAXX ( TOPN ( 3, Days, [Alpha] ), 1 )")]))
        self.check(*days_with(fact_measures=[("Y", "VAR t = FILTER ( Days, [Day] > TODAY () ) RETURN "
                                                   "SUMX ( t, [Alpha] )")]))

    def test_unqualified_in_a_calculated_column_reads_its_own_table(self):
        cols = [("Day", "dateTime", []), ("Alpha", "int64", []), ("Beta", "int64", []),
                ("Gamma", "int64", [], "[Alpha] + 1")]
        self.check(*days_with(cols=cols))

    def test_a_copy_of_the_whole_table_used_by_a_visual(self):
        copy = ("Day Copy", [("Day", "dateTime", [], None, "Days[Day]"), ("Alpha", "int64", [], None, "Days[Alpha]"),
                             ("Beta", "int64", [], None, "Days[Beta]")],
                "FILTER ( Days, Days[Day] >= DATE ( 2000, 1, 1 ) )")
        self.check(*days_with(extra_tables=[copy], lay_extra=[("tableEx", {"Values": ["'Day Copy'[Alpha]"]})]),
                   asks=("Days[Alpha]",))

    def test_a_copy_used_by_a_measure_and_a_copy_of_a_copy(self):
        copy = ("Day Copy", [("Day", "dateTime", [], None, "[Day]"), ("Alpha", "int64", [], None, "[Alpha]"),
                             ("Beta", "int64", [], None, "[Beta]")], "Days")
        copy2 = ("Copy Two", [("Day", "dateTime", [], None, "[Day]"), ("Alpha", "int64", [], None, "[Alpha]"),
                              ("Beta", "int64", [], None, "[Beta]")], "CALCULATETABLE ( 'Day Copy' )")
        self.check(*days_with(extra_tables=[copy], fact_measures=[("Y", "MAX ( 'Day Copy'[Alpha] )")]))
        self.check(*days_with(extra_tables=[copy, copy2], fact_measures=[("Y", "MAX ( 'Copy Two'[Alpha] )")]))

    def test_a_renamed_copy_follows_its_lineage(self):
        copy = ("Day Copy", [("Day", "dateTime", [], None, "[Day]"), ("Other", "int64", [], None, "[Other]")],
                'SELECTCOLUMNS ( Days, "Day", Days[Day], "Other", [Beta] )')
        self.check(*days_with(extra_tables=[copy]), want=("Days[Beta]",))       # named in the formula: read

    def test_used_only_by_a_measure_format_formula(self):
        m = ("Shown", "SUM ( Facts[Amount] )", ['formatStringDefinition = IF ( MAX ( Days[Alpha] ) > 1, "0", "0.0" )'])
        self.check(*days_with(fact_measures=[m]))

    def test_used_only_by_a_hierarchy(self):
        self.check(*days_with(hierarchies=[("Day Levels", ["Alpha"])]), asks=("Days[Alpha]",))

    def test_an_unresolvable_reference_counts_as_read(self):
        self.check(*days_with(fact_measures=[("Y", "CALCULATE ( [Total], KEEPFILTERS ( [Alpha] = 2 ) )")]))

    def test_a_measure_of_the_same_name_is_the_measure_not_the_column(self):
        self.check(*days_with(fact_measures=[("Beta", "1"), ("Y", "[Beta] * 2"), ("Z", "MAX ( Days[Alpha] )")]))

    def test_names_decide_nothing(self):
        text, lay = days_with(fact_measures=[("Y", "CALCULATE ( [Total], FILTER ( Days, [Alpha] = 2024 ) )")])
        renamed = text.replace("Alpha", "Year").replace("Beta", "Month")
        self.check(renamed, lay, want=("Days[Year]",))

    def test_the_large_shape_asks_about_the_year_read_unqualified(self):
        text, lay = SH.model("months")
        text = text.replace('measure \'Month Rows\' = COUNTROWS ( \'Month List\' )',
                            'measure \'Month Rows\' = COUNTROWS ( \'Month List\' )\n\n\t\t\t\tmeasure \'Year Count\' = '
                            'COUNTROWS ( FILTER ( \'Month List\', [Year ID] = 2024 ) )')
        lay["visuals"].append(dict(lay["visuals"][0], id="P9-V01", type="slicer",       # v1.13.21: asked because a
                                   bindings={"Values": ["'Month List'[Year ID]"]}))     # slicer shows it
        self.assertIn("Year Count", text)
        root, src, lp, c = contract_of(text, lay)
        self.assertIn("Month List[Year ID]", asked(c))


# ---------------------------------------------------------------- 3. query evidence only when exact
def query_days(steps, cols=(("Zed", "int64"),), marked=True, src_names=None):
    m = 'let Source = Sql.Database("db.example.invalid", "made_up")'
    prev = "Source"
    for k, st in enumerate(steps):
        m += f", S{k} = {st.replace('{prev}', prev)}"
        prev = f"S{k}"
    m += f" in {prev}"
    s = Script()
    spec = [("Day", "dateTime", [])]
    for x, typ in cols:
        extra = [f"sourceColumn: {src_names[x]}"] if src_names and x in src_names else []
        spec.append((x, typ, [], None, src_names[x]) if src_names and x in src_names else (x, typ, []))
    s.table("Days", spec, source=m, lines=["dataCategory: Time"] if marked else [],
            measures=[(f"M {x}", f"SELECTEDVALUE ( Days[{x}] )") for x, _ in cols])    # v1.13.21: grouped, so asked
    return s.text()


def add(name, expr):
    return f'Table.AddColumn({{prev}}, "{name}", each {expr}, Int64.Type)'


class QueryEvidenceOnlyWhenExact(unittest.TestCase):
    def test_exact_parts_are_decided_and_filled(self):
        for expr, part in [("Date.Year([Day])", "year"), ("Date.Month([Day])", "month"),
                           ("Date.QuarterOfYear([Day])", "quarter"), ("Date.Day([Day])", "day"),
                           ("Date.Year([Day]) * 100 + Date.Month([Day])", "yyyymm"),
                           ("Date.Month([Day]) + 100 * Date.Year([Day])", "yyyymm"),
                           ("Date.Year([Day]) * 10000 + Date.Month([Day]) * 100 + Date.Day([Day])", "yyyymmdd"),
                           ('Number.From(Date.ToText([Day], "yyyyMM"))', "yyyymm"),
                           ('Int64.From(Date.ToText([Day], "yyyyMMdd"))', "yyyymmdd"),
                           ("( Date.Year(_[Day]) )", "year")]:
            for marked in (True, False):
                with self.subTest(expr=expr, marked=marked):
                    text = query_days([add("Zed", expr)], marked=marked)
                    root, src, lp, c = contract_of(text, _layout([("cardVisual", {"Data": ["[M Zed]"]})]))
                    r = row(c, "Days[Zed]")
                    self.assertTrue(r["decided"], r)
                    self.assertEqual(r["choice"], part)
                    root, res = run(text, _layout([("cardVisual", {"Data": ["[M Zed]"]})]))
                    self.assertTrue(res["ok"], res["problems"])
                    v = res["values"]["Days"]
                    self.assertEqual(v["Zed"], [SD.value_of(d, part, "int64") for d in v["Day"]])

    def test_anything_else_is_a_hint_and_left_unless_picked(self):
        for expr, part in [("Date.Year([Day]) + 1", "year"), ("Date.Month([Day]) * 100", "month"),
                           ("if Date.Year([Day]) > 2020 then 1 else 0", "year"),
                           ("Date.Year(Date.AddMonths([Day], 6))", "year"),
                           ("Number.From(Date.ToText([Day], \"yyyy\")) - 1", "year"),
                           ("Date.Month([Day]) / Date.Year([Day])", "month")]:
            with self.subTest(expr=expr):
                text = query_days([add("Zed", expr)])
                lay = _layout([("cardVisual", {"Data": ["[M Zed]"]})])
                root, src, lp, c = contract_of(text, lay)
                r = row(c, "Days[Zed]")
                self.assertFalse(r["decided"], r)
                self.assertEqual(r["choice"], SD.LEAVE)
                self.assertEqual(r["hint"]["part"], part)
                self.assertIn("query", r["hint"]["why"])
                self.assertNotIn("Date.", json.dumps(c))               # no query text in the contract
                root, res = run(text, lay)
                v = res["values"]["Days"]
                self.assertTrue(res["ok"], res["problems"])
                self.assertNotEqual(v["Zed"], [SD.value_of(d, part, "int64") for d in v["Day"]])
                root, res = run(text, lay, picker({"Days[Zed]": part}))   # the pick stays the person's
                v = res["values"]["Days"]
                self.assertEqual(v["Zed"], [SD.value_of(d, part, "int64") for d in v["Day"]])

    def test_a_column_changed_by_a_later_step_is_only_a_hint(self):
        for later in ['Table.TransformColumns({prev}, {{"Zed", each _ + 1}})',
                      'Table.ReplaceValue({prev}, 2020, 2021, Replacer.ReplaceValue, {"Zed"})',
                      'Table.RenameColumns({prev}, {{"Zed", "Old"}, {"Other", "Zed"}})']:
            with self.subTest(later=later):
                text = query_days([add("Zed", "Date.Year([Day])"), later])
                root, src, lp, c = contract_of(text, _layout([("cardVisual", {"Data": ["[M Zed]"]})]))
                r = row(c, "Days[Zed]")
                self.assertFalse(r["decided"], r)
                self.assertEqual(r["hint"]["part"], "year")

    def test_the_model_column_is_matched_by_its_source_column_never_its_name(self):
        # the query computes "Zed"; the model's column Zed reads the query's "Other" (and Other reads "Zed")
        text = query_days([add("Zed", "Date.Year([Day])")], cols=(("Zed", "int64"), ("Other", "int64")),
                          src_names={"Zed": "Other", "Other": "Zed"})
        root, src, lp, c = contract_of(text, _layout([("cardVisual", {"Data": ["[M Zed]", "[M Other]"]})]))
        self.assertTrue(row(c, "Days[Other]")["decided"])
        self.assertFalse(row(c, "Days[Zed]")["decided"])

    def test_a_comment_is_not_evidence(self):
        text = query_days(['/* Table.AddColumn(x, "Zed", each Date.Year([Day])) */ {prev}'])
        root, src, lp, c = contract_of(text, _layout([("cardVisual", {"Data": ["[M Zed]"]})]))
        self.assertFalse(row(c, "Days[Zed]")["decided"])

    def test_a_number_sorting_a_month_label_is_a_hint_and_one_sort_value_per_label(self):
        for label in [("Tag", "string", ["sortByColumn: Zed"], 'FORMAT ( [Day], "mmm" )')]:
            s = Script()
            s.table("Days", [("Day", "dateTime", []), ("Zed", "int64", []), label], lines=["dataCategory: Time"],
                    measures=[("M Zed", "MAX ( Days[Zed] )")])
            lay = _layout([("tableEx", {"Values": ["Days[Tag]", "[M Zed]"]})])
            root, src, lp, c = contract_of(s.text(), lay)
            r = row(c, "Days[Zed]")
            self.assertFalse(r["decided"], r)
            self.assertEqual((r["hint"]["part"], r["choice"]), ("month", SD.LEAVE))
            root, res = run(s.text(), lay)
            self.assertTrue(res["ok"], res["problems"])
            v = res["values"]["Days"]
            labels = [d.strftime("%b") for d in v["Day"]]
            self.assertEqual(len(set(zip(labels, v["Zed"]))), len(set(labels)))   # one sort value per label
            self.assertNotEqual(v["Zed"], [d.month for d in v["Day"]])          # not filled as the month
            root, res = run(s.text(), lay, picker({"Days[Zed]": "month"}))
            self.assertEqual(res["values"]["Days"]["Zed"], [d.month for d in res["values"]["Days"]["Day"]])

    def test_a_query_label_sorted_by_a_number_is_a_hint_too(self):
        text = query_days([f'Table.AddColumn({{prev}}, "Tag", each Date.ToText([Day], "MMM"), type text)'],
                          cols=(("Zed", "int64"), ("Tag", "string")))
        text = text.replace("\t\t\t\tcolumn Tag\n\t\t\t\t\tdataType: string\n",
                            "\t\t\t\tcolumn Tag\n\t\t\t\t\tdataType: string\n\t\t\t\t\tsortByColumn: Zed\n")
        self.assertIn("sortByColumn: Zed", text)
        lay = _layout([("tableEx", {"Values": ["Days[Tag]", "[M Zed]"]})])
        root, src, lp, c = contract_of(text, lay)
        self.assertTrue(row(c, "Days[Tag]")["decided"])               # exactly the month's short name
        self.assertFalse(row(c, "Days[Zed]")["decided"])
        root, res = run(text, lay)
        self.assertTrue(res["ok"], res["problems"])
        v = res["values"]["Days"]
        self.assertEqual(v["Tag"], [d.strftime("%b") for d in v["Day"]])
        self.assertEqual(len(set(zip(v["Tag"], v["Zed"]))), len(set(v["Tag"])))


# ---------------------------------------------------------------- 4. DAX's own result types
def typed(expr, table=False):
    s = Script()
    s.table("G", [("K", "int64", []), ("R", "double", [])])
    cc = [] if table else [("C", None, [], expr)]
    s.table("F", [("K", "int64", []), ("N", "int64", []), ("X", "double", []), ("D", "decimal", []),
                  ("T", "string", []), ("When", "dateTime", [])] + cc,
            measures=[("Avg", "AVERAGE ( F[X] )"), ("Txt", '"a" & "b"'),
                      ("Use", "SUM ( F[N] )")])
    if table:
        s.table("H", [("C", None, [], None, "[C]")], calc=f'SELECTCOLUMNS ( F, "C", {expr} )')
    s.rel("F", "K", "G", "K")
    root, src, lp, c = contract_of(s.text(), _layout([("cardVisual", {"Data": ["[Use]"]})]))
    t = "H" if table else "F"
    return c["tables"][t]["columns"]["C"].get("type"), ST.precheck(c), f"{t}[C]"


class DaxResultTypes(unittest.TestCase):
    CASES = [("MOD ( F[X], 1 )", "double"), ("MOD ( F[D], 2 )", "decimal"), ("MOD ( F[N], 2 )", "int64"),
             ("MAX ( F[N], F[X] )", "double"), ("MAX ( F[N], F[D] )", "decimal"), ("MIN ( F[N], F[D] )", "decimal"),
             ("MAX ( F[N], 2 )", "int64"), ("F[N] * F[D]", "decimal"), ("F[N] + F[D]", "decimal"),
             ("F[D] - F[N]", "decimal"), ("F[N] + F[X]", "double"), ("F[D] * F[X]", "decimal"),
             ("F[D] + F[X]", "double"), ("F[D] / F[N]", "decimal"), ("F[N] / F[N]", "double"),
             ("F[D] / F[D]", "double"), ("DIVIDE ( F[D], F[N] )", "decimal"), ("TRUNC ( F[X], 2 )", "double"),
             ("TRUNC ( F[X] )", "int64"), ("CURRENCY ( F[N] )", "decimal"), ("FIRSTNONBLANK ( F[T], 1 )", "string"),
             ("LASTNONBLANK ( F[N], 1 )", "int64"), ("IF ( F[N] > 1, F[N], BLANK () )", "int64"),
             ("IF ( F[N] > 1, F[N], F[D] )", "decimal"), ("SELECTEDVALUE ( F[N], 0 )", "int64"),
             ("COALESCE ( F[N], F[X] )", "double")]

    def test_the_review_cases_and_daxs_rules(self):
        for expr, want in self.CASES:
            for table in (False, True):
                with self.subTest(expr=expr, table=table):
                    typ, pc, where = typed(expr, table)
                    self.assertEqual(typ, want)

    def test_a_branch_that_cant_be_typed_stops_and_names_the_column(self):
        for expr in ["IF ( F[N] > 5, 1, [Avg] )", "IF ( F[N] > 5, [Txt], 1 )",
                     "SWITCH ( TRUE (), F[N] > 2, 1, F[N] > 1, [Avg], 3 )", "SWITCH ( F[N], 1, 2, [Avg] )",
                     "IF ( F[N] > 5, 1, IF ( F[N] > 2, [Avg], BLANK () ) )", "IF ( F[N] > 5, 1, [Avg] ) + 1",
                     "SELECTEDVALUE ( F[N], [Avg] )"]:
            for table in (False, True):
                with self.subTest(expr=expr, table=table):
                    typ, pc, where = typed(expr, table)
                    self.assertIsNone(typ)
                    self.assertFalse(pc["ok"])
                    self.assertIn(where, [p.get("where") for p in pc["problems"]])

    def test_a_typed_branch_beside_blank_still_types(self):
        typ, pc, _ = typed("SWITCH ( TRUE (), F[N] > 2, F[X], BLANK () )")
        self.assertEqual(typ, "double")

    def test_the_run_builds_the_review_cases(self):
        for expr in ("MOD ( F[X], 1 )", "MAX ( F[N], F[X] )"):
            s = Script()
            s.table("F", [("N", "int64", []), ("X", "double", [])], measures=[("Use", "SUM ( H[C] )")])
            s.table("H", [("C", None, [], None, "[C]")], calc=f'SELECTCOLUMNS ( F, "C", {expr} )')
            root, res = run(s.text(), _layout([("cardVisual", {"Data": ["[Use]"]})]))
            self.assertTrue(res["ok"], res["problems"])


# ---------------------------------------------------------------- 5. the renamer catches every number
def hundreds_model():
    s = Script()
    s.table("Stock Lines", [(f"Attr {k}", "int64", []) for k in range(1, 30)] + [("Paid", "decimal", [])],
            measures=[("A", "SUM ( 'Stock Lines'[Paid] ) + 500"), ("B", "SUM ( 'Stock Lines'[Paid] ) * 100"),
                      ("C", "SUM ( 'Stock Lines'[Paid] ) - 200"), ("D", "SUM ( 'Stock Lines'[Paid] ) / 300"),
                      ("E", "SUM ( 'Stock Lines'[Paid] ) + 150.5"), ("F", "SUM ( 'Stock Lines'[Paid] ) + 100.5")])
    s.table("Codes", [("Code", "int64", []), ("Note", "string", [])],
            source=_typed_in([["700", "a"], ["468", "b"], ["2468", "c"]], ["Code", "Note"]))
    return s.text()


class RenamerEveryNumber(unittest.TestCase):
    def setUp(self):
        from pbikit import synthtwin as TW
        self.TW = TW
        root, self.src, lp = folder_with(hundreds_model())
        self.c = S.build_contract(str(self.src), str(root))
        self.text, self.names = TW.twin_of(self.c, str(self.src))

    def test_the_twin_is_clean_and_keeps_the_order(self):
        self.assertEqual(self.TW.verify(self.c, self.text, str(self.src)), {})
        got = [self.names.nums[x] for x in sorted(self.names.nums)]
        self.assertEqual(got, sorted(got))
        for x, v in self.names.nums.items():
            self.assertNotIn(v, self.names.avoid_nums, (x, v))       # never one of the script's own numbers

    def test_a_leaked_multiple_of_100_is_caught(self):
        for n in (500.0, 100.0, 300.0):
            with self.subTest(n=n):
                new = self.names.number(n)
                leaked = re.sub(r"(?<![\d.])" + re.escape(new) + r"(?![\d.])", str(int(n)), self.text, count=1)
                self.assertNotEqual(leaked, self.text)
                self.assertGreaterEqual(self.TW.verify(self.c, leaked, str(self.src)).get("number", 0), 1)

    def test_a_leaked_decimal_is_caught(self):
        new = self.names.number(150.5)
        leaked = self.text.replace(f"+ {new}", "+ 150.5", 1)
        self.assertNotEqual(leaked, self.text)
        self.assertEqual(self.TW.verify(self.c, leaked, str(self.src)).get("number"), 1)

    def test_labels_and_typed_numbers_raise_no_false_alarm(self):
        for v in list(self.names.brackets.values()) + list(self.names.tables.values()):
            self.assertNotIn(float(v.split()[-1]), self.names.avoid_nums, v)
        s = Script()                                   # a script whose literals are the old neutral numbers
        s.table("Lines", [("Paid", "decimal", [])],
                measures=[("A", "SUM ( Lines[Paid] ) + 100"), ("B", "SUM ( Lines[Paid] ) + 50"),
                          ("C", "SUM ( Lines[Paid] ) + 200"), ("D", "SUM ( Lines[Paid] ) + 532")])
        s.table("Codes", [("Code", "int64", [])], source=_typed_in([["500"], ["2500"]], ["Code"]))
        root, src, lp = folder_with(s.text())
        c = S.build_contract(str(src), str(root))
        text, names = self.TW.twin_of(c, str(src))
        self.assertEqual(self.TW.verify(c, text, str(src)), {})



class LargeModelUnqualifiedYear(unittest.TestCase):
    """The large acceptance model's v1.13.20 measure reads the month table's Year through FILTER's row context alone
    (no other table's Year, nothing unresolved)."""

    def test_the_measure_alone_reads_month_list_year(self):
        import importlib.util
        from pbikit import synthreads as RD
        spec = importlib.util.spec_from_file_location("acc20", HERE / "synth_11315" / "acceptance.py")
        acc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(acc)
        text, lay = acc.large()
        _, _, _, c = contract_of(text, lay)
        expr = c["tables"]["Month Facts"]["measures"]["Months Of 2024"]["expression"]
        r = RD.Reader(c)
        r.expr(expr)
        self.assertEqual(r.unresolved, 0)
        self.assertEqual(sorted(x for x in r.read if x[1] == "Year"), [("Month List", "Year")])

if __name__ == "__main__":
    unittest.main(verbosity=1)
