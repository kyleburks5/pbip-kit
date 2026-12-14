r"""What a shell command does to files (v1.13.21, KF-18): the paths it would move, rename, delete or write.

    changes(command, cwd, powershell=False)      [Change]: each with the path (absolute, or None when it can't be told)
                                                 and what would happen ("delete", "move", "write")

guard_user_files.py asks this and blocks a change outside the project. It looks at what each command does, never at
words: a command is read as statements and words (quotes, here-documents, pipes, redirections), and only the program
that runs counts. So "del" in a search, a message or a text being saved is nothing, and these are all seen:
- mv, rm, del, ren, Move-Item, Remove-Item, robocopy /MOV, find -delete, find -exec, xargs, git commands that change files;
- a redirection (> file), tee, sed -i, touch, truncate, dd, Set-Content, Out-File, New-Item, [IO.File]::WriteAllText;
- the place a copy goes to (never the file it is made from: copying in is the way to bring a file in);
- the same inside bash -c, powershell -Command, cmd /c, python -c, python - <<EOF, node -e;
- a script file that is run (Python, PowerShell, bash, batch, JavaScript), with the arguments it is given.

A path set earlier in the same step is followed ($name, ${name%.x}, a for loop's list, $(mktemp -d), what ls, grep or
Get-ChildItem lists). One the command itself still doesn't tell is None and `unknown`: the guard refuses it and asks for
the path in full. One that Python or a script works out as it runs is None only, and `named` lists every path the same
command names: the guard then blocks when one of those is outside. "folder/$name" is judged by the folder before the
unknown part, unless a ".." follows it. Only the standard library.
"""
import ast
import base64
import fnmatch
import os
import re

DELETE, MOVE, WRITE = "delete", "move", "write"
MAX_DEPTH = 6
MOVERS = {"mv": MOVE, "move": MOVE, "move-item": MOVE, "mi": MOVE, "ren": MOVE, "rename": MOVE, "rename-item": MOVE,
          "rni": MOVE, "rm": DELETE, "del": DELETE, "erase": DELETE, "rmdir": DELETE, "rd": DELETE,
          "remove-item": DELETE, "ri": DELETE, "unlink": DELETE, "shred": DELETE}
WRITERS = {"touch", "truncate", "tee", "mkdir", "md", "chmod", "chown", "attrib", "ln"}
PS_WRITERS = {"set-content", "add-content", "ac", "clear-content", "clc", "out-file", "tee-object", "new-item", "ni",
              "export-csv", "export-clixml", "set-itemproperty", "set-acl", "expand-archive", "compress-archive",
              "start-transcript", "set-item", "si"}
LISTERS = {"ls", "dir", "find", "grep", "egrep", "fgrep", "rg", "echo", "printf", "get-childitem", "gci", "get-item", "gi",
           "resolve-path"}                                     # what they give a pipe is in the folders they name
FILTERS = {"grep", "egrep", "fgrep", "sort", "uniq", "head", "tail", "where-object", "where", "?", "select-object", "select",
           "sort-object"}                                      # they only drop, order or pass on what comes in
LOOP = re.compile(r"(?<![\w$.-])for[ \t]+([A-Za-z_]\w*)[ \t]+in[ \t]+([^;\n`(){}|&<>]{1,4000})[;\n]\s*do\b")
LOOP_ITEM = re.compile(r"(?:\"[^\"]*\"|'[^']*'|[^\s\"'$])+")
LOOP_MAX = 60
COPIERS = {"cp", "copy", "copy-item", "cpi", "xcopy", "rsync", "install", "scp"}
PATH_PARAMS = {"-path", "-literalpath", "-filepath", "-destination", "-destinationpath", "-outfile", "-lp", "-pspath",
               "-target", "-dest"}
VALUE_PARAMS = {"-value", "-encoding", "-itemtype", "-type", "-name", "-filter", "-include", "-exclude", "-newname",
                "-erroraction", "-ea", "-delimiter", "-width", "-inputobject", "-stream", "-errorvariable", "-variable",
                "-compressionlevel", "-credential", "-depth"}
PREFIXES = {"sudo", "env", "time", "nohup", "command", "exec", "then", "do", "else", "elif", "if", "while", "until",
            "!", "&", ".", "builtin", "nice", "stdbuf", "call", "start", "start-process", "saps"}
GIT_CHANGES = {"add", "am", "apply", "checkout", "cherry-pick", "clean", "commit", "gc", "init", "merge", "mv", "pull",
               "push", "rebase", "reset", "restore", "revert", "rm", "stash", "switch", "tag", "update-index",
               "update-ref", "worktree", "filter-branch", "submodule", "config", "fetch"}
PYTHON = re.compile(r"^(python[\d.]*|py|pythonw)$")
OTHER_LANGS = {"node", "ruby", "perl", "deno", "bun"}
ABS = re.compile(r"""(?ix)(?:"((?:[a-z]:|~)[\\/][^"\n]*)"|'((?:[a-z]:|~)[\\/][^'\n]*)'|
                          (?<![\w.])((?:[a-z]:|~)[\\/][^\s"'`;|&<>(),]*)|
                          "(/[a-z]/[^"\n]*)"|'(/[a-z]/[^'\n]*)'|(?<![\w./\\:])(/[a-z]/[^\s"'`;|&<>(),]*))""")
IO_CALL = re.compile(r"""(?ix)\[(?:system\.)?io\.(?:file|directory)\]::(\w+)\s*\(([^)]*)\)""")
IO_CHANGES = ("write", "append", "delete", "move", "create", "copy", "replace", "open", "set")
METHOD_CHANGE = re.compile(r"(?i)\)\s*\.\s*(delete|moveto|set_\w+)\s*\(")


ROOTED = re.compile(r"^(?:[A-Za-z]:[\\/]+|~[\\/]|/[A-Za-z]/|\\\\)[^\\/]" if os.name == "nt" else r"^[/~][^/]")


LOST = "<a folder that can't be told>"          # where a cd the text can't work out went: a change there is refused


class Change:
    @property
    def lost(self):
        """Made in a folder the command moved to that can't be told."""
        return self.path is not None and str(self.path).startswith(LOST)

    def __init__(self, path, what, via="", unknown=False):
        self.path, self.what, self.via = path, what, via
        self.unknown = unknown                                 # the command itself gives a path that can't be told

    def __repr__(self):
        return f"Change({self.path!r}, {self.what!r}, {self.via!r}{', unknown' if self.unknown else ''})"


class Result:
    def __init__(self):
        self.changes, self.named = [], []

    def add(self, path, what, via="", unknown=False):
        self.changes.append(Change(path, what, via, unknown))


def plain_path(p):
    """A path as Windows Python reads it: ~ and Git Bash's /c/ worked out."""
    p = os.path.expanduser(str(p).strip())
    m = re.match(r"^/([a-zA-Z])(/.*)?$", p)
    if m:
        p = f"{m.group(1)}:{m.group(2) or '/'}"
    return p


def is_abs(p):
    p = plain_path(p)
    return bool(re.match(r"^([A-Za-z]:)?[\\/]", p))


def join(cwd, p):
    p = plain_path(p)
    return p if is_abs(p) else os.path.join(cwd, p)


