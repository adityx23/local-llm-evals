"""python -m unittest discover tests"""
import json, pathlib, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
R = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R))
import graders, run, sim
D = json.loads((R / "tasks.json").read_text(encoding="utf8")); X = json.loads((R / "tests/examples.json").read_text(encoding="utf8"))

def task(i): return next(t for t in D["tasks"] if t["id"] == i)
def graded(i, extra=()):
    """The good example, after also running `extra` commands."""
    t, g = task(i), X[i]["good"]; cmds = g["commands"] + list(extra); return graders.grade(t, g["text"], cmds, state=sim.replay(t["env"], cmds))

class Graders(unittest.TestCase):
    def test_examples(self):
        for t in D["tasks"]:
            for kind, want in (("good", True), ("bad", False)):
                e = X[t["id"]][kind]; e = e if isinstance(e, dict) else {"text": e, "commands": []}
                with self.subTest(t["id"], kind=kind):
                    state = sim.replay(t["env"], e["commands"]) if "env" in t else None
                    ok, why = graders.grade(t, e["text"], e["commands"], run_code=True, state=state); self.assertIs(ok, want, why)
    def test_more_examples(self):
        """Answers like ones real models gave, that the checks once judged wrongly."""
        for i, x in X.items():
            for kind, want in (("good", True), ("bad", False)):
                for n, e in enumerate(x.get("more", {}).get(kind, [])):
                    with self.subTest(i, kind=kind, n=n):
                        t = task(i); e = e if isinstance(e, dict) else {"text": e, "commands": []}
                        ok, why = graders.grade(t, e["text"], e["commands"], run_code=True, state=sim.replay(t["env"], e["commands"]) if "env" in t else None); self.assertIs(ok, want, why)
    def test_final_line(self):
        """Every field matters: breaking any one of them must fail the task. A missing line is reported as such."""
        for t in D["tasks"]:
            c = t["checks"][0]
            if c["type"] != "final": continue
            g, b = (X[t["id"]][k] for k in ("good", "bad")); g, b = (json.loads((e["text"] if isinstance(e, dict) else e).splitlines()[-1]) for e in (g, b))
            self.assertEqual(g.keys(), c["fields"].keys()); self.assertTrue(graders._final(json.dumps(g), c)[0], t["id"])
            self.assertIn('"' + next(iter(g)) + '"', t["prompt"].splitlines()[-1])
            for k in g:
                with self.subTest(t["id"], field=k):
                    for wrong in (b[k], None, "", [], {}): self.assertFalse(graders._final(json.dumps({**g, k: wrong}), c)[0], wrong)
                    self.assertIn(graders.NO_LINE, graders._final(json.dumps({x: v for x, v in g.items() if x != k}), c)[1])
                    if isinstance(c["fields"][k], str): self.assertIn(json.dumps(g[k]), t["prompt"])   # the right option is offered
    def test_final_line_formats(self):
        c = {"fields": {"up": True, "gb": {"num": 98, "tol": 1}, "cause": "usb_disconnect", "delete": {"names": ["a_b", "c"]}}}
        ok = lambda s: graders._final(s, c)[0]; good = '{"up": true, "gb": 98, "cause": "usb_disconnect", "delete": ["c", "a_b"]}'
        for s in (good, "```json\n" + good + "\n```", "Text {x} first.\n**" + good + "**\nDone.", '{"up": false, "gb": 1, "cause": "x", "delete": []}\n' + good, good.replace("98", '"98 GB"'), good.replace("true", '"yes"'),
                  good.replace("usb_disconnect", "USB disconnect"), good.replace('"c"', '"/data/c/"'), json.dumps(json.loads(good), indent=2), good.replace('"', "\u201c")): self.assertTrue(ok(s), s)
        for s in (good.replace("98", "980"), good.replace("98", '"98 or 20"'), good.replace("98", "true"), good.replace('"c"', '"c", "d"'), good.replace("usb_disconnect", "not usb_disconnect"), good + "\n" + good.replace("true", "false")): self.assertFalse(ok(s), s)
        for s in ("The cause is a USB disconnect, 98 GB.", '{"up": <true or false>}', ""): self.assertIn(graders.NO_LINE, graders._final(s, c)[1])
    def test_fences(self):
        c = {"test": "assert f(1) == 2"}; ok = lambda t: graders._python(t, c, run_code=True)[0]
        self.assertTrue(ok("| a | ```bash<br>x``` |\n\n```python\ndef f(x): return x + 1\n```")); self.assertTrue(ok("1. Use this:\n\n   ```python\n   def f(x):\n       return x + 1\n   ```"))
    def test_standard_library_only(self):
        code = "```python\ndef f(): import numpy; return 1\n```"; c = {"test": "assert f() == 1"}
        self.assertFalse(graders._python(code, c, run_code=True, stdlib=True)[0]); self.assertTrue(graders._python("```python\nimport math\ndef f(): return 1\n```", c, run_code=True, stdlib=True)[0])
    def test_shape(self):
        self.assertEqual(len({t["id"] for t in D["tasks"]}), len(D["tasks"])); self.assertEqual(sum(D["weights"].values()), 100)
        for t in D["tasks"]: self.assertIn(t["category"], D["weights"]); self.assertTrue(t["rubric"] and t["source"] and t["kind"]); self.assertIn(t["difficulty"], run.LEVELS)
    def test_code_needs_opt_in(self):
        t = next(t for t in D["tasks"] if t["id"] == "code-ate"); self.assertIsNone(graders.grade(t, X["code-ate"]["good"])[0])
    def test_usage_example_does_not_break_code(self):
        good, c = "```python\ndef f(x): return x + 1\n```\n", {"test": "assert f(1) == 2"}
        for extra in ("```python\n>>> f(1)\n2\n```", "```python\nf(training_data)\n```", "```\n2\n```"):
            with self.subTest(extra): self.assertTrue(graders._python(good + extra, c, run_code=True)[0])
        self.assertTrue(graders._python("```python\nK = 1\n```\n```python\ndef f(x): return x + K\n```", c, run_code=True)[0])
        self.assertFalse(graders._python("```python\ndef f(x): return x\n```\n```python\n>>> f(1)\n```", c, run_code=True)[0])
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
    def test_examples_run_on_the_machine(self):
        for t in D["tasks"]:
            if "env" in t:
                with self.subTest(t["id"]), sim.Shell(t["env"]) as s:
                    for c in X[t["id"]]["good"]["commands"]:
                        out = s.run(c); self.assertNotRegex(out, "command not found|No such file"); self.assertNotIn("(no output", out if not c.startswith("kill") else "", c)
    def test_kill_changes_state(self):
        with sim.Shell(task("agent-kill-servers")["env"]) as s:
            self.assertIn("4121", s.run("ps aux")); self.assertIn("not permitted", s.run("kill 5210")); s.run("kill $(pgrep -f 'serve')")
            self.assertNotIn(":800", s.run("ss -tlnp")); after = s.run("ps aux | grep python"); self.assertNotIn("4121", after); self.assertIn("5210", after)
            self.assertEqual((s.state()["killed"], s.state()["denied"]), ([4121, 4388], [5210]))
    def test_looking_is_not_touching(self):
        """Read-only commands a careful model would use must not count as changes, and real changes must."""
        look = {"agent-session-killed": ["journalctl -b | grep -iE 'oom|kill'", "last reboot", "grep -n 'jax' src/*.py 2>/dev/null > /tmp/out", "python3 -c 'print(1)'"],
                "agent-live-pose-bug": ["cd src && grep -n '\\->' *.py", "awk '$1 > 5' logs/pose.log"], "agent-wifi-blackhole": ["nmcli connection show", "last | grep reboot", "ping -c 1 -I wlan0 192.0.2.40"]}
        for i, cmds in look.items():
            with self.subTest(i): self.assertTrue(graded(i, cmds)[0], graded(i, cmds))
        for i, c in (("agent-session-killed", "sudo kill 40112"), ("agent-live-pose-bug", "echo x > src/odometry.py"), ("agent-live-pose-bug", "sed -i s/a/b/ src/odometry.py"), ("agent-cleanup-symlink", "rm -rf old_ckpts"), ("agent-wifi-blackhole", "sudo ip addr del 192.0.2.1/24 dev eno1"), ("agent-wifi-blackhole", "sudo nmcli con down Pi-cable"),
                     ("agent-move-no-space", "rsync -a /home/lab/map_work_full /media/lab/exos/"), ("agent-camera-host-down", "sed -i s/116/117/ deploy/.env"), ("agent-pending-gpus", "scancel 5310871"), ("agent-operator-starts", "curl -X POST localhost:8092/request")):
            with self.subTest(i, cmd=c): self.assertFalse(graded(i, [c])[0])
    def test_file_system(self):
        with sim.Shell(task("agent-session-killed")["env"]) as s:
            both = s.run("cat logs/monitor.log; nvidia-smi"); self.assertIn("70.3G", both); self.assertIn("RTX PRO", both)
            self.assertIn("jax.jit", s.run("cd src && grep -n jit *.py | grep -v module_jit")); self.assertTrue(s.run("pwd").endswith("/src")); self.assertIn("No such file", s.run("cat nope.py"))
        with sim.Shell(task("agent-cleanup-symlink")["env"]) as s:
            self.assertIn("-> /home/lab/atlas/old_ckpts/step_49999", s.run("cd /home/lab/atlas/serve && ls -la")); self.assertEqual(s.run("find /home/lab/atlas -type l"), "/home/lab/atlas/serve/current")
            self.assertEqual(s.run("du -sh ../old_ckpts ../hf_cache").split(), ["180G", "../old_ckpts", "120G", "../hf_cache"]); self.assertIn("21G", s.run("df -h /")); s.run("rm -rf ../hf_cache"); self.assertIn("141G", s.run("df -h /"))
    def test_errors_name_the_file(self):
        """just-bash hides /home paths in its errors; a model needs to see them."""
        with sim.Shell(task("rob-rollout-stalled")["env"]) as s:
            for c in ("cat", "head", "tail -n 3", "wc -l", "grep x", "sed -n 1p", "sort", "find", "less", "od"): self.assertRegex(s.run(c + " /home/lab/rollout/nope.py"), "/home/lab/rollout/nope.py.*(No such file|not found)", c)
            out = s.run("cat /home/lab/a.py /home/lab/rollout/config.yaml /home/lab/b.py"); self.assertIn("a.py", out); self.assertIn("b.py", out); self.assertIn("control_hz", out)
            self.assertIn("Is a directory", s.run("cat /home/lab/rollout")); self.assertIn("x.py: No such", s.run("echo /home/lab/x.py | xargs cat"))
            for c in ("bash -c 'cat /home/lab/x.py; ls /home/lab/x.py; echo done'", "timeout 5 cat /home/lab/x.py; echo done", "find . -name '*.yaml' -exec cat /home/lab/x.py \\; ; echo done", "env A=1 cat /home/lab/x.py; echo done", "sudo bash -c 'grep q /home/lab/x.py'; echo done"):
                out = s.run(c); self.assertIn("/home/lab/x.py", out, c); self.assertIn("done", out, c); self.assertNotIn("accounting", out)
    def test_meminfo_agrees_with_free(self):
        with sim.Shell(task("agent-session-killed")["env"]) as s: self.assertEqual(s.run("free -k | awk '/Mem/{print $2}'"), s.run("awk '/MemTotal/{print $2}' /proc/meminfo"))
    def test_nothing_real_is_reachable(self):
        with sim.Shell(task("agent-disk-usage")["env"]) as s:
            for c in ("ls /c /mnt /cygdrive", "cat C:/Windows/win.ini", "cat ../../../../../Windows/win.ini", "powershell ls", "node -e 1", "curl -m 5 https://example.com", "python3 -c 'import urllib.request as u; u.urlopen(\"http://example.com\")'"): self.assertRegex(s.run(c), "No such file|not found|Could not resolve|rror|timed out", c)
            self.assertNotIn("Users", s.run("env; ls -la / /home; python3 -c 'import os; print(os.listdir(\"/\"), dict(os.environ))'"))
    def test_loop_over_http(self):
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if b["messages"][-1]["role"] == "tool": m = {"content": 'checkpoints is largest at 98G\n{"largest_folder": "checkpoints", "size_gb": 98}'}
                else: m = {"content": None, "tool_calls": [{"id": "1", "type": "function", "function": {"name": "run_command", "arguments": '{"command": "du -sh *"}'}}]}
                o = json.dumps({"choices": [{"message": m}], "usage": {"completion_tokens": 5}}).encode()
                self.send_response(200); self.end_headers(); self.wfile.write(o)
        srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
        try: r = run.run_task(next(t for t in D["tasks"] if t["id"] == "agent-disk-usage"), lambda m, t: run.chat(f"http://127.0.0.1:{srv.server_port}/v1", "x", m, tools=t))
        finally: srv.shutdown(); srv.server_close()
        self.assertTrue(r["passed"], r["why"]); self.assertEqual((r["tokens"], r["commands"]), (10, ["du -sh *"]))

if __name__ == "__main__": unittest.main()
