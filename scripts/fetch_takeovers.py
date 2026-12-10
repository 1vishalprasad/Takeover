import argparse
import csv
import hashlib
import json
import os
import time
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
import requests

try:
    from curl_cffi import requests as cffi_requests
except ImportError:
    cffi_requests = None

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
JSON_FILE = os.path.join(DATA_DIR, "takeovers.json")
CSV_FILE = os.path.join(DATA_DIR, "takeovers.csv")

# 1. Unambiguous Open Offer signals (unique to SEBI SAST Open Offers)
STRONG_OPEN_OFFER_KEYWORDS = [
    "open offer",
    "detailed public statement",
    "committee of independent directors",
    "reasoned recommendation",
    "regulation 18(12)",
    "regulation 18(7)",
    "regulation 26(6)",
    "regulation 26(7)",
    "regulation 14(1)",
    "regulation 14(3)",
    "regulation 15(1)",
    "regulation 15(2)",
    "regulation 16(1)",
    "regulation 13(4)",
]

# 2. Ambiguous phrases also used by Buybacks & Rights Issues
AMBIGUOUS_OFFER_KEYWORDS = [
    "draft letter of offer",
    "letter of offer",
    "public announcement",
    "post offer advertisement",
    "post-offer advertisement",
    "pre-offer advertisement",
    "pre offer advertisement",
    "corrigendum",
    "offer opening",
    "offer closing",
]

# 3. Context signals required when only an ambiguous phrase matches
SAST_CONTEXT_KEYWORDS = [
    "open offer",
    "sast",
    "substantial acquisition",
    "takeover",
    "acquirer",
    "target company",
    "persons acting in concert",
    "manager to the offer",
    "regulation 3(1)",
    "regulation 4",
    "regulation 13",
    "regulation 14",
    "regulation 15",
    "regulation 16",
    "regulation 18",
    "regulation 26",
]

# 4. Hard exclusions (Buybacks, Delistings, Rights Issues, Reg 29/31, routine noise)
EXCLUDE_KEYWORDS = [
    "buyback",
    "buy-back",
    "buy back",
    "delisting",
    "rights issue",
    "right issue",
    "rights basis",
    "rights entitlement",
    "partly paid",
    "forfeiture",
    "regulation 29",
    "reg. 29",
    "reg 29",
    "29(1)",
    "29(2)",
    "regulation 31",
    "reg. 31",
    "reg 31",
    "31(1)",
    "31(2)",
    "31(3)",
    "pledg",
    "encumbrance",
    "regulation 10(5)",
    "regulation 10(6)",
    "regulation 10(7)",
    "inter-se transfer",
    "postal ballot",
    "trading window",
    "esop",
    "insider trading",
    "cirp",
    "insolvency",
    "liquidation",
    "e-voting",
    "evoting",
    "annual general meeting",
    "extraordinary general meeting",
    "extra-ordinary general meeting",
    "tender offer",
    "extinguishment of",
]

BSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.bseindia.com/corporates/ann.html",
    "Origin": "https://www.bseindia.com",
}

NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements",
}

SEBI_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Referer": "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=20&smid=0",
    "Origin": "https://www.sebi.gov.in",
    "X-Requested-With": "XMLHttpRequest",
}