# ---------------------------------------------------------------- reading a command: statements, words, redirections
class Cmd:
    """One simple command: words [(text, known, quoted)], redirect targets, here-document text, its place in a pipe."""

    def __init__(self):
        self.words, self.redirects, self.heredoc, self.before = [], [], None, None


def _heredocs(text):
    """(the command without here-document bodies, [body]): each body is the text of the next << in order."""
    lines, out, bodies, k = text.split("\n"), [], [], 0
    while k < len(lines):
        ln = lines[k]
        out.append(ln)
        marks = re.findall(r"(?<!<)<<(-?)\s*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([A-Za-z_][\w]*))", ln)
        k += 1
        for dash, a, b, c in marks:
            end, body = a or b or c, []
            while k < len(lines) and (lines[k].strip("\t") if dash else lines[k]).rstrip("\r") != end:
                body.append(lines[k])
                k += 1
            k += 1
            bodies.append("\n".join(body))
    return "\n".join(out), bodies


def _here_strings(text):
    """PowerShell here-strings (@' ... '@) as one quoted word each."""
    keep = []

    def sub(m):
        keep.append(m.group(2))
        return f" '\x00{len(keep) - 1}\x00' "
    return re.sub(r"@(['\"])[ \t]*\r?\n(.*?)\r?\n\1@", sub, text, flags=re.S), keep


def read(text, powershell=False, variables=None):
    """([Cmd], [inner command text]) of a shell text. `variables` {name: value} fills $name; a word that still holds
    an unknown one is not known."""
    variables = dict(variables or {})
    kept = []
    if powershell:
        text, kept = _here_strings(text)
        bodies = []
        text = re.sub(r"<#.*?#>", " ", text, flags=re.S)
    else:
        text, bodies = _heredocs(text)
    esc = "`" if powershell else "\\"
    cmds, inner, cur, word, started, known, quoted = [], [], Cmd(), "", False, True, False
    redirect, blocks, i, n = None, [], 0, len(text)

    def end_word():
        nonlocal word, started, known, quoted, redirect
        if started:
            m = re.fullmatch("\x00(\\d+)\x00", word)
            w = (kept[int(m.group(1))] if m else word, known, quoted)
            if redirect:
                cur.redirects.append(w)
                redirect = None
            else:
                cur.words.append(w)
        word, started, known, quoted = "", False, True, False

    def end_cmd(pipe=False):
        nonlocal cur
        end_word()
        if cur.words or cur.redirects or cur.heredoc is not None:
            _assign(cur, variables, powershell)
            cmds.append(cur)
        nxt = Cmd()
        nxt.before = cur if pipe else None
        cur = nxt

    def variable(j):
        """The value of the $name at j: (value or None, the index after it)."""
        m = re.compile(r"\$(?:\{(?:env:)?(\w+)([^}]*)\}|(?:env:)?(\w+|[@*#?_$!]))", re.I).match(text, j)
        if not m:
            return "$", j + 1
        nm = m.group(1) or m.group(3)
        nm = nm.lower() if powershell else nm                  # bash: S and s are two names
        if powershell and nm == "null":
            return "nul", m.end()
        if powershell and nm in ("_", "psitem"):
            return "\x01\x02", m.end()                         # the pipeline's item
        if m.group(2):                                         # ${name%.x}
            return _changed(variables.get(nm), m.group(2)), m.end()
        if nm in variables:
            return variables[nm], m.end()
        if m.group(0).lower().startswith(("$env:", "${env:")) or not powershell:
            v = next((v for k, v in os.environ.items() if (k.lower() if powershell else k) == nm), None)
            if v is not None:
                return v, m.end()
        if nm in ("home", "HOME"):
            return os.path.expanduser("~"), m.end()
        return None, m.end()

    def command_in(j):
        """The text of $( ... ) at j, and the index after it."""
        depth, k, q = 0, j + 1, None
        while k < n:
            ch = text[k]
            if q:
                q = None if ch == q else q
            elif ch in "'\"":
                q = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return text[j + 2:k], k + 1
            k += 1
        return text[j + 2:], n

    def given(part):
        """What $( part ) gives when that can be told: a new temp file or folder, else the unknown mark."""
        nonlocal known
        inner.append((part, dict(variables)))
        if not powershell and re.fullmatch(r"\s*mktemp(\s+-d)?\s*", part):
            return os.path.join(os.environ.get("TMPDIR") or os.environ.get("TEMP") or "/tmp", "mktemp").replace("\\", "/")
        known = False
        return "\x01"

    while i < n:
        ch = text[i]
        if ch == "'":                                          # 'as written' ('' is a quote in PowerShell)
            started = quoted = True
            i += 1
            while i < n:
                if text[i] == "'":
                    if powershell and text[i + 1:i + 2] == "'":
                        word += "'"
                        i += 2
                        continue
                    break
                word += text[i]
                i += 1
            i += 1
            continue
        if ch == '"':
            started = quoted = True
            i += 1
            while i < n and text[i] != '"':
                c = text[i]
                if c == esc and i + 1 < n and text[i + 1] in ('"', esc, "$", "`"):
                    word += text[i + 1]
                    i += 2
                elif c == "$" and text[i + 1:i + 2] == "(":
                    part, i = command_in(i)
                    word += given(part)
                elif c == "$":
                    v, i = variable(i)
                    known = known and v is not None and "\x01" not in v
                    word += "\x01" if v is None else v
                elif c == "`" and not powershell:
                    e = text.find("`", i + 1)
                    e = n if e < 0 else e
                    word += given(text[i + 1:e])
                    i = e + 1
                else:
                    word += c
                    i += 1
            i += 1
            if powershell and text[i:i + 1] == '"':            # "" inside a PowerShell string
                word += '"'
                i += 1
            continue
        if ch == esc and i + 1 < n:
            if text[i + 1] in "\r\n":                          # a line carried on
                i += 3 if text[i + 1:i + 3] == "\r\n" else 2
                continue
            if not powershell and (text[i + 1].isalnum() or text[i + 1] in "._-"):
                word += ch                                     # a Windows path written without quotes: C:\Reports\x
                started = True
                i += 1
                continue
            word += text[i + 1]
            started = True
            i += 2
            continue
        if ch == "#" and not started:                          # a comment
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "$" and text[i + 1:i + 2] == "(":
            part, i = command_in(i)
            started = True
            word += given(part)
            continue
        if ch == "$":
            v, i = variable(i)
            started = True
            known = known and v is not None and "\x01" not in v
            word += "\x01" if v is None else v
            continue
        if ch == "`" and not powershell:
            e = text.find("`", i + 1)
            e = n if e < 0 else e
            started = True
            word += given(text[i + 1:e])
            i = e + 1
            continue
        if ch in " \t\r":
            end_word()
            i += 1
            continue
        if ch == "<":
            if text[i:i + 2] == "<<" and not powershell:
                i += 2
                if text[i:i + 1] == "<":                       # <<< a string
                    i += 1
                    continue
                m = re.compile(r"-?\s*(?:'[^'\n]+'|\"[^\"\n]+\"|\\?[A-Za-z_]\w*)").match(text, i)
                if m:
                    end_word()
                    cur.heredoc = bodies.pop(0) if bodies else ""
                    i = m.end()
                continue
            if text[i + 1:i + 2] == "(":                       # <( a command )
                part, i = command_in(i)
                inner.append((part, dict(variables)))
                continue
            end_word()
            i += 1
            continue
        if ch == ">":
            if started and (word.isdigit() or word in ("&", "*")):     # 2> file
                word, started = "", False
            end_word()
            i += 1
            while i < n and text[i] in ">|":
                i += 1
            if text[i:i + 1] == "&" and re.match(r"&[\d-]", text[i:i + 2]):     # 2>&1
                i += 2
                continue
            if text[i:i + 1] == "&":
                i += 1
            while i < n and text[i] in " \t":
                i += 1
            redirect = True
            continue
        if ch == "&" and text[i + 1:i + 2] == ">":             # &> file
            end_word()
            i += 1
            continue
        if ch == "|":
            both = text[i + 1:i + 2] == "|"
            end_cmd(pipe=not both)
            i += 2 if both or text[i + 1:i + 2] == "&" else 1
            continue
        if ch in ";\n&(){}" and not (ch in "{}" and (started or text[i:i + 2] == "{}") and not powershell):
            if powershell and ch == "{":
                b = cur.before if cur.words else None          # ... | ForEach-Object { on each item }
                blocks.append(cur if b is not None else None)
                end_cmd()
                cur.before = b
            elif powershell and ch == "}":
                end_cmd()
                cur.before = blocks.pop() if blocks else None  # ... | Where-Object { } | what comes next
            elif ch == "&" and powershell and not started and not cur.words:
                i += 1                                         # & "a script.ps1"
                continue
            else:
                end_cmd()
            if ch in "()" and not powershell:                  # ( a subshell ): a cd in it ends with it
                cmds.append(ch)
            i += 2 if text[i:i + 2] == "&&" else 1
            continue
        word += ch
        started = True
        i += 1
    end_cmd()
    return cmds, inner


