"""
main.py — Entry point for the Earnings Surprise Bot.

This is the file you run to start the bot:
    python main.py

What it does (in order):
    1. Loads your API keys from the .env file
    2. Loads today's earnings calendar + estimates (Finnhub, FMP, Alpha Vantage,
       or a JSON file — see EARNINGS_PROVIDER in README)
    3. Connects to the RTPR real-time press release feed
    4. For each incoming article, checks for earnings surprises
    5. Prints an alert when a company beats or misses estimates

The bot runs continuously until you press Ctrl+C to stop it. You can leave
it running overnight — at 5:00 AM ET each day the earnings calendar for the
new trading day is automatically reloaded (the server sends a ping every
~30 seconds, and we use that heartbeat to check whether a refresh is due).

See the README for detailed setup instructions.
"""

import os
import sys
from datetime import datetime

import pytz
from dotenv import load_dotenv

import earnings
from rtpr_client import RTPRClient


# ============================================================================
# Startup Banner
# ============================================================================

def print_banner():
    """Print a startup banner with the current time and thresholds."""
    eastern = pytz.timezone("US/Eastern")
    now = datetime.now(eastern).strftime("%Y-%m-%d %H:%M:%S ET")

    print("=" * 60)
    print("  Earnings Surprise Bot")
    print("=" * 60)
    print(f"  Time: {now}")
    print("=" * 60)
    print()


# ============================================================================
# Main
# ============================================================================

def main():
    """
    Boot sequence:
        1. Load .env
        2. Validate API keys
        3. Fetch today's earnings calendar
        4. Connect to RTPR and start streaming
    """

    # ---- Step 1: Load environment variables (.env file) ----
    # python-dotenv reads your .env file and sets the values as
    # environment variables so the rest of the code can use
    # os.environ.get("RTPR_API_KEY"), etc.
    load_dotenv()

    # ---- Print startup banner ----
    print_banner()

    # ---- Step 2: Validate the RTPR API key ----
    rtpr_api_key = os.environ.get("RTPR_API_KEY", "")

    if not rtpr_api_key or rtpr_api_key == "your_rtpr_api_key_here":
        print("ERROR: RTPR_API_KEY is not set.")
        print()
        print("To fix this:")
        print("  1. Copy .env.example to .env:")
        print("       cp .env.example .env")
        print("  2. Open .env and replace 'your_rtpr_api_key_here' with")
        print("     your actual API key from https://rtpr.io/dashboard")
        print()
        print("Don't have an account? Sign up at https://rtpr.io/sign-up")
        print("  (7-day free trial, no charge until day 8)")
        sys.exit(1)

    # ---- Step 3: Initialize the earnings engine ----
    # This loads today's earnings calendar and analyst estimates from the
    # provider you configured (EARNINGS_PROVIDER in .env).
    print("[main] Loading today's earnings calendar...\n")
    earnings.setup()

    ticker_count = len(earnings.today_tickers)
    estimate_count = len(earnings.estimates)
    print(f"\n[main] Watching {ticker_count} tickers, "
          f"{estimate_count} with estimates")

    # ---- Step 4: Connect to RTPR and start streaming ----
    print()
    print("=" * 60)
    print("  Connecting to RTPR — listening for earnings articles...")
    print("  Press Ctrl+C to stop the bot.")
    print("=" * 60)
    print()

    # Create the WebSocket client. We subscribe to ALL tickers ("*")
    # because we need to see articles for every company reporting today.
    # The earnings.on_article() function filters to only relevant ones.
    #
    # on_new_day=earnings.setup wires up the daily 5 AM ET calendar refresh.
    # The client calls it automatically when the date changes — no extra
    # thread needed, it piggybacks on the server's ping heartbeat.
    client = RTPRClient(
        api_key=rtpr_api_key,
        tickers=["*"],
        on_article=earnings.on_article,
        on_new_day=earnings.setup,
    )

    try:
        client.run()
    except KeyboardInterrupt:
        print("\n[main] Bot stopped by user (Ctrl+C). Goodbye!")


# ============================================================================
# Script Entry Point
# ============================================================================
# This block runs when you execute: python main.py
# It does NOT run if this file is imported as a module.

if __name__ == "__main__":
    main()
