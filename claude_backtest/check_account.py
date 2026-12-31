#!/usr/bin/env python3
"""只读检查 Alpaca 虚拟盘：账户、持仓、市场时钟。只发 GET 请求，不下单。"""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

PAPER_URL = "https://paper-api.alpaca.markets"
ENV_FILE = Path(__file__).resolve().parent / ".env"


def load_env():
    env = {}
    for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip().strip("\"'“”‘’")
    return env


def main():
    env = load_env()
    key = env.get("APCA_API_KEY_ID", "")
    secret = env.get("APCA_API_SECRET_KEY", "")
    base = env.get("APCA_API_BASE_URL", PAPER_URL).rstrip("/").removesuffix("/v2")

    if base != PAPER_URL:
        sys.exit(f"已停止：APCA_API_BASE_URL 必须是 {PAPER_URL}")
    if not key or not secret:
        sys.exit("已停止：.env 里缺少 Key 或 Secret（文件可能没保存）")
    if not (key.isascii() and secret.isascii()):
        sys.exit("已停止：Key 或 Secret 含有非英文字符，可能还是占位文字")

    def get(path):
        req = urllib.request.Request(
            PAPER_URL + path,
            headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.load(resp)

    try:
        account = get("/v2/account")
        positions = get("/v2/positions")
        clock = get("/v2/clock")
    except urllib.error.HTTPError as e:
        sys.exit(f"请求失败：HTTP {e.code} {e.reason}")
    except urllib.error.URLError as e:
        sys.exit(f"网络错误：{e.reason}")

    print("连接成功（虚拟盘）")
    for label, field in [
        ("状态", "status"), ("币种", "currency"), ("总资产", "equity"),
        ("现金", "cash"), ("购买力", "buying_power"),
        ("禁止交易", "trading_blocked"),
    ]:
        print(f"{label}: {account.get(field)}")
    print(f"持仓数: {len(positions)}")
    for p in positions:
        print(f"  {p['symbol']} 数量 {p['qty']} 市值 {p['market_value']} 浮盈亏 {p['unrealized_pl']}")
    print(f"市场开盘中: {clock['is_open']}  下次开盘: {clock['next_open']}")


if __name__ == "__main__":
    main()
