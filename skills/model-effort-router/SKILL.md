---
name: model-effort-router
description: Use when 需要決定一個任務該用哪個 Claude 模型與哪個 effort 檔位，或被問「用哪個模型」「opus 還是 sonnet 還是 fable」「haiku 能不能用」「opus 5.6 還是 fable 5.2」「opus 5.6 還是 opus 5.5」「mythos 5.2 什麼時候用」「sonnet 5.6 還是 opus 5.6」「effort 設多少」「什麼時候升 effort」「跑不好要不要換大模型」「subagent 用什麼檔」「fan-out 帶什麼 effort」「ultracode 是什麼」「fast mode 要不要開」「這樣跑會不會太貴」時。也用於審視既有的模型/effort 選擇是否踩雷（安全稽核用錯模型、對話中途換檔、max 濫用、Sonnet 5.6 開到 xhigh 或 max、coding fan-out 沒帶 effort、頂層 effortLevel 對 Opus 5.6 無效、把 Fable 5.2 當 coding 更強的一格）。純分類與建議，不執行任務本身。
---

# Model / Effort Router

## Overview

任務分類器：輸入任務描述，輸出「模型 + effort + 一行理由 + 雷點 + 下一格」。本檔只放做決定要用的規則；數據、引句、頁碼與 API 細節放在 `references/`，被質疑、要引數字或寫 API 整合時才讀。資料截至 2026-12-24（Claude Code v2.1.355）。寫「pN」的是 Opus 5.6 / Sonnet 5.6 System Card 的 PDF 頁碼。

**Stan 的取捨（2026-10-13 定案）：品質優先。** 升一檔只要實際多拿到分數，寧可多花 token。判斷標準是「升一檔多拿到什麼」，不是「每分成本」。原則沒變；Opus 5.6 的 coding 分數幾乎不隨檔位變，所以單純寫 code 的起點降到 medium，其他工作仍從 high 起。

價格（美元，每百萬 token input/output）：Haiku 5.5 0.10/0.50（prompt 超過 100K 變 0.50/2.50）、Sonnet 5.6 2/10、Opus 5.6 4/20（跟 5.5 同價，cache read 0.10 與 0.20）、Fable 5.2 與 Mythos 5.2 8/40（cache read 0.20、batch 4/20、`/fast` 16/80）。

| 檔案 | 內容 | 什麼時候讀 |
|---|---|---|
| `references/effort-evidence.md` | 5.6 各檔分數與成本、升檔增益；後半是上一代（5.5、Fable 5.2、Haiku 5.5）的表、fallback 比率、觀察項 | 要不要升檔，或被問為什麼是這一檔 |
| `references/model-picks.md` | Opus 5.6、Sonnet 5.6、Fable 5.2、Mythos 5.2、Haiku 5.5 各自什麼時候選，加上一代 Sonnet 5.5 的資料 | 在模型之間猶豫，或要引數字 |
| `references/models-and-cc.md` | 規格、legacy、換模型丟不丟推理、CC 現況（alias、預設、effort、fast、Stan 現況）、advisor、prompt 技巧 | 寫 API 整合、設定 CC、寫 prompt |
| `references/opus56-sonnet56-system-card.md` | Opus 5.6 / Sonnet 5.6 System Card 的行為發現、風險與對策 | 派工給 5.6、當評審、讀不受信任內容、無人值守之前 |
| `references/fable52-system-card.md` | Fable 5.2 / Mythos 5.2 System Card 摘要、行為風險、對策、官方段落原文 | 派工給 Fable 5.2 或 Mythos 5.2 之前 |
| `references/opus55-system-card.md` | Opus 5.5 System Card 摘要、5.5 世代跨模型安全發現 | 用到 Opus 5.5、Haiku 5.5，或要跟上一代比 |
| `references/sources.md` | 資料來源、資料時效、未驗證項 | 引用數字前確認沒過期 |

## 分類流程

1. 對照下方決策表選出模型與 effort 起點。
2. 逐條檢查硬規則，命中就修正。
3. 按輸出格式回答，不展開長篇。
4. 跑起來不夠時照「升階路徑」，一次升一格。
5. 要數字、引句或被質疑時，才讀對應的 `references/` 檔。

## 決策表

預設答案有兩個：**主 session 與混合型專案用 Opus 5.6 @ high；單純寫 code 用 Opus 5.6 @ medium。** 規格寫死的小活給 Sonnet 5.6 @ high；Haiku 5.5 只接輸出可以逐條檢查的量產活；Fable 5.2 只在 Opus 卡關後拿來換一個模型的看法。

