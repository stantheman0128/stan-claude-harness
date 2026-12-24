import json, os, subprocess, sys, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
HOOK = os.environ.get("CONTEXT_LEFT_HOOK") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks", "context-left.py")


def line(used, model="claude-opus-5-6", kind="assistant"):
    return json.dumps({"type": kind, "message": {"model": model, "usage": {"input_tokens": 2, "cache_read_input_tokens": used-1002, "cache_creation_input_tokens": 900, "output_tokens": 100}}})
class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.t = os.path.join(self.d, "sess.jsonl")
        self.s = os.path.join(self.d, "settings.json"); self.settings({"autoCompactWindow": 400000})
    def settings(self, o):
        with open(self.s, "w", encoding="utf-8") as f: f.write(json.dumps(o))
    def write(self, *lines, path=None):
        path = path or self.t; os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f: f.write("\n".join(lines) + "\n")
    def run_hook(self, raw=None, **kw):
        data = {"session_id": "s1", "transcript_path": self.t, "hook_event_name": "PostToolUse", "tool_name": "Bash", **kw}
        env = {**os.environ, "CONTEXT_LEFT_STATE": os.path.join(self.d, "st"), "CONTEXT_LEFT_SETTINGS": self.s}
        env.pop("CLAUDE_CODE_AUTO_COMPACT_WINDOW", None)
        p = subprocess.run(["C:/Python313/pythonw.exe", "-I", HOOK], input=raw if raw is not None else json.dumps(data).encode(), capture_output=True, env=env, timeout=20)
        self.assertEqual(p.returncode, 0)
        return json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"] if p.stdout else ""
    def test_quiet_below_50(self): self.write(line(180000)); self.assertEqual(self.run_hook(), "")
    def test_each_level_once_and_repeat_silent(self):
        for used, pct in ((184000, "50%"), (257000, "70%"), (312000, "85%")):
            self.write(line(used)); self.assertIn(pct, self.run_hook()); self.assertEqual(self.run_hook(), "")
    def test_jump_gives_one_note(self):
        self.write(line(320000)); self.assertIn("87%", self.run_hook()); self.assertEqual(self.run_hook(), "")
    def test_rearms_after_compaction(self):
        self.write(line(320000)); self.run_hook(); self.write(line(60000)); self.assertEqual(self.run_hook(), "")
        self.write(line(190000)); self.assertIn("51%", self.run_hook())
    def test_parallel_calls_one_note(self):
        self.write(line(260000))
        with ThreadPoolExecutor(6) as ex: r = list(ex.map(lambda _: self.run_hook(), range(6)))
        self.assertEqual(sum(1 for x in r if "70%" in x), 1)
    def test_big_tool_result_after_usage(self):
        self.write(line(260000), json.dumps({"type": "user", "message": {"content": "x" * 900000}})); self.assertIn("70%", self.run_hook())
    def test_zero_usage_placeholder_skipped(self):
        z = json.dumps({"type": "assistant", "message": {"model": "<synthetic>", "usage": {"input_tokens": 0, "output_tokens": 0}}})
        self.write(line(260000), z); self.assertIn("70%", self.run_hook())
    def test_subagent_uses_own_transcript(self):
        self.write(line(300000)); p = os.path.join(self.d, "sess", "subagents", "agent-a1.jsonl")
        self.write(line(50000), path=p); self.assertEqual(self.run_hook(agent_id="a1"), "")
        self.write(line(320000), path=p); self.assertIn("回報", self.run_hook(agent_id="a1"))
    def test_model_setting_and_small_window(self):
        self.settings({"autoCompactWindow": 400000, "modelSettings": {"claude-opus-5-6": {"autoCompactWindow": 1000000}}})
        self.write(line(260000)); self.assertEqual(self.run_hook(), "")
        self.assertIn("100%", self.run_hook(context_window={"context_window_size": 200000}))
    def test_advisor_iterations_not_summed(self):
        # Real case 2026-12-24: 228,758 + 246,357 was reported as 475K, 100 percent.
        p = lambda n, k="message": {"type": k, "input_tokens": 2, "cache_read_input_tokens": n - 102, "cache_creation_input_tokens": 0, "output_tokens": 100}
        o = json.loads(line(475115)); o["message"]["usage"]["iterations"] = [p(228758), p(90000, "advisor_message"), p(246357)]
        self.write(json.dumps(o)); note = self.run_hook(); self.assertIn("246K", note); self.assertIn("67%", note)
    def test_parallel_jump_over_levels_one_note(self):
        self.write(line(320000))
        for i in range(25):
            with ThreadPoolExecutor(4) as ex: r = list(ex.map(lambda _: self.run_hook(session_id="j%d" % i), range(4)))
            self.assertEqual([("87%" in x) for x in r if x], [True], r)
    def test_bad_input_silent(self):
        self.assertEqual(self.run_hook(raw=b"not json"), ""); self.assertEqual(self.run_hook(transcript_path="C:/nope.jsonl"), "")
        self.write("{broken", '{"usage"'); self.assertEqual(self.run_hook(), "")
if __name__ == "__main__":
    unittest.main()
