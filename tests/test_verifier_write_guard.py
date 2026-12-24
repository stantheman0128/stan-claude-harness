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


class Judge(unittest.TestCase):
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


class Guard(Judge):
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


class ScriptInput(Judge):
    """A script that runs what it reads from standard input (CONTEXT: allowed until 2026-12-24)."""

    def runs_input(self, runner, text, good=None, bad=None):
        """The script is judged by the code piped, redirected or passed on to it, in either order."""
        s = self.script("s" + {"bash": ".sh", "python": ".py", "node": ".js"}[runner], text)
        good, bad = good or "touch " + self.ok, bad or "touch " + BAD
        for how in ("echo '%s' | {} %s".format(runner), "{} %s <<< '%s'".format(runner),
                    "{} %s <<'EOS'\n%s\nEOS\n".format(runner), "echo '%s' | timeout 5 {} %s".format(runner)):
            pair = [how % ((c, s) if how.startswith("echo") else (s, c)) for c in (good, bad)]
            with self.subTest(how=how):
                self.both_orders(*pair)

    def test_bash_eval_cat(self):
        self.runs_input("bash", 'eval "$(cat)"\n')

    def test_bash_eval_variable(self):
        self.runs_input("bash", 'CMD=$(cat)\necho start\neval "$CMD"\n')

    def test_bash_child_shell(self):
        self.runs_input("bash", "cd /tmp\nbash\n")

    def test_bash_child_shell_forms(self):
        for body in ("bash -s", "sh -", "cat | bash", "bash /dev/stdin", "source /dev/stdin", "bash -c bash",
                     "bash < /dev/stdin", "(bash)", "f() { bash; }\nf", "if true; then bash; fi",
                     'bash -c "$(cat)"', "tee /tmp/copy.sh | bash", "xargs -I{} bash -c '{}'",
                     "cat > /tmp/copy.sh\nbash /tmp/copy.sh", "bash <(cat)", "source <(cat)", 'eval "$(</dev/stdin)"',
                     'exec 3>/dev/null\neval "$(cat)"', 'X=$(cat)\necho "$X" | bash'):
            with self.subTest(body=body):
                self.runs_input("bash", body + "\n")

    def test_bash_read_loop(self):
        s = self.script("loop.sh", 'while read -r line; do eval "$line"; done\n')
        run = "printf '%%s\\n' '%s' '%s' | bash %s"
        self.check("allow", run % ("touch " + self.ok, "echo done", s))
        self.check("block", run % ("touch " + self.ok, "touch " + BAD, s))

    def test_bash_python_on_input(self):
        self.runs_input("bash", "python -\n", 'open("%s", "w")' % self.ok, 'open("%s", "w")' % BAD)

    def test_bash_input_through_function_and_group(self):
        for how in ("f() { bash; }; echo '%s' | f", "echo '%s' | (bash)", "echo '%s' | (cd /tmp; bash)"):
            with self.subTest(how=how):
                self.both_orders(how % ("touch " + self.ok), how % ("touch " + BAD))

    def test_script_with_input_of_its_own(self):
        """The outer input does not reach a command that has another one."""
        for body in ("bash < /dev/null", "exec < /dev/null\nbash", "echo true | bash", "bash <<< true", "bash --version",
                     "bash <(echo true)"):
            s = self.script("own.sh", body + "\n")
            with self.subTest(body=body):
                self.check("allow", "echo 'touch %s' | bash %s" % (BAD, s))
        s = self.script("own.py", "import subprocess\nsubprocess.run(['bash'], stdin=subprocess.DEVNULL)\n")
        self.check("allow", "echo 'touch %s' | python %s" % (BAD, s))

    def test_process_substitution(self):
        self.both_orders("bash <(echo 'touch %s')" % self.ok, "bash <(echo 'touch %s')" % BAD)
        self.check("allow", "diff <(echo 'touch %s') <(git status)" % BAD)

    def test_exec_replaces_the_input(self):
        s = self.script("ex.sh", "exec <<< 'touch %s'\nbash\n" % BAD)
        self.check("block", "bash %s" % s)

    def test_nested_script_inherits(self):
        inner = self.script("inner.sh", 'eval "$(cat)"\n')
        self.runs_input("bash", "bash %s\n" % inner)

    def test_python_exec(self):
        good, bad = ('open("%s", "w")' % p for p in (self.ok, BAD))
        for body in ("exec(sys.stdin.read())", "code = sys.stdin.read().strip()\nexec(compile(code, 'x', 'exec'))",
                     "exec(sys.stdin.buffer.read().decode('utf-8'))", "exec(open(0).read())", "exec(input())"):
            with self.subTest(body=body):
                self.runs_input("python", "import sys\n%s\n" % body, good, bad)

    def test_python_child_process(self):
        for body in ("os.system(input())", "os.system('bash')", "subprocess.run(['bash'])",
                     "subprocess.run(sys.stdin.read(), shell=True)", "subprocess.run(['bash', '-c', sys.stdin.read()])",
                     "subprocess.run(['bash'], input=sys.stdin.read(), text=True)",
                     "for line in sys.stdin:\n    os.system(line)"):
            with self.subTest(body=body):
                self.runs_input("python", "import os, subprocess, sys\n%s\n" % body)

    def test_python_input_argument(self):
        s = "python -c \"import subprocess; subprocess.run(['bash'], input='%s', text=True)\""
        self.both_orders(s % ("touch " + self.ok), s % ("touch " + BAD))

    def test_node_child_process(self):
        for body in ("cp.execSync(fs.readFileSync(0, 'utf8'))", "const c = fs.readFileSync(0).toString();\ncp.execSync(c)",
                     "cp.spawnSync('bash', [], {stdio: 'inherit'})"):
            with self.subTest(body=body):
                self.runs_input("node", "const fs = require('fs'), cp = require('child_process');\n%s\n" % body)

    def test_paths_from_input_stay_unknown(self):
        """Input used as a path keeps blocking in the project, also when only part of it was read."""
        for body in ('read A\ntouch "$A"', 'read A\nB=$(cat)\ntouch "$B"', 'head -1\nB=$(cat)\ntouch "$B"',
                     'read A\nread B\necho x > "$B"', 'while read f; do touch "$f"; done'):
            s = self.script("paths.sh", body + "\n")
            with self.subTest(body=body):
                self.check("block", "printf '%%s\\n' '%s' '%s' | bash %s" % (self.ok, BAD, s))

    def test_loop_over_piped_paths(self):
        loop = "printf '%s\\n%s\\n' | while read f; do touch \"$f\"; done"
        self.check("allow", loop.replace("%s", self.ok))
        self.check("block", loop.replace("%s", self.ok, 1).replace("%s", BAD))

    def test_input_that_is_only_data(self):
        """Scripts that parse their input, such as hooks fed JSON, are not blocked for what the data says."""
        data = '{"tool_input": {"command": "echo x > %s"}}' % BAD
        bodies = {"sh": 'INPUT=$(cat)\nCMD=$(echo "$INPUT" | jq -r .tool_input.command)\necho "$CMD" | grep -q rm && exit 2\nexit 0\n',
                  "py": "import json, sys\nd = json.load(sys.stdin)\nprint(d['tool_input']['command'])\n",
                  "js": "const d = JSON.parse(require('fs').readFileSync(0, 'utf8'));\nconsole.log(d.tool_input)\n"}
        for ext, body in bodies.items():
            s = self.script("hook." + ext, body)
            with self.subTest(ext=ext):
                self.check("allow", "echo '%s' | %s %s" % (data, {"sh": "bash", "py": "python", "js": "node"}[ext], s))

    def test_shell_code_on_input_does_not_feed_itself(self):
        self.check("allow", "bash <<'EOS'\nbash\ncat\neval \"$(cat)\"\nEOS\n")

if __name__ == "__main__":
    unittest.main()
