#!/usr/bin/env python3
"""Backtest for the MACD + Bollinger intraday framework (paper-data only).

Standalone:  python3 backtest.py [--days 70] [--topn 5]
Reads Alpaca keys from $ALPACA_ENV (default /Users/pepper/.alpaca/paper.env)
or from the environment. Never prints key material.

Universe is DYNAMIC (per user instruction 2026-12-29): there is no fixed
symbol pool. Each trading day, candidates are scored on the PREVIOUS day's
data only (no lookahead): score = intraday range% x log10(dollar volume).
Top N names with range% >= 1.0 and price >= $5 are tradeable that day.
"""
import argparse
import json
import math
import os
import sys
import urllib.request
import urllib.parse
from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strategy import generate_trades, resample_bars  # noqa: E402

VARIANTS = {
    "v1": {},
    "v2a_hist2_stop1.5": {
        "a_hist_bars": 2, "stop_atr_a": 1.5, "a_no_new_low": True,
        "a_touch_lookback": 5,
        "a_max_per_day": 2, "b_bw_lookback": 10,
    },
    "v2b_pctb0.2_stop1.5": {
        "a_pctb_min": 0.2, "a_touch_lookback": 10, "stop_atr_a": 1.5,
        "a_no_new_low": True,
        "a_max_per_day": 2, "b_bw_lookback": 10,
    },
    "v3a_two_stage": {
        "a_pctb_min": 0.2, "a_touch_lookback": 10, "stop_atr_a": 1.5,
        "a_no_new_low": True,
        "a_max_per_day": 2, "b_bw_lookback": 10,
        "a_two_stage": True,
    },
    "v3b_structure_stop": {
        "a_pctb_min": 0.2, "a_touch_lookback": 10, "stop_atr_a": 1.5,
        "a_no_new_low": True,
        "a_max_per_day": 2, "b_bw_lookback": 10,
        "a_stop_mode": "structure",
    },
    "v3c_both": {
        "a_pctb_min": 0.2, "a_touch_lookback": 10, "stop_atr_a": 1.5,
        "a_no_new_low": True,
        "a_max_per_day": 2, "b_bw_lookback": 10,
        "a_two_stage": True, "a_stop_mode": "structure",
    },
    "v2a_15min": {
        "a_hist_bars": 2, "stop_atr_a": 1.5, "a_no_new_low": True,
        "a_touch_lookback": 2,
        "a_max_per_day": 2, "b_bw_lookback": 10,
        "bar_minutes": 15, "max_hold_a": 10, "max_hold_b": 16,
        "cooldown_bars": 1,
    },
    # --- Setup B (trend) study: A disabled, run with --days 200 ---
    "bstudy_b1_strict": {"enable_a": False, "b_bw_lookback": 10},
    "bstudy_b2_nobw": {"enable_a": False, "b_bw_lookback": 0},
    "bstudy_b3_window3": {"enable_a": False, "b_bw_lookback": 0,
                          "b_entry_window": 3},
    "bstudy_b4_loose": {"enable_a": False, "b_bw_lookback": 0,
                        "b_entry_window": 3, "b_require_dif_pos": False},
    "bstudy_b5_room": {"enable_a": False, "b_bw_lookback": 0,
                       "b_entry_window": 3,
                       "stop_atr_b": 2.0, "max_hold_b": 78},
}

ET = ZoneInfo("America/New_York")
DATA_URL = "https://data.alpaca.markets/v2/stocks/{sym}/bars"

CANDIDATES = [
    "SPY", "QQQ", "IWM", "DIA", "TQQQ", "SQQQ",
    "AAPL", "MSFT", "NVDA", "TSLA", "META", "GOOGL", "AMZN", "NFLX",
    "AMD", "AVGO", "MU", "PLTR", "SOFI", "COIN", "MSTR", "SMCI",
    "ARM", "INTC", "BAC", "JPM", "XOM", "CVX", "WMT", "COST",
    "HD", "UNH", "LLY", "MRVL", "CRM", "ORCL", "HOOD", "RBLX",
    "APP", "UBER", "ABNB",
]

REF_EQUITY = 10000.0     # reference equity for risk stats
NOTIONAL = 2000.0        # fixed notional per trade for $ stats
MAX_CONCURRENT = 3
MAX_ENTRIES_DAY = 6
DAILY_LOSS_LIMIT = -0.02 * REF_EQUITY


def load_keys():
    env_path = os.environ.get("ALPACA_ENV", "/Users/pepper/.alpaca/paper.env")
    kv = {}
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                kv[k.strip().upper()] = v.strip().strip('"').strip("'")
    for k, v in os.environ.items():
        kv.setdefault(k.upper(), v)
    key_id = next((v for k, v in kv.items() if "KEY_ID" in k or k.endswith("API_KEY")), None)
    secret = next((v for k, v in kv.items() if "SECRET" in k), None)
    if not key_id or not secret:
        sys.exit("Alpaca keys not found in env file / environment.")
    return key_id, secret


