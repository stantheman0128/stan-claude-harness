---
name: pickup
description: >-
  Dual-tier human-memory context recovery and visual session-recap skill (lite
  Colorful Bento and deep CS Visual Studio HTML canvases, native image
  sketchnote or ByteByteGo technical blueprints, quick brief, and hybrid modes)
  with a 2-4 turn rewind timeline, layered animated architecture diagrams,
  quantitative charts, and plain-language result interpretation. Use when
  invoked with /pickup or $pickup, or when the user asks to catch up after a
  pause or context switch, visualize complex system architectures, state
  machines, algorithms, or benchmarks, or understand what was built and how to
  read outputs. Do not use for standalone concept or syntax Q&A unrelated to
  the current session, code implementation or debugging tasks, formal security
  or compliance audit reports, or pure AI-to-AI state compaction files.
license: MIT
compatibility: Works across Antigravity, Claude Code, Codex, Cursor, and Gemini CLI. Optional Python 3.11+ for scripts/audit_pickup_html.py and scripts/validate_skill.py.
metadata:
  author: stantheman0128
  version: "2.0.0"
allowed-tools: Read Grep Glob Bash(git:*) Bash(python:*)
---

# Pickup v2.0 — Dual-Tier Human-Memory Context Recovery & Deep Visual Studio

Restore a human user's mental model after a pause, interruption, or parallel-session switch—**without sacrificing technical depth** and **without dumping gray-card walls of text**.

Unlike AI-to-AI compaction notes (built to save tokens for the next model), `pickup` targets **human comprehension**: simple sessions stay fast and playful (`lite`), while deep CS, systems, ML/stats, or capstone projects escalate automatically into an interactive **Deep CS Visual Studio (`deep`)** inspired by Distill.pub, Bret Victor explorable explanations, and ByteByteGo layered blueprints.

## Operating Guardrails

1. **Read-Only First**: Inspect current conversation context and relevant workspace files/logs read-only. Create only the pickup visual artifact (`html` / `image` / `hybrid`); wait for explicit user instruction before editing project source code or resuming tasks.
2. **Ground-Truth Check**: Verify displayed numbers, formulas, paths, and status against live files, recent `git status`/`git diff`, or actual benchmark logs before rendering.
3. **Separate Low Prose from Low Depth**: Keep visible prose tight and scannable, while expressing **full engineering rigor** through layered diagrams, state machines, typed edges, real charts, interactive parameter labs, and click-to-inspect drawers.
4. **Skip Corporate PM Clutter by Default**: Omit health badges (`健康度`), 4-bucket status checklists (`已驗證 / 完成 / 進行中 / 尚未做 / 卡點`), and standalone `走過的死路與關鍵決策` sections unless requested. Fold only a pivotal pivot into the 2–4 turn rewind when it helps memory snap back.

---

## Complexity Auto-Tiering (`lite` vs. `deep`)

Choose the complexity tier automatically from the session content (users may also override explicitly with `/pickup lite` or `/pickup deep`):

| Tier | Auto-Select When | Visual Target |
| :--- | :--- | :--- |
| **`lite`** | Short chats, simple utilities, single-file tweaks, non-technical recaps | Single-screen Colorful Bento canvas: compact SVG flow, clickable 2–4 turn rewind, 2–3 next-move cards. |
| **`deep`** *(CS Visual Studio)* | CS/engineering capstones, multi-layer pipelines, state machines, algorithms/formulas, real benchmark datasets, or `>= 3` interacting modules | Multi-lens interactive workspace: Hero + KPI spark strip, technical rewind rail, Lens/Tab switcher containing layered SVG/Canvas blueprints (`>= 18` primitives + feedback loops), animated state-machine replay, real quantitative plots (funnel/Pareto/calibration), and explorable formula sliders. |

---

## The 4 Memory-Jogging Beats

Every `/pickup` output—`lite`, `deep`, `image`, or `brief`—delivers these four recall beats in order:

1. **Project / Session Big Picture (`這個專案／session 在做什麼`)**: Visual mission banner (+ KPI spark strip in `deep` mode) giving enough context to reconnect *what* we are building and *why*—never a cryptic stub.
2. **Recent 2–4 Turn Rewind (`最近 2–4 組對話回溯`)**: Chronological rewind of the last 2–4 key exchanges or engineering milestones as clickable colorful timeline nodes (details live inside a single animated Spotlight Drawer).
3. **How It Works & How to Read Results (`當初怎麼做的 ＋ 結果怎麼解讀`)**:
   - In **`lite`**: Animated SVG flow diagram with semantic verb arrows + concise comparison bars.
   - In **`deep`**: Multi-layer swimlane blueprint with typed payload labels & clickable module inspector, animated before/after state-machine or waveform replay, real quantitative plots (log-scale funnels, Pareto scatter, target calibration bands) with direct visual callouts explaining *how to read them*, plus interactive parameter playgrounds where formulas benefit from hands-on intuition.
