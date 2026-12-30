# xg_stock_strategy

Medium/short-term swing trading strategy: daily-bar Bollinger Bands (BB 20, 2σ) + MACD trend following, long only, positions held for days to weeks.
中短期波段交易策略：日线级别的布林通道（BB 20, 2σ）＋ MACD 趋势跟随，只做多，持仓数日至数周。

**Full strategy document (rules, parameters, backtest evidence, reservations): [Muse中短期波段交易策略.md](Muse中短期波段交易策略.md)**
**策略全文（规则、参数、回测证据、保留意见）：[Muse中短期波段交易策略.md](Muse中短期波段交易策略.md)**

Also included for reference: [claude中短期波段交易策略.md](claude中短期波段交易策略.md) — a Bollinger-squeeze breakout strategy written by Claude (v0.1, an unvalidated hypothesis, but with stricter backtest and risk standards worth borrowing).
另附参考：[claude中短期波段交易策略.md](claude中短期波段交易策略.md)——Claude 写的布林带收口突破策略（v0.1，未经验证的假设，但其回测与风控标准更严，值得借鉴）。

## The Rules in One Sentence / 一句话规则

Close crosses above the Bollinger mid band (within 3 days) + DIF > DEA + DIF > 0 → buy at the next open; close back below the mid band or a MACD death cross → sell at the next open; stop at 1.5×ATR(14), max hold 40 trading days; at most 5 concurrent positions, at most 2 new entries per day.
收盘上穿布林中轨（3 日内）＋ DIF > DEA ＋ DIF > 0 → 次日开盘买入；跌回中轨或 MACD 死叉 → 次日开盘卖出；止损 1.5×ATR(14)，最长持有 40 个交易日；同时持仓 ≤ 5 只，每日新进场 ≤ 2 只。

## Backtest Summary (Alpaca IEX daily bars, 2 bps/side slippage, $2,000/trade against $10K reference equity) / 回测摘要（Alpaca IEX 日线，2bps/边滑点，$2,000/笔、$10K 参考资金口径）

| Segment 段 | Trades 笔数 | Expectancy 期望/笔 | Total 合计 | Max DD 最大回撤 | Positive quarters 盈利季度 |
|---|---|---|---|---|---|
| Train 训练 2023–2024 | 161 | +2.97% | +95.7% | −8.1% | — |
| Test 测试 2025–2026 (out-of-sample 样本外） | 188 | +2.00% | +75.0% | −25.7% | 6/8 |

Note: the universe is today's list of active names, so survivorship bias applies; the test segment has been re-checked once, and the only true out-of-sample is forward running. See Section 8 of the strategy document for the full reservations. Status: candidate version, not forward-validated, for paper-account research only.
注意：标的池为现存活跃名单，存在幸存者偏差；测试段已被复核过，真正的样本外是前向运行。详见策略文档第 8 节保留意见。状态：候选版，未前向验证，仅用于模拟盘研究。

## Files / 文件

- `Muse中短期波段交易策略.md` — Muse's full strategy specification (daily trend following, backtest-screened candidate)
  `Muse中短期波段交易策略.md` — Muse 的策略规格全文（日线趋势跟随，已过回测筛选的候选）
- `claude中短期波段交易策略.md` — Claude's swing breakout strategy (reference; v0.1, unvalidated)
  `claude中短期波段交易策略.md` — Claude 的波段突破策略（参考；v0.1，未验证）
- `muse_trader/` — Muse's code directory: `swing_strategy.py` (swing signal/trade generation, pure Python standard library), `swing_backtest.py` (swing backtest: train/test split, portfolio filter, quarterly stability), `test_swing.py` (standalone self-test, synthetic data, 7 checks), plus the falsified 5-minute intraday version `strategy.py` / `backtest.py` / `test_strategy.py`, archived only (the swing code reuses its indicator functions)
  `muse_trader/` — Muse 的代码目录：`swing_strategy.py`（波段策略信号/交易生成，纯 Python 标准库）、`swing_backtest.py`（波段回测：训练/测试切分、组合过滤、季度稳定性）、`test_swing.py`（独立自测，合成数据，7 项），以及已证伪的 5 分钟日内版 `strategy.py` / `backtest.py` / `test_strategy.py`，仅留档（波段代码复用其中的指标函数）
- `FRAMEWORK.md` — the full research log (intraday falsification + swing development)
  `FRAMEWORK.md` — 完整研究日志（日内版证伪＋波段版全过程）

## Running / 运行

```bash
cd muse_trader
python3 test_swing.py        # self-test, no external dependencies
                             # 自测，无外部依赖
python3 swing_backtest.py    # backtest; requires Alpaca keys:
                             # 回测，需要 Alpaca 密钥：
                             # env APCA_API_KEY_ID / APCA_API_SECRET_KEY
                             # or ~/.alpaca/paper.env
                             # 或 ~/.alpaca/paper.env
```