def _assign(cmd, variables, powershell):
    """X=value (bash), $x = 'value' (PowerShell): kept for the words after it. A name given an unknown value, by a loop
    or by read is None: not known, whatever it was before."""
    if powershell:
        return
    words = [w for w in cmd.words]
    while words and words[0][0] in SET_BEFORE:
        words.pop(0)
    for k, (w, known, _) in enumerate(words):
        if w in ("for", "select") and k == 0 and len(words) > 1:
            variables[words[1][0]] = None
            break
        if w in ("read", "mapfile", "readarray", "unset", "getopts"):
            for x, _, _ in words[k + 1:]:
                variables[x] = None
            break
        m = re.match(r"([A-Za-z_]\w*)(\+?)=(.*)$", w, re.S)
        if not m:
            if w.startswith("-") and k < 2:                    # declare -x NAME=value
                continue
            break
        nm, old = m.group(1), variables.get(m.group(1))
        if m.group(2):
            variables[nm] = old + m.group(3) if known and old is not None else None
        else:
            variables[nm] = m.group(3) if known else m.group(3) if re.match(r"[^\x01]*[\\/]", m.group(3)) else None


SET_BEFORE = {"export", "local", "declare", "typeset", "readonly", "if", "then", "do", "else", "elif", "while", "until",
              "!"}


def _changed(value, how):
    """What ${name<how>} gives: a part cut off its start or end, or a replacement; None when it can't be told."""
    if value is None or "\x01" in value:
        return None
    m = re.match(r"(%%|%|##|#)(.*)$", how, re.S)
    if m and "$" not in m.group(2):
        cut, pat = m.group(1), fnmatch.translate(m.group(2))
        spots = range(len(value) + 1)
        if cut[0] == "%":                                      # % the shortest end that fits, %% the longest
            hits = [k for k in spots if re.match(pat, value[k:])]
            return value[:(hits[-1] if cut == "%" else hits[0])] if hits else value
        hits = [k for k in spots if re.match(pat, value[:k])]
        return value[(hits[0] if cut == "#" else hits[-1]):] if hits else value
    m = re.match(r"//?([^/$*?\[\\]+)/([^$]*)$", how)
    if m:
        return value.replace(m.group(1), m.group(2), -1 if how.startswith("//") else 1)
    return value if value and re.match(r":?-", how) else None


def _each_turn(text):
    """The text once for every turn of its for loops, each loop's name given one item of its written-out list. A list
    that isn't written out, or a very long one, stays a loop: its name isn't known."""
    def written(m):
        """A loop's list, with a $NAME that the text gives one written-out value before it filled in."""
        def one(x):
            given = [(g.start(), g.group(1)) for g in re.finditer(
                rf"(?<![\w$.-]){x.group(1)}\+?=(\"[^\"$`]*\"|'[^'$`]*'|[^\s;\"'$`&|]+|)", text)]
            again = re.search(rf"\b(?:for[ \t]+|(?:read|mapfile|readarray)\b[^;\n]*\b){x.group(1)}\b", text)
            return given[0][1].strip("\"'") if len(given) == 1 and given[0][0] < m.start() and not again else x.group(0)
        return re.sub(r"(?<!\S)\$(\w+)(?!\S)", one, m.group(2))

    loops = [(m, written(m)) for m in LOOP.finditer(text)]
    loops = [(m, LOOP_ITEM.findall(w)) for m, w in loops if not LOOP_ITEM.sub("", w).strip()]
    loops = [(m, items) for m, items in loops if 0 < len(items) <= LOOP_MAX]
    out = []
    for turn in range(max([len(items) for _, items in loops], default=0)):
        t = text
        for m, items in reversed(loops):
            t = t[:m.start()] + f"{m.group(1)}={items[turn % len(items)]};" + t[m.end():]
        out.append(t)
    return out or [text]


def _ps_variables(text, variables):
    """$x = 'value' assignments in a PowerShell text, when each name has one plain value."""
    seen, out = {}, dict(variables)

    def fill(s):
        """A double-quoted text with its $env:NAME and known names filled in, or None."""
        def one(m):
            v = os.environ.get(m.group(1)) if m.group(1) else next(iter(seen.get(m.group(2).lower(), [None])), None)
            return "\x01" if v is None else v
        s = re.sub(r"\$(?:env:(\w+)|(\w+))", one, s)
        return None if "\x01" in s or "$" in s else s

    def value(s):
        s = s.strip()
        m = re.fullmatch(r"'([^']*)'|\"([^\"]*)\"|(\$[\w:]+)", s)
        if m:
            return m.group(1) if m.group(1) is not None else fill(m.group(2) if m.group(2) is not None else m.group(3))
        m = re.fullmatch(r"(?i)\(?\s*join-path\s+('[^']*'|\"[^\"]*\"|\S+)\s+('[^']*'|\"[^\"]*\"|[^\s)]+)\s*\)?", s)
        if m:
            a, b = value(m.group(1)), value(m.group(2)) if m.group(2)[0] in "'\"$" else m.group(2)
            return None if a is None or b is None else a + "/" + b
        return None
    for m in re.finditer(r"(?m)\$(\w+)\s*=\s*('[^'\n]*'(?=\s*(?:[;\n]|$))|\"[^\"\n]*\"(?=\s*(?:[;\n]|$))|[^\n;]+)", text):
        seen.setdefault(m.group(1).lower(), set()).add(value(m.group(2)))
    for k, vs in seen.items():
        if len(vs) == 1 and None not in vs:
            out[k] = next(iter(vs))
        else:
            out.pop(k, None)
    return out


