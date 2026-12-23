import datetime
import html
import json
import os
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

SITE_URL = os.getenv("SITE_URL", "https://giangcao2020.github.io/GOLDX/").rstrip("/") + "/"
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
MAX_ITEMS = int(os.getenv("MAX_ITEMS", "6"))
TIMEOUT_SEC = 15

RSS_FEEDS = [
    ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("BLS", "https://www.bls.gov/feed/bls_latest.rss"),
]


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


def classify_category(title: str) -> str:
    t = title.lower()
    if any(k in t for k in ("fomc", "rate", "fed", "powell", "interest")):
        return "Fed / Rates"
    if any(k in t for k in ("cpi", "ppi", "inflation", "pce")):
        return "Inflation"
    if any(k in t for k in ("payroll", "jobs", "unemployment", "nfp")):
        return "Labor"
    return "Macro"


def fetch_rss_items() -> list[dict]:
    items: list[dict] = []
    for source, url in RSS_FEEDS:
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "GOLDX-Monitor/1.0 (+https://github.com/giangcao2020/GOLDX)"},
            )
            with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
            for elem in root.findall(".//item")[:5]:
                title = (elem.findtext("title") or "").strip()
                link = (elem.findtext("link") or "").strip()
                pub_date = (elem.findtext("pubDate") or "").strip()
                if title:
                    items.append(
                        {
                            "title": title,
                            "link": link or SITE_URL,
                            "pubDate": pub_date or utc_now_iso(),
                            "source": source,
                            "category": classify_category(title),
                        }
                    )
        except Exception as exc:
            print(f"[WARN] RSS fetch failed for {source}: {exc}")
    return items[:MAX_ITEMS]


def send_telegram(text: str) -> tuple[bool, str]:
    if not BOT_TOKEN or not CHAT_ID:
        return False, "Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID"

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }
    encoded = urllib.parse.urlencode(payload).encode("utf-8")
    req = urllib.request.Request(url, data=encoded, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(body)
            if parsed.get("ok"):
                return True, "OK"
            return False, f"Telegram ok=false: {body}"
    except Exception as exc:
        return False, f"Telegram request error: {exc}"


def build_message(news_data: dict, price_data: dict) -> str:
    spot = price_data.get("latest_spot_xau_usd")
    spot_str = f"{spot:.2f}" if isinstance(spot, (int, float)) else "N/A"
    lines = [
        "<b>GOLDX SMC &amp; Macro Gold Monitor</b>",
        f"Spot XAU/USD: <b>{html.escape(spot_str)}</b>",
        f"Dashboard: {html.escape(SITE_URL)}",
        "",
        "<b>Tin cập nhật:</b>",
    ]
    items = news_data.get("items") or []
    if not items:
        lines.append("• Chưa có tin RSS mới.")
    else:
        for it in items[:4]:
            title = html.escape(str(it.get("title", "")))
            cat = html.escape(str(it.get("category", "Macro")))
            lines.append(f"• [{cat}] {title}")
    return "
".join(lines)


def main() -> None:
    now_iso = utc_now_iso()
    old_news = load_json("data/news_feed.json", {"upcoming": [], "items": []})
    price_data = load_json("data/price_reactions.json", {"latest_spot_xau_usd": None, "recent_events": []})
    tg_state = load_json("data/telegram_state.json", {"last_sent_at": None, "last_count": 0})

    fetched = fetch_rss_items()
    news_items = fetched if fetched else (old_news.get("items") or [])

    news_payload = {
        "updated_at": now_iso,
        "site_url": SITE_URL,
        "upcoming": old_news.get("upcoming") or [
            {"date": "14/01/2027", "event": "US PPI (YoY/MoM)", "impact": "High"},
            {"date": "15/01/2027", "event": "US CPI (YoY/MoM)", "impact": "High"},
            {"date": "27/01/2027", "event": "FOMC Interest Rate Decision", "impact": "High"},
        ],
        "items": news_items[:MAX_ITEMS],
    }
    save_json("data/news_feed.json", news_payload)

    message = build_message(news_payload, price_data)
    ok, detail = send_telegram(message)
    if ok:
        print("[OK] Sent report to Telegram.")
        tg_state["last_sent_at"] = now_iso
        tg_state["last_count"] = len(news_payload["items"])
        tg_state["last_status"] = "OK"
    else:
        print(f"[SKIP/ERR] {detail}")
        tg_state["last_status"] = detail

    save_json("data/telegram_state.json", tg_state)


if __name__ == "__main__":
    main()
