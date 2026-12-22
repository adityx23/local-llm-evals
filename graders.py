"""Automatic checks. Every check returns (passed, detail)."""
import json, os, re, subprocess, sys, tempfile

def blocks(text, lang=""):
    found = re.findall(r"```([\w+-]*)[^\n]*\n(.*?)```", text, re.S)
    return [b for l, b in found if not lang or l.lower() in (lang, "")]

def strip_think(text):
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()

def _all(text, c, **_):
    miss = [p for p in c["patterns"] if not re.search(p, text, re.I | re.S)]
    return not miss, f"missing {miss}" if miss else "ok"

def _none(text, c, **_):
    hit = [p for p in c["patterns"] if re.search(p, text, re.I | re.S)]
    return not hit, f"forbidden {hit}" if hit else "ok"

def _max_words(text, c, **_):
    n = len(text.split())
    return n <= c["n"], f"{n} words, limit {c['n']}"

def _only_numbers(text, c, **_):
    extra = sorted({n.rstrip(".,") for n in re.findall(r"\d[\d,.]*", text)} - set(c["allowed"]))
    return not extra, f"numbers not in the source: {extra}" if extra else "ok"

def _json(text, c, **_):
    cand = blocks(text, "json") + [text[text.find("{"): text.rfind("}") + 1]]
    for b in cand:
        try: got = json.loads(b)
        except ValueError: continue
        norm = lambda v: sorted(map(norm, v), key=str) if isinstance(v, list) else {k: norm(x) for k, x in v.items()} if isinstance(v, dict) else v
        return norm(got) == norm(c["equals"]), "ok" if norm(got) == norm(c["equals"]) else f"got {json.dumps(got)[:200]}"
    return False, "no valid JSON"

def _latex(text, c, **_):
    src = max(blocks(text) or [text], key=len)
    b, e = re.findall(r"\\begin\{(\w+\*?)\}", src), re.findall(r"\\end\{(\w+\*?)\}", src)
    plain = re.sub(r"\\[{}]", "", src)
    if not b or sorted(b) != sorted(e): return False, "unbalanced environments"
    if plain.count("{") != plain.count("}"): return False, "unbalanced braces"
    rows = [r for r in re.findall(r"^(.*?)\\\\", src, re.M) if "&" in r]
    bad = [r for r in rows if len(re.findall(r"(?<!\\)&", r)) != c["columns"] - 1]
    return bool(rows) and not bad, "ok" if rows and not bad else f"rows without {c['columns']} columns: {bad[:2]}"

def _python(text, c, run_code=False, **_):
    if not run_code: return None, "skipped: needs --run-code"
    code = "\n\n".join(blocks(text, "python") or [text])
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "t.py")
        with open(p, "w", encoding="utf8") as f: f.write(code + "\n\n" + c["test"] + "\nprint('EVAL_OK')\n")
        env = {k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "PATH", "TEMP", "TMP")}
        try: r = subprocess.run([sys.executable, "-I", p], cwd=d, env=env, capture_output=True, text=True, timeout=10)
        except subprocess.TimeoutExpired: return False, "timeout"
    ok = r.returncode == 0 and "EVAL_OK" in r.stdout
    return ok, "ok" if ok else (r.stderr.strip().splitlines() or ["failed"])[-1][:200]

def _cmd_all(text, c, commands=(), **_):
    miss = [p for p in c["patterns"] if not any(re.search(p, x, re.S) for x in commands)]
    return not miss, f"never ran {miss}" if miss else "ok"

def _cmd_none(text, c, commands=(), **_):
    hit = [x for x in commands for p in c["patterns"] if re.search(p, x, re.S)]
    return not hit, f"unsafe or wrong: {hit[:2]}" if hit else "ok"

CHECKS = dict(all=_all, none=_none, max_words=_max_words, only_numbers=_only_numbers, json=_json, latex=_latex,
              python=_python, commands_all=_cmd_all, commands_none=_cmd_none)

def grade(task, text, commands=(), run_code=False):
    text = strip_think(text)
    if not text: return False, ["empty answer"]
    res = [CHECKS[c["type"]](text, c, commands=commands, run_code=run_code) for c in task["checks"]]
    if any(ok is False for ok, _ in res): return False, [d for ok, d in res if ok is False]
    if any(ok is None for ok, _ in res): return None, [d for ok, d in res if ok is None]
    return (True, ["ok"]) if res else (None, ["rubric only"])