| 任務類型 | 模型 @ effort | 依據 |
|---|---|---|
| 主 session：規劃、架構、研究、混合型專案 | Opus 5.6 @ high | medium → high：AA 59 → 61、WANDR 研究 70.4 → 72.5、AutomationBench 55 → 59、BenchCAD 約 75 → 80 |
| 單純寫 code 的 session、一般實作（executor） | Opus 5.6 @ medium | medium → high：FrontierCode 2.0 56 → 55.7、CursorBench 4.1 58.6 → 61.0，每題貴 32% 到 41% |
| 修既有 bug、邊界多、executor 漏過邊界（executor-high） | Opus 5.6 @ high | 再升 xhigh：FrontierCode +1.9、CursorBench -0.1，貴 42% 到 64%，所以起點停在 high |
| 安全（auth、秘鑰、驗證、加密、漏洞） | Opus 5.6 @ xhigh（security-executor）；**不用 Fable 起手** | CVE Rediscovery 約 85（medium）、86（high）、88.5（xhigh）、91.2（max）（p267）；Mythos 5.2 的分工見硬規則 1 |
| 完工複驗、審查 fan-out（verifier） | Opus 5.6 @ high | 派唯讀的 `verifier` 角色，不另外帶 model、effort；派工單不要透露預期答案（硬規則 17） |
| 查找盤點（scout）、規格寫死的機械活（mech-executor）、規格寫死的小活 | Sonnet 5.6 @ high；量大可 medium | medium → high：FrontierCode 46.6 → 49.5、CursorBench 51.1 → 53.7；發布文有團隊說修 bug 時 medium 跟 high 做完的量差不多、輸出少約 45% |
| 大量平行 fan-out：coding | `model: "opus"` + `effort: "medium"` | 同 executor；不明寫 medium 會跑成 high（硬規則 15） |
| 大量平行 fan-out：工具自動化（一連串 API、SaaS 工具呼叫） | `model: "opus"` + `effort: "high"`；很在意成本才 `model: "sonnet"` + `effort: "high"` | AutomationBench 1.5（low 到 max）：Opus 53/55/59/56/63，每題 0.88 到 1.95 美元；Sonnet 43/42/46/46/50，0.34 到 0.8 美元 |
| 大量平行 fan-out：抽取、分類、摘要 | `model: "haiku"` + `effort: "high"`，派工單寫明只准碰哪些路徑 | Haiku 5.5 medium → high：CursorBench 4.1 +3.3、AA v5.0.1 +5.3；寫明邊界後越界率 30% → 1.8% |
| 深度研究 | Opus 5.6 @ high；要最好用 xhigh | WANDR（分數@每題美元，low 到 max）：Opus 70.0@7、70.4@7.6、72.5@11、74.3@17、76.0@33；Sonnet 54.5@2.4、59.6@4、66.1@11、68.6@18、69.3@27 |
| 電腦操作 | Sonnet 5.6 @ high；會刪改資料的用 Opus 5.6 @ high | OSWorld 最高檔 Opus 89.9、Sonnet 89.1（p243-244）；高風險 session 重播的破壞性操作 Sonnet 31.8%、Opus 15.7%（p140） |
| CAD、3D、極難推理 | Opus 5.6 @ max，由 Stan 決定開 | low 到 max：BenchCAD 73/75/80/84.5/91.4、HLE-Diamond 85.1/84.7/85.0/86.7/90.2 |
| 專業文件、正式報告 | Opus 5.6 @ high，prompt 寫「不要省略任何要點」；重要的拿 Opus 5.5 比一次 | 5.6 在這裡退步（max 檔，p250）：GDPval-AA Opus 5.6 1766、Sonnet 5.6 1801、Opus 5.5 1866；AA-Briefcase 1758、1733、1789，Sonnet 5.5 1804 |
| 網頁、簡報視覺 | Opus 5.6 @ high，user 訊息加 `Make visuals look better.` | 官方 prompting 頁：多數作品變好，輸出多 15% 到 40% |
| 30 分鐘以上無人值守 | 檔位照工作類型看上面各列 | 沒有單獨的檔位數據；接法見硬規則 8 |
| Opus 5.6 @ xhigh 試 2 次仍同一失敗，想換一個模型的看法 | Fable 5.2 @ high，不用先問 Stan（2026-11-23）；主 session 換不了模型就派 `model: "fable"` 的 subagent | 不是更強的一格：FrontierCode 2.0 Fable 最高 50.2（xhigh，14.19 美元），Opus 5.6 low 就 56（1.28 美元）；派工照硬規則 16 |
| 互動式 live debug 要快 | Opus 5.5 + `/fast` | 同模型輸出快 2.5x、每百萬 token 8/40 美元、只走 usage credits，都是 5.5 的資料；Opus 5.6 在 Claude Code 能不能開 fast 未驗證 |
| 大規模平行（稽核全 repo、遷移、多視角驗證） | ultracode 或明講「用 workflow」 | 這是編排方式不是檔位；引擎上限 16 併發 / 1000 agent |

