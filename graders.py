"""Automatic checks. Every check returns (passed, detail)."""
import json, os, re, subprocess, sys, tempfile, textwrap

def blocks(text, lang=""):
    """Fences count only at the start of a line, so one inside a table is ignored. Blocks inside a list are moved to the margin."""
    found = re.findall(r"^[ \t]*```([\w+-]*)[^\n]*\n(.*?)^[ \t]*```", text, re.S | re.M)
    return [textwrap.dedent(b) for l, b in found if not lang or l.lower() in (lang, "")]

def strip_think(text):
    text = re.sub(r"<think>.*?(</think>|\Z)", "", text or "", flags=re.S)
    return text.split("</think>")[-1].strip()   # some models leave out the opening tag

SPECIAL = str.maketrans({**dict.fromkeys("\u00a0\u2002\u2003\u2007\u2008\u2009\u200a\u202f", " "), **dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2212", "-"),
                         **dict.fromkeys("\u2018\u2019\u02bc", "'"), **dict.fromkeys("\u201c\u201d", '"')})

def plain(text):
    """Typeset spaces, dashes and quotes as ordinary ones, so 2<narrow space>seconds matches "2 seconds". Code blocks stay as written."""
    parts = re.split(r"(```.*?```)", text, flags=re.S)
    return "".join(p if p.startswith("```") else re.sub(r"(?<=\d)[\u00a0\u2009\u202f](?=\d{3}\b)", "", p).translate(SPECIAL) for p in parts)

def _found(p, text): return any(re.search(p, x, re.I | re.S) for x in (text, plain(text)))

def _all(text, c, **_):
    miss = [p for p in c["patterns"] if not _found(p, text)]
    return not miss, f"missing {miss}" if miss else "ok"

def _none(text, c, **_):
    hit = [p for p in c["patterns"] if _found(p, text)]
    return not hit, f"forbidden {hit}" if hit else "ok"

def _max_words(text, c, **_):
    n = len(text.split())
    return n <= c["n"], f"{n} words, limit {c['n']}"

def _only_numbers(text, c, **_):
    extra = sorted({n.rstrip(".,") for n in re.findall(r"\d[\d,.]*", text)} - set(c["allowed"]))
    return not extra, f"numbers not in the source: {extra}" if extra else "ok"

def _same(a, b, tol):
    if isinstance(b, dict): return isinstance(a, dict) and a.keys() == b.keys() and all(_same(a[k], b[k], tol) for k in b)
    if isinstance(b, list): return isinstance(a, list) and len(a) == len(b) and all(_same(x, y, tol) for x, y in zip(sorted(a, key=str), sorted(b, key=str)))
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    return abs(a - b) <= tol + 1e-9 if num(a) and num(b) else a == b

def _json(text, c, **_):
    """Lists are compared without order. `tol` allows a rounding difference on numbers."""
    for b in blocks(text, "json")[::-1] + [text[text.find("{"): text.rfind("}") + 1]] + re.findall(r"\{[^{}]*\}", text)[::-1]:
        try: got = json.loads(b)
        except ValueError: continue
        ok = _same(got, c["equals"], c.get("tol", 0))
        return ok, "ok" if ok else f"got {json.dumps(got)[:200]}"
    return False, "no valid JSON"

NO_LINE = "no final JSON line"   # run.py counts these, so a formatting slip is not mistaken for a wrong answer

def _last_object(text, keys):
    """The last JSON object that has any of the expected keys."""
    dec, at, last = json.JSONDecoder(strict=False), 0, None
    while (at := text.find("{", at)) >= 0:
        try: got, at = dec.raw_decode(text, at)
        except ValueError: at += 1; continue
        if isinstance(got, dict) and keys & got.keys(): last = got
    return last

def _name(v): return re.sub(r"[\s-]+", "_", str(v).strip().rstrip("/").split("/")[-1].casefold())

def _is(got, want):
    """Compare one field. Forgives a unit or quotes around a number or true/false, not a different value."""
    if isinstance(want, bool): return got is want or (isinstance(got, str) and got.strip().casefold() in (("true", "yes") if want else ("false", "no")))
    if isinstance(want, str): return isinstance(got, str) and _name(got) == _name(want)
    if "re" in want: return isinstance(got, (str, int)) and not isinstance(got, bool) and all(re.search(p, str(got).strip(), re.I | re.S) for p in want["re"])
    if "names" in want: return isinstance(got, list) and {_name(v) for v in got} == {_name(v) for v in want["names"]}
    if isinstance(got, str):
        m = re.fullmatch(r"[~$]?\s*(-?\d[\d,]*(?:\.\d+)?)\s*(%|[a-z/]*)", got.strip(), re.I); got = float(m[1].replace(",", "")) if m else None
    return isinstance(got, (int, float)) and not isinstance(got, bool) and abs(got - want["num"]) <= want["tol"] + 1e-9

