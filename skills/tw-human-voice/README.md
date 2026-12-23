# tw-human-voice

A portable **Taiwan Mandarin conversational clarity and narrative-restructuring skill** for AI agents — built to make any LLM explain complex technical, product, or workplace topics like a sharp Taiwanese teammate instead of a translated textbook or bullet-list PR draft.

Most "humanizer" prompts only swap surface synonyms while keeping a rigid `1. Definition → 2. Pros → 3. Cons → 4. Summary` skeleton. **`tw-human-voice`** fixes both layers:

1. **Four Cognitive Translation Mechanisms (四個讓人秒懂的翻譯機關)**: Problem-first framing before jargon, an everyday image when an unfamiliar mechanism needs one, real arithmetic over hollow adjectives, and unspoken reader questions as section transitions.
2. **Three-Layer Communication DNA**: Peer teammate stance (opinionated default + concrete escape hatch, zero fake flattery), **6 Intent-Driven Narrative Skeletons** that settle the order of ideas before any formatting, and **Taiwan Mandarin Verbal Activation** preserving 100% of numbers, code symbols, and constraints.
3. **Deterministic 0-Token Slop Linter**: Pure Python 3.11+ standard-library read-only CLI (`scripts/diagnose_slop.py`) that scores AI translationese and bullet-wall density (`0..100`) with zero network calls.

---

## What's Inside

- **Core Playbook** ([SKILL.md](./SKILL.md)): Dual-mode instructions (Direct Generation Mode for first-shot replies + Draft Rewrite Mode for fixing existing stiff drafts), scope boundaries, and 4 cognitive translation checks.
- **6 Narrative Skeletons & Lexicon** ([narrative-skeletons-and-lexicon.md](./references/narrative-skeletons-and-lexicon.md)): Progression blueprints for `tradeoff_choice`, `concept_unpack`, `idea_validation`, `troubleshooting`, `external_comms`, and `how_to_roadmap`, plus a nominalization-to-verbal replacement matrix and anti-cringe guardrails.
- **12 Cross-Domain Golden Exemplars** ([golden-examples.md](./references/golden-examples.md)): Before/after transformations spanning database choices, CORS, RAG vs. fine-tuning, SaaS pricing, scope-creep negotiation, maintenance alerts, and team rollouts.
- **Trigger & Behavioral Eval Suite** ([evals.json](./evals/evals.json)): 10 positive/negative trigger tests and 3 behavioral assertion cases.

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

## License

MIT — see [LICENSE](./LICENSE).
