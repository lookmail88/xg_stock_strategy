#!/usr/bin/env python3
"""为股票池下载日线（复权与未复权）、财报公告日和行业代码（只读）。"""
import gzip
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from build_universe import DATA, fetch_bars

CIK_FILE = DATA.parent / "cik_fix.json"

ET = ZoneInfo("America/New_York")
MAP_URL = "https://raw.githubusercontent.com/jadchaar/sec-cik-mapper/main/mappings/stocks/ticker_to_cik.json"
# 映射表缺失或对应错误的代码，手工补充（名称会打印出来供核对）
CIK_FIX = json.loads(CIK_FILE.read_text())
STOP = {"inc", "corp", "corporation", "co", "company", "the", "class", "common", "stock", "ltd", "plc",
        "holdings", "group", "new", "de", "and", "a", "b", "c", "of", "shares", "ordinary", "american",
        "depositary", "limited", "trust", "com", "sa", "nv"}


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "backtest-research-client",
                                               "Accept-Encoding": "gzip"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                raw = r.read()
            time.sleep(0.2)
            return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
        except urllib.error.HTTPError as e:
            if e.code in (403, 404) or attempt == 3:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
        time.sleep(2 * (attempt + 1))


def words(s):
    return {w for w in re.findall(r"[a-z0-9]+", s.lower())} - STOP


def earnings(cik):
    j = fetch_json(f"https://data.sec.gov/submissions/CIK{cik}.json")
    parts = [j["filings"]["recent"]]
    for f in j["filings"]["files"]:
        if f["filingTo"] >= "2016-01-01":
            parts.append(fetch_json("https://data.sec.gov/submissions/" + f["name"]))
    days = set()
    for p in parts:
        for form, items, ts in zip(p["form"], p["items"], p["acceptanceDateTime"]):
            if form == "8-K" and "2.02" in items and ts >= "2016":
                t = datetime.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=ZoneInfo("UTC"))
                days.add(str(t.astimezone(ET).date()))
    return {"name": j["name"], "sic": j.get("sic") or "", "sic_desc": j.get("sicDescription") or "",
            "earnings": sorted(days)}


def main():
    u = json.loads((DATA / "universe.json").read_text())
    syms = sorted(u["names"])

    daily = DATA / "daily.json"
    if not daily.exists():
        res = {}
        want = syms + ["SPY"]
        for adj in ("all", "raw"):
            got = {}
            for i in range(0, len(want), 50):
                got.update(fetch_bars(want[i:i + 50], "1Day", adj))
            res[adj] = {s: [[b["t"][:10], b["o"], b["h"], b["l"], b["c"]] for b in v] for s, v in got.items()}
            res[adj]["APC"] = [b for b in res[adj].get("APC", []) if b[0] <= "2019-08-31"]
        daily.write_text(json.dumps(res))
        print("日线已下载", len(res["all"]))

    cmap = fetch_json(MAP_URL)
    path = DATA / "sec.json"
    sec = json.loads(path.read_text()) if path.exists() else {}
    for s in syms:
        cik = CIK_FIX.get(s) or cmap.get(s.replace(".", "-"))
        if not cik or sec.get(s, {}).get("cik") == cik:
            continue
        try:
            sec[s] = dict(earnings(cik), cik=cik)
        except urllib.error.HTTPError as e:
            print(f"SEC {s} {cik}: HTTP {e.code}")
        path.write_text(json.dumps(sec))
    path.write_text(json.dumps(sec))

    print("\n缺 CIK：")
    for s in syms:
        if s not in sec:
            print(f"  {s}|{u['names'][s][:50]}")
    print("名称不符（需核对）：")
    for s in syms:
        if s in sec and s not in CIK_FIX and not words(u["names"][s]) & words(sec[s]["name"]):
            print(f"  {s}|{u['names'][s][:40]}|{sec[s]['name']}")
    print("没有或很少 2.02 公告：")
    print("  " + ", ".join(f"{s}({len(sec[s]['earnings'])})" for s in syms
                           if s in sec and len(sec[s]["earnings"]) < 8))


if __name__ == "__main__":
    main()
