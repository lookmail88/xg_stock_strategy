# US Stock Medium/Short-Term Breakout Strategy (Bollinger Bands + MACD) / 美股中短期突破策略（布林通道 + MACD）

- Version: v0.2 (2026-12-29)
  版本：v0.2（2026-12-29）
- Status: awaiting backtest, unvalidated
  状态：待回测，未经验证
- Nature: a strategy hypothesis for backtesting; not investment advice
  性质：供回测的策略假设，不构成投资建议

## 1. Overview / 概述

| Item 项目 | Setting 设定 |
|---|---|
| Market 市场 | Highly liquid US stocks 高流动性美股 |
| Direction 方向 | Long only 只做多 |
| Timeframe 周期 | Daily bars, holding about 3–20 trading days 日线，持仓约 3–20 个交易日 |
| Core logic 核心逻辑 | Breakout upward after volatility compression, with MACD confirming direction 波动收缩后向上突破，用 MACD 确认方向 |
| Benchmark 基准 | SPY buy-and-hold (including dividends) SPY 买入持有（含分红） |

## 2. Universe / 股票池

- 30–50 highly liquid US stocks
  30–50 只高流动性美股
- In backtests, select stocks by the constituents and liquidity **of that time**, and include delisted stocks, to avoid survivorship bias
  回测时按**当时**的成分和流动性选股，并包含已退市股票，避免幸存者偏差

## 3. Indicator Definitions / 指标定义

All indicators use dividend- and split-adjusted daily data.
所有指标使用复权后的日线数据。

| Indicator 指标 | Definition 定义 |
|---|---|
| Bollinger mid band 布林中轨 | SMA(20) |
| Bollinger upper / lower bands 布林上轨 / 下轨 | Mid ± 2 × 20-day standard deviation 中轨 ± 2 × 20 日标准差 |
| Bandwidth 带宽 | (Upper − Lower) ÷ Mid (上轨 − 下轨) ÷ 中轨 |
| DIF | EMA(12) − EMA(26) |
| DEA | EMA(9) of DIF |
| MACD histogram MACD 柱 | DIF − DEA |
| ATR | ATR(14) |
| Long-term moving average 长期均线 | SMA(200) |

## 4. Entry Rules / 入场规则

Judged after the close on day T; **all** of the following must hold:
在 T 日收盘后判断，以下条件须**全部满足**：

1. SPY close > SPY's SMA(200) (**to be tested**, see Section 8)
   SPY 收盘价 > SPY 的 SMA(200)（**待验证**，见第 8 节）
2. The stock's close > the stock's SMA(200)
   个股收盘价 > 个股的 SMA(200)
3. Within the past 10 trading days, at least one day's bandwidth was in the lowest 20% of its last 126 days
   过去 10 个交易日内，至少一天的带宽处于其近 126 日的最低 20%
4. Close > Bollinger upper band
   收盘价 > 布林上轨
5. DIF > 0 and MACD histogram > 0
   DIF > 0，且 MACD 柱 > 0
6. No earnings announcement within the next 5 trading days
   未来 5 个交易日内没有财报

**Execution**: buy at the open on day T+1.
**执行**：T+1 日开盘买入。

**Abandon**: if the T+1 open is more than 1 × ATR above the T close, cancel the trade.
**放弃**：T+1 日开盘价比 T 日收盘价高出超过 1 × ATR 时，取消该笔交易。

**When signals exceed capacity**: rank by the last 126 days' return, highest first, and take signals until the position limit is reached.
**信号过多时**：按近 126 日涨幅从高到低选取，直到达到仓位上限。

## 5. Exit Rules / 离场规则

Exit when any condition triggers. ATR is fixed at its signal-day (day T) value.
任一条件触发即离场。ATR 固定使用信号日（T 日）的值。

| Type 类型 | Condition 条件 | Execution 执行 |
|---|---|---|
| Stop loss 止损 | Price touches entry − 2 × ATR 价格触及 入场价 − 2 × ATR | Intraday, via a broker-side GTC stop order 盘中，由券商端 GTC 止损单执行 |
| Trend over 趋势结束 | Close < Bollinger mid band 收盘价 < 布林中轨 | Sell at next day's open 次日开盘卖出 |
| Time stop 时间止损 | Held 10 trading days with unrealized gain < 1 × ATR 持有满 10 个交易日，浮盈 < 1 × ATR | Sell at next day's open 次日开盘卖出 |
| Earnings 财报 | The trading day before an earnings announcement 财报日前一个交易日 | Sell before that day's close 当日收盘前卖出 |

