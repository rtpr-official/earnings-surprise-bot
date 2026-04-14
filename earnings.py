"""
earnings.py — Earnings surprise detection engine.

This file contains all the logic for detecting earnings surprises:
    1. Loading today's earnings calendar + analyst estimates (pluggable provider)
    2. Parsing actual EPS and revenue from press release text (via regex)
    3. Comparing actuals vs estimates and printing surprise alerts

HOW IT WORKS (step by step):
    - On startup, main.py calls setup(), which reads EARNINGS_PROVIDER from .env
      and loads calendar data via earnings_providers.py (Finnhub, FMP, Alpha
      Vantage, or a JSON file you maintain).
    - As articles stream in from RTPR, main.py calls on_article() for each one.
    - on_article() checks if the article's ticker is reporting today. If so,
      it parses the text for actual EPS/revenue using regex, compares against
      estimates, and prints an alert if the surprise exceeds the threshold.

WHAT YOU MIGHT WANT TO CUSTOMIZE:
    - Pick a data source: EARNINGS_PROVIDER in .env (see README)
    - Change surprise thresholds via EPS_THRESHOLD / REVENUE_THRESHOLD in .env
    - Add your own alert logic where you see "YOUR CUSTOM LOGIC HERE"
    - Add new regex patterns if you find earnings formats we don't catch

Requires (depends on provider):
    - Default finnhub: FINNHUB_API_KEY — https://finnhub.io
    - fmp: FMP_API_KEY — https://site.financialmodelingprep.com
    - alphavantage: ALPHAVANTAGE_API_KEY — https://www.alphavantage.co
    - json_file: EARNINGS_JSON_PATH — no API key needed
"""

import os
import re
import threading
from datetime import datetime

import pytz

import earnings_providers


# ============================================================================
# Timezone Configuration
# ============================================================================

# US/Eastern is used because US stock markets (NYSE, NASDAQ) operate on
# Eastern Time and most earnings are released relative to market hours.
EASTERN_TZ = pytz.timezone("US/Eastern")


# ============================================================================
# Module State
# ============================================================================
# These are populated by setup() and used by on_article().

# Surprise thresholds (set by setup(), can be overridden via .env)
eps_threshold = 0.02
revenue_threshold = 0.02

# Set of all ticker symbols reporting earnings today (e.g., {"AAPL", "MSFT"})
today_tickers = set()

# Dict of analyst estimates, keyed by ticker.
# Example: {"AAPL": {"eps_estimate": 2.35, "revenue_estimate": 124500000000}}
estimates = {}

# Tracks article IDs we've already processed (prevents duplicate alerts)
_processed_ids = set()

# Thread lock — the WebSocket runs callbacks from its own thread,
# so we need to protect the _processed_ids set from concurrent access.
_lock = threading.Lock()


# ============================================================================
# Regex Patterns — EPS (Earnings Per Share)
# ============================================================================
# These patterns match the most common ways companies report EPS in press
# releases. Each pattern captures the dollar amount as a regex group.
#
# If you find an earnings format that isn't being caught, add a new
# re.compile(...) entry to this list. The parser tries each pattern in
# order and uses the first match.

EPS_PATTERNS = [
    # Pattern 1: "earnings per share of $1.23"
    #             "diluted earnings per share was $1.23"
    #             "EPS came in at $1.23"
    re.compile(
        r"(?:diluted\s+)?(?:earnings?\s+per\s+(?:diluted\s+)?share|EPS)"
        r"\s+(?:of|was|were|came\s+in\s+at)\s+\$?([\d]+\.[\d]+)",
        re.IGNORECASE,
    ),

    # Pattern 2: "$1.23 per diluted share"
    #             "$1.23 per share"
    re.compile(
        r"\$\s*([\d]+\.[\d]+)\s+per\s+(?:diluted\s+)?share",
        re.IGNORECASE,
    ),

    # Pattern 3: "EPS: $1.23"
    #             "EPS of $1.23"
    re.compile(
        r"\bEPS[:\s]+\$?([\d]+\.[\d]+)",
        re.IGNORECASE,
    ),
]

# Special pattern for losses — companies report these differently.
# "net loss per share of $0.45" → we return -0.45 (negative).
LOSS_PATTERN = re.compile(
    r"(?:net\s+)?loss\s+per\s+(?:diluted\s+)?share\s+(?:of|was|were)\s+\$?([\d]+\.[\d]+)",
    re.IGNORECASE,
)


