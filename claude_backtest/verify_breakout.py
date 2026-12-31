#!/usr/bin/env python3
"""独立复核回测的逐笔交易：直接从日线重算指标，不调用回测脚本的指标代码。"""
import csv
import json
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

H = Path(__file__).resolve().parent
D = json.loads((H / "data/daily.json").read_text())["all"]
U = json.loads((H / "data/universe.json").read_text())["universe"]
SEC = json.loads((H / "data/sec.json").read_text())
CAL = [b[0] for b in D["SPY"]]


def ema(x, n):
    e = st.fmean(x[:n])
    out = [e]
    for v in x[n:]:
        e = e + 2 / (n + 1) * (v - e)
        out.append(e)
    return out


def check(tr):
    s, bars = tr["symbol"], D[tr["symbol"]]
    dates = [b[0] for b in bars]
    e, bad = dates.index(tr["entry_date"]), []
    T = e - 1
    if CAL.index(dates[e]) - CAL.index(dates[T]) != 1:
        bad.append("信号日不是前一交易日")
    c = [b[4] for b in bars[:T + 1]]  # 只给到信号日为止的数据
    px = float(tr["entry"])
    if abs(px / (bars[e][1] * 1.0005) - 1) > 1e-3:
        bad.append("入场价")
    if s not in U[dates[T][:7]]:
        bad.append("不在当月股票池")
    spy = [b[4] for b in D["SPY"][:CAL.index(dates[T]) + 1]]
    if not (spy[-1] > st.fmean(spy[-200:]) and c[-1] > st.fmean(c[-200:])):
        bad.append("200 日均线")

    def bw(k):
        w = c[k - 19:k + 1]
        return 4 * st.pstdev(w) / st.fmean(w)
    if not c[-1] > st.fmean(c[-20:]) + 2 * st.pstdev(c[-20:]):
        bad.append("上轨")
    b = {k: bw(k) for k in range(len(c) - 136, len(c)) if k >= 19}
    if not any(all(j in b for j in range(k - 125, k + 1)) and
               sum(b[j] <= b[k] for j in range(k - 125, k + 1)) <= 25.2 for k in range(len(c) - 10, len(c))):
        bad.append("收口")
    f, l = ema(c, 12), ema(c, 26)
    dif = [x - y for x, y in zip(f[14:], l)]
    if not (dif[-1] > 0 and dif[-1] > ema(dif, 9)[-1]):
        bad.append("MACD")
    nxt = CAL[CAL.index(dates[T]) + 1:CAL.index(dates[T]) + 6]
    if set(nxt) & set(SEC.get(s, {}).get("earnings", [])):
        bad.append("财报")
    x, out = dates.index(tr["exit_date"]) if tr["exit_date"] in dates else None, float(tr["exit"])
    if x is not None and not bars[x][3] * 0.999 <= out <= bars[x][2] * 1.001:
        bad.append("离场价超出当日区间")
    return bad


for tag in ("dev", "final"):
    T = list(csv.DictReader((H / f"results/breakout_trades_{tag}.csv").open()))
    E = [(r["date"], float(r["equity"])) for r in csv.DictReader((H / f"results/breakout_equity_{tag}.csv").open())]
    errs = [(t["symbol"], t["entry_date"], b) for t in T if (b := check(t))]
    pnl = sum(float(t["pnl"]) for t in T)
    print(f"\n[{tag}] {len(T)} 笔，规则不符 {len(errs)} 笔 {errs[:5]}；逐笔盈亏合计 {pnl:,.0f}，净值变化 {E[-1][1] - 1e5:,.0f}")
    live, mx = Counter(), 0
    for d in [x[0] for x in E]:
        n = sum(t["entry_date"] <= d < t["exit_date"] for t in T)
        mx = max(mx, n)
    print("最多同时持仓", mx)
    r = defaultdict(list)
    for t in T:
        r[t["reason"]].append(float(t["pnl"]))
    print({k: (len(v), round(sum(v))) for k, v in r.items()})
    srt = sorted(T, key=lambda t: -float(t["pnl"]))
    print("最赚", [(t["symbol"], t["entry_date"], round(float(t["pnl"]))) for t in srt[:5]],
          "前 5 笔占总盈亏", f"{sum(float(t['pnl']) for t in srt[:5]) / pnl:.0%}")
    print("最亏", [(t["symbol"], t["exit_date"], round(float(t["r"]), 1)) for t in srt[-5:]])
    prev, sp = 1e5, {b[0]: b[4] for b in D["SPY"]}
    ps = None
    for y in sorted({d[:4] for d, _ in E}):
        L = [(d, v) for d, v in E if d[:4] == y]
        ps = ps or sp[L[0][0]]
        print(y, f"策略 {L[-1][1] / prev - 1:+.1%}  SPY {sp[L[-1][0]] / ps - 1:+.1%}", end=" | ")
        prev, ps = L[-1][1], sp[L[-1][0]]
    print()
    for t in T:
        if t["symbol"] in ("RTX", "GE", "T", "MMM", "PFE", "MRK", "IBM", "DHR", "DD", "WDC") and float(t["r"]) < -1.3:
            print("  疑似分拆", t["symbol"], t["entry_date"], t["exit_date"], t["r"], t["reason"])
