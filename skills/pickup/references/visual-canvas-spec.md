# Visual Canvas Spec — Dual-Tier Bento & Deep CS Visual Studio

Design blueprint for `/pickup` HTML artifacts so they look **rich, colorful, animated, and deeply technical**—avoiding both the **gray-card Markdown essay trap** AND **oversimplified toy diagrams**.

---

## 1. Core Principle: High Visual Density, Low Prose Density

Never confuse "avoiding walls of text" with "dumbing down the system." Express full computer-science rigor through **structure, geometry, quantitative plots, motion, and click-to-inspect drawers** instead of paragraphs.

| Zone | Surface Budget (Visible on Load) | Where Full Technical Detail Lives |
| :--- | :--- | :--- |
| Hero title + KPI strip | Concise heading + 2–4 numeric KPI spark tiles | Subtitle chips & inline metadata |
| Rewind timeline node | Step badge (`2–8 chars`) + tiny teaser (`<= 14 chars`) | Animated **Spotlight Drawer** (1 active turn at a time) |
| Architecture / State SVG | Layered boxes, typed edge tags, formulas (`τ̂`, `σ_live`, `p_retry`) | Clickable **Module Technical Inspector** (math, params, `file:line`) |
| Quantitative plots | Plotted SVG/Canvas axes, ribbons, scatter dots, callout pins | Toggle buttons (`Claude/Codex`, `80%/95%`) + `<details>` raw table |
| Uncollapsed `<ul>` / `<ol>` | **`0` lists with `>= 4` long items** | Replace with visual chips, SVG nodes, charts, or drawers |
| Next-move cards | 2–3 vibrant cards with title + concise cue | Click reveals copy-ready prompt hint |

---

## 2. Deep CS Visual Grammar (`deep` Mode Toolbox)

When a session involves CS capstones, multi-layer pipelines, state machines, ML/statistics, algorithms, or real benchmarks, combine **at least 3** of these 5 complex visual structures inside a tabbed **Lens Switcher**:

### A. Multi-Layer Swimlane & Feedback-Loop Blueprint (`>= 18` SVG Primitives)
- Group subsystems into color-coded columns or layers (e.g., `Signal Layer` → `L1 Priors` → `L2 Online Estimator` → `L3 State Machine` → `L4 Calibration` → `Output`).
- Draw **typed edge payload pills** on connectors (data structures, units, formulas—never unlabeled arrows).
- Include **feedback loops, branching forks, or skip connections** using curved animated dashed SVG paths (`stroke-dashoffset`).
- Make every node clickable to update a dedicated **Module Technical Inspector** card below showing exact equation, parameter counts, platform values, and file references.

### B. Animated State-Machine & Before/After Waveform Replay
- Render side-by-side execution tracks (e.g., buggy/baseline vs. fixed/optimized) with color-coded state segments (active compute, blocked/sleep wait, wakeup/error transition).
- Add a playable **time-cursor playhead button** (`▶ 重播時間軸`) that sweeps across both tracks synchronously, lighting up live state pills (`RUNNING` → `WAITING_ON_BG` → `TURN_RESUME`).

### C. Real Quantitative SVG / Canvas Data Plots
- Plot real numbers honestly—no fake decorative curves:
  - **Log-scale narrowing funnel / ribbon chart** showing uncertainty collapsing across stages.
  - **Pareto efficiency scatter plot** (e.g., model complexity `log10(params)` vs. loss/error) highlighting dominant designs.
  - **Calibration target bands** (expected target line vs. observed interval coverage dots).
- Attach **direct visual callout bubbles** pointing straight at the key feature (*"Why this drop matters"*, *"Lower is better"*).
- Tuck complete raw benchmark tables inside a clean collapsible `<details>` panel beneath the plots.

### D. Explorable Formula / Parameter Playground (Explorable Explanations)
- Pair live range sliders and named presets with a **dynamically re-drawn SVG/Canvas graph or radial gauge** (e.g., V-shaped Winkler penalty cliff curve reacting to `L / U / Y`, or a dual-clock deadline probability ring).
- Users should *see and feel* edge cases and failure modes directly on the curve instead of reading paragraphs about them.

