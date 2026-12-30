"""Daily-bar swing strategy (medium/short-term): Bollinger(20,2) + MACD(12,26,9),
long-only. The swing counterpart to the falsified 5-minute intraday design:
same indicator family, completely different noise/cost regime.

Rules:
  Signals at day close, fills at next day open. Stops fill intraday at the
  stop price using the daily low (a gap through the stop fills at the open).
  Holds span days to weeks; positions are NOT flattened at the close.

  Setup A (reversion): price tags the lower band, then reclaims it with the
  MACD histogram turning up ("reclaim" mode), or %B crosses up through a
  threshold within a few days of a band touch ("pctb" mode, the confirmation
  style that worked best intraday). Exit at the mid band; stop in ATRs.
  Setup B (trend): close crosses above the mid band with DIF above DEA
  (optionally DIF > 0). Exit on a close back below the mid band or a death
  cross; wider ATR stop; longer max hold.
  Optional regime gate: entries only when SPY closes above its long MA.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strategy import bollinger, macd, atr_series  # noqa: E402

SLIPPAGE = 0.0002  # 2 bps per side

DEFAULT_PARAMS = {
    "bb_period": 20, "bb_mult": 2.0,
    "macd_fast": 12, "macd_slow": 26, "macd_signal": 9,
    "atr_period": 14,
    "enable_a": True, "enable_b": True,
    "a_mode": "reclaim",          # "reclaim" | "pctb"
    "a_pctb_min": 0.2, "a_touch_lookback": 5,
    "a_require_hist_rise": True,
    "stop_atr_a": 1.5, "stop_atr_b": 2.0,
    "max_hold_a": 15, "max_hold_b": 40,
    "cooldown_days": 5,
    "b_require_dif_pos": False,
    "b_entry_window_days": 3,
    # v2 additions absorbed from Claude's breakout strategy (2026-12-30),
    # all default-off so v1 behavior is preserved exactly:
    "b_max_gap_atr": None,        # skip B entry if next open > signal close
                                  # + this many ATRs (chase protection)
    "b_stall_days": 0,            # if >0: exit a B position held this many
                                  # days with gain < b_stall_min_gain_atr ATRs
    "b_stall_min_gain_atr": 1.0,
}


def generate_swing_trades(symbol, bars, allowed_dates, params=None,
                          regime_ok_dates=None):
    """bars: continuous daily bars [{t,o,h,l,c,v}] ascending.
    allowed_dates: set of dates on which ENTRIES may occur (train/test split).
    regime_ok_dates: if given, entries only on these dates (e.g. SPY > MA200).
    Returns list of trade dicts (same shape as the intraday generator)."""
    p = dict(DEFAULT_PARAMS)
    if params:
        p.update(params)
    closes = [b["c"] for b in bars]
    lows = [b["l"] for b in bars]
    mid, upper, lower, pctb, bw = bollinger(closes, p["bb_period"], p["bb_mult"])
    dif, dea, hist = macd(closes, p["macd_fast"], p["macd_slow"], p["macd_signal"])
    atr = atr_series(bars, p["atr_period"])

    trades = []
    pos = None
    pending_exit = None
    cooldown_until = -1
    last_b_cross_consumed = -1
    n = len(bars)

    def close_trade(exit_price, exit_time, reason, entry):
        ret = (exit_price - entry["price"]) / entry["price"] * 100.0
        trades.append({
            "symbol": symbol, "setup": entry["setup"],
            "entry_time": entry["time"], "entry_price": entry["price"],
            "exit_time": exit_time, "exit_price": exit_price,
            "reason": reason, "ret_pct": ret,
            "bars_held": entry["bars_held"], "two_stage": False,
            "atr_entry": entry.get("atr_entry"),
            "stop_dist": entry["price"] - entry["stop"],
        })

    for i in range(1, n):
        b = bars[i]
        date = b["t"].date()

        # ---- manage open position ----
        if pos is not None:
            pos["bars_held"] += 1
            if pending_exit is not None:
                close_trade(b["o"] * (1 - SLIPPAGE), b["t"], pending_exit, pos)
                pos = None
                pending_exit = None
                cooldown_until = i + p["cooldown_days"]
                continue
            if b["l"] <= pos["stop"]:
                fill = pos["stop"] if b["o"] > pos["stop"] else b["o"]
                close_trade(fill * (1 - SLIPPAGE), b["t"], "stop", pos)
                pos = None
                cooldown_until = i + p["cooldown_days"]
                continue
            death_cross = (
                dif[i] is not None and dea[i] is not None
                and dif[i - 1] is not None and dea[i - 1] is not None
                and dif[i - 1] >= dea[i - 1] and dif[i] < dea[i]
            )
            if pos["setup"] == "A":
                if mid[i] is not None and b["c"] >= mid[i]:
                    pending_exit = "target_mid"
                elif death_cross:
                    pending_exit = "macd_cross"
                elif pos["bars_held"] >= p["max_hold_a"]:
                    pending_exit = "time_stop"
            else:
                if mid[i] is not None and b["c"] < mid[i]:
                    pending_exit = "below_mid"
                elif death_cross:
                    pending_exit = "macd_cross"
                elif (p["b_stall_days"] > 0
                        and pos["bars_held"] >= p["b_stall_days"]
                        and pos.get("atr_entry") is not None
                        and (b["c"] - pos["price"])
                        < p["b_stall_min_gain_atr"] * pos["atr_entry"]):
                    pending_exit = "stall_stop"
                elif pos["bars_held"] >= p["max_hold_b"]:
                    pending_exit = "time_stop"
            continue

        # ---- look for entries ----
        if date not in allowed_dates:
            continue
        if regime_ok_dates is not None and date not in regime_ok_dates:
            continue
        if i <= cooldown_until or i + 1 >= n:
            continue
        nxt = bars[i + 1]
        if (mid[i] is None or lower[i] is None or hist[i] is None
                or atr[i] is None):
            continue
        hist_rise = hist[i - 1] is not None and hist[i] > hist[i - 1]
        if not p["a_require_hist_rise"]:
            hist_rise = True

        setup = None
        if p["enable_a"] and hist_rise and closes[i] < mid[i]:
            if p["a_mode"] == "pctb":
                if (pctb[i] is not None and pctb[i - 1] is not None
                        and pctb[i] >= p["a_pctb_min"]
                        and pctb[i - 1] < p["a_pctb_min"]):
                    lb = p["a_touch_lookback"]
                    if any(lower[j] is not None and closes[j] <= lower[j]
                           for j in range(max(0, i - lb), i + 1)):
                        setup = "A"
            else:  # reclaim
                if (lower[i - 1] is not None and closes[i - 1] <= lower[i - 1]
                        and closes[i] > lower[i]):
                    setup = "A"
        b_cross = None
        if setup is None and p["enable_b"]:
            if (closes[i] > mid[i]
                    and dif[i] is not None and dea[i] is not None
                    and dif[i] > dea[i]
                    and (not p["b_require_dif_pos"] or dif[i] > 0)):
                w = p["b_entry_window_days"]
                for j in range(i, max(0, i - w) - 1, -1):
                    if j <= last_b_cross_consumed or j < 1:
                        break
                    if (mid[j - 1] is not None
                            and closes[j - 1] <= mid[j - 1]
                            and closes[j] > mid[j]):
                        b_cross = j
                        break
                if b_cross is not None:
                    setup = "B"
        if setup is None:
            continue

        if (setup == "B" and p["b_max_gap_atr"] is not None
                and nxt["o"] > closes[i] + p["b_max_gap_atr"] * atr[i]):
            # gap-chase protection: the open ran too far above the signal
            # close; cancel this entry (the cross is NOT consumed)
            continue

        entry_px = nxt["o"] * (1 + SLIPPAGE)
        stop_mult = p["stop_atr_a"] if setup == "A" else p["stop_atr_b"]
        pos = {
            "price": entry_px,
            "stop": entry_px - stop_mult * atr[i],
            "setup": setup,
            "time": nxt["t"],
            "bars_held": 0,
            "atr_entry": atr[i],
        }
        if setup == "B" and b_cross is not None:
            last_b_cross_consumed = b_cross
    if pos is not None:
        # force-close at the end of the data so open trades are not dropped
        last = bars[-1]
        close_trade(last["c"] * (1 - SLIPPAGE), last["t"], "end_of_data", pos)
    return trades
