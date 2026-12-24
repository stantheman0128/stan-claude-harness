"""Starts verifier_write_guard.py as a module, so that its compiled code is cached between commands."""
import importlib.util
import os
import sys

try:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "verifier_write_guard.py")
    spec = importlib.util.spec_from_file_location("verifier_write_guard", path)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    code = guard.cli(sys.argv[1:])
except BaseException:
    code = 0 if "--observe" in sys.argv[1:] else 2
sys.exit(code)
