# MACD + Bollinger Bands Intraday Framework (Alpaca Paper Account) / MACD＋布林通道日内框架（Alpaca 模拟盘）

- Originated: 2026-12-29, on the user's instruction ("build an intraday trading framework based on MDAC and Bollinger Bands"; MDAC read as MACD, never corrected by the user).
  立项：2026-12-29 用户指令（「以 MDAC 和布林通道为基础的日间交易框架」；MDAC 按 MACD 理解，用户未纠正）。
- Universe selection: **no fixed universe** (changed by the user on 2026-12-29: "use whichever makes money") — a dynamic selection layer scores 41 highly liquid candidates each day on prior-day data (intraday range % × log10 dollar volume); names with range ≥ 1% and price ≥ $5 are taken, top 5 traded that day; no lookahead.
  选股：**无固定标的池**（2026-12-29 用户改定「哪个挣钱用哪个」）——动态筛选层：每天用前一日数据给 41 只高流动性候选打分（日内振幅% × log10 成交额），振幅 ≥1%、价 ≥$5 取前 5 只当日交易，无未来函数。
- Code: `strategy.py` (indicators + signals, pure stdlib), `backtest.py` (backtest on Alpaca IEX 5-minute data), `test_strategy.py` (synthetic-data self-test, all 11 checks pass). Local copy `~/workspace/alpaca-intraday/`, Mac copy `/Users/Shared/alpaca-intraday/` (keys are read only from the Mac-local env file; the code never touches plaintext keys).
  代码：`strategy.py`（指标＋信号，纯 stdlib）、`backtest.py`（Alpaca IEX 5 分钟数据回测）、`test_strategy.py`（合成数据自测，11 项全过）。本地 `~/workspace/alpaca-intraday/`，Mac 副本 `/Users/Shared/alpaca-intraday/`（钥匙只在 Mac 本地 env 读，代码不接触明文）。
- Playbook: Setup A mean reversion (dip below the lower band and reclaim + MACD histogram turning up, long; take profit at the mid band; 1×ATR stop); Setup B trend following (close above the mid band + MACD golden cross above the zero line + bandwidth expanding; exit below the mid band; 1.5×ATR stop). Long only; intraday only, never overnight (forced flat at 15:55 ET); portfolio layer: at most 3 concurrent positions, at most 6 entries per day, −2% day-loss circuit breaker (approximated as a post-hoc filter in backtests).
  打法：A 均值回归（跌破下轨收回＋MACD 柱拐头做多，中轨止盈，1×ATR 止损）；B 趋势跟随（站上中轨＋MACD 零轴上金叉＋带宽扩张，跌破中轨离场，1.5×ATR 止损）。只做多；日内不过夜（15:55 ET 强平）；组合层：同时 ≤3 仓、每日 ≤6 次进场、单日亏 2% 熔断（回测中为事后过滤近似）。

## v1 Backtest Results (run 2026-12-29; window 2026-11-04–12-29, 38 trading days; IEX data, 2 bps slippage per side, $2,000 notional per trade) / v1 回测结果（2026-12-29 跑，窗口 2026-11-04–12-29 共 38 个交易日，IEX 数据、每边 2bps 滑点、每笔 $2,000 名义）

- Overall: 154 trades, win rate 37.7%, payoff 1.19, expectancy **−0.116%/trade**, total −$358, max drawdown −3.86% (against $10K reference equity).
  全部：154 笔，胜率 37.7%，盈亏比 1.19，期望 **−0.116%/笔**，合计 −$358，最大回撤 −3.86%（以 $10K 参考净值）。
- Setup A reversion: 149 trades, expectancy −0.136%/trade — the main loss source; 91 stop-outs vs 56 target hits: the 1×ATR stop was too tight and the single-bar histogram confirmation too weak — catching falling knives.
  A 回归：149 笔，期望 −0.136%/笔——主要亏损源；91 次止损 vs 56 次达标，1×ATR 止损太紧、柱拐头 1 根确认太弱，接飞刀。
- Setup B trend: only 5 trades, expectancy +0.488%/trade, payoff 4.33 — sample far too small, direction reference only.
  B 趋势：仅 5 笔，期望 +0.488%/笔、盈亏比 4.33——样本太小，只作方向参考。
- Most selected: MU, AMD, MRVL, SQQQ, NVDA, TQQQ (high range, high volume, as the selection layer intends; SQQQ is an inverse ETF, so buying it expresses intraday bearish momentum).
  入选最多：MU、AMD、MRVL、SQQQ、NVDA、TQQQ（高振幅高成交，符合筛选设计；SQQQ 为反向 ETF，多头买入即表达日内看空动量）。
