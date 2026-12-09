import csv
import json
import os
import time
from datetime import datetime, timedelta
import requests

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
JSON_FILE = os.path.join(DATA_DIR, "takeovers.json")
CSV_FILE = os.path.join(DATA_DIR, "takeovers.csv")

KEYWORDS = [
    "open offer",
    "public announcement",
    "detailed public statement",
    "draft letter of offer",
    "letter of offer",
    "sast",
    "takeover",
    "delisting offer",
    "committee of independent directors",
]

BSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Referer": "https://www.bseindia.com/",
    "Origin": "https://www.bseindia.com",
}

NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements",
}


def classify_stage(text: str) -> str:
    """Classify the filing into a standard SEBI SAST open-offer stage."""
    t = text.lower()
    if "draft letter of offer" in t or "dlof" in t:
        return "DLOF"
    if "letter of offer" in t or "lof" in t:
        return "LOF"
    if "detailed public statement" in t or "dps" in t:
        return "DPS"
    if "public announcement" in t:
        return "PA"
    if "independent directors" in t or "idc" in t:
        return "IDC"
    if "delisting" in t:
        return "Delisting"
    if "open offer" in t or "sast" in t or "takeover" in t:
        return "Open Offer"
    return "Other"


def fetch_bse_announcements(days_back: int = 3):
    """Fetch recent corporate announcements from BSE."""
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days_back)

    url = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
    params = {
        "pageno": 1,
        "strCat": "-1",
        "strPrevDate": start_date.strftime("%Y%m%d"),
        "strScrip": "",
        "strSearch": "P",
        "strToDate": end_date.strftime("%Y%m%d"),
        "strType": "C",
        "subcategory": "-1",
    }

    matches = []
    for page in range(1, 15):
        params["pageno"] = page
        try:
            resp = requests.get(url, headers=BSE_HEADERS, params=params, timeout=20)
            if resp.status_code != 200:
                print(f"BSE HTTP {resp.status_code} on page {page}")
                break
            rows = resp.json().get("Table", [])
            if not rows:
                break
        except Exception as e:
            print(f"BSE fetch error on page {page}: {e}")
            break

        for row in rows:
            headline = (row.get("NEWSSUB") or "").strip()
            more_text = (row.get("MORE") or "").strip()
            combined = f"{headline} {more_text}"

            if any(kw in combined.lower() for kw in KEYWORDS):
                pdf_name = row.get("ATTACHMENTNAME") or ""
                pdf_url = (
                    f"https://www.bseindia.com/xml-data/corpfiling/AttachLive/{pdf_name}"
                    if pdf_name
                    else ""
                )
                matches.append({
                    "id": f"BSE_{row.get('NEWSID')}",
                    "date": (row.get("NEWS_DT") or "")[:19].replace("T", " "),
                    "source": "BSE",
                    "symbol": str(row.get("SCRIP_CD", "")),
                    "company": (row.get("SLONGNAME") or "").strip(),
                    "stage": classify_stage(combined),
                    "category": (row.get("CATEGORYNAME") or "").strip(),
                    "headline": headline,
                    "pdf_url": pdf_url,
                })
    return matches


def parse_nse_date(dt_str: str) -> str:
    """Convert NSE date ('09-Dec-2026 17:45:12') to ISO format ('2026-12-09 17:45:12')."""
    try:
        return datetime.strptime(dt_str.strip(), "%d-%b-%Y %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return dt_str


def fetch_nse_announcements(days_back: int = 3):
    """Fetch recent corporate announcements from NSE using a warmed-up session."""
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days_back)

    session = requests.Session()
    session.headers.update(NSE_HEADERS)

    matches = []
    try:
        session.get("https://www.nseindia.com", timeout=15)
        time.sleep(1.5)

        url = "https://www.nseindia.com/api/corporate-announcements"
        params = {
            "index": "equities",
            "from_date": start_date.strftime("%d-%m-%Y"),
            "to_date": end_date.strftime("%d-%m-%Y"),
        }
        resp = session.get(url, params=params, timeout=20)
        if resp.status_code != 200:
            print(f"NSE API returned HTTP {resp.status_code}")
            return matches

        rows = resp.json()
        if not isinstance(rows, list):
            return matches

        for row in rows:
            desc = (row.get("desc") or "").strip()
            att_text = (row.get("attchmntText") or "").strip()
            combined = f"{desc} {att_text}"

            if any(kw in combined.lower() for kw in KEYWORDS):
                seq_id = row.get("seq_id") or f"{row.get('symbol')}_{row.get('an_dt')}"
                matches.append({
                    "id": f"NSE_{seq_id}",
                    "date": parse_nse_date(row.get("an_dt", "")),
                    "source": "NSE",
                    "symbol": (row.get("symbol") or "").strip(),
                    "company": (row.get("sm_name") or "").strip(),
                    "stage": classify_stage(combined),
                    "category": desc,
                    "headline": att_text or desc,
                    "pdf_url": (row.get("attchmntFile") or "").strip(),
                })
    except Exception as e:
        print(f"NSE fetch error: {e}")

    return matches


def send_telegram_alert(item: dict):
    """Optional: sends a Telegram alert if secrets are configured."""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return

    msg = "\n".join([
        f"🚨 *New Takeover / Open Offer ({item['source']} | {item['stage']})*",
        f"*Company:* {item['company']} ({item['symbol']})",
        f"*Date:* {item['date']}",
        f"*Headline:* {item['headline']}",
        f"[View PDF]({item['pdf_url']})",
    ])
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": msg, "parse_mode": "Markdown"},
            timeout=10,
        )
    except Exception as e:
        print(f"Telegram alert error: {e}")


def main():
    os.makedirs(DATA_DIR, exist_ok=True)

    existing = {}
    if os.path.exists(JSON_FILE):
        try:
            with open(JSON_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    for item in data:
                        existing[item["id"]] = item
        except Exception as e:
            print(f"Warning: could not parse existing JSON ({e}); starting fresh.")

    bse_items = fetch_bse_announcements(days_back=3)
    nse_items = fetch_nse_announcements(days_back=3)
    print(f"Fetched {len(bse_items)} BSE and {len(nse_items)} NSE matching filings.")

    new_items = []
    for item in bse_items + nse_items:
        if item["id"] not in existing:
            existing[item["id"]] = item
            new_items.append(item)

    all_items = sorted(existing.values(), key=lambda x: x.get("date", ""), reverse=True)

    with open(JSON_FILE, "w", encoding="utf-8") as f:
        json.dump(all_items, f, indent=2, ensure_ascii=False)

    fieldnames = ["date", "source", "stage", "symbol", "company", "category", "headline", "pdf_url", "id"]
    with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_items)

    for item in new_items:
        send_telegram_alert(item)

    print(f"Added {len(new_items)} new filings. Total stored: {len(all_items)}.")


if __name__ == "__main__":
    main()
