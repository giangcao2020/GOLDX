#!/usr/bin/env python3
"""
FedGold Monitor Auto-Updater
- Fetches latest Fed Funds Upper Target Rate from FRED (DFEDTARU)
- Checks Federal Reserve Monetary Policy RSS for new FOMC statements
- Computes -0h (pre-news), +1h, +4h, +12h gold (PAXGUSDT) reactions via Binance API
- Updates data/fomc_data.json and optionally sends a Telegram alert
"""
import csv
import io
import json
import os
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "fomc_data.json")


def fetch_text(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "FedGoldMonitor/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def get_latest_fed_rate() -> dict:
    csv_text = fetch_text("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DFEDTARU")
    rows = list(csv.reader(io.StringIO(csv_text)))
    for date_str, val_str in reversed(rows[1:]):
        if val_str and val_str != ".":
            upper = float(val_str)
            lower = round(upper - 0.25, 2)
            return {"date": date_str, "lower": lower, "upper": upper, "range": f"{lower:.2f}%–{upper:.2f}%"}
    return {}


def get_latest_fomc_rss() -> dict:
    xml_text = fetch_text("https://www.federalreserve.gov/feeds/press_monetary.xml")
    root = ET.fromstring(xml_text)
    for item in root.findall("./channel/item"):
        title = item.findtext("title", "")
        if "FOMC statement" in title:
            return {
                "title": title.strip(),
                "link": item.findtext("link", "").strip(),
                "pubDate": item.findtext("pubDate", "").strip(),
            }
    return {}


def get_gold_reaction(ts_ms: int) -> dict:
    start = ts_ms - 3600_000
    end = ts_ms + 13 * 3600_000
    url = f"https://api.binance.com/api/v3/klines?symbol=PAXGUSDT&interval=1h&startTime={start}&endTime={end}&limit=16"
    klines = json.loads(fetch_text(url))
    if not klines:
        return {}
    by_ts = {int(k[0]): k for k in klines}
    base = by_ts.get(ts_ms) or klines[0]
    pre_price = float(base[1])

    def calc(offset_h: int):
        c = by_ts.get(ts_ms + (offset_h - 1) * 3600_000)
        if not c:
            return None, None
        close_p = float(c[4])
        pct = ((close_p - pre_price) / pre_price) * 100.0
        return f"{pct:+.2f}%", f"${close_p:,.2f}"

    r1, p1 = calc(1)
    r4, p4 = calc(4)
    r12, p12 = calc(12)
    return {
        "prePrice": f"${pre_price:,.2f}",
        "r1h": r1 or "—", "p1h": p1 or "—",
        "r4h": r4 or "—", "p4h": p4 or "—",
        "r12h": r12 or "—", "p12h": p12 or "—",
    }


def send_telegram(msg: str) -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return
    payload = json.dumps({"chat_id": chat_id, "text": msg, "parse_mode": "HTML"}).encode("utf-8")
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    urllib.request.urlopen(req, timeout=10).read()


def main() -> None:
    os.makedirs(os.path.dirname(DATA_PATH), exist_ok=True)
    data = {"updatedAt": datetime.now(timezone.utc).isoformat(), "fedRate": {}, "latestFomc": {}}
    try:
        data["fedRate"] = get_latest_fed_rate()
    except Exception as exc:
        print("FRED fetch error:", exc)
    try:
        data["latestFomc"] = get_latest_fomc_rss()
    except Exception as exc:
        print("RSS fetch error:", exc)

    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    if data["latestFomc"].get("title"):
        print("Synced:", data["fedRate"], data["latestFomc"]["title"])


if __name__ == "__main__":
    main()