When SPY breaks below its SMA(200), only new entries stop; existing positions still exit per the table above.
SPY 跌破 SMA(200) 时只停止开新仓，已有持仓仍按上表离场。

## 6. Position Sizing and Risk / 仓位与风控

**Shares per trade** — the smaller of the following two, rounded down:
**单笔股数**，取以下两者中较小的，并向下取整：

- Risk limit: total capital × 0.5% ÷ (2 × ATR)
  风险限制：总资金 × 0.5% ÷ (2 × ATR)
- Position limit: total capital × 20% ÷ entry price
  仓位限制：总资金 × 20% ÷ 入场价

**Example**: capital $100,000, price $200, ATR $5
**示例**：资金 100,000 美元，股价 200 美元，ATR 5 美元

- Risk limit: 500 ÷ 10 = 50 shares
  风险限制：500 ÷ 10 = 50 股
- Position limit: 20,000 ÷ 200 = 100 shares
  仓位限制：20,000 ÷ 200 = 100 股
- Result: buy 50 shares, stop at $190, planned loss $500
  结果：买入 50 股，止损价 190 美元，计划亏损 500 美元

**Portfolio limits**
**组合限制**

- At most 6 positions at the same time
  最多同时持有 6 只
- At most 2 per sector
  同一板块不超过 2 只
- Total open risk no more than 3% of capital
  总持仓风险不超过总资金的 3%
- No leverage
  不使用杠杆
- If the account draws down 10% from its peak: stop opening new positions and review
  账户从高点回撤达到 10%：停止开新仓并复盘

## 7. Daily Workflow (Pacific Time) / 每日流程（太平洋时间）

| Time 时间 | Task 任务 |
|---|---|
| 14:30 | Update daily bars, compute indicators and signals, generate next-day orders 更新日线，计算指标和信号，生成次日订单 |
| Before 6:30 next day 次日 6:30 前 | Check earnings dates and pre-market gaps, submit orders 检查财报日期和盘前跳空，提交订单 |
| 6:45 | Verify fills, place or confirm GTC stop orders 核对成交，挂上或确认 GTC 止损单 |
| 12:45 | Close positions with earnings the next day 平掉次日有财报的持仓 |

Engineering requirements:
工程要求：

- Set the CronJob timezone to `America/New_York` (add 3 hours to the times above), skip market holidays, and handle early-close days
  CronJob 时区设为 `America/New_York`（以上时间各加 3 小时），跳过休市日，并处理提前收盘日
- Use unique `client_order_id`s to prevent duplicate orders on retries
  使用唯一的 `client_order_id`，防止重试时重复下单
- Reconcile positions and cash with the broker daily
  每日与券商核对持仓和资金
- Provide a one-click kill switch
  提供一键停机开关

## 8. Backtest Requirements / 回测要求

- Range: at least 8 years, including the 2020 and 2022 crashes
  区间：至少 8 年，包含 2020 年和 2022 年的大跌
- Data coverage is a precondition: before backtesting, record the source, feed, adjustment method, and first and last dates. The repo's existing swing backtest fetches Alpaca IEX daily bars from 2021-06 only, which does not meet the range above; if no longer history is available, label the results preliminary and do not use them to pass Section 9
  数据覆盖是前提：回测前先记录数据来源、行情源、复权方式和起止日期。仓库现有的波段回测只从 2021-06 起拉取 Alpaca IEX 日线，达不到上述区间；如果拿不到更长的历史，结果只能标为初步结果，不能用来通过第 9 节的门槛
- Indicator warmup: at least 200 trading days
  指标预热：至少 200 个交易日
- Costs: include commissions, spreads, and slippage, and stress-test with 2× costs
  成本：计入佣金、点差和滑点，并用 2 倍成本做压力测试
- Gaps: if the open is below the stop price, fill at the open, not at the stop price
  跳空：开盘价低于止损价时，按开盘价成交，不按止损价
- No lookahead: a day-T signal can only fill on day T+1 or later; earnings dates use point-in-time data as known then
  防前视：T 日信号只能在 T+1 日或之后成交；财报日期使用当时已知的数据
- Sample split: walk-forward; the final segment is tested only once
  样本划分：使用 walk-forward，最后一段数据只测试一次

**SPY filter test**
**SPY 过滤条件检验**

- Run the backtest with and without entry condition 1, all else unchanged. Decide on the training segment only, then confirm once on the final segment
  入场条件 1 开启和关闭各跑一遍，其余不变。只用训练段决定去留，再用最后一段确认一次