# ============================================================================
# Regex Patterns — Revenue
# ============================================================================
# Revenue is reported with a dollar amount and a unit (billion/million).
# We capture both and multiply to get the raw number.
#
# Example: "revenue of $4.2 billion" → 4,200,000,000

REVENUE_PATTERNS = [
    # Pattern 1: "revenue of $1.23 billion"
    #             "total revenues were $456.7 million"
    #             "net sales totaled $2.1 billion"
    re.compile(
        r"(?:total\s+)?(?:net\s+)?(?:revenue|revenues|sales)"
        r"\s+(?:of|was|were|totaled|reached|reported)\s+"
        r"\$?([\d]+(?:\.[\d]+)?)\s*(billion|million|B|M)\b",
        re.IGNORECASE,
    ),

    # Pattern 2: "$1.23 billion in revenue"
    re.compile(
        r"\$\s*([\d]+(?:\.[\d]+)?)\s*(billion|million|B|M)"
        r"\s+in\s+(?:total\s+)?(?:net\s+)?(?:revenue|revenues|sales)",
        re.IGNORECASE,
    ),

    # Pattern 3: "revenue: $1.23 billion"
    re.compile(
        r"(?:revenue|revenues|sales)[:\s]+\$?([\d]+(?:\.[\d]+)?)"
        r"\s*(billion|million|B|M)\b",
        re.IGNORECASE,
    ),
]

# Maps unit words/abbreviations to their numeric multiplier.
REVENUE_MULTIPLIERS = {
    "billion": 1_000_000_000,
    "b":       1_000_000_000,
    "million": 1_000_000,
    "m":       1_000_000,
}


# ============================================================================
# Setup
# ============================================================================

def setup():
    """
    Initialize the earnings engine: read thresholds from environment
    variables and load today's earnings calendar from the configured provider.

    Call this once at startup (main.py does this automatically).

    Environment variables (optional — defaults shown):
        EARNINGS_PROVIDER  = finnhub   (finnhub | fmp | alphavantage | json_file)
        EPS_THRESHOLD      = 0.02      (2% minimum EPS surprise to alert)
        REVENUE_THRESHOLD  = 0.02      (2% minimum revenue surprise to alert)
    """
    global eps_threshold, revenue_threshold, today_tickers, estimates

    # ---- Read thresholds from .env (with sensible defaults) ----
    # These are optional. If not set, the defaults (2%) are used.
    try:
        eps_threshold = float(os.environ.get("EPS_THRESHOLD", "0.02"))
    except ValueError:
        eps_threshold = 0.02

    try:
        revenue_threshold = float(os.environ.get("REVENUE_THRESHOLD", "0.02"))
    except ValueError:
        revenue_threshold = 0.02

    # ---- Load calendar + estimates from the selected provider ----
    # earnings_providers.load_earnings_data() returns fresh sets/dicts;
    # we replace module-level state so repeated setup() calls (e.g. tests)
    # do not accumulate stale tickers.
    new_tickers, new_estimates = earnings_providers.load_earnings_data()
    today_tickers = new_tickers
    estimates = new_estimates

    # ---- Print per-ticker lines (same UX as before) ----
    for symbol in sorted(today_tickers):
        est = estimates.get(symbol, {})
        eps_disp = est.get("eps_estimate", "N/A")
        rev_disp = format_revenue(est.get("revenue_estimate"))
        print(
            f"  {symbol}: "
            f"EPS est={eps_disp}, "
            f"Rev est={rev_disp}"
        )

    print(f"\n[Earnings] Watching {len(today_tickers)} tickers, "
          f"{len(estimates)} with estimates")
    print(f"[Earnings] EPS threshold: {eps_threshold:.0%}, "
          f"Revenue threshold: {revenue_threshold:.0%}")

    if not today_tickers:
        print(
            "\n[Earnings] No tickers loaded for today. "
            "The bot will still run but won't produce earnings alerts. "
            "Check EARNINGS_PROVIDER and API keys / JSON path in .env."
        )


# ============================================================================
# Article Handler
# ============================================================================