def named_paths(text):
    """Every absolute path a text names (a drive alone, as in a search pattern, isn't one)."""
    got = [next(g for g in m.groups() if g) for m in ABS.finditer(text or "")]
    return [p for p in got if re.search(r"\w", re.sub(r"^(?:[A-Za-z]:|/[A-Za-z](?=/)|~)", "", p))]


# ---------------------------------------------------------------- what each command does
def changes(command, cwd, powershell=False, exempt=None):
    """The Result of a command: `.changes` and `.named`. `exempt(path)`: a script known to be safe isn't read."""
    res = Result()
    _shell(command, cwd, powershell, res, exempt or (lambda p: False), 0, {})
    return res


def _shell(text, cwd, powershell, res, exempt, depth, variables):
    body = _here_strings(text)[0] if powershell else _heredocs(text)[0]
    res.named += named_paths(body)
    if depth > MAX_DEPTH:
        res.add(None, WRITE, "nested too deep to read")
        return
    if powershell:
        variables = _ps_variables(body, variables)
        _dot_net(body, cwd, res, variables)
    else:
        turns = _each_turn(text)
        if len(turns) > 1:
            for t in turns:
                _shell(t, cwd, powershell, res, exempt, depth, variables)
            return
        text = turns[0]
    cmds, inner = read(text, powershell, variables)
    for part, names in inner:
        _shell(part, cwd, powershell, res, exempt, depth + 1, names)
    came_from = []
    for c in cmds:
        if c == "(":
            came_from.append(cwd)
            continue
        if c == ")":
            cwd = came_from.pop() if came_from else cwd
            continue
        for w, known, _ in c.redirects:
            if not re.fullmatch(r"(?i)/dev/(null|std\w+|tty)|nul|", w.strip()):
                _target(res, w, known, cwd, WRITE, "redirection")
        cwd = _command(c, cwd, powershell, res, exempt, depth, variables)


def _target(res, w, known, cwd, what, via):
    """A path to be changed. One with an unknown part ("C:/Reports/$name", "part$name") is judged by the folder before
    it; one that starts with it, or goes up again after it, can't be told."""
    if "\x01" in w:
        first, rest = w.split("\x01", 1)
        w = first[:max(first.rfind("/"), first.rfind("\\")) + 1] or ("." if first.strip() else "")
        known = bool(w) and ".." not in rest
    told = known and bool(w)
    res.add(join(cwd, w) if told else None, what, via, unknown=not told)


def _dot_net(text, cwd, res, variables):
    def fill(s):
        """A text with its $names filled in, the unknown ones marked."""
        def one(m):
            nm = (m.group(1) or m.group(2)).lower()
            v = variables.get(nm) if nm in variables else next(
                (v for k, v in os.environ.items() if m.group(0).lower().startswith("$env:") and k.lower() == nm), None)
            return "\x01" if v is None or m.group(3) else v    # $f.Name: a part of it, not it
        return re.sub(r"\$(?:(?:env:(\w+))|(\w+))(\.\w+)?" if s.startswith("$") else r"\$(?:(?:env:(\w+))|(\w+))()", one, s,
                      flags=re.I)

    for m in IO_CALL.finditer(text):
        fn = m.group(1).lower()
        if fn.startswith(IO_CHANGES) and fn not in ("openread", "opentext"):
            args = re.findall(r"'([^']*)'|\"([^\"]*)\"|(\$[\w:.]+|[^,\s][^,]*)", m.group(2))
            args = [(a, True) if a else (fill(b), True) if b else (fill(c), c.startswith("$")) for a, b, c in args]
            for k in ((1,) if fn == "copy" else (0, 1) if fn in ("move", "replace") else (0,)):
                w, known = args[k] if k < len(args) else ("", False)
                _target(res, w, known, cwd, WRITE, "[IO.File]")
    if METHOD_CHANGE.search(text) or re.search(r"(?i)streamwriter\W", text):
        res.add(None, WRITE, "a .NET method")


