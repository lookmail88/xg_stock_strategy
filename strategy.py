"""MACD + Bollinger Bands intraday strategy core (long-only).

Pure stdlib. Indicators are computed on the continuous multi-day bar series
(so MACD/BB are warmed up by prior days); VWAP resets each ET trading day.
No lookahead: signals are evaluated at a bar's close and filled at the next
bar's open. Stop exits fill intrabar at the stop price. All positions are
flattened into the close (intraday only, never overnight).

Parameter defaults reproduce v1. Key knobs (see FRAMEWORK.md):
  a_hist_bars    MACD histogram must rise for this many consecutive bars
  a_pctb_min     if set, Setup A enters on %B crossing up through this level
                 after a lower-band touch within a_touch_lookback bars,
                 instead of v1's "prev close below band, this close inside"
  a_touch_lookback  touch window for the generalized/%B entry modes
  a_no_new_low   require the dip's lowest low to be >=2 bars old
  a_max_per_day  cap Setup A entries per symbol per day
  a_stop_mode    "atr": stop = entry - stop_atr_a x ATR.
                 "structure": stop = dip low - a_structure_buffer_atr x ATR,
                 capped at a_stop_cap_atr x ATR below entry (v3b)
  a_two_stage    v3a: at the mid band, sell half at next open, move the stop
                 on the rest to breakeven, target the upper band; MACD death
                 cross / time stop / EOD still apply to the remainder
  b_bw_lookback  Setup B bandwidth-expansion lookback (0 disables the check)
  bar_minutes    bar size; flatten triggers on the last bar ending by 16:00
"""
from datetime import time as dtime, timedelta

# ---------------- indicators ----------------

def ema_series(values, period):
    out = [None] * len(values)
    if len(values) < period:
        return out
    k = 2.0 / (period + 1)
    sma = sum(values[:period]) / period
    out[period - 1] = sma
    prev = sma
    for i in range(period, len(values)):
        prev = values[i] * k + prev * (1 - k)
        out[i] = prev
    return out


def bollinger(closes, period=20, mult=2.0):
    n = len(closes)
    mid = [None] * n
    upper = [None] * n
    lower = [None] * n
    pctb = [None] * n
    bandwidth = [None] * n
    for i in range(period - 1, n):
        window = closes[i - period + 1: i + 1]
        m = sum(window) / period
        var = sum((x - m) ** 2 for x in window) / period
        sd = var ** 0.5
        u = m + mult * sd
        l = m - mult * sd
        mid[i] = m
        upper[i] = u
        lower[i] = l
        if u > l:
            pctb[i] = (closes[i] - l) / (u - l)
        if m:
            bandwidth[i] = (u - l) / m
    return mid, upper, lower, pctb, bandwidth


def macd(closes, fast=12, slow=26, signal=9):
    n = len(closes)
    ef = ema_series(closes, fast)
    es = ema_series(closes, slow)
    dif = [None] * n
    for i in range(n):
        if ef[i] is not None and es[i] is not None:
            dif[i] = ef[i] - es[i]
    dea = [None] * n
    start = next((i for i, v in enumerate(dif) if v is not None), None)
    if start is not None:
        sub = ema_series(dif[start:], signal)
        for j, v in enumerate(sub):
            dea[start + j] = v
    hist = [None] * n
    for i in range(n):
        if dif[i] is not None and dea[i] is not None:
            hist[i] = dif[i] - dea[i]
    return dif, dea, hist


def atr_series(bars, period=14):
    n = len(bars)
    tr = [0.0] * n
    for i in range(n):
        h, l = bars[i]["h"], bars[i]["l"]
        if i == 0:
            tr[i] = h - l
        else:
            pc = bars[i - 1]["c"]
            tr[i] = max(h - l, abs(h - pc), abs(l - pc))
    out = [None] * n
    if n >= period:
        first = sum(tr[:period]) / period
        out[period - 1] = first
        prev = first
        for i in range(period, n):
            prev = (prev * (period - 1) + tr[i]) / period
            out[i] = prev
    return out


