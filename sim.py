"""Simulated shell. Nothing here executes on the real machine."""
import re
TOOL = {"type": "function", "function": {"name": "run_command", "description": "Run a shell command on the Linux lab machine and return its output.",
        "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}}

class Shell:
    def __init__(self, env):
        self.rules, self.flags, self.commands = env["rules"], set(), []
    def run(self, command):
        self.commands.append(command)
        out = []
        for r in self.rules:
            if re.search(r["match"], command, re.S) and set(r.get("when", [])) <= self.flags and not set(r.get("unless", [])) & self.flags:
                self.flags |= set(r.get("set", []))
                if r["output"]: out.append(r["output"])
                if not r.get("continue"): break
        else:
            if not out: return f"bash: no simulated output for: {command[:80]}"
        return "\n".join(out) or "(no output)"
