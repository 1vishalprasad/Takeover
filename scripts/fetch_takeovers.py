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
            rows = resp.json().get("Table
