#!/usr/bin/env python
"""evals/harness-rules/run.py 的 JobTree 測試，不會呼叫模型，只在 Windows 上跑。

    py -I tests/test_eval_jobtree.py [evals/harness-rules 資料夾]

1. 以暫停狀態啟動的 cmd.exe 加進 job、恢復執行，再用 start /b 開一個脫離的孫程序後結束。
   孫程序要還在 job 裡，close() 要把它殺掉並回報剩 0 個。
2. 對打不開的 pid 建 JobTree 要丟 OSError，runner 遇到這個例外就不跑 claude。
"""
import ctypes
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.dont_write_bytecode = True
EVALS = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "evals" / "harness-rules"
sys.path.insert(0, str(EVALS))
import run  # noqa: E402


def active(job):
    acct = run._Accounting()
    ok = run._QueryInformationJobObject(job.job, 1, ctypes.byref(acct), ctypes.sizeof(acct), None)
    return acct.ActiveProcesses if ok else None, acct.TotalProcesses if ok else None


results = []
flags = subprocess.CREATE_NEW_PROCESS_GROUP | run.CREATE_SUSPENDED
p = subprocess.Popen(["cmd", "/c", "start", "/b", sys.executable, "-I", "-c", "import time; time.sleep(120)"],
                     creationflags=flags, stdin=subprocess.DEVNULL)
job = run.JobTree(p.pid)
rc = p.wait(timeout=30)
time.sleep(1.5)
alive, total = active(job)
print(f"1. cmd.exe exited rc={rc}; job now has {alive} active of {total} total processes")
t0 = time.monotonic()
left = job.close()
print(f"   close() -> {left} left, took {time.monotonic() - t0:.2f}s")
results.append(bool(alive) and alive >= 1 and left == 0)
print("   PASS" if results[-1] else "   FAIL")

try:
    run.JobTree(0)
    results.append(False)
    print("2. FAIL: JobTree(0) did not raise")
except OSError as e:
    results.append(True)
    print(f"2. JobTree(0) raised OSError: {e}\n   PASS")

print(f"\n{sum(results)}/{len(results)} passed against {EVALS / 'run.py'}")
sys.exit(0 if all(results) else 1)
