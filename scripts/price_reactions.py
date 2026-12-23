import datetime
import json
import os
import requests

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
REACTIONS_JSON_PATH = os.path.join(DATA_DIR, "price_reactions.json")


def load_json(path: str, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str, payload) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def fetch_gold_spot_usd():
    endpoints = [
        "https://api.gold-api.com/price/XAU",
        "https://data-asg.goldprice.org/dbXRates/USD",
    ]
    headers = {"User-Agent": "Mozilla/5.0 (GOLDX-Reaction/1.0)"}

    for url in endpoints:
        try:
            resp = requests.get(url, headers=headers, timeout=12)
            resp.raise_for_status()
            data = resp.json()
            if "price" in data and data["price"]:
                return float(data["price"])
            if "items" in data and data["items"]:
                xau = data["items"][0].get("xauPrice")
                if xau:
                    return float(xau)
        except Exception as exc:
            print(f"[WARN] Price fetch failed ({url}): {exc}")
    return None


def calc_pct(base, target):
    if base is None or target is None or base == 0:
        return None
    return round((target - base) / base * 100, 3)


def format_reaction_telegram_block(payload: dict) -> str:
    spot = payload.get("latest_spot_xau_usd")
    spot_str = f"{spot:.2f} USD" if isinstance(spot, (int, float)) else "N/A"
    lines = [
        "<b>Phản ứng giá XAU/USD khi ra tin (3 tin gần nhất — ưu tiên mạnh)</b>",
        f"Spot tham chiếu: <code>{spot_str}</code>",
    ]
    for ev in payload.get("recent_events", [])[:3]:
        pre = ev.get("pre_0h")
        parts = []
        for label, key in [
            ("M15", "m15_pct"),
            ("M30", "m30_pct"),
            ("1h", "h1_pct"),
            ("4h", "h4_pct"),
            ("12h", "h12_pct"),
        ]:
            val = ev.get(key)
            if val is not None:
                parts.append(f"{label}:{val:+.2f}%")
        perf = " | ".join(parts) if parts else "Chưa có dữ liệu sau tin"
        lines.append(
            f"• [{ev.get('impact', 'High')}] <b>{ev.get('event')}</b> ({ev.get('release_time')}) "
            f"— {ev.get('actual_vs_forecast', 'N/A')} | 0h: <code>{pre}</code> → {perf}"
        )
    return "\n".join(lines)


def main() -> None:
    tz_ict = datetime.timezone(datetime.timedelta(hours=7))
    now_iso = datetime.datetime.now(tz_ict).isoformat()

    existing = load_json(
        REACTIONS_JSON_PATH,
        {
            "updated_at": "",
            "latest_spot_xau_usd": None,
            "recent_events": [],
        },
    )
    spot = fetch_gold_spot_usd()

    events = existing.get("recent_events", [])
    for ev in events:
        pre = ev.get("pre_0h")
        if isinstance(pre, (int, float)) and isinstance(spot, (int, float)):
            for key_price, key_pct in [
                ("p_m15", "m15_pct"),
                ("p_m30", "m30_pct"),
                ("p_1h", "h1_pct"),
                ("p_4h", "h4_pct"),
                ("p_12h", "h12_pct"),
            ]:
                if ev.get(key_price) is None and ev.get("auto_capture", False):
                    ev[key_price] = spot
                    ev[key_pct] = calc_pct(pre, spot)
                    break

    payload = {
        "updated_at": now_iso,
        "latest_spot_xau_usd": spot if spot is not None else existing.get("latest_spot_xau_usd"),
        "recent_events": events,
    }
    save_json(REACTIONS_JSON_PATH, payload)

    block_path = os.path.join(DATA_DIR, "reaction_telegram_block.txt")
    with open(block_path, "w", encoding="utf-8") as f:
        f.write(format_reaction_telegram_block(payload))

    print("[OK] Updated data/price_reactions.json & data/reaction_telegram_block.txt")


if __name__ == "__main__":
    main()