- Reason: in the Muse backtest (test segment), adding a SPY 200-day filter to its trend leg moved expectancy from +0.33% to −0.16% per trade. Its entry rules differ from this strategy, so this is a reason to test, not a conclusion
  原因：在 Muse 回测的测试段中，趋势腿加上 SPY 200 日均线过滤后，每笔期望从 +0.33% 变为 −0.16%。它的入场规则与本策略不同，所以这只是检验的理由，不是结论

**Comparison with the Muse strategy**
**与 Muse 策略对比**

- Use the same universe, dates, data, slippage, starting capital, and position sizing for both; also report each strategy under its own sizing rules
  两套策略使用相同的股票池、时间段、数据、滑点、起始资金和仓位口径；另外再各按自己的仓位规则报告一次
- Muse's published test result (+75.0% total, −25.7% max drawdown) is not an expected return: its universe has survivorship bias and its test segment has been looked at twice
  Muse 公布的测试段结果（合计 +75.0%，最大回撤 −25.7%）不能当作预期收益：它的股票池有幸存者偏差，测试段也已被看过两次

**Output**: CAGR, max drawdown, Sharpe, win rate, payoff ratio, average holding days, turnover, excess return vs SPY, and a per-trade ledger.
**输出**：CAGR、最大回撤、Sharpe、胜率、盈亏比、平均持仓天数、换手率、相对 SPY 的超额收益，以及逐笔交易明细。

## 9. Gates Before the Paper Account / 进入模拟盘的门槛

- [ ] Data coverage meets the Section 8 range
  数据覆盖达到第 8 节的区间要求
- [ ] The SPY filter has been tested and its use decided
  SPY 过滤条件已检验并确定去留
- [ ] At least 100 trades out of sample
  样本外至少 100 笔交易
- [ ] Still profitable out of sample after costs
  扣除成本后，样本外仍盈利
- [ ] Out-of-sample Sharpe above SPY buy-and-hold
  样本外 Sharpe 高于 SPY 买入持有
- [ ] Small parameter changes do not materially worsen results
  参数小幅变动后，结果没有明显恶化
- [ ] Removing the MACD conditions makes performance worse; otherwise delete the MACD conditions
  去掉 MACD 条件后表现变差；否则删除 MACD 条件

Run the paper account for at least 3 months, with signals and fills matching the backtest, before considering small-size live trading.
模拟盘至少运行 3 个月，信号和成交与回测一致后，再考虑小额实盘。

## 10. Parameters / 参数

```yaml
bollinger: { period: 20, std: 2.0 }
macd: { fast: 12, slow: 26, signal: 9 }
atr_period: 14
trend_sma: 200
market_filter: { symbol: SPY, sma: 200, enabled: true }  # to be tested on/off 待验证：开/关各测一次
squeeze: { lookback: 126, percentile: 20, recent_days: 10 }
entry:
  max_gap_atr: 1.0
  earnings_blackout_days: 5
  rank_by_return_days: 126
exit:
  stop_atr: 2.0
  time_stop_days: 10
  time_stop_min_gain_atr: 1.0
risk:
  per_trade: 0.005
  max_position: 0.20
  max_total_risk: 0.03
  max_positions: 6
  max_per_sector: 2
  max_drawdown_halt: 0.10
```

Suggested robustness ranges: Bollinger period 18–22, standard deviations 1.8–2.2, stop 1.5–2.5 × ATR, squeeze percentile 15–25.
稳健性测试的建议范围：布林周期 18–22，标准差 1.8–2.2，止损 1.5–2.5 × ATR，收口分位 15–25。

## 11. Known Risks / 已知风险

- Overnight gaps can jump past the stop price, so the actual loss can exceed the planned 0.5%
  隔夜跳空可能越过止损价，实际亏损会超过计划的 0.5%
- Breakout strategies usually have low win rates and depend on a few big winners; losing streaks of 5–8 trades are normal
  突破策略通常胜率不高，依赖少数大赢家，连亏 5–8 笔属于正常情况
- Bollinger Bands and MACD both derive from price; they are not two independent pieces of evidence
  布林通道和 MACD 都来自价格，不是两份独立证据
- These indicators are widely used; there may be no excess return
  指标使用广泛，未必有超额收益
- Stocks on the same theme are highly correlated, so positions may be less diversified than the count suggests
  同一主题的股票高度相关，持仓分散程度可能低于表面数量
- Short-term capital gains tax and wash sales affect after-tax returns
  短期资本利得税和 wash sale 会影响税后收益
