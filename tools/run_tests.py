"""Run the kit test suites, then (with --regression) the golden builds.

    python tools/run_tests.py                 every suite in the master kit; in a report project (a copy of the kit with
                                              a *.pbip or design/specs/layout.json) only the suites related to the files
                                              changed since the last commit (fast mode)
    python tools/run_tests.py --all           every suite, wherever it runs
    python tools/run_tests.py --changed       fast mode, even in the master kit
    python tools/run_tests.py --regression    every suite, then tools/regression/regress.py

Suites: pbik, synth, bind and live (synthetic to live and back), layout (KPI cards, layout fidelity, pattern choices), patterns
(Patterns builder), wireframe, design (/theme, /plan from a reference), kit (Copilot files, doctor.ps1, lessons).
Exit 1 if any suite fails. Run it after every pbik change; run --regression also after every Desktop update
(README "Regression suite").
"""
import argparse, fnmatch, os, pathlib, re, subprocess, sys, tempfile, time

# v1.12.3: every suite runs with its own pbik home, never this machine's settings (target Desktop, preview visuals)
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))
# v1.13.2: no test ever waits for a person: person-only prompts refuse, and every suite's stdin is empty
os.environ["PBIK_NO_PROMPT"] = "1"
# v1.13.23: nor sees this machine's own Desktop windows (the safety gate would rightly stop for one); a test that needs
# a window makes one up
os.environ.setdefault("PBIK_DESKTOP_PIDS", "")
# v1.12.6: nor this machine's kit.local.json. The core suites run on the core alone (no layer); the active layer's
# own suites run with it (PBIK_LAYER set by the caller wins, e.g. the layers suite's tests).
_KIT = pathlib.Path(__file__).resolve().parents[1]
ACTIVE_LAYER = os.environ.get("PBIK_LAYER")
if ACTIVE_LAYER is None:
    try:
        import json as _json
        ACTIVE_LAYER = str(_json.loads((_KIT / "kit.local.json").read_text(encoding="utf-8")).get("layer") or "none")
    except (OSError, ValueError):
        ACTIVE_LAYER = "none"
os.environ["PBIK_LAYER"] = ACTIVE_LAYER                       # read by layer_suites() below

KIT = pathlib.Path(__file__).resolve().parents[1]
SUITES = [("pbik", "tools/pbik/tests/test_pbik.py"), ("synth", "tools/pbik/tests/test_synth.py"),
          ("bind", "tools/pbik/tests/test_bind.py"), ("live", "tools/pbik/tests/test_live.py"),
          ("layout", "tools/pbik/tests/test_layout_rules.py"),
          ("harvest", "tools/pbik/tests/test_harvestclean.py"),
          ("phase1", "tools/pbik/tests/test_phase1.py"), ("v17", "tools/pbik/tests/test_v17.py"),
          ("v111", "tools/pbik/tests/test_v111.py"), ("v112", "tools/pbik/tests/test_v112.py"),
          ("walkthrough", "tools/pbik/tests/test_walkthrough.py"), ("udf", "tools/pbik/tests/test_udf.py"),
          ("patterns", "tools/patterns/test_patterns.py"),
          ("wireframe", "design/scripts/test_wireframe.py"), ("design", "design/scripts/test_design.py"),
          ("layers", "tools/pbik/tests/test_layers.py"), ("v113", "tools/pbik/tests/test_v113.py"),
          ("v1131", "tools/pbik/tests/test_v1131.py"), ("v1132", "tools/pbik/tests/test_v1132.py"),
          ("v1133", "tools/pbik/tests/test_v1133.py"), ("v1134", "tools/pbik/tests/test_v1134.py"),
          ("v1135", "tools/pbik/tests/test_v1135.py"), ("v1136", "tools/pbik/tests/test_v1136.py"),
          ("v1137", "tools/pbik/tests/test_v1137.py"),
          ("v1139", "tools/pbik/tests/test_v1139.py"), ("v11311", "tools/pbik/tests/test_v11311.py"),
          ("v11312", "tools/pbik/tests/test_v11312.py"), ("v11313", "tools/pbik/tests/test_v11313.py"),
          ("v11314", "tools/pbik/tests/test_v11314.py"),
          ("v11315", "tools/pbik/tests/test_v11315.py"), ("v11316", "tools/pbik/tests/test_v11316.py"),
          ("v11317", "tools/pbik/tests/test_v11317.py"),
          ("v11318", "tools/pbik/tests/test_v11318.py"),
          ("v11319", "tools/pbik/tests/test_v11319.py"),
          ("v11320", "tools/pbik/tests/test_v11320.py"),
          ("v11321", "tools/pbik/tests/test_v11321.py"),
          ("v11322", "tools/pbik/tests/test_v11322.py"),
          ("v11323", "tools/pbik/tests/test_v11323.py"),
          ("deskgate", "tools/pbik/tests/test_deskgate.py"),
          ("gatetime", "tools/pbik/tests/test_deskgate_timing.py"),
          ("encoding", "tools/pbik/tests/test_encoding.py"),
          ("kit", "tools/tests/test_kit.py")]


