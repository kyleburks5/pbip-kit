"""Made-up rows for the radial-clock harness scenarios (no real airports, airlines or places).
day:     one dial: departures by scheduled hour (a morning peak at 7 AM) and an average delay that builds through the
         afternoon to its worst at 7 PM, the way a busy day's delays snowball.
faceoff: two dials (AAA · Site A and BBB · Site B) with different peaks, for the split opening.
Run it to rewrite day.json and faceoff.json; the numbers are fixed (no randomness), so the goldens stay stable."""
import json, math, pathlib

HERE = pathlib.Path(__file__).parent


def label(h):
    return f"{(h % 12) or 12} {'AM' if h < 12 else 'PM'}"


def bump(h, at, width, height):
    return height * math.exp(-((h - at) / width) ** 2)


def departures(h, morning, evening):
    if 1 <= h <= 4:                                # the overnight gap: no departures
        return 0
    return round(200 + bump(h, morning, 2.2, 1900) + bump(h, evening, 3.0, 1300) + bump(h, 12, 4, 600))


def delay(h, worst, top):
    if 1 <= h <= 4:
        return 0
    base = 4 + max(0.0, h - 5) * 1.6               # delays build through the day
    return round(min(top, base + bump(h, worst, 2.0, top * 0.45)), 1)


day = [{"Hour": h, "HourLabel": label(h), "Departures": departures(h, 7, 17), "Delay": delay(h, 19, 42)}
       for h in range(24)]
faceoff = [{"Hour": h, "HourLabel": label(h),
            "Departures": departures(h, 8, 18), "Delay": delay(h, 19, 52),
            "Departures2": departures(h, 6, 17), "Delay2": delay(h, 18, 60),
            "Label": "AAA · Site A", "Label2": "BBB · Site B"} for h in range(24)]

if __name__ == "__main__":
    for name, rows in (("day", day), ("faceoff", faceoff)):
        (HERE / f"{name}.json").write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
        print(name, len(rows), "rows")