- Conclusion: **v1 does not launch** (per the pre-agreed discipline: a failed backtest gets tuned first, never shadow or live paper running).
  结论：**v1 不上线**（按既定纪律：回测不过先调参，不进影子/实盘模拟）。

## v2 Backtest Results (run 2026-12-29 evening, same 38-trading-day window; re-run after fixing a default-parameter pollution in the v1 baseline, matching the first run number for number — the pipeline is reproducible) / v2 回测结果（2026-12-29 晚跑，同一窗口 38 个交易日；v1 修复默认值污染后重跑，与首轮逐数一致，管线可复现）

| Variant 变体 | Trades 笔数 | Win rate 胜率 | Payoff 盈亏比 | Expectancy 期望/笔 | Total 合计 | Max DD 最大回撤 |
|---|---|---|---|---|---|---|
| v1 baseline v1 基线 | 154 | 37.7% | 1.19 | −0.116% | −$358 | −3.86% |
| v2a hist-2 confirmation + 1.5ATR stop + no-falling-knife + daily cap v2a 柱2根确认＋止损1.5ATR＋不接飞刀＋每日上限 | 143 | 42.7% | 0.68 | −0.256% | −$732 | −8.10% |
| **v2b %B≥0.2 confirmation + 1.5ATR stop + no-falling-knife + daily cap v2b %B≥0.2确认＋止损1.5ATR＋不接飞刀＋每日上限** | 129 | **53.5%** | 0.72 | **−0.067%** | −$172 | −3.69% |
| v2a 15-minute version v2a 15 分钟版 | 17 | 35.3% | 0.81 | −0.349% | −$119 | −1.54% |

- v2b's %B confirmation lifted Setup A's win rate from 37.6% to 52.8% (the entry problem was largely fixed), yet it still lost money: the average win of +0.54% is capped by the mid-band target while the average loss of −0.83% eats the full 1.5×ATR stop — payoff 0.65 vs the 0.89 breakeven needed. **What remained broken was the exit structure, not the entries.**
  v2b 的 %B 确认把 A 胜率从 37.6% 拉到 52.8%（进场问题基本解决），但仍亏：均赢 +0.54% 被中轨止盈封顶，均亏 −0.83% 吃满 1.5×ATR 止损，盈亏比 0.65＜保本线 0.89——**剩下的病在出场结构，不在进场**。
- v2a was worse (later entries + wider stops = smaller wins, bigger losses); that direction is abandoned. The 15-minute version had too few trades and was negative; abandoned.
  v2a 更差（进场更晚＋止损更宽＝赢得少亏得多），此方向弃；15 分钟版样本太少且负，弃。
- Setup B trend was positive in every variant (5–6 trades, +0.49 to +0.79%/trade, payoff 2.9–4.3), but the sample is too small — direction noted only.
  B 趋势在所有变体里都为正（5–6 笔，+0.49~0.79%/笔，盈亏比 2.9–4.3），样本太小，只记方向。
- Note: in the first v2 run, the strategy default `a_touch_lookback=10` silently polluted the "v1" baseline (332 fake trades). The default was fixed and everything re-run; results counted only after v1 reproduced the original run number for number.
  注：v2 首跑时 strategy 默认参数 a_touch_lookback=10 污染了「v1」基线（332 笔假数），已修复默认值并重跑，v1 与首轮逐数一致后才作数。

## v3 Backtest Results (run 2026-12-29 night, same window; the v2b baseline reproduced number for number) / v3 回测结果（2026-12-29 夜跑，同一窗口；v2b 基线逐数复现）

| Variant 变体 | Trades 笔数 | Win rate 胜率 | Payoff 盈亏比 | Expectancy 期望/笔 | Total 合计 | Max DD 最大回撤 |
|---|---|---|---|---|---|---|
| v2b baseline v2b 基线 | 129 | 53.5% | 0.72 | −0.067% | −$172 | −3.69% |
| v3a two-stage exit v3a 两段出场 | 129 | 51.9% | 0.75 | −0.074% | −$190 | −3.79% |
| v3b structure stop v3b 结构止损 | 130 | 53.1% | 0.71 | −0.081% | −$210 | −4.45% |
| v3c both combined v3c 两者合一 | 130 | 53.1% | 0.71 | −0.080% | −$209 | −4.66% |

