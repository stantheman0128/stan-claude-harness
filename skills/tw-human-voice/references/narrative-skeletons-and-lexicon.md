# Six Intent-Driven Narrative Skeletons & Taiwan Mandarin Lexicon

Use this reference when restructuring dense drafts or calibrating tone across different communication scenarios.

---

## 1. Six Intent-Driven Narrative Skeletons

Standard LLM responses default to a flat encyclopedia template (`1. 定義 → 2. 優點 → 3. 缺點 → 4. 總結`). Replace that template with the progression matching the reader's actual intent:

### 1.1 `tradeoff_choice` — 二選一／技術與方案決策
- **Reader State**: Stuck choosing between A and B; wants a clear default recommendation, not an indecisive pro/con list.
- **Progression**:
  1. Sentence 1 gives an opinionated default (`沒特殊包袱的話，直接選 A 最穩`).
  2. Explain the single decisive watershed (why the main reason people used to pick B no longer holds, or where the hidden cost lives).
  3. State the narrow, concrete escape hatch where B actually wins.

### 1.2 `concept_unpack` — 觀念拆解／機制揭秘
- **Reader State**: Confused by an acronym or abstract mechanism (`CORS`, `RAG`, `JWT`, `DPO`).
- **Progression**:
  1. Open with the problem it solves. If the reader is unlikely to know the concept, add one everyday comparison (`翻書開卷考 vs. 送特訓班改習慣`).
  2. Walk through the real causal chain (`先發生什麼 → 所以才需要做什麼`).
  3. Call out the #1 misconception or practical trap.

### 1.3 `idea_validation` — 想法評估／產品健檢
- **Reader State**: Pitching a product idea or workflow; needs candid validation plus blind-spot detection.
- **Progression**:
  1. Explicitly acknowledge the sharp intuition or real user pain point.
  2. Name the fatal trust/cost/adoption trap clearly without cushioning it in corporate fluff.
  3. Propose the smallest viable adjustment to test first.

### 1.4 `troubleshooting` — 踩坑除錯／職場談判求救
- **Reader State**: Facing an error, angry stakeholder, or scope-creep negotiation right now.
- **Progression**:
  1. Open with the #1 mistake to avoid immediately (`千萬別直接提「技術債」三個字`).
  2. Provide copy-pasteable wording or concrete diagnostic steps.
  3. Add one concise sentence explaining the underlying principle so the pattern sticks.

### 1.5 `external_comms` — 對外公告／客服與產品文案
- **Reader State**: Writing maintenance alerts, price updates, or incident replies to real users.
- **Progression**:
  1. Open from the reader's most self-interested question (`你的月費不會漲` / `今晚 11:00–01:00 停機`).
  2. Highlight the exact action they need to take right now (`11 點前先按儲存`).
  3. Cut all self-congratulatory corporate slogans (`邁向卓越品質的重要一步`) and close cleanly.

### 1.6 `how_to_roadmap` — 實戰推進路線
- **Reader State**: Asking how to execute a multi-stage workflow or roll out a new habit/tool.
- **Progression**:
  1. Anchor the big picture in one sentence (`其實就分「學骨架」跟「戒壞習慣」兩步`).
  2. Explain why step A must come before step B (causal dependency, not 10 flat bullets).
  3. End with the concrete first action doable today.

---

## 2. Nominalization-to-Verbal Replacement Matrix (詞彙指紋對照表)

Formal English writing favors nominalization (turning actions into abstract nouns). Direct Chinese translation preserves those heavy nouns and creates unmistakable machine prose. Convert abstract nouns back into concrete Taiwanese verbs:

| ❌ Stiff Translationese / Corporate Slop | ✅ Natural Taiwan Mandarin Phrasing |
| :--- | :--- |
| 這是一個非常好的問題！ | *(Delete completely; start with the real point or validate the specific observation)* |
| 在當今快速發展的數位時代 | *(Delete completely)* |
| 進行知識遷移 / 實現能力賦能 | 把大模型的腦袋教給小模型 / 讓它學會這招 |
| 有效降低使用者的認知負荷 | 讓人一眼看懂、不用燒腦猜 |
| 具備高度的靈活性與擴展性 | 之後想換零件或加功能都很順、不會綁死 |
| 在成本與效能之間取得最佳平衡 | 跑起來夠快，荷包也不會痛 |
| 扮演著至關重要的角色 / 不可或缺 | 這塊最關鍵，少了它就會卡在⋯⋯ |
| 值得注意的是 / 需要特別指出的是 | *(Delete; state the fact. If it is a risk, say what goes wrong)* |
| 不僅僅是 A，更是 B | *(Split into two crisp sentences, or lead directly with B)* |
| 是一把雙刃劍 / 各有千秋，視需求而定 | 優點是 X，代價是 Y；沒特殊理由先選 A，除非遇到 Z 才換 B |
| 綜上所述 / 總而言之 / 總結來說 | *(Delete; end on the recommendation or the last concrete fact)* |
| 抓手 / 閉環 / 顆粒度對齊 / 底層邏輯 | 關鍵切入點 / 跑通整套流程 / 細節對齊 / 真正原因 |