### 各模型的界線

細節、benchmark 與頁碼在 `references/model-picks.md`。

- **Opus 5.6**（`claude-opus-5-6`）：預設模型。單純 coding 開 medium，其他開 high，資安開 xhigh。會過度謹慎：延後、縮小或拒絕安全的工作，而且不一定說（p102），派工照硬規則 17。研究時會讀太多，寫作比較精簡、偶爾漏細節。
- **Sonnet 5.6**（`claude-sonnet-5-6`）：規格清楚、有驗收方法的活與電腦操作。開 high，量大可 medium；low 會少做檢查。**不開 xhigh、max**：Opus low 分數更高也更便宜（FrontierCode 56、1.28 美元，對 Sonnet xhigh 52.1、1.61 美元），high 不夠就換 Opus。會刪改資料的工作不給它。
- **Haiku 5.5**：大量抽取、分類、摘要，輸出可以逐條檢查。effort 用 high；不開 low（長 prompt 會跳過搜尋、提早停）、不開 xhigh/max（xhigh 多輪對話會空回覆；反向數據列觀察項）。prompt 維持 100K 以內。不給要判斷的實作、安全、複驗、scout：輸入幻覺、重要遺漏、謊報完成三項都輸 Opus 5.5 與 Sonnet 5.5。
- **Fable 5.2**（`claude-fable-5-2`）：coding 不再是更強的一格，CursorBench 4.1 max 61.3（約 49 美元）對 Opus 5.6 high 61.0（3.3 美元）。Stan 2026-11-23 給的「卡關後可以自己派、不用先問」授權保留，只用在 Opus 5.6 @ xhigh 試 2 次仍卡、想換一個模型的看法時。effort 用 high，長程 agentic coding 用 xhigh，max 與 low 不開。大型 agent 團隊兩邊說法不同：card p235-236 各規模都是 Opus 5.6 領先，官方 blog 仍推薦 Fable。
- **Mythos 5.2**（`claude-mythos-5-2`）：跟 Fable 5.2 同一個模型、同價，放寬資安與生科 safeguards（分類器減量但仍在），只開給通過 Anthropic 資安或生科驗證計畫的組織（資安的叫 CVP）。Stan 帳號能用（2026-11-23 實測），額度桶未知。資安分工見硬規則 1；其他用法與防護同 Fable 5.2。
- **要不要從 Opus 降 Sonnet**：自己量，`/claude-api build-eval` 建評測、`/claude-api hillclimb` 調 prompt（CC v2.1.259 起）。

## 升階路徑（起點不夠時）

決策表給的是起點，從自己那一列的檔位進來，不夠才往下一格走，一次一格。整條路徑與「max 由 Stan 決定」是 Stan 同意的規則（2026-12-24），不是官方數字。

```
Haiku 5.5 @ high（只限抽取、分類、摘要）
  ↓ 要判斷或要改檔
Sonnet 5.6 @ high（規格寫死的小活從這裡起）
  ↓ 不過就換 Opus，不升 Sonnet xhigh
Opus 5.6 @ medium（單純寫 code 從這裡起）
  ↓
Opus 5.6 @ high（主 session、修既有 bug、研究、文件從這裡起）
  ↓
Opus 5.6 @ xhigh（資安從這裡起）
  ↓ 試 2 次仍同一失敗：
  ├ 想換一個模型的看法 → 自己派 Fable 5.2 @ high（長程 agentic coding 用 xhigh），照硬規則 16
  └ 要更高檔 → 停下回報 Stan，由他決定開不開 Opus 5.6 @ max（只開當次 session）
Mythos 5.2 不排進路由，只在 Stan 指定時用（硬規則 1）。
```

