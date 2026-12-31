#!/usr/bin/env python3
"""布林收口突破策略（claude中短期波段交易策略 v0.2，交易规则与 v0.1 相同）回测。只读本地数据，不下单。

文档没写死、由本脚本约定的细节：
- 时间止损：入场日算第 1 天；从第 10 天起，只要收盘浮盈 < 1 ATR 就次日开盘卖出。
- 回撤 10% 停新仓：停 20 个交易日，视为复盘结束，随后以当时净值重新计算峰值。
- 前一晚按排名选定次日订单；因跳空放弃的名额当天不递补。
- 财报日用 8-K 2.02 的实际公告日代替当时的预告日；没有 8-K 的外国公司不做财报过滤。
- 板块用 SEC 的 SIC 代码粗分；空仓现金不计利息。
"""
import bisect
import csv
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
BASE = dict(bb=20, std=2.0, stop=2.0, squeeze=20, slip=0.0005, macd=True, regime=True,
            earnings=True, halt=True, squeeze_on=True, capital=100_000.0)
DEV = ("2016-10-18", "2022-12-31")
FINAL = ("2023-01-01", "2026-12-31")


def sector(sic):
    if not sic:
        return None
    n = int(sic)
    if n == 3674 or n == 3559:
        return "semis"
    if 7370 <= n <= 7379:
        return "software"
    if 2833 <= n <= 2836 or 3840 <= n <= 3851 or 8000 <= n <= 8099 or n in (5122, 5912, 6324, 8731):
        return "health"
    if 1300 <= n <= 1389 or n in (2911, 2990, 5172):
        return "energy"
    if 3570 <= n <= 3579 or 3660 <= n <= 3679:
        return "hardware"
    if 3711 <= n <= 3716:
        return "autos"
    if 6000 <= n <= 6799:
        return "financials"
    if 4800 <= n <= 4899 or 7800 <= n <= 7841:
        return "media_telecom"
    if 5200 <= n <= 5999:
        return "retail"
    return "sic" + str(sic)[:2]


def ema(x, n, start=0):
    out = [None] * len(x)
    if len(x) < start + n:
        return out
    e = sum(x[start:start + n]) / n
    out[start + n - 1] = e
    for i in range(start + n, len(x)):
        e += (x[i] - e) * 2 / (n + 1)
        out[i] = e
    return out


