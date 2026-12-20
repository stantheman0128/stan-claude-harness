# Native Image Guide — Lite Sketchnote & Deep Technical Blueprint

Instructions for `/pickup image` and `/pickup hybrid` modes using native multimodal image generation (e.g., Gemini / Nano Banana image generation tools or subagents).

---

## 1. Choose the Right Visual Style

| Style | When to Use | Information Density |
| :--- | :--- | :--- |
| **Style A — Lite Sketchnote Bento** | Short chats, non-technical recaps, quick 1-glance moodboards | 4 clean quadrants, friendly icons, ultra-sparse 2–6 char labels |
| **Style B — Deep Technical Blueprint** *(ByteByteGo / Distill Cutaway)* | CS capstones, multi-layer systems, state machines, ML/stats pipelines, benchmark-heavy sessions | Full layered architecture stack + branching states + feedback loops + embedded mini-chart + before/after waveform + numbered callout pins `①②③④` |

> **Text Legibility Law**: Even in Style B, keep **zero prose paragraphs**. Use crisp short subsystem headers, compact technical tokens (`L1–L4`, `78 params`, `91ms`, `441.9x→26.2x`, `τ̂`), and numbered visual callout pins (`① ② ③ ④`). Put exact file paths, full equations, and nuanced caveats in the paired chat caption.

---

## 2. Style A — Lite Sketchnote Bento Prompt Template

```text
Style: Modern colorful flat-editorial Bento infographic / playful visual sketchnote on clean soft off-white background (#f8fafc), softly rounded cards, crisp vector icons, dotted arrows, harmonious accents (sky-blue #0ea5e9, coral-amber #f97316, violet #8b5cf6, emerald #10b981). NO dense paragraphs, NO watermarks.
Aspect ratio: 16:9 landscape.
Sections (strictly sparse 2-6 char labels):
1. Top Hero Banner: bold title "[short title]" + glowing icon + 3 icon pills.
2. Middle-Left: winding dotted timeline with 4 colored circles ("01 ...", "02 ...", "03 ...", "04 ...").
3. Middle-Right: 3-icon flow diagram + clean mini bar chart ("舊版" vs "新版").
4. Bottom Bar: glowing pin "目前在這" branching to 3 short action cards.
```

---

## 3. Style B — Deep Technical Blueprint Prompt Template (ByteByteGo / Layered Systems Cutaway)

Use this template for deep CS/engineering/research projects so the generated image captures **genuine architectural complexity**:

```text
Style: High-craft ByteByteGo meets Distill.pub technical systems architecture blueprint poster on a subtle clean pale dot-grid engineering canvas (#f8fafc). Crisp flat-vector diagrams, layered rounded swimlanes, color-coded module stacks (indigo/sky #0ea5e9, coral/amber #f97316, violet #8b5cf6, emerald/teal #10b981, subtle rose #f43f5e for failure/before state), thin directional connector arrows with tiny pill labels, curved dashed feedback loops, subtle glow on the final output. NO paragraphs, NO tiny messy prose, NO watermarks, NO stock-photo people.

Aspect ratio: 16:9 landscape.

Layout — 3 balanced horizontal engineering tiers:
1. Top Header Bar (compact sleek navy-to-indigo/sky strip):
   - Left bold title: "[Project Name & Short Subtitle]"
   - Right 3-4 compact technical pill badges: "[e.g., ~78 params]", "[91ms]", "[3 platforms]"

2. Center Main Architecture Blueprint (spanning full width, high structural richness):
   - Left column: Stacked input signal pills feeding into the pipeline.
   - Multi-column horizontal pipeline across Layer 1 -> Layer 2 -> Layer 3 (with EXPLICIT internal branching state boxes stacked inside Layer 3) -> Layer 4 -> Dual Output badges.
   - Distinct curved dashed feedback-loop arrow sweeping underneath from the Output/Calibration stage back to the online estimator layer.
   - Small glowing numbered callout circles ①, ②, ③, ④ anchored near key subsystems (NO explanatory paragraphs next to them).

3. Bottom Dual Analytical Row (2 rich side-by-side vector panels):
   - Bottom-Left Panel ("[Convergence / Metric Chart Title]"): Clean scientific narrowing funnel curve / log-scale line chart with crisp axis tick labels and 3–4 highlighted data points dropping steeply from left to right.
   - Bottom-Right Panel ("[Before vs After Timeline / State Comparison]"): Stacked horizontal execution waveforms comparing the buggy/old red-coral bar vs. the fixed emerald-teal bar split into active compute and dashed async wait segments, with crisp short tags.

Typography: Bold, razor-sharp Traditional Chinese sans-serif subsystem headers paired with clean monospace-style English/numeric technical tokens (L1, L2, L3, L4, ms, x, %). Zero long sentences.
```

---

## 4. Mandatory Caption Pairing (Decode Pins + Exact Truth)

Right beneath the generated image in chat, write a crisp **numbered legend + exact facts** block:

- **Pins `①②③④` Legend**: 1 concise line per pin mapping the diagram icon to the exact formula, module name, or `file:line`.
- **Exact Metrics & Paths**: Verified links to artifacts/code and exact numerical values not placed inside the graphic.
- **Next Moves**: 2–3 concrete actions the user can choose.

---

## 5. Graceful Fallback (Hosts Without Native Image Generation)

On terminal-only hosts without an image-generation tool:
1. Do **not** fabricate an image path.
2. Output a poster-style self-contained SVG/HTML technical blueprint following [visual-canvas-spec.md](./visual-canvas-spec.md).
3. Include the filled-in Style A or Style B prompt block so the user can paste it into any multimodal image generator.