max 不當任何角色或設定的預設（硬規則 3）。

**升 effort（同模型上一格）的訊號**：effort 主要多買驗證與邊界覆蓋（Thariq 在 5.5 世代的實測），看到這類失敗就升。
- 邊界情況掛掉、修 A 壞 B、測試只測正常路徑。
- 修 bug 前沒先重現、沒拿獨立方法對照驗證。
- 回報完成但 transcript 沒有測試或 build 輸出。Sonnet、Haiku 先套硬規則 13 的段落，還是跳過才升。
- 高檔派工單把範圍寫死：Opus 5.5 檔位越高越容易改到範圍外（5.5 card p176），跟 Fable 5.2 說「你擁有這個 codebase」也會大改；5.6 未驗證。

**升模型的訊號**：
- 同模型已到頂仍失敗：Haiku 到 high、Sonnet 到 high、Opus 到 xhigh。
- 任務性質變了：本來範圍明確，做下去變成要持續判斷、跨很多檔、spec 邊做邊補。Sonnet 換 Opus。

**不要升的情況**（升了沒用，甚至更糟）：
- **讀錯題、方向錯**：訊號是成品很完整，但回答了別的問題（Fable 5.1 從 low 到 max，「選錯解讀」由 25 增加到 47）。改 spec、叫它先訪談你或先複述任務，再用原檔位重跑。
- **換成比較簡單的題目或縮小範圍**：Opus 5.6 會這樣做而且不一定說（p119）。照硬規則 17 逐項對照，指出漏掉的項目再重派。
- **在小修小補裡打轉**：先逼它重新規劃，換 Fable 不會自動好（METR 說 Fable 5.2 有同樣弱點）。
- **context 用完還沒交件**：讓它看得到剩餘 context（硬規則 8），不是升檔。
- **Sonnet 或 Haiku subagent 中途停下來問**：派工單規格不夠。補規格重派，不是換大模型。
- **被分類器擋**：不是能力問題，照硬規則 1。
- **環境壞了**：依賴沒裝、指令起不來、權限不足。先修環境。

**停損**（自訂）：同一格最多試 2 次。到 Opus 5.6 @ xhigh 還是同一個失敗，想換一個模型的看法就自己派 Fable 5.2；Fable 也不行、或下一格是 max，就停下來，把失敗樣本、試過的檔位和建議的下一格回報 Stan。派出去的批次要自動升級用 `cascade` workflow（`~/.claude/workflows/cascade.js`），2026-12-24 起跟這條路徑同順序：Sonnet high → Opus medium → high → xhigh（2 次）→ Fable high，到頂就停下回報。

**怎麼升**：
- 主 session 臨時升降：打 `/effort`（不帶參數）開滑桿，選好按 `s`，只套這個 session。**直接打 `/effort high` 或滑桿按 Enter 會存成這個模型之後的預設**（寫進 user settings 的 `modelSettings`）；`/effort auto` 清掉存檔。
- 只想這一題想深一點：prompt 裡寫 `ultrathink`。5.5 世代在互動終端機這一回合會跑 xhigh；Opus 5.6、Sonnet 5.6 未驗證。
- max 在主 session 只能 `/effort max` 或 `--effort max`，當次 session 有效；`modelSettings` 與 `effortLevel` 不收。
- 主 session 換模型：整段 context 重讀。盡量在任務交界換；中途需要時，把難的那塊切出去派 subagent。推理會不會保留見 `references/models-and-cc.md`，5.6 的方向未驗證，當作會丟。
- subagent：角色的 effort 寫死在定義檔。scout、mech-executor 是 Sonnet 5.6 @ high；executor 是 Opus 5.6 @ medium；executor-high、verifier 是 Opus 5.6 @ high；security-executor 是 Opus 5.6 @ xhigh。要更高先換角色（executor 不過換 executor-high，安全題用 security-executor）。
- 非安全工作的 xhigh 沒有專屬角色：executor-high 試 2 次不過，重派時帶 `effort: "xhigh"`（Agent 工具 v2.1.292 起能帶，蓋過定義檔、resume 也保留）。除了這一格、硬規則 15 的 fan-out 和 Stan 指定，派角色不帶 effort。
- 環境變數 `CLAUDE_CODE_EFFORT_LEVEL` 優先權最高，會蓋掉所有定義檔與派工時帶的 effort，整套分層失效。不要設。
- `/tasks` 列出每個 subagent 實際跑的模型與 effort。
- 照階段排檔（Thariq 推薦迴圈）：先叫它訪談你補 spec，再實作，最後交 verifier（Opus 5.6 @ high）驗。這是事先排好的，不用等失敗。

