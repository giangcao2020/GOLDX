import datetime
import json
import os
import re
import xml.etree.ElementTree as ET
from html import unescape
from urllib.parse import quote_plus
import requests

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
NEWS_JSON_PATH = os.path.join(DATA_DIR, "news_feed.json")
STATE_JSON_PATH = os.path.join(DATA_DIR, "telegram_state.json")
REACTION_BLOCK_PATH = os.path.join(DATA_DIR, "reaction_telegram_block.txt")

RSS_QUERIES = [
    "gold price XAU USD Federal Reserve",
    "CPI PPI PCE inflation gold market",
    "FOMC interest rate gold forecast",
]


def clean_text(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw or "")
    txt = unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


def fetch_rss_news(limit_per_query: int = 4) -> list[dict]:
    items = []
    seen = set()
    headers = {"User-Agent": "Mozilla/5.0 (GOLDX-Bot/1.0)"}

    for q in RSS_QUERIES:
        url = f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=en-US&gl=US&ceid=US:en"
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            resp.raise_for_status()
            root = ET.fromstring(resp.text)
            count = 0
            for item in root.findall(".//item"):
                title = clean_text(item.findtext("title", ""))
                link = clean_text(item.findtext("link", ""))
                pub_date = clean_text(item.findtext("pubDate", ""))
                source = clean_text(item.findtext("source", ""))
                key = (title.lower(), link)
                if not title or key in seen:
                    continue
                seen.add(key)

                category = "Macro"
                t_low = title.lower()
                if any(k in t_low for k in ("cpi", "ppi", "pce", "inflation")):
                    category = "Inflation"
                elif any(k in t_low for k in ("fed", "fomc", "powell", "rate")):
                    category = "Fed / Rates"
                elif any(k in t_low for k in ("nfp", "payroll", "jobs", "unemployment")):
                    category = "Jobs"

                items.append({
                    "title": title,
                    "link": link,
                    "pubDate": pub_date,
                    "source": source,
                    "category": category,
                })
                count += 1
                if count >= limit_per_query:
                    break
        except Exception as exc:
            print(f"[WARN] RSS query failed ({q}): {exc}")

    return items[:10]


def load_json(path: str, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str, payload) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def build_report_text(news_items: list[dict], upcoming: list[dict], site_url: str) -> str:
    tz_ict = datetime.timezone(datetime.timedelta(hours=7))
    now_str = datetime.datetime.now(tz_ict).strftime("%d/%m/%Y %H:%M ICT")

    lines = [
        "<b>GOLDX — Báo cáo tin tức & lịch dữ liệu tự động</b>",
        f"Thời gian: <code>{now_str}</code>",
        f"Dashboard: <a href='{site_url}'>GOLDX Pages</a>",
        "",
        "<b>Lịch sự kiện sắp tới (mẫu — tự chỉnh theo lịch thực tế):</b>",
    ]
    for ev in upcoming:
        lines.append(f"• {ev['date']} — <b>{ev['event']}</b> ({ev['impact']})")

    lines.append("")
    lines.append("<b>Tin tức nổi bật mới nhất:</b>")
    if not news_items:
        lines.append("• Chưa lấy được tin mới ở lần chạy này.")
    else:
        for n in news_items[:6]:
            src = f" [{n['source']}]" if n.get("source") else ""
            lines.append(f"• [{n['category']}] <a href='{n['link']}'>{n['title']}</a>{src}")

    return "\n".join(lines)


def send_telegram(token: str, chat_id: str, text: str) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    resp = requests.post(url, json=payload, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram API error: {data}")


def main() -> None:
    site_url = os.environ.get("GOLDX_SITE_URL", "https://giangcao2020.github.io/GOLDX/")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    existing_feed = load_json(NEWS_JSON_PATH, {"updated_at": "", "upcoming": [], "items": []})
    upcoming = existing_feed.get("upcoming") or [
        {"date": "14/01/2027", "event": "US PPI (YoY/MoM)", "impact": "High"},
        {"date": "FOMC Next", "event": "Fed Interest Rate Decision", "impact": "High"},
    ]

    news_items = fetch_rss_news(limit_per_query=4)
    tz_ict = datetime.timezone(datetime.timedelta(hours=7))
    updated_at = datetime.datetime.now(tz_ict).isoformat()

    feed_payload = {
        "updated_at": updated_at,
        "site_url": site_url,
        "upcoming": upcoming,
        "items": news_items,
    }
    save_json(NEWS_JSON_PATH, feed_payload)

    report_text = build_report_text(news_items, upcoming, site_url)
    if os.path.exists(REACTION_BLOCK_PATH):
        with open(REACTION_BLOCK_PATH, "r", encoding="utf-8") as f:
            reaction_block = f.read().strip()
        if reaction_block:
            report_text = report_text + "\n\n" + reaction_block

    state = load_json(STATE_JSON_PATH, {"last_sent_at": "", "last_count": 0})

    if token and chat_id:
        send_telegram(token, chat_id, report_text)
        state["last_sent_at"] = updated_at
        state["last_count"] = len(news_items)
        save_json(STATE_JSON_PATH, state)
        print("[OK] Sent report to Telegram.")
    else:
        print("[SKIP] Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID; saved data/*.json only.")


if __name__ == "__main__":
    main()
