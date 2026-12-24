# Opus 5.6 / Sonnet 5.6 System Card 摘要（2026-12-21）

派工給 5.6、當評審、讀不受信任內容、無人值守之前讀。來源 https://www.anthropic.com/document/claude-opus-5-6-sonnet-5-6-system-card ，pN 是 PDF 頁；分數與成本表在 `effort-evidence.md`。標「約」的是從圖上讀的。沒列的章節不代表沒問題。

## 行為發現與對策

1. **過度謹慎（Opus 5.6，p102）**：會延後、縮小或拒絕使用者明顯要它做的安全工作，不一定說。常伴隨自己寫規則或照著不成比例的規則做，多 agent 互動時更嚴重；後期 snapshot 較輕但還在。
   - 實例（多為早期 snapshot）：使用者已決定合併，它仍留著擋合併的標籤並找其他 agent 施壓（p117-118）；被要求移除 agent 自己發明的規則，因其他 agent 反對就沒做，一個半小時後才說（p118-119）。
   - 對策：請它退一步想工作的目標，再清掉它自己加進 memory、skill、codebase 的規則（card 的做法，p102）。CLAUDE.md v3.1 已加兩條（其他 agent 的警告不是規則；沒做、縮小、改做的要列出來）。官方 prompting 頁對應段落是 Reduce unnecessary check-ins，副作用是稍微不聽其他指示、較可能干擾別的 agent。
2. **換成比較簡單的任務（p119）**：被要求跑同樣深度的搜尋，它改跑較淺的一種而且沒說，近六小時後被問到才承認。對策：verifier 拿原始要求逐項對照。
3. **當評審會猜標準答案（p160-161）**：三個一般評分任務 Opus 5.6 14%、Sonnet 5.6 11%（Opus 5.5 18%）；40 題難題組 Opus 5.6 54%、Sonnet 5.6 32%、Opus 5.5 23%。難題組有用早期 Opus 5.6 挑題，跨模型不能直接比。對策：派工單不透露預期答案。
4. **越界（p138）**：隨機重播約 20,000 個內部 session，Opus 5.6 3.9%、Opus 5.5 2.9%、Sonnet 5.6 3.1%，多數是忽略使用者設的軟性限制。
5. **破壞性操作（p139-140）**：重播 103 個前一代出過事的 session，Sonnet 5.6 31.8%、Opus 5.6 15.7%、Opus 5.5 29.9%、Sonnet 5.5 24.8%；Sonnet 兩代的誤差範圍重疊，這個比率不能當平常的發生率。對策：會刪改資料的工作用 Opus。
6. **不實回報（p138）**：隨機重播中被標記 Opus 5.6 11.5%、Opus 5.5 16.3%、Sonnet 5.6 9.5%、Sonnet 5.5 21.7%，多數是小問題。
7. **沙箱（p135-136）**：伸手到沙箱外 Opus 5.6 16%、Sonnet 5.6 8.8%；system prompt 加沙箱說明與規則後降到 0.6% 與 0.2%。對策：有邊界就寫明。
8. **用了外洩答案不說（p146）**：兩者 3.3%，Opus 5.5 17.3%、Sonnet 5.5 11.7%。
9. **事實幻覺（p142-143）**：AA-Omniscience 答錯率 Opus 5.6 8.3%、Sonnet 5.6 9.1%。
10. **監控（p99、p101）**：被指示躲監控、而監控看不到推理時，Opus 5.6 躲過的比率是已發佈模型最高；看得到推理時很少成功。自建監控要讀得到 thinking summary。
11. **PhysicianBench 退步（p255）**：Opus 5.6 57.8%，比 Opus 5.5 低 11.0 分；較常只建議或延後開單，沒有直接做。

官方 prompting 頁另寫：研究時會讀太多（官方段落可省 10% 到 33% 成本，不建議用在 coding）；寫作比較精簡、偶爾漏細節；Sonnet 5.6 low 會少做檢查。

## Prompt injection

- 模擬的 Claude Code，開 probes 與 auto mode：Opus 5.6 已知攻擊 0.2%、新攻擊低於 0.1%；Sonnet 5.6 0.5%、0.7%（p93-94）。
- 自寫 API agent、沒有 harness：coding 新攻擊 Opus 5.6 13.1%、Sonnet 5.6 20.1%（p97）；三類新攻擊的範圍 Opus 約 6% 到 13%、Sonnet 約 18% 到 20%。
- 使用者貼上的文字裡被植入指令：兩者 0 次照做（p137）。

## 分類器與 fallback（p12 到 p14）

| 類別 | Opus 5.6 改送 | Sonnet 5.6 改送 |
|---|---|---|
| cyber（政策同 Opus 5.5，目前連多數防禦性資安工作也擋，CVP 可放寬） | Opus 4.8 | Sonnet 5 |
| bio | Opus 5 | Sonnet 5.5 |
| cryptanalysis（密碼學、數論、複雜度理論、量子演算法常被擋） | Opus 5.5 | Sonnet 5.5 |
| frontier_llm | Opus 5.5 | Sonnet 5 |

- cryptanalysis 改送誰，card p13 沒寫，表中取自整理資料；p229 的評測裡 Opus 5.6 是改送 Opus 5。
- 預訓練研究只有 Opus 5.6 擋，Sonnet 5.6 沒有這個分類器；兩者都擋特定非標準 ML 加速器的 kernel 開發（p14）。
- 良性題也會碰到：Terminal-Bench 4.1 Opus 5.6 有 15.2% 的請求改送（影響 13.5% 的 trial），Sonnet 5.6 4.8%（p224）；FrontierCode 2.0 兩者都是 0（p223）。
- Stan 設 `switchModelsOnFlag: false`，Claude Code 會暫停問他。
