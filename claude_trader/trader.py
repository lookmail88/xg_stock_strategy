"""Claude 中短期突破策略 v0.2 的 Alpaca 模拟盘交易程序（纯标准库）。

命令：
  plan      收盘后：计算信号，生成下一交易日计划
  open      开盘前：提交离场单和入场单
  protect   开盘后：核对成交，补挂止损
  preclose  收盘前 30 分钟内：平掉下一交易日有财报的持仓
  status    查看状态
  resume    回撤停机复盘后，恢复开新仓

默认只列出订单。加 --submit 才会真正提交到模拟盘。
停机：创建 ~/.claude_trader/STOP，程序不再提交任何订单；已挂的止损单保留。
"""
import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
TRADE_URL = "https://paper-api.alpaca.markets/v2"  # 固定为模拟盘
DATA_URL = "https://data.alpaca.markets/v2"
HERE = Path(__file__).resolve().parent
PREFIX = "claude-"
DEAD = {"canceled", "expired", "rejected", "done_for_day", "replaced"}

# 股票池（标的 -> 板块）。不含杠杆和反向 ETF。
UNIVERSE = {
    **dict.fromkeys(["SPY", "QQQ", "IWM", "DIA"], "ETF"),
    **dict.fromkeys(["NVDA", "AMD", "AVGO", "MU", "MRVL", "ARM", "SMCI", "INTC"], "半导体"),
    **dict.fromkeys(["MSFT", "ORCL", "CRM", "ADBE", "PLTR", "SHOP", "NET", "CRWD",
                     "PANW", "APP"], "软件"),
    **dict.fromkeys(["AMZN", "META", "GOOGL", "NFLX", "RBLX", "UBER"], "互联网"),
    **dict.fromkeys(["COIN", "MSTR", "HOOD", "SOFI", "AFRM", "JPM"], "金融与加密"),
    **dict.fromkeys(["AAPL", "IONQ"], "硬件"),
    **dict.fromkeys(["WMT", "COST"], "消费"),
    "TSLA": "汽车",
}

P = dict(bb=20, bb_std=2.0, fast=12, slow=26, signal=9, atr=14, sma=200,
         sq_look=126, sq_pct=0.20, sq_recent=10, spy_filter=True, gap_atr=1.0,
         blackout=5, rank_days=126, stop_atr=2.0, time_days=10, time_gain=1.0,
         risk=0.005, max_pos=0.20, max_risk=0.03, max_n=6, max_sector=2,
         max_dd=0.10)


class TraderError(Exception):
    pass


