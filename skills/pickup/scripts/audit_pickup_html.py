"""Deterministic read-only visual-quality & technical-depth auditor for /pickup HTML.

Pure Python 3.11+ standard library: zero subprocess calls, zero network access,
zero dynamic code evaluation, zero file writes.

Scores a generated HTML pickup canvas (0..100) to reject BOTH failure modes:
  1. "Markdown-in-a-gray-card" text walls (long paragraphs, bullet walls, static
     monochrome styling, disallowed external assets).
  2. Oversimplified toy diagrams in `--depth deep` CS/engineering mode (too few
     SVG/Canvas figures, largest SVG lacking layered structural primitives, or
     insufficient interactive exploration controls).
"""

from __future__ import annotations

import argparse
import html.parser
import json
import pathlib
import re
import sys

ALLOWLISTED_EXTERNAL_PREFIXES = (
    "https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js",
)

SVG_PRIMITIVE_TAGS = {
    "rect",
    "circle",
    "ellipse",
    "path",
    "line",
    "polygon",
    "polyline",
}

HIDDEN_CONTAINER_TAGS = {"script", "style", "template", "details"}
INTERACTIVE_ATTR_HINTS = (
    "onclick",
    "data-step",
    "data-tab",
    "data-lens",
    "data-turn",
    "data-detail",
    "data-node",
)

HEX_COLOR_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
CHART_TOKEN_RE = re.compile(r"--chart-[1-6]")
HSL_RGB_RE = re.compile(r"(?:rgba?|hsla?)\(\s*([^)]+)\)", re.IGNORECASE)
GRADIENT_RE = re.compile(r"(?:linear|radial|conic)-gradient\(", re.IGNORECASE)
KEYFRAMES_RE = re.compile(r"@keyframes\b|animation\s*:\s*(?!none\b)[a-zA-Z0-9_-]+", re.IGNORECASE)
REDUCED_MOTION_RE = re.compile(r"prefers-reduced-motion", re.IGNORECASE)
ADD_LISTENER_RE = re.compile(r"addEventListener\s*\(", re.IGNORECASE)


def _normalize_text(raw: str) -> str:
    return re.sub(r"\s+", " ", raw).strip()


def _is_colorful_hex(hex_digits: str) -> str | None:
    if len(hex_digits) == 3:
        r, g, b = (int(ch * 2, 16) for ch in hex_digits)
    elif len(hex_digits) == 6:
        r = int(hex_digits[0:2], 16)
        g = int(hex_digits[2:4], 16)
        b = int(hex_digits[4:6], 16)
    else:
        return None
    if max(r, g, b) - min(r, g, b) < 28:
        return None
    return f"rgb:{r // 64}-{g // 64}-{b // 64}"


def _is_colorful_func(args_str: str) -> str | None:
    parts = re.split(r"[\s,/]+", args_str.strip())
    if len(parts) < 3:
        return None
    nums: list[float] = []
    for p in parts[:3]:
        p_clean = p.rstrip("%deg")
        try:
            nums.append(float(p_clean))
        except ValueError:
            return None
    if "%" in parts[1]:
        if nums[1] >= 20:
            return f"hsl:{int(nums[0] // 45)}"
        return None
    r, g, b = nums[0], nums[1], nums[2]
    if max(r, g, b) - min(r, g, b) >= 28:
        return f"rgb:{int(r // 64)}-{int(g // 64)}-{int(b // 64)}"
    return None


