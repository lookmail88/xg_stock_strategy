# Claude 策略交易程序（Alpaca 模拟盘）

按 `claude中短期波段交易策略.md` v0.2 自动选股和下单。**策略尚未回测，目前只用于流程测试。**

程序固定连接模拟盘，默认只列出订单，加 `--submit` 才会提交。请使用**独立的模拟账户**：发现不属于本程序的持仓或订单时会停止运行。

## 自动运行（Mac）

```bash
python3 claude_trader/auto.py install   # 安装：每 5 分钟检查一次，到点自动执行
touch ~/.claude_trader/SUBMIT           # 打开下单开关；不创建则只列出订单
python3 claude_trader/auto.py status    # 查看状态和最近日志
rm ~/.claude_trader/SUBMIT              # 关闭下单开关
python3 claude_trader/auto.py uninstall # 停用自动运行
```

- 按美东时间和交易日历执行，自动处理休市和提前收盘
- 密钥从 Mac 钥匙串读取（`alpaca-paper-key`、`alpaca-paper-secret`）
- 交易日收盘后自动生成日报，并推送到 `report/`
- 程序在 `~/.claude_trader/app` 中运行固定副本：仓库代码更新后，要重新 `install` 才生效；`earnings.csv` 会自动同步
- **Mac 必须开机、登录、不睡眠**。睡眠期间不下单，也不补挂止损

保持唤醒（接电源、不要合盖）：

```bash
sudo pmset repeat wakeorpoweron MTWRF 05:50:00
```

## 手动运行（太平洋时间）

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

`earnings.csv` 每行为 `标的,日期,状态`。`confirmed` 为已公布的日期；`estimate` 为**偏早的保守估计**，不是公司公布的日期，公布后要更新。日期过后、新日期填入前，该股票不再开仓。ETF 不受影响。

目前的数据更新于 2026-12-30，应在 2027 年 1 月中旬前复核一次。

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