def _command(c, cwd, powershell, res, exempt, depth, variables):
    """Adds what one command changes; returns the folder the next one runs in."""
    words = list(c.words)
    while words and (re.match(r"[A-Za-z_]\w*=", words[0][0]) and not words[0][2] or words[0][0].lower() in PREFIXES):
        words.pop(0)
        while words and words[0][0].startswith("-") and len(words) > 1 and not powershell:
            words.pop(0)                                       # sudo -E, env -i
    if not words:
        return cwd
    raw, known, _ = words[0]
    args = words[1:]
    if powershell and raw == "\x01":                           # $x = a command: the command counts
        rest = [w for w in args if w[0] != "="]
        if len(rest) == len(args) or not rest:
            return cwd
        c2 = Cmd()
        c2.words, c2.before, c2.heredoc = rest, c.before, c.heredoc
        return _command(c2, cwd, powershell, res, exempt, depth, variables)
    name = re.split(r"[\\/]", raw)[-1].lower()
    name = re.sub(r"\.(exe|cmd|bat)$", "", name) if not _script_kind(raw) or "/" not in raw and "\\" not in raw else name
    plain = [a for a in args if not a[0].startswith("-") or a[2]]

    if name in ("cd", "pushd", "chdir", "set-location", "sl", "push-location"):
        go = [a for a in plain if a[0].lower() not in ("/d",)]
        if go:
            return join(cwd, go[0][0]) if go[0][1] else LOST
        return cwd
    if name in MOVERS:
        what = MOVERS[name]
        paths = _ps_paths(args, every=True) if powershell else [
            a for a in plain if not re.fullmatch(r"/{1,2}[A-Za-z?]{1,2}(:\S*)?", a[0])]
        if name in ("rename-item", "rni", "ren") and len(paths) > 1:
            paths = paths[:1]                                  # the new name is only a name
        item = [a for a in paths if re.fullmatch("\x01\x02(\\.\\w+)?", a[0])] if c.before is not None else []
        if item and len(item) == len(paths):                   # ForEach-Object { Remove-Item $_ }
            _upstream(c, cwd, res, what, name)
        elif paths:
            for w, k, _ in paths:
                _target(res, w, k, cwd, what, name)
        elif c.before is not None or powershell and any(a[0] == "\x01" for a in args):
            _upstream(c, cwd, res, what, name)
        return cwd
    if name == "robocopy":
        moves = any(a[0].lower() in ("/mov", "/move") for a in args)
        dirs = [a for a in args if not re.fullmatch(r"/[A-Za-z+]+(:\S*)?", a[0])][:2]
        for w, k, _ in dirs if moves else dirs[1:]:
            _target(res, w, k, cwd, MOVE if moves else WRITE, name)
        return cwd
    if name in COPIERS:
        _copy(args, cwd, powershell, res, name)
        return cwd
    if name in PS_WRITERS:
        paths = _ps_paths(args, every=name in ("tee-object",))
        for w, k, _ in paths if name not in ("compress-archive", "expand-archive") else paths[-1:]:
            _target(res, w, k, cwd, WRITE, name)
        if not paths and c.before is not None:
            _upstream(c, cwd, res, WRITE, name)
        return cwd
    if name in WRITERS:
        paths = _ps_paths(args, every=True) if powershell else plain
        if name in ("chmod", "chown") and paths:
            paths = paths[1:]
        if name == "attrib":
            paths = [a for a in paths if not re.match(r"[+/]", a[0])] if any(
                re.match(r"[+-][a-z]", a[0], re.I) for a in args) else []
        if name == "ln":
            paths = paths[-1:]
        for w, k, _ in paths:
            _target(res, w, k, cwd, WRITE, name)
        return cwd
    if name in ("sed", "perl", "gsed") and any(re.match(r"-(?!-)\w*i", a[0]) or a[0].startswith("--in-place")
                                               for a in args):
        with_script = any(re.fullmatch(r"-\w*[ef]|--expression.*|--file.*", a[0]) for a in args)
        files = plain[1:]                                      # the first plain word is the script itself
        for w, k, _ in files or ([] if with_script or c.before is not None else [("", False, False)]):
            _target(res, w, k, cwd, WRITE, name + " -i")
        if not files and c.before is not None:
            _upstream(c, cwd, res, WRITE, name)
        return cwd
    if name == "awk" and any(a[0] == "inplace" for a in args):
        for w, k, _ in plain[2:]:
            _target(res, w, k, cwd, WRITE, "awk -i")
        return cwd
    if name == "dd":
        for w, k, _ in args:
            if w.startswith("of="):
                _target(res, w[3:], k, cwd, WRITE, name)
        return cwd
    if name in ("curl", "wget", "iwr", "invoke-webrequest", "irm", "invoke-restmethod"):
        for k, a in enumerate(args[:-1]):
            if a[0].lower() in ("-o", "--output", "-outfile", "--output-document", "-p", "--output-dir"):
                _target(res, args[k + 1][0], args[k + 1][1], cwd, WRITE, name)
        return cwd
    if name == "find" and not powershell:
        return _find(args, cwd, res, exempt, depth, variables)
    if name in ("xargs", "parallel"):
        rest = list(args)
        while rest and rest[0][0].startswith("-"):
            takes = re.fullmatch(r"-[InPLdsE]", rest[0][0])
            rest = rest[2 if takes else 1:]
        if rest:
            c2 = Cmd()
            c2.words, c2.before = rest, c.before
            inner_ = Result()
            _command(c2, cwd, powershell, inner_, exempt, depth + 1, variables)
            res.changes += inner_.changes
            nm = re.split(r"[\\/]", rest[0][0])[-1].lower()
            if nm in MOVERS or nm in WRITERS or inner_.changes:
                _upstream(c, cwd, res, MOVERS.get(nm, WRITE), "xargs")
        return cwd
    if name == "git":
        _git(args, cwd, res)
        return cwd
    if name in ("bash", "sh", "zsh", "dash"):
        for k, a in enumerate(args):
            if re.fullmatch(r"-\w*c", a[0]):
                if k + 1 < len(args):
                    _shell(args[k + 1][0], cwd, False, res, exempt, depth + 1, _numbered(args[k + 3:]))
                return cwd
        if plain:
            _script(plain[0], [a for a in args if a is not plain[0]], cwd, res, exempt, depth, "sh")
        elif c.heredoc is not None:
            _shell(c.heredoc, cwd, False, res, exempt, depth + 1, {})
        return cwd
    if name in ("powershell", "pwsh"):
        for k, a in enumerate(args):
            low = a[0].lower()
            if re.fullmatch(r"-(c|command)", low):
                _shell(" ".join(x[0] for x in args[k + 1:]), cwd, True, res, exempt, depth + 1, {})
                return cwd
            if re.fullmatch(r"-(e|ec|enc\w*)", low) and k + 1 < len(args):
                try:
                    _shell(base64.b64decode(args[k + 1][0]).decode("utf-16-le"), cwd, True, res, exempt, depth + 1, {})
                except (ValueError, UnicodeDecodeError):
                    res.add(None, WRITE, "an encoded command")
                return cwd
            if re.fullmatch(r"-(f|file)", low) and k + 1 < len(args):
                _script(args[k + 1], args[k + 2:], cwd, res, exempt, depth, "ps1")
                return cwd
        if c.heredoc is not None:
            _shell(c.heredoc, cwd, True, res, exempt, depth + 1, {})
        elif plain and not any(a[0].lower() in ("-executionpolicy", "-version") for a in args):
            _shell(" ".join(x[0] for x in plain), cwd, True, res, exempt, depth + 1, {})
        return cwd
    if name == "cmd":
        for k, a in enumerate(args):
            if re.fullmatch(r"/{1,2}[ck]", a[0], re.I):
                rest = args[k + 1:]
                text = rest[0][0] if len(rest) == 1 else " ".join(
                    f'"{w}"' if q or " " in w else w for w, _, q in rest)
                _shell(text.replace("\\", "/"), cwd, False, res, exempt, depth + 1, {})
                return cwd
        return cwd
    if name in ("eval", "iex", "invoke-expression"):
        _shell(" ".join(a[0] for a in plain), cwd, powershell, res, exempt, depth + 1, variables)
        if any(not a[1] for a in args):
            res.add(None, WRITE, name)
        return cwd
    if PYTHON.match(name):
        _python_call(c, args, cwd, res, exempt, depth)
        return cwd
    if name in OTHER_LANGS:
        for k, a in enumerate(args):
            if a[0] in ("-e", "--eval", "-p", "-pe", "-ne") and k + 1 < len(args):
                _other(args[k + 1][0], [x[0] for x in args[k + 2:]], cwd, res)
                return cwd
        if plain:
            _script(plain[0], [a for a in args if a is not plain[0]], cwd, res, exempt, depth, "js")
        elif c.heredoc is not None:
            _other(c.heredoc, [], cwd, res)
        return cwd
    if _script_kind(raw) and known:                            # ./edit.sh, & "C:\...\edit.ps1"
        _script(words[0], args, cwd, res, exempt, depth, _script_kind(raw))
    elif name == "source" and plain:
        _script(plain[0], plain[1:], cwd, res, exempt, depth, "sh")
    return cwd


def _upstream(c, cwd, res, what, via):
    """A command that changes what the pipeline gives it: every path named earlier in the pipe, and an unknown one unless
    the pipe starts with a command that lists what is in the folders it names (ls, grep -l, Get-ChildItem)."""
    b, told = c.before, False
    while b is not None:
        words = [w for w in b.words if w[0].lower() not in PREFIXES]
        for w, known, quoted in words[0 if words and words[0][2] else 1:]:
            if known and (is_abs(w) or quoted and re.search(r"[\\/]", w)):
                _target(res, w, True, cwd, what, via)
        name = re.sub(r"\.exe$", "", re.split(r"[\\/]", words[0][0])[-1].lower()) if words else ""
        if b.before is None:
            told = _listed(name, words, cwd, res, what, via)
        elif words and name not in FILTERS and not name.startswith("\x01"):      # { $_.Name -like 'x' }
            break
        b = b.before
    if not told:
        res.add(None, what, via, unknown=True)
    res.add(join(cwd, "."), what, via)                         # what the folder it runs in lists


