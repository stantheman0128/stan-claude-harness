# tw-human-voice

A portable **Taiwan Mandarin conversational clarity and narrative-restructuring skill** for AI agents — built to make any LLM explain complex technical, product, or workplace topics like a sharp Taiwanese teammate instead of a translated textbook or bullet-list PR draft.

Most "humanizer" prompts only swap surface synonyms while keeping a rigid `1. Definition → 2. Pros → 3. Cons → 4. Summary` skeleton. **`tw-human-voice`** fixes both layers:

1. **Four Cognitive Translation Mechanisms (四個讓人秒懂的翻譯機關)**: Problem-first framing before jargon, an everyday image when an unfamiliar mechanism needs one, real arithmetic over hollow adjectives, and unspoken reader questions as section transitions.
2. **Three-Layer Communication DNA**: Peer teammate stance (opinionated default + concrete escape hatch, zero fake flattery), **6 Intent-Driven Narrative Skeletons** that settle the order of ideas before any formatting, and **Taiwan Mandarin Verbal Activation** preserving 100% of numbers, code symbols, and constraints.
3. **Deterministic 0-Token Slop, Rhythm & Defensive-Hedging Linter**: Pure Python 3.11+ standard-library read-only CLI (`scripts/diagnose_slop.py`) that scores AI translationese and bullet-wall density (`0..100`), flags flat choppy sentence rhythm, and detects defensive-hedging distress signals with zero network calls.
4. **Human-Distribution Calibration, Venue Alignment & 7-Dimension Commitment Preservation** (`v1.2.0`): Three explicit modes (`Direct Generation`, `Review / Diagnose-Only`, `Refactor & Rewrite`), cluster-based editing (3 to 5 surgical moves, leave slack), Deletion/Reversion self-checks, venue baseline matching, and a strict no-added-hedges commitment audit.

---

## What's Inside

- **Core Playbook** ([SKILL.md](./SKILL.md)): Three operating modes (Direct Generation, Review / Diagnose-Only with Defensive-Hedging Distress Radar, and Refactor & Rewrite with Deletion/Reversion checks), scope boundaries, 4 cognitive translation checks, human-distribution calibration, and 7-dimension commitment preservation.
- **6 Narrative Skeletons, Calibration & Lexicon** ([narrative-skeletons-and-lexicon.md](./references/narrative-skeletons-and-lexicon.md)): Progression blueprints for `tradeoff_choice`, `concept_unpack`, `idea_validation`, `troubleshooting`, `external_comms`, and `how_to_roadmap`, nominalization-to-verbal replacement matrix, venue alignment table, refactor self-checks, and Defensive-Hedging Distress Signal protocol.
- **12 Cross-Domain Golden Exemplars** ([golden-examples.md](./references/golden-examples.md)): Before/after transformations spanning database choices, CORS, RAG vs. fine-tuning, SaaS pricing, scope-creep negotiation, maintenance alerts, and team rollouts.
- **Trigger & Behavioral Eval Suite** ([evals.json](./evals/evals.json)): 11 positive/negative trigger tests and 4 behavioral assertion cases.

---

## Installation

### One-Line Cross-Agent Install (`vercel-labs/skills` / `agentskills.io`)

```bash
npx skills@1.10.1 add stantheman0128/tw-human-voice
```

### Manual Installation by Agent Harness

Clone this repository directly into your agent harness's configured global or workspace skills directory:

```bash
git clone https://github.com/stantheman0128/tw-human-voice.git <agent-skills-dir>/tw-human-voice
```

Compatible with **Claude Code**, **Codex**, **Cursor**, **Gemini CLI**, and **Antigravity** (place the cloned folder in the skill discovery root documented by your harness).

---

## Bundled 0-Token CLI Scripts

Pure Python 3.11+ standard-library read-only inspectors (zero third-party packages, zero network calls, zero file writes):

```bash
# Check AI-slop score (0..100) and translationese hits on inline text or a markdown file
python -B scripts/diagnose_slop.py --text "這是一個非常好的問題！值得注意的是，這扮演著至關重要的角色。總而言之，是一把雙刃劍。"
python -B scripts/diagnose_slop.py --file path/to/draft.md --max-score 15

# Validate this skill bundle (frontmatter, relative links, evals.json, Zero-PII)
python -B scripts/validate_skill.py .
```

---

## Repository Structure

```text
tw-human-voice/
├── SKILL.md                                        # Core dual-mode playbook & 4 translation checks
├── references/
│   ├── narrative-skeletons-and-lexicon.md          # 6 intent skeletons, verbal lexicon & guardrails
│   └── golden-examples.md                          # 12 cross-domain before/after Taiwan Mandarin exemplars
├── scripts/
│   ├── diagnose_slop.py                            # 0-token read-only AI-slop & bullet-density linter
│   └── validate_skill.py                           # Frontmatter, link, evals & Zero-PII validator
├── evals/
│   └── evals.json                                  # Trigger precision & behavioral assertion suite
├── .github/workflows/ci.yml                        # Least-privilege CI validation gate
├── README.md
└── LICENSE                                         # MIT
```

## Credits & Acknowledgements

- `v1.2.0` incorporates concepts adapted from [Nanako0129/sepia](https://github.com/Nanako0129/sepia) (MIT License): calibrating edits to the human distribution (fix clusters, leave slack), minimal-edit Deletion/Reversion self-checks, venue-first register alignment, 7-dimension claim commitment verification with no added hedging, and Traditional Chinese sentence-length dispersion findings.

## License

MIT (see [LICENSE](./LICENSE)).