def on_article(article):
    """
    Process an incoming article from RTPR.

    Checks if the article's ticker is reporting earnings today. If so,
    parses the article for actual EPS/revenue and compares against
    estimates. Prints an alert if the surprise exceeds the threshold.

    Parameters:
        article (dict): Article data from the RTPR WebSocket. Key fields:
            - "ticker"       (str): Stock symbol, e.g. "AAPL"
            - "title"        (str): Article headline
            - "article_body" (str): Full article text (plain text)
            - "id"           (str): Unique article identifier
    """
    ticker = article.get("ticker", "").strip().upper()
    title = article.get("title", "N/A")

    # ---- Filter: only care about tickers reporting today ----
    if ticker not in today_tickers:
        return

    # ---- Deduplicate: skip if we've already seen this article ----
    article_id = article.get("id", "")
    with _lock:
        if article_id in _processed_ids:
            return
        _processed_ids.add(article_id)

    print(f"\n[Earnings] Article for earnings ticker: [{ticker}] {title}")

    # ---- Parse the article body ----
    article_body = article.get("article_body", "")
    if not article_body:
        print(f"  [{ticker}] No article body to parse — skipping")
        return

    # ---- Check for surprise ----
    _check_surprise(ticker, title, article_body)


# ============================================================================
# Parsing Helpers
# ============================================================================

def parse_eps(text):
    """
    Extract the EPS (earnings per share) from article text using regex.

    Tries the loss pattern first (since losses are reported differently),
    then tries each EPS pattern in order.

    Parameters:
        text (str): The full article body text.

    Returns:
        float or None: The parsed EPS value, or None if not found.
                       Negative values indicate a loss.
    """
    # Check for a loss first — these use different phrasing
    loss_match = LOSS_PATTERN.search(text)
    if loss_match:
        try:
            return -float(loss_match.group(1))
        except (ValueError, IndexError):
            pass

    # Try each EPS pattern in order, return first match
    for pattern in EPS_PATTERNS:
        match = pattern.search(text)
        if match:
            try:
                return float(match.group(1))
            except (ValueError, IndexError):
                continue

    return None


def parse_revenue(text):
    """
    Extract revenue from article text using regex.

    Captures a number and unit (billion/million), then multiplies to get
    the raw dollar amount.

    Parameters:
        text (str): The full article body text.

    Returns:
        float or None: Revenue in raw dollars (e.g., 4200000000.0 for
                       "$4.2 billion"), or None if not found.
    """
    for pattern in REVENUE_PATTERNS:
        match = pattern.search(text)
        if match:
            try:
                value = float(match.group(1))
                unit = match.group(2).lower()
                multiplier = REVENUE_MULTIPLIERS.get(unit, 1)
                return value * multiplier
            except (ValueError, IndexError):
                continue

    return None


def format_revenue(val):
    """
    Format a raw revenue number into a human-readable string.

    Examples:
        4200000000  → "$4.20B"
        56700000    → "$56.70M"
        None        → "N/A"

    Parameters:
        val (float or None): Revenue in raw dollars.

    Returns:
        str: Formatted revenue string.
    """
    if val is None:
        return "N/A"
    if abs(val) >= 1_000_000_000:
        return f"${val / 1_000_000_000:.2f}B"
    if abs(val) >= 1_000_000:
        return f"${val / 1_000_000:.2f}M"
    return f"${val:,.0f}"


# ============================================================================
# Surprise Detection
# ============================================================================

