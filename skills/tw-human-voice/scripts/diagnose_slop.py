"""Deterministic read-only Taiwan Mandarin AI-slop & bullet-density linter.

Pure Python 3.11+ standard library, zero network calls, zero file writes.
Inspects a Traditional Chinese draft and emits a 0..100 slop score plus concrete
replacement hints for translationese clichés and bullet-heavy drafts.
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import re
import sys

SLOP_PATTERNS: list[dict[str, str]] = [
    {
        "pattern": r"這是一個非常好的問題|這是個好問題|這是一個很棒的問題",
        "reason": "客服式客套開場",
        "fix": "直接砍掉，第一句就給結論或點破盲點",
    },
    {
        "pattern": r"總而言之|綜上所述|總結來說|總的來說",
        "reason": "公文式結尾連接詞",
        "fix": "刪掉，直接講最後的建議或最後一個具體事實",
    },
    {
        "pattern": r"值得注意的是|需要特別指出的是|不可忽視的是",
        "reason": "英文 Notably / It is worth noting 翻譯腔",
        "fix": "刪掉，直接講那個事實；如果是風險，就說會出什麼事",
    },
    {
        "pattern": r"不僅僅是.{1,30}更是|不僅是.{1,30}而且是",
        "reason": "英文 Not only... but also 濫用句型",
        "fix": "拆成兩句短句，或直接講真正重要的後半句",
    },
    {
        "pattern": r"扮演著至關重要的角色|發揮著不可或缺的作用|至關重要",
        "reason": "空洞形容詞堆砌 (play a crucial role)",
        "fix": "直接講『少了它會怎樣』或『關鍵在這』",
    },
    {
        "pattern": r"在當今.{0,20}時代|隨著.{1,20}的快速發展",
        "reason": "作文八股開場",
        "fix": "整句刪除，直接切入主題",
    },
    {
        "pattern": r"讓我們深入探討|接下來我們將探討|以下為您整理",
        "reason": "簡報播報員腔調",
        "fix": "刪除預告，直接進重點",
    },
    {
        "pattern": r"雙刃劍|是一把雙面刃",
        "reason": "陳腔濫調比喻",
        "fix": "直接講好處是什麼、代價是什麼",
    },
    {
        "pattern": r"賦能|抓手|閉環|顆粒度對齊|底層邏輯",
        "reason": "過度商業黑話／生硬管理術語",
        "fix": "換成台灣日常白話：『幫你省事』、『關鍵切入點』、『跑通整套流程』",
    },
]

BOLD_COLON_RE = re.compile(r"\*\*[^*\n]{2,20}\*\*\s*[：:]")
BULLET_LINE_RE = re.compile(r"^(?:[-*•]|\d+\.)\s+")
DEFENSIVE_HEDGING_RE = re.compile(
    r"尚無法確認|無法確認|缺乏相關資料|缺乏必要|不能據此判斷|無法據此|僅能作為|僅供參考|"
    r"仍需進一步確認|仍待進一步|尚待釐清|尚待確認|無法確定|難以斷定|有待商榷"
)
SENT_SPLIT_RE = re.compile(r"[。！？\n]+")


def analyze_defensive_hedging(text: str) -> dict[str, object]:
    hits = [m.group(0) for m in DEFENSIVE_HEDGING_RE.finditer(text)]
    count = len(hits)
    distress = count >= 2 or (count >= 1 and len(text.strip()) <= 220)
    hint = (
        "偵測到防禦性寫法群聚：請視為上游資訊缺口求救訊號，先整理待補充的實驗/資料/邏輯問題給作者回答，切勿直接刪句或硬改成肯定句。"
        if distress
        else ""
    )
    return {
        "count": count,
        "hits": hits,
        "distress_signal": distress,
        "hint": hint,
    }


def analyze_sentence_rhythm(text: str) -> dict[str, object]:
    clean_lines = [
        ln.strip()
        for ln in text.splitlines()
        if ln.strip() and not ln.strip().startswith("```")
    ]
    joined = "\n".join(clean_lines)
    sents = [s.strip() for s in SENT_SPLIT_RE.split(joined) if len(s.strip()) >= 3]
    n = len(sents)
    if n == 0:
        return {"sentence_count": 0, "mean_chars": 0.0, "sd_chars": 0.0, "flat_short_warning": False}
    lengths = [len(s) for s in sents]
    mean_c = sum(lengths) / n
    var = sum((x - mean_c) ** 2 for x in lengths) / n
    sd_c = math.sqrt(var)
    return {
        "sentence_count": n,
        "mean_chars": round(mean_c, 1),
        "sd_chars": round(sd_c, 1),
        "flat_short_warning": (n >= 5 and mean_c < 28.0 and sd_c < 12.0),
    }


def diagnose_text(text: str) -> dict[str, object]:
    issues: list[dict[str, str]] = []
    score = 0

    for item in SLOP_PATTERNS:
        for match in re.finditer(item["pattern"], text):
            issues.append(
                {
                    "matched_text": match.group(0),
                    "reason": item["reason"],
                    "fix": item["fix"],
                }
            )
            score += 14

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    total_lines = max(len(lines), 1)

    # Informational only: bold labels that mark key points are fine and add no score.
    bold_colon_count = len(BOLD_COLON_RE.findall(text))

    bullet_lines = sum(1 for ln in lines if BULLET_LINE_RE.match(ln))
    bullet_density = bullet_lines / total_lines
    if bullet_density > 0.65 and total_lines >= 5:
        score += 15
        issues.append(
            {
                "matched_text": f"條列行數佔比高達 {bullet_density:.0%}",
                "reason": "整篇像規格說明書，缺少先破題再展開的聊天節奏",
                "fix": "開頭先用 2~3 句講清楚核心判斷，再列出最關鍵的 2~3 點即可",
            }
        )

    score = min(score, 100)
    if score >= 60:
        verdict = "HEAVY_AI_SLOP"
    elif score >= 30:
        verdict = "MODERATE_AI_SLOP"
    else:
        verdict = "NATURAL_TW_VOICE"

    return {
        "slop_score": score,
        "verdict": verdict,
        "bullet_density": round(bullet_density, 2),
        "bold_colon_count": bold_colon_count,
        "issue_count": len(issues),
        "issues": issues,
        "defensive_hedging": analyze_defensive_hedging(text),
        "sentence_rhythm": analyze_sentence_rhythm(text),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only Taiwan Mandarin AI-slop & bullet-density linter."
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--text", type=str, help="Inline Traditional Chinese text to inspect.")
    source.add_argument("--file", type=pathlib.Path, help="Path to a UTF-8 text or markdown file.")
    parser.add_argument(
        "--max-score",
        type=int,
        default=None,
        help="Optional threshold (0..100). Exit with status 1 if slop_score exceeds this value.",
    )
    args = parser.parse_args(argv)

    if args.file is not None:
        if not args.file.is_file():
            print(f"ERROR: File not found: {args.file}", file=sys.stderr)
            return 2
        content = args.file.read_text(encoding="utf-8")
    else:
        content = args.text

    report = diagnose_text(content)
    print(json.dumps(report, ensure_ascii=False, indent=2))

    if args.max_score is not None and int(report["slop_score"]) > args.max_score:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