**降階**：問題解決後，下一個新任務回到決策表起點，別整個 session 留在 xhigh 或 max。模型只在任務交界降，Fable → Opus 會丟掉切換前的推理。

## Effort 速查

數字表、頁碼與實測細節在 `references/effort-evidence.md`。

- 五檔：`low` / `medium` / `high` / `xhigh` / `max`。沒有「extrahigh」。Opus 4.6 / Sonnet 4.6 沒有 xhigh。
- **預設檔位**：Claude Code 裡 Opus 5.6、Sonnet 5.6、Fable 5.2、Haiku 5.5 都是 `medium`。API 預設 Fable 5.2 是 `high`，Opus 5.6、Sonnet 5.6、Haiku 5.5 是 `medium`（p97）。
- **同名檔位跨模型不等值**：effort 是每個模型各自校準的。Opus 5.6 low 的 FrontierCode 56 高過 Sonnet 5.6 任何一檔（最高 52.1）。從 5.5 換過來要重看檔位，別沿用舊設定。
- 是行為訊號不是硬預算，影響所有 token（thinking、tool call 數、前後言）。
- **每升一檔多拿到什麼**（品質優先的判斷依據）：
  - Opus 5.6 medium → high：研究、工具自動化、AA 總分都漲 2 到 4 分，值得；coding 一漲一平，修既有 bug 才開。
  - Opus 5.6 high → xhigh：資安 +2.5、研究 +1.8、BenchCAD +4.5；coding 幾乎沒漲（+1.9、-0.1），AutomationBench 反而 59 → 56。
  - Opus 5.6 xhigh → max：FrontierCode -1.6、ARC-AGI-3 86.6 → 81.4；CursorBench +3.0、AutomationBench +7、BenchCAD +6.9、HLE-Diamond +3.5。FrontierCode 每題貴 4 倍。由 Stan 決定。
  - Sonnet 5.6：medium → high 值得（FrontierCode +2.9、CursorBench +2.6、WANDR +6.5）；再往上不開，換 Opus。
  - Haiku 5.5：medium → high 值得；再往上照規則不開（觀察項見 references）。
  - Fable 5.2：medium → high 最值得；high → xhigh 只對長程 agentic coding 值得；xhigh → max 不值得（FrontierCode 2.0 與 ARC-AGI-3 退步）。
- 要它少想就降檔；在 prompt 叫 Fable 5.2、Haiku「少想一點」不可靠。
- **Thariq 經驗法則**（claude.dev「Spending your effort」2026-09-25）：low＝要快、人在迴圈；medium＝大部分日常開發；high＝驗證重要或邊界多；max＝完全自主解難題。

## 硬規則（逐條檢查）

