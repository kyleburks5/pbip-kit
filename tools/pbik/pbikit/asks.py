"""Show, don't ask (v1.13): what the kit read first, the question cap, and model notes from repeated corrections.

    pbik start context                     what I read before planning (model notes, requirements, references, the
                                           model's own descriptions), in plain lines
    pbik ask --q "<question>" --default "<answer>" [--q ... --default ...]
                                           ask a batch of questions; refused past the cap (below)
    pbik ask answer <n> "<text>" | pbik ask best
                                           record an answer; "use your best judgement" takes every default
    pbik notes correction "<text>" [--model M]
                                           record a correction the person made; the second time the same
                                           correction is made on a model, it offers to add it to the model's notes
    pbik notes add "<text>" [--model M]    the model owner approves it in a window, then it goes in the notes

The cap is enforced here, not only written down: no question before the plan picture, except one ("What's this report
for?") when the project is completely empty; at most 2 questions in all, each with a default; questions go out in one
batch. design/asks.json records them (no data values).
"""
import datetime, json, os, pathlib, re

from . import layers as LY

MAX_QUESTIONS = 2
EMPTY_QUESTION = "What's this report for?"


class AskError(Exception):
    pass


def asks_file(root="."):
    return pathlib.Path(root) / "design" / "asks.json"


