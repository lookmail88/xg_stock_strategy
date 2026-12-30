# Claude 策略交易程序（Alpaca 模拟盘）

按 `claude中短期波段交易策略.md` v0.2 自动选股和下单。**策略尚未回测，目前只用于流程测试。**

程序固定连接模拟盘，默认只列出订单，加 `--submit` 才会提交。请使用**独立的模拟账户**：发现不属于本程序的持仓或订单时会停止运行。

## 每日命令（太平洋时间）

| 时间 | 命令 | 作用 |
|---|---|---|
| 13:20 以后 | `python3 claude_trader/trader.py plan` | 计算信号，生成次日计划 |
| 次日 6:00（6:27 前） | `python3 claude_trader/trader.py open --submit` | 提交开盘离场单和入场单 |
| 6:45 | `python3 claude_trader/trader.py protect --submit` | 核对成交，挂止损 |
| 12:45（提前收盘日 9:45） | `python3 claude_trader/trader.py preclose --submit` | 平掉次日有财报的持仓 |

所有命令都可以重复运行，不会重复下单。`protect` 报错时必须处理：可能有持仓没有止损。

其他命令：`status` 查看状态；`resume` 在回撤停机复盘后恢复开新仓。

**一键停机**：`touch ~/.claude_trader/STOP`。程序不再提交或撤销任何订单，已挂的止损单保留。删除该文件即恢复。

## 财报日期

`earnings.csv` 每行一个 `标的,日期`（如 `NVDA,2027-02-24`）。个股缺少未来的财报日期时**不开仓**；ETF 不受影响。

## 与策略文档的细节约定

- 入场用开盘限价单，限价为信号日收盘价 + 1×ATR；高开超过限价就不成交，等于自动放弃
- 单票 20% 上限按限价计算，略偏保守
- 待卖出的持仓在成交前仍占用名额和资金
- 持有满 10 天后，每天都检查时间止损
- 股票池为 39 只，不含 TQQQ、SQQQ；该名单只用于前向运行，不能用于无偏差的历史回测

本地状态保存在 `~/.claude_trader/`，不进仓库。

## 自测

```bash
python3 claude_trader/test_trader.py
```
