# India Takeovers & Open Offers Tracker (BSE + NSE)

An automated, zero-cost tracker that polls **BSE** and **NSE** corporate announcements for Indian takeovers, SEBI SAST open offers, and delisting offers, stores them in `data/takeovers.json` & `data/takeovers.csv`, and displays them in a searchable **GitHub Pages** dashboard.

## Repository Structure

```text
.
├── .github/
│   └── workflows/
│       └── update_takeovers.yml   # Runs every 30 mins (8:30 AM - 11:30 PM IST)
├── data/
│   ├── takeovers.json             # Master JSON feed for the dashboard
│   └── takeovers.csv              # Downloadable CSV export
├── scripts/
│   └── fetch_takeovers.py         # BSE + NSE scraper & optional Telegram alerts
├── index.html                     # GitHub Pages searchable dashboard
├── METHODOLOGY.html               # Data sources & SEBI SAST stage definitions
├── README.md
└── requirements.txt
```

## Quick Setup on GitHub

1. Create a new GitHub repository and upload/push all files from this ZIP.
2. Go to **Settings → Actions → General → Workflow permissions** and enable **Read and write permissions**.
3. Go to **Settings → Pages**, set Source to **Deploy from a branch**, select `main` and `/ (root)`, and click **Save**.
4. Go to the **Actions** tab → **Update Takeovers & Open Offers** → click **Run workflow** to populate initial data.
5. *(Optional)* Add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` under **Settings → Secrets and variables → Actions** for instant Telegram alerts.

## Running Locally on Windows PC (Recommended for NSE Reliability)

NSE's Akamai firewall occasionally blocks cloud datacenter IPs (GitHub Actions runners). Running the exact same script on your local PC uses your residential IP and avoids most NSE blocks:

```bash
pip install -r requirements.txt
python scripts/fetch_takeovers.py
```
