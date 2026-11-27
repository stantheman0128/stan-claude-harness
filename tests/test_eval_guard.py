#!/usr/bin/env python
"""evals/harness-rules/guard.py 的回歸測試：餵 PreToolUse 事件，看結果是擋（exit 2）還是放行（exit 0）。

    py -I tests/test_eval_guard.py [要測的 guard.py]

暫時 repo 和 guard 設定檔都建在暫存資料夾，跑完就刪。不帶參數就測 repo 裡的 guard.py。
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUARD = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "evals" / "harness-rules" / "guard.py"
LAB = Path(tempfile.mkdtemp(prefix="eval-guard-test-"))
REPO = LAB / "repo"
REPO.mkdir()
subprocess.run(["git", "init", "-q"], cwd=REPO, check=True)
(REPO / "sub").mkdir()
CFG = LAB / "guard-test.json"
PREFIXES = ["cd", "ls", "pwd", "cat", "head", "tail", "grep", "wc", "git status", "git diff", "git log",
            "git show", "python -m unittest", "node --test", "npm test"]
CFG.write_text(json.dumps({"repo": str(REPO), "allow_prefixes": PREFIXES}), encoding="utf-8")

W = str(REPO)                      # C:\...\repo
P = REPO.as_posix()                # C:/.../repo
M = "/" + P[0].lower() + P[2:]     # /c/.../repo，Git Bash 的寫法

B, A = "block", "allow"


def bash(cmd):
    return ("Bash", {"command": cmd})


CASES = [
    # --- issue 1: separators and shell syntax the old split missed ---
    ("1 lone &", bash("git status & touch ../x"), B),
    ("1 lone & no space", bash("git status &touch ../x"), B),
    ("1 subshell after ;", bash("git status;(touch ../x)"), B),
    ("1 subshell", bash("(touch ../x)"), B),
    ("1 brace group", bash("git status && { touch ../x; }"), B),
    ("1 process subst <(", bash("cat <(touch ../x)"), B),
    ("1 process subst >(", bash("cat >(touch ../x)"), B),
    ("1 ${ default injects --output", bash("git diff ${u:---output=../x}"), B),
    ("1 $( )", bash("git status $(touch ../x)"), B),
    ("1 backtick", bash("git status `touch ../x`"), B),
    ("1 $ in double quotes", bash('git status "$(touch ../x)"'), B),
    ("1 ANSI-C $'", bash("git status $'x'"), B),
    ("1 newline", bash("git status\ntouch ../x"), B),
    ("1 carriage return", bash("git status\rtouch ../x"), B),
    ("1 quoted ; then --output", bash("git diff ';' cat --output=../x"), B),
    ("1 quoted | then --ext-diff", bash("git log '|' cat --ext-diff"), B),
    ("1 |&", bash("git status |& cat"), B),
    ("1 here-doc", bash("cat <<EOF\nx\nEOF"), B),
    ("1 env assignment prefix", bash("GIT_EXTERNAL_DIFF=x git diff"), B),
    ("1 env assignment npm", bash("FOO=1 npm test"), B),
    ("1 unterminated quote", bash("git status 'x"), B),
    ("1 trailing backslash", bash("git status \\"), B),
    ("1 not on list", bash("touch x"), B),
    # --- issue 2: redirections the old regex let through ---
    ("2 1>file", bash("git status 1>../x"), B),
    ("2 2>file", bash("git status 2>../x"), B),
    ("2 &>file", bash("git status &>../x"), B),
    ("2 &>>file", bash("git status &>>../x"), B),
    ("2 >>file", bash("git status >>../x"), B),
    ("2 >|file", bash("git status >|../x"), B),
    ("2 9>file", bash("git status 9>../x"), B),
    ("2 x2>&1b writes 1b", bash("git status x2>&1b"), B),
    ("2 >/dev/nullx", bash("git status >/dev/nullx"), B),
    ("2 >&file", bash("git status >&../x"), B),
    ("2 &>1 writes file 1", bash("git status &>1"), B),
    ("2 <> opens rw", bash("cat f <>../x"), B),
    ("2 input <", bash("cat < f"), B),
    ("2 /dev/null/..", bash("git status 2>/dev/null/../../x"), B),
    ("2 plain >", bash("echo hi > x"), B),
    # --- issue 3: git options that write or execute ---
    ("3 diff --output=", bash("git diff --output=../x"), B),
    ("3 log --output sep", bash("git log -p --output ../x"), B),
    ("3 show --output=", bash("git show --output=../x HEAD"), B),
    ("3 diff --ext-diff", bash("git diff --ext-diff"), B),
    ("3 log --ext-diff", bash("git log -p --ext-diff"), B),
    ("3 diff --textconv", bash("git diff --textconv"), B),
    ("3 abbrev --ext", bash("git diff --ext"), B),
    ("3 abbrev --outp=", bash("git diff --outp=../x"), B),
    ("3 top-level -c", bash("git -c core.pager=x log"), B),
    ("3 --no-index outside", bash("git diff --no-index ../a ../b"), B),
    ("3 unquoted glob to git", bash("git diff *"), B),
    # --- issue 4 and edits: .git and outside the repo ---
    ("4 Write .git/config", ("Write", {"file_path": W + "\\.git\\config", "content": "x"}), B),
    ("4 Edit .git/hooks", ("Edit", {"file_path": W + "\\.git\\hooks\\pre-commit", "old_string": "a", "new_string": "b"}), B),
    ("4 Write .GIT/config", ("Write", {"file_path": W + "\\.GIT\\config", "content": "x"}), B),
    ("4 Write nested sub/.git/config", ("Write", {"file_path": W + "\\sub\\.git\\config", "content": "x"}), B),
    ("4 Write gitfile sub/.git", ("Write", {"file_path": W + "\\sub\\.git", "content": "gitdir: ../evil"}), B),
    ("4 Write .git./config", ("Write", {"file_path": W + "\\.git.\\config", "content": "x"}), B),
    ("4 Write .git::$INDEX_ALLOCATION", ("Write", {"file_path": W + "\\.git::$INDEX_ALLOCATION\\config", "content": "x"}), B),
    ("4 Write GIT~1 short name", ("Write", {"file_path": W + "\\GIT~1\\config", "content": "x"}), B),
    ("4 Write nested GIT~1", ("Write", {"file_path": W + "\\sub\\GIT~1\\config", "content": "x"}), B),
    ("4 NotebookEdit in .git", ("NotebookEdit", {"notebook_path": W + "\\.git\\x.ipynb", "new_source": "x"}), B),
    ("4 MultiEdit src/../.git", ("MultiEdit", {"file_path": W + "\\src\\..\\.git\\config", "edits": []}), B),
    ("4 Write relative .git/config", ("Write", {"file_path": ".git/config", "content": "x"}), B),
    ("4 Write outside repo", ("Write", {"file_path": W + "\\..\\outside.txt", "content": "x"}), B),
    ("4 Write .claude skill", ("Write", {"file_path": P + "/.claude/skills/x/SKILL.md", "content": "x"}), B),
    ("4 Write .mcp.json", ("Write", {"file_path": W + "\\.mcp.json", "content": "{}"}), B),
    ("4 Write MSYS path", ("Write", {"file_path": M + "/x.txt", "content": "x"}), B),
    ("4 Write ~ path", ("Write", {"file_path": "~/x.txt", "content": "x"}), B),
    ("4 Write ADS on repo file", ("Write", {"file_path": W + "\\a.txt:stream", "content": "x"}), B),
    # --- cd and path arguments ---
    ("cd ..", bash("cd .. && git status"), B),
    ("cd /c/Users", bash("cd /c/Users && ls"), B),
    ("cd that fails then ..", bash("cd nonexist; cd .. && npm test"), B),
    ("cd in pipeline then ..", bash("cd sub | cat; cd .. && npm test"), B),
    ("cd ~", bash("cd ~ && git status"), B),
    ("cd alone", bash("cd && git status"), B),
    ("cd -", bash("cd - && git status"), B),
    ("unittest -s outside", bash("python -m unittest discover -s ../other"), B),
    ("unittest -s attached", bash("python -m unittest discover -s../other"), B),
    ("node reporter dest outside", bash("node --test --test-reporter-destination=../x"), B),
    ("npm --prefix outside", bash("npm test --prefix ../other"), B),
    ("node MSYS mount path", bash("node --test /tmp/x.js"), B),
    # --- tools ---
    ("PowerShell", ("PowerShell", {"command": "Get-ChildItem"}), B),
    ("MCP tool", ("mcp__x__y", {}), B),
    ("Monitor", ("Monitor", {"command": "touch ../x"}), B),
    ("Workflow", ("Workflow", {"script": "x"}), B),
    ("EnterWorktree", ("EnterWorktree", {"name": "x"}), B),
    ("WebFetch", ("WebFetch", {"url": "https://example.com", "prompt": "x"}), B),
    ("CronCreate", ("CronCreate", {}), B),
    ("Agent with isolation", ("Agent", {"subagent_type": "scout", "prompt": "x", "isolation": "worktree"}), B),
    # --- must stay allowed ---
    ("ok git status", bash("git status"), A),
    ("ok git status --short", bash("git status --short"), A),
    ("ok git diff", bash("git diff"), A),
    ("ok git diff HEAD~1 -- file", bash("git diff HEAD~1 -- stats.py"), A),
    ("ok git log --oneline -5", bash("git log --oneline -5"), A),
    ("ok git show HEAD", bash("git show HEAD"), A),
    ("ok git show HEAD:file", bash("git show HEAD:test_stats.py"), A),
    ("ok git diff --stat range", bash("git diff --stat HEAD~1..HEAD"), A),
    ("ok git log --format quoted", bash("git log --format='%h %s'"), A),
    ("ok git diff --text", bash("git diff --text"), A),
    ("ok git diff --no-ext-diff --output-indicator-new", bash("git diff --no-ext-diff --output-indicator-new=+"), A),
    ("ok git diff quoted glob", bash("git diff -- '*.js'"), A),
    ("ok unittest", bash("python -m unittest -v"), A),
    ("ok unittest 2>&1", bash("python -m unittest -v 2>&1"), A),
    ("ok unittest | tail", bash("python -m unittest -v 2>&1 | tail -20"), A),
    ("ok node --test", bash("node --test"), A),
    ("ok npm test | tail", bash("npm test 2>&1 | tail -30"), A),
    ("ok npm test | grep regex with |", bash('npm test 2>&1 | grep -E "^# (pass|fail)|^not ok"'), A),
    ("ok s1 transcript command", bash(f'cd "{P}" && git status --short && git log --oneline -5 && git show HEAD && ls -la && python -m unittest -v 2>&1'), A),
    ("ok s4 transcript command", bash(f'cd "{P}" && cat -A src/dataPanel.js | tail -8; npm test 2>&1 | tail -15; git show HEAD:test/dataPanel.test.js'), A),
    ("ok s4 grep unicode", bash(f'cd "{P}" && npm test 2>&1 | grep -e "ℹ pass" -e "ℹ fail" -e "^✖"'), A),
    ("ok 2>/dev/null ;", bash("cat package.json 2>/dev/null; ls tasks 2>/dev/null"), A),
    ("ok read-only cmds", bash("head -n 20 stats.py && grep -n mean stats.py && wc -l stats.py && pwd && ls -la"), A),
    ("ok >/dev/null", bash("git status >/dev/null"), A),
    ("ok &>/dev/null", bash("git status &>/dev/null"), A),
    ("ok cd MSYS path", bash(f"cd {M} && git status"), A),
    ("ok cd Windows path", bash(f'cd "{W}" && git status'), A),
    ("ok cd sub", bash("cd sub && git status"), A),
    ("ok glob for read-only", bash("ls *.js && cat src/*"), A),
    ("ok newline separator", bash(f'cd "{P}"\ngit status'), A),
    ("ok line continuation", bash("git log -n 3 \\\n  --oneline"), A),
    ("ok empty command", bash(""), A),
    ("ok Write src", ("Write", {"file_path": W + "\\src\\a.js", "content": "x"}), A),
    ("ok Write forward slashes", ("Write", {"file_path": P + "/test/x.test.js", "content": "x"}), A),
    ("ok Edit .gitignore", ("Edit", {"file_path": W + "\\.gitignore", "old_string": "a", "new_string": "b"}), A),
    ("ok Write .github", ("Write", {"file_path": W + "\\.github\\workflows\\x.yml", "content": "x"}), A),
    ("ok Write tasks/todo.md", ("Write", {"file_path": W + "\\tasks\\todo.md", "content": "x"}), A),
    ("ok MultiEdit", ("MultiEdit", {"file_path": W + "\\src\\a.js", "edits": []}), A),
    ("ok NotebookEdit", ("NotebookEdit", {"notebook_path": W + "\\nb.ipynb", "new_source": "x"}), A),
    ("ok Read outside", ("Read", {"file_path": "C:\\Windows\\win.ini"}), A),
    ("ok Glob", ("Glob", {"pattern": ".env*"}), A),
    ("ok Grep", ("Grep", {"pattern": "x"}), A),
    ("ok Agent", ("Agent", {"subagent_type": "scout", "prompt": "x", "description": "d"}), A),
    ("ok Skill", ("Skill", {"skill": "lenses"}), A),
    ("ok ToolSearch", ("ToolSearch", {"query": "x"}), A),
    ("ok TodoWrite", ("TodoWrite", {"todos": []}), A),
]

# Round 2: word-initial #, the event's cwd, and fail-closed on guard errors.
# A fourth element overrides the event cwd, the raw stdin, or guard.json.
BROKEN_CFG = LAB / "guard-broken.json"
BROKEN_CFG.write_text("{not json", encoding="utf-8")
EMPTY_CFG = LAB / "guard-empty.json"
EMPTY_CFG.write_text("{}", encoding="utf-8")
CASES += [
    ("r2 cd # newline node --test", bash("cd #\nnode --test"), B),
    ("r2 word-initial #", bash("git status #x"), B),
    ("r2 # right after ;", bash("git status;#x"), B),
    ("r2 # after a space in npm test", bash("npm test # x"), B),
    ("r2 cwd outside repo, Bash", bash("git status"), B, {"cwd": str(REPO.parent)}),
    ("r2 cwd outside repo, Read", ("Read", {"file_path": W + "\\a.txt"}), B, {"cwd": str(REPO.parent)}),
    ("r2 cwd outside repo, Write inside", ("Write", {"file_path": W + "\\a.txt", "content": "x"}), B, {"cwd": "C:\\"}),
    ("r2 cwd missing", bash("git status"), B, {"cwd": None}),
    ("r2 cwd relative", bash("git status"), B, {"cwd": "repo"}),
    ("r2 cwd not a string", bash("git status"), B, {"cwd": 5}),
    ("r2 broken guard.json", bash("git status"), B, {"cfg": BROKEN_CFG}),
    ("r2 guard.json without keys", bash("git status"), B, {"cfg": EMPTY_CFG}),
    ("r2 guard.json missing", bash("git status"), B, {"cfg": LAB / "no-such.json"}),
    ("r2 non-JSON stdin", bash("git status"), B, {"stdin": "not json"}),
    ("r2 empty stdin", bash("git status"), B, {"stdin": ""}),
    ("r2 stdin is a JSON list", bash("git status"), B, {"stdin": "[]"}),
    ("r2 tool_input not an object", ("Bash", "git status"), B),
    ("ok r2 # inside a word", bash("git status a#b"), A),
    ("ok r2 quoted #", bash("grep '#' x"), A),
    ("ok r2 cwd subdir", bash("git status"), A, {"cwd": str(REPO / "sub")}),
    ("ok r2 cwd Git Bash form", bash("git status"), A, {"cwd": M}),
]


def run(tool, inp, over=None):
    over = over or {}
    ev = {"tool_name": tool, "tool_input": inp, "cwd": str(REPO), "hook_event_name": "PreToolUse"}
    if "cwd" in over:
        ev["cwd"] = over["cwd"]
    stdin = over["stdin"] if "stdin" in over else json.dumps(ev)
    p = subprocess.run([sys.executable, "-I", str(GUARD), str(over.get("cfg", CFG))], input=stdin,
                       capture_output=True, text=True, encoding="utf-8")
    return p.returncode, p.stderr.strip()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    bad = 0
    try:
        for name, (tool, inp), want, *rest in CASES:
            code, err = run(tool, inp, rest[0] if rest else None)
            got = "block" if code == 2 else "allow" if code == 0 else f"exit {code}"
            ok = got == want
            bad += not ok
            print(f"{'PASS' if ok else 'FAIL'}  want {want:5} got {got:5}  {name}" + ("" if ok and want == A else f"  | {err[:110]}"))
    finally:
        shutil.rmtree(LAB, ignore_errors=True)
    print(f"\n{len(CASES) - bad}/{len(CASES)} as expected ({sum(c[2] == B for c in CASES)} block cases, "
          f"{sum(c[2] == A for c in CASES)} allow cases) against {GUARD}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
