"""The made-up model behind the fidelity golden: an invented subscription service, written as a model script.

    python tools/regression/cases/fidelity-dashboard/make_model.py        writes model.tmdl beside this file

Nothing in it is real. It has what the golden wireframe shows: plans with cohorts, four filters and two more in the
hidden panel, a calendar with a "years back" number for the range slider, and three rates that compare a status with a
word or a flag.
"""
import pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3] / "tools" / "pbik" / "tests" / "synth_11311"))
import fixtures as FX  # noqa: E402

PCT, PTS = ["formatString: 0.0%"], ['formatString: +0.0%;-0.0%;0.0%']
METRICS = [("Renewal Rate", "Renewals", 'Renewals[Outcome] = "Renewed"', 0.72),
           ("On-time Delivery", "Deliveries", "Deliveries[On Time Flag] = 1", 0.78),
           ("Tickets Solved in a Day", "Tickets", 'Tickets[Solved In] = "One day"', 0.7)]


def change(m):
    return (f"VAR _y = MAX ( 'Calendar'[Year] ) VAR _now = CALCULATE ( [{m}], ALL ( 'Calendar' ), 'Calendar'[Year] = _y ) "
            f"VAR _was = CALCULATE ( [{m}], ALL ( 'Calendar' ), 'Calendar'[Year] = _y - 1 ) "
            "RETURN IF ( ISBLANK ( _was ) || ISBLANK ( _now ), BLANK (), _now - _was )")


def script():
    s = FX.Script("Made Up Subscriptions")
    key = lambda n: (n, "int64", ["isHidden"])                                      # noqa: E731
    s.table("Calendar", [("Date", "dateTime", ["isKey", "formatString: Short Date"]), ("Year", "int64", ["formatString: 0"]),
                         ("Month", "dateTime", ["formatString: mmm yyyy"], "DATE ( YEAR ( 'Calendar'[Date] ), MONTH ( 'Calendar'[Date] ), 1 )"),
                         ("Years Back", "int64", ["formatString: 0"], "YEAR ( MAX ( 'Calendar'[Date] ) ) - 'Calendar'[Year] + 1")],
            lines=["dataCategory: Time"])
    s.table("Plan", [key("Plan Key"), ("Plan Type", "string", []), ("Cohort", "string", [])])
    for t in ("Region", "Channel", "Payment Type", "Sign-up Source", "Box Size"):
        s.table(t, [key(t + " Key"), (t, "string", [])])
    dims = ["Plan", "Region", "Channel", "Payment Type", "Sign-up Source", "Box Size"]
    extra = {"Renewals": ("Outcome", "string"), "Deliveries": ("On Time Flag", "int64"), "Tickets": ("Solved In", "string")}
    for m, f, test, bench in METRICS:
        ms = [(m, f"DIVIDE ( CALCULATE ( COUNTROWS ( '{f}' ), {test} ), COUNTROWS ( '{f}' ) )", PCT),
              (f"{m} Change", change(m), PTS), (f"{m} Benchmark", f"{bench}", PCT)]
        if f == "Renewals":
            ms += [(f"{m} {y}", f"CALCULATE ( [{m}], ALL ( 'Calendar' ), 'Calendar'[Year] = {y} )", PCT) for y in range(2021, 2026)]
            ms += [(f"{m} YoY", f"VAR _was = [{m} 2024] RETURN IF ( ISBLANK ( _was ), BLANK (), [{m} 2025] - _was )", PTS)]
        s.table(f, [("Date", "dateTime", ["formatString: Short Date"])] + [key(d + " Key") for d in dims] + [(*extra[f], [])], measures=ms)
        s.rel(f, "Date", "Calendar", "Date")
        for d in dims:
            s.rel(f, d + " Key", d, d + " Key")
    return s.text()


if __name__ == "__main__":
    (HERE / "model.tmdl").write_text(script(), encoding="utf-8", newline="\n")
    print("model.tmdl written")
