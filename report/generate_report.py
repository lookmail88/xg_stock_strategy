"""从 Alpaca 模拟盘生成当日交易报告：report/YYYY-MM-DD-claude.md（只读，不下单）。

需要环境变量 APCA_API_KEY_ID / APCA_API_SECRET_KEY。
不会自动读取 ~/.alpaca/paper.env，以免误用其他策略的账户。

用法（收盘后，当天运行）：python3 report/generate_report.py
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict, deque
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_URL = "https://paper-api.alpaca.markets/v2"  # 固定为模拟盘
ET = ZoneInfo("America/New_York")
PAGE_SIZE = 100


def api_get(path, **params):
    url = f"{BASE_URL}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "APCA-API-KEY-ID": os.environ["APCA_API_KEY_ID"],
        "APCA-API-SECRET-KEY": os.environ["APCA_API_SECRET_KEY"],
    })
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def fetch_fills(get):
    """取全部历史成交（计算 FIFO 成本需要），按时间升序。"""
    fills, token = [], None
    while True:
        params = {"direction": "asc", "page_size": PAGE_SIZE}
        if token:
            params["page_token"] = token
        page = get("/account/activities/FILL", **params)
        fills += page
        if len(page) < PAGE_SIZE:
            return fills
        token = page[-1]["id"]


def parse_time(text):
    # 去掉小数秒：Python 3.9/3.10 不支持任意位数
    text = re.sub(r"\.\d+", "", text.replace("Z", "+00:00"))
    return datetime.fromisoformat(text).astimezone(ET)


def apply_fifo(fills):
    """按先进先出配对。返回（带已实现盈亏的成交列表，剩余数量，剩余成本）。"""
    lots = defaultdict(deque)  # symbol -> [带符号数量, 价格]
    rows = []
    for f in fills:
        qty, price = D(f["qty"]), D(f["price"])
        left = qty if f["side"] == "buy" else -qty
        pnl, closed = D(0), False
        book = lots[f["symbol"]]
        while left and book and (book[0][0] > 0) != (left > 0):
            lot = book[0]
            matched = min(abs(left), abs(lot[0]))
            direction = 1 if lot[0] > 0 else -1
            pnl += (price - lot[1]) * matched * direction
            lot[0] -= matched * direction
            left += matched * direction
            closed = True
            if not lot[0]:
                book.popleft()
        if left:
            book.append([left, price])
        rows.append({"time": parse_time(f["transaction_time"]),
                     "symbol": f["symbol"], "side": f["side"], "qty": qty,
                     "price": price, "pnl": pnl if closed else None})
    remaining = {s: sum(l[0] for l in b) for s, b in lots.items() if b}
    costs = {s: sum(l[0] * l[1] for l in b) for s, b in lots.items() if b}
    return rows, remaining, costs


def money(x, signed=False):
    return f"{x:+,.2f}" if signed else f"{x:,.2f}"


def build_report(day, now, final, account, positions, fills):
    rows, remaining, costs = apply_fifo(fills)
    today = [r for r in rows if r["time"].date() == day]
    realized_today = sum((r["pnl"] for r in today if r["pnl"] is not None), D(0))
    realized_all = sum((r["pnl"] for r in rows if r["pnl"] is not None), D(0))
    # 数量一致时用 FIFO 剩余成本，与已实现盈亏同口径；否则退回券商数值
    unrealized = sum((D(p["market_value"]) - costs[p["symbol"]]
                      if remaining.get(p["symbol"]) == D(p["qty"])
                      else D(p["unrealized_pl"]) for p in positions), D(0))
    equity, last = D(account["equity"]), D(account["last_equity"])
    change = equity - last
    pct = f"（{change / last * 100:+.2f}%）" if last else ""

    out = [
        f"# 交易日报 {day}", "",
        f"- 账户：Alpaca 模拟盘（非真实资金）",
        f"- 生成时间：{now:%Y-%m-%d %H:%M} 美东",
        f"- 状态：{'收盘后' if final else '**盘中快照，非最终结果**'}", "",
        "## 资金量", "",
        "| 项目 | 金额（美元） |", "|---|---:|",
        f"| 总资产 | {money(equity)} |",
        f"| 上一交易日总资产 | {money(last)} |",
        f"| 现金 | {money(D(account['cash']))} |",
        f"| 多头市值 | {money(D(account['long_market_value']))} |",
        f"| 空头市值 | {money(D(account['short_market_value']))} |", "",
        "## 盈亏计算", "",
        "| 项目 | 金额（美元） |", "|---|---:|",
        f"| 当日总资产变动 | {money(change, True)}{pct} |",
        f"| 当日已实现盈亏 | {money(realized_today, True)} |",
        f"| 当前未实现盈亏 | {money(unrealized, True)} |",
        f"| 累计已实现盈亏 | {money(realized_all, True)} |",
        f"| 累计盈亏（已实现 + 未实现） | {money(realized_all + unrealized, True)} |", "",
        "本表盈亏按先进先出（FIFO）计算，未计费用和税；下方持仓表用券商的成本价，分批买卖时可能略有差异。"
        "未实现盈亏从买入时算起，所以它与当日已实现之和不等于当日总资产变动。", "",
        "## 交易记录", "",
    ]
    if today:
        side = {"buy": "买入", "sell": "卖出", "sell_short": "卖空"}
        out += ["| 时间（美东） | 标的 | 方向 | 数量 | 成交价 | 成交额 | 已实现盈亏 |",
                "|---|---|---|---:|---:|---:|---:|"]
        out += [f"| {r['time']:%H:%M:%S} | {r['symbol']} | {side.get(r['side'], r['side'])} "
                f"| {r['qty']:f} | {r['price']:,f} | {money(r['qty'] * r['price'])} "
                f"| {'—' if r['pnl'] is None else money(r['pnl'], True)} |" for r in today]
    else:
        out.append("当日无成交。")
    out += ["", "## 当前持仓", ""]
    if positions:
        out += ["| 标的 | 数量 | 成本价 | 现价 | 市值 | 未实现盈亏 |",
                "|---|---:|---:|---:|---:|---:|"]
        out += [f"| {p['symbol']} | {p['qty']} | {money(D(p['avg_entry_price']))} "
                f"| {money(D(p['current_price']))} | {money(D(p['market_value']))} "
                f"| {money(D(p['unrealized_pl']), True)} |"
                for p in sorted(positions, key=lambda p: p["symbol"])]
    else:
        out.append("无持仓。")

    held = {p["symbol"]: D(p["qty"]) for p in positions}
    diff = sorted(s for s in held.keys() | remaining.keys()
                  if held.get(s, D(0)) != remaining.get(s, D(0)))
    out += ["", "## 对账", ""]
    if diff:
        out.append(f"**不一致：{', '.join(diff)}**。成交记录推算的数量与券商持仓不同"
                   "（可能是拆股或成交记录不全），相关已实现盈亏需人工核对。")
    else:
        out.append("成交记录推算的数量与券商持仓一致。")
    return "\n".join(out) + "\n"


def main(get=api_get, now=None, out_dir=Path(__file__).resolve().parent):
    now = now or datetime.now(ET)
    day = now.date()
    try:
        calendar = get("/calendar", start=day.isoformat(), end=day.isoformat())
        session = next((c for c in calendar if c["date"] == day.isoformat()), None)
        if session is None:
            print(f"{day} 休市，不生成报告")
            return 0
        if now.strftime("%H:%M") < session["open"]:
            print(f"{day} 尚未开盘，不生成报告")
            return 0
        final = now.strftime("%H:%M") >= session["close"]
        text = build_report(day, now, final, get("/account"), get("/positions"),
                            fetch_fills(get))
    except KeyError as exc:
        print(f"缺少环境变量或返回字段：{exc}")
        return 1
    except urllib.error.HTTPError as exc:
        print(f"Alpaca 返回错误：HTTP {exc.code}（401/403 通常是密钥不对）")
        return 1
    except urllib.error.URLError as exc:
        print(f"无法连接 Alpaca：{exc.reason}")
        return 1
    path = Path(out_dir) / f"{day}-claude.md"
    path.write_text(text, encoding="utf-8")
    print(f"已生成 {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
