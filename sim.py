"""Simulated shell. Nothing here executes on the real machine.
A task can define `rules` (regex -> canned output, with flags) and `files` (a small read-only file system)."""
import fnmatch, posixpath, re, shlex
TOOL = {"type": "function", "function": {"name": "run_command", "description": "Run a shell command on the Linux lab machine and return its output.",
        "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}}

class Files:
    """Enough of cat, head, tail, sed -n, grep, ls, find, wc, cd, pwd and pipes to read a project."""
    def __init__(self, files):
        self.f = files; self.cwd = posixpath.commonpath(list(files)) if len(files) > 1 else "/"
        if self.cwd in files: self.cwd = posixpath.dirname(self.cwd)
        self.home = self.cwd
    def path(self, p): return posixpath.normpath(posixpath.join(self.cwd, re.sub(r"^~", "/home/lab", p)))
    def under(self, p): return sorted(x for x in self.f if x == p or x.startswith(p.rstrip("/") + "/"))
    def expand(self, p):
        full = self.path(p)
        if not re.search(r"[*?\[]", p): return [full]
        depth = full.count("/"); names = {"/".join(x.split("/")[:depth + 1]) for x in self.f if x.count("/") >= depth}
        return sorted(n for n in names if fnmatch.fnmatch(n, full)) or [full]
    def run(self, command):
        command = re.sub(r"\s*(2>\s*/dev/null|2>&1|\|\|\s*true)", "", command); out = []
        for part in re.split(r"\s*(?:&&|;|\n)\s*", command.strip()):
            if not part: continue
            text = None
            for stage in re.split(r"(?<!\\)\|(?=(?:[^'\"]|'[^']*'|\"[^\"]*\")*$)", part):
                try: text = self.one(shlex.split(stage), text)
                except ValueError as e: text = f"bash: {e}"
                if text is None: return None
            if text: out.append(text)
        return "\n".join(out) or "(no output)"
    def one(self, a, stdin):
        if not a: return None
        cmd, opts, args, i = a[0], [], [], 1
        takes = {"head": "nc", "tail": "nc", "grep": "ABCme"}.get(cmd, "")
        while i < len(a):
            if a[i].startswith("-") and len(a[i]) > 1 and cmd != "find":
                opts.append(a[i])
                if len(a[i]) == 2 and a[i][1] in takes and i + 1 < len(a): i += 1; opts[-1] += a[i]
            else: args.append(a[i])
            i += 1
        flags = "".join(o[1:] for o in opts if not o.startswith("--"))
        if cmd == "pwd": return self.cwd
        if cmd == "cd":
            p = self.path(args[0] if args else "/home/lab")
            if not self.under(p) or p in self.f: return f"bash: cd: {args[0]}: No such file or directory"
            self.cwd = p; return ""
        if cmd == "ls":
            out, many = [], len(args) > 1
            for p in [q for x in (args or ["."]) for q in self.expand(x)]:
                hit = self.under(p)
                if not hit: out.append(f"ls: cannot access '{p}': No such file or directory"); continue
                if p in self.f: out.append(p); continue
                if "R" in flags: out += hit; continue
                if many: out.append(p + ":")
                out += sorted({x[len(p.rstrip("/")) + 1:].split("/")[0] + ("/" if "/" in x[len(p.rstrip("/")) + 1:] else "") for x in hit})
            return "\n".join(out)
        if cmd in ("find", "tree"):
            root = self.path(args[0]) if args and not args[0].startswith("-") else self.cwd
            pats = [args[k + 1] for k, x in enumerate(args[:-1]) if x in ("-name", "-iname", "-path")]
            if any(x in args for x in ("-exec", "-delete", "-type")) and "f" not in args: return None
            return "\n".join(x for x in self.under(root) if all(fnmatch.fnmatch(x.lower(), "*" + q.lower().lstrip("*") if q.startswith("*") else "*/" + q.lower()) for q in pats))
        if cmd in ("cat", "head", "tail", "wc", "nl", "less", "sed", "sort", "uniq"):
            script = args.pop(0) if cmd == "sed" and args else ""
            texts = [stdin] if not args and stdin is not None else []
            for p in [q for x in args for q in self.expand(x)]:
                if p not in self.f: texts.append(f"{cmd}: {p}: " + ("Is a directory" if self.under(p) else "No such file or directory"))
                else: texts.append(self.f[p])
            lines = "\n".join(texts).split("\n"); n = re.search(r"n?(\d+)", flags); n = int(n[1]) if n else 10
            if cmd == "head": lines = lines[:n]
            if cmd == "tail": lines = lines[-n:]
            if cmd == "wc": lines = [str(len(lines))]
            if cmd == "sort": lines = sorted(lines)
            if cmd == "uniq": lines = [x for k, x in enumerate(lines) if not k or x != lines[k - 1]]
            if cmd == "sed":
                m = re.fullmatch(r"(\d+)(?:,(\d+|\$))?p", script)
                if not m or "n" not in flags or "i" in flags: return None
                lines = lines[int(m[1]) - 1: len(lines) if m[2] == "$" else int(m[2] or m[1])]
            return "\n".join(lines)
        if cmd in ("grep", "egrep", "rg"):
            pat = next((o[2:] for o in opts if o.startswith("-e") and len(o) > 2), None)
            if pat is None:
                if not args: return None
                pat = args.pop(0)
            if cmd == "grep" and "E" not in flags and "P" not in flags: pat = pat.replace("\\|", "|").replace("\\(", "(").replace("\\)", ")") if "\\" in pat else re.sub(r"([|(){}+?])", r"\\\1", pat)
            if "F" in flags: pat = re.escape(pat)
            try: rx = re.compile(pat, re.I if "i" in flags else 0)
            except re.error: return "grep: invalid pattern"
            if not args and stdin is not None: src = [("", stdin)]
            else: src = [(x, self.f[x]) for p in (args or ["."]) for q in self.expand(p) for x in self.under(q)]
            m = re.search(r"[AC](\d+)", " ".join(opts)); after = int(m[1]) if m else 0
            m = re.search(r"[BC](\d+)", " ".join(opts)); before = int(m[1]) if m else 0
            out = []
            for name, t in src:
                L = t.split("\n"); hits = [k for k, x in enumerate(L) if bool(rx.search(x)) != ("v" in flags)]
                if "l" in flags: out += [name] if hits else []; continue
                show = sorted({j for k in hits for j in range(max(0, k - before), min(len(L), k + after + 1))})
                out += [(f"{name}:" if len(src) > 1 else "") + (f"{k + 1}:" if "n" in flags else "") + L[k] for k in show]
            return "\n".join(out)
        if cmd == "echo": return " ".join(args)
        return None

class Shell:
    def __init__(self, env):
        self.rules, self.flags, self.commands = env.get("rules", []), set(), []
        self.files = Files(env["files"]) if env.get("files") else None
    def run(self, command):
        self.commands.append(command)
        if not self.files or re.search(r"\b(for|while|if)\b.*\b(do|then)\b", command, re.S): return self.one(command)
        # With a file system, run each part of a compound command on its own so no output is lost.
        parts = [p for p in re.split(r"\s*(?:&&|;|\n)\s*(?=(?:[^'\"]|'[^']*'|\"[^\"]*\")*$)", command) if p.strip()]
        outs = [x for x in (self.one(p) for p in parts) if x != "(no output)"]
        return "\n".join(outs) or "(no output)"
    def one(self, command):
        out, seen = [], command
        if self.files and self.files.cwd != self.files.home: seen += "  # in " + self.files.cwd
        for r in self.rules:
            if re.search(r["match"], seen, re.S) and set(r.get("when", [])) <= self.flags and not set(r.get("unless", [])) & self.flags:
                self.flags |= set(r.get("set", []))
                if r["output"]: out.append(r["output"])
                if not r.get("continue"): break
        else:
            if not out:
                got = self.files.run(command) if self.files else None
                return got if got is not None else f"bash: no simulated output for: {command[:80]}"
        return "\n".join(out) or "(no output)"