def _check_surprise(ticker, title, article_body):
    """
    Parse actual EPS/revenue from the article and compare to estimates.

    The "surprise percentage" is calculated as:
        surprise = (actual - estimate) / |estimate|

    A positive surprise means the company beat estimates (good news).
    A negative surprise means the company missed estimates (bad news).

    Parameters:
        ticker (str):       Stock ticker symbol (e.g., "AAPL").
        title (str):        Article headline.
        article_body (str): Full article text to parse.
    """
    # ---- Look up estimates for this ticker ----
    est = estimates.get(ticker)
    if not est:
        # Ticker is on today's calendar but we have no estimates to compare.
        return

    # ---- Parse actual numbers from the article text ----
    actual_eps = parse_eps(article_body)
    actual_rev = parse_revenue(article_body)

    # If we couldn't parse either number, there's nothing to compare
    if actual_eps is None and actual_rev is None:
        return

    # ---- Compare actuals vs estimates ----
    alerts = []

    # -- EPS comparison --
    if actual_eps is not None and "eps_estimate" in est:
        est_eps = est["eps_estimate"]
        # Avoid division by zero for near-zero estimates
        if abs(est_eps) > 0.001:
            # Surprise formula: (actual - estimate) / |estimate|
            # Example: actual $1.50 vs estimate $1.00 → +50% BEAT
            surprise_pct = (actual_eps - est_eps) / abs(est_eps)
            direction = "BEAT" if surprise_pct > 0 else "MISS"

            if abs(surprise_pct) >= eps_threshold:
                alerts.append(
                    f"EPS {direction}: actual ${actual_eps:.2f} vs "
                    f"est ${est_eps:.2f} ({surprise_pct:+.1%})"
                )

    # -- Revenue comparison --
    if actual_rev is not None and "revenue_estimate" in est:
        est_rev = est["revenue_estimate"]
        if abs(est_rev) > 0:
            surprise_pct = (actual_rev - est_rev) / abs(est_rev)
            direction = "BEAT" if surprise_pct > 0 else "MISS"

            if abs(surprise_pct) >= revenue_threshold:
                alerts.append(
                    f"Revenue {direction}: actual {format_revenue(actual_rev)} "
                    f"vs est {format_revenue(est_rev)} ({surprise_pct:+.1%})"
                )

    # ---- Print results ----
    if not alerts:
        # Numbers were parsed but the surprise was within threshold —
        # print a quiet summary so the user knows the bot is working.
        inline = []
        if actual_eps is not None and "eps_estimate" in est:
            pct = (
                (actual_eps - est["eps_estimate"]) / abs(est["eps_estimate"])
                if abs(est["eps_estimate"]) > 0.001
                else 0
            )
            inline.append(
                f"EPS ${actual_eps:.2f} vs est "
                f"${est['eps_estimate']:.2f} ({pct:+.1%})"
            )
        if actual_rev is not None and "revenue_estimate" in est:
            pct = (
                (actual_rev - est["revenue_estimate"]) / abs(est["revenue_estimate"])
                if abs(est["revenue_estimate"]) > 0
                else 0
            )
            inline.append(
                f"Rev {format_revenue(actual_rev)} vs est "
                f"{format_revenue(est['revenue_estimate'])} ({pct:+.1%})"
            )
        if inline:
            print(f"  [{ticker}] Within threshold: {' | '.join(inline)}")
        return

    # ================================================================
    # SURPRISE DETECTED — Print a prominent alert
    # ================================================================
    separator = "=" * 60
    now_str = datetime.now(EASTERN_TZ).strftime("%Y-%m-%d %H:%M:%S ET")

    print(f"\n{separator}")
    print(f"  EARNINGS SURPRISE ALERT — {ticker}")
    print(separator)
    print(f"  Title: {title}")
    print(f"  Time:  {now_str}")
    print()
    for alert_line in alerts:
        print(f"  >> {alert_line}")
    print()
    if actual_eps is not None:
        print(f"  Parsed EPS:     ${actual_eps:.2f}")
    if actual_rev is not None:
        print(f"  Parsed Revenue: {format_revenue(actual_rev)}")
    print(separator)

    # ================================================================
    # --- YOUR CUSTOM LOGIC HERE ---
    #
    # This is where you'd add your own actions when a surprise
    # is detected. Some ideas:
    #
    #   - Send a Discord/Slack webhook notification
    #   - Send an email or SMS alert
    #   - Log to a CSV file for later analysis
    #   - Trigger a trade via your broker's API
    #   - Push to a Telegram bot
    #
    # The variables available to you at this point:
    #   ticker      — stock symbol (str), e.g. "AAPL"
    #   title       — article headline (str)
    #   alerts      — list of alert strings describing each surprise
    #   actual_eps  — parsed EPS (float or None)
    #   actual_rev  — parsed revenue in dollars (float or None)
    #   est         — dict with "eps_estimate" and/or "revenue_estimate"
    #
    # Example: send to a Discord webhook
    #   import requests
    #   webhook_url = os.environ.get("DISCORD_WEBHOOK_URL")
    #   if webhook_url:
    #       msg = f"**{ticker}** Earnings Surprise!\n" + "\n".join(alerts)
    #       requests.post(webhook_url, json={"content": msg})
    #
    # ================================================================
