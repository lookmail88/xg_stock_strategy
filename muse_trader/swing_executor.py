"""Forward executor for the Muse swing strategy v2.0 (paper account only).

Daily cycle, run on the Mac where the Alpaca paper keys live:
  python3 swing_executor.py scan [--dry-run]
      After the close: compute v2 signals on the latest daily bars.
      - Signal exits for sleeve positions (close below mid band, MACD
        death cross, stall stop, 40-day time stop) are submitted as
        market-on-open sells for the next session.
      - New entries (mid-band cross within 3 days + DIF>DEA + DIF>0,
        one entry per cross, 5-day cooldown after an exit) are submitted
        as limit-on-open orders capped at signal close + 1xATR (the
        gap-chase protection), sized by the risk layer: 0.5% of sleeve
        equity at risk per trade, 20% position cap, total open risk
        <= 3%, max 2 per sector, max 5 concurrent, max 2 entries/day,
        drawdown halt at -10% from the sleeve equity peak.
      - New notionals are additionally capped by the account's actual
        cash; symbols held outside the sleeve (legacy positions) are
        never touched.
  python3 swing_executor.py morning [--dry-run]
      After the open: match fills of yesterday's sleeve orders, attach
      GTC stop orders (entry - 1.5xATR) to filled entries, and record
      exits (stop fills and signal-exit fills) into the sleeve ledger.

Safety: asserts the paper endpoint; every order carries a
client_order_id starting with "muse-swing-"; the state file's
"enabled" flag is the kill switch (set it to false to stop new orders).
Earnings blackout (spec v2.0) is not yet wired: this pipeline has no
earnings calendar, so entries are NOT earnings-screened for now.
"""
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strategy import atr_series, bollinger, macd  # noqa: E402
from swing_backtest import CANDIDATES, fetch_daily, load_env  # noqa: E402
from swing_backtest_v2 import SECTOR  # noqa: E402

PAPER_URL = "https://paper-api.alpaca.markets"
STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "swing_state.json")
PREFIX = "muse-swing-"
START_EQUITY = 10000.0
RISK_PER_TRADE = 0.005
MAX_POSITION_FRAC = 0.20
MAX_TOTAL_RISK_FRAC = 0.03
MAX_PER_SECTOR = 2
MAX_CONCURRENT = 5
MAX_ENTRIES_PER_DAY = 2
DD_HALT_FRAC = 0.10
STOP_ATR = 1.5
GAP_ATR = 1.0
STALL_DAYS = 10
STALL_MIN_GAIN_ATR = 1.0
MAX_HOLD = 40
COOLDOWN_DAYS = 5
FETCH_START = "2021-06-01"


def api(key, secret, method, path, body=None):
    req = urllib.request.Request(
        PAPER_URL + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret,
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read().decode()
    return json.loads(raw) if raw else {}


def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH) as f:
            return json.load(f)
    return {"enabled": True, "equity": START_EQUITY, "peak": START_EQUITY,
            "positions": {}, "pending_entries": {}, "pending_exits": {},
            "last_cross": {}, "cooldown_until": {}, "trades": []}


def save_state(st):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, STATE_PATH)


def log(msg):
    print(f"[{datetime.now().isoformat(timespec='seconds')}] {msg}")


def indicators(bars):
    closes = [b["c"] for b in bars]
    mid, upper, lower, pctb, bw = bollinger(closes, 20, 2.0)
    dif, dea, hist = macd(closes, 12, 26, 9)
    atr = atr_series(bars, 14)
    return closes, mid, dif, dea, atr