def vwap_series(bars):
    """bars: full continuous series; VWAP resets when the ET date changes."""
    out = [None] * len(bars)
    cum_pv = 0.0
    cum_v = 0.0
    cur_date = None
    for i, b in enumerate(bars):
        d = b["t"].date()
        if d != cur_date:
            cur_date = d
            cum_pv = 0.0
            cum_v = 0.0
        tp = (b["h"] + b["l"] + b["c"]) / 3.0
        cum_pv += tp * b["v"]
        cum_v += b["v"]
        out[i] = cum_pv / cum_v if cum_v > 0 else b["c"]
    return out


def resample_bars(bars, minutes):
    """Aggregate a bar series into N-minute bars (ET clock buckets)."""
    out = []
    cur = None
    cur_key = None
    for b in bars:
        t = b["t"]
        bucket_min = (t.hour * 60 + t.minute) // minutes * minutes
        key = (t.date(), bucket_min)
        if key != cur_key:
            if cur is not None:
                out.append(cur)
            bt = t.replace(hour=bucket_min // 60, minute=bucket_min % 60,
                           second=0, microsecond=0)
            cur = {"t": bt, "o": b["o"], "h": b["h"], "l": b["l"],
                   "c": b["c"], "v": b["v"]}
            cur_key = key
        else:
            cur["h"] = max(cur["h"], b["h"])
            cur["l"] = min(cur["l"], b["l"])
            cur["c"] = b["c"]
            cur["v"] += b["v"]
    if cur is not None:
        out.append(cur)
    return out


# ---------------- trade generation ----------------

REG_OPEN = dtime(9, 30)
ENTRY_START = dtime(9, 45)
ENTRY_LAST_SIGNAL = dtime(15, 20)
FLATTEN = dtime(15, 55)
SLIPPAGE = 0.0002  # 2 bps per side

DEFAULT_PARAMS = {
    "bb_period": 20, "bb_mult": 2.0,
    "macd_fast": 12, "macd_slow": 26, "macd_signal": 9,
    "atr_period": 14,
    "stop_atr_a": 1.0, "stop_atr_b": 1.5,
    "max_hold_a": 30, "max_hold_b": 48,
    "cooldown_bars": 3,
    "a_hist_bars": 1,
    "a_pctb_min": None,
    "a_touch_lookback": 1,
    "a_no_new_low": False,
    "a_nnl_lookback": 10,
    "a_max_per_day": None,
    "a_stop_mode": "atr",
    "a_structure_buffer_atr": 0.25,
    "a_stop_cap_atr": 2.0,
    "a_two_stage": False,
    "enable_a": True,
    "b_bw_lookback": 5,
    "b_entry_window": 1,
    "b_require_dif_pos": True,
    "bar_minutes": 5,
}


def _is_regular(b):
    return REG_OPEN <= b["t"].time() < dtime(16, 0)


def _hist_rising(hist, i, bars_needed):
    if i - bars_needed < 0:
        return False
    for k in range(bars_needed):
        a, b = hist[i - k - 1], hist[i - k]
        if a is None or b is None or not (b > a):
            return False
    return True


def _b_signal(i, closes, mid, dif, dea, bw, vwap, p, last_consumed):
    """Setup B (trend): a mid-band up-cross within the entry window that has
    not already been consumed by an earlier entry; price still above the mid
    band and VWAP; DIF above DEA (and above zero unless relaxed); bandwidth
    expanding when that check is enabled. Returns the cross bar index."""
    if dif[i] is None or dea[i] is None or mid[i] is None:
        return None
    if not (dif[i] > dea[i]):
        return None
    if p["b_require_dif_pos"] and not (dif[i] > 0):
        return None
    if not (closes[i] > mid[i]):
        return None
    if vwap[i] is None or not (closes[i] > vwap[i]):
        return None
    if p["b_bw_lookback"] != 0:
        lb = p["b_bw_lookback"]
        if (i < lb or bw[i] is None or bw[i - lb] is None
                or not (bw[i] > bw[i - lb])):
            return None
    w = p["b_entry_window"]
    for j in range(i, max(0, i - w) - 1, -1):
        if j <= last_consumed or j < 1:
            break
        if (mid[j - 1] is not None and mid[j] is not None
                and closes[j - 1] <= mid[j - 1] and closes[j] > mid[j]):
            return j
    return None


