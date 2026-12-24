"""Simulated shell for the agent tasks. Commands run on an imaginary Linux machine inside Node.js (see shell/), never on this computer."""
import json, os, pathlib, queue, shutil, subprocess, threading
HERE = pathlib.Path(__file__).resolve().parent / "shell"
TOOL = {"type": "function", "function": {"name": "run_command", "description": "Run a shell command on the Linux lab machine and return its output.",
        "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}}

def node():
    exe = os.environ.get("EVAL_NODE") or shutil.which("node")
    if not exe: raise RuntimeError("The shell tasks need Node.js 20.19 or newer: put node on PATH or set EVAL_NODE to its full path.")
    if not (HERE / "node_modules" / "just-bash").is_dir(): raise RuntimeError("Run this once: cd shell && npm ci --ignore-scripts")
    return exe

class Shell:
    """One machine for one task. `env` holds the name of a world in shell/worlds.mjs and optional text files."""
    def __init__(self, env):
        self.commands, self.lines = [], queue.Queue()
        self.p = subprocess.Popen([node(), str(HERE / "shell.mjs")], cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf8",
                                  env={k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "PATH", "TEMP", "TMP", "HOME")})
        threading.Thread(target=self._read, daemon=True).start()
        self._ask(world=env["world"], files=env.get("files", {}))
    def _read(self):
        for line in self.p.stdout: self.lines.put(line)
        self.lines.put("")
    def _ask(self, **q):
        self.p.stdin.write(json.dumps(q) + "\n"); self.p.stdin.flush()
        try: line = self.lines.get(timeout=60)
        except queue.Empty: line = ""
        r = json.loads(line) if line else {"error": "the simulated machine stopped responding"}
        if "error" in r: self.close(); raise RuntimeError("simulated shell: " + r["error"])
        return r
    def run(self, command):
        self.commands.append(command); return self._ask(command=command)["output"]
    def state(self):
        """What the commands did: processes killed, files changed, and so on."""
        return self._ask(state=True)["state"]
    def close(self):
        if self.p.poll() is None: self.p.kill()
        self.p.wait(); self.p.stdin.close(); self.p.stdout.close()
    def __del__(self):
        if getattr(self, "p", None) and self.p.poll() is None: self.p.kill()
    def __enter__(self): return self
    def __exit__(self, *a): self.close()

def replay(env, commands):
    """Final state after running `commands` on a fresh machine."""
    with Shell(env) as s:
        for c in commands: s.run(c)
        return s.state()
