"""Standalone self-test for the daily swing strategy. Run: python3 test_swing.py"""
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, ".")
from swing_strategy import generate_swing_trades  # noqa: E402

ET = ZoneInfo("America/New_York")
failures = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        failures.append(name)


def make_bars(day_closes, start=datetime(2023, 1, 2, 9, 30, tzinfo=ET)):
    bars = []
    d = start
    for c in day_closes:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        bars.append({"t": d, "o": c, "h": c * 1.01, "l": c * 0.99,
                     "c": c, "v": 100000})
        d += timedelta(days=1)
    return bars


# Noisy warmup: bands ~98/102 around mid 100
warm = [101.0 if i % 2 == 0 else 99.0 for i in range(60)]

# --- Setup A: dip below the lower band, then reclaim ---
dip = [96.0, 99.0, 100.0, 100.5, 101.0, 100.0, 99.0, 100.0]
bars_a = make_bars(warm + dip)
allowed_a = {b["t"].date() for b in bars_a[-len(dip) - 1:]}
a1 = generate_swing_trades("TEST", bars_a, allowed_a, {"enable_b": False})
check("swing A reclaim fires", len(a1) == 1 and a1[0]["setup"] == "A")
check("swing A exits at mid target",
      a1 and a1[0]["reason"] == "target_mid" and a1[0]["ret_pct"] > 0)
a2 = generate_swing_trades("TEST", bars_a, allowed_a,
                           {"enable_b": False, "a_mode": "pctb"})
check("swing A pctb mode fires", len(a2) >= 1 and a2[0]["setup"] == "A")

# --- Setup B: flat, then a steady uptrend crossing the mid band ---
trend = [100.2, 101.5, 103.0, 104.5, 106.0, 107.5, 109.0, 110.0, 108.0, 106.0]
bars_b = make_bars(warm + trend)
allowed_b = {b["t"].date() for b in bars_b[-len(trend):]}
b1 = generate_swing_trades("TEST", bars_b, allowed_b, {"enable_a": False})
check("swing B fires on uptrend", len(b1) >= 1 and b1[0]["setup"] == "B")
check("swing B trade spans multiple days",
      b1 and b1[0]["bars_held"] >= 2)

# --- Flat series: nothing ---
flat = make_bars([100.0] * 90)
check("no trades on flat series",
      generate_swing_trades("TEST", flat,
                            {b["t"].date() for b in flat}, {}) == [])

# --- Regime gate blocks entries on non-regime dates ---
regime_blocked = generate_swing_trades(
    "TEST", bars_a, allowed_a, {"enable_b": False},
    regime_ok_dates=set())
check("regime gate blocks all entries", regime_blocked == [])

# --- v2: gap-chase protection cancels entries whose open gaps too far ---
# Synthetic bars have o == c, so in the rising trend every next open sits
# above the signal close; a 0.01-ATR allowance must cancel all B entries.
gap_blocked = generate_swing_trades(
    "TEST", bars_b, allowed_b,
    {"enable_a": False, "b_max_gap_atr": 0.01})
check("gap protection cancels gapped entries", gap_blocked == [])
gap_free = generate_swing_trades(
    "TEST", bars_b, allowed_b,
    {"enable_a": False, "b_max_gap_atr": 100.0})
check("gap protection with wide allowance keeps entries",
      len(gap_free) >= 1 and gap_free[0]["setup"] == "B")

# --- v2: stall stop exits a position that goes nowhere ---
stall_path = [100.2, 101.5, 103.0, 104.5] + [104.6 + 0.05 * k
                                              for k in range(20)]
bars_s = make_bars(warm + stall_path)
allowed_s = {b["t"].date() for b in bars_s[-len(stall_path):]}
stall_on = generate_swing_trades(
    "TEST", bars_s, allowed_s,
    {"enable_a": False, "b_stall_days": 10, "b_stall_min_gain_atr": 1.0})
check("stall stop fires on a stalled position",
      any(t["reason"] == "stall_stop" for t in stall_on))
stall_off = generate_swing_trades(
    "TEST", bars_s, allowed_s, {"enable_a": False})
check("stall stop off by default",
      all(t["reason"] != "stall_stop" for t in stall_off))

print(f"\n{len(failures)} failure(s)")
sys.exit(1 if failures else 0)