def generate_trades(symbol, bars, allowed_dates, params=None):
    """bars: continuous list of {t(datetime, ET), o,h,l,c,v} sorted ascending.
    allowed_dates: set of ET dates on which this symbol may be traded
    (output of the universe-selection layer). Returns list of trade dicts."""
    p = dict(DEFAULT_PARAMS)
    if params:
        p.update(params)
    closes = [b["c"] for b in bars]
    lows = [b["l"] for b in bars]
    mid, upper, lower, pctb, bw = bollinger(closes, p["bb_period"], p["bb_mult"])
    dif, dea, hist = macd(closes, p["macd_fast"], p["macd_slow"], p["macd_signal"])
    atr = atr_series(bars, p["atr_period"])
    vwap = vwap_series(bars)

    trades = []
    pos = None
    pending_exit = None
    pending_partial = False
    cooldown_until = -1
    day_setup_count = {}
    last_b_cross_consumed = -1
    n = len(bars)

    def close_trade(exit_price, exit_time, reason, entry):
        leg_ret = (exit_price - entry["price"]) / entry["price"] * 100.0
        if entry.get("leg1_ret") is not None:
            ret = 0.5 * entry["leg1_ret"] + 0.5 * leg_ret
            reason = "two_stage+" + reason
        else:
            ret = leg_ret
        trades.append({
            "symbol": symbol, "setup": entry["setup"],
            "entry_time": entry["time"], "entry_price": entry["price"],
            "exit_time": exit_time, "exit_price": exit_price,
            "reason": reason, "ret_pct": ret,
            "bars_held": entry["bars_held"],
            "two_stage": entry.get("leg1_ret") is not None,
        })

    for i in range(1, n):
        b = bars[i]
        if not _is_regular(b):
            continue
        date = b["t"].date()
        t = b["t"].time()
        bar_end = (b["t"] + timedelta(minutes=p["bar_minutes"])).time()

        # ---- manage open position ----
        if pos is not None:
            pos["bars_held"] += 1
            if pending_exit is not None:
                px = b["o"] * (1 - SLIPPAGE)
                close_trade(px, b["t"], pending_exit, pos)
                pos = None
                pending_exit = None
                cooldown_until = i + p["cooldown_bars"]
                continue
            if pending_partial:
                pending_partial = False
                if b["o"] <= pos["stop"]:
                    # gapped through the original stop at the open: the whole
                    # position is treated as stopped out at the open
                    close_trade(b["o"] * (1 - SLIPPAGE), b["t"], "stop", pos)
                    pos = None
                    cooldown_until = i + p["cooldown_bars"]
                    continue
                leg1_px = b["o"] * (1 - SLIPPAGE)
                pos["leg1_ret"] = (leg1_px - pos["price"]) / pos["price"] * 100.0
                pos["stage"] = 2
                pos["stop"] = pos["price"]  # breakeven on the remainder
            if b["l"] <= pos["stop"]:
                fill = pos["stop"] if b["o"] > pos["stop"] else b["o"]
                reason = "stop_be" if pos.get("stage") == 2 else "stop"
                close_trade(fill * (1 - SLIPPAGE), b["t"], reason, pos)
                pos = None
                cooldown_until = i + p["cooldown_bars"]
                continue
            if bar_end > FLATTEN:
                close_trade(b["c"] * (1 - SLIPPAGE), b["t"], "eod", pos)
                pos = None
                cooldown_until = i + p["cooldown_bars"]
                continue
            death_cross = (
                dif[i] is not None and dea[i] is not None
                and dif[i - 1] is not None and dea[i - 1] is not None
                and dif[i - 1] >= dea[i - 1] and dif[i] < dea[i]
            )
            if pos["setup"] == "A":
                if pos.get("stage") == 2:
                    if upper[i] is not None and b["c"] >= upper[i]:
                        pending_exit = "target_upper"
                    elif death_cross:
                        pending_exit = "macd_cross"
                    elif pos["bars_held"] >= p["max_hold_a"]:
                        pending_exit = "time_stop"
                elif mid[i] is not None and b["c"] >= mid[i]:
                    if p["a_two_stage"]:
                        pending_partial = True
                    else:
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
                elif pos["bars_held"] >= p["max_hold_b"]:
                    pending_exit = "time_stop"
            continue

        # ---- look for entries ----
        if date not in allowed_dates:
            continue
        if i <= cooldown_until:
            continue
        if not (ENTRY_START <= t <= ENTRY_LAST_SIGNAL):
            continue
        if i + 1 >= n:
            continue
        nxt = bars[i + 1]
        if nxt["t"].date() != date or not _is_regular(nxt):
            continue
        if (mid[i] is None or lower[i] is None or hist[i] is None
                or atr[i] is None or bw[i] is None):
            continue

        setup = None
        dip_low = None
        # ---- Setup A: mean reversion off the lower band ----
        a_ok = False
        if p["enable_a"] and _hist_rising(hist, i, p["a_hist_bars"]) and closes[i] < mid[i]:
            if p["a_pctb_min"] is not None:
                if (pctb[i] is not None and pctb[i - 1] is not None
                        and pctb[i] >= p["a_pctb_min"]
                        and pctb[i - 1] < p["a_pctb_min"]):
                    lb = p["a_touch_lookback"]
                    win = range(max(0, i - lb), i + 1)
                    touched = any(
                        lower[j] is not None and closes[j] <= lower[j]
                        for j in win)
                    if touched:
                        a_ok = True
                        dip_low = min(lows[j] for j in win)
            elif p["a_touch_lookback"] and p["a_touch_lookback"] > 1:
                lb = p["a_touch_lookback"]
                win = range(max(0, i - lb), i + 1)
                touched = any(
                    lower[j] is not None and closes[j] <= lower[j]
                    for j in win)
                a_ok = (touched and closes[i] > lower[i]
                        and closes[i] > closes[i - 1])
                if a_ok:
                    dip_low = min(lows[j] for j in win)
            else:
                if (lower[i - 1] is not None and closes[i - 1] <= lower[i - 1]
                        and closes[i] > lower[i]):
                    a_ok = True
                    dip_low = lows[i - 1]
            if a_ok and p["a_no_new_low"]:
                lb = p["a_nnl_lookback"]
                window = lows[max(0, i - lb + 1): i + 1]
                dip_idx = max(0, i - lb + 1) + window.index(min(window))
                if i - dip_idx < 2:
                    a_ok = False
            if a_ok and p["a_max_per_day"] is not None:
                if day_setup_count.get((date, "A"), 0) >= p["a_max_per_day"]:
                    a_ok = False
        b_cross = None
        if a_ok:
            setup = "A"
        else:
            # ---- Setup B: trend cross above the mid band ----
            b_cross = _b_signal(i, closes, mid, dif, dea, bw, vwap, p,
                                last_b_cross_consumed)
            if b_cross is not None:
                setup = "B"
        if setup is None:
            continue

        entry_px = nxt["o"] * (1 + SLIPPAGE)
        if setup == "A" and p["a_stop_mode"] == "structure" and dip_low is not None:
            stop = dip_low - p["a_structure_buffer_atr"] * atr[i]
            stop = max(stop, entry_px - p["a_stop_cap_atr"] * atr[i])
        else:
            stop_mult = p["stop_atr_a"] if setup == "A" else p["stop_atr_b"]
            stop = entry_px - stop_mult * atr[i]
        pos = {
            "price": entry_px,
            "stop": stop,
            "setup": setup,
            "time": nxt["t"],
            "bars_held": 0,
            "stage": 1,
            "leg1_ret": None,
        }
        if setup == "B" and b_cross is not None:
            last_b_cross_consumed = b_cross
        key = (date, setup)
        day_setup_count[key] = day_setup_count.get(key, 0) + 1
    return trades