- Why v3a failed is clear in the exit detail: "two-stage + breakeven stop" fired 50 times while the upper band was reached only 11 times — most bounces die at the mid band, so the second half has no continuation to harvest, only breakeven-level churn (slightly negative after slippage) while occupying a position slot. **The mid band is the natural end of this kind of bounce.**
  v3a 失败原因清楚：出场明细里「两段＋保本止损」50 次、上轨达标仅 11 次——反弹到中轨后多数就熄火，第二段没有延续可吃，只剩保本位来回磨（扣滑点后微亏）并占仓位。**中轨就是这类反弹的天然终点**。
- v3b's structure stop was on average wider than 1.5×ATR (avg loss −0.85% vs −0.82%) with no win-rate improvement — stop placement is not the lever either.
  v3b 结构止损平均比 1.5×ATR 更宽，均亏 −0.85% vs −0.82%，胜率无改善——止损位置也不是杠杆。
- Three-round conclusion: Setup A's gross edge (the bounce from the lower band to the mid band) is roughly eaten by slippage plus the tail of failed bounces. Entry confirmation can move the win rate a lot (37.6% → 52.8%), but expectancy stayed stuck between −0.07% and −0.14%/trade across every A variant. **Continuing to tune A on the same 38 days would be overfitting. Stop.**
  三轮结论：A 的「下轨反弹到中轨」毛边际大致被滑点＋失败反弹的尾部吃掉；进场确认能搬动胜率（37.6%→52.8%），但期望值在所有 A 变体里都卡在 −0.07~−0.14%/笔。**同一 38 天窗口继续调 A ＝过拟合，停。**
- Setup B trend was the only component positive in every round (5–6 trades, +0.49 to +0.79%/trade, payoff 2.9–4.3), but the sample is far too small; and because all tuning shared one window, even v2b's −0.067% is likely optimistic out of sample.
  B 趋势是唯一每轮都为正的部件（5–6 笔，+0.49~0.79%/笔，盈亏比 2.9–4.3），但样本太小；且所有调参共用同一窗口，连 v2b 的 −0.067% 对样本外都偏乐观。

## Swing Redesign — Medium/Short-Term (late 2026-12-29, the user directed: "change approach — medium/short-term trading, no more intraday") / 中短期波段改版（2026-12-29 深夜，用户定「换思路，改为中短期交易，不再日间」）

Daily BB(20,2) + MACD, with a strict split — train 2023–2024, test 2025–2026 (`swing_strategy.py` / `swing_backtest.py`; self-test, all 7 checks pass). Out-of-sample (TEST) results:
日线 BB(20,2)＋MACD，训练段 2023–2024、测试段 2025–2026 严格切分（`swing_strategy.py` / `swing_backtest.py`，自测 7 项全过）。样本外（TEST）结果：

| Variant 变体 | Trades 笔数 | Expectancy 期望/笔 | 2-yr total 两年合计（$2K/trade 笔、$10K ref 参考） | Max DD 最大回撤 | Positive quarters 盈利季度 |
|---|---|---|---|---|---|
| A1 reversion (reclaim) A1 回归（reclaim) | 154 | +0.247% | +7.6% | −17.8% | 3/8 |
| A2 reversion (%B) A2 回归（%B) | 199 | −0.774% | −30.8% | −42.4% | 2/8 |
| B1 trend B1 趋势 | 241 | +0.332% | +16.0% | −32.7% | 5/8 |
| **B2 trend + DIF>0 B2 趋势＋DIF>0** | 177 | **+1.962%** | **+69.5%** | −29.1% | 6/8 |
| B3 = B1 + SPY regime gate B3 B1＋SPY 均线门 | 223 | −0.160% | −7.2% | −30.1% | 4/8 |
| A2 + B1 combined A2＋B1 组合 | 301 | +0.159% | +9.5% | −32.6% | 3/8 |

- **Candidate model = daily trend following (the B2 family)**: enter on a mid-band cross-up (within a 3-day window) + DIF > DEA + DIF > 0; exit on a close back below the mid band or a death cross; the train segment is also positive (+2.60%/trade, drawdown only −8.8%). Daily reversion (A) fails too (A2 lost heavily out of sample), and combining only dilutes B — **the swing version keeps the trend leg only**. The SPY regime gate was harmful (it filtered out the best recovery entries) and is dropped.
  **候选模型 = 日线趋势跟随（B2 系）**：中轨上穿（3 日窗内）＋DIF>DEA＋DIF>0 才进场；跌回中轨/死叉出场；训练段同样为正（+2.60%/笔、回撤仅 −8.8%）。A 回归在日线也不成立（A2 样本外大亏），组合只会稀释 B——**波段版只留趋势腿**。SPY 均线门反而有害（滤掉了复苏段最好的进场），弃。