def read(root="."):
    try:
        return json.loads(asks_file(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"questions": []}


def write(root, doc):
    asks_file(root).parent.mkdir(parents=True, exist_ok=True)
    asks_file(root).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def picture_shown(root="."):
    from . import status as ST
    st = ST.read(root)
    return "plan" in (st.get("done") or []) or bool(list((pathlib.Path(root) / "design" / "plan").glob("*.png")))


def ask(root, pairs, empty=None):
    """pairs [(question, default)] as one batch. Returns the numbered lines to put to the person."""
    root = pathlib.Path(root)
    doc = read(root)
    pairs = [(q.strip(), (d or "").strip()) for q, d in pairs if q and q.strip()]
    if not pairs:
        raise AskError("no question given")
    if any(not d for _, d in pairs):
        raise AskError("every question needs a default (the answer you'll use if they say 'use your best judgement')")
    asked = doc["questions"]
    if not picture_shown(root):
        if empty is None:
            from . import projects as PJ
            empty = PJ.detect_route(root)["empty"]
        only = len(pairs) == 1 and pairs[0][0].rstrip("?").lower() == EMPTY_QUESTION.rstrip("?").lower()
        if not (empty and only and not asked):
            raise AskError("not before the plan picture: put your assumptions in the plan (Key choices) and let the "
                           f"picture show them. The only question allowed first is \"{EMPTY_QUESTION}\", once, for an "
                           "empty project")
    if len(asked) + len(pairs) > MAX_QUESTIONS:
        left = MAX_QUESTIONS - len(asked)
        raise AskError(f"at most {MAX_QUESTIONS} questions in all ({len(asked)} asked): "
                       + (f"ask at most {left} more, in one batch" if left > 0 else "use the defaults and say so in "
                          "the plan's Key choices"))
    batch = (max((q.get("batch", 0) for q in asked), default=0)) + 1
    now = datetime.datetime.now().isoformat(timespec="seconds")
    for q, d in pairs:
        asked.append({"n": len(asked) + 1, "question": q, "default": d, "batch": batch, "asked": now, "answer": None})
    write(root, doc)
    return [f"{x['n']}. {x['question']} (if you're not sure: {x['default']})" for x in asked if x["batch"] == batch] + \
        ["Or say 'use your best judgement' and I'll take the answers in brackets."]


def answer(root, n, text):
    doc = read(root)
    for q in doc["questions"]:
        if q["n"] == int(n):
            q["answer"] = text
            write(root, doc)
            return q
    raise AskError(f"there is no question {n}")


def best(root):
    """'Use your best judgement': every open question takes its default."""
    doc = read(root)
    took = []
    for q in doc["questions"]:
        if q["answer"] is None:
            q["answer"], q["byDefault"] = q["default"], True
            took.append(q)
    write(root, doc)
    return took


# ---------------------------------------------------------------- read everything first
def context(root="."):
    """Plain lines: what the kit read before planning, in the order it uses them."""
    from . import packs as PK, start as SS, intake as IN
    root = pathlib.Path(root)
    lines = []
    notes = model_notes_files(root)
    lines.append("Model notes: " + (", ".join(f.parent.name for f in notes) if notes else "none for this model"))
    brd = root / "design" / "reference" / "brd.md"
    ins = SS.detect(root)
    reqs = ins["requirements"] + (["the requirements file"] if brd.exists() else [])
    lines.append("Requirements: " + (", ".join(reqs) if reqs else "none (that's fine)"))
    lines.append("References: " + (", ".join(n for _, n in ins["inputs"]) if ins["inputs"] else "none"))
    desc = model_descriptions(root)
    lines.append(f"Model descriptions: {len(desc)} table, column or measure description(s)" if desc else
                 "Model descriptions: none")
    lines.append("Then the kit's defaults for everything not covered above.")
    return lines


def model_names(root="."):
    from . import dataclass_ as DC
    names = set()
    d = DC.read_project(root)
    if (d.get("pack") or {}).get("name"):
        names.add(d["pack"]["name"])
    c = pathlib.Path(root) / "design" / "specs" / "contract.json"
    try:
        names.add(json.loads(c.read_text(encoding="utf-8"))["model"])
    except (OSError, ValueError, KeyError):
        pass
    for sm in pathlib.Path(root).glob("*.SemanticModel"):
        names.add(sm.name[:-len(".SemanticModel")])
    return sorted(names)


def model_notes_files(root=".", model=None):
    """model-notes.md for the project's model(s), in the pack folders (the layer's packs are one)."""
    from . import packs as PK
    want = {model.lower()} if model else {n.lower() for n in model_names(root)}
    out = []
    for folder, _team in PK.pack_folders(root):
        for f in sorted(folder.glob("*/model-notes.md")) if folder.is_dir() else []:
            if f.parent.name.lower() in want:
                out.append(f)
    local = pathlib.Path(root) / "design" / "model-notes.md"
    if local.exists():
        out.append(local)
    return out


DESC_RE = re.compile(r"^\s*///\s*(.+)$|^\s*description:\s*(.+)$", re.M)


def model_descriptions(root="."):
    out = []
    for t in sorted(pathlib.Path(root).glob("*.SemanticModel/definition/tables/*.tmdl")) + \
            sorted((pathlib.Path(root) / "Model").rglob("*.tmdl")):
        try:
            out += [a or b for a, b in DESC_RE.findall(t.read_text(encoding="utf-8"))]
        except OSError:
            continue
    return out


# ---------------------------------------------------------------- repeated corrections -> model notes
def corrections_file():
    return pathlib.Path(os.environ.get("PBIK_HOME") or pathlib.Path.home() / ".pbik") / "corrections.json"


def _norm(text):
    return re.sub(r"[^a-z0-9 ]+", "", re.sub(r"\s+", " ", text.lower())).strip()


def correction(root, text, model=None):
    """Record a correction; returns the offer line when the same correction on this model is made the second time."""
    model = model or (model_names(root) or ["this model"])[0]
    f = corrections_file()
    try:
        doc = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {}
    key = _norm(text)
    entry = doc.setdefault(model, {}).setdefault(key, {"text": text, "count": 0, "offered": False})
    entry["count"] += 1
    offer = None
    if entry["count"] >= 2 and not entry["offered"]:
        entry["offered"] = True
        offer = (f"You've made this correction on {model} before. Shall I add it to {model}'s model notes, so every "
                 "new report on it starts right? (The model's owner approves it in a window.)")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return offer


def notes_target(root, model):
    files = model_notes_files(root, model)
    if files and files[0].parent.name.lower() == model.lower():
        return files[0]
    lp = LY.pack_folder()
    if lp:
        return lp / model / "model-notes.md"
    return pathlib.Path(root) / "design" / "model-notes.md"


def add_note(root, model, text, by):
    f = notes_target(root, model)
    f.parent.mkdir(parents=True, exist_ok=True)
    head = f.read_text(encoding="utf-8").rstrip() + "\n" if f.exists() else f"# {model}: model notes\n\n"
    day = datetime.date.today().isoformat()
    f.write_text(head + f"- {text.strip()} (added {day}, approved by {by})\n", encoding="utf-8")
    return f
