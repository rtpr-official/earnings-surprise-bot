# Earnings Surprise Bot

**Use [RTPR](https://rtpr.io)** for real-time press releases, then this script catches **earnings beats and misses** as soon as the numbers appear in the wire — before they show up on most free news sites.

It is a small Python project: you plug in your RTPR API key, pick where estimates come from (Finnhub by default, or other options), run `python main.py`, and read surprise alerts in your terminal.

**Starter project:** This repo is meant to get you running quickly — not as a finished product or trading system. **Clone, fork, and change whatever you want** (parsing rules, alerts, risk checks, data sources). You own your fork and your deployment.

---

## Start here if you are new to coding

You do **not** need to know Python to run this. If you can open a terminal, copy-paste commands, and edit a text file, you can use it.

**Fastest path:** Do the steps in [Quick Start (Step by Step)](#quick-start-step-by-step) from top to bottom. For every setting the bot needs, open [`.env.example`](.env.example) in this repo — that file has long comments explaining **each line**, **when it is required**, and **when you can ignore it**. After you understand a line, copy `.env.example` to `.env` and fill in your real keys there (never edit `.env.example` as your “live” secrets file; keep it as a template).

**What you will touch:** a terminal (5–10 commands), one file named `.env` (two API keys for the default setup), and optionally a JSON file if you pick the “bring your own data” option later.

---

## What Is This?

When a public company reports quarterly earnings, the results are published as a press release on PR wire services (Business Wire, PR Newswire, etc.). Those releases contain the actual EPS and revenue numbers — often **minutes before** the same information appears on Yahoo Finance, CNBC, or social media.

**RTPR** is the service that delivers those wire releases to your code in real time (WebSocket). This bot uses your RTPR subscription to listen for today’s earnings names, reads each release as it arrives, and compares parsed numbers to analyst estimates so you can see **beats, misses, and how big the surprise is** without building the plumbing yourself.

### What it does, step by step:

1. Loads today's earnings calendar and estimates from a provider you choose ([Finnhub](https://finnhub.io), [Financial Modeling Prep](https://site.financialmodelingprep.com), [Alpha Vantage](https://www.alphavantage.co), or a **JSON file** you generate elsewhere)
2. Connects to **RTPR** ([rtpr.io](https://rtpr.io)) over the WebSocket API to receive press releases in real time
3. For each press release on an earnings ticker, uses regex to parse actual EPS and revenue from the text
4. Compares the actual numbers against analyst estimates
5. If the surprise exceeds your threshold (default 2%), prints an alert

---

## What You'll Need

Before you start, make sure you have these three things:

### 1. Python 3.10 or newer

You need Python installed on your computer. To check, open a terminal and run:

```bash
python3 --version
```

You should see something like `Python 3.12.3`. If you get an error or your version is below 3.10, install Python:

- **Mac:** Download from [python.org/downloads](https://www.python.org/downloads/) or install via Homebrew: `brew install python`
- **Windows:** Download from [python.org/downloads](https://www.python.org/downloads/). During install, check the box that says **"Add Python to PATH"**.
- **Linux:** Use your package manager, e.g. `sudo apt install python3 python3-pip python3-venv` (Ubuntu/Debian) or `sudo dnf install python3` (Fedora).

### 2. An RTPR API Key

RTPR provides the real-time press release feed that powers this bot.

1. Go to [rtpr.io/sign-up](https://rtpr.io/sign-up) and create an account.
2. Start the **7-day free trial** (no charge until day 8; cancel anytime).
3. After signup, go to [rtpr.io/dashboard](https://rtpr.io/dashboard) to find your API key. It looks like: `rtpr_aBcDeFgHiJkLmNoPqRsTuVwXyZ123456`

### 3. Earnings calendar + estimates (API key or JSON file)

By default the bot uses **Finnhub** (free tier) for the earnings calendar and EPS/revenue estimates. You can switch to **Financial Modeling Prep**, **Alpha Vantage**, or a **JSON file** instead — see [Earnings data providers](#earnings-data-providers) below.

**Finnhub (default):**

1. Go to [finnhub.io](https://finnhub.io) and click **"Get free API key"**.
2. Sign up with your email.
3. Copy your key into `.env` as `FINNHUB_API_KEY`.

---

## Quick Start (Step by Step)

Follow these steps **in order**. Do not skip ahead — each step assumes the previous one worked.

**Checklist — you will need:**

- [ ] This project’s folder on your computer (from `git clone` or a ZIP download)
- [ ] Python 3.10+ installed ([see below](#1-python-310-or-newer))
- [ ] An RTPR account + API key ([see below](#2-an-rtpr-api-key))
- [ ] A Finnhub account + API key for the **default** setup ([see below](#3-earnings-calendar--estimates-api-key-or-json-file))

---

### Step 1: Get the project onto your computer

**Option A — Git (recommended if you use GitHub):**

```bash
git clone https://github.com/rtpr-official/earnings-surprise-bot.git
cd earnings-surprise-bot
```

**Option B — No Git:** Download this repository as a ZIP from GitHub, unzip it, then open a terminal **inside** the unzipped folder (the folder that contains `main.py`). On Mac, you can drag that folder onto the Terminal icon while holding ⌘ to `cd` into it.

**How to know you are in the right folder:** Run `ls` (Mac/Linux) or `dir` (Windows). You should see `main.py`, `requirements.txt`, and `.env.example`.

---

### Step 2: Create a virtual environment

A virtual environment keeps this project's dependencies separate from the rest of your system.

**Mac / Linux:**

```bash
python3 -m venv venv
source venv/bin/activate
```

**Windows (Command Prompt):**

```bash
python -m venv venv
venv\Scripts\activate
```

**Windows (PowerShell):**

```bash
python -m venv venv
venv\Scripts\Activate.ps1
```

After activating, your terminal prompt should show `(venv)` at the beginning.

### Step 3: Install dependencies

Stay in the project folder (with `(venv)` showing if you use a venv). Run:

```bash
pip install -r requirements.txt
```

If `pip` is not found, try `python3 -m pip install -r requirements.txt` (Mac/Linux) or `python -m pip install -r requirements.txt` (Windows).

Wait until the command finishes with no red “ERROR” text.

---

### Step 4: Create your `.env` file and add keys

This is the step most beginners find confusing — take it slowly.

#### 4a — Create `.env` from the template

In the **same folder as `main.py`**, run:

```bash
cp .env.example .env
```

On Windows Command Prompt (same folder):

```text
copy .env.example .env
```

You should now see a new file named `.env` next to `main.py`.

#### 4b — Open `.env` in a plain text editor

- **Windows:** Right‑click `.env` → Open with → Notepad.
- **Mac:** Right‑click → Open With → TextEdit. In TextEdit, use **Format → Make Plain Text** so you do not save rich formatting.
- **VS Code / Cursor:** File → Open → choose `.env`.

**Tip:** Open [`.env.example`](.env.example) in another tab if you want to read the long explanations; your **real secrets** go only in `.env`.

#### 4c — Minimum configuration (recommended for first run)

For your **first** successful run, you only need **two** lines filled with real values (leave everything else as-is or commented):

```env
RTPR_API_KEY=paste_your_rtpr_key_here
FINNHUB_API_KEY=paste_your_finnhub_key_here
```

Do **not** add quotes unless your key literally contains a quote (it should not).  
Do **not** add spaces around `=` — wrong: `RTPR_API_KEY = rtpr_...` — right: `RTPR_API_KEY=rtpr_...`

You do **not** need to set `EARNINGS_PROVIDER` for this — leaving it unset means **Finnhub** (the default).

#### 4d — Later: other data sources (optional)

When you are comfortable, you can switch calendar source — see [Earnings data providers](#earnings-data-providers). Then you set **one** extra line, e.g. `EARNINGS_PROVIDER=fmp`, and the matching API key section in `.env.example` explains what to fill.

**Important:** Never share your `.env` file or post it online. Do not commit it to git (this repo’s `.gitignore` already ignores `.env`).

---

### Step 5: Run the bot

```bash
python main.py
```

### Step 6: What you should see

When the bot starts, you'll see output like this:

```
============================================================
  Earnings Surprise Bot
============================================================
  Time: 2026-04-03 09:15:32 ET
============================================================

[main] Loading today's earnings calendar...

[Earnings] Provider=finnhub — fetching calendar for 2026-04-03...
[Earnings] Finnhub returned 47 tickers
  AAPL: EPS est=2.35, Rev est=$124.50B
  MSFT: EPS est=3.10, Rev est=$65.20B
  ...

[Earnings] Watching 47 tickers, 42 with estimates
[Earnings] EPS threshold: 2%, Revenue threshold: 2%

[main] Watching 47 tickers, 42 with estimates

============================================================
  Connecting to RTPR — listening for earnings articles...
  Press Ctrl+C to stop the bot.
============================================================

[RTPR] WebSocket connected
[RTPR] Subscribed to ALL tickers (firehose mode)
```

The bot is now running and waiting for articles. When a company beats or misses, you'll see:

```
============================================================
  EARNINGS SURPRISE ALERT — AAPL
============================================================
  Title: Apple Reports Q2 2026 Results
  Time:  2026-04-03 16:01:12 ET

  >> EPS BEAT: actual $2.58 vs est $2.35 (+9.8%)
  >> Revenue BEAT: actual $128.70B vs est $124.50B (+3.4%)

  Parsed EPS:     $2.58
  Parsed Revenue: $128.70B
============================================================
```

Press **Ctrl+C** at any time to stop the bot.

---

## Common beginner mistakes

| Problem | What to check |
|--------|----------------|
| `python3: command not found` | Install Python, or try `python` instead of `python3` (Windows). |
| `No such file: requirements.txt` | Your terminal is not in the project folder. `cd` to the folder that contains `main.py`. |
| `ERROR: RTPR_API_KEY is not set` | You did not create `.env`, or the file is named wrong (must be exactly `.env`), or the line is misspelled. |
| `ModuleNotFoundError` | You skipped Step 3, or the venv is not activated — run `pip install -r requirements.txt` again inside the venv. |
| Bot runs but “0 tickers” | Often normal on a day with no earnings; or `FINNHUB_API_KEY` is wrong; see [Troubleshooting](#troubleshooting). |
| Keys “do not work” but look right | A space before/after `=`, smart quotes from Word, or editing `.env.example` instead of `.env`. |

---

## How It Works

```
┌─────────────────────────────────────────────────────────┐
│                      main.py                            │
│  1. Loads .env (API keys + thresholds)                  │
│  2. Calls earnings.setup() → earnings_providers (calendar) │
│  3. Connects to RTPR WebSocket                          │
└───────────────────────┬─────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────┐
│                   rtpr_client.py                         │
│  WebSocket connection to wss://ws.rtpr.io               │
│  Receives articles in real time, handles reconnection   │
└───────────────────────┬─────────────────────────────────┘
                        │ new article arrives
                        ▼
┌─────────────────────────────────────────────────────────┐
│                    earnings.py                           │
│  1. Is this ticker reporting today? (filter)            │
│  2. Parse actual EPS + revenue from text (regex)        │
│  3. Compare vs estimates — alert if surprise > threshold│
└─────────────────────────────────────────────────────────┘
```

**main.py** loads your configuration and starts everything. **earnings_providers.py** loads today's tickers and estimates from Finnhub, FMP, Alpha Vantage, or a JSON file. **rtpr_client.py** maintains the WebSocket to RTPR. **earnings.py** parses press releases and detects surprises.

---

## Earnings data providers

Set **`EARNINGS_PROVIDER`** in `.env` to choose where calendar + estimates come from. Only the key for your chosen provider is required.

| `EARNINGS_PROVIDER` | API key / path | Notes |
|---------------------|----------------|--------|
| `finnhub` (default) | `FINNHUB_API_KEY` | One call per day; EPS + revenue estimates when available. [finnhub.io](https://finnhub.io) |
| `fmp` | `FMP_API_KEY` | [Financial Modeling Prep](https://site.financialmodelingprep.com) free tier; calendar includes `epsEstimated` / `revenueEstimated` when available. |
| `alphavantage` | `ALPHAVANTAGE_API_KEY` | Uses `EARNINGS_CALENDAR` (CSV). Free tier is rate-limited; this endpoint often has **EPS estimate only** (no revenue). [alphavantage.co](https://www.alphavantage.co) |
| `json_file` | `EARNINGS_JSON_PATH` | **No earnings API key.** Your other script writes a JSON file; the bot reads it at startup. Best if you already aggregate data elsewhere. |

Example — use FMP:

```
EARNINGS_PROVIDER=fmp
FMP_API_KEY=your_key_here
```

Example — use a JSON file:

```
EARNINGS_PROVIDER=json_file
EARNINGS_JSON_PATH=./earnings_data.json
```

Copy [`earnings_data.example.json`](earnings_data.example.json) to `earnings_data.json` and edit. Supported shapes:

**Shape A — object with `tickers` and `estimates`:**

```json
{
  "tickers": ["AAPL", "MSFT"],
  "estimates": {
    "AAPL": { "eps_estimate": 2.35, "revenue_estimate": 124500000000 },
    "MSFT": { "eps_estimate": 3.10, "revenue_estimate": 65200000000 }
  }
}
```

You can also use Finnhub-style keys: `epsEstimate`, `revenueEstimate`.

**Shape B — array of rows (handy for exports):**

```json
[
  { "symbol": "AAPL", "eps_estimate": 2.35, "revenue_estimate": 124500000000 },
  { "symbol": "MSFT", "epsEstimate": 3.10 }
]
```

Each row needs at least `symbol` (or `ticker`). Optional: `eps_estimate` / `epsEstimate`, `revenue_estimate` / `revenueEstimate`.

If a ticker is listed for today but has **no** estimates object, the bot still watches that ticker’s press releases, but it cannot compute a surprise until at least one estimate field exists.

---

## Configuration

All configuration lives in your **`.env`** file (the one you created from `.env.example` — not the example file itself).

**Field-by-field help:** Open [`.env.example`](.env.example) in this repository. Every variable has comments explaining what it does, **whether you must fill it in**, and **when you can leave it alone or commented out**. The table below is a short summary; the `.env.example` comments are the detailed version for beginners.

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `RTPR_API_KEY` | Yes | — | Your RTPR API key from [rtpr.io/dashboard](https://rtpr.io/dashboard) |
| `EARNINGS_PROVIDER` | No | `finnhub` | `finnhub`, `fmp`, `alphavantage`, or `json_file` |
| `FINNHUB_API_KEY` | If provider is `finnhub` | — | [finnhub.io](https://finnhub.io) |
| `FMP_API_KEY` | If provider is `fmp` | — | [financialmodelingprep.com](https://site.financialmodelingprep.com/developer/docs/) |
| `ALPHAVANTAGE_API_KEY` | If provider is `alphavantage` | — | [alphavantage.co](https://www.alphavantage.co/support/#api-key) |
| `EARNINGS_JSON_PATH` | If provider is `json_file` | — | Path to JSON (see above) |
| `EPS_THRESHOLD` | No | `0.02` | Minimum EPS surprise % to alert (0.02 = 2%) |
| `REVENUE_THRESHOLD` | No | `0.02` | Minimum revenue surprise % to alert (0.02 = 2%) |

### Adjusting thresholds

Want to only see big surprises? Add these lines to your `.env`:

```
EPS_THRESHOLD=0.10
REVENUE_THRESHOLD=0.10
```

Want to see almost everything? Use very small values:

```
EPS_THRESHOLD=0.001
REVENUE_THRESHOLD=0.001
```

After changing `.env`, restart the bot for the changes to take effect.

---

## Adding Your Own Logic

When a surprise is detected, the bot prints an alert to the console. But the real power is in **adding your own actions**. Open `earnings.py` and search for `YOUR CUSTOM LOGIC HERE` — that's the hook point where you'd add:

- **Discord/Slack notifications** — send a webhook message
- **Email or SMS alerts** — via any email API
- **Trade execution** — call your broker's API
- **CSV logging** — record surprises for backtesting
- **Telegram bot** — push alerts to your phone

The code comments at that location show the exact variables available to you and include a Discord webhook example.

---

## Project Structure

```
earnings-surprise-bot/
├── main.py                    # Entry point — run this to start the bot
├── earnings.py                # Regex parsing, surprise detection
├── earnings_providers.py      # Finnhub / FMP / Alpha Vantage / JSON file loaders
├── rtpr_client.py             # WebSocket client for RTPR
├── earnings_data.example.json # Example JSON for json_file provider
├── .env.example               # Template for .env
├── .env                       # Your secrets (not committed to git)
├── .gitignore
├── requirements.txt
├── LICENSE
└── README.md
```

---

## Troubleshooting

### "ERROR: RTPR_API_KEY is not set"

You haven't configured your API key yet:
1. `cp .env.example .env`
2. Open `.env` and paste your RTPR API key.

### "FINNHUB_API_KEY is not set" (or empty calendar)

If `EARNINGS_PROVIDER=finnhub`, add `FINNHUB_API_KEY` from [finnhub.io](https://finnhub.io). Or switch provider in `.env`.

### FMP or Alpha Vantage errors

- **FMP:** Confirm `FMP_API_KEY` and that your plan includes the earning calendar endpoint.
- **Alpha Vantage:** Free tier is slow and rate-limited; wait a minute between runs. If the response is JSON instead of CSV, the key may be invalid or you hit the limit — read the message printed by the bot.

### JSON file not loading

- Set `EARNINGS_PROVIDER=json_file` and `EARNINGS_JSON_PATH` to an absolute or relative path.
- Validate JSON (e.g. `python -m json.tool earnings_data.json`).
- Compare your file to `earnings_data.example.json`.

### "No tickers loaded for today"

For APIs: normal on weekends/holidays or light earnings days. For `json_file`: ensure `tickers` / `estimates` / array rows include symbols for **today’s** session (the bot does not filter JSON by date — you control what “today” means in your export).

### Bot disconnects when I run another app at the same time

RTPR allows **one active WebSocket connection per API key**. If you start this bot while another application is already connected with the same key (or vice versa), the older connection will be dropped automatically.

**Fix:** Use a separate API key for the bot. You can create an additional account at [rtpr.io/sign-up](https://rtpr.io/sign-up) and put that key in the bot's `.env`. That way both can run at the same time without interfering with each other.

### WebSocket keeps disconnecting and reconnecting

- Check your internet connection.
- Make sure your RTPR API key is valid and not expired. Check at [rtpr.io/dashboard](https://rtpr.io/dashboard).
- If you see close code `4001` in the output, another connection just opened with the same key — see the note above about running multiple apps simultaneously.

### "python3: command not found" or wrong Python version

- Make sure Python 3.10+ is installed (see the Prerequisites section above).
- On some systems, the command is `python` instead of `python3`. Try both.
- If using a virtual environment, make sure it's activated (`(venv)` in your prompt).

### The bot starts but no articles are coming through

- Press releases are published during business hours and earnings announcements (typically before market open or after close). Outside those times, there may be very few articles.
- Make sure your RTPR subscription is active at [rtpr.io/dashboard](https://rtpr.io/dashboard).

---

## Links

- **RTPR Website:** [rtpr.io](https://rtpr.io)
- **RTPR API Docs:** [rtpr.io/docs](https://rtpr.io/docs)
- **RTPR Sign Up:** [rtpr.io/sign-up](https://rtpr.io/sign-up) (7-day free trial)
- **RTPR Discord:** [discord.gg/hhdVeKcKN5](https://discord.gg/hhdVeKcKN5)
- **Finnhub:** [finnhub.io](https://finnhub.io)
- **Financial Modeling Prep:** [site.financialmodelingprep.com](https://site.financialmodelingprep.com/developer/docs/)
- **Alpha Vantage:** [alphavantage.co](https://www.alphavantage.co/documentation/)

---

## Disclaimer

**Software “as is.”** This project is provided for education and experimentation. It may contain bugs, miss or mis-parse numbers, use incomplete data, or behave differently than you expect. **We do not warrant** that it is accurate, complete, timely, or fit for any purpose. Use it **at your own risk**.

**Not financial, investment, or trading advice.** Nothing in this repository is a recommendation to buy, sell, or hold any security. Alerts and printed output are **informational only**.

**Your decisions, your responsibility.** You alone are responsible for how you use this code — including any trades, alerts, automations, or compliance with laws and broker rules in your jurisdiction. **You should verify** important figures and strategies with independent sources and, where appropriate, a qualified professional before acting.

**Limitation of liability.** To the maximum extent permitted by law, the authors and contributors are **not liable** for any damages or losses arising from use of this software, including indirect or consequential damages.

The [MIT License](LICENSE) also includes a standard disclaimer of warranty and limitation of liability — read the `LICENSE` file for the full legal text.

---

## License

This project is licensed under the [MIT License](LICENSE). You may use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the software, subject to the conditions in that file.