class PickupHTMLInspector(html.parser.HTMLParser):
    """Single-pass read-only HTML structural inspector."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hidden_depth = 0
        self.tag_stack: list[tuple[str, bool]] = []
        self.style_chunks: list[str] = []
        self.script_chunks: list[str] = []
        self.in_style = False
        self.in_script = False

        self.in_p = False
        self.p_hidden = False
        self.p_buf: list[str] = []
        self.long_visible_paragraphs: list[dict[str, object]] = []

        self.list_stack: list[dict[str, object]] = []
        self.in_li = False
        self.li_buf: list[str] = []
        self.visible_bullet_walls: list[dict[str, object]] = []

        self.svg_stack: list[int] = []
        self.svg_primitive_counts: list[int] = []
        self.canvas_count = 0

        self.button_count = 0
        self.input_count = 0
        self.select_count = 0
        self.details_count = 0
        self.interactive_attr_hits = 0
        self.external_disallowed: list[str] = []

    def _attr_marks_hidden(self, attrs_dict: dict[str, str | None]) -> bool:
        if "hidden" in attrs_dict:
            return True
        if attrs_dict.get("aria-hidden") == "true":
            return True
        for key in ("data-detail", "data-drawer", "data-tooltip"):
            if key in attrs_dict:
                return True
        cls = (attrs_dict.get("class") or "").lower()
        if re.search(r"(?:^|\s)hidden(?:\s|$)", cls):
            return True
        style = (attrs_dict.get("style") or "").lower()
        if "display:none" in style.replace(" ", ""):
            return True
        return False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attrs_dict = {k.lower(): v for k, v in attrs}

        if t == "script":
            src = attrs_dict.get("src") or ""
            if src.startswith(("http://", "https://", "//")):
                if not any(src.startswith(pref) for pref in ALLOWLISTED_EXTERNAL_PREFIXES):
                    self.external_disallowed.append(src)
            self.in_script = True
        elif t == "link":
            rel = (attrs_dict.get("rel") or "").lower()
            href = attrs_dict.get("href") or ""
            if "stylesheet" in rel and href.startswith(("http://", "https://", "//")):
                self.external_disallowed.append(href)
        elif t == "style":
            self.in_style = True
        elif t == "button":
            self.button_count += 1
        elif t == "input":
            self.input_count += 1
        elif t == "select":
            self.select_count += 1
        elif t == "details":
            self.details_count += 1
        elif t == "canvas":
            self.canvas_count += 1
        elif t == "svg":
            self.svg_stack.append(0)
        elif t in SVG_PRIMITIVE_TAGS and self.svg_stack:
            self.svg_stack[-1] += 1

        if any(attr in attrs_dict for attr in INTERACTIVE_ATTR_HINTS):
            self.interactive_attr_hits += 1

        marks_hidden = (t in HIDDEN_CONTAINER_TAGS) or self._attr_marks_hidden(attrs_dict)
        if marks_hidden:
            self.hidden_depth += 1
        self.tag_stack.append((t, marks_hidden))

        if t == "p" and not self.in_p:
            self.in_p = True
            self.p_hidden = self.hidden_depth > 0
            self.p_buf = []
        elif t in {"ul", "ol"}:
            self.list_stack.append({"tag": t, "hidden": self.hidden_depth > 0, "items": []})
        elif t == "li" and self.list_stack:
            self.in_li = True
            self.li_buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "script":
            self.in_script = False
        elif t == "style":
            self.in_style = False
        elif t == "svg" and self.svg_stack:
            self.svg_primitive_counts.append(self.svg_stack.pop())
        elif t == "p" and self.in_p:
            txt = _normalize_text("".join(self.p_buf))
            if not self.p_hidden and len(txt) > 160:
                self.long_visible_paragraphs.append(
                    {"length": len(txt), "preview": txt[:60] + "..."}
                )
            self.in_p = False
            self.p_buf = []
        elif t == "li" and self.in_li and self.list_stack:
            item_txt = _normalize_text("".join(self.li_buf))
            if item_txt:
                items = self.list_stack[-1]["items"]
                if isinstance(items, list):
                    items.append(item_txt)
            self.in_li = False
            self.li_buf = []
        elif t in {"ul", "ol"} and self.list_stack:
            lst = self.list_stack.pop()
            items = lst["items"]
            if not lst["hidden"] and isinstance(items, list) and len(items) >= 4:
                avg_len = sum(len(x) for x in items) / len(items)
                if avg_len > 28:
                    self.visible_bullet_walls.append(
                        {
                            "tag": lst["tag"],
                            "item_count": len(items),
                            "avg_item_chars": round(avg_len, 1),
                        }
                    )

        for idx in range(len(self.tag_stack) - 1, -1, -1):
            if self.tag_stack[idx][0] == t:
                _, was_hidden = self.tag_stack.pop(idx)
                if was_hidden and self.hidden_depth > 0:
                    self.hidden_depth -= 1
                break

    def handle_data(self, data: str) -> None:
        if self.in_style:
            self.style_chunks.append(data)
        elif self.in_script:
            self.script_chunks.append(data)
        if self.in_p:
            self.p_buf.append(data)
        if self.in_li:
            self.li_buf.append(data)


def audit_html(html_text: str, depth: str = "auto") -> dict[str, object]:
    inspector = PickupHTMLInspector()
    inspector.feed(html_text)
    inspector.close()

    style_text = "\n".join(inspector.style_chunks)
    script_text = "\n".join(inspector.script_chunks)
    css_source = style_text + "\n" + html_text

    score = 100
    findings: list[str] = []

    # 1. Text-wall & bullet-wall scoring
    p_count = len(inspector.long_visible_paragraphs)
    if p_count > 0:
        penalty = min(30, p_count * 12)
        score -= penalty
        findings.append(
            f"Text wall: {p_count} visible <p> block(s) exceed 160 chars (-{penalty})"
        )

    bw_count = len(inspector.visible_bullet_walls)
    if bw_count > 0:
        penalty = min(40, bw_count * 10)
        score -= penalty
        findings.append(
            f"Bullet wall: {bw_count} visible list(s) with >=4 long items (-{penalty})"
        )

    # 2. Visual figures & technical diagram depth
    rich_svgs = sum(1 for count in inspector.svg_primitive_counts if count >= 4)
    max_svg_primitives = max(inspector.svg_primitive_counts, default=0)
    visual_figure_count = rich_svgs + inspector.canvas_count
    interactive_controls = (
        inspector.button_count
        + inspector.input_count
        + inspector.select_count
        + inspector.details_count
    )

    if visual_figure_count < 1:
        score -= 20
        findings.append("Missing substantial <svg> (>=4 primitives) or <canvas> figure (-20)")

    # Note: Also inspect script-rendered SVGs lightly via primitive tag mentions if needed
    effective_depth = depth
    if depth == "deep":
        if visual_figure_count < 2:
            score -= 15
            findings.append(
                f"Deep mode expects >=2 substantial SVG/Canvas figures (got {visual_figure_count}) (-15)"
            )
        if max_svg_primitives < 18 and inspector.canvas_count == 0:
            score -= 15
            findings.append(
                f"Shallow diagram depth for deep mode: largest SVG has {max_svg_primitives} primitives (<18) (-15)"
            )
        if interactive_controls < 4:
            score -= 10
            findings.append(
                f"Deep mode expects >=4 interactive exploration controls (got {interactive_controls}) (-10)"
            )

    # 3. Motion & reduced-motion
    has_animation = bool(KEYFRAMES_RE.search(css_source))
    has_reduced_motion = bool(REDUCED_MOTION_RE.search(css_source))
    if not has_animation:
        score -= 15
        findings.append("No CSS @keyframes / animation found (-15)")
    elif not has_reduced_motion:
        score -= 5
        findings.append("Animation found without prefers-reduced-motion guard (-5)")

    # 4. Color diversity
    color_buckets: set[str] = set()
    for match in CHART_TOKEN_RE.finditer(html_text):
        color_buckets.add(f"token:{match.group(0)}")
    for match in HEX_COLOR_RE.finditer(css_source):
        bucket = _is_colorful_hex(match.group(1))
        if bucket:
            color_buckets.add(bucket)
    for match in HSL_RGB_RE.finditer(css_source):
        bucket = _is_colorful_func(match.group(1))
        if bucket:
            color_buckets.add(bucket)
    has_gradient = bool(GRADIENT_RE.search(css_source))

    if len(color_buckets) < 3 and not has_gradient:
        score -= 15
        findings.append(
            f"Low color diversity: only {len(color_buckets)} distinct accent bucket(s) (-15)"
        )

    # 5. Interactive progressive disclosure
    has_interactivity = (
        interactive_controls > 0
        or inspector.interactive_attr_hits > 0
        or bool(ADD_LISTENER_RE.search(script_text))
    )
    if not has_interactivity:
        score -= 10
        findings.append("No interactive disclosure controls found (-10)")

    # 6. External asset hygiene
    if inspector.external_disallowed:
        penalty = min(20, len(inspector.external_disallowed) * 10)
        score -= penalty
        findings.append(
            f"Disallowed external script/stylesheet URL(s): {', '.join(inspector.external_disallowed[:3])} (-{penalty})"
        )

    score = max(0, min(100, score))

    return {
        "score": score,
        "depth": effective_depth,
        "findings": findings,
        "metrics": {
            "long_visible_paragraphs": p_count,
            "visible_bullet_walls": bw_count,
            "rich_svg_count": rich_svgs,
            "max_svg_primitives": max_svg_primitives,
            "visual_figure_count": visual_figure_count,
            "canvas_count": inspector.canvas_count,
            "has_animation": has_animation,
            "has_reduced_motion": has_reduced_motion,
            "accent_color_buckets": len(color_buckets),
            "has_gradient": has_gradient,
            "interactive_buttons": inspector.button_count,
            "interactive_inputs": inspector.input_count,
            "interactive_details": inspector.details_count,
            "interactive_controls": interactive_controls,
            "interactive_attr_hits": inspector.interactive_attr_hits,
            "disallowed_external_assets": inspector.external_disallowed,
        },
        "details": {
            "long_paragraphs": inspector.long_visible_paragraphs[:5],
            "bullet_walls": inspector.visible_bullet_walls[:5],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit a /pickup HTML canvas for visual-first quality & depth (0..100)."
    )
    parser.add_argument("html_file", type=pathlib.Path, help="Path to HTML artifact")
    parser.add_argument(
        "--depth",
        choices=("auto", "lite", "deep"),
        default="auto",
        help="Evaluation depth rubric (default: auto)",
    )
    parser.add_argument(
        "--min-score",
        type=int,
        default=75,
        help="Minimum passing score (default: 75)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print structured JSON output",
    )
    args = parser.parse_args(argv)

    target = args.html_file.resolve()
    if not target.is_file():
        print(f"ERROR: File not found: {target}", file=sys.stderr)
        return 2

    html_text = target.read_text(encoding="utf-8", errors="replace")
    report = audit_html(html_text, depth=args.depth)
    report["file"] = target.name
    report["passed"] = int(report["score"]) >= args.min_score

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report["passed"] else "FAIL"
        print(
            f"{status}: {target.name} [{args.depth}] visual score = {report['score']}/100 (min {args.min_score})"
        )
        m = report["metrics"]
        print(
            f"  long_p={m['long_visible_paragraphs']} bullet_walls={m['visible_bullet_walls']} "
            f"figs={m['visual_figure_count']} max_svg_prims={m['max_svg_primitives']} "
            f"controls={m['interactive_controls']} anim={m['has_animation']} "
            f"reduced_motion={m['has_reduced_motion']} accents={m['accent_color_buckets']}"
        )
        for finding in report["findings"]:
            print(f"  - {finding}")

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