def get_days_back() -> int:
    """Resolve backfill days from CLI --days flag or DAYS_BACK env variable."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=None, help="Past days to fetch")
    args, _ = parser.parse_known_args()
    if args.days is not None and args.days > 0:
        return args.days
    env_val = os.getenv("DAYS_BACK", "").strip()
    if env_val.isdigit() and int(env_val) > 0:
        return int(env_val)
    return 3


def is_open_offer(text: str) -> bool:
    """Return True only for genuine SEBI SAST Open Offer filings."""
    t = (text or "").lower()
    if any(ex in t for ex in EXCLUDE_KEYWORDS):
        return False
    if any(kw in t for kw in STRONG_OPEN_OFFER_KEYWORDS):
        return True
    if any(kw in t for kw in AMBIGUOUS_OFFER_KEYWORDS):
        return any(ctx in t for ctx in SAST_CONTEXT_KEYWORDS)
    return False


def classify_stage(text: str) -> str:
    """Classify the filing into a standard SEBI SAST open-offer stage."""
    t = (text or "").lower()
    if "draft letter of offer" in t or "draft-letter-of-offer" in t or "dlof" in t:
        return "DLOF"
    if "letter of offer" in t or "letter-of-offer" in t or "lof" in t:
        return "LOF"
    if "detailed public statement" in t or "detailed-public-statement" in t or "dps" in t:
        return "DPS"
    if "post offer advertisement" in t or "post-offer advertisement" in t or "18(12)" in t:
        return "Post-Offer"
    if "independent directors" in t or "reasoned recommendation" in t or "26(6)" in t or "26(7)" in t:
        return "IDC"
    if "public announcement" in t or "public-announcement" in t:
        return "PA"
    return "Open Offer"


def iter_date_chunks(days_back: int, chunk_days: int):
    """Yield (chunk_start, chunk_end) datetime pairs covering the last days_back days."""
    end_dt = datetime.now()
    earliest_dt = end_dt - timedelta(days=days_back)
    cur_end = end_dt
    while cur_end > earliest_dt:
        cur_start = max(earliest_dt, cur_end - timedelta(days=chunk_days))
        yield cur_start, cur_end
        cur_end = cur_start - timedelta(days=1)


def fetch_bse_announcements(days_back: int = 3):
    """Fetch Open Offer announcements from BSE using Chrome TLS impersonation."""
    if cffi_requests is not None:
        session = cffi_requests.Session(impersonate="chrome")
    else:
        session = requests.Session()
    session.headers.update(BSE_HEADERS)

    try:
        session.get("https://www.bseindia.com/corporates/ann.html", timeout=15)
        time.sleep(1.0)
    except Exception as e:
        print(f"BSE warm-up warning: {e}")

    url = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
    seen_ids = set()
    matches = []
    total_scanned = 0
    blocked = False

    for chunk_start, chunk_end in iter_date_chunks(days_back, chunk_days=3):
        if blocked:
            break
        prev_str = chunk_start.strftime("%Y%m%d")
        to_str = chunk_end.strftime("%Y%m%d")

        for page in range(1, 81):
            params = {
                "pageno": page,
                "strCat": "-1",
                "strPrevDate": prev_str,
                "strScrip": "",
                "strSearch": "P",
                "strToDate": to_str,
                "strType": "C",
                "subcategory": "-1",
            }
            try:
                resp = session.get(url, params=params, timeout=25)
                if resp.status_code in (401, 403):
                    print(f"BSE blocked with HTTP {resp.status_code} on {prev_str}-{to_str} page {page}")
                    blocked = True
                    break
                if resp.status_code != 200:
                    print(f"BSE HTTP {resp.status_code} on {prev_str}-{to_str} page {page}")
                    break
                payload = resp.json()
                rows = payload.get("Table") or []
                if not rows:
                    break
            except Exception as e:
                print(f"BSE fetch error ({prev_str}-{to_str} p.{page}): {e}")
                break

            total_scanned += len(rows)
            for row in rows:
                news_id = row.get("NEWSID")
                if not news_id or news_id in seen_ids:
                    continue
                seen_ids.add(news_id)

                headline = (row.get("NEWSSUB") or "").strip()
                more_text = (row.get("MORE") or "").strip()
                category = (row.get("CATEGORYNAME") or "").strip()
                combined = f"{headline} {more_text} {category}"

                if is_open_offer(combined):
                    pdf_name = row.get("ATTACHMENTNAME") or ""
                    pdf_url = (
                        f"https://www.bseindia.com/xml-data/corpfiling/AttachLive/{pdf_name}"
                        if pdf_name
                        else ""
                    )
                    matches.append({
                        "id": f"BSE_{news_id}",
                        "date": (row.get("NEWS_DT") or "")[:19].replace("T", " "),
                        "source": "BSE",
                        "symbol": str(row.get("SCRIP_CD", "")),
                        "company": (row.get("SLONGNAME") or "").strip(),
                        "stage": classify_stage(combined),
                        "category": category,
                        "headline": headline,
                        "pdf_url": pdf_url,
                    })

            if len(rows) < 50:
                break
            time.sleep(0.1)

    print(f"BSE scan complete ({days_back}d): scanned {total_scanned} rows, matched {len(matches)} open offers.")
    return matches


def parse_nse_date(dt_str: str) -> str:
    """Convert NSE date ('09-Dec-2026 17:45:12') to ISO format ('2026-12-09 17:45:12')."""
    try:
        return datetime.strptime(dt_str.strip(), "%d-%b-%Y %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return dt_str


def fetch_nse_announcements(days_back: int = 3):
    """Fetch Open Offer announcements from NSE in 15-day chunks."""
    session = requests.Session()
    session.headers.update(NSE_HEADERS)

    try:
        session.get("https://www.nseindia.com", timeout=15)
        time.sleep(1.5)
    except Exception as e:
        print(f"NSE warm-up warning: {e}")

    url = "https://www.nseindia.com/api/corporate-announcements"
    seen_ids = set()
    matches = []
    total_scanned = 0

    for idx, (chunk_start, chunk_end) in enumerate(iter_date_chunks(days_back, chunk_days=15), start=1):
        from_str = chunk_start.strftime("%d-%m-%Y")
        to_str = chunk_end.strftime("%d-%m-%Y")

        if idx > 1 and idx % 5 == 0:
            try:
                session.get("https://www.nseindia.com", timeout=15)
                time.sleep(1.0)
            except Exception:
                pass

        params = {
            "index": "equities",
            "from_date": from_str,
            "to_date": to_str,
        }
        try:
            resp = session.get(url, params=params, timeout=30)
            if resp.status_code != 200:
                print(f"NSE HTTP {resp.status_code} on {from_str} to {to_str}")
                time.sleep(1.5)
                continue

            rows = resp.json()
            if not isinstance(rows, list):
                continue

            total_scanned += len(rows)
            for row in rows:
                desc = (row.get("desc") or "").strip()
                att_text = (row.get("attchmntText") or "").strip()
                combined = f"{desc} {att_text}"

                if is_open_offer(combined):
                    seq_id = row.get("seq_id") or f"{row.get('symbol')}_{row.get('an_dt')}"
                    item_id = f"NSE_{seq_id}"
                    if item_id in seen_ids:
                        continue
                    seen_ids.add(item_id)

                    matches.append({
                        "id": item_id,
                        "date": parse_nse_date(row.get("an_dt", "")),
                        "source": "NSE",
                        "symbol": (row.get("symbol") or "").strip(),
                        "company": (row.get("sm_name") or "").strip(),
                        "stage": classify_stage(combined),
                        "category": desc,
                        "headline": att_text or desc,
                        "pdf_url": (row.get("attchmntFile") or "").strip(),
                    })
            time.sleep(0.5)
        except Exception as e:
            print(f"NSE fetch error ({from_str} to {to_str}): {e}")

    print(f"NSE scan complete ({days_back}d): scanned {total_scanned} rows, matched {len(matches)} open offers.")
    return matches


def fetch_sebi_takeovers(days_back: int = 3):
    """Fetch official SEBI Takeovers (Open Offer) filings — covers both BSE-only and NSE companies."""
    cutoff_dt = datetime.now() - timedelta(days=days_back)
    api_url = "https://www.sebi.gov.in/sebiweb/ajax/home/getnewslistinfo.jsp"

    session = requests.Session()
    session.headers.update(SEBI_HEADERS)

    seen_urls = set()
    matches = []
    max_pages = max(3, min(40, (days_back // 10) + 3))

    for page in range(0, max_pages):
        payload = {
            "nextValue": "1",
            "next": "n",
            "search": "",
            "fromDate": "",
            "toDate": "",
            "fromYear": "",
            "toYear": "",
            "deptId": "",
            "sid": "3",
            "ssid": "20",
            "smid": "0",
            "ssidhidden": "20",
            "intmid": "-1",
            "sText": "Filings",
            "ssText": "Takeovers",
            "smText": "",
            "doDirect": str(page),
        }
        try:
            resp = session.post(api_url, data=payload, timeout=25)
            if resp.status_code != 200:
                print(f"SEBI HTTP {resp.status_code} on page {page}")
                break
            soup = BeautifulSoup(resp.text, "html.parser")
            rows = soup.select("tr")
        except Exception as e:
            print(f"SEBI fetch error on page {page}: {e}")
            break

        page_rows = 0
        reached_cutoff = False

        for tr in rows:
            tds = tr.find_all("td")
            if len(tds) < 2:
                continue
            link_tag = tr.find("a", href=True)
            if not link_tag:
                continue

            date_raw = tds[0].get_text(strip=True)
            title = link_tag.get_text(" ", strip=True)
            href = link_tag["href"].strip()
            if href.startswith("/"):
                href = "https://www.sebi.gov.in" + href

            try:
                dt_obj = datetime.strptime(date_raw, "%b %d, %Y")
                iso_date = dt_obj.strftime("%Y-%m-%d 00:00:00")
            except Exception:
                dt_obj = None
                iso_date = date_raw

            page_rows += 1
            if dt_obj and dt_obj < cutoff_dt:
                reached_cutoff = True
                continue

            if href in seen_urls:
                continue
            seen_urls.add(href)

            url_hash = hashlib.md5(href.encode("utf-8")).hexdigest()[:12]
            company = title.split(" - ")[0].split(" – ")[0].strip()

            matches.append({
                "id": f"SEBI_{url_hash}",
                "date": iso_date,
                "source": "SEBI",
                "symbol": "SEBI-SAST",
                "company": company,
                "stage": classify_stage(f"{title} {href}"),
                "category": "SEBI Takeovers",
                "headline": title,
                "pdf_url": href,
            })

        if page_rows == 0 or reached_cutoff:
            break
        time.sleep(0.4)

    print(f"SEBI scan complete ({days_back}d): matched {len(matches)} official takeover filings.")
    return matches


def send_telegram_alert(item: dict):
    """Optional: sends a Telegram alert if secrets are configured."""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return

    msg = "\n".join([
        f"🚨 *New Open Offer ({item['source']} | {item['stage']})*",
        f"*Company:* {item['company']} ({item['symbol']})",
        f"*Date:* {item['date']}",
        f"*Headline:* {item['headline']}",
        f"[View Filing]({item['pdf_url']})",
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
    days_back = get_days_back()
    print(f"Starting strict Open Offer scan for the last {days_back} days...")
    os.makedirs(DATA_DIR, exist_ok=True)

    existing = {}
    if os.path.exists(JSON_FILE):
        try:
            with open(JSON_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    for item in data:
                        if item.get("source") == "SEBI":
                            existing[item["id"]] = item
                            continue
                        combined = f"{item.get('category', '')} {item.get('headline', '')}"
                        if is_open_offer(combined):
                            item["stage"] = classify_stage(combined)
                            existing[item["id"]] = item
        except Exception as e:
            print(f"Warning: could not parse existing JSON ({e}); starting fresh.")

    bse_items = fetch_bse_announcements(days_back=days_back)
    nse_items = fetch_nse_announcements(days_back=days_back)
    sebi_items = fetch_sebi_takeovers(days_back=days_back)

    new_items = []
    for item in bse_items + nse_items + sebi_items:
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

    if days_back <= 7:
        for item in new_items:
            send_telegram_alert(item)

    print(f"Added {len(new_items)} new open offer filings. Total stored: {len(all_items)}.")


if __name__ == "__main__":
    main()