def layer_suites(root=KIT):
    """v1.12.6: the active layer's own tests (layers/<name>/tests/test_*.py), run only while that layer is active."""
    sys.path.insert(0, str(root / "tools" / "pbik"))
    try:
        from pbikit import layers
        return [(f"layer:{f.stem[5:]}", f.relative_to(root).as_posix()) for f in layers.test_files(root=root)]
    except Exception:                  # noqa: BLE001  a broken layer: the layers suite and doctor say why
        return []


SUITES += layer_suites()
os.environ["PBIK_LAYER"] = "none"                             # every core suite: the core alone
ALL = [n for n, _ in SUITES]
PBIK_CORE = ["pbik", "synth", "bind", "live", "layout", "phase1", "v17", "v111", "v112", "walkthrough", "udf", "v1132"]
# a changed path (glob; the first match wins) -> the suites that test it
RELATED = [("tools/run_tests.py", ALL),
           ("tools/pbik/tests/test_pbik.py", ["pbik"]), ("tools/pbik/tests/test_synth.py", ["synth"]),
           ("tools/pbik/tests/test_bind.py", ["bind"]), ("tools/pbik/tests/bind_sample.py", ["bind", "layout"]),
           ("tools/pbik/tests/test_layout_rules.py", ["layout"]), ("tools/pbik/tests/test_phase1.py", ["phase1"]),
           ("tools/pbik/tests/big_model.py", ["phase1", "v17"]), ("tools/pbik/tests/test_v17.py", ["v17"]), ("tools/pbik/tests/test_v111.py", ["v111"]),
           ("tools/pbik/tests/test_v112.py", ["v112"]), ("tools/appvisuals/*", ["v111", "v112"]),
           ("tools/pbik/pbikit/appvisual.py", ["v111", "v112", "pbik"]), ("tools/pbik/pbikit/apptools.py", ["v111"]),
           ("tools/pbik/tests/test_walkthrough.py", ["walkthrough"]),
           ("tools/pbik/tests/test_udf.py", ["udf"]), ("tools/pbik/pbikit/udf.py", ["udf", "bind", "pbik"]),
           ("design/udf/*", ["udf"]),
           ("tools/pbik/pbikit/status.py", ["v17"]), ("tools/pbik/pbikit/start.py", ["v17"]),
           ("tools/pbik/pbikit/plan.py", ["v17", "wireframe"]), ("tools/pbik/pbikit/score.py", ["v17", "v11323"]),
           ("tools/pbik/pbikit/history.py", ["v17"]), ("tools/pbik/pbikit/fromreport.py", ["v17", "layout"]),
           ("tools/pbik/tests/test_v11323.py", ["v11323"]),
           ("tools/pbik/pbikit/wire*.py", ["v11323", "wireframe"]), ("design/scripts/edge_page.py", ["v11323", "wireframe", "patterns"]),
           ("tools/pbik/pbikit/fidelity.py", ["v11323"]), ("tools/pbik/pbikit/reviewloop.py", ["v11323", "pbik"]),
           ("tools/pbik/pbikit/houserules.py", ["v11323", "layers"]), ("design/rules/*", ["v11323", "layers"]),
           ("tools/pbik/pbikit/leftovers.py", ["v11323", "pbik"]),
           ("tools/pbik/pbikit/deskgate.py", PBIK_CORE + ["v1131", "v1134", "v11319", "v11320", "v11321", "v11323", "deskgate", "gatetime"]),
           ("tools/pbik/pbikit/wholestep.py", ["deskgate", "gatetime", "v11323"]), ("tools/pbik/tests/test_deskgate_timing.py", ["gatetime"]),
           ("tools/pbik/tests/test_deskgate.py", ["deskgate"]),
           ("tools/pbik/pbikit/desktop.py", ["deskgate", "gatetime", "v11323", "v1134", "v11320", "v11321", "pbik"]),
           ("tools/pbik/pbikit/cli.py", PBIK_CORE), ("tools/export_check.py", ["v17", "kit"]),
           ("docs/layouts/starters/*", ["v17", "kit"]),
           ("tools/pbik/pbikit/summary.py", ["phase1"]), ("tools/pbik/pbikit/projectinit.py", ["phase1", "v17"]),
           ("tools/pbik/tests/test_live.py", ["live"]), ("tools/pbik/pbikit/gates.py", ["phase1", "v17", "live", "v11318", "v11319", "v11320"]), ("tools/pbik/pbikit/intake.py", ["phase1"]),
           ("tools/pbik/pbikit/rules.py", ["phase1", "synth"]), ("tools/pbik/pbikit/picker.py", ["phase1", "bind"]),
           ("tools/pbik/pbikit/steps.py", ["phase1", "live"]), ("tools/pbik/rules/*", ["phase1", "synth"]),
           ("tools/usage.py", ["phase1"]), ("tools/hooks/*", ["phase1", "v17", "v1132", "v11321", "v11322"]), (".vscode/*", ["phase1", "kit"]),
           ("docs/PLAIN-WORDS.md", ["phase1", "v17", "kit"]), ("tools/pbik/tests/synth_sample/*", ["synth", "bind"]),
           ("tools/pbik/pbikit/synth*.py", ["synth", "bind", "v1135", "v1136", "v1137", "v1139", "v11315", "v11316",
                                            "v11317", "v11318", "v11319", "v11320", "v11321", "v11322", "v11323"]), ("tools/pbik/pbikit/packs.py", ["synth", "v1135", "v11317"]),
           ("tools/pbik/pbikit/daxeval.py", ["v1135", "v1136", "v1137", "v1139", "synth"]), ("tools/pbik/pbikit/enginedeps.*", ["v1137", "v1136", "v1139"]), ("tools/pbik/tests/test_v1135.py", ["v1135", "v1136"]),
           ("tools/pbik/tests/test_v1136.py", ["v1136", "v1137"]), ("tools/pbik/tests/test_v1137.py", ["v1137"]), ("tools/pbik/tests/test_v1139.py", ["v1139"]),
           ("tools/pbik/tests/synth_1139/*", ["v1139"]),
           ("tools/pbik/tests/synth_whole/*", ["v1135", "v1136", "v1137"]), ("tools/pbik/tests/synth_zoo/*", ["v1137"]), ("tools/pbik/pbikit/tmdl.py", ["v1135", "v11319", "v11320"]),
           ("tools/pbik/pbikit/bind*.py", ["bind", "live", "v11322"]), ("tools/pbik/pbikit/filtertypes.py", ["bind", "pbik"]),
           ("tools/pbik/pbikit/dataclass_.py", ["synth", "bind", "layout"]),
           ("tools/pbik/pbikit/kpicards.py", ["layout", "pbik"]),
           ("tools/pbik/pbikit/layers.py", ["layers", "kit"]), ("tools/pbik/pbikit/core.py", ["layers", "kit"]),
           ("tools/pbik/tests/test_layers.py", ["layers"]), ("tools/pbik/tests/test_v113.py", ["v113"]),
           ("tools/pbik/tests/test_v1132.py", ["v1132"]), ("tools/pbik/tests/test_v1133.py", ["v1133"]),
           ("tools/pbik/tests/test_v1134.py", ["v1134"]), ("tools/pbik/pbikit/agenthook.py", ["v1134", "v1132"]),
           ("tools/pbik/pbikit/handpolish.py", ["v1133", "pbik"]), ("tools/pbik/pbikit/knownnumber.py", ["v1133", "v113", "v11322"]), ("tools/hooks/*", ["v1132", "phase1", "v17"]),
           ("tools/pbik/pbikit/setup.py", ["v113"]), ("tools/pbik/pbikit/updates.py", ["v113"]),
           ("tools/pbik/pbikit/projects.py", ["v113"]), ("tools/pbik/pbikit/selfhelp.py", ["v113"]),
           ("tools/pbik/pbikit/asks.py", ["v113"]), ("tools/pbik/pbikit/knownnumber.py", ["v113"]),
           ("tools/pbik/pbikit/versioning.py", ["v113"]), ("docs/guides/*", ["v113", "kit"]),
           ("layers/*", ["layers", "kit"] + [n for n, _ in SUITES if n.startswith("layer:")]),
           ("core-manifest.json", ["kit"]), ("tools/pbik/pbikit/harvestclean.py", ["harvest", "pbik"]),
           ("tools/pbik/tests/test_harvestclean.py", ["harvest"]), ("tools/pbik/pbikit/namenew.py", ["pbik"]),
           ("tools/pbik/tests/test_v11316.py", ["v11316"]), ("tools/pbik/tests/test_v11317.py", ["v11317"]),
           ("tools/pbik/tests/test_v11318.py", ["v11318"]),
           ("tools/pbik/tests/test_v11319.py", ["v11319"]), ("tools/pbik/tests/synth_11319/*", ["v11319", "v11320"]),
           ("tools/pbik/tests/test_v11320.py", ["v11320"]),
           ("tools/pbik/tests/test_v11321.py", ["v11321"]), ("tools/pbik/tests/synth_11321/*", ["v11321", "v11322"]),
           ("tools/pbik/tests/test_v11322.py", ["v11322"]), ("tools/pbik/tests/synth_11322/*", ["v11322", "v11315"]),
           ("tools/pbik/pbikit/kitmeasures.py", ["v11322"]), ("tools/pbik/pbikit/projectinit.py", ["v11322", "v113"]),
           ("tools/pbik/tests/synth_11315/*", ["v11315", "v11316", "v11319", "v11320", "v11321", "v11322"]),
           ("tools/pbik/*", PBIK_CORE + ["patterns", "wireframe", "design"]),
           ("tools/patterns/*", ["patterns"]), ("tools/fixtures/*", ["pbik", "patterns"]),
           ("tools/regression/*", []),
           ("design/scripts/pattern_choices.py", ["layout"]), ("design/scripts/card_space.py", ["layout"]),
           ("design/scripts/ref_layout.py", ["design", "layout"]),
           ("design/scripts/*", ["wireframe", "design", "layout"]),
           ("design/templates/*", ["pbik", "patterns", "layout"]),
           ("design/themes/*", ["design", "wireframe", "kit"]),
           ("docs/patterns/*", ["kit", "layout"]),
           ("*", ["kit"])]


