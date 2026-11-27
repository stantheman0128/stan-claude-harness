#!/usr/bin/env python
"""hooks/harness-autosync.py 的回歸測試，重點是 gitleaks 第二層。要裝 gitleaks，跑一次一分多鐘。

    py -I tests/test_autosync_gitleaks.py [要測的 harness-autosync.py]

每個案例在暫存資料夾各建一個 repo 和 bare remote，把 hook 複製到 <repo>/hooks/，hook 的 REPO 就指到
暫時 repo，不會碰到真的 ~/.claude。跑完就刪。假金鑰在執行時才拼起來，檔案裡沒有完整的金鑰字串，
掃秘鑰的工具比對不到。
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "hooks" / "harness-autosync.py"
RUN = Path(tempfile.mkdtemp(prefix="autosync-test-"))
COUNTER = [0]
SECRET = "glpat-" + "Ab3dEf6hIj9kLm2nOp5q"
CUSTOM_SECRET = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
ANT_SECRET = "sk-ant-" + "api03-AbCdEfGhIjKlMnOpQrStUvWx0123"

LEAK = {"skills/leak.md": f"# leak\n\ntoken: {SECRET}\n"}
LEAK_ALLOW = {"skills/leak.md": f"# leak\n\ntoken: {SECRET} # gitleaks:allow\n"}
PERMISSIVE = "title = \"permissive\"\n\n[[rules]]\nid = \"never\"\nregex = '''NEVER_MATCH_zzqq'''\n"
TOML_ALLOW = "title = \"allow\"\n\n[extend]\nuseDefault = true\n\n[allowlist]\npaths = ['''skills/''']\n"
IGNORE = "skills/leak.md:gitlab-pat:3\n"
BROKEN = "this is = [ not toml\n"

RESULTS = []


def sh(args, cwd=None, env=None, check=True):
    r = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"{args} failed: {r.stderr}")
    return r


def clean_env():
    return {k: v for k, v in os.environ.items() if not k.upper().startswith(("GIT_", "GITLEAKS_", "HARNESS_"))}


def write(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def make_case(hook_text, committed, staged):
    COUNTER[0] += 1
    base = RUN / f"c{COUNTER[0]:02d}"
    remote, repo = base / "rem.git", base / "repo"
    (base / "nohooks").mkdir(parents=True)
    env = clean_env()
    sh(["git", "init", "-q", "--bare", "-b", "master", str(remote)], env=env)
    sh(["git", "config", "core.longpaths", "true"], cwd=remote, env=env)
    sh(["git", "init", "-q", "-b", "master", str(repo)], env=env)
    for k, v in [("user.name", "t"), ("user.email", "t@example.invalid"), ("commit.gpgsign", "false"),
                 ("core.longpaths", "true"), ("core.autocrlf", "false"), ("core.hooksPath", str(base / "nohooks"))]:
        sh(["git", "config", k, v], cwd=repo, env=env)
    write(repo / "hooks" / "harness-autosync.py", hook_text)
    write(repo / "skills" / "keep.md", "# keep\n")
    for rel, text in committed.items():
        write(repo / rel, text)
    sh(["git", "add", "-A"], cwd=repo, env=env)
    sh(["git", "commit", "-q", "-m", "base"], cwd=repo, env=env)
    sh(["git", "remote", "add", "origin", str(remote)], cwd=repo, env=env)
    sh(["git", "push", "-q", "-u", "origin", "master"], cwd=repo, env=env)
    for rel, text in staged.items():
        write(repo / rel, text)
    return repo, remote


def state(repo, remote):
    env = clean_env()
    head = sh(["git", "rev-parse", "HEAD"], cwd=repo, env=env).stdout.strip()
    rhead = sh(["git", "--git-dir", str(remote), "rev-parse", "master"], env=env).stdout.strip()
    staged = sh(["git", "diff", "--cached", "--name-only"], cwd=repo, env=env).stdout.split()
    return head, rhead, staged


def log_events(repo):
    p = repo / "hooks" / "harness-autosync.log"
    if not p.exists():
        return [], ""
    raw = p.read_text(encoding="utf-8")
    return [json.loads(x) for x in raw.splitlines() if x.strip()], raw


def classify(stderr, base, after, events):
    head, rhead, staged = after
    kinds = [e["event"] for e in events]
    if "偵測到疑似秘鑰，已中止自動同步" in stderr and "gitleaks（enforce" not in stderr:
        if head == base and rhead == base and not staged and not events:
            return "blocked-custom"
        return "blocked-custom?inconsistent"
    if "gitleaks（enforce 模式）偵測到疑似秘鑰" in stderr:
        if head == base and rhead == base and not staged and "gitleaks-findings" in kinds:
            return "blocked-gitleaks"
        return "blocked-gitleaks?inconsistent"
    pushed = head != base and rhead == head
    if not pushed:
        return f"not-pushed(head_moved={head != base}, staged={staged})"
    if "gitleaks-findings" in kinds:
        return "pushed-with-warning" if "觀察模式發現" in stderr else "pushed-with-findings?"
    if "gitleaks-failed" in kinds:
        return "pushed-failopen"
    return "pushed-clean"


def run_case(name, hook_text, committed, staged, expect, extra_env=None, path=None, localappdata=None):
    repo, remote = make_case(hook_text, committed, staged)
    base = state(repo, remote)[0]
    env = clean_env()
    env.update(extra_env or {})
    if path is not None:
        env["PATH"] = path
    if localappdata is not None:
        env["LOCALAPPDATA"] = localappdata
    t0 = time.time()
    r = subprocess.run([sys.executable, str(repo / "hooks" / "harness-autosync.py")], input="{}", cwd=str(RUN),
                       env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    elapsed = time.time() - t0
    after = state(repo, remote)
    events, raw = log_events(repo)
    got = classify(r.stderr, base, after, events)
    leaked = any(s in blob for s in (SECRET, CUSTOM_SECRET, ANT_SECRET) for blob in (r.stdout, r.stderr, raw))
    ok = got == expect and r.returncode == 0 and not leaked
    RESULTS.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name:<22} expect={expect:<17} got={got:<17} "
          f"exit={r.returncode} {elapsed:5.1f}s secret_in_output={leaked}")
    if not ok:
        detail = [f"{e['event']}:{e.get('reason') or e.get('action') or e.get('value', '')}" for e in events]
        print(f"        log: {detail}")
        for line in r.stderr.strip().splitlines():
            if line.strip():
                print(f"        stderr| {line.replace(SECRET, '<SECRET>').replace(CUSTOM_SECRET, '<SECRET>').replace(ANT_SECRET, '<SECRET>')}")


def rm_readonly(func, path, _exc):
    """git 的物件檔是唯讀，Windows 上要先拿掉唯讀才刪得掉。"""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def cases():
    hook = HOOK.read_text(encoding="utf-8")
    permissive_path = RUN / "permissive.toml"
    write(permissive_path, PERMISSIVE)
    enf = {"HARNESS_GITLEAKS_MODE": "enforce"}

    # PATH 拿掉含 gitleaks 的目錄，git push 要用的其他目錄留著
    minimal = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep)
                              if d and shutil.which("gitleaks", path=d) is None)
    assert shutil.which("gitleaks", path=minimal) is None, "minimal PATH still finds gitleaks"
    fakebin = RUN / "fakebin"
    write(fakebin / "gitleaks.bat", "@echo off\r\nping -n 31 127.0.0.1 >nul\r\nexit /b 0\r\n")
    nolocal = str(RUN / "no-localappdata")

    print("== repo 和 env 能改的東西都不能放寬 gitleaks：enforce 要擋下")
    for name, committed, staged, env in [
            ("toml_allowlist", {".gitleaks.toml": TOML_ALLOW}, LEAK, enf),
            ("gitleaksignore", {".gitleaksignore": IGNORE}, LEAK, enf),
            ("inline_allow", {}, LEAK_ALLOW, enf),
            ("env_GITLEAKS_CONFIG", {}, LEAK, {**enf, "GITLEAKS_CONFIG": str(permissive_path)}),
            ("env_CONFIG_TOML", {}, LEAK, {**enf, "GITLEAKS_CONFIG_TOML": PERMISSIVE}),
            ("all_four_combined", {".gitleaks.toml": TOML_ALLOW, ".gitleaksignore": IGNORE}, LEAK_ALLOW,
             {**enf, "GITLEAKS_CONFIG": str(permissive_path)}),
            ("broken_repo_toml", {".gitleaks.toml": BROKEN}, LEAK, enf),
            ("gitattributes_diff", {".gitattributes": "*.md -diff\n"}, LEAK, enf)]:
        run_case(name, hook, committed, staged, "blocked-gitleaks", env)

    print("== 模式與失敗處理")
    run_case("observe_default", hook, {}, LEAK, "pushed-with-warning")
    run_case("observe_bad_value", hook, {}, LEAK, "pushed-with-warning", {"HARNESS_GITLEAKS_MODE": "bogus"})
    run_case("enforce_clean", hook, {}, {"skills/clean.md": "# hello\n"}, "pushed-clean", enf)
    run_case("enforce_no_binary", hook, {}, LEAK, "pushed-failopen", enf, path=minimal, localappdata=nolocal)
    run_case("enforce_timeout", hook, {}, LEAK, "pushed-failopen", enf,
             path=os.pathsep.join([str(fakebin), minimal]), localappdata=nolocal)

    print("== 自製掃描：先擋，.gitattributes 的 -diff 也藏不住內容")
    run_case("custom_layer", hook, {}, {"skills/gh.md": f"tok {CUSTOM_SECRET}\n"}, "blocked-custom", enf)
    run_case("custom_gitattributes", hook, {".gitattributes": "*.md -diff\n"},
             {"skills/key.md": f"# key\n\nANTHROPIC_API_KEY={ANT_SECRET}\n"}, "blocked-custom")


def sweep(before):
    """逾時案例的假 gitleaks 會留下 ping，ping 的工作目錄是 hook 的暫存資料夾，所以 hook 刪不掉它。
    等 ping 結束再把這次跑出來的空資料夾刪掉；只用 rmdir，有東西的資料夾不會被刪。"""
    left = set(Path(tempfile.gettempdir()).glob("harness-gitleaks-*")) - before
    for _ in range(40):
        for d in list(left):
            try:
                d.rmdir()
                left.discard(d)
            except FileNotFoundError:
                left.discard(d)
            except OSError:
                pass
        if not left:
            return
        time.sleep(1)
    print(f"還有 {len(left)} 個 harness-gitleaks 暫存資料夾刪不掉：{sorted(map(str, left))}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    before = set(Path(tempfile.gettempdir()).glob("harness-gitleaks-*"))
    try:
        cases()
    finally:
        sweep(before)
        shutil.rmtree(RUN, onexc=rm_readonly)
    print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed against {HOOK}")
    return 0 if RESULTS and all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