def _listed(name, words, cwd, res, what, via):
    """True when the first command of a pipe lists what is in folders it writes out; adds each of those."""
    args = words[1:]
    if name == "git":
        return any(a[0] in ("ls-files", "diff", "grep") for a in args[:1])      # paths inside the folder it runs in
    if name not in LISTERS or not all(k for _, k, _ in args):
        return False
    plain = [a[0] for a in args if a[2] or not a[0].startswith("-")]
    if name in ("grep", "egrep", "fgrep", "rg"):
        if not any(re.match(r"-\w*[lL]|--files", a[0]) and not a[2] for a in args):
            return False                                       # lines of text, not file names
        plain = plain[1:]
    for w in plain:
        if is_abs(w) or ".." in w:
            _target(res, w, True, cwd, what, via)
    return True


def _ps_paths(args, every=False):
    """The path arguments of a PowerShell command: -Path, -Destination, ... values and the first plain word (every
    plain word with `every`)."""
    out, plain, skip = [], [], None
    for w, known, quoted in args:
        low = w.lower()
        if skip:
            if skip == "path":
                out.append((w, known, quoted))
            skip = None
            continue
        if w.startswith("-") and not quoted:
            nm, _, val = low.partition(":")
            if nm in PATH_PARAMS:
                if val:
                    out.append((w[len(nm) + 1:], known, quoted))
                else:
                    skip = "path"
            elif nm in VALUE_PARAMS and not val:
                skip = "value"
            continue
        if not re.fullmatch(r"/[A-Za-z?]{1,2}(:\S*)?", w):
            plain.append((w, known, quoted))
    if every:
        return out + plain
    return out + ([] if out else plain[:1])


def _copy(args, cwd, powershell, res, name):
    """Where a copy goes: -Destination / -t, else the last plain word. The files it copies are never changed."""
    dest, plain, skip = None, [], False
    for k, (w, known, quoted) in enumerate(args):
        if skip:
            skip = False
            continue
        low = w.lower()
        if w.startswith("-") and not quoted:
            if low in ("-destination", "-dest", "-t", "--target-directory") and k + 1 < len(args):
                dest, skip = args[k + 1], True
            elif low.startswith(("--target-directory=", "-destination:")):
                dest = (re.split("[=:]", w, 1)[1], known, quoted)
            elif low in PATH_PARAMS and k + 1 < len(args):
                plain.append(args[k + 1])
                skip = True
            elif low in VALUE_PARAMS:
                skip = True
            continue
        if not re.fullmatch(r"/{1,2}[A-Za-z?-]{1,3}(:\S*)?", w):
            plain.append((w, known, quoted))
    if dest is None and len(plain) > 1:
        dest = plain[1] if powershell else plain[-1]
    if dest:
        _target(res, dest[0], dest[1], cwd, WRITE, name)


def _find(args, cwd, res, exempt, depth, variables):
    starts = []
    for w, known, quoted in args:
        if w.startswith(("-", "(", "!")) and not quoted:
            break
        starts.append((w, known, quoted))
    starts = starts or [(".", True, False)]
    k = 0
    while k < len(args):
        w = args[k][0]
        if w == "-delete":
            for s, kn, _ in starts:
                _target(res, s, kn, cwd, DELETE, "find -delete")
        elif w in ("-fprint", "-fprintf", "-fls") and k + 1 < len(args):
            _target(res, args[k + 1][0], args[k + 1][1], cwd, WRITE, "find")
        elif w in ("-exec", "-execdir", "-ok", "-okdir"):
            c2, k = Cmd(), k + 1
            while k < len(args) and args[k][0] not in (";", "+"):
                c2.words.append(args[k])
                k += 1
            for s, kn, _ in starts:
                c3 = Cmd()
                c3.words = [(a.replace("{}", s), b and kn, q) for a, b, q in c2.words]
                _command(c3, cwd, False, res, exempt, depth + 1, variables)
        k += 1
    return cwd


def _git(args, cwd, res):
    where, k = cwd, 0
    while k < len(args) and args[k][0].startswith("-"):
        if args[k][0] in ("-C", "--git-dir", "--work-tree") and k + 1 < len(args):
            where = join(cwd, args[k + 1][0]) if args[k + 1][1] else None
            k += 2
        elif args[k][0] == "-c":
            k += 2
        else:
            k += 1
    if k >= len(args):
        return
    sub, rest = args[k][0].lower(), args[k + 1:]
    reading = sub in ("stash", "tag", "worktree", "config", "submodule") and (
        not rest and sub == "tag" or any(a[0] in ("list", "-l", "--list", "--get", "show", "status") for a in rest))
    if sub in GIT_CHANGES and not reading:
        res.add(where, WRITE, "git " + sub, unknown=where is None)
    if sub in ("clone", "init", "worktree"):
        for w, known, _ in [a for a in rest if not a[0].startswith("-")][-1:]:
            if is_abs(w):
                _target(res, w, known, cwd, WRITE, "git " + sub)


# ---------------------------------------------------------------- scripts that are run
KINDS = {".py": "py", ".pyw": "py", ".ps1": "ps1", ".psm1": "ps1", ".sh": "sh", ".bash": "sh", ".cmd": "bat",
         ".bat": "bat", ".js": "js", ".mjs": "js", ".cjs": "js", ".rb": "js", ".pl": "js"}


def _script_kind(path):
    return KINDS.get(os.path.splitext(str(path))[1].lower())


def _numbered(args):
    return {str(k): a[0] for k, a in enumerate(args, 1) if a[1]}


def _script(word, args, cwd, res, exempt, depth, kind):
    """Read a script that is run (when it is on disk) with the arguments it gets."""
    w, known, _ = word
    if not known:
        return
    path = join(cwd, w)
    if not os.path.isfile(path) or exempt(path):
        return
    try:
        if os.path.getsize(path) > 2_000_000:
            return
        with open(path, "rb") as f:
            text = f.read().decode("utf-8-sig", errors="replace")
    except OSError:
        return
    kind, inner = _script_kind(path) or kind, Result()
    if kind == "py":
        _python(text, [a[0] for a in args], cwd, inner, path, exempt, depth)
    elif kind == "js":
        _other(text, [a[0] for a in args], cwd, inner)
    elif kind in ("sh", "ps1", "bat"):
        v = _numbered(args)
        if kind == "bat":
            text = re.sub(r"(?im)^\s*(@?echo\s+off|rem\b.*|::.*)$", "", text)
            text = re.sub(r"%~?(\d)", lambda m: v.get(m.group(1), ""), text.replace("@", " ")).replace("\\", "/")
        if kind == "ps1":
            v.update(_ps_params(text, args))
        _shell(text, cwd, kind == "ps1", inner, exempt, depth + 1, v)
    near = inner.named + [a[0] for a in args if is_abs(a[0])]  # a path the script's text can't tell is one it names
    for ch in inner.changes:                                   # or is given, never one the rest of the command names
        if ch.path is not None:
            res.changes.append(ch)
        else:
            res.changes += [Change(join(cwd, p), ch.what, ch.via) for p in near]