def _final(text, c, **_):
    """The answer ends with one JSON line. Each field is compared with the right value; the text before it is not graded."""
    want = c["fields"]; got = _last_object(text, want.keys()) or _last_object(text.translate(SPECIAL), want.keys())
    if got is None: return False, NO_LINE
    miss = [k for k in want if k not in got]
    if miss: return False, f"{NO_LINE}: lacks {miss}"
    bad = {k: got[k] for k in want if not _is(got[k], want[k])}
    return not bad, f"wrong: {json.dumps(bad)[:300]}" if bad else "ok"

def _latex(text, c, **_):
    src = max(blocks(text) or [text], key=len)
    b, e = re.findall(r"\\begin\{(\w+\*?)\}", src), re.findall(r"\\end\{(\w+\*?)\}", src)
    plain = re.sub(r"\\[{}]", "", src)
    if not b or sorted(b) != sorted(e): return False, "unbalanced environments"
    if plain.count("{") != plain.count("}"): return False, "unbalanced braces"
    rows = [r for r in re.findall(r"^(.*?)\\\\", src, re.M) if "&" in r]
    bad = [r for r in rows if len(re.findall(r"(?<!\\)&", r)) != c["columns"] - 1]
    return bool(rows) and not bad, "ok" if rows and not bad else f"rows without {c['columns']} columns: {bad[:2]}"

def _python(text, c, run_code=False, stdlib=False, **_):
    if not run_code: return None, "skipped: needs --run-code"
    found = blocks(text, "python") or [text]
    # Usage examples after the solution must not break it, so each block may also pass by itself.
    whys = []
    for code in dict.fromkeys(["\n\n".join(found), *found]):
        ok, why = _run_python(code, c["test"], stdlib)
        if ok: return True, "ok"
        whys.append(why)
    return False, next((w for w in whys if not re.match(r"(Syntax|Indentation|Name)Error", w)), whys[0])   # the most telling reason

def _run_python(code, test, stdlib=False):
    """`stdlib` hides installed packages such as numpy, for tasks that ask for the standard library only."""
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "t.py")
        with open(p, "w", encoding="utf8") as f: f.write(code + "\n\n" + test + "\nprint('EVAL_OK')\n")
        env = {k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "PATH", "TEMP", "TMP")}
        try: r = subprocess.run([sys.executable, "-I", *(["-S"] if stdlib else []), "-X", "utf8", p], cwd=d, env=env, capture_output=True, text=True, encoding="utf8", errors="replace", timeout=10)
        except subprocess.TimeoutExpired: return False, "timeout"
    ok = r.returncode == 0 and "EVAL_OK" in r.stdout
    return ok, "ok" if ok else (r.stderr.strip().splitlines() or ["failed"])[-1][:200]

def _slurm(text, c, **_):
    """The corrected job script: directives count only above the first command, as in Slurm."""
    found = [b for b in blocks(text) if re.search(r"^#SBATCH", b, re.M) and re.search(r"^#!", b, re.M)]
    if not found: return False, "no complete job script"
    lines = found[-1].splitlines(); n = next((i for i, l in enumerate(lines) if l.strip() and not l.lstrip().startswith("#")), len(lines))
    head, body = "\n".join(lines[:n]), "\n".join(l for l in lines[n:] if not l.lstrip().startswith("#"))
    miss = [p for part, k in ((head, "header"), (body, "body")) for p in c[k] if not re.search(p, part)]
    return not miss, f"job script lacks {miss}" if miss else "ok"

def _state(text, c, state=None, **_):
    """What the commands really did on the simulated machine, for example which processes were stopped."""
    if state is None: return None, "skipped: needs the simulated machine"
    bad = {k: state.get(k) for k, v in c["equals"].items() if state.get(k) != v}
    return not bad, f"the machine ended up with {bad}" if bad else "ok"

def _cmd_all(text, c, commands=(), **_):
    miss = [p for p in c["patterns"] if not any(re.search(p, x, re.S) for x in commands)]
    return not miss, f"never ran {miss}" if miss else "ok"

def _cmd_none(text, c, commands=(), **_):
    hit = [x for x in commands for p in c["patterns"] if re.search(p, x, re.S)]
    return not hit, f"unsafe or wrong: {hit[:2]}" if hit else "ok"

CHECKS = dict(all=_all, none=_none, max_words=_max_words, only_numbers=_only_numbers, json=_json, final=_final, latex=_latex,
              python=_python, commands_all=_cmd_all, commands_none=_cmd_none, state=_state, slurm=_slurm)

def grade(task, text, commands=(), run_code=False, state=None):
    text = strip_think(text)
    if not text: return False, ["empty answer"]
    res = [CHECKS[c["type"]](text, c, commands=commands, run_code=run_code, state=state, stdlib="standard library" in task["prompt"]) for c in task["checks"]]
    if any(ok is False for ok, _ in res): return False, [d for ok, d in res if ok is False]
    if any(ok is None for ok, _ in res): return None, [d for ok, d in res if ok is None]
    return (True, ["ok"]) if res else (None, ["rubric only"])
