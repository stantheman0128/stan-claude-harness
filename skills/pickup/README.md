# pickup

A portable **dual-tier human-memory context recovery & visual session-recap skill** for AI coding agents — built to reconnect your brain in 30 seconds after a pause or multi-session switch without gray-card text walls **and** without dumbing down complex computer-science projects.

## Dual Complexity Tiers (`lite` vs. `deep`)

- **`lite` (Colorful Bento Canvas)**: For quick chats and simple tasks — 1-screen visual flow, clickable 2–4 turn rewind timeline, and 2–3 next-move cards.
- **`deep` (Deep CS Visual Studio)**: Auto-selected for CS capstones, multi-layer pipelines, state machines, algorithms/formulas, and benchmark datasets — Lens/Tab workspace switcher with layered swimlane SVG blueprints (`>= 18` primitives + feedback loops + clickable module inspector), animated state-machine/waveform replay, real quantitative plots (log-scale funnels, Pareto scatter, calibration strips), and explorable parameter playgrounds.

## Four Memory-Jogging Beats

1. **Big Picture**: What this project/session is doing and why (+ KPI spark strip in `deep` mode).
2. **2–4 Turn Rewind**: Chronological rewind of recent exchanges/milestones as clickable colorful timeline nodes (details hidden inside a Spotlight Drawer).
3. **How It Works & How to Read Results**: Animated layered architecture + visual charts/labs with direct "how to read this" callout cues.
4. **Current Anchor & Next Moves**: Pulsing "You Are Here" anchor grounded in real workspace state + 2–3 vibrant next-action cards.

By default, `pickup` stays read-only and skips bureaucratic PM health badges, 4-bucket checklists, and standalone dead-end dumps.

---

## Modes

- **`/pickup` (`html`, default)**: Auto-selects `lite` or `deep` interactive Colorful HTML canvas.
- **`/pickup image`**: Native image generation in **Lite Sketchnote** style (simple chats) or **Deep Technical Blueprint** ByteByteGo layered-cutaway style (CS/engineering sessions), paired with a concise legend decoding `①②③④` pins and exact links/numbers.
- **`/pickup brief`**: Ultra-short 4-beat conversational text recap.
- **`/pickup hybrid`**: Native blueprint/hero illustration combined with the interactive HTML studio.

---

## Installation

### One-Line Cross-Agent Install (`agentskills.io` / `skills` CLI)

```bash
npx skills@1.10.1 add stantheman0128/pickup
```

### Manual Installation

Clone this repository directly into your agent harness's configured global or workspace skills directory:

```bash
git clone https://github.com/stantheman0128/pickup.git <agent-skills-dir>/pickup
```

Compatible with **Antigravity**, **Claude Code**, **Codex**, **Cursor**, and **Gemini CLI**.

---

## Bundled 0-Token Scripts

Pure Python 3.11+ standard-library read-only inspectors (zero network access, zero subprocess calls, zero file writes):

```bash
# Audit any /pickup HTML canvas (catches BOTH text walls AND shallow toy diagrams in deep mode)
python -B scripts/audit_pickup_html.py path/to/pickup_recap.html --depth deep --min-score 80
python -B scripts/audit_pickup_html.py path/to/pickup_lite.html --depth lite --min-score 75

# Validate this skill bundle (frontmatter, relative links, evals.json, Zero-PII)
python -B scripts/validate_skill.py .
```

---

## Repository Structure

```text
pickup/
├── SKILL.md                           # Dual-tier routing & visual-first playbook (v2.0.0)
├── references/
│   ├── visual-canvas-spec.md          # Bento + Deep CS Visual Studio grammar & motion spec
│   └── native-image-guide.md          # Lite Sketchnote & ByteByteGo Blueprint image prompts
├── scripts/
│   ├── audit_pickup_html.py           # 0-token read-only auditor (--depth auto|lite|deep)
│   └── validate_skill.py              # Frontmatter, link, evals & Zero-PII validator
├── evals/
│   └── evals.json                     # 13 trigger evals + 4 behavioral assertions
├── .github/workflows/ci.yml           # Least-privilege CI validation gate
├── README.md
└── LICENSE                            # MIT
```

## License

MIT — see [LICENSE](./LICENSE).