# ---------- Alpaca ----------
def http_api(method, url, params=None, body=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"APCA-API-KEY-ID": os.environ["APCA_API_KEY_ID"],
                 "APCA-API-SECRET-KEY": os.environ["APCA_API_SECRET_KEY"],
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and method == "GET":
            return None
        detail = exc.read().decode(errors="replace")[:300]
        raise TraderError(f"Alpaca HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise TraderError(f"无法连接 Alpaca：{exc.reason}") from exc


# ---------- 指标 ----------
def sma(x, n):
    return [None if i < n - 1 else sum(x[i - n + 1:i + 1]) / n for i in range(len(x))]


def ema(x, n):
    k, out = 2 / (n + 1), []
    for v in x:
        out.append(v if not out else v * k + out[-1] * (1 - k))
    return out


def indicators(bars):
    c = [b["c"] for b in bars]
    mid = sma(c, P["bb"])
    upper, width = [], []
    for i, m in enumerate(mid):
        if m is None:
            upper.append(None)
            width.append(None)
            continue
        w = c[i - P["bb"] + 1:i + 1]
        sd = (sum((v - m) ** 2 for v in w) / P["bb"]) ** 0.5
        upper.append(m + P["bb_std"] * sd)
        width.append(2 * P["bb_std"] * sd / m)
    dif = [a - b for a, b in zip(ema(c, P["fast"]), ema(c, P["slow"]))]
    dea = ema(dif, P["signal"])
    atr = None
    n = P["atr"]
    trs = [max(b["h"] - b["l"], abs(b["h"] - a["c"]), abs(b["l"] - a["c"]))
           for a, b in zip(bars, bars[1:])]
    if len(trs) >= n:
        atr = sum(trs[:n]) / n
        for tr in trs[n:]:
            atr = (atr * (n - 1) + tr) / n
    return dict(close=c, mid=mid, upper=upper, width=width, dif=dif, dea=dea,
                atr=atr, sma=sma(c, P["sma"]))


def squeezed(width):
    """过去 sq_recent 天内，是否有一天的带宽处于其近 sq_look 日最低 20%。"""
    for j in range(len(width) - P["sq_recent"], len(width)):
        win = width[j - P["sq_look"] + 1:j + 1]
        if j >= P["sq_look"] - 1 and None not in win:
            if sum(v < width[j] for v in win) / len(win) < P["sq_pct"]:
                return True
    return False


def is_signal(ind):
    c = ind["close"][-1]
    return (ind["sma"][-1] is not None and c > ind["sma"][-1]
            and c > ind["upper"][-1] and ind["dif"][-1] > 0
            and ind["dif"][-1] > ind["dea"][-1] and squeezed(ind["width"]))


# ---------- 程序 ----------
class Trader:
    def __init__(self, api=http_api, now=None, home=None, earnings=None,
                 submit=False, sleep=time.sleep):
        self.api, self.submit, self.sleep = api, submit, sleep
        self.now = now or datetime.now(ET)
        self.today = self.now.date()
        self.home = Path(home or os.environ.get("CLAUDE_TRADER_HOME",
                                               Path.home() / ".claude_trader"))
        self.home.mkdir(parents=True, exist_ok=True)
        self.state_file = self.home / "state.json"
        self.state = (json.loads(self.state_file.read_text()) if self.state_file.exists()
                      else {"peak": 0.0, "halted": False, "positions": {}})
        self.earnings = self.load_earnings(earnings or HERE / "earnings.csv")
        cal = self.t("GET", "/calendar",
                     {"start": (self.today - timedelta(days=60)).isoformat(),
                      "end": (self.today + timedelta(days=30)).isoformat()})
        self.sessions = {date.fromisoformat(d["date"]): d for d in cal}
        self.days = sorted(self.sessions)
        self.failed = False

    def t(self, method, path, params=None, body=None):
        return self.api(method, TRADE_URL + path, params, body)

    def warn(self, msg):
        self.failed = True
        print("警告：" + msg)

    def save(self):
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2, ensure_ascii=False))
        tmp.replace(self.state_file)

    @staticmethod
    def load_earnings(path):
        out = {}
        if Path(path).exists():
            with open(path, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    out.setdefault(r["symbol"].strip().upper(), []).append(
                        date.fromisoformat(r["date"].strip()))
        return out

    # 日历
    def at(self, day, key):
        h, m = map(int, self.sessions[day][key].split(":"))
        return datetime(day.year, day.month, day.day, h, m, tzinfo=ET)

    def next_session(self, day):
        return next(d for d in self.days if d > day)

    def last_complete(self):
        """最近一个已收盘至少 16 分钟的交易日（免费行情有 15 分钟限制）。"""
        return [d for d in self.days
                if self.at(d, "close") + timedelta(minutes=16) <= self.now][-1]

    def next_earnings(self, sym, after):
        return min((d for d in self.earnings.get(sym, []) if d > after), default=None)

    # 账户
    def broker(self):
        pos = {p["symbol"]: p for p in self.t("GET", "/positions")}
        orders = self.t("GET", "/orders", {"status": "open", "limit": 500})
        alien = sorted({s for s in pos if s not in self.state["positions"]}
                       | {o["symbol"] for o in orders
                          if not o["client_order_id"].startswith(PREFIX)})
        if alien:
            raise TraderError(f"账户里有不属于本程序的持仓或订单：{', '.join(alien)}。"
                              "请使用独立的模拟账户。已停止，未提交任何订单。")
        return pos, orders

    def by_id(self, cid):
        return self.t("GET", "/orders:by_client_order_id", {"client_order_id": cid})

    def sync(self):
        """用券商数据更新本地状态，返回（持仓, 未完成订单）。"""
        pos, orders = self.broker()
        for sym, st in list(self.state["positions"].items()):
            entry = self.by_id(st["entry_id"])
            if sym in pos:
                if entry and entry.get("filled_avg_price"):
                    st["entry"] = float(entry["filled_avg_price"])
                st.setdefault("entry", float(pos[sym]["avg_entry_price"]))
            elif entry is None or entry["status"] in DEAD or entry["status"] == "filled":
                print(f"{sym}：已无持仓，移出跟踪")
                del self.state["positions"][sym]
        if self.submit:
            self.save()
        return pos, orders

    # 下单
    def stopped(self):
        return (self.home / "STOP").exists()

    def place(self, cid, body, retry=True):
        """client_order_id 固定，重跑不会重复下单；失效的单可用新编号重下。"""
        text = " ".join(f"{k}={v}" for k, v in body.items())
        if not self.submit or self.stopped():
            print(f"{'[停机]' if self.stopped() else '[仅列出]'} {text}")
            return None
        for n in range(1, 6):
            full = cid if n == 1 else f"{cid}-{n}"
            old = self.by_id(full)
            if old and (old["status"] not in DEAD or not retry):
                print(f"[已存在] {full} 状态={old['status']}")
                return old
            if old is None:
                try:
                    o = self.t("POST", "/orders", None, {**body, "client_order_id": full})
                except TraderError as exc:
                    self.warn(f"下单失败 {text}：{exc}")
                    return None
                print(f"[已提交] {text}")
                return o
        self.warn(f"{cid} 重试次数过多")
        return None

    def cancel_all(self, sym, orders):
        """撤掉该标的的止损单并确认生效，才能卖出。"""
        mine = [o for o in orders if o["symbol"] == sym and o["side"] == "sell"]
        if not self.submit or self.stopped():
            return True
        for o in mine:
            try:
                self.t("DELETE", f"/orders/{o['id']}")
            except TraderError as exc:
                self.warn(f"{sym} 撤单失败：{exc}")
        for _ in range(15):
            left = [o for o in self.t("GET", "/orders", {"status": "open", "limit": 500})
                    if o["symbol"] == sym and o["side"] == "sell"]
            if not left:
                return True
            self.sleep(2)
        self.warn(f"{sym} 撤单未确认，本次不卖出")
        return False

    def sell(self, sym, qty, tif, tag, orders):
        if self.cancel_all(sym, orders):
            self.place(f"{PREFIX}{self.today}-{sym}-{tag}",
                       dict(symbol=sym, qty=str(qty), side="sell", type="market",
                            time_in_force=tif))

    # 行情
    def bars(self, symbols, end):
        params = {"symbols": ",".join(symbols), "timeframe": "1Day",
                  "start": (end - timedelta(days=620)).isoformat(),
                  "end": end.isoformat(), "adjustment": "all", "feed": "sip",
                  "limit": 10000, "sort": "asc"}
        out = {s: [] for s in symbols}
        while True:
            page = self.api("GET", DATA_URL + "/stocks/bars", params, None)
            for s, rows in (page.get("bars") or {}).items():
                out[s] += rows
            if not page.get("next_page_token"):
                break
            params["page_token"] = page["next_page_token"]

        def fresh(rows):
            if len(rows) < P["sma"] + P["sq_recent"]:
                return False
            t = datetime.fromisoformat(rows[-1]["t"].replace("Z", "+00:00"))
            return t.astimezone(ET).date() == end
        return {s: r for s, r in out.items() if fresh(r)}

    # ---------- 命令 ----------
    def plan(self):
        T = self.last_complete()
        nxt = self.next_session(T)
        pos, _ = self.sync()
        acct = self.t("GET", "/account")
        equity, cash = float(acct["equity"]), float(acct["cash"])
        self.state["peak"] = max(self.state["peak"], equity)
        if equity <= self.state["peak"] * (1 - P["max_dd"]):
            self.state["halted"] = True
        self.save()

        data = self.bars(sorted(set(UNIVERSE) | set(pos)), T)
        if "SPY" not in data:
            raise TraderError(f"没有 SPY 在 {T} 的完整日线，不生成计划")
        ind = {s: indicators(r) for s, r in data.items()}
        missing = sorted((set(UNIVERSE) | set(pos)) - set(data))
        if missing:
            print("行情不足，跳过：" + ", ".join(missing))

        exits, notes = {}, []
        for s in pos:
            if s not in ind:
                self.warn(f"{s} 有持仓但没有最新行情，请人工检查")
                continue
            st, x = self.state["positions"][s], ind[s]
            c = x["close"][-1]
            held = sum(date.fromisoformat(st["entry_date"]) <= d <= T for d in self.days)
            if c < x["mid"][-1]:
                exits[s] = "跌破中轨"
            elif held >= P["time_days"] and c - st["entry"] < P["time_gain"] * st["atr"]:
                exits[s] = "时间止损"
            if UNIVERSE.get(s) != "ETF" and not self.next_earnings(s, T):
                notes.append(f"{s} 有持仓但缺少财报日期")

        spy = ind["SPY"]
        market_ok = not P["spy_filter"] or spy["close"][-1] > spy["sma"][-1]
        cands = []
        for s in UNIVERSE:
            if s in self.state["positions"] or s not in ind or not is_signal(ind[s]):
                continue
            if UNIVERSE[s] != "ETF":
                e = self.next_earnings(s, T)
                if e is None:
                    notes.append(f"{s} 有信号，但缺少财报日期，不开仓")
                    continue
                if e <= [d for d in self.days if d > T][P["blackout"] - 1]:
                    notes.append(f"{s} 有信号，但 {e} 有财报，不开仓")
                    continue
            c = ind[s]["close"]
            cands.append((c[-1] / c[-1 - P["rank_days"]] - 1, s))
        cands.sort(reverse=True)

        entries = []
        if self.state["halted"]:
            notes.append("回撤达到 10%，已停止开新仓；复盘后用 resume 恢复")
        elif not market_ok:
            notes.append("SPY 低于 200 日均线，不开新仓")
        else:
            # 待卖出的持仓在成交前仍占用名额、现金和风险
            tracked = self.state["positions"]
            n = len(tracked)
            sectors = [UNIVERSE.get(s) for s in tracked]
            risk = sum(st["qty"] * P["stop_atr"] * st["atr"] for st in tracked.values())
            for rank, s in cands:
                c, atr = ind[s]["close"][-1], ind[s]["atr"]
                limit = int((c + P["gap_atr"] * atr) * 100) / 100
                per = P["stop_atr"] * atr
                qty = int(min(equity * P["risk"] / per, equity * P["max_pos"] / limit,
                              max(cash, 0) / limit))
                why = ("持仓已满" if n >= P["max_n"] else
                       "板块已满" if sectors.count(UNIVERSE[s]) >= P["max_sector"] else
                       "资金不足 1 股" if qty < 1 else
                       "总风险超限" if risk + qty * per > equity * P["max_risk"] + 0.01
                       else None)
                if why:
                    notes.append(f"{s} 有信号，但{why}")
                    continue
                entries.append(dict(symbol=s, qty=qty, limit=limit, atr=atr, close=c))
                n, risk, cash = n + 1, risk + qty * per, cash - qty * limit
                sectors.append(UNIVERSE[s])

        plan = dict(signal_date=T.isoformat(), trade_date=nxt.isoformat(),
                    equity=equity, exits=exits, entries=entries, notes=notes)
        (self.home / "plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False))
        print(f"信号日 {T}，交易日 {nxt}，总资产 {equity:,.2f}")
        for s, why in exits.items():
            print(f"  卖出 {s}（{why}）")
        for e in entries:
            print(f"  买入 {e['symbol']} {e['qty']} 股，限价 {e['limit']:.2f}，"
                  f"预计止损约 {e['close'] - P['stop_atr'] * e['atr']:.2f}")
        if not exits and not entries:
            print("  没有订单")
        for x in notes:
            print("  说明：" + x)

    def read_plan(self):
        f = self.home / "plan.json"
        plan = json.loads(f.read_text()) if f.exists() else None
        if not plan or plan["trade_date"] != self.today.isoformat():
            return None
        return plan

    def open(self):
        plan = self.read_plan()
        if self.today not in self.sessions:
            print("今天休市")
            return
        if not plan:
            raise TraderError("没有今天的计划，请先在上一交易日收盘后运行 plan")
        if self.now >= self.at(self.today, "open") - timedelta(minutes=3):
            raise TraderError("已过开盘单截止时间，今天不提交入场单；离场由 protect 处理")
        pos, orders = self.sync()
        for s in plan["exits"]:
            if s in pos:
                self.sell(s, pos[s]["qty"], "opg", "exit", orders)
        if self.state["halted"]:
            print("回撤停机中，不提交入场单")
            return
        for e in plan["entries"]:
            s, cid = e["symbol"], f"{PREFIX}{plan['signal_date']}-{e['symbol']}-entry"
            if self.submit and not self.stopped():
                # 先记录再下单：即使中途断线，也能识别这笔订单
                self.state["positions"].setdefault(s, dict(
                    entry_id=cid, entry_date=plan["trade_date"], atr=e["atr"], qty=e["qty"]))
                self.save()
            # 开盘限价单：开盘价高于 收盘价+1ATR 时不成交，等于自动放弃
            self.place(cid, dict(symbol=s, qty=str(e["qty"]), side="buy", type="limit",
                                 limit_price=f"{e['limit']:.2f}", time_in_force="opg"),
                       retry=False)

    def protect(self):
        if (self.today not in self.sessions or
                not self.at(self.today, "open") <= self.now < self.at(self.today, "close")):
            print("不在交易时间")
            return
        plan = self.read_plan() or {"exits": {}}
        pos, orders = self.sync()
        for s, p in pos.items():
            st, qty = self.state["positions"][s], p["qty"]
            st["qty"] = int(float(qty))
            selling = [o for o in orders if o["symbol"] == s and o["side"] == "sell"]
            if any(o["type"] == "market" for o in selling):
                print(f"{s}：卖单处理中")
                continue
            if s in plan["exits"]:
                self.sell(s, qty, "day", "exit-day", orders)
                continue
            stop = int((st["entry"] - P["stop_atr"] * st["atr"]) * 100) / 100
            if float(p["current_price"]) <= stop:
                self.sell(s, qty, "day", "stop-now", orders)
                continue
            good = [o for o in selling if o["type"] == "stop"
                    and float(o["qty"]) == float(qty)]
            if good:
                print(f"{s}：止损单已在 {good[0]['stop_price']}")
                continue
            if selling and not self.cancel_all(s, orders):
                continue
            self.place(f"{PREFIX}{self.today}-{s}-stop",
                       dict(symbol=s, qty=qty, side="sell", type="stop",
                            stop_price=f"{stop:.2f}", time_in_force="gtc"))
        if self.submit:
            self.save()
            if not self.stopped():
                live = {o["symbol"] for o in
                        self.t("GET", "/orders", {"status": "open", "limit": 500})
                        if o["side"] == "sell"}
                bare = sorted({p["symbol"] for p in self.t("GET", "/positions")} - live)
                if bare:
                    self.warn("以下持仓没有止损保护：" + ", ".join(bare))

    def preclose(self):
        if self.today not in self.sessions:
            print("今天休市")
            return
        left = self.at(self.today, "close") - self.now
        if not timedelta(0) < left <= timedelta(minutes=30):
            print("不在收盘前 30 分钟内")
            return
        pos, orders = self.sync()
        nxt = self.next_session(self.today)
        for s, p in pos.items():
            e = self.next_earnings(s, self.today)
            if e and e <= nxt:
                print(f"{s} 在 {e} 有财报")
                self.sell(s, p["qty"], "day", "earnings", orders)

    def status(self):
        pos, orders = self.broker()
        a = self.t("GET", "/account")
        print(f"总资产 {float(a['equity']):,.2f}，现金 {float(a['cash']):,.2f}，"
              f"回撤停机={self.state['halted']}，手动停机={self.stopped()}")
        for s, p in pos.items():
            print(f"  持仓 {s} {p['qty']} 股，未实现盈亏 {float(p['unrealized_pl']):+,.2f}")
        for o in orders:
            print(f"  订单 {o['symbol']} {o['side']} {o['qty']} {o['type']} {o['status']}")

    def resume(self):
        self.state["halted"] = False
        self.state["peak"] = float(self.t("GET", "/account")["equity"])
        self.save()
        print("已恢复开新仓，回撤从当前总资产重新计算")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["plan", "open", "protect", "preclose",
                                        "status", "resume"])
    ap.add_argument("--submit", action="store_true", help="真正提交到模拟盘")
    args = ap.parse_args()
    if not (os.environ.get("APCA_API_KEY_ID") and os.environ.get("APCA_API_SECRET_KEY")):
        print("缺少环境变量 APCA_API_KEY_ID 或 APCA_API_SECRET_KEY")
        return 1
    try:
        tr = Trader(submit=args.submit)
        getattr(tr, args.command)()
        return 1 if tr.failed else 0
    except TraderError as exc:
        print(f"错误：{exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
