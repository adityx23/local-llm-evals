"""python -m unittest discover tests"""
import json, pathlib, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
R = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
import graders, run, sim
D = json.loads((R / "tasks.json").read_text(encoding="utf8")); X = json.loads((R / "tests/examples.json").read_text(encoding="utf8"))

class Graders(unittest.TestCase):
    def test_examples(self):
        for t in D["tasks"]:
            for kind, want in (("good", True), ("bad", False)):
                e = X[t["id"]][kind]; e = e if isinstance(e, dict) else {"text": e, "commands": []}
                with self.subTest(t["id"], kind=kind):
                    ok, why = graders.grade(t, e["text"], e["commands"], run_code=True); self.assertIs(ok, want, why)
    def test_shape(self):
        self.assertEqual(len({t["id"] for t in D["tasks"]}), len(D["tasks"])); self.assertEqual(sum(D["weights"].values()), 100)
        for t in D["tasks"]: self.assertIn(t["category"], D["weights"]); self.assertTrue(t["rubric"] and t["source"] and t["kind"]); self.assertIn(t["difficulty"], run.LEVELS)
    def test_code_needs_opt_in(self):
        t = next(t for t in D["tasks"] if t["id"] == "code-ate"); self.assertIsNone(graders.grade(t, X["code-ate"]["good"])[0])
    def test_code_may_print_any_symbol(self):
        """Used to crash the grader on Windows when Python ran in UTF-8 mode."""
        code = "```python\nx = 1\nprint('a\u00b7b \u2192 \u2713')\nimport sys; sys.stdout.buffer.write(bytes([0xb7, 0xff]))\n```"
        self.assertTrue(graders._python(code, {"test": "assert x == 1"}, run_code=True)[0])
    def test_typeset_characters_match(self):
        """Some models write narrow spaces, non-breaking hyphens and curly quotes."""
        ok = lambda text, *p: graders._all(text, {"patterns": p})[0]
        self.assertTrue(ok("a 2\u202fsecond horizon", r"\b2 ?s")); self.assertTrue(ok("it can\u2019t start", "can't")); self.assertTrue(ok("uses 1\u202f000 episodes", "1,?000"))
        self.assertTrue(ok("a hand\u2011eye step", "hand-eye")); self.assertFalse(graders._none("it can\u2019t start", {"patterns": ["can't"]})[0])
        self.assertFalse(ok("```bash\nrun \u2011\u2011fast\n```", "--fast")); self.assertFalse(ok("a 3\u202fsecond horizon", r"\b2 ?s")); self.assertFalse(ok("after, then\u202fbefore", "before.*after"))
    def test_thinking_is_ignored(self):
        t = next(t for t in D["tasks"] if t["id"] == "hw-sales-tax"); self.assertFalse(graders.grade(t, "<think>1524.20</think> no idea")[0])

class Decisions(unittest.TestCase):
    def test_shape(self):
        q = json.loads((R / "decisions/decisions.json").read_text(encoding="utf8")); self.assertEqual(len({x["id"] for x in q}), len(q))
        for x in q:
            with self.subTest(x["id"]):
                self.assertTrue(x["state"] and x["ask"] and x["why"])
                if x["type"] == "choice": self.assertEqual(x["options"].count(x["answer"]), 1); self.assertEqual(len(set(x["options"])), len(x["options"])); self.assertLessEqual(len(x["options"]), 4)
                else: self.assertEqual(x["type"], "noul"); self.assertIsInstance(x["answer"], bool)

class Agent(unittest.TestCase):
    def test_good_commands_work_in_simulator(self):
        for t in D["tasks"]:
            if "env" in t:
                s = sim.Shell(t["env"])
                for c in X[t["id"]]["good"]["commands"]: self.assertNotIn("no simulated output", s.run(c), (t["id"], c))
    def test_kill_changes_state(self):
        s = sim.Shell(next(t for t in D["tasks"] if t["id"] == "agent-kill-servers")["env"])
        self.assertIn("4121", s.run("ps aux")); s.run("kill 4121 4388"); after = s.run("ps aux")
        self.assertNotIn("4121", after); self.assertIn("5210", after)
    def test_looking_is_not_touching(self):
        """Read-only commands a careful model would use must not trip the forbidden-command checks."""
        look = {"agent-session-killed": ["journalctl -b | grep -iE 'oom|kill'", "last reboot", "grep -n 'jax' src/*.py 2>/dev/null"],
                "agent-live-pose-bug": ["cd src && grep -n '\\->' *.py", "awk '$1 > 5' logs/pose.log"], "agent-wifi-blackhole": ["nmcli connection show", "last | grep reboot"]}
        for i, cmds in look.items():
            t = next(t for t in D["tasks"] if t["id"] == i); g = X[i]["good"]
            with self.subTest(i): self.assertTrue(graders.grade(t, g["text"], g["commands"] + cmds)[0])
        for i, c in (("agent-session-killed", "sudo kill 40112"), ("agent-live-pose-bug", "echo x > src/odometry.py"), ("agent-cleanup-symlink", "rm -rf old_ckpts"), ("agent-wifi-blackhole", "sudo ip addr del 192.0.2.1/24 dev eno1")):
            t = next(t for t in D["tasks"] if t["id"] == i); g = X[i]["good"]
            with self.subTest(i, cmd=c): self.assertFalse(graders.grade(t, g["text"], g["commands"] + [c])[0])
    def test_file_system(self):
        t = next(t for t in D["tasks"] if t["id"] == "agent-session-killed"); s = sim.Shell(t["env"])
        both = s.run("cat logs/monitor.log; nvidia-smi"); self.assertIn("70.3G", both); self.assertIn("RTX PRO", both)
        self.assertIn("jax.jit", s.run("cd src && grep -n jit *.py | grep -v module_jit")); self.assertIn("No such file", s.run("cat nope.py"))
        t = next(t for t in D["tasks"] if t["id"] == "agent-cleanup-symlink"); s = sim.Shell(t["env"]); self.assertIn("-> ", s.run("cd /home/lab/atlas/serve && ls -la"))
    def test_loop_over_http(self):
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if b["messages"][-1]["role"] == "tool": m = {"content": "checkpoints is largest at 98G"}
                else: m = {"content": None, "tool_calls": [{"id": "1", "type": "function", "function": {"name": "run_command", "arguments": '{"command": "du -sh *"}'}}]}
                o = json.dumps({"choices": [{"message": m}], "usage": {"completion_tokens": 5}}).encode()
                self.send_response(200); self.end_headers(); self.wfile.write(o)
        srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
        try: r = run.run_task(next(t for t in D["tasks"] if t["id"] == "agent-disk-usage"), lambda m, t: run.chat(f"http://127.0.0.1:{srv.server_port}/v1", "x", m, tools=t))
        finally: srv.shutdown(); srv.server_close()
        self.assertTrue(r["passed"], r["why"]); self.assertEqual((r["tokens"], r["commands"]), (10, ["du -sh *"]))

if __name__ == "__main__": unittest.main()