4. **Current Anchor & Next Moves (`現在最新狀態 & 接下來可以幹嘛`)**: Pulsing "You Are Here" anchor grounded in real session state + 2–3 colorful actionable next-move cards.

---

## Mode Routing & Host Adaptation

Default to **`html`** when unspecified.

| Mode | Trigger Examples | Output Strategy |
| :--- | :--- | :--- |
| **`html`** *(Default)* | `/pickup`, `/pickup deep`, `幫我 pickup 一下`, `做視覺化網頁` | **Antigravity**: Standalone side-pane HTML artifact using host theme tokens + allowlisted Tailwind script (or inline CSS). **Other agents**: Self-contained single-file `.html` (`prefers-color-scheme`, zero external CDN links). |
| **`image`** | `/pickup image`, `畫架構藍圖`, `用生圖給我看` | Pick **Lite Sketchnote** for simple sessions or **Deep Technical Blueprint (ByteByteGo layered cutaway)** for CS/engineering sessions. Use native image generation when available (paired with a concise caption decoding numbered pins `①②③④` and exact file links). On terminal-only hosts, emit a poster-style SVG/HTML graphic plus the ready-to-paste prompt. |
| **`brief`** | `/pickup brief`, `快速文字版` | 4 short conversational prose blocks matching the 4 beats—no tables or bullet walls. |
| **`hybrid`** | `/pickup hybrid`, `藍圖加互動網頁` | Native blueprint/hero illustration paired with the full interactive HTML studio. |

---

## Visual-First Design Laws

Before authoring HTML, read [visual-canvas-spec.md](./references/visual-canvas-spec.md). Before calling native image generation, read [native-image-guide.md](./references/native-image-guide.md).

- **High Visual Density, Low Prose Density**: Keep visible cards compact (no long `> 160` char `<p>` blocks, no uncollapsed `>= 4`-item long bullet lists). Place formulas, exact params, `file:line` pointers, and raw tables inside **click-to-inspect drawers, Lens tabs, or `<details>` panels**.
- **Color-Coded Subsystems**: Assign distinct harmonious accent families (sky/indigo, coral/amber, violet/rose, emerald/teal) safe across light and dark themes.
- **Purposeful Motion**: Animate flowing `stroke-dashoffset` connectors, feedback loops, pulsing beacons, playhead cursors, and smooth tab/drawer transitions, always guarded by `@media (prefers-reduced-motion: reduce)`.
- **Readability & Responsiveness**: Minimum `12px` text (including SVG `<text>`), responsive down to `360px` wide (wrap wide blueprints in `overflow-x-auto`).

---

## Workflow & 0-Token Verification

1. **Gather Ground Truth**: Review the last 2–4 exchanges and inspect real workspace files, scripts, artifacts, or benchmark JSON/logs read-only.
2. **Select Tier & Mode**: Pick `lite` or `deep` (auto-escalate for CS/systems/benchmarks) and mode (`html` default, `image`, `brief`, or `hybrid`).
3. **Render Artifact**: Follow the matching reference blueprint.
4. **Verify HTML Quality (Mandatory for `html` / `hybrid`)**:
   ```bash
   python -B scripts/audit_pickup_html.py path/to/pickup_recap.html --depth deep --min-score 80
   ```
   *(Use `--depth lite --min-score 75` for simple non-technical sessions.)* Remediate any text-wall, bullet-wall, shallow-diagram, missing-animation, low-color, or external-asset findings before sharing.
5. **Present Concisely**: Return a crisp 2–4 line pointer to the artifact (never re-dump the whole visual as chat prose) and offer the next choices.

---

## Reference Index

- [visual-canvas-spec.md](./references/visual-canvas-spec.md): Dual-tier Colorful Bento & Deep CS Visual Studio blueprint (5 complex visual structures, Lens switcher, prose/depth balance, motion snippets, token rules).
- [native-image-guide.md](./references/native-image-guide.md): Lite Sketchnote AND Deep Technical Blueprint (ByteByteGo layered cutaway) prompt templates, numbered-pin caption pairing, and terminal-host fallback.
- [audit_pickup_html.py](./scripts/audit_pickup_html.py): Pure Python 3.11+ read-only HTML auditor (`--depth auto|lite|deep`) catching both gray-card text walls AND oversimplified toy diagrams.
- [validate_skill.py](./scripts/validate_skill.py): Bundle validator verifying frontmatter, relative links, `evals/evals.json`, and Zero-PII compliance.
- [evals.json](./evals/evals.json): 13 trigger evals + 4 behavioral assertions covering both `lite` and `deep` CS workflows.