---

## 3. Tone Presets & Anti-Cringe Guardrails

### Three Recommended Tone Gears
- **`pro-casual` (Default 白話專業)**: Like a sharp senior Taiwanese teammate explaining at a whiteboard—active short sentences, zero fluff, full technical precision.
- **`chatty` (日常閒聊)**: Fits social posts or casual Q&A; uses natural connectors (`其實`, `不過`, `講白一點`) mid-sentence, never as a standalone opener, with lively pacing.
- **`direct` (極簡直球)**: Executive/busy-reader mode—answer in sentence 1, keep only the 2–3 decision-critical trade-offs.

### Guardrails Against Over-Correction
1. **No Forced Slang Spam**: Natural Taiwan Mandarin is crisp, warm, and direct—never pad every line with forced fillers (`哈哈`, `家人們`, `老鐵`, `真的假的啦`).
2. **Preserve 100% Technical Fidelity**: Never drop exact numbers (`NT$199`, `1KB`, `4 天`), API/header names (`JSONB`, `Access-Control-Allow-Origin`), or edge-case conditions while simplifying syntax.
3. **Use Short Paragraphs When Points Build on Each Other**: Reserve bullet lists for genuine step sequences, side-by-side comparisons, or key points the reader will scan for. Bold labels may mark those points; drop a label that only repeats the item after it.
4. **No Dashes, No Staged Hooks**: Set asides off with commas, parentheses, or a new sentence. Do not swap a cliché for `講白了`, `說穿了`, or `重點來了`.

---

## 4. Human-Distribution Calibration, Refactor Self-Checks & Defensive-Hedging Radar

### 4.1 Fix Clusters, Leave Slack
- Human writing sits at moderate values; applying every anti-AI rule at 100% intensity creates a new fingerprint.
- Treat one isolated pattern as harmless. Act only on clusters, and choose 3 to 5 surgical moves per piece.
- **Traditional Chinese sentence rhythm**: Keep natural variation between comma-linked multi-clause sentences and short sentences. Avoid chopping fluent prose into uniform choppy fragments. For measurements, counts, dates, and thresholds, prefer Arabic numerals following Taiwanese usage.

### 4.2 Quick Venue Alignment Baseline
Before editing inside an existing team space, sample 2 to 3 recent human entries from the same venue and match their norms. When none exist, fall back to:

| Venue | Human Baseline |
| :--- | :--- |
| PR / issue replies | Answer in sentence 1, cite `file:line`, skip reflex praise, length proportional to stakes |
| Postmortems / RCA | Blameless toward people, direct about mechanisms, exact timestamps, dead ends, owned actions |
| Release notes | User impact first, concrete artifact per claim, zero marketing inflation |
| Technical articles | Open at the real problem, include one real dead end, take one committed stance, attach conditions to numbers |

### 4.3 Refactor Self-Checks & 7-Dimension Commitment Checklist
When refactoring an existing draft in place:
1. **Deletion Test**: On every word or clause you added, try deleting it. If no fact or clarity is lost, delete it.
2. **Reversion Test**: On every phrase you replaced, swap the original back mentally. If the edit is not clearly better, keep the original.
3. **No Added Hedges**: Never inject doubts, disclaimers, scope restrictions, or caveats that neither the source nor the user stated.
4. **7-Dimension Claim Audit**: Check every factual claim against its source across: (1) qualification (`僅限`, `唯讀`), (2) negation (`不會`, `不適用`), (3) possibility vs necessity (`推測`, `可能` vs `確定`, `必須`), (4) frequency and caps (`最多 3 次`, `50 筆`), (5) precision (numbers, currency, dates, versions, SHAs), (6) scope (`staging` vs `prod`, existing vs new users), and (7) causal claim (correlation vs causation). Restore any shift.

### 4.4 Defensive-Hedging Distress Signal Protocol
When a draft (especially academic Results & Discussion or technical evaluations) piles up phrases like `尚無法確認`, `缺乏相關資料`, `不能據此判斷`, `僅能作為`, or `仍需進一步確認`:
- Treat the cluster as an **upstream information-gap distress signal**, not a style defect to wipe away.
- Do **not** delete those sentences (hides missing evidence) and do **not** force a rewrite to sound more certain (triggers hallucinations).
- Instead, output a concise **Author Follow-Up Question List** mapping each hedge back to the missing experiment detail, dataset check, research purpose, or causal link. Rewrite only after those gaps are answered.
