#!/usr/bin/env python3
"""Standalone self-test for strategy.py — synthetic data only, no network.

Run:  python3 test_strategy.py   ->  prints PASS/FAIL per check, exit code.
"""
import math
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strategy import bollinger, macd, atr_series, vwap_series, generate_trades  # noqa: E402

ET = ZoneInfo("America/New_York")
FAILURES = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILURES.append(name)


def make_bars(day_prices, start_day=datetime(2026, 12, 1, 9, 30, tzinfo=ET)):
    """day_prices: list of days, each a list of closes (5-min bars from 09:30)."""
    bars = []
    for di, closes in enumerate(day_prices):
        t0 = start_day + timedelta(days=di)
        for bi, c in enumerate(closes):
            t = t0 + timedelta(minutes=5 * bi)
            bars.append({"t": t, "o": c, "h": c * 1.002, "l": c * 0.998,
                         "c": c, "v": 10000})
    return bars


# 1) Flat series: zero-width bands, zero MACD
flat = [100.0] * 100
mid, up, lo, pctb, bw = bollinger(flat)
check("flat bollinger width 0 at end", bw[-1] == 0.0 and mid[-1] == 100.0)
dif, dea, hist = macd(flat)
check("flat macd hist ~0", hist[-1] is not None and abs(hist[-1]) < 1e-9)

# 2) Trending series: MACD DIF > 0 late in an uptrend
trend = [100.0 + 0.1 * i for i in range(100)]
dif, dea, hist = macd(trend)
check("uptrend dif>0", dif[-1] is not None and dif[-1] > 0)

# 3) ATR positive and finite on noisy data
noisy = []
for i in range(60):
    c = 100 + 2 * math.sin(i / 5.0)
    noisy.append({"t": datetime(2026, 12, 1, 9, 30, tzinfo=ET) + timedelta(minutes=5 * i),
                  "o": c, "h": c + 0.4, "l": c - 0.4, "c": c, "v": 5000})
a = atr_series(noisy)
check("atr positive", a[-1] is not None and a[-1] > 0)

# 4) VWAP resets per day and tracks price
two_days = make_bars([[100.0] * 10, [110.0] * 10])
vw = vwap_series(two_days)
check("vwap day1 ~100", abs(vw[9] - 100.0) < 0.2)
check("vwap day2 ~110", abs(vw[19] - 110.0) < 0.2)

# 5) Setup A fires on a V-reversal day seeded by prior trend days.
# Prior days: gentle uptrend to warm up MACD/BB. Signal day: sharp dip below
# the lower band, then a recovery back inside the band with rising histogram.
warm = [[100.0 + 0.05 * i for i in range(78)] for _ in range(3)]
dip_day = ([107.0 - 0.35 * i for i in range(20)]      # slide down
           + [99.0, 97.9, 97.1, 96.7, 96.6, 96.9, 97.3, 97.8, 98.5, 99.3, 100.1, 100.9]
           + [101.5] * 46)                             # plunge, base, reclaim, settle
bars = make_bars(warm + [dip_day])
allowed = {bars[-1]["t"].date()}
trades = generate_trades("TEST", bars, allowed)
a_trades = [t for t in trades if t["setup"] == "A"]
check("setup A fires on V-reversal", len(a_trades) >= 1)
if a_trades:
    tr = a_trades[0]
    check("setup A entry < exit (bounce captured)", tr["exit_price"] > tr["entry_price"])
    check("setup A trade is intraday",
          tr["entry_time"].date() == tr["exit_time"].date())

# 6) No trades on a dead-flat multi-day series
flat_days = [[100.0] * 78 for _ in range(4)]
bars_flat = make_bars(flat_days)
allowed_flat = {b["t"].date() for b in bars_flat}
check("no trades on flat series",
      len(generate_trades("TEST", bars_flat, allowed_flat)) == 0)

# 7) No trades when the day is not in the allowed set
check("no trades when day not selected",
      len(generate_trades("TEST", bars, set())) == 0)

# 8) v2a parameters still capture the same V-reversal
v2a = {"a_hist_bars": 2, "stop_atr_a": 1.5, "a_no_new_low": True,
       "a_touch_lookback": 5,
       "a_max_per_day": 2, "b_bw_lookback": 10}
v2_trades = generate_trades("TEST", bars, allowed, v2a)
check("v2a still fires setup A on V-reversal",
      len([t for t in v2_trades if t["setup"] == "A"]) >= 1)

# 9) Per-day cap is honored under v2a
check("v2a per-day A cap <= 2",
      len([t for t in v2_trades if t["setup"] == "A"]) <= 2)

# 10) v3a two-stage exit engages on the same V-reversal
v2b = {"a_pctb_min": 0.2, "a_touch_lookback": 10, "stop_atr_a": 1.5,
       "a_no_new_low": True, "a_max_per_day": 2, "b_bw_lookback": 10}
v3a = dict(v2b, a_two_stage=True)
v3a_trades = generate_trades("TEST", bars, allowed, v3a)
check("v3a two-stage exit engages",
      any(t.get("two_stage") for t in v3a_trades))

# 11) v3b structure stop still trades the fixture
v3b = dict(v2b, a_stop_mode="structure")
v3b_trades = generate_trades("TEST", bars, allowed, v3b)
check("v3b structure stop produces trades", len(v3b_trades) >= 1)

# 12) Setup B fires on a flat-then-strong-uptrend day; A stays off when disabled
flat_warm = [[100.0] * 78 for _ in range(3)]
trend_day = [100.0] * 25 + [100.0 + 0.45 * k for k in range(1, 41)] + [118.0] * 13
bars_b = make_bars(flat_warm + [trend_day])
allowed_b = {bars_b[-1]["t"].date()}
b3 = {"enable_a": False, "b_bw_lookback": 0, "b_entry_window": 3}
b_trades = generate_trades("TEST", bars_b, allowed_b, b3)
check("setup B fires on trend day",
      len([t for t in b_trades if t["setup"] == "B"]) >= 1)
check("no A trades when A disabled",
      len([t for t in b_trades if t["setup"] == "A"]) == 0)
check("no B trades on the V-reversal fixture under b3",
      len([t for t in generate_trades("TEST", bars, allowed, b3)
           if t["setup"] == "B"]) == 0)

print("\n%d failure(s)" % len(FAILURES))
sys.exit(1 if FAILURES else 0)
