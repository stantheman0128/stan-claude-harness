"""
CLI helper for the `tw-human-voice` Agent Skill.
Works both inside `C:\\Users\\stans\\projects\\tw-human-voice` and when installed globally
under `~/.agents/skills/tw-human-voice` or `~/.claude/skills/tw-human-voice`.
"""

from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

CANDIDATE_ROOTS = [
    Path(__file__).resolve().parents[4],
    Path(r"C:\Users\stans\projects\tw-human-voice"),
]
for candidate in CANDIDATE_ROOTS:
    if (candidate / "core" / "prompt_spec.py").exists():
        if str(candidate) not in sys.path:
            sys.path.insert(0, str(candidate))
        break

from core.prompt_spec import diagnose_slop
from core.engine import rewrite_to_human


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="TW Human Voice Skill Helper")
    parser.add_argument("--diagnose", type=str, help="檢測文字的 AI 官腔指數 (0~100)")
    parser.add_argument("--rewrite", type=str, help="重排敘事脈絡並改寫為台灣人話")
    parser.add_argument("--context", type=str, default="", help="使用者的原始問題或情境")
    parser.add_argument("--style", type=str, default="pro-casual", choices=["pro-casual", "chatty", "direct"])
    parser.add_argument("--backend", type=str, default="auto", choices=["auto", "gemini", "ollama"])
    args = parser.parse_args()

    if args.diagnose:
        report = diagnose_slop(args.diagnose)
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    elif args.rewrite:
        res = rewrite_to_human(
            draft=args.rewrite,
            user_context=args.context,
            style=args.style,
            backend=args.backend,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