def is_project(root=KIT):
    """A report project (a copy of the kit with a report or a layout), not the master kit."""
    return bool(list(root.glob("*.pbip"))) or (root / "design" / "specs" / "layout.json").exists()


def changed_files(root=KIT):
    """Paths changed since the last commit (staged, unstaged, untracked), or None without git."""
    try:
        r = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=root, capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
    except OSError:
        return None
    if r.returncode:
        return None
    return [ln[3:].strip().strip('"').split(" -> ")[-1] for ln in r.stdout.splitlines() if ln.strip()]


def related(paths):
    """The suites (in SUITES order) related to the changed paths."""
    want = set()
    for p in paths:
        p = p.replace("\\", "/")
        for pat, suites in RELATED:
            if fnmatch.fnmatch(p, pat):
                want.update(suites)
                break
    return [n for n in ALL if n in want]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--regression", action="store_true", help="every suite, then the golden builds")
    ap.add_argument("--all", action="store_true", help="every suite (the default in the master kit)")
    ap.add_argument("--changed", action="store_true", help="only suites related to changed files (default in a project)")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")    # a failing suite's output may hold characters the console lacks
    names = ALL
    if not (a.all or a.regression) and (a.changed or is_project()):
        files = changed_files()
        if files is None:
            print("fast mode: git not available, running every suite")
        else:
            names = related(files)
            skipped = [n for n in ALL if n not in names]
            print(f"fast mode: {len(files)} changed file(s) -> {', '.join(names) or 'no suites'}"
                  + (f" (skipped {', '.join(skipped)}; --all runs them)" if skipped else ""))
    runs = [(name, [sys.executable, str(KIT / f)]) for name, f in SUITES if name in names]
    if a.regression:
        runs.append(("regression", [sys.executable, str(KIT / "tools" / "regression" / "regress.py")]))
    if not runs:
        print("nothing to run")
        return 0
    failed, skipped_all = [], []
    for name, cmd in runs:
        r = run_suite(name, cmd)
        print(r["lines"][0] if r["lines"] else name)
        for x in r["lines"][1:]:
            print(x)
        skipped_all += [(name, s) for s in r["skips"]]
        if not r["ok"]:
            failed.append(name)
    print(f"\n{len(runs) - len(failed)} of {len(runs)} suite(s) passed" + (f"; failed: {', '.join(failed)}" if failed else "")
          + f"; {len(skipped_all)} test(s) skipped" + (" (each named above with its reason)" if skipped_all else ""))
    return 1 if failed else 0


