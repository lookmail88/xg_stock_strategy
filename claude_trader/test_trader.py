"""离线自测：用假券商和合成行情，不连接 Alpaca。python3 claude_trader/test_trader.py"""
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import trader as T  # noqa: E402

ALL_DAYS = [d for d in (date(2024, 1, 1) + timedelta(i) for i in range(1200))
            if d.weekday() < 5]
D0, D1, D2 = date(2026, 3, 3), date(2026, 3, 4), date(2026, 3, 5)


def when(d, h, m=0):
    return datetime(d.year, d.month, d.day, h, m, tzinfo=T.ET)


def series(end, breakout):
    """缓慢上涨、末段收窄；breakout 时最后一天向上突破。"""
    days = [d for d in ALL_DAYS if d <= end][-420:]
    out = []
    for i, d in enumerate(days):
        amp = 3.0 if i < 380 else 0.4
        c = 100 + i * 0.1 + (amp if i % 2 else -amp)
        if breakout and i == len(days) - 1:
            c += 5
        out.append(dict(t=f"{d}T05:00:00Z", o=c, h=c + 1, l=c - 1, c=c))
    return out


class Fake:
    def __init__(self, signals=()):
        self.signals, self.pos, self.orders = set(signals), {}, []
        self.equity, self.posts = 100000.0, 0

    def __call__(self, method, url, params, body):
        if "/stocks/bars" in url:
            end = date.fromisoformat(params["end"])
            return {"bars": {s: series(end, s in self.signals)
                             for s in params["symbols"].split(",")}}
        path = url.replace(T.TRADE_URL, "")
        if path == "/calendar":
            return [dict(date=str(d), open="09:30", close="16:00") for d in ALL_DAYS
                    if params["start"] <= str(d) <= params["end"]]
        if path == "/account":
            return dict(equity=str(self.equity), cash=str(self.equity))
        if path == "/positions":
            return list(self.pos.values())
        if path == "/orders:by_client_order_id":
            return next((o for o in self.orders
                         if o["client_order_id"] == params["client_order_id"]), None)
        if path == "/orders" and method == "GET":
            return [o for o in self.orders if o["status"] == "new"]
        if path == "/orders":
            self.posts += 1
            o = dict(body, id=str(len(self.orders)), status="new", filled_avg_price=None)
            self.orders.append(o)
            return o
        if method == "DELETE":
            self.orders[int(path.split("/")[-1])]["status"] = "canceled"
            return None
        raise AssertionError(path)

    def fill(self, sym, px):
        for o in self.orders:
            if o["symbol"] == sym and o["status"] == "new":
                o.update(status="filled", filled_avg_price=str(px))
                if o["side"] == "buy":
                    self.pos[sym] = dict(symbol=sym, qty=o["qty"], avg_entry_price=str(px),
                                         current_price=str(px), unrealized_pl="0")
                else:
                    self.pos.pop(sym, None)


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.csv = self.home / "e.csv"
        self.csv.write_text("symbol,date\nNVDA,2026-06-01\nAMD,2026-06-01\nMU,2026-06-01\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cmd(self, fake, cmd, now, submit=True):
        tr = T.Trader(api=fake, now=now, home=self.home, earnings=self.csv,
                      submit=submit, sleep=lambda s: None)
        getattr(tr, cmd)()
        return tr

    def plan(self):
        return json.loads((self.home / "plan.json").read_text())

    def enter(self, fake):
        self.run_cmd(fake, "plan", when(D0, 17, 30))
        self.run_cmd(fake, "open", when(D1, 9))

    def test_signal_and_sizing(self):
        f = Fake({"NVDA"})
        self.run_cmd(f, "plan", when(D0, 17, 30))
        p = self.plan()
        self.assertEqual([e["symbol"] for e in p["entries"]], ["NVDA"])
        self.assertEqual((p["signal_date"], p["trade_date"]), (str(D0), str(D1)))
        e = p["entries"][0]
        self.assertLessEqual(e["qty"] * 2 * e["atr"], 500)
        self.assertLessEqual(e["qty"] * e["limit"], 20000)

    def test_no_lookahead_before_close(self):
        f = Fake({"NVDA"})
        self.run_cmd(f, "plan", when(D1, 15))
        self.assertEqual(self.plan()["signal_date"], str(D0))

    def test_sector_cap(self):
        self.run_cmd(Fake({"NVDA", "AMD", "MU"}), "plan", when(D0, 17, 30))
        self.assertEqual(len(self.plan()["entries"]), 2)

    def test_earnings_unknown_and_blackout(self):
        self.csv.write_text("symbol,date\nAMD,2026-03-10\nMU,2026-03-11\n")
        self.run_cmd(Fake({"NVDA", "AMD", "MU"}), "plan", when(D0, 17, 30))
        self.assertEqual([e["symbol"] for e in self.plan()["entries"]], ["MU"])

    def test_dry_run_submits_nothing(self):
        f = Fake({"NVDA"})
        self.run_cmd(f, "plan", when(D0, 17, 30), submit=False)
        self.run_cmd(f, "open", when(D1, 9), submit=False)
        self.assertEqual(f.posts, 0)

    def test_full_cycle_idempotent(self):
        f = Fake({"NVDA"})
        self.enter(f)
        self.run_cmd(f, "open", when(D1, 9, 5))
        self.assertEqual(f.posts, 1)
        self.assertEqual((f.orders[0]["time_in_force"], f.orders[0]["type"]), ("opg", "limit"))
        f.fill("NVDA", 145)
        for m in (45, 50):
            tr = self.run_cmd(f, "protect", when(D1, 9, m))
            self.assertFalse(tr.failed)
        self.assertEqual(f.posts, 2)
        st = tr.state["positions"]["NVDA"]
        self.assertAlmostEqual(float(f.orders[1]["stop_price"]), 145 - 2 * st["atr"], delta=0.011)
        # 收盘跌破中轨 -> 次日撤止损并卖出
        f.signals = set()
        real = f.__call__
        T_series = globals()["series"]

        def drop(end, breakout):
            r = T_series(end, breakout)
            r[-1]["c"] -= 10
            return r
        globals()["series"] = drop
        try:
            self.run_cmd(f, "plan", when(D1, 17, 30))
        finally:
            globals()["series"] = T_series
        self.assertIn("NVDA", self.plan()["exits"])
        self.run_cmd(f, "open", when(D2, 9))
        self.assertEqual(f.orders[1]["status"], "canceled")
        self.assertEqual((f.orders[2]["side"], f.orders[2]["time_in_force"]), ("sell", "opg"))
        f.fill("NVDA", 130)
        tr = self.run_cmd(f, "protect", when(D2, 9, 45))
        self.assertEqual(tr.state["positions"], {})

    def test_unfilled_entry_removed(self):
        f = Fake({"NVDA"})
        self.enter(f)
        f.orders[0]["status"] = "expired"
        tr = self.run_cmd(f, "protect", when(D1, 9, 45))
        self.assertEqual((tr.state["positions"], f.posts), ({}, 1))

    def test_gap_below_stop_sells(self):
        f = Fake({"NVDA"})
        self.enter(f)
        f.fill("NVDA", 145)
        f.pos["NVDA"]["current_price"] = "100"
        self.run_cmd(f, "protect", when(D1, 9, 45))
        self.assertEqual((f.orders[1]["type"], f.orders[1]["side"]), ("market", "sell"))

    def test_time_stop(self):
        f = Fake({"NVDA"})
        self.enter(f)
        f.fill("NVDA", 150)
        self.run_cmd(f, "protect", when(D1, 9, 45))
        f.signals = set()
        i = ALL_DAYS.index(D1)
        # 第 9 天不触发，第 10 天触发；收盘价须在中轨上方才单独测到时间止损
        base = globals()["series"]

        def above(end, breakout):
            r = base(end, breakout)
            r[-1]["c"] = r[-1]["c"] + 3
            return r
        globals()["series"] = above
        try:
            self.run_cmd(f, "plan", when(ALL_DAYS[i + 8], 17, 30))
            self.assertEqual(self.plan()["exits"], {})
            self.run_cmd(f, "plan", when(ALL_DAYS[i + 9], 17, 30))
            self.assertEqual(self.plan()["exits"], {"NVDA": "时间止损"})
        finally:
            globals()["series"] = base

    def test_earnings_exit(self):
        f = Fake({"NVDA"})
        self.enter(f)
        f.fill("NVDA", 145)
        self.run_cmd(f, "protect", when(D1, 9, 45))
        self.csv.write_text(f"symbol,date\nNVDA,{D2}\n")
        self.run_cmd(f, "preclose", when(D1, 12, 45))
        self.assertEqual(f.posts, 2)
        self.run_cmd(f, "preclose", when(D1, 15, 45))
        self.assertEqual((f.orders[2]["type"], f.orders[1]["status"]), ("market", "canceled"))

    def test_drawdown_halt_and_resume(self):
        f = Fake({"NVDA"})
        self.run_cmd(f, "plan", when(D0, 17, 30))
        f.equity = 89000
        self.run_cmd(f, "plan", when(D1, 17, 30))
        self.assertEqual(self.plan()["entries"], [])
        self.run_cmd(f, "resume", when(D1, 18))
        self.run_cmd(f, "plan", when(D1, 18, 5))
        self.assertEqual(len(self.plan()["entries"]), 1)

    def test_kill_switch(self):
        f = Fake({"NVDA"})
        (self.home / "STOP").touch()
        self.enter(f)
        self.assertEqual(f.posts, 0)

    def test_foreign_position_aborts(self):
        f = Fake({"NVDA"})
        f.pos["XYZ"] = dict(symbol="XYZ", qty="1", avg_entry_price="1",
                            current_price="1", unrealized_pl="0")
        with self.assertRaises(T.TraderError):
            self.run_cmd(f, "plan", when(D0, 17, 30))

    def test_late_or_stale_open_refused(self):
        f = Fake({"NVDA"})
        self.run_cmd(f, "plan", when(D0, 17, 30))
        for now in (when(D1, 9, 28), when(D2, 9)):
            with self.assertRaises(T.TraderError):
                self.run_cmd(f, "open", now)
        self.assertEqual(f.posts, 0)


if __name__ == "__main__":
    unittest.main()