def fetch_bars(sym, start, end, key_id, secret):
    bars = []
    token = None
    while True:
        q = {
            "timeframe": "5Min",
            "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "feed": "iex", "adjustment": "raw",
            "limit": 10000, "sort": "asc",
        }
        if token:
            q["page_token"] = token
        url = DATA_URL.format(sym=sym) + "?" + urllib.parse.urlencode(q)
        req = urllib.request.Request(url, headers={
            "APCA-API-KEY-ID": key_id,
            "APCA-API-SECRET-KEY": secret,
        })
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.load(resp)
        for raw in data.get("bars") or []:
            t = datetime.fromisoformat(raw["t"].replace("Z", "+00:00"))
            bars.append({
                "t": t.astimezone(ET),
                "o": raw["o"], "h": raw["h"], "l": raw["l"],
                "c": raw["c"], "v": raw["v"],
            })
        token = data.get("next_page_token")
        if not token:
            break
    return bars


def day_stats(bars):
    """Group bars by ET date -> {date: {dollar_vol, range_pct, close}}."""
    days = {}
    for b in bars:
        d = b["t"].date()
        s = days.setdefault(d, {"dollar_vol": 0.0, "hi": b["h"], "lo": b["l"],
                                "close": b["c"], "n": 0})
        s["dollar_vol"] += b["c"] * b["v"]
        s["hi"] = max(s["hi"], b["h"])
        s["lo"] = min(s["lo"], b["l"])
        s["close"] = b["c"]
        s["n"] += 1
    for s in days.values():
        s["range_pct"] = (s["hi"] - s["lo"]) / s["close"] * 100.0 if s["close"] else 0.0
    return days


def select_universe(all_days, trade_dates, topn):
    """For each trade date, pick top-N symbols using the previous date's stats."""
    selection = {}  # date -> set(symbols)
    prev_date = None
    for d in trade_dates:
        if prev_date is not None:
            scored = []
            for sym, days in all_days.items():
                s = days.get(prev_date)
                if not s or s["n"] < 30:
                    continue
                if s["range_pct"] < 1.0 or s["close"] < 5.0 or s["dollar_vol"] <= 0:
                    continue
                score = s["range_pct"] * math.log10(s["dollar_vol"])
                scored.append((score, sym))
            scored.sort(reverse=True)
            selection[d] = {sym for _, sym in scored[:topn]}
        prev_date = d
    return selection


def portfolio_filter(trades):
    """Approximate portfolio rules: <=3 concurrent, <=6 entries/day,
    stop entering after the day's realized P&L breaches the loss limit."""
    trades = sorted(trades, key=lambda x: x["entry_time"])
    accepted = []
    open_until = []  # exit times of accepted open trades
    day_entries = {}
    day_pnl = {}
    for tr in trades:
        et = tr["entry_time"]
        d = et.date()
        open_until = [x for x in open_until if x > et]
        if len(open_until) >= MAX_CONCURRENT:
            continue
        if day_entries.get(d, 0) >= MAX_ENTRIES_DAY:
            continue
        if day_pnl.get(d, 0.0) <= DAILY_LOSS_LIMIT:
            continue
        accepted.append(tr)
        open_until.append(tr["exit_time"])
        day_entries[d] = day_entries.get(d, 0) + 1
        day_pnl[d] = day_pnl.get(d, 0.0) + tr["ret_pct"] / 100.0 * NOTIONAL
    return accepted


def stats(trades, label):
    if not trades:
        print(f"[{label}] no trades")
        return
    wins = [t for t in trades if t["ret_pct"] > 0]
    losses = [t for t in trades if t["ret_pct"] <= 0]
    avg_w = sum(t["ret_pct"] for t in wins) / len(wins) if wins else 0.0
    avg_l = sum(t["ret_pct"] for t in losses) / len(losses) if losses else 0.0
    payoff = (avg_w / abs(avg_l)) if losses and avg_l != 0 else float("inf")
    exp = sum(t["ret_pct"] for t in trades) / len(trades)
    total = sum(t["ret_pct"] / 100.0 * NOTIONAL for t in trades)
    # daily P&L drawdown on reference equity
    by_day = {}
    for t in trades:
        d = t["exit_time"].date()
        by_day[d] = by_day.get(d, 0.0) + t["ret_pct"] / 100.0 * NOTIONAL
    eq = REF_EQUITY
    peak = eq
    maxdd = 0.0
    for d in sorted(by_day):
        eq += by_day[d]
        peak = max(peak, eq)
        maxdd = min(maxdd, eq - peak)
    print(f"[{label}] trades={len(trades)} win={len(wins)/len(trades)*100:.1f}% "
          f"avgW={avg_w:+.2f}% avgL={avg_l:+.2f}% payoff={payoff:.2f} "
          f"expectancy={exp:+.3f}%/trade total=${total:+.2f} "
          f"maxDD=${maxdd:.2f} ({maxdd/REF_EQUITY*100:.2f}% of ref equity)")


