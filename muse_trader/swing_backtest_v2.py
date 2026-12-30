"""Swing backtest v2: the B2c candidate plus the risk/execution layer
absorbed from Claude's breakout strategy (2026-12-30).

Arms (all: Setup B only, DIF>0, stop 1.5xATR, max hold 40d, cooldown 5d):
  v1_base       -- the v1.0 candidate, unchanged (reproduction check)
  v2_gap        -- + gap-chase protection (skip entry if next open is more
                   than 1xATR above the signal close)
  v2_gap_stall  -- + stall stop (exit at next open if held >= 10 days with
                   unrealized gain < 1xATR)

Each arm is reported two ways per segment:
  (a) the v1 flat yardstick ($2,000/trade, max 5 concurrent, max 2/day)
      for comparability with the v1.0 evidence table;
  (b) a risk-sized portfolio simulation (the sizing that would actually
      run): per-trade risk 0.5% of equity, position cap 20% of equity,
      total open committed risk <= 3% of equity, max 2 per sector,
      max 5 concurrent, max 2 entries/day, and a drawdown halt (no new
      entries while realized equity is more than 10% below its peak).
      Equity moves only on exits (no intraday mark-to-market), so the
      reported max drawdown understates the true path drawdown.

Same data protocol as v1: Alpaca IEX daily bars from 2021-06, entries
split TRAIN 2023-2024 / TEST 2025-2026, 2 bps slippage per side.
Earnings blackout is NOT in this backtest (no historical earnings
calendar in this pipeline); it is a forward-execution rule only.

Run on the Mac (Alpaca keys in env or ~/.alpaca/paper.env):
  python3 swing_backtest_v2.py
"""
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swing_strategy import generate_swing_trades  # noqa: E402
from swing_backtest import (CANDIDATES, FETCH_START, TEST, TRAIN,  # noqa: E402
                            fetch_daily, load_env, portfolio_filter, stats)

BASE = {"enable_a": False, "b_require_dif_pos": True, "stop_atr_b": 1.5}
ARMS = {
    "v1_base": dict(BASE),
    "v2_gap": dict(BASE, b_max_gap_atr=1.0),
    "v2_gap_stall": dict(BASE, b_max_gap_atr=1.0, b_stall_days=10,
                         b_stall_min_gain_atr=1.0),
}

SECTOR = {
    "SPY": "ETF", "QQQ": "ETF", "IWM": "ETF", "DIA": "ETF",
    "TQQQ": "ETF", "SQQQ": "ETF",
    "NVDA": "Semis", "AMD": "Semis", "AVGO": "Semis", "MU": "Semis",
    "MRVL": "Semis", "ARM": "Semis", "SMCI": "Semis", "INTC": "Semis",
    "AAPL": "BigTech", "MSFT": "BigTech", "AMZN": "BigTech",
    "META": "BigTech", "GOOGL": "BigTech", "ORCL": "BigTech",
    "CRM": "BigTech", "ADBE": "BigTech", "NFLX": "BigTech",
    "TSLA": "HighBeta", "COIN": "HighBeta", "MSTR": "HighBeta",
    "HOOD": "HighBeta", "APP": "HighBeta", "PLTR": "HighBeta",
    "RBLX": "HighBeta", "UBER": "HighBeta", "SHOP": "HighBeta",
    "NET": "HighBeta", "CRWD": "HighBeta", "PANW": "HighBeta",
    "SOFI": "HighBeta", "AFRM": "HighBeta", "IONQ": "HighBeta",
    "WMT": "Consumer", "COST": "Consumer", "JPM": "Finance",
}

REF_EQUITY = 10000.0
RISK_PER_TRADE = 0.005
MAX_POSITION_FRAC = 0.20
MAX_TOTAL_RISK_FRAC = 0.03
MAX_PER_SECTOR = 2
MAX_CONCURRENT = 5
MAX_ENTRIES_PER_DAY = 2
DD_HALT_FRAC = 0.10


