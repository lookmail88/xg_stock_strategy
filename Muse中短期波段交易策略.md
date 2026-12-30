# Medium/Short-Term Swing Trading Strategy (Daily Trend Following) / 中短期波段交易策略（日线趋势跟随）

- Version: v2.0, revised 2026-12-30 (v1.0 candidate finalized 2026-12-29; v2.0 absorbs the risk/execution layer of Claude's breakout strategy — see Section 11)
  版本：v2.0，2026-12-30 修订（v1.0 候选版 2026-12-29 定稿；v2.0 吸收 Claude 突破策略的风控与执行层——见第 11 节）
- Status: passed the historical out-of-sample backtest screen including the v2 risk layer; **forward running approved by the user on 2026-12-30 and launched on the Alpaca paper account** (first orders for the 2026-12-31 open); no real-money account involved
  状态：已通过含 v2 风控层的历史样本外回测筛选；**用户 2026-12-30 批准前向运行，已在 Alpaca 模拟盘上线**（首批订单对应 2026-12-31 开盘）；不涉及真实账户
- Implementation: `swing_strategy.py` (signals and trade generation), `swing_backtest.py` / `swing_backtest_v2.py` (backtests), `swing_executor.py` (forward executor); self-test `test_swing.py`, all 11 checks pass
  代码实现：`swing_strategy.py`（信号与交易生成）、`swing_backtest.py` / `swing_backtest_v2.py`（回测）、`swing_executor.py`（前向执行器），自测 `test_swing.py` 11 项全过

---

## 1. Strategy Overview / 策略概览

Daily-bar trend following with Bollinger Bands (BB) and MACD: enter only after an uptrend is established, exit when the trend breaks, let profits run, and cut losses with an ATR stop. No intraday trading, no mean reversion, no shorting.
在日线级别用布林通道（BB）＋ MACD 做**趋势跟随**：只在上升趋势确立后进场，趋势破坏即离场，让利润奔跑、用 ATR 止损截断亏损。不做日内、不做均值回归、不做空。

This strategy is the survivor of two rounds of falsification:
这套策略是两轮证伪后的幸存者：

- The 5-minute intraday version (BB + MACD, reversion leg + trend leg) was falsified over four backtest rounds: at that frequency noise dominates, and the gross edge cannot cover slippage plus the tail of failed signals. It will not be launched.
  5 分钟日内版（BB＋MACD，回归腿＋趋势腿）经 4 轮回测证伪：该频率噪音主导，毛边际盖不住滑点与失败单尾巴，不上线。
- The daily mean-reversion leg (lower-band bounce) was also negative out of sample (expectancy −0.77%/trade, max drawdown −42%) and has been removed.
  日线均值回归腿（下轨反弹）在样本外同样为负（期望 −0.77%/笔、回撤 −42%），已砍除。
- The SPY market regime gate (enter only when SPY is above its 200-day average) hurt out-of-sample results — it filtered out the best recovery entries — and has been dropped.
  SPY 大盘均线门（SPY 站上 200 日均线才进场）样本外反而有害，滤掉了复苏段最好的进场，已弃用。

## 2. Universe / 标的池

41 highly liquid US stocks/ETFs; each generates its own signals, with no daily ranking screen:
41 只高流动性美股/ETF，每只独立产生信号，不做每日排名筛选：

SPY, QQQ, IWM, DIA, TQQQ, SQQQ, AAPL, MSFT, NVDA, AMZN, META, GOOGL, TSLA, AMD, AVGO, MU, MRVL, ARM, SMCI, INTC, ORCL, CRM, ADBE, NFLX, COIN, MSTR, HOOD, APP, PLTR, RBLX, UBER, SHOP, NET, CRWD, PANW, SOFI, AFRM, IONQ, WMT, COST, JPM

Note: SQQQ is an inverse ETF; buying it is how this strategy expresses bearish momentum when its own trend signal fires. It is kept as a natural outcome of the trend rules.
注：SQQQ 为反向 ETF，买入它在本策略中等价于在其自身趋势信号触发时表达看跌动量，属趋势规则的自然结果，保留。

## 3. Indicator Definitions (Daily Bars) / 指标定义（日线）

- **Bollinger Bands**: mid band = 20-day simple moving average of closes; upper/lower bands = mid ± 2 × 20-day standard deviation of closes (population standard deviation).
  **布林通道**：中轨 = 20 日收盘简单均线；上下轨 = 中轨 ± 2 倍 20 日收盘标准差（总体标准差）。
- **MACD**: DIF = EMA(12) − EMA(26); DEA = EMA(9) of DIF; both computed on closes.
  **MACD**：DIF = EMA(12) − EMA(26)；DEA = DIF 的 EMA(9)；均按收盘价计算。
- **ATR**: 14-day Wilder-smoothed average true range.
  **ATR**：14 日 Wilder 平滑真实波幅。
- Indicators are computed on the continuous daily series; signals use only data up to and including the signal day — no lookahead.
  指标在连续日线序列上计算，信号只用当日及以前的数据，无未来函数。

## 4. Entry Rules (All Must Hold) / 进场规则（全部满足才进场）

Evaluated after the close; buy at the next day's open (backtest fills at next open + 2 bps slippage):
在收盘后评估，次日开盘买入（回测按次日开盘价＋2bps 滑点成交）：

1. **Mid-band cross-up**: within the last 3 trading days there was a cross (previous close ≤ mid band, current close > mid band), and that cross has not already been consumed by an earlier entry (each cross is used at most once).
   **中轨上穿**：最近 3 个交易日内出现过「前一日收盘 ≤ 中轨、当日收盘 > 中轨」，且该次上穿未被之前的进场用掉（每次上穿只用一次）。
2. **Price still above the mid band**: signal-day close > mid band.
   **价格仍在中轨上方**：信号日收盘 > 中轨。
3. **MACD golden-cross state**: signal-day DIF > DEA.
   **MACD 金叉状态**：信号日 DIF > DEA。
4. **Trend maturity**: signal-day DIF > 0 (trade only trends that have already turned positive; do not chase newborn rebounds below the zero line — this was the single most important filter in out-of-sample validation).
   **趋势成熟度**：信号日 DIF > 0（只做已经转正的成熟趋势，不抢零轴下方的初生反弹——这是样本外验证中最关键的一条过滤）。
5. **Gap-chase protection (new in v2.0, absorbed from Claude's strategy)**: if the next open is more than 1 × ATR above the signal-day close, the entry is cancelled (the cross is not consumed). In live execution this is implemented as a limit-on-open order capped at signal close + 1 × ATR.
   **跳空追单保护（v2.0 新增，吸收自 Claude 策略）**：次日开盘价高于信号日收盘价超过 1 × ATR 时，取消该笔进场（上穿不消耗）。实盘执行用「限价＋开盘集合竞价」单实现，限价 = 信号日收盘 + 1 × ATR。
6. **Earnings blackout (new in v2.0, spec only for now)**: no entry when an earnings announcement falls within the next 5 trading days; a held position is exited before its earnings day. Not yet wired into the executor — this pipeline has no earnings calendar — and not backtested; see Section 8.
   **财报禁入（v2.0 新增，目前仅为规格）**：未来 5 个交易日内有财报的标的不进场；持仓在财报日前离场。本流水线暂无财报日历，执行器尚未接入、回测亦未覆盖；见第 8 节。
7. One open position per symbol at a time; after an exit, a 5-trading-day cooldown applies before the same symbol can be entered again.
   同一标的同时只持一仓；离场后冷却 5 个交易日才可再次进场。

## 5. Exit Rules / 出场规则

- **Trend break (signal exit, sell at next day's open)**: close back below the mid band, or a MACD death cross (DIF crosses below DEA).
  **趋势破坏（信号出场，次日开盘卖出）**：收盘跌回中轨下方，或 MACD 死叉（DIF 下穿 DEA）。
- **Stop loss (fills intraday at the stop price; a gap through the stop fills at the open)**: entry price − 1.5 × ATR(14), using the signal day's ATR, fixed at entry. In live execution a GTC stop order is attached after the entry fills.
  **止损（盘中触发，按止损价成交；跳空越过止损则按开盘价）**：进场价 − 1.5 × ATR(14)（以信号日 ATR 计，进场时固定）。实盘执行在进场成交后挂 GTC 止损单。
- **Stall stop (new in v2.0, absorbed from Claude's strategy and validated in the v2 backtest round)**: if a position has been held 10 trading days and its unrealized gain is still below 1 × ATR (at entry), sell at the next day's open.
  **滞涨止损（v2.0 新增，吸收自 Claude 策略并经 v2 回测轮验证）**：持仓满 10 个交易日且浮盈仍低于 1 × ATR（进场时计），次日开盘卖出。
- **Time stop**: if none of the above triggers within 40 trading days, sell at the next day's open.
  **时间止损**：持有满 40 个交易日仍未触发以上条件，次日开盘卖出。
- In backtests, positions still open at the end of the data are force-closed at the last close for accounting (not applicable live).
  回测中数据末尾未平仓头寸按最后收盘价强制平仓记账（实盘不适用）。

## 6. Position and Portfolio Rules (Risk Layer, v2.0) / 仓位与组合规则（v2.0 风控层）

Sizing is risk-based (absorbed from Claude's strategy), replacing the flat notional for live running:
仓位按风险定仓（吸收自 Claude 策略），实盘取代固定名义金额：

- **Per-trade risk**: 0.5% of sleeve equity; shares = risk budget ÷ (1.5 × ATR at entry), and the position's notional is additionally capped at 20% of sleeve equity.
  **单笔风险**：袖珍账户权益的 0.5%；股数 = 风险预算 ÷ (1.5 × 进场 ATR)，且单仓名义金额不超过权益的 20%。
- **Total open risk**: the sum of committed risk over open positions (notional × stop distance fraction) must stay ≤ 3% of sleeve equity.
  **总持仓风险**：全部持仓已承诺风险（名义金额 × 止损距离比例）之和 ≤ 权益的 3%。
- **Sector cap**: at most 2 concurrent positions per sector (sectors: Semis / BigTech / HighBeta / Consumer / Finance / ETF).
  **板块上限**：同一板块同时持仓 ≤ 2 只（板块划分：半导体／大科技／高贝塔／消费／金融／ETF）。
- **Drawdown halt**: while sleeve equity is more than 10% below its peak, no new entries (existing positions still exit by the normal rules).
  **回撤停开仓**：袖珍权益自高点回撤超过 10% 期间停止开新仓（已有持仓仍按常规规则离场）。
- At most 5 concurrent positions; at most 2 new entries per day.
  同时持仓 ≤ 5 只；每日新进场 ≤ 2 只。
- Long only; no intraday-flat requirement (a swing strategy — positions are held overnight by design, for days to weeks).
  只做多；不隔夜限制（波段策略，本就持仓过夜，持有期数日至数周）。
- Execution constraint (not a strategy rule): new notionals are capped by the paper account's actual free cash, and symbols held outside the sleeve (legacy positions) are never traded by this strategy.
  执行约束（非策略规则）：新仓名义金额受模拟账户实际可用现金封顶；袖珍仓位之外的存量持仓（legacy）本策略永不触碰。
- The $2,000/trade flat yardstick remains the backtest comparison basis in Section 7.
  第 7 节的回测对比仍以每笔 $2,000 固定口径为标尺。

## 7. Backtest Evidence / 回测证据

Protocol: Alpaca IEX daily bars (pulled from 2021-06 to warm up indicators); the **train segment 2023-01-01–2024-12-31** was used to select variants and parameters, the **test segment 2025-01-01–2026-12-29** is out of sample; the stop width (1.5 vs 2.0 ATR) was chosen on the train segment and re-checked once on the test segment. Slippage 2 bps per side throughout.
协议：数据为 Alpaca IEX 日线（2021-06 起拉取预热指标）；**训练段 2023-01-01–2024-12-31** 用于选变体与参数，**测试段 2025-01-01–2026-12-29** 为样本外；止损宽度（1.5 vs 2.0 ATR）按训练段选定后在测试段复核过一次。每笔计 2bps/边滑点。

### Candidate model v1.0 (B2c: trend leg + DIF>0 + 1.5×ATR stop) / 候选模型 v1.0（B2c：趋势腿＋DIF>0＋止损 1.5×ATR）

| Segment 段 | Trades 笔数 | Win rate 胜率 | Avg win 均赢 | Avg loss 均亏 | Payoff 盈亏比 | Expectancy 期望/笔 | Total 合计（对 $10K 参考） | Max DD 最大回撤 | Positive quarters 盈利季度 |
|---|---|---|---|---|---|---|---|---|---|
| Train 训练 2023–24 | 161 | 49.7% | +9.76% | −3.74% | 2.61 | **+2.97%** | +95.7% | −8.1% | — |
| Test 测试 2025–26 (out-of-sample 样本外） | 188 | 34.6% | +14.41% | −4.57% | 3.16 | **+2.00%** | **+75.0%** | −25.7% | 6/8 |

The test-segment total of +75.0% is a two-year cumulative figure under the backtest yardstick ($2,000/trade, max 5 concurrent), roughly +32% annualized — far above the "around 5%" target magnitude. Read Section 8 before drawing conclusions.
测试段合计 +75% 为两年累计（$2,000/笔、最多 5 仓的记账口径），约合年化 +32%；远超「5% 左右」的目标量级——但请先读第 8 节保留意见。

### Variants rejected in the v1 round (test segment) / v1 轮被淘汰的变体（测试段）

| Variant 变体 | Expectancy 期望/笔 | Total 合计 | Max DD 最大回撤 | Verdict 结论 |
|---|---|---|---|---|
| Trend leg without DIF>0 (B1) 趋势腿不加 DIF>0（B1） | +0.33% | +16.0% | −32.7% | Edge too thin 边际太薄，弃 |
| Trend leg + SPY regime gate (B3) 趋势腿＋SPY 均线门（B3） | −0.16% | −7.2% | −30.1% | Gate is harmful 均线门有害，弃 |
| Mean reversion, reclaim (A1) 均值回归 reclaim（A1） | +0.25% | +7.6% | −17.8% | Weak and unstable 弱且不稳，弃 |
| Mean reversion, %B confirm (A2) 均值回归 %B 确认（A2） | −0.77% | −30.8% | −42.4% | Falsified 证伪，弃 |
| A2 + B1 combined A2＋B1 组合 | +0.16% | +9.5% | −32.6% | Combination only dilutes 组合只稀释，弃 |
| Trend leg + max 3 concurrent 趋势腿＋同时持仓上限 3 | +1.40% | +33.1% | −27.6% | DD not reduced, return halved 回撤未降、收益腰斩，不采 |

### v2.0 round (2026-12-30): risk-layer arms / v2.0 轮（2026-12-30）：风控层三臂对比

Same protocol as above. Arms: v1_base = the v1.0 candidate unchanged (it reproduced the published numbers exactly in this run — pipeline integrity check); v2_gap = + gap-chase protection; v2_gap_stall = + stall stop. Each arm is reported on the flat yardstick and under the Section 6 risk-sized simulation (equity marked only on exits, so its drawdown understates the true path drawdown).
协议同上。三臂：v1_base = v1.0 候选原样（本轮精确复现了已公布数字——流水线完整性校验）；v2_gap = ＋跳空追单保护；v2_gap_stall = 再＋滞涨止损。每臂同时报固定口径与第 6 节风险定仓模拟（权益只在平仓时计值，其回撤低估真实路径回撤）。

| Arm 臂 | Segment 段 | Flat expectancy 固定口径期望/笔 | Flat total 固定口径合计 | Flat max DD 固定口径回撤 | Risk-sim total 风险模拟合计（2 年） | Risk-sim expectancy 风险模拟期望 | Risk-sim max DD 风险模拟回撤 |
|---|---|---|---|---|---|---|---|
| v1_base | Train 训练 | +2.97% | +95.7% | −8.1% | +37.7% | +0.40R | −6.2% |
| v1_base | Test 测试 | +2.00% | +75.0% | −25.7% | +9.0% | +0.11R | −11.8% |
| v2_gap | Train 训练 | +2.67% | +87.0% | −8.1% | +32.8% | +0.35R | −6.2% |
| v2_gap | Test 测试 | +2.01% | +75.1% | −25.7% | +8.7% | +0.11R | −11.7% |
| **v2_gap_stall (adopted 采纳）** | Train 训练 | +2.56% | +86.9% | −10.5% | +27.4% | +0.29R | −5.8% |
| **v2_gap_stall (adopted 采纳）** | Test 测试 | +1.98% | +76.2% | **−18.7%** | **+17.4%** | **+0.19R** | **−10.9%** |

Reading: gap protection is expectancy-neutral out of sample (cheap insurance, kept). The stall stop costs some train-segment return (it truncates slow-building winners in trending years) but on the test segment it keeps expectancy flat while cutting the flat-yardstick drawdown from −25.7% to −18.7% and nearly doubling the risk-sized total (+9.0% → +17.4% over two years, ≈ +8.4%/yr) — capital recycles out of dead positions instead of idling. Under the risk-sized yardstick that actually runs live, v2_gap_stall is the best package, so it is the adopted v2.0 specification.
读法：跳空保护在样本外对期望中性（廉价保险，保留）。滞涨止损在训练段让出部分收益（会截断趋势年份里慢热的赢家），但在测试段保持期望不变的同时把固定口径回撤从 −25.7% 压到 −18.7%，并让风险定仓口径的两年合计近乎翻倍（+9.0% → +17.4%，约合年化 +8.4%）——资金从死仓里回收再利用。按实盘真正运行的风险定仓口径，v2_gap_stall 是最优组合，故采纳为 v2.0 规格。

## 8. Risks and Reservations / 风险与保留意见

1. **Large drawdowns**: even after the v2 improvements, the out-of-sample flat-yardstick max drawdown is −18.7% (risk-sized: −10.9% on an exit-marked basis, which understates the true path). Choppy-market quarters (2025Q1 / 2026Q1 type) produce strings of losses; "stable" is only relative to trend-following strategies as a class.
   **回撤大**：即便经 v2 改进，样本外固定口径最大回撤仍有 −18.7%（风险定仓口径 −10.9% 为平仓计值、低估真实路径）。震荡市季度（如 2025Q1、2026Q1 型）会连续亏损，「稳」只是相对趋势类策略而言。
2. **Survivorship bias**: the universe is the list of names that are active and liquid in 2026, backtested from 2023; delisted and faded names are absent, so results are systematically optimistic.
   **幸存者偏差**：标的池是 2026 年的现存活跃名单，回测 2023 年起的历史，退市/衰落的名字不在池中，结果系统性偏乐观。
3. **Data basis**: IEX single-venue daily bars (not the consolidated tape); prices are split-adjusted only, not dividend-adjusted.
   **数据口径**：IEX 单一场所日线（非全市场合并行情）；价格仅做拆股调整、未做股息调整。
4. **Test-segment purity**: the test segment has now been looked at three times (variant selection, stop-width re-check, v2 arm comparison), so it is no longer an untouched out-of-sample. The only true out-of-sample is the forward running that started 2026-12-31.
   **测试段纯度**：测试段已被看过三轮（选变体、复核止损宽度、v2 三臂对比），已不是未触碰的样本外。真正的样本外只能来自 2026-12-31 起的前向运行。
5. **Return concentration**: trend-following profits concentrate in a few strong-trend quarters (e.g. 2026Q2); trendless years can be flat to slowly losing for long stretches. 2 of the 8 out-of-sample quarters were losing quarters.
   **收益集中**：趋势策略的利润集中在少数大趋势季度（如 2026Q2），无趋势年份可能长期平淡甚至阴亏；样本外 8 个季度中仍有 2 个亏损季度。
6. **Earnings blackout not yet live**: the Section 4 blackout is specified but the executor has no earnings calendar, so live entries are currently NOT earnings-screened, and the backtest never tested it. Wiring a calendar is a known follow-up; until then a position can be held through an earnings gap.
   **财报禁入尚未上线**：第 4 节的禁入只是规格，执行器暂无财报日历，实盘进场目前**不做**财报筛查，回测也未覆盖。接入日历是已知待办；在此之前持仓可能遭遇财报跳空。
7. **Risk-sim drawdown understatement**: the risk-sized simulation marks equity only when positions exit; intraday mark-to-market drawdowns will be deeper than the −10.9% figure.
   **风险模拟回撤低估**：风险定仓模拟只在平仓时计值权益，真实逐日盯市回撤会比 −10.9% 更深。
8. Backtests exclude financing costs, taxes, and real order-book impact; paper fills will deviate from the backtest assumption (open ± 2 bps).
   回测未计融资成本、税费与真实订单簿冲击；模拟盘成交价与回测假设（开盘价±2bps）会有偏差。

## 9. Forward Running and Acceptance / 前向运行与验收

- Method (decided 2026-12-30): real order placement on the Alpaca paper account by `swing_executor.py` — an evening scan after each close (signal exits as market-on-open orders; entries as limit-on-open orders capped at signal close + 1 × ATR) and a morning reconciliation (attach GTC stops to filled entries, book exits). The sleeve keeps its own $10,000 ledger inside the paper account; legacy paper positions are untouched.
  方式（2026-12-30 已定）：由 `swing_executor.py` 在 Alpaca 模拟盘真实下单——每晚收盘后扫描（信号出场挂次日开盘市价单；进场挂限价开盘单、限价 = 信号收盘 + 1 × ATR)，次晨对账（给已成交进场挂 GTC 止损、登记出场）。袖珍仓位在模拟账户内独立记 $10,000 账；存量模拟持仓不动。
- Launch: first live scan on the 2026-12-30 close, first orders at the **2026-12-31 open**.
  上线：2026-12-30 收盘后首次实盘扫描，首批订单对应 **2026-12-31 开盘**。
- Duration: at least one full quarter, and at least 30 completed trades before any conclusion.
  周期：至少一个完整季度，且累计成交 ≥ 30 笔再下结论。
- Acceptance criteria (all must hold to call this "a stably profitable model"):
  验收标准（同时满足才算「找到稳定挣钱的模型」）：
  - Forward expectancy per trade > 0, and at least half of the backtest out-of-sample expectancy (i.e. ≥ +1.0%/trade on the flat-yardstick basis, or ≥ +0.10R on the risk-sized basis);
    前向期望/笔 > 0，且不低于回测样本外期望的一半（固定口径 ≥ +1.0%/笔，或风险定仓口径 ≥ +0.10R);
  - Forward max drawdown no deeper than −30% (reference-equity basis);
    前向最大回撤不深于 −30%（参考资金口径）；
  - At least 50% of months profitable.
    盈利月份占比 ≥ 50%。
- If the criteria are not met, the model returns to research status for re-evaluation; no extra parameter tuning to force a pass (anti-overfitting discipline).
  不达标则回滚到研究状态重新评估，不靠追加调参硬凑（防过拟合纪律）。

## 10. File Index / 文件索引

- `swing_strategy.py` — this strategy's signal/trade generation (pure standard library; v2 adds gap protection and the stall stop, both default-off for v1 reproducibility)
  `swing_strategy.py` — 本策略信号/交易生成（纯标准库；v2 新增跳空保护与滞涨止损，默认关闭以保证 v1 可复现）
- `swing_backtest.py` — v1 backtest with train/test split reporting
  `swing_backtest.py` — v1 回测与训练/测试切分报告
- `swing_backtest_v2.py` — v2 backtest: three risk-layer arms, flat yardstick + risk-sized simulation
  `swing_backtest_v2.py` — v2 回测：风控层三臂对比，固定口径＋风险定仓模拟
- `swing_executor.py` — the forward executor (evening scan + morning reconciliation; paper account only)
  `swing_executor.py` — 前向执行器（晚间扫描＋早间对账；仅模拟盘）
- `test_swing.py` — standalone self-test (synthetic data, 11 checks)
  `test_swing.py` — 独立自测（合成数据，11 项）
- `FRAMEWORK.md` — the full research log (including the four-round falsification of the intraday version)
  `FRAMEWORK.md` — 完整研究日志（含日内版四轮证伪全过程）
- `strategy.py` / `backtest.py` — the falsified intraday version, archived only
  `strategy.py` / `backtest.py` — 已证伪的日内版，仅留档

## 11. Absorbed from Claude's Breakout Strategy — and What Was Not / 对 Claude 突破策略的吸收与取舍

Absorbed into v2.0 (each item tested or adopted as a risk rule):
吸收进 v2.0（每项或经回测验证、或作为风控规则采纳）：

- Risk-based position sizing (0.5% per trade, 20% position cap), total open-risk cap (3%), sector cap (2), and the account drawdown halt (−10%) → Section 6.
  风险定仓（单笔 0.5%、单仓上限 20%）、总持仓风险上限（3%）、板块上限（2 只）、账户回撤停开仓（−10%）→ 第 6 节。
- Gap-chase cancellation (skip entries gapping more than 1 × ATR) → Section 4; backtested expectancy-neutral, kept as insurance.
  跳空追单取消（跳空超 1 × ATR 不进场）→ 第 4 节；回测显示期望中性，作为保险保留。
- The stall-style time stop, adapted (10 days, gain < 1 × ATR) → Section 5; validated in the v2 round (test-segment drawdown −25.7% → −18.7% at equal expectancy).
  滞涨型时间止损（改造为 10 日、浮盈 < 1 × ATR）→ 第 5 节；v2 轮验证有效（测试段期望不变、回撤 −25.7% → −18.7%）。
- Earnings blackout → Section 4 as a specification (not yet wired; see Section 8 item 6).
  财报禁入 → 第 4 节规格（尚未接线；见第 8 节第 6 条）。
- Backtest-hygiene standards adopted for the NEXT validation round: point-in-time universe including delisted names, ≥ 8 years including the 2020 and 2022 bear markets, walk-forward splits, 2× cost stress test, dividend-adjusted data, and ablation gates (e.g. removing the MACD conditions must make results worse, otherwise delete them).
  回测卫生标准采纳为**下一轮**验证的规程：时点成分股（含退市）、≥ 8 年含 2020/2022 熊市、walk-forward 切分、2 倍成本压力测试、复权数据、消融门槛（如去掉 MACD 条件后表现必须变差，否则删掉该条件）。

Not absorbed, with reasons:
未吸收，附理由：

- The SPY + stock 200-day regime gates: our own B3 test showed the SPY gate harmful out of sample (−0.16%/trade vs +0.33% without it). Rejected on evidence, not on taste.
  SPY＋个股双 200 日均线门：本方 B3 实测该门在样本外有害（−0.16%/笔 vs 无门 +0.33%/笔）。凭证据拒绝，非凭偏好。
- The 2 × ATR stop: our train segment selected 1.5 × ATR and the test segment confirmed it no worse; a breakout entry might justify a wider stop, but that is a property of Claude's entry, not of this one.
  2 × ATR 止损：本方训练段选定 1.5 × ATR、测试段复核不差；更宽止损或许适合突破型进场，但那是对方进场方式的属性，不是本策略的。
- The squeeze-breakout entry itself (bandwidth compression + upper-band breakout): a different alpha hypothesis, not an add-on to this strategy. It stays queued as a separate variant to be backtested under the same train/test protocol; it is not merged into v2.0 untested.
  收口突破进场本身（带宽压缩＋上轨突破）：那是另一个 alpha 假设，不是本策略的插件。保留为待测变体，按同一训练/测试规程单独回测；未经验证不并入 v2.0。