def sma(x, n):
    out, s = [None] * len(x), 0.0
    for i, v in enumerate(x):
        s += v
        if i >= n:
            s -= x[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


class Stock:
    def __init__(self, bars, raw):
        self.d = [b[0] for b in bars]
        self.o, self.h, self.l, self.c = ([b[k] for b in bars] for k in (1, 2, 3, 4))
        self.ix = {d: i for i, d in enumerate(self.d)}
        rawc = {b[0]: b[4] for b in raw}
        self.factor = [rawc.get(d, c) / c for d, c in zip(self.d, self.c)]  # 复权价 → 当时实际价
        n = len(bars)
        f, s = ema(self.c, 12), ema(self.c, 26)
        self.dif = [a - b if a is not None and b is not None else None for a, b in zip(f, s)]
        self.dea = [None] * n
        if n > 34:
            self.dea = ema([v or 0.0 for v in self.dif], 9, start=25)
        self.ma200 = sma(self.c, 200)
        tr = [self.h[i] - self.l[i] if i == 0 else
              max(self.h[i], self.c[i - 1]) - min(self.l[i], self.c[i - 1]) for i in range(n)]
        self.atr = [None] * n
        if n >= 14:
            a = sum(tr[:14]) / 14
            self.atr[13] = a
            for i in range(14, n):
                a += (tr[i] - a) / 14
                self.atr[i] = a
        self._bb = {}

    def bands(self, n, k):
        if (n, k) not in self._bb:
            mid, up, bw = sma(self.c, n), [None] * len(self.c), [None] * len(self.c)
            for i in range(n - 1, len(self.c)):
                sd = math.sqrt(sum((x - mid[i]) ** 2 for x in self.c[i - n + 1:i + 1]) / n)
                up[i], bw[i] = mid[i] + k * sd, 2 * k * sd / mid[i]
            rank, win = [None] * len(self.c), []
            for i in range(n - 1, len(self.c)):
                bisect.insort(win, bw[i])
                if len(win) > 126:
                    win.pop(bisect.bisect_left(win, bw[i - 126]))
                if len(win) == 126:
                    rank[i] = bisect.bisect_right(win, bw[i]) / 126 * 100
            self._bb[n, k] = (mid, up, rank)
        return self._bb[n, k]


def load():
    daily = json.loads((DATA / "daily.json").read_text())
    uni = json.loads((DATA / "universe.json").read_text())["universe"]
    sec = json.loads((DATA / "sec.json").read_text())
    st = {s: Stock(b, daily["raw"].get(s, [])) for s, b in daily["all"].items() if b}
    return st, uni, sec


def run(ctx, span, **over):
    p = dict(BASE, **over)
    stocks, uni, sec = ctx
    spy = stocks["SPY"]
    cal = spy.d
    days = [i for i, d in enumerate(cal) if span[0] <= d <= span[1]]
    earn = {}
    for s, v in sec.items():  # 财报日 → 交易日序号；周末公告顺延到下一交易日
        earn[s] = {bisect.bisect_left(cal, d) for d in v["earnings"]}
    cash, pos, orders, exits = p["capital"], {}, [], {}
    peak, halt_until, prev_eq = cash, -1, cash
    curve, trades, traded = [], [], 0.0
    counts = dict(signals=0, gap_cancel=0, halts=0, exposure=0.0)

    def sell(s, px, day, why):
        nonlocal cash, traded
        q = pos.pop(s)
        px *= 1 - p["slip"]
        cash += q["n"] * px
        traded += q["n"] * px
        trades.append(dict(symbol=s, entry_date=cal[q["i"]], exit_date=day, entry=q["px"], exit=px,
                           shares=q["n"], pnl=q["n"] * (px - q["px"]), ret=px / q["px"] - 1,
                           r=(px - q["px"]) / (q["px"] - q["stop"]), days=q["held"], reason=why))

    for t in days:
        day = cal[t]
        for s, why in list(exits.items()):  # 1. 开盘：先卖后买
            k = stocks[s].ix.get(day)
            if k is not None:
                sell(s, stocks[s].o[k], day, why)
                del exits[s]
        for s, atr, close in orders:
            k = stocks[s].ix.get(day)
            if k is None:
                continue
            o = stocks[s].o[k]
            if o > close + atr:
                counts["gap_cancel"] += 1
                continue
            px = o * (1 + p["slip"])
            f = stocks[s].factor[k]
            dist = p["stop"] * atr
            risk = sum(q["n"] * (q["px"] - q["stop"]) for q in pos.values())
            n = min(prev_eq * 0.005 / dist, prev_eq * 0.20 / px, cash / px,
                    max(0.0, prev_eq * 0.03 - risk) / dist)
            n = math.floor(n / f + 1e-9) * f  # 按当时实际股价取整股，再换回复权股数
            if n <= 0:
                continue
            cash -= n * px
            traded += n * px
            pos[s] = dict(n=n, px=px, stop=px - dist, atr=atr, i=t, held=0)
        orders = []

        for s in list(pos):  # 2. 盘中止损，3. 收盘判断
            x, q = stocks[s], pos[s]
            k = x.ix.get(day)
            if k is None:
                if day > x.d[-1]:  # 退市：按最后收盘价了结
                    sell(s, x.c[-1], day, "delisted")
                    exits.pop(s, None)
                continue
            q["held"] += 1
            if x.l[k] <= q["stop"]:
                sell(s, min(x.o[k], q["stop"]), day, "stop")
                exits.pop(s, None)
                continue
            if p["earnings"] and t + 1 in earn.get(s, ()):
                sell(s, x.c[k], day, "earnings")
                exits.pop(s, None)
                continue
            if x.c[k] < x.bands(p["bb"], p["std"])[0][k]:
                exits[s] = "below_mid"
            elif q["held"] >= 10 and x.c[k] - q["px"] < q["atr"]:
                exits[s] = "time"

        def mark(s):
            x = stocks[s]
            return x.c[bisect.bisect_right(x.d, day) - 1]
        mv = sum(q["n"] * mark(s) for s, q in pos.items())
        eq = cash + mv
        assert cash > -1e-6, "现金为负"
        curve.append((day, eq))
        counts["exposure"] += mv / eq
        prev_eq = eq
        if t > halt_until:
            peak = max(peak, eq) if t != halt_until + 1 or halt_until < 0 else eq
            if p["halt"] and eq <= peak * 0.9:
                halt_until = t + 20
                counts["halts"] += 1

        # 4. 收盘后选次日订单
        if (p["halt"] and t < halt_until) or t == days[-1]:
            continue
        if p["regime"] and not (spy.ma200[t] and spy.c[t] > spy.ma200[t]):
            continue
        cand = []
        for s in uni.get(day[:7], ()):
            x = stocks.get(s)
            k = x.ix.get(day) if x else None
            if s in pos or k is None or k < 200:
                continue
            mid, up, rank = x.bands(p["bb"], p["std"])
            if not (x.c[k] > x.ma200[k] and x.c[k] > up[k]):
                continue
            if p["squeeze_on"] and not any(r is not None and r <= p["squeeze"] for r in rank[k - 9:k + 1]):
                continue
            if p["macd"] and not (x.dif[k] > 0 and x.dif[k] > x.dea[k]):
                continue
            if p["earnings"] and any(t + j in earn.get(s, ()) for j in range(1, 6)):
                continue
            cand.append((x.c[k] / x.c[k - 126] - 1, s, x.atr[k], x.c[k]))
        counts["signals"] += len(cand)
        keep = [s for s in pos if s not in exits]
        secs = [sector(sec.get(s, {}).get("sic")) for s in keep]
        for _, s, atr, close in sorted(cand, reverse=True):
            if len(keep) + len(orders) >= 6:
                break
            g = sector(sec.get(s, {}).get("sic"))
            if g and secs.count(g) >= 2:
                continue
            secs.append(g)
            orders.append((s, atr, close))

    for s in list(pos):
        sell(s, mark(s), curve[-1][0], "end")
    curve[-1] = (curve[-1][0], cash)
    counts["exposure"] /= len(days)
    return dict(curve=curve, trades=trades, counts=counts, stats=stats(curve, trades, traded, p["capital"]))


def stats(curve, trades, traded, cap):
    v = [cap] + [e for _, e in curve]
    r = [b / a - 1 for a, b in zip(v, v[1:])]
    m = sum(r) / len(r)
    sd = math.sqrt(sum((x - m) ** 2 for x in r) / (len(r) - 1))
    pk = mdd = 0.0
    for e in v:
        pk = max(pk, e)
        mdd = min(mdd, e / pk - 1)
    yrs = len(r) / 252
    w = [t["pnl"] for t in trades if t["pnl"] > 0]
    l = [-t["pnl"] for t in trades if t["pnl"] <= 0]
    n = len(trades)
    return dict(cagr=(v[-1] / cap) ** (1 / yrs) - 1, mdd=mdd, sharpe=m / sd * math.sqrt(252) if sd else 0.0,
                n=n, win=len(w) / n if n else 0, payoff=(sum(w) / len(w)) / (sum(l) / len(l)) if w and l else 0,
                pf=sum(w) / sum(l) if l else 0, avg_r=sum(t["r"] for t in trades) / n if n else 0,
                days=sum(t["days"] for t in trades) / n if n else 0,
                turnover=traded / (sum(v) / len(v)) / yrs, final=v[-1])


def benchmark(ctx, span):
    x = ctx[0]["SPY"]
    idx = [i for i, d in enumerate(x.d) if span[0] <= d <= span[1]]
    base = x.o[idx[0]] * (1 + BASE["slip"])
    c = [(x.d[i], 100_000 * x.c[i] / base) for i in idx]
    return stats(c, [], 0, 100_000)


def line(name, s):
    print(f"{name:<22} CAGR {s['cagr']:>7.2%}  回撤 {s['mdd']:>7.2%}  夏普 {s['sharpe']:>5.2f}  "
          f"{s['n']:>4} 笔  胜率 {s['win']:.0%}  盈亏比 {s['payoff']:.2f}  PF {s['pf']:.2f}  "
          f"均R {s['avg_r']:+.2f}  均持 {s['days']:.1f} 天  年换手 {s['turnover']:.1f}x")


def main():
    ctx = load()
    print("== 开发段", *DEV, "==")
    line("SPY 买入持有", benchmark(ctx, DEV))
    base = run(ctx, DEV)
    line("基准参数", base["stats"])
    print("   ", base["counts"])
    for name, o in [
        ("2 倍成本", dict(slip=0.001)), ("去掉 MACD", dict(macd=False)), ("去掉收口条件", dict(squeeze_on=False)),
        ("去掉 SPY 过滤", dict(regime=False)), ("不过滤财报", dict(earnings=False)), ("不停新仓", dict(halt=False)),
        ("布林周期 18", dict(bb=18)), ("布林周期 22", dict(bb=22)), ("标准差 1.8", dict(std=1.8)),
        ("标准差 2.2", dict(std=2.2)), ("止损 1.5 ATR", dict(stop=1.5)), ("止损 2.5 ATR", dict(stop=2.5)),
        ("收口分位 15", dict(squeeze=15)), ("收口分位 25", dict(squeeze=25)), ("本金 $10,000", dict(capital=10_000.0)),
    ]:
        line(name, run(ctx, DEV, **o)["stats"])

    print("\n== 最终段（只用基准参数）", *FINAL, "==")
    line("SPY 买入持有", benchmark(ctx, FINAL))
    fin = run(ctx, FINAL)
    line("基准参数", fin["stats"])
    print("   ", fin["counts"])
    line("2 倍成本", run(ctx, FINAL, slip=0.001)["stats"])
    line("去掉 SPY 过滤（确认）", run(ctx, FINAL, regime=False)["stats"])

    out = HERE / "results"
    out.mkdir(exist_ok=True)
    for tag, res in (("dev", base), ("final", fin)):
        with (out / f"breakout_trades_{tag}.csv").open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(res["trades"][0]))
            w.writeheader()
            w.writerows({k: round(v, 4) if isinstance(v, float) else v for k, v in t.items()}
                        for t in res["trades"])
        with (out / f"breakout_equity_{tag}.csv").open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["date", "equity"])
            w.writerows((d, round(e, 2)) for d, e in res["curve"])


if __name__ == "__main__":
    main()
