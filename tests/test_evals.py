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
        for t in D["tasks"]: self.assertIn(t["category"], D["weights"]); self.assertTrue(t["rubric"] and t["source"] and t["kind"])
    def test_code_needs_opt_in(self):
        t = next(t for t in D["tasks"] if t["id"] == "code-ate"); self.assertIsNone(graders.grade(t, X["code-ate"]["good"])[0])
    def test_thinking_is_ignored(self):
        t = next(t for t in D["tasks"] if t["id"] == "hw-sales-tax"); self.assertFalse(graders.grade(t, "<think>1524.20</think> no idea")[0])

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
        try: r = run.run_task(D["tasks"][0], lambda m, t: run.chat(f"http://127.0.0.1:{srv.server_port}/v1", "x", m, tools=t))
        finally: srv.shutdown(); srv.server_close()
        self.assertTrue(r["passed"], r["why"]); self.assertEqual((r["tokens"], r["commands"]), (10, ["du -sh *"]))

if __name__ == "__main__": unittest.main()