- Risk refinement (parameters chosen on the train segment, test segment looked at once): tightening the stop from 2.0 to 1.5×ATR (B2c) gave test expectancy +1.995%/trade, total +75.0%, drawdown −25.7%, quarters 6/8 — no metric worse than B2, so 1.5×ATR is adopted. Cutting max concurrent positions from 5 to 3 was rejected: drawdown did not improve (−27.6%), total return halved, quarters worsened — the drawdown comes from market-wide chop, not single-name concentration.
  风险细化（按训练段选参、测试段只看一次）：止损 2.0→1.5×ATR（B2c）测试段期望 +1.995%/笔、合计 +75.0%、回撤 −25.7%、季度 6/8，各指标不差于 B2 → 采 1.5×ATR。同时持仓 5→3 不采：回撤没降（−27.6%）、总收益腰斩、季度转差——回撤来自市场性震荡而非单名集中。
- **Reservations (why this is still a "candidate", not "proven")**: (1) max drawdown around −26%; choppy quarters (2025Q1 / 2026Q1 type) lose in strings, so "stable" is relative; (2) the universe is 2026's list of surviving winners backtested from 2023 — survivorship bias makes results optimistic; (3) IEX daily bars, split-adjusted only (dividends excluded); (4) the test segment was looked at twice (variant selection + stop width), so its purity is discounted. The true out-of-sample is the forward (paper) running ahead.
  **保留意见（为什么这仍只是「候选」不是「已证明」）**：① 最大回撤 −26% 量级，震荡季度（2025Q1、2026Q1 型）会连亏，「稳」是相对的；② 标的池是 2026 年的现存赢家名单回测 2023 年起，有幸存者偏差，结果偏乐观；③ IEX 日线、仅拆股调整（未计股息）；④ 测试段被看了两轮（选变体＋选止损），纯度打折。真正的样本外是接下来的实盘（模拟）前向运行。
- Next step, awaiting the user's decision: shadow-run for one quarter (virtual $10K ledger, folded into the daily report) / place real orders on the paper account / stop at the backtest.
  下一步待用户定：影子运行一个季度（虚拟 $10K 记账、并入日报）／模拟盘真下单／停在回测。

## Setup B Trend Deep-Dive (2026-12-29 night; the user picked "B trend following" and set the goal: "find a stably profitable model; around 5% is fine") / B 趋势专项（2026-12-29 夜，用户选「B 趋势跟随」并定目标「找到稳定挣钱的模型，收益 5% 左右可以」）

Window extended to 127 trading days (2026-06-30–12-29), selection widened to the top 8 per day, Setup A disabled, B only; split into a never-tuned segment (entries before 11-04) vs the tuning window, with per-month stability:
窗口拉到 127 个交易日（2026-06-30–12-29）、选股放宽到每日前 8、A 关闭、只测 B，并切分「未调参段（<11-04）/ 调参窗口段」与逐月稳定性：

| Variant 变体 | Trades 笔数 | Win rate 胜率 | Payoff 盈亏比 | Expectancy 期望/笔 | Never-tuned expectancy 未调参段期望 | Positive months 盈利月份 |
|---|---|---|---|---|---|---|
| b1 original B (bandwidth expansion) b1 原始 B（带宽扩张） | 116 | 27.6% | 2.35 | −0.038% | −0.056% | 3/7 |
| b2 bandwidth condition removed b2 去带宽条件 | 307 | 27.4% | 2.25 | −0.051% | −0.084% | 2/7 |
| b3 entry window 3 bars b3 进场窗 3 根 | 579 | 28.5% | 1.74 | −0.123% | −0.147% | 0/7 |
| b4 DIF>0 also removed b4 再去 DIF>0 | 717 | 27.2% | 1.86 | −0.133% | −0.138% | 0/7 |
| b5 2×ATR stop + relaxed holding b5 止损 2ATR＋持仓放宽 | 576 | 30.2% | 1.60 | −0.129% | −0.151% | 0/7 |

