# Medium/Short-Term Swing Trading Strategy (Daily Trend Following) / 中短期波段交易策略（日线趋势跟随）

- Version: v1.0 candidate, finalized 2026-12-29
  版本：v1.0 候选版，2026-12-29 定稿
- Status: passed the historical out-of-sample backtest screen; **not yet validated by forward running**; for the Alpaca paper account only, no real-money account involved
  状态：已通过历史样本外回测筛选，**尚未前向运行验证**；仅用于 Alpaca 模拟盘，不涉及真实账户
- Implementation: `swing_strategy.py` (signals and trade generation), `swing_backtest.py` (backtest); self-test `test_swing.py`, all 7 checks pass
  代码实现：`swing_strategy.py`（信号与交易生成）、`swing_backtest.py`（回测），自测 `test_swing.py` 7 项全过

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
5. One open position per symbol at a time; after an exit, a 5-trading-day cooldown applies before the same symbol can be entered again.
   同一标的同时只持一仓；离场后冷却 5 个交易日才可再次进场。

## 5. Exit Rules / 出场规则

- **Trend break (signal exit, sell at next day's open)**: close back below the mid band, or a MACD death cross (DIF crosses below DEA).
  **趋势破坏（信号出场，次日开盘卖出）**：收盘跌回中轨下方，或 MACD 死叉（DIF 下穿 DEA）。
- **Stop loss (fills intraday at the stop price; a gap through the stop fills at the open)**: entry price − 1.5 × ATR(14), using the signal day's ATR, fixed at entry.
  **止损（盘中触发，按止损价成交；跳空越过止损则按开盘价）**：进场价 − 1.5 × ATR(14)（以信号日 ATR 计，进场时固定）。
- **Time stop**: if none of the above triggers within 40 trading days, sell at the next day's open.
  **时间止损**：持有满 40 个交易日仍未触发以上条件，次日开盘卖出。
- In backtests, positions still open at the end of the data are force-closed at the last close for accounting (not applicable live).
  回测中数据末尾未平仓头寸按最后收盘价强制平仓记账（实盘不适用）。

## 6. Position and Portfolio Rules / 仓位与组合规则

- Backtest accounting yardstick: flat $2,000 notional per trade against $10,000 reference equity (a yardstick only; live sizing is to be set before forward running).
  回测记账口径：每笔固定名义金额 $2,000，参考资金 $10,000（仅为统一标尺；实盘仓位规则在前向运行前另定）。
- At most 5 concurrent positions; at most 2 new entries per day.
  同时持仓 ≤ 5 只；每日新进场 ≤ 2 只。
- Long only; no intraday-flat requirement (a swing strategy — positions are held overnight by design, for days to weeks).
  只做多；不隔夜限制（波段策略，本就持仓过夜，持有期数日至数周）。

## 7. Backtest Evidence / 回测证据

Protocol: Alpaca IEX daily bars (pulled from 2021-06 to warm up indicators); the **train segment 2023-01-01–2024-12-31** was used to select variants and parameters, the **test segment 2025-01-01–2026-12-29** is out of sample; the stop width (1.5 vs 2.0 ATR) was chosen on the train segment and re-checked once on the test segment. Slippage 2 bps per side throughout.
协议：数据为 Alpaca IEX 日线（2021-06 起拉取预热指标）；**训练段 2023-01-01–2024-12-31** 用于选变体与参数，**测试段 2025-01-01–2026-12-29** 为样本外；止损宽度（1.5 vs 2.0 ATR）按训练段选定后在测试段复核过一次。每笔计 2bps/边滑点。

### Candidate model (B2c: trend leg + DIF>0 + 1.5×ATR stop) / 候选模型（B2c：趋势腿＋DIF>0＋止损 1.5×ATR）

| Segment 段 | Trades 笔数 | Win rate 胜率 | Avg win 均赢 | Avg loss 均亏 | Payoff 盈亏比 | Expectancy 期望/笔 | Total 合计（对 $10K 参考） | Max DD 最大回撤 | Positive quarters 盈利季度 |
|---|---|---|---|---|---|---|---|---|---|
| Train 训练 2023–24 | 161 | 49.7% | +9.76% | −3.74% | 2.61 | **+2.97%** | +95.7% | −8.1% | — |
| Test 测试 2025–26 (out-of-sample 样本外） | 188 | 34.6% | +14.41% | −4.57% | 3.16 | **+2.00%** | **+75.0%** | −25.7% | 6/8 |

The test-segment total of +75.0% is a two-year cumulative figure under the backtest yardstick ($2,000/trade, max 5 concurrent), roughly +32% annualized — far above the "around 5%" target magnitude. Read Section 8 before drawing conclusions.
测试段合计 +75% 为两年累计（$2,000/笔、最多 5 仓的记账口径），约合年化 +32%；远超「5% 左右」的目标量级——但请先读第 8 节保留意见。

### Variants rejected in the same round (test segment) / 同轮被淘汰的变体（测试段）

| Variant 变体 | Expectancy 期望/笔 | Total 合计 | Max DD 最大回撤 | Verdict 结论 |
|---|---|---|---|---|
| Trend leg without DIF>0 (B1) 趋势腿不加 DIF>0（B1） | +0.33% | +16.0% | −32.7% | Edge too thin 边际太薄，弃 |
| Trend leg + SPY regime gate (B3) 趋势腿＋SPY 均线门（B3） | −0.16% | −7.2% | −30.1% | Gate is harmful 均线门有害，弃 |
| Mean reversion, reclaim (A1) 均值回归 reclaim（A1） | +0.25% | +7.6% | −17.8% | Weak and unstable 弱且不稳，弃 |
| Mean reversion, %B confirm (A2) 均值回归 %B 确认（A2） | −0.77% | −30.8% | −42.4% | Falsified 证伪，弃 |
| A2 + B1 combined A2＋B1 组合 | +0.16% | +9.5% | −32.6% | Combination only dilutes 组合只稀释，弃 |
| Trend leg + max 3 concurrent 趋势腿＋同时持仓上限 3 | +1.40% | +33.1% | −27.6% | DD not reduced, return halved 回撤未降、收益腰斩，不采 |

## 8. Risks and Reservations (Why This Is Still Only a "Candidate") / 风险与保留意见（为什么它还只是「候选」）

1. **Large drawdowns**: the out-of-sample max drawdown is −25.7%. Choppy-market quarters (2025Q1 / 2026Q1 type) produce strings of losses; "stable" is only relative to trend-following strategies as a class.
   **回撤大**：样本外最大回撤 −25.7%。震荡市季度（如 2025Q1、2026Q1 型）会连续亏损，「稳」只是相对趋势类策略而言。
2. **Survivorship bias**: the universe is the list of names that are active and liquid in 2026, backtested from 2023; delisted and faded names are absent, so results are systematically optimistic.
   **幸存者偏差**：标的池是 2026 年的现存活跃名单，回测 2023 年起的历史，退市/衰落的名字不在池中，结果系统性偏乐观。
3. **Data basis**: IEX single-venue daily bars (not the consolidated tape); prices are split-adjusted only, not dividend-adjusted.
   **数据口径**：IEX 单一场所日线（非全市场合并行情）；价格仅做拆股调整、未做股息调整。
4. **Test-segment purity**: the test segment has now been looked at twice (variant selection, stop-width re-check), so it is no longer a fully untouched out-of-sample. The only true out-of-sample is forward running from here on.
   **测试段纯度**：测试段被看过两轮（选变体、复核止损宽度），已不是完全未触碰的样本外。真正的样本外只能来自今后的前向运行。
5. **Return concentration**: trend-following profits concentrate in a few strong-trend quarters (e.g. 2026Q2); trendless years can be flat to slowly losing for long stretches. 2 of the 8 out-of-sample quarters were losing quarters.
   **收益集中**：趋势策略的利润集中在少数大趋势季度（如 2026Q2），无趋势年份可能长期平淡甚至阴亏；样本外 8 个季度中仍有 2 个亏损季度。
6. Backtests exclude financing costs, taxes, and real order-book impact; paper fills will deviate from the backtest assumption (open ± 2 bps).
   回测未计融资成本、税费与真实订单簿冲击；模拟盘成交价与回测假设（开盘价±2bps）会有偏差。

## 9. Forward Running and Acceptance (To Be Started) / 前向运行与验收（待启动）

- Method, one of two (to be decided): shadow running (a virtual $10K sleeve with its own ledger, reported inside the daily paper-account report) or real order placement on the paper account.
  方式二选一（待定）：影子运行（虚拟 $10K 独立记账、结果并入每日模拟盘日报）或模拟盘真实下单。
- Duration: at least one full quarter, and at least 30 completed trades before any conclusion.
  周期：至少一个完整季度，且累计成交 ≥ 30 笔再下结论。
- Acceptance criteria (all must hold to call this "a stably profitable model"):
  验收标准（同时满足才算「找到稳定挣钱的模型」）：
  - Forward expectancy per trade > 0, and at least half of the backtest out-of-sample expectancy (i.e. ≥ +1.0%/trade);
    前向期望/笔 > 0，且不低于回测样本外期望的一半（即 ≥ +1.0%/笔）；
  - Forward max drawdown no deeper than −30% (reference-equity basis);
    前向最大回撤不深于 −30%（参考资金口径）；
  - At least 50% of months profitable.
    盈利月份占比 ≥ 50%。
- If the criteria are not met, the model returns to research status for re-evaluation; no extra parameter tuning to force a pass (anti-overfitting discipline).
  不达标则回滚到研究状态重新评估，不靠追加调参硬凑（防过拟合纪律）。

## 10. File Index / 文件索引

- `swing_strategy.py` — this strategy's signal/trade generation (pure standard library)
  `swing_strategy.py` — 本策略信号/交易生成（纯标准库）
- `swing_backtest.py` — backtest with train/test split reporting
  `swing_backtest.py` — 回测与训练/测试切分报告
- `test_swing.py` — standalone self-test (synthetic data, 7 checks)
  `test_swing.py` — 独立自测（合成数据，7 项）
- `FRAMEWORK.md` — the full research log (including the four-round falsification of the intraday version)
  `FRAMEWORK.md` — 完整研究日志（含日内版四轮证伪全过程）
- `strategy.py` / `backtest.py` — the falsified intraday version, archived only
  `strategy.py` / `backtest.py` — 已证伪的日内版，仅留档