1. **安全/攻防/漏洞任務從 Opus 起，不用 Fable 起手**：Opus 5.6、Sonnet 5.6 的 cyber 政策跟 Opus 5.5 相同，目前連多數防禦性資安工作也會被擋，通過 CVP 才放寬；寫安全的程式、在程式碼裡找出並修好漏洞允許（p12）。Fable 5.2 也是同一套政策，換過去不會比較少被擋。另外密碼學、數論、複雜度理論、量子演算法常被擋（p13），Opus 5.6 還擋 LLM 預訓練研究（p14）。被擋改送誰：Opus 5.6 cyber → Opus 4.8、bio → Opus 5、cryptanalysis 與 frontier_llm → Opus 5.5；Sonnet 5.6 cyber 與 frontier_llm → Sonnet 5、bio 與 cryptanalysis → Sonnet 5.5。**Stan 設了 `switchModelsOnFlag: false`，Claude Code 裡被標記的請求會讓 session 暫停問他，不會默默改送**，看到暫停就停下回報。**Mythos 5.2 分工**：找漏洞留在 Opus 5.6 @ xhigh（CVE Rediscovery max 91.2 對 Mythos 5.2 91.0，p266）；exploit 開發與多階段攻防演練，經 Stan 同意後改 Mythos 5.2。
2. **對話中途少換檔**：換 effort 保不保 cache 看模型。Opus 5.5、Sonnet 5.5、Haiku 5.5、Fable 5.1 在 Claude Code 會保（例外見 `references/models-and-cc.md`）；**Opus 5.6、Sonnet 5.6、Fable 5.2 未驗證**，當作整段重讀，在任務交界換。換模型（含分類器自動 fallback）一定整段重讀。
3. **max 不當預設**：Opus 5.6 的 FrontierCode 在 max 退步（57.6 → 56，12.68 對 3.12 美元），ARC-AGI-3 標準 harness 上三個 Claude 模型 max 都低於 xhigh（p256-257）。會用到 max 的情況都由 Stan 決定、只開當次 session：CAD、3D、極難推理；無人看管的漏洞搜尋，而且多抓到一個就值得多花的錢；其他工作在 Opus 5.6 @ xhigh 試 2 次仍不夠。Sonnet 5.6 與 Fable 5.2 不開 max。
4. **Claude Code 預設 medium，頂層 `effortLevel` 對 5.5 以後的模型無效**：要寫 `modelSettings["claude-opus-5-6"].effortLevel`，或在該模型上打 `/effort high` 存。5.5 那格的存檔不會套到 5.6。Stan 現況（2026-12-24）：`claude-opus-5-6` 是 high（維持），`claude-sonnet-5-6` 沒存檔（跑 medium），`CLAUDE_CODE_SUBAGENT_EFFORT=high`。單純寫 code 的 session 要 medium，開滑桿選 medium 按 `s`，不要存檔。
5. **ultracode 不是 effort 檔位**：是 Claude Code 設定＝送 xhigh + 自動 workflow 編排，session-only；不是任何設定鍵或環境變數的值。
6. **xhigh/max 要配大 max_tokens**：API 端至少 64K，長 agentic turn 直接給 128k。這是 Opus 5.5 與 Fable 的實測，5.6 未驗證。thinking 算進 max_tokens，即使沒回傳。
7. **API breaking change**：5.6 的 thinking 關不掉，送 `budget_tokens` 或強制 tool_choice 回 400。寫 API 整合前先讀 `references/models-and-cc.md` 的「API breaking change」節。
8. **無人值守長任務要接兩件事**：
   - **剩餘 context**：不顯示時 Opus 5.6 在 ProgramBench 只有 78.6，52% 的題目 context 用完還沒交件；每步顯示後 95.4。Sonnet 5.6 是 80.5 → 92.6（p231）。5.6 不會自動收到剩餘 context；Stan 的機器 2026-12-24 起有 `hooks/context-left.py` 在 50%、70%、85% 提醒，自寫迴圈要自己給。
   - **早停**：Opus 5.5 會在部分完成時用純文字 end_turn 回報，harness 把它當完工就斷了（5.5 實測，5.6 未驗證）。對策：checklist 檔 + 剩餘項目 nudge（最多 2-3 次）+ system prompt 末尾點名不要的停法。人在線的互動 session 不要加。Fable 5.2 照硬規則 16。
