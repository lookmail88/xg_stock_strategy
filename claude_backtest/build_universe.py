#!/usr/bin/env python3
"""构建按当时流动性选股的股票池（只读，不下单）。

用全部在市和已退市的美股月线，计算每个月之前 3 个月的平均成交额，
取前 50 名非基金股票作为该月股票池，减轻幸存者偏差。
"""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from check_account import PAPER_URL, load_env

DATA = Path(__file__).resolve().parent / "data"
BARS_URL = "https://data.alpaca.markets/v2/stocks/bars"
TOP_N = 50
# Alpaca 资产列表漏掉、但行情接口仍有数据的退市大公司（逐个查询约 80 个已知代码后，
# 成交额曾达到入选线的那些；名单靠人工列举，可能仍有遗漏）
SUPPLEMENT = {
    "TWTR": "Twitter", "ATVI": "Activision Blizzard", "MON": "Monsanto", "TWX": "Time Warner",
    "YHOO": "Yahoo", "FRC": "First Republic Bank", "X": "United States Steel",
    "RAI": "Reynolds American", "BXLT": "Baxalta", "TWC": "Time Warner Cable",
    "VIAC": "ViacomCBS", "NKLA": "Nikola"}
DROP = {"GOOG", "BRK.A"}  # 与 GOOGL、BRK.B 是同一家公司
FUND = re.compile(
    r"\b(ETF|ETN|ETP|Fund|Funds|ProShares|iShares|SPDR|Direxion|Invesco|VanEck|Vanguard|WisdomTree|"
    r"Global X|GraniteShares|VelocityShares|iPath|YieldMax|T-Rex|Grayscale|Sprott|Index|"
    r"Select Sector|MicroSectors|Bitcoin Trust|Ethereum Trust|Gold Trust|Silver Trust|"
    r"Oil Fund|2X|3X|Daily|Warrants?|Units?|Preferred|Notes)\b", re.I)


def get(url, params=None):
    env = load_env()
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "APCA-API-KEY-ID": env["APCA_API_KEY_ID"],
        "APCA-API-SECRET-KEY": env["APCA_API_SECRET_KEY"]})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 5:
                raise RuntimeError(f"HTTP {e.code}: {e.read().decode()[:200]}") from None
        except (urllib.error.URLError, TimeoutError):
            if attempt == 5:
                raise
        time.sleep(3 * (attempt + 1))


def fetch_bars(symbols, timeframe, adjustment):
    out = defaultdict(list)
    params = {"symbols": ",".join(symbols), "timeframe": timeframe, "start": "2016-01-01",
              "end": str(date.today() - timedelta(days=1)), "adjustment": adjustment,
              "feed": "sip", "limit": "10000"}
    while True:
        page = get(BARS_URL, params)
        for s, bars in (page.get("bars") or {}).items():
            out[s] += bars
        time.sleep(0.32)  # 免费档每分钟 200 次
        if not page.get("next_page_token"):
            return out
        params["page_token"] = page["next_page_token"]


def main():
    DATA.mkdir(exist_ok=True)
    names, status = {}, {}
    for st in ("inactive", "active"):  # 同代码时以在市的为准
        for a in get(PAPER_URL + "/v2/assets", {"status": st, "asset_class": "us_equity"}):
            if a["exchange"] in ("NYSE", "NASDAQ", "AMEX", "ARCA", "BATS") or st == "inactive":
                if re.fullmatch(r"[A-Z]{1,5}(\.[A-Z])?", a["symbol"]):
                    names[a["symbol"]], status[a["symbol"]] = a["name"] or "", st
    print(f"代码 {len(names)} 个，其中已退市/停用 {sum(v == 'inactive' for v in status.values())}")

    cache = DATA / "monthly.json"
    if cache.exists():
        dollar = json.loads(cache.read_text())
    else:
        dollar, syms = {}, sorted(names)
        for i in range(0, len(syms), 200):
            for s, bars in fetch_bars(syms[i:i + 200], "1Month", "raw").items():
                dollar[s] = {b["t"][:7]: b["v"] * b.get("vw", b["c"]) for b in bars}
        cache.write_text(json.dumps(dollar))
    print(f"有月线数据 {len(dollar)} 个")
    for s, bars in fetch_bars(sorted(SUPPLEMENT), "1Month", "raw").items():
        dollar[s] = {b["t"][:7]: b["v"] * b.get("vw", b["c"]) for b in bars}
        names[s], status[s] = SUPPLEMENT[s], "inactive"
    names["APC"] = "Anadarko Petroleum"  # 2026 年代码被另一家公司复用
    dollar["APC"] = {m: v for m, v in dollar["APC"].items() if m <= "2019-08"}

    months = sorted({m for d in dollar.values() for m in d})
    universe = {}
    for k in range(3, len(months)):
        prev = months[k - 3:k]
        score = {s: sum(d[m] for m in prev) for s, d in dollar.items()
                 if s not in DROP and not FUND.search(names[s]) and all(m in d for m in prev)}
        universe[months[k]] = sorted(score, key=score.get, reverse=True)[:TOP_N]
    union = sorted({s for u in universe.values() for s in u})
    (DATA / "universe.json").write_text(json.dumps(
        {"universe": universe, "names": {s: names[s] for s in union},
         "status": {s: status[s] for s in union}}, ensure_ascii=False))
    print(f"{months[3]} ~ {months[-1]}，曾入选 {len(union)} 只")
    for s in union:
        n = sum(s in u for u in universe.values())
        print(f"{s}|{names[s][:45]}|{n}{'|停用' if status[s] == 'inactive' else ''}")


if __name__ == "__main__":
    main()