TUNING_WINDOW_START = datetime(2026, 11, 4).date()  # earlier rounds tuned on >= this


def monthly_breakdown(trades):
    """Per-month stability view: a model is 'stable' only if most months
    are positive, not one hot month carrying the rest."""
    by_month = {}
    for t in trades:
        m = t["exit_time"].strftime("%Y-%m")
        by_month.setdefault(m, []).append(t)
    pos_months = 0
    for m in sorted(by_month):
        ts = by_month[m]
        exp = sum(t["ret_pct"] for t in ts) / len(ts)
        tot = sum(t["ret_pct"] / 100.0 * NOTIONAL for t in ts)
        if tot > 0:
            pos_months += 1
        print(f"  {m}: trades={len(ts)} expectancy={exp:+.3f}% total=${tot:+.2f}")
    print(f"  positive months: {pos_months}/{len(by_month)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=70, help="calendar days of history")
    ap.add_argument("--topn", type=int, default=5)
    ap.add_argument("--warmup-days", type=int, default=10,
                    help="trading days skipped at the start (indicator warmup)")
    ap.add_argument("--variant", type=str, default="",
                    help="comma-separated variant names (default: all)")
    ap.add_argument("--only", type=str, default="",
                    help="comma-separated candidate subset (default: all 41)")
    args = ap.parse_args()
    candidates = ([s.strip().upper() for s in args.only.split(",") if s.strip()]
                  if args.only else CANDIDATES)

    key_id, secret = load_keys()
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=args.days)
    print(f"Fetching {len(candidates)} candidates, {args.days} calendar days, IEX feed...")

    all_bars = {}
    all_days = {}
    for sym in candidates:
        try:
            bars = fetch_bars(sym, start, end, key_id, secret)
        except Exception as e:  # noqa: BLE001
            print(f"  {sym}: fetch failed ({e.__class__.__name__})")
            continue
        if len(bars) < 200:
            continue
        all_bars[sym] = bars
        all_days[sym] = day_stats(bars)
    print(f"Usable symbols: {len(all_bars)}")

    all_dates = sorted({d for days in all_days.values() for d in days})
    trade_dates = all_dates[args.warmup_days:]
    if len(trade_dates) < 5:
        sys.exit("Not enough trading days after warmup.")
    print(f"Backtest window: {trade_dates[0]} .. {trade_dates[-1]} "
          f"({len(trade_dates)} trading days), top {args.topn}/day, dynamic selection")

    selection = select_universe(all_days, all_dates, args.topn)
    allowed_by_sym = {}
    for sym in all_bars:
        allowed = {d for d, syms in selection.items() if sym in syms}
        allowed &= set(trade_dates)
        if allowed:
            allowed_by_sym[sym] = allowed

    only = args.variant.split(",") if args.variant else list(VARIANTS)
    for vname in only:
        vparams = VARIANTS[vname]
        raw_trades = []
        for sym, bars in all_bars.items():
            if sym not in allowed_by_sym:
                continue
            use_bars = (resample_bars(bars, 15)
                        if vparams.get("bar_minutes") == 15 else bars)
            raw_trades.extend(generate_trades(sym, use_bars,
                                              allowed_by_sym[sym], vparams))
        accepted = portfolio_filter(raw_trades)
        print(f"\n==== VARIANT {vname} (raw {len(raw_trades)} trades) ====")
        stats(accepted, "ALL")
        stats([t for t in accepted if t["setup"] == "A"], "Setup A reversion")
        stats([t for t in accepted if t["setup"] == "B"], "Setup B trend")
        if vname.startswith("bstudy"):
            fresh = [t for t in accepted
                     if t["entry_time"].date() < TUNING_WINDOW_START]
            tuned = [t for t in accepted
                     if t["entry_time"].date() >= TUNING_WINDOW_START]
            stats(fresh, "B fresh segment (never tuned on)")
            stats(tuned, "B tuning-window segment")
            monthly_breakdown(accepted)
        if vname == only[-1]:
            reasons = Counter(t["reason"] for t in accepted)
            print("Exit reasons:", ", ".join(
                f"{r}x{c}" for r, c in reasons.most_common()))
    accepted = portfolio_filter(raw_trades)  # last variant, for notes below
    # most-selected symbols
    sel_count = Counter()
    for d, syms in selection.items():
        if d in set(trade_dates):
            sel_count.update(syms)
    print("\nMost-selected symbols:", ", ".join(f"{s}x{c}" for s, c in sel_count.most_common(10)))
    trade_count = Counter(t["symbol"] for t in accepted)
    print("Trades by symbol (last variant):", ", ".join(f"{s}x{c}" for s, c in trade_count.most_common(10)))
    print("\nCaveats: IEX feed only (partial volume), 2bps/slippage per side, "
          "signal exits fill at next bar open, stops fill intrabar at stop price.")


if __name__ == "__main__":
    main()
