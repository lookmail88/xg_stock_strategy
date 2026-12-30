"""Daily-bar swing backtest with a strict train/test protocol.

Fetch ~5.5 years of daily bars (IEX feed) for the 41-name liquid universe.
TRAIN segment (entries 2023-01-01..2024-12-31) is where variants may be
compared; TEST segment (entries 2025-01-01..2026-12-29) is reported as the
out-of-sample verdict, with a per-quarter stability breakdown.

Stats yardstick matches the intraday study: $2,000 flat notional per trade,
$10,000 reference equity, 2 bps slippage per side (inside the generator).
Portfolio filter: max 5 concurrent positions, max 2 entries per day,
one open position per symbol (the generator already enforces the last one).

Run on the Mac (Alpaca keys in env):
  python3 swing_backtest.py [--variant name,...]
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swing_strategy import generate_swing_trades  # noqa: E402
from strategy import ema_series  # noqa: E402

CANDIDATES = [
    "SPY", "QQQ", "IWM", "DIA", "TQQQ", "SQQQ",
    "AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOGL", "TSLA", "AMD", "AVGO",
    "MU", "MRVL", "ARM", "SMCI", "INTC", "ORCL", "CRM", "ADBE", "NFLX",
    "COIN", "MSTR", "HOOD", "APP", "PLTR", "RBLX", "UBER", "SHOP", "NET",
    "CRWD", "PANW", "SOFI", "AFRM", "IONQ", "WMT", "COST", "JPM",
]

VARIANTS = {
    "swingA1_reclaim": {"enable_b": False},
    "swingA2_pctb": {"enable_b": False, "a_mode": "pctb"},
    "swingB1_trend": {"enable_a": False},
    "swingB2_trend_difpos": {"enable_a": False, "b_require_dif_pos": True},
    "swingB2c_tightstop": {"enable_a": False, "b_require_dif_pos": True,
                           "stop_atr_b": 1.5},
    "swingB3_trend_regime": {"enable_a": False, "regime": 200},
    "swingAB_pctb_trend": {"a_mode": "pctb"},
    "swingAB_pctb_trend_regime": {"a_mode": "pctb", "regime": 200},
}

ET = ZoneInfo("America/New_York")
DATA_URL = "https://data.alpaca.markets/v2/stocks/{sym}/bars"
NOTIONAL = 2000.0
REF_EQUITY = 10000.0
MAX_CONCURRENT = 5
MAX_ENTRIES_PER_DAY = 2
FETCH_START = "2021-06-01"
TRAIN = (datetime(2023, 1, 1).date(), datetime(2024, 12, 31).date())
TEST = (datetime(2025, 1, 1).date(), datetime(2026, 12, 29).date())


def load_env():
    key = os.environ.get("APCA_API_KEY_ID")
    secret = os.environ.get("APCA_API_SECRET_KEY")
    if not key:
        for cand in (os.path.expanduser("~/.alpaca/paper.env"),
                     "/Users/pepper/.alpaca/paper.env"):
            if os.path.exists(cand):
                for line in open(cand):
                    line = line.strip()
                    if line.startswith("APCA_API_KEY_ID="):
                        key = line.split("=", 1)[1].strip().strip('"')
                    elif line.startswith("APCA_API_SECRET_KEY="):
                        secret = line.split("=", 1)[1].strip().strip('"')
                break
    return key, secret


def fetch_daily(symbol, key, secret, start, end):
    params = {
        "timeframe": "1Day", "start": start, "end": end,
        "limit": 10000, "adjustment": "split", "feed": "iex", "sort": "asc",
    }
    url = DATA_URL.format(sym=symbol) + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode())
    bars = []
    for raw in data.get("bars") or []:
        t = datetime.fromisoformat(raw["t"].replace("Z", "+00:00"))
        t = t.astimezone(ET).replace(hour=9, minute=30, second=0, microsecond=0)
        bars.append({"t": t, "o": raw["o"], "h": raw["h"], "l": raw["l"],
                     "c": raw["c"], "v": raw["v"]})
    return bars


def portfolio_filter(trades, max_concurrent=MAX_CONCURRENT,
                     max_entries=MAX_ENTRIES_PER_DAY):
    accepted = []
    open_positions = []
    entries_per_day = Counter()
    for tr in sorted(trades, key=lambda x: x["entry_time"]):
        open_positions = [o for o in open_positions
                           if o["exit_time"] > tr["entry_time"]]
        if len(open_positions) >= max_concurrent:
            continue
        d = tr["entry_time"].date()
        if entries_per_day[d] >= max_entries:
            continue
        entries_per_day[d] += 1
        open_positions.append(tr)
        accepted.append(tr)
    return sorted(accepted, key=lambda x: x["exit_time"])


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
    equity = 0.0
    peak = 0.0
    maxdd = 0.0
    for t in sorted(trades, key=lambda x: x["exit_time"]):
        equity += t["ret_pct"] / 100.0 * NOTIONAL
        peak = max(peak, equity)
        maxdd = min(maxdd, equity - peak)
    print(f"[{label}] trades={len(trades)} win={len(wins)/len(trades)*100:.1f}% "
          f"avgW={avg_w:+.2f}% avgL={avg_l:+.2f}% payoff={payoff:.2f} "
          f"expectancy={exp:+.3f}%/trade total=${total:+.2f} "
          f"({total/REF_EQUITY*100:+.2f}% of ref equity) "
          f"maxDD=${maxdd:.2f} ({maxdd/REF_EQUITY*100:.2f}%)")


def quarterly_breakdown(trades):
    by_q = {}
    for t in trades:
        q = f"{t['exit_time'].year}Q{(t['exit_time'].month - 1)//3 + 1}"
        by_q.setdefault(q, []).append(t)
    pos = 0
    for q in sorted(by_q):
        ts = by_q[q]
        tot = sum(t["ret_pct"] / 100.0 * NOTIONAL for t in ts)
        if tot > 0:
            pos += 1
        print(f"  {q}: trades={len(ts)} total=${tot:+.2f}")
    print(f"  positive quarters: {pos}/{len(by_q)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", type=str, default="")
    ap.add_argument("--max-concurrent", type=int, default=MAX_CONCURRENT)
    args = ap.parse_args()
    key, secret = load_env()
    if not key or not secret:
        print("Alpaca keys not found in env or ~/.alpaca/paper.env")
        return 1
    end = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")
    print(f"Fetching {len(CANDIDATES)} candidates, daily bars from {FETCH_START} (IEX)...")
    all_bars = {}
    all_days = {}
    for sym in CANDIDATES:
        bars = fetch_daily(sym, key, secret, FETCH_START, end)
        if len(bars) < 250:
            continue
        all_bars[sym] = bars
        all_days[sym] = [b["t"].date() for b in bars]
    print(f"Usable symbols: {len(all_bars)}")

    # SPY regime dates (close above its N-day EMA), computed once
    regime_cache = {}
    spy = all_bars.get("SPY")
    if spy:
        spy_closes = [b["c"] for b in spy]
        spy_dates = [b["t"].date() for b in spy]
        for n in (200,):
            ma = ema_series(spy_closes, n)
            regime_cache[n] = {spy_dates[i] for i in range(len(spy))
                               if ma[i] is not None and spy_closes[i] > ma[i]}

    def segment_dates(seg):
        lo, hi = seg
        out = {}
        for sym, days in all_days.items():
            out[sym] = {d for d in days if lo <= d <= hi}
        return out

    segments = {"TRAIN 2023-2024": segment_dates(TRAIN),
                "TEST 2025-2026 (out-of-sample)": segment_dates(TEST)}
    names = ([s.strip() for s in args.variant.split(",") if s.strip()]
             if args.variant else list(VARIANTS))
    for vname in names:
        params = dict(VARIANTS[vname])
        regime_n = params.pop("regime", None)
        regime_dates = regime_cache.get(regime_n) if regime_n else None
        print(f"\n==== VARIANT {vname} ====")
        for seg_name, seg in segments.items():
            raw = []
            for sym, bars in all_bars.items():
                raw.extend(generate_swing_trades(
                    sym, bars, seg[sym], params, regime_dates))
            accepted = portfolio_filter(raw, args.max_concurrent)
            stats(accepted, seg_name + " ALL")
            stats([t for t in accepted if t["setup"] == "A"],
                  seg_name + " A")
            stats([t for t in accepted if t["setup"] == "B"],
                  seg_name + " B")
            if seg_name.startswith("TEST"):
                quarterly_breakdown(accepted)
                reasons = Counter(t["reason"] for t in accepted)
                print("  Exit reasons: " + ", ".join(
                    f"{k}x{v}" for k, v in reasons.most_common()))
    print("\nCaveats: IEX daily bars (single-venue), split-adjusted only "
          "(dividends not adjusted), 2bps/slippage per side, signal exits "
          "fill at next day open, stops fill intraday at stop price.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