- **The earlier B profits of +0.49 to +0.79%/trade were a 5–6 trade small-sample mirage**: at 116 trades, b1's expectancy is −0.038%, and the never-tuned segment is negative too. Every relaxation made it monotonically worse: on 5-minute bars, roughly 72% of mid-band crosses are false breakouts; a 27.6% win rate needs a payoff of at least 2.62 to break even, and the best version reached only 2.35.
  **此前 B 的 +0.49~0.79%/笔是 5–6 笔的小样本假象**；116 笔下 b1 期望 −0.038%，未调参段同样为负。条件越放宽越差（单调恶化）：中轨穿越在 5 分钟线上 ~72% 是假突破，胜率 27.6% 需要盈亏比 ≥2.62 才保本，最好的一版只有 2.35。
- Index-universe recheck (SPY/QQQ/IWM/DIA/TQQQ, 127 days): A (v2b) expectancy −0.058% over 277 trades; B (b1) win rate only 14.9%, expectancy −0.089%, both segments negative. Changing the universe does not change the conclusion.
  指数池复核（SPY/QQQ/IWM/DIA/TQQQ，127 天）：A（v2b）277 笔期望 −0.058%；B（b1）47 笔胜率仅 14.9%、期望 −0.089%，两段皆负。换池不改变结论。
- **Overall conclusion: the 5-minute BB + MACD intraday design (both the A reversion leg and the B trend leg) has no stable edge in this implementation — four rounds of evidence agree. Verdict: falsified; it will not launch, not even in shadow mode.** Root cause: at this frequency, indicator events are dominated by noise, and the gross edge is smaller than slippage plus the failed-signal tail.
  **总结论：5 分钟 BB＋MACD 日内（A 回归＋B 趋势）在本实现下没有稳定边际，四轮证据一致，判定证伪，不上线、不影子。**病根：该频率下指标事件被噪音主导，毛边际小于滑点＋失败尾部。
- Remaining candidate directions (awaiting the user's decision): (1) the same indicators on daily bars as swing trades (holds of days) with 3 years of data and a train/test split — a completely different noise/cost regime and the classic habitat of these indicators, but a departure from the original "intraday" spec; (2) a different model family; (3) stop here and archive.
  剩余候选方向（待用户定）：① 同指标改日线波段（持仓数日）＋3 年数据＋训练/测试切分——噪音与成本结构完全不同，是这组指标的经典栖息地，但偏离原「日内」规格；② 换模型族；③ 就此打住留档。

---

## 2026-12-30 — v2.0: absorbing Claude's risk layer, re-backtest, and paper launch / v2.0：吸收 Claude 风控层、复测与模拟盘上线

- The user uploaded Claude's swing breakout strategy (Bollinger squeeze + upper-band breakout, v0.1, unvalidated) and asked for an assessment, then instructed: absorb what is worth absorbing, update the strategy, run it once, and if it is good, use it from tomorrow's open.
  用户上传 Claude 的波段突破策略（布林收口＋上轨突破，v0.1，未验证）让助手评估，随后指示：值得参考的就吸收、更新策略、按新策略跑一次，好就明天开盘用。
- Absorbed (see the strategy document Section 11 for the full list and the rejections): risk-based sizing (0.5%/trade, 20% cap), total open-risk cap 3%, sector cap 2, drawdown halt −10%, gap-chase protection (1 × ATR), stall stop (10 days, gain < 1 × ATR), earnings blackout (spec only — no calendar in this pipeline), and Claude's backtest-hygiene standards as the protocol for the next validation round. Not absorbed: the 200-day regime gates (our B3 evidence says harmful) and the 2 × ATR stop (train segment chose 1.5 ×). The squeeze-breakout entry stays queued as a separate untested variant.
  吸收清单（全文与拒绝理由见策略文档第 11 节）：风险定仓（单笔 0.5%、单仓上限 20%）、总风险上限 3%、板块上限 2、回撤 −10% 停开仓、跳空保护（1 × ATR)、滞涨止损（10 日、浮盈 < 1 × ATR)、财报禁入（仅规格——本流水线无财报日历），以及 Claude 的回测卫生标准（列为下一轮验证规程）。未吸收：200 日均线门（本方 B3 证据为有害）、2 × ATR 止损（训练段选定 1.5 ×)。收口突破进场保留为单独的待测变体。