def scan(key, secret, dry_run):
    assert PAPER_URL.startswith("https://paper-api"), "paper endpoint only"
    st = load_state()
    if not st["enabled"]:
        log("kill switch off (enabled=false); no scan")
        return 0
    end = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")
    account = api(key, secret, "GET", "/v2/account")
    cash = float(account["cash"])
    acct_positions = {p["symbol"]: float(p["qty"])
                      for p in api(key, secret, "GET", "/v2/positions")}
    today = datetime.now().strftime("%Y-%m-%d")
    placed = []

    # ---------- exits for sleeve positions ----------
    for sym, pos in list(st["positions"].items()):
        bars = fetch_daily(sym, key, secret, FETCH_START, end)
        closes, mid, dif, dea, atr = indicators(bars)
        i = len(bars) - 1
        held = sum(1 for b in bars if b["t"].date() > pos["entry_date"])
        reason = None
        if mid[i] is not None and closes[i] < mid[i]:
            reason = "below_mid"
        elif (dif[i] is not None and dea[i] is not None
                and dif[i - 1] >= dea[i - 1] and dif[i] < dea[i]):
            reason = "macd_cross"
        elif (held >= STALL_DAYS
                and (closes[i] - pos["entry_price"])
                < STALL_MIN_GAIN_ATR * pos["atr_entry"]):
            reason = "stall_stop"
        elif held >= MAX_HOLD:
            reason = "time_stop"
        if reason is None:
            continue
        body = {"symbol": sym, "qty": str(pos["qty"]), "side": "sell",
                "type": "market", "time_in_force": "opg",
                "client_order_id": f"{PREFIX}{today}-{sym}-out-{reason}"}
        if dry_run:
            log(f"DRY exit {sym} x{pos['qty']} ({reason})")
        else:
            api(key, secret, "POST", "/v2/orders", body)
            st["pending_exits"][sym] = {"reason": reason,
                                        "qty": pos["qty"]}
            log(f"exit order placed {sym} x{pos['qty']} ({reason})")
        placed.append(("exit", sym, reason))

    # ---------- entries ----------
    if st["equity"] < (1 - DD_HALT_FRAC) * st["peak"]:
        log(f"drawdown halt: equity {st['equity']:.2f} vs peak "
            f"{st['peak']:.2f}; no new entries")
        save_state(st)
        return 0
    open_risk = sum(p["notional"] * p["stop_frac"]
                    for p in st["positions"].values())
    n_open = len(st["positions"]) + len(st["pending_entries"])
    entries_today = 0
    cash_budget = cash * 0.98
    for sym in CANDIDATES:
        if entries_today >= MAX_ENTRIES_PER_DAY or n_open >= MAX_CONCURRENT:
            break
        if sym in st["positions"] or sym in st["pending_entries"]:
            continue
        if sym in acct_positions:
            continue  # legacy-held outside the sleeve; never touch
        if st["cooldown_until"].get(sym, "") >= today:
            continue
        bars = fetch_daily(sym, key, secret, FETCH_START, end)
        if len(bars) < 250:
            continue
        closes, mid, dif, dea, atr = indicators(bars)
        i = len(bars) - 1
        if (mid[i] is None or dif[i] is None or dea[i] is None
                or atr[i] is None or closes[i] <= mid[i]
                or not (dif[i] > dea[i] and dif[i] > 0)):
            continue
        cross_j = None
        for j in range(i, max(0, i - 3) - 1, -1):
            if j < 1:
                break
            if (mid[j - 1] is not None and closes[j - 1] <= mid[j - 1]
                    and closes[j] > mid[j]):
                cross_j = j
                break
        if cross_j is None:
            continue
        cross_date = bars[cross_j]["t"].date().isoformat()
        if st["last_cross"].get(sym) == cross_date:
            continue  # this cross already used
        sector = SECTOR.get(sym, "Other")
        sector_n = sum(1 for s, p in st["positions"].items()
                       if SECTOR.get(s, "Other") == sector)
        if sector_n >= MAX_PER_SECTOR:
            log(f"skip {sym}: sector cap ({sector})")
            continue
        stop_frac = STOP_ATR * atr[i] / closes[i]
        if open_risk + RISK_PER_TRADE * st["equity"] \
                > MAX_TOTAL_RISK_FRAC * st["equity"]:
            log(f"skip {sym}: total risk cap")
            continue
        notional = min(RISK_PER_TRADE * st["equity"] / stop_frac,
                       MAX_POSITION_FRAC * st["equity"])
        if notional > cash_budget:
            log(f"skip {sym}: notional ${notional:,.0f} exceeds free "
                f"cash budget ${cash_budget:,.0f}")
            continue
        qty = int(notional // closes[i])
        if qty < 1:
            log(f"skip {sym}: qty < 1")
            continue
        limit_px = round(closes[i] + GAP_ATR * atr[i], 2)
        body = {"symbol": sym, "qty": str(qty), "side": "buy",
                "type": "limit", "time_in_force": "opg",
                "limit_price": str(limit_px),
                "client_order_id": f"{PREFIX}{today}-{sym}-in"}
        if dry_run:
            log(f"DRY entry {sym} x{qty} limit {limit_px} "
                f"(close {closes[i]:.2f}, ATR {atr[i]:.2f}, "
                f"notional ${qty * closes[i]:,.0f})")
        else:
            api(key, secret, "POST", "/v2/orders", body)
            st["pending_entries"][sym] = {
                "signal_date": today, "atr_entry": atr[i],
                "limit_price": limit_px, "qty": qty,
                "notional": qty * closes[i], "stop_frac": stop_frac,
                "cross_date": cross_date}
            st["last_cross"][sym] = cross_date
            log(f"entry order placed {sym} x{qty} limit {limit_px}")
        open_risk += qty * closes[i] * stop_frac
        cash_budget -= qty * closes[i]
        n_open += 1
        entries_today += 1
        placed.append(("entry", sym, qty))
    if not dry_run:
        save_state(st)
    log(f"scan done: {len(placed)} order(s)"
        + (" (dry run)" if dry_run else ""))
    return 0


def morning(key, secret, dry_run):
    assert PAPER_URL.startswith("https://paper-api"), "paper endpoint only"
    st = load_state()
    orders = api(key, secret, "GET",
                 "/v2/orders?status=all&limit=500&direction=desc")
    ours = {o["client_order_id"]: o for o in orders
            if (o.get("client_order_id") or "").startswith(PREFIX)}
    # filled entries -> attach GTC stops
    for sym, pend in list(st["pending_entries"].items()):
        o = next((o for o in ours.values()
                  if o["client_order_id"].endswith(f"-{sym}-in")), None)
        if o is None:
            continue
        if o["status"] == "filled":
            fill = float(o["filled_avg_price"])
            qty = int(float(o["filled_qty"]))
            stop_px = round(fill - STOP_ATR * pend["atr_entry"], 2)
            body = {"symbol": sym, "qty": str(qty), "side": "sell",
                    "type": "stop", "time_in_force": "gtc",
                    "stop_price": str(stop_px),
                    "client_order_id":
                        f"{PREFIX}{o['client_order_id']}-stop"}
            if dry_run:
                log(f"DRY stop {sym} x{qty} @ {stop_px} (fill {fill})")
            else:
                api(key, secret, "POST", "/v2/orders", body)
                st["positions"][sym] = {
                    "qty": qty, "entry_price": fill,
                    "entry_date": o["filled_at"][:10],
                    "atr_entry": pend["atr_entry"],
                    "notional": pend["notional"],
                    "stop_frac": pend["stop_frac"], "stop_price": stop_px}
                log(f"filled {sym} x{qty} @ {fill}; stop @ {stop_px}")
        elif o["status"] in ("canceled", "expired", "rejected"):
            log(f"entry not filled {sym}: {o['status']}")
            st["last_cross"].pop(sym, None)  # cross may be retried fresh
        else:
            continue
        if not dry_run:
            del st["pending_entries"][sym]
    # exits: position gone from the account -> find the closing fill
    acct_positions = {p["symbol"] for p in
                      api(key, secret, "GET", "/v2/positions")}
    for sym, pos in list(st["positions"].items()):
        if sym in acct_positions:
            continue
        sells = [o for o in ours.values()
                 if o["symbol"] == sym and o["side"] == "sell"
                 and o["status"] == "filled"]
        if not sells:
            continue
        o = max(sells, key=lambda x: x.get("filled_at") or "")
        fill = float(o["filled_avg_price"])
        pnl = pos["notional"] * (fill - pos["entry_price"]) \
            / pos["entry_price"]
        st["equity"] += pnl
        st["peak"] = max(st["peak"], st["equity"])
        reason = ("stop" if "-stop" in o["client_order_id"]
                  else st["pending_exits"].get(sym, {}).get(
                      "reason", "exit"))
        st["trades"].append({"symbol": sym, "entry": pos["entry_price"],
                             "exit": fill, "pnl": round(pnl, 2),
                             "reason": reason,
                             "exit_date": (o.get("filled_at") or "")[:10]})
        # cooldown: 5 trading days approximated as 7 calendar days
        until = (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d")
        st["cooldown_until"][sym] = until
        st["pending_exits"].pop(sym, None)
        if not dry_run:
            del st["positions"][sym]
        log(f"closed {sym} @ {fill} pnl ${pnl:+.2f} ({reason}); "
            f"sleeve equity ${st['equity']:,.2f}")
    if not dry_run:
        save_state(st)
    return 0


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("scan", "morning"):
        print("usage: swing_executor.py scan|morning [--dry-run]")
        return 2
    key, secret = load_env()
    if not key or not secret:
        print("Alpaca keys not found")
        return 1
    dry = "--dry-run" in sys.argv
    if sys.argv[1] == "scan":
        return scan(key, secret, dry)
    return morning(key, secret, dry)


if __name__ == "__main__":
    sys.exit(main())