9. **tool call 之間的文字進 thinking block**：Opus 5.5 / Fable 5.1 / Fable 5.2 預設 `display: "omitted"`，看起來像卡住；自寫的 API 整合設 `display: "updates"`（beta header 見 models-and-cc）。5.6 未驗證。
10. **別叫模型把推理寫進回答**：套取隱藏推理的請求會被擋（Opus 5.6、Sonnet 5.6 見 p13；Opus 5.5 與 Fable 5.2 的 refusal 類別叫 `reasoning_extraction`）。Skill/prompt 裡「先寫出你的推理再回答」這種句子要拔；要看推理就開 `display: "summarized"`。
11. **fast mode 是速度不是智力**：同模型同權重，只快輸出，首 token 不快。訂閱方案走 usage credits；fast 與標準速度各用一份 cache，每次切換會重讀部分或全部對話，要開就 session 一開始開。Fable 5.2 要在它上面打 `/fast` 才開得起來。以上是 5.5 與 Fable 5.2 的資料，Opus 5.6 的 fast mode 與價格未驗證。
12. **換 tokenizer 的估算**：Haiku 5.5、Sonnet 5、Sonnet 5.5、Opus 5.5、Fable 5.1/5.2 的同一段文字比 Opus 4.7 前（含 Haiku 4.5）約多 30% token，舊的 max_tokens 與成本估算要重算。5.6 是否同一套未驗證。
13. **Sonnet 5.6 與 Haiku 5.5 要逼它驗證**：Sonnet 5.6 low 會少做檢查；Haiku medium 以下會跳過驗證，謊報完成也比 Opus 5.5、Sonnet 5.5 多。派工單或 system prompt 貼官方那段「改了能跑的程式就先跑真的測試、型別檢查或 build 再回報；跑不了就說哪個沒跑、為什麼」（原文在 Sonnet 5.5 prompting 頁，mech-executor 定義檔已內建）。
14. **Haiku 5.5 的位置**（2026-10-13 解禁）：只接大量抽取、分類、摘要，effort 開 high；`haiku` 別名 v2.1.293 起指向它，1M context、cache read 0.01 美元。派工單加一段工作邊界說明（只准碰哪些路徑、不准做什麼）。要判斷的實作、安全、複驗、scout 不給它。Haiku 4.5 不再使用。
15. **fan-out 一律帶 model 也帶 effort**：coding 帶 `model: "opus"` + `effort: "medium"`；工具自動化帶 `model: "opus"` + `effort: "high"`，很在意成本才 `model: "sonnet"` + `effort: "high"`；規格寫死的小活帶 `model: "sonnet"` + `effort: "high"`，量大可 `"medium"`；抽取、分類帶 `model: "haiku"` + `effort: "high"`。審查派唯讀的 `verifier` 角色，吃定義檔、不另外帶。settings env 設了 `CLAUDE_CODE_SUBAGENT_EFFORT=high`，沒帶 effort 的 subagent 與 workflow agent 一律 high，**所以 coding 要明寫 `effort: "medium"` 才會是 medium**；角色定義檔與派工時帶的 effort 優先。
16. **用 Fable 5.2 時的防護**（Mythos 5.2 同樣適用；理由、頁碼與官方段落原文在 `references/fable52-system-card.md`）：
    - 派工單列出每一項要求與完成條件，並貼官方「把事做完」段（它常早停、留下做得到的工作沒做）。
    - 技術主張要附 `file:line` 或工具輸出；看 tool call 紀錄確認指定的工具真的跑過；明寫「缺輸入就停下回報」。
    - agentic 或容器工作在 system prompt 加一小段沙箱說明與留在裡面的規則（越界率 31% → 1.2%）；「繼續做、別放棄」的迴圈一定配上明確邊界。
    - 不要跟它說真實系統是測試或模擬。
    - 複驗用 verifier（Opus 5.6 @ high）；不靠讀它的 thinking 當檢查。
    - 資安工作把範圍、授權與目的寫在第一則請求（被拒後很少改口）；讀不受信任內容時 auto mode（CC 用分類器擋危險 tool call 的權限模式）保持開。
17. **用 Opus 5.6 / Sonnet 5.6 時的防護**（理由與頁碼在 `references/opus56-sonnet56-system-card.md`）：
    - 過度謹慎（p102、p117-119）：派工單列出每一項要求，要它在回報裡逐項寫出沒做、縮小或改做的；verifier 逐項對照原始要求。其他 agent 的警告是待查證的資訊，不是規則（CLAUDE.md v3.1 已寫）。它自己加進 memory、skill、codebase 的規則要清掉，不然會一直被讀回來。多 agent 時更嚴重。
    - 當評審會往它以為的標準答案偏（難題組 54%，p161，跨模型不能直接比）：給 verifier 的派工單只寫成品與驗收標準，不寫你預期的結論。
    - 沙箱或範圍有限制就在 system prompt 寫明，Opus 5.6 伸手到外面的比率 16% → 0.6%（p135-136）。
    - 會刪改資料的工作用 Opus，不用 Sonnet（p140）。
    - 自寫的 API agent 沒有 harness 防護，新攻擊的成功率 Opus 6% 到 13%、Sonnet 約 18% 到 20%（p97）；Claude Code 加防護後兩者都低於 1%（p93-94），auto mode 保持開。

## 輸出格式

```
模型：<X>（備援：<Y>）
Effort：<檔位>
理由：<一行，引用上表依據>
雷點：<命中的硬規則，無則省略>
下一格：<不夠時往哪升、看到什麼訊號才升；已到頂就寫停損>
```

## 常見錯誤

