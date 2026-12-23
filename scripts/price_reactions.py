import datetime
import json
import os
import urllib.request

TIMEOUT_SEC = 15


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def load_json(path: str, default: dict) -> dict:
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else default
    except Exception:
        return default


def save_json(path: str, payload: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def fetch_spot_xau_usd() -> float | None:
    # Public Stooq XAU/USD daily CSV fallback (no API key required)
    url = "https://stooq.com/q/l/?s=xauusd&f=sd2t2ohlcv&h&e=csv"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "GOLDX-Monitor/1.0"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
            lines = resp.read().decode("utf-8", errors="replace").strip().splitlines()
        if len(lines) >= 2:
            cols = lines[1].split(",")
            if len(cols) >= 7:
                close_val = float(cols[6])
                if close_val > 0:
                    return round(close_val, 2)
    except Exception as exc:
        print(f"[WARN] Spot fetch failed: {exc}")
    return None


def main() -> None:
    now_iso = utc_now_iso()
    data = load_json(
        "data/price_reactions.json",
        {"updated_at": now_iso, "latest_spot_xau_usd": None, "recent_events": []},
    )
    spot = fetch_spot_xau_usd()
    if spot is not None:
        data["latest_spot_xau_usd"] = spot
        print(f"[OK] Spot XAU/USD: {spot}")
    else:
        print("[WARN] Keeping previous latest_spot_xau_usd.")

    data["updated_at"] = now_iso
    save_json("data/price_reactions.json", data)


if __name__ == "__main__":
    main()
