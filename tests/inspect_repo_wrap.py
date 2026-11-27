"""test_inspect_repo.py 的輔助腳本：載入要測的 inspect_repo.py，改上限或記錄呼叫之後再跑它的 main。

    py -I inspect_repo_wrap.py cap   <script> <上限> <repo>    把 MAX_FILES 調小
    py -I inspect_repo_wrap.py walk  <script> <上限> <repo>    把 MAX_WALK 調小
    py -I inspect_repo_wrap.py trace <script> <repo>           記下會跟著 symlink 走的呼叫

trace 記的是 os.stat（跟隨 symlink 時）、os.path.realpath、io.open、os.scandir。Python 3.13 的 pathlib
裡，is_file、is_dir、exists、resolve、iterdir、open 都會走到這幾個；lstat、islink、isjunction 不跟隨，不記。
最後印出 TRACE_VIOLATIONS，也就是路徑經過 repo 裡 symlink 或 junction 的呼叫數。
"""
import importlib.util
import io
import os
import sys
from pathlib import Path

mode, script = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("inspect_repo_under_test", script)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

if mode in ("cap", "walk"):
    setattr(mod, "MAX_FILES" if mode == "cap" else "MAX_WALK", int(sys.argv[3]))
    sys.argv = [script, sys.argv[4]]
    sys.exit(mod.main())

repo = sys.argv[3]
root = Path(repo).resolve()
calls = []
active = False
real_stat, real_realpath, real_open, real_scandir = os.stat, os.path.realpath, io.open, os.scandir


def rec(kind, p):
    if active and not isinstance(p, int):
        calls.append((kind, os.fspath(p)))


def stat(p, *a, follow_symlinks=True, **k):
    if follow_symlinks:
        rec("stat", p)
    return real_stat(p, *a, follow_symlinks=follow_symlinks, **k)


def realpath(p, *a, **k):
    rec("realpath", p)
    return real_realpath(p, *a, **k)


def open_(f, *a, **k):
    rec("open", f)
    return real_open(f, *a, **k)


def scandir(p="."):
    rec("scandir", p)
    return real_scandir(p)


def through_link(p):
    """p 在 repo 底下，而且路上某一層（含自己）是 symlink 或 junction。只用 lstat，不跟隨。"""
    try:
        parts = Path(os.path.abspath(p)).relative_to(root).parts
    except ValueError:
        return None
    cur = root
    for part in parts:
        cur = cur / part
        if os.path.islink(cur) or os.path.isjunction(cur):
            return cur
    return None


os.stat, os.path.realpath, io.open, os.scandir = stat, realpath, open_, scandir
sys.argv = [script, repo]
active = True
try:
    rc = mod.main()
finally:
    active = False
    os.stat, os.path.realpath, io.open, os.scandir = real_stat, real_realpath, real_open, real_scandir
bad = [(k, p, through_link(p)) for k, p in calls if through_link(p) is not None]
print(f"TRACE_CALLS {len(calls)}")
print(f"TRACE_VIOLATIONS {len(bad)}")
for k, p, link in bad[:20]:
    print(f"TRACE {k} {p} (經過 {link})")
sys.exit(rc)