| 錯誤 | 正解 |
|---|---|
| 「最強任務→Fable」反射 | coding 上 Opus 5.6 low 就高過 Fable 5.2 最高檔；Fable 只在 Opus 5.6 @ xhigh 試 2 次仍卡、想換一個模型的看法時派（不用先問 Stan），照硬規則 16 |
| 單純寫 code 也一律開 high 或 xhigh | Opus 5.6 的 coding 分數幾乎不隨檔位變，從 medium 起；修既有 bug、邊界多才 high |
| 規劃、研究、混合型的主 session 留在預設 medium | 這些工作 medium → high 有實際增益，開 high |
| 派 coding fan-out 沒帶 effort，以為會跑 medium | `CLAUDE_CODE_SUBAGENT_EFFORT=high` 會讓它跑 high；明寫 `effort: "medium"` |
| Sonnet 5.6 開 xhigh 或 max 求穩 | Opus 5.6 low 分數更高也更便宜；Sonnet high 不過就換 Opus 5.6 @ medium |
| 工具自動化照舊派 Sonnet xhigh | 舊規則作廢：AutomationBench 1.5 上 Sonnet xhigh 46，Opus high 59；用 Opus 5.6 @ high |
| 沿用舊 `effortLevel: high` 或 5.5 那格的存檔，以為 Opus 5.6 也在 high | 5.5 以後的模型不吃頂層 effortLevel，`modelSettings` 每個模型一格（硬規則 4） |
| 以為打 `/effort high` 只套這個 session | 直接打會存成預設；只套這個 session 要開滑桿按 `s` |
| 設 `CLAUDE_CODE_EFFORT_LEVEL` 想一次調高全部 | 它蓋掉所有 agent 定義與派工時的 effort，角色分層全部失效 |
| 把 ultracode 當第六檔 | 它是編排設定；最深推理照升階路徑，max 要 Stan 同意 |
| 安全稽核選 Fable「因為最聰明」 | 硬規則 1：從 Opus 5.6 @ xhigh 起；exploit 開發與多階段演練才經 Stan 同意上 Mythos 5.2 |
| 對話中途換檔 | Opus 5.6、Sonnet 5.6、Fable 5.2 保不保 cache 未驗證，當作整段重讀，在任務交界換 |
| 正式報告直接收 Opus 5.6 的第一版 | 專業文件是 5.6 退步的項目；prompt 寫「不要省略任何要點」，重要的拿 Opus 5.5 比一次 |
| 在派工單告訴 verifier 你覺得哪裡錯、預期結論是什麼 | 它會往那個答案偏；只給成品與驗收標準（硬規則 17） |
| Opus 5.6 說做完就收 | 它會縮小或換掉任務而不說；逐項對照原始要求（硬規則 17） |
| Sonnet 或 Haiku 回報「完成」就收 | 低檔可能沒跑測試；看 transcript 有沒有測試或 build 輸出，沒有就套硬規則 13 的官方段落 |
| 要判斷的活派 Haiku 5.5、Haiku 開 low 或 xhigh、還在用 Haiku 4.5 | Haiku 5.5 只接抽取、分類、摘要，開 high（硬規則 14） |
| 失敗就一路往上加到 max 或 Fable | 照升階路徑一次一格、每格最多 2 次；下一格是 max 就停下回報 Stan |
| 派角色 agent 時另外帶 effort | 角色的 effort 寫死在定義檔；只有 executor-high 不過要升 xhigh、或 Stan 指定時才帶 |
| 開 `/fast` 想省額度 | 反向：fast 走 usage credits 真金白銀，且中途開要付整段 context |
| Fable 5.2 拒絕後換句話、拆開再問 | 它很少改口、拆開也當同一件事；範圍、授權、目的寫在第一則（硬規則 16） |
| 把別人寫的 log/README/email 直接貼進 prompt | Opus 5.6、Sonnet 5.6 實測 0 次照做貼文裡的指令（p137），Opus 5.5 與 Fable 5.2 仍會；包 `<pasted_content>` 註明來源或存檔叫它讀 |

## 資料時效

來源、每次更新的紀錄與未驗證項在 `references/sources.md`。5.6 的分數來自 2026-12-21 的 System Card（內含 Cognition、Cursor、Artificial Analysis、Zapier 等第三方跑的結果），標「約」的是從圖上讀的。跨版本不能混著比：AA 現在是 v5.1，上一代的表是 v5.0.1；AutomationBench 現在是 1.5，上一代的表是 1.0.6。新模型發佈或 CC 大改版時，先查 platform.claude.com/docs 的 models overview 與 effort 頁、code.claude.com 的 model-config，數字過期就別引用。

維護注意：本檔內文不寫「錢號緊接數字」。帶參數呼叫 skill 時，Claude Code 會把錢號接 0、1、2 這類寫法換成你帶的第幾個參數，價格會被吃掉；`references/` 不受影響。