- Implementation: `swing_strategy.py` gained `b_max_gap_atr` and `b_stall_days`/`b_stall_min_gain_atr` (both default-off; v1 reproduction verified bit-for-bit in this run) plus `atr_entry`/`stop_dist` trade fields; `test_swing.py` grew from 7 to 11 checks, all passing; new `swing_backtest_v2.py` runs the three arms on both the flat yardstick and the risk-sized simulation.
  实现：`swing_strategy.py` 新增 `b_max_gap_atr` 与 `b_stall_days`/`b_stall_min_gain_atr`（均默认关闭；本轮 v1 数字逐项精确复现）及交易字段 `atr_entry`/`stop_dist`；`test_swing.py` 从 7 项扩到 11 项、全过；新 `swing_backtest_v2.py` 跑三臂 × 固定口径/风险定仓双口径。
- Results (TEST 2025–2026): gap protection is expectancy-neutral (+2.01% vs +2.00%/trade flat) — kept as insurance. The stall arm (v2_gap_stall) holds expectancy (+1.98%/trade flat) while cutting flat max drawdown −25.7% → −18.7%, and under the risk-sized simulation it is the best arm: +17.4% over two years (≈ +8.4%/yr), expectancy +0.19R, max drawdown −10.9% (exit-marked basis, understated), vs the base arm's +9.0% / +0.11R / −11.8%. Train segment prefers the base arm (stall truncates slow winners in trending years) — the known cost of the insurance. Verdict against the pre-committed criteria: pass. v2_gap_stall adopted as strategy v2.0.
  结果（测试段 2025–2026）：跳空保护期望中性（固定口径 +2.01% vs +2.00%/笔）——作保险保留。滞涨臂（v2_gap_stall）期望不降（+1.98%/笔），固定口径回撤 −25.7% → −18.7%；风险定仓模拟下为三臂最优：两年 +17.4%（约年化 +8.4%）、期望 +0.19R、回撤 −10.9%（平仓计值、低估），基线臂为 +9.0% / +0.11R / −11.8%。训练段偏好基线臂（滞涨止损截断趋势年份的慢热赢家）——保险的已知代价。按预先定下的标准判定：通过。v2_gap_stall 采纳为策略 v2.0。
- Launch (user-approved): `swing_executor.py` runs the strategy on the Alpaca paper account — evening scan after each close (entries as limit-on-open orders capped at signal close + 1 × ATR; signal exits as market-on-open), morning reconciliation (GTC stops at entry − 1.5 × ATR, exit booking, 5-day cooldown). The sleeve keeps its own $10,000 ledger; legacy paper positions (TSLA/MU/TQQQ/SPY) are never traded, and symbols held outside the sleeve are skipped. New notionals are capped by the account's actual free cash (≈ $2,303 at launch), so initial concurrency will run below the 5-position design until cash frees up. A dry run on the 2026-12-29 close produced one sane hypothetical entry (IONQ). First live scan: 2026-12-30 close; first orders: 2026-12-31 open. Cron: `muse-swing-evening-scan` (weekdays 13:35 PT) and `muse-swing-morning-reconcile` (weekdays 06:45 PT). Kill switch: `enabled=false` in the executor's state file.
  上线（用户批准）：`swing_executor.py` 在 Alpaca 模拟盘运行本策略——晚间收盘后扫描（进场挂限价开盘单、限价封顶信号收盘 + 1 × ATR；信号出场挂开盘市价单），早间对账（挂 GTC 止损 = 进场价 − 1.5 × ATR、登记出场、5 日冷却）。袖珍仓位独立记 $10,000 账；存量模拟持仓（TSLA/MU/TQQQ/SPY）永不触碰，袖珍外持有的标的直接跳过。新仓名义金额受账户实际可用现金封顶（上线时约 $2,303)，故初期并发将低于 5 仓设计、待现金释放。一轮 dry run（2026-12-29 收盘数据）产出一个合理的假设进场（IONQ)。首次实盘扫描：2026-12-30 收盘后；首批订单：2026-12-31 开盘。定时任务：`muse-swing-evening-scan`（工作日 13:35 PT）与 `muse-swing-morning-reconcile`（工作日 06:45 PT）。停机开关：执行器状态文件里的 `enabled=false`。
- Known gap carried forward: the earnings blackout is specified but not wired (no earnings calendar), so live entries are not earnings-screened yet; forward acceptance criteria are in the strategy document Section 9 (≥ 1 quarter, ≥ 30 trades, expectancy and drawdown gates).
  遗留缺口：财报禁入已写入规格但未接线（无财报日历），实盘进场暂不做财报筛查；前向验收标准见策略文档第 9 节（≥ 1 个季度、≥ 30 笔、期望与回撤门槛）。
