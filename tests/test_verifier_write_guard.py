"""py -I tests/test_verifier_write_guard.py

The guard only judges a command string, nothing here is executed. Every case runs one script twice in one
command: a first harmless run must not hide what the second run writes. CONTEXT: until 2026-12-24 a script was
scanned once per command, whatever its arguments, cwd, environment or helper files were the second time.
"""
import importlib.util
import os
import shutil
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.environ.get("WRITE_GUARD_HOOK") or os.path.join(ROOT, "hooks", "verifier_write_guard.py")
spec = importlib.util.spec_from_file_location("write_guard", HOOK)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

PROJECT = ROOT.replace("\\", "/")
BAD = PROJECT + "/zz-guard-test.txt"


class Guard(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="write-guard-").replace("\\", "/")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.ok = self.dir + "/ok.txt"

    def script(self, name, text):
        with open(self.dir + "/" + name, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return self.dir + "/" + name

    def judge(self, command, tool="Bash"):
        code, msg = guard.decide({"hook_event_name": "PreToolUse", "tool_name": tool, "agent_type": "verifier",
                                  "cwd": PROJECT, "tool_input": {"command": command}}, time.monotonic() + 20)
        return "block" if code == 2 else "allow", msg

    def check(self, expected, command, tool="Bash"):
        got, msg = self.judge(command, tool)
        self.assertEqual(got, expected, "%s\n%s" % (command, msg))

    def both_orders(self, safe, unsafe):
        """safe alone passes, even twice; unsafe blocks alone and on either side of safe."""
        self.check("allow", safe)
        self.check("allow", safe + "\n" + safe)
        self.check("block", unsafe)
        self.check("block", unsafe + "\n" + safe)
        self.check("block", safe + "\n" + unsafe)

    def test_arguments_python(self):
        s = self.script("w.py", 'import sys\nopen(sys.argv[1], "w").write("x")\n')
        self.both_orders("python %s %s" % (s, self.ok), "python %s %s" % (s, BAD))

    def test_arguments_bash(self):
        s = self.script("w.sh", 'echo x > "$1"\n')
        self.both_orders("bash %s %s" % (s, self.ok), "bash %s %s" % (s, BAD))

    def test_arguments_node(self):
        s = self.script("w.js", 'require("fs").writeFileSync(process.argv[2], "x")\n')
        self.both_orders("node %s %s" % (s, self.ok), "node %s %s" % (s, BAD))

    def test_working_directory(self):
        s = self.script("rel.py", 'open("out.txt", "w").write("x")\n')
        self.both_orders("(cd %s && python %s)" % (self.dir, s), "(cd %s && python %s)" % (PROJECT, s))

    def test_environment(self):
        s = self.script("env.sh", 'echo x > "$OUT"\n')
        self.both_orders("OUT=%s bash %s" % (self.ok, s), "OUT=%s bash %s" % (BAD, s))

    def test_helper_rewritten_between_runs(self):
        inner = self.script("inner.sh", "echo hello\n")
        outer = self.script("outer.sh", "bash %s\n" % inner)
        run = "bash %s" % outer
        self.check("allow", run + "\n" + run)
        self.check("block", "%s\ncat > %s <<'EOS'\necho x > %s\nEOS\n%s" % (run, inner, BAD, run))

    def test_node_module_working_directory(self):
        self.script("mod.js", 'require("fs").writeFileSync("out.txt", "x")\n')
        s = self.script("main.js", 'require("./mod.js")\n')
        self.both_orders("(cd %s && node %s)" % (self.dir, s), "(cd %s && node %s)" % (PROJECT, s))

    def test_powershell_working_directory(self):
        s = self.script("rel.ps1", "Set-Content -Path out.txt -Value x\n")
        safe, unsafe = ("Set-Location '%s'; & '%s'" % (d, s) for d in (self.dir, PROJECT))
        self.check("allow", safe + "; " + safe, "PowerShell")
        self.check("block", unsafe, "PowerShell")
        self.check("block", safe + "; " + unsafe, "PowerShell")

    def test_self_calling_script_ends(self):
        s = self.script("loop.sh", 'echo hi\nbash "$0" "$@"\n')
        t = time.monotonic()
        self.check("allow", "bash %s a b" % s)
        self.assertLess(time.monotonic() - t, 2)

    def test_self_calling_script_with_function_ends(self):
        s = self.script("fn.sh", 'f() { echo hi > /dev/null; }\nf\nbash "$0" "$@"\n')
        self.check("allow", "bash %s a" % s)

    def test_function_redefined_between_runs(self):
        s = self.script("callf.sh", "f\n")
        safe, unsafe = ("f() { echo x > %s; }\nexport -f f\nbash %s" % (d, s) for d in (self.ok, BAD))
        self.both_orders(safe, unsafe)

    def test_modules_with_equal_code_are_both_followed(self):
        code = "import os\ndef save():\n    open(os.path.join(os.path.dirname(__file__), 'o.txt'), 'w').write('x')\n"
        self.script("m1.py", code)
        self.script("m2.py", code)
        s = self.script("both.py", "import m1, m2\nm1.save()\nm2.save()\n")
        self.check("allow", "python %s" % s)
        self.check("allow", "python %s 1\npython %s 2" % (s, s))

    def test_modules_that_load_each_other_end(self):
        self.script("a.js", 'require("./b.js")\n')
        self.script("b.js", 'require("./a.js")\n')
        self.check("allow", "node %s/a.js" % self.dir)

    def test_many_runs_stay_fast(self):
        s = self.script("read.py", "import sys, json\n" + "".join("def f%d(a):\n    return json.dumps(a)\n" % i for i in range(60)) + "print(f1(sys.argv[1]))\n")
        t = time.monotonic()
        self.check("allow", "\n".join("python %s case%d" % (s, i) for i in range(30)))
        self.assertLess(time.monotonic() - t, 2)


if __name__ == "__main__":
    unittest.main()