### E. Lens / Tab Workspace Switcher
- Keep the **Hero + KPI Strip** and **2–4 Stage Technical Rewind Rail** visible at the top so memory stays anchored.
- Switch deep content across **2–3 focused Lenses** (e.g., `架構與狀態機` | `數據曲線與解讀` | `互動實驗室`) with smooth `spotIn` transitions so high engineering depth stays uncluttered and effortless to explore.

---

## 3. Color System (Light & Dark Safe, Distinct Subsystem Coding)

Assign each architectural layer or beat a stable, harmonious accent hue so users track subsystems instantaneously:

- **Signals / Rewind 01 / Baseline Warnings**: Coral / Amber (`#f97316`, `#f59e0b`, `#f43f5e`)
- **Core Pipeline / Rewind 02 / Primary Charts**: Sky / Indigo (`#0ea5e9`, `#6366f1`)
- **State Logic / Rewind 03 / Theoretical Labs**: Violet / Rose (`#8b5cf6`, `#ec4899`)
- **Calibration / Current Anchor / Verified Wins**: Emerald / Teal (`#10b981`, `#14b8a6`)

### Host Token Adaptation
- **Antigravity (`generative_ui` side-pane artifact)**:
  - Keep host semantic tokens (`--background`, `--card`, `--foreground`, `--muted-foreground`, `--border`, `--card-border`, `--primary`, `--success`, `--warning`, `--error`, `--chart-1..6`).
  - Do **not** override `:root` colors or use `h-screen` / `min-h-screen` / `100vh` on top-level containers of inline embeds.
  - Build crisp tinted surfaces with `color-mix(in srgb, <accent> 12%, var(--card))` so colors stay vivid and readable in both light and dark modes.
  - Allowlisted external script ONLY: `https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js`. Keep all JS/CSS inline.
- **Standalone Cross-Agent HTML**:
  - Zero external CDN scripts or stylesheets. Use inline CSS Grid/Flexbox + `@media (prefers-color-scheme: dark)` custom properties.

---

## 4. Meaningful Animation Snippets (Motion-Safe)

```css
@keyframes dashFlow { to { stroke-dashoffset: -28; } }
@keyframes beaconPulse {
  0%, 100% { transform: scale(1); opacity: 0.78; }
  50% { transform: scale(1.45); opacity: 0.1; }
}
@keyframes spotIn {
  from { opacity: 0; transform: translateY(8px) scale(0.99); }
  to { opacity: 1; transform: translateY(0) scale(1); }
}
.flow-edge { stroke-dasharray: 8 6; animation: dashFlow 1.2s linear infinite; }
.flow-feedback { stroke-dasharray: 6 6; animation: dashFlow 1.8s linear infinite reverse; }
.beacon-ring { transform-box: fill-box; transform-origin: center; animation: beaconPulse 2.2s ease-in-out infinite; }
.lens-enter { animation: spotIn 220ms cubic-bezier(0.22, 1, 0.36, 1); }

@media (prefers-reduced-motion: reduce) {
  .flow-edge, .flow-feedback, .beacon-ring, .lens-enter { animation: none !important; }
}
```

---

## 5. Anti-Pattern Matrix

| Trap (Reject) | Target (`pickup` v2.0 Standard) |
| :--- | :--- |
| Gray Tailwind cards stuffed with `text-xs` paragraphs & 4-item bullet lists | Layered animated SVGs, plotted charts, Lens tabs, and click-to-inspect drawers |
| Oversimplified 3-box toy diagram for a multi-layer CS capstone | Swimlane pipeline (`>= 18` primitives), typed edge payloads, feedback loops & real data curves |
| Static unlabeled boxes and arrows | Flowing animated dashed connectors with semantic verbs, formulas, and interactive replay |
| Raw tables dumped open above the fold | Plot first with callout cues; tuck full raw tables inside collapsible `<details>` |
| Missing reduced-motion or microscopic `< 12px` labels | `>= 12px` everywhere (including SVG `<text>`), `overflow-x-auto` mobile safe, `prefers-reduced-motion` |