SKIP_RE = re.compile(r"\.\.\. skipped (['\"])(.*)\1\s*$")
TEST_RE = re.compile(r"^(test\w*) \(([\w.]+)\)")


def skips(lines):
    """v1.13.17: [(test, class, reason)] for every skipped test in a suite's verbose (-v) output. A test with a
    docstring prints its id on one line and "... skipped 'reason'" on the next."""
    out, last = [], None
    for x in lines:
        m = TEST_RE.match(x)
        if m:
            parts = m.group(2).split(".")
            if len(parts) > 1 and parts[-1] == m.group(1):      # Python 3.11+: (module.Class.test_name)
                parts = parts[:-1]
            last = (m.group(1), parts[-1])
        s = SKIP_RE.search(x)
        if s and last:
            out.append((last[0], last[1], s.group(2)))
            last = None
    return out


def run_suite(name, cmd):
    """Run one suite: {ok, skips, lines}. The first line is the suite's result; then one line per skipped test with
    its reason (v1.13.17), and the last 40 lines of a failing suite's output."""
    t = time.time()
    if name != "regression" and str(cmd[-1]).endswith(".py"):
        cmd = list(cmd) + ["-v"]                          # unittest's verbose output names each skip and its reason
    env = {**os.environ, "PBIK_LAYER": ACTIVE_LAYER} if name.startswith("layer:") else None
    r = subprocess.run(cmd, cwd=KIT, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                       stdin=subprocess.DEVNULL)
    out = (r.stdout + r.stderr).strip().splitlines()
    tail = [x for x in out if x.startswith(("Ran ", "OK", "FAILED", "ok ", "FAIL ")) or "case(s) pass" in x]
    sk = skips(out)
    lines = [f"{'ok  ' if r.returncode == 0 else 'FAIL'} {name:11} {time.time() - t:5.0f}s  {' | '.join(tail[-3:])}"]
    lines += [f"     skipped: {test} ({cls}): {why}" for test, cls, why in sk]
    if r.returncode:
        lines += ["     " + x for x in out[-40:]]
    return {"ok": r.returncode == 0, "skips": sk, "lines": lines}


if __name__ == "__main__":
    sys.exit(main())
