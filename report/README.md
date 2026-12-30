# 每日交易报告

每个交易日一份，文件名为 `YYYY-MM-DD-claude.md`，由 `generate_report.py` 从 Alpaca **模拟盘**读取数据生成。

内容：资金量、盈亏计算、交易记录、当前持仓、对账。

## 生成

收盘后（太平洋时间 13:00 以后）在当天运行：

```bash
export APCA_API_KEY_ID=...
export APCA_API_SECRET_KEY=...
python3 report/generate_report.py
```

- 只读账户，不下单；无第三方依赖
- 休市日不生成；只能生成当天的报告，不能补以前的日期
- 收盘前运行会标注为盘中快照，收盘后重跑会覆盖
- 报告涵盖该账户的全部成交，因此每套策略应使用独立账户