def _ps_params(text, args):
    """{parameter: value} of a .ps1's param ( ) block from the arguments it is given."""
    m = re.search(r"(?is)\bparam\s*\((.*?)\n?\s*\)\s*(?:\r?\n|$)", text)
    names = [x.lower() for x in re.findall(r"\$(\w+)", m.group(1))] if m else []
    out, rest, k = {}, [], 0
    while k < len(args):
        w = args[k][0]
        hit = [x for x in names if w.startswith("-") and x.startswith(w[1:].lower())] if len(w) > 1 else []
        if hit and k + 1 < len(args) and args[k + 1][1]:
            out[hit[0]] = args[k + 1][0]
            k += 2
            continue
        if not w.startswith("-") and args[k][1]:
            rest.append(w)
        k += 1
    for nm in names:
        if nm not in out and rest:
            out[nm] = rest.pop(0)
    return out


# ---------------------------------------------------------------- JavaScript, Ruby, Perl: by the call's first argument
JS_CHANGE = re.compile(r"\b(writeFile(?:Sync)?|appendFile(?:Sync)?|unlink(?:Sync)?|rm(?:Sync|dir|dirSync)?|"
                       r"rename(?:Sync)?|createWriteStream|truncate(?:Sync)?|copyFile(?:Sync)?|cpSync|mkdir(?:Sync)?|"
                       r"File\.(?:write|delete|rename|unlink)|FileUtils\.\w+)\s*\(\s*([^)]*)")


def _other(text, args, cwd, res):
    res.named += [a for a in args if is_abs(a)]
    named = {m.group(1): m.group(3) for m in re.finditer(
        r"\b(?:const|let|var|my)?\s*\$?(\w+)\s*=\s*(['\"`])([^'\"`\n]*)\2", text)}
    for m in JS_CHANGE.finditer(text):
        parts = re.findall(r"(['\"`])([^'\"`\n]*)\1|([\w.$\[\]]+)", m.group(2))
        k = 1 if m.group(1).startswith(("copy", "cp")) else 0
        for q, s, ident in parts[k:k + 1] if not m.group(1).startswith("rename") else parts[:2]:
            if q:
                _target(res, s, "${" not in s, cwd, WRITE, m.group(1))
            elif ident in named:
                _target(res, named[ident], True, cwd, WRITE, m.group(1))
            else:
                res.add(None, WRITE, m.group(1))
                res.named += named_paths(text)


# ---------------------------------------------------------------- Python: what its calls write, followed to the path
def _python_call(c, args, cwd, res, exempt, depth):
    k = 0
    while k < len(args):
        w = args[k][0]
        if w == "-c":
            if k + 1 < len(args):
                _python(args[k + 1][0], [a[0] for a in args[k + 2:]], cwd, res, None, exempt, depth)
            return
        if w == "-m":
            return
        if w in ("-X", "-W"):
            k += 2
            continue
        if w == "-" or not w.startswith("-"):
            break
        k += 1
    if k < len(args) and args[k][0] != "-":
        _script(args[k], args[k + 1:], cwd, res, exempt, depth, "py")
    elif c.heredoc is not None:
        _python(c.heredoc, [a[0] for a in args[k + 1:]], cwd, res, None, exempt, depth)


OS_CHANGES = {"remove": (DELETE, (0,)), "unlink": (DELETE, (0,)), "rmdir": (DELETE, (0,)), "removedirs": (DELETE, (0,)),
              "rename": (MOVE, (0, 1)), "renames": (MOVE, (0, 1)), "replace": (MOVE, (0, 1)), "truncate": (WRITE, (0,)),
              "makedirs": (WRITE, (0,)), "mkdir": (WRITE, (0,)), "chmod": (WRITE, (0,)), "utime": (WRITE, (0,)),
              "symlink": (WRITE, (1,)), "link": (WRITE, (1,))}
SHUTIL_CHANGES = {"move": (MOVE, (0, 1)), "rmtree": (DELETE, (0,)), "copy": (WRITE, (1,)), "copy2": (WRITE, (1,)),
                  "copyfile": (WRITE, (1,)), "copytree": (WRITE, (1,)), "unpack_archive": (WRITE, (1,)),
                  "make_archive": (WRITE, (0,))}
PATH_METHODS = {"write_text": WRITE, "write_bytes": WRITE, "unlink": DELETE, "rmdir": DELETE, "touch": WRITE,
                "mkdir": WRITE, "chmod": WRITE}