def risk_sim(raw_trades, label):
    """Chronological risk-sized simulation over raw (unfiltered) trades."""
    equity = REF_EQUITY
    peak = REF_EQUITY
    maxdd = 0.0
    open_pos = []  # dicts: exit_time, notional, ret_pct, risk_amt, sector
    entries_per_day = Counter()
    taken, skipped = [], Counter()
    events = sorted(raw_trades, key=lambda x: x["entry_time"])
    for tr in events:
        # settle exits at or before this entry
        still = []
        for o in open_pos:
            if o["exit_time"] <= tr["entry_time"]:
                equity += o["notional"] * o["ret_pct"] / 100.0
                peak = max(peak, equity)
                maxdd = min(maxdd, equity - peak)
            else:
                still.append(o)
        open_pos = still
        if tr["stop_dist"] is None or tr["stop_dist"] <= 0:
            skipped["no_stop_dist"] += 1
            continue
        if equity < (1 - DD_HALT_FRAC) * peak:
            skipped["dd_halt"] += 1
            continue
        if len(open_pos) >= MAX_CONCURRENT:
            skipped["concurrent"] += 1
            continue
        d = tr["entry_time"].date()
        if entries_per_day[d] >= MAX_ENTRIES_PER_DAY:
            skipped["daily_cap"] += 1
            continue
        sector = SECTOR.get(tr["symbol"], "Other")
        if sum(1 for o in open_pos if o["sector"] == sector) >= MAX_PER_SECTOR:
            skipped["sector"] += 1
            continue
        stop_frac = tr["stop_dist"] / tr["entry_price"]
        open_risk = sum(o["risk_amt"] for o in open_pos)
        if open_risk + RISK_PER_TRADE * equity > MAX_TOTAL_RISK_FRAC * equity:
            skipped["total_risk"] += 1
            continue
        notional = min(RISK_PER_TRADE * equity / stop_frac,
                       MAX_POSITION_FRAC * equity)
        risk_amt = notional * stop_frac
        open_pos.append({"exit_time": tr["exit_time"], "notional": notional,
                         "ret_pct": tr["ret_pct"], "risk_amt": risk_amt,
                         "sector": sector})
        entries_per_day[d] += 1
        taken.append((tr, notional, risk_amt))
    for o in sorted(open_pos, key=lambda x: x["exit_time"]):
        equity += o["notional"] * o["ret_pct"] / 100.0
        peak = max(peak, equity)
        maxdd = min(maxdd, equity - peak)
    if not taken:
        print(f"[RISK {label}] no trades taken")
        return
    rs = [(tr["ret_pct"] / (tr["stop_dist"] / tr["entry_price"] * 100.0))
          for tr, _, _ in taken]
    wins = sum(1 for tr, _, _ in taken if tr["ret_pct"] > 0)
    print(f"[RISK {label}] taken={len(taken)} win={wins/len(taken)*100:.1f}% "
          f"expectancy_R={sum(rs)/len(rs):+.3f}R "
          f"final=${equity:,.2f} ({(equity/REF_EQUITY-1)*100:+.2f}%) "
          f"maxDD={maxdd/REF_EQUITY*100:.2f}% of ref equity "
          f"skipped={dict(skipped)}")


def main():
    key, secret = load_env()
    if not key or not secret:
        print("Alpaca keys not found in env or ~/.alpaca/paper.env")
        return 1
    end = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")
    print(f"Fetching {len(CANDIDATES)} candidates, daily bars from "
          f"{FETCH_START} (IEX)...")
    all_bars, all_days = {}, {}
    for sym in CANDIDATES:
        bars = fetch_daily(sym, key, secret, FETCH_START, end)
        if len(bars) < 250:
            continue
        all_bars[sym] = bars
        all_days[sym] = [b["t"].date() for b in bars]
    print(f"Usable symbols: {len(all_bars)}")

    def segment_dates(seg):
        lo, hi = seg
        return {sym: {d for d in days if lo <= d <= hi}
                for sym, days in all_days.items()}

    segments = {"TRAIN 2023-2024": segment_dates(TRAIN),
                "TEST 2025-2026 (out-of-sample)": segment_dates(TEST)}
    for arm_name, params in ARMS.items():
        print(f"\n==== ARM {arm_name} ====")
        for seg_name, seg in segments.items():
            raw = []
            for sym, bars in all_bars.items():
                raw.extend(generate_swing_trades(sym, bars, seg[sym],
                                                  params))
            accepted = portfolio_filter(raw)
            stats(accepted, seg_name + " FLAT")
            reasons = Counter(t["reason"] for t in accepted)
            print("  Exit reasons: " + ", ".join(
                f"{k}x{v}" for k, v in reasons.most_common()))
            risk_sim(raw, seg_name)
    print("\nCaveats: IEX daily bars (single-venue), split-adjusted only, "
          "2bps/slippage per side; risk sim marks equity only on exits, "
          "so its max drawdown understates the true path drawdown; "
          "earnings blackout not backtested (no historical calendar).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