class _Py:
    """The paths a Python text's file calls can reach. Each name is followed to what it is given in its own function
    (then the module), and a function's parameter to what it is called with."""

    def __init__(self, tree, args, cwd, path):
        self.args, self.cwd, self.path = args, cwd, path
        self.scopes, self.calls, self.scope_of, self.params = {None: {}}, {}, {}, {}
        self._visit(tree, None)

    def _visit(self, node, scope):
        for ch in ast.iter_child_nodes(node):
            inner = scope
            self.scope_of[id(ch)] = scope
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)):
                inner = ch
                self.scopes[ch] = {}
                names = [a.arg for a in ch.args.posonlyargs + ch.args.args]
                self.params[ch] = (ch.name, names[1:] if names[:1] in (["self"], ["cls"]) else names, ch.args)
            elif isinstance(ch, ast.Assign):
                for t in ch.targets:
                    self._bind(t, ch.value, scope)
            elif isinstance(ch, (ast.AnnAssign, ast.NamedExpr)) and ch.value is not None:
                self._bind(ch.target, ch.value, scope)
            elif isinstance(ch, (ast.For, ast.comprehension)):
                self._bind(ch.target, ch.iter, scope)
            elif isinstance(ch, ast.With):
                for it in ch.items:
                    if it.optional_vars is not None:
                        self._bind(it.optional_vars, it.context_expr, scope)
            elif isinstance(ch, ast.Call):
                nm = ch.func.id if isinstance(ch.func, ast.Name) else getattr(ch.func, "attr", None)
                self.calls.setdefault(nm, []).append(ch)
            self._visit(ch, inner)

    def _bind(self, target, value, scope):
        if isinstance(target, ast.Name):
            self.scopes[scope].setdefault(target.id, []).append(value)
        elif isinstance(target, ast.Attribute):                # self.x: one name for the whole text
            self.scopes[None].setdefault("." + target.attr, []).append(value)
        elif isinstance(target, (ast.Tuple, ast.List)):
            same = isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(target.elts)
            for k, t in enumerate(target.elts):
                self._bind(t, value.elts[k] if same else value, scope)

    def given(self, name, scope):
        """The expressions a name can hold, as [(expression, its scope)]."""
        if scope is not None and name in self.scopes[scope]:
            return [(v, scope) for v in self.scopes[scope][name]]
        if scope is not None and name in [a.arg for a in self.params[scope][2].args + self.params[scope][2].kwonlyargs]:
            fn, names, _ = self.params[scope]
            out = []
            for call in self.calls.get(fn, []):
                at = self.scope_of.get(id(call))
                if name in names and names.index(name) < len(call.args):
                    out.append((call.args[names.index(name)], at))
                out += [(k.value, at) for k in call.keywords if k.arg == name]
            return out
        outer = self.scope_of.get(id(scope)) if scope is not None else None
        if scope is not None and outer is not None:
            return self.given(name, outer)
        return [(v, None) for v in self.scopes[None].get(name, [])]

    def value(self, e, scope, seen=()):
        """The exact text of a path expression, or None."""
        if len(seen) > 12 or id(e) in seen:
            return None
        seen = seen + (id(e),)
        if isinstance(e, ast.Constant):
            return e.value if isinstance(e.value, str) else None
        if isinstance(e, ast.Name):
            if e.id == "__file__":
                return self.path
            got = self.given(e.id, scope)
            return self.value(got[0][0], got[0][1], seen) if len(got) == 1 else None
        if isinstance(e, ast.Attribute):
            if e.attr == "parent":
                v = self.value(e.value, scope, seen)
                return os.path.dirname(v) if v else None
            got = self.given("." + e.attr, None)
            return self.value(got[0][0], got[0][1], seen) if len(got) == 1 else None
        if isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Div, ast.Add)):
            a, b = self.value(e.left, scope, seen), self.value(e.right, scope, seen)
            if a is None or b is None:
                return None
            return a + b if isinstance(e.op, ast.Add) else os.path.join(a, plain_path(b))
        if isinstance(e, ast.JoinedStr):
            parts = [self.value(v.value if isinstance(v, ast.FormattedValue) else v, scope, seen) for v in e.values]
            return None if None in parts else "".join(parts)
        if isinstance(e, ast.Subscript):
            if getattr(e.value, "attr", "") == "argv" and isinstance(e.slice, ast.Constant) and \
                    isinstance(e.slice.value, int):
                k = e.slice.value
                return (self.path if k == 0 else self.args[k - 1] if 0 < k <= len(self.args) else None)
            return None
        if isinstance(e, ast.Call):
            nm = getattr(e.func, "attr", None) or getattr(e.func, "id", None)
            if nm in ("Path", "PurePath", "WindowsPath", "join", "str", "fspath", "abspath", "normpath", "realpath",
                      "expanduser", "resolve", "absolute", "as_posix", "dirname"):
                own = [e.func.value] if not e.args and isinstance(e.func, ast.Attribute) else list(e.args)
                parts = [self.value(a, scope, seen) for a in own]
                if not parts or None in parts:
                    return None
                v = os.path.join(*map(plain_path, parts))
                return os.path.dirname(v) if nm == "dirname" else v
            if nm == "home":
                return os.path.expanduser("~")
            if nm == "getcwd" or nm == "cwd":
                return self.cwd
        return None

    def reached(self, e, scope, seen=None):
        """Every text a path expression can be made of (its names followed all the way)."""
        seen = set() if seen is None else seen
        if id(e) in seen or len(seen) > 400:
            return []
        seen.add(id(e))
        out = []
        if isinstance(e, ast.Constant) and isinstance(e.value, str):
            return [e.value]
        if isinstance(e, ast.Attribute) and e.attr == "argv":
            return list(self.args)
        if isinstance(e, ast.Name):
            if e.id == "__file__":
                return [self.path or ""]
            for v, s in self.given(e.id, scope):
                out += self.reached(v, s, seen)
            return out
        if isinstance(e, ast.Attribute):
            for v, s in self.given("." + e.attr, None):
                out += self.reached(v, s, seen)
        if isinstance(e, ast.Call) and getattr(e.func, "attr", "") in ("read", "read_text", "read_bytes", "loads", "load",
                                                                       "mkdtemp", "gettempdir"):
            return out                                         # what a file holds isn't where it is
        if isinstance(e, ast.Call) and getattr(e.func, "attr", "") in ("parse_args", "parse_known_args"):
            return out + list(self.args)
        for ch in ast.iter_child_nodes(e):
            out += self.reached(ch, scope, seen)
        return out


def _python(text, args, cwd, res, path, exempt, depth):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        if re.search(r"write_text|write_bytes|unlink|rmtree|os\.re(move|name)|shutil\.move|open\([^)]*['\"][wax]", text):
            res.add(None, WRITE, "a Python text that can't be read")
            res.named += named_paths(text) + [a for a in args if is_abs(a)]
        return
    py = _Py(tree, args, cwd, path)

    def hit(e, scope, what, via):
        v = py.value(e, scope)
        if v is not None:
            _target(res, v, True, cwd, what, via)
            return
        for s in py.reached(e, scope):                         # not exactly known: any outside path it is made of
            if ROOTED.match(s) and "\n" not in s:              # a whole path, not a piece such as "/x.json"
                _target(res, s, True, cwd, what, via)

    def mode_of(call, k):
        m = call.args[k] if len(call.args) > k else next((x.value for x in call.keywords if x.arg == "mode"), None)
        return m.value if isinstance(m, ast.Constant) and isinstance(m.value, str) else "" if m is None else "w"

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        scope = py.scope_of.get(id(node))
        f = node.func
        nm = f.id if isinstance(f, ast.Name) else getattr(f, "attr", "")
        owner = getattr(f.value, "id", None) if isinstance(f, ast.Attribute) else None
        if nm == "open" and (isinstance(f, ast.Name) or owner in ("io", "codecs", "gzip", "os")):
            if node.args and re.search(r"[wax+]", mode_of(node, 1)):
                hit(node.args[0], scope, WRITE, "open")
        elif nm == "open" and re.search(r"[wax+]", mode_of(node, 0)):
            hit(f.value, scope, WRITE, "open")
        elif owner == "os" and nm in OS_CHANGES or owner == "shutil" and nm in SHUTIL_CHANGES:
            what, which = (OS_CHANGES if owner == "os" else SHUTIL_CHANGES)[nm]
            for k in which:
                if k < len(node.args):
                    hit(node.args[k], scope, what, nm)
            for kw in node.keywords:
                if kw.arg in ("dst", "path", "extract_dir") or kw.arg == "src" and 0 in which:
                    hit(kw.value, scope, what, nm)
        elif isinstance(f, ast.Attribute) and nm in PATH_METHODS and owner not in ("os", "shutil"):
            hit(f.value, scope, PATH_METHODS[nm], nm)
        elif isinstance(f, ast.Attribute) and nm in ("rename", "replace") and len(node.args) == 1 and owner not in (
                "os", "dataclasses"):
            hit(f.value, scope, MOVE, nm)                      # Path.rename ( one argument; a text's replace has two )
            hit(node.args[0], scope, MOVE, nm)
        elif owner in ("subprocess", "os") and nm in ("run", "call", "check_call", "check_output", "Popen", "system",
                                                      "popen", "startfile") and node.args and nm != "startfile":
            a = node.args[0]
            if isinstance(a, (ast.List, ast.Tuple)):
                c2 = Cmd()
                for x in a.elts:
                    v = py.value(x, scope)
                    c2.words.append((v or "", v is not None, True))
                if c2.words and c2.words[0][0]:
                    _command(c2, cwd, False, res, exempt, depth + 1, {})
            else:
                v = py.value(a, scope)
                if v:
                    _shell(v, cwd, False, res, exempt, depth + 1, {})
