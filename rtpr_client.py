"""
rtpr_client.py — WebSocket client for the RTPR real-time press release feed.

This file handles the entire WebSocket lifecycle:
    1. Connect to wss://ws.rtpr.io with your API key
    2. Subscribe to the tickers you care about
    3. Receive articles in real time and pass them to your callback
    4. Respond to server pings to keep the connection alive
    5. Automatically reconnect if the connection drops
    6. Call an optional on_new_day() callback once per day at 5:00 AM ET
       (so earnings calendar + estimates stay current without a restart)

How it fits in:
    main.py creates an RTPRClient with:
        - Your RTPR API key (from .env)
        - A list of tickers to subscribe to
        - A callback function that receives each article
        - (Optional) on_new_day — called at 5 AM ET every day to refresh data

    Then calls client.run(), which blocks forever, streaming articles
    to your callback as they arrive.

RTPR WebSocket Protocol (quick reference):
    - Connect:    wss://ws.rtpr.io/?apiKey=YOUR_KEY
    - Subscribe:  {"action": "subscribe", "tickers": ["AAPL"]} or ["*"]
    - Articles:   {"type": "article", "data": {...}}
    - Ping/Pong:  Server sends {"type": "ping"}, client replies {"type": "pong"}
    - Full docs:  https://rtpr.io/docs
"""

import json
import ssl
import time
from datetime import date

import pytz
import websocket


# ============================================================================
# Configuration
# ============================================================================

# Base URL for the RTPR WebSocket endpoint.
RTPR_WS_BASE_URL = "wss://ws.rtpr.io/"

# How long to wait before reconnecting after a disconnect (seconds).
# Starts at this value and increases on repeated failures.
INITIAL_RECONNECT_DELAY = 5

# Maximum reconnect delay (caps the exponential backoff).
MAX_RECONNECT_DELAY = 60

# The bot refreshes the earnings calendar once per day at this hour (US/Eastern).
# 5 AM ET is before pre-market earnings start (typically 6-7 AM ET) and well
# before the regular session (9:30 AM ET). Finnhub and FMP calendar data for
# the new trading day is available by this time.
DAILY_REFRESH_HOUR_ET = 5

EASTERN_TZ = pytz.timezone("US/Eastern")


# ============================================================================
# RTPR WebSocket Client
# ============================================================================

class RTPRClient:
    """
    Manages a persistent WebSocket connection to RTPR.

    Usage:
        def handle_article(article_data):
            print(article_data["ticker"], article_data["title"])

        client = RTPRClient(
            api_key="rtpr_abc123...",
            tickers=["*"],               # or ["AAPL", "TSLA"]
            on_article=handle_article,
            on_new_day=earnings.setup,   # optional — called at 5 AM ET daily
        )
        client.run()  # Blocks forever, calls handle_article for each article

    Parameters:
        api_key (str):       Your RTPR API key.
        tickers (list):      Tickers to subscribe to. Use ["*"] for all.
        on_article (func):   Callback — called with a dict for each article.
        on_new_day (func):   Optional. Called once per day at DAILY_REFRESH_HOUR_ET
                             (5 AM ET by default). Use this to reload the earnings
                             calendar so a long-running bot stays current.
    """

    def __init__(self, api_key, tickers, on_article, on_new_day=None):
        self.api_key = api_key
        self.tickers = tickers
        self.on_article = on_article
        self.on_new_day = on_new_day

        # Build the WebSocket URL with the API key as a query parameter.
        # RTPR authenticates via this query param (not a header).
        self.ws_url = f"{RTPR_WS_BASE_URL}?apiKey={self.api_key}"

        # Track reconnect attempts for exponential backoff
        self._reconnect_delay = INITIAL_RECONNECT_DELAY

        # Track which calendar date we last loaded so we only refresh once
        # per day (not on every ping). Starts as None so the first day is
        # handled by main.py's explicit earnings.setup() call at startup.
        self._last_loaded_date = date.today()

    # ========================================================================
    # WebSocket Event Handlers
    # ========================================================================

    def _on_open(self, ws):
        """
        Called when the WebSocket connection is established.

        Immediately sends a subscribe message so RTPR knows which
        tickers we want to receive articles for.
        """
        print("[RTPR] WebSocket connected")

        # Send subscribe request. RTPR expects:
        #   {"action": "subscribe", "tickers": ["AAPL", "TSLA"]}
        # or for all tickers:
        #   {"action": "subscribe", "tickers": ["*"]}
        subscribe_msg = json.dumps({
            "action": "subscribe",
            "tickers": self.tickers,
        })
        ws.send(subscribe_msg)

        if self.tickers == ["*"]:
            print("[RTPR] Subscribed to ALL tickers (firehose mode)")
        else:
            print(f"[RTPR] Subscribed to {len(self.tickers)} tickers: "
                  f"{', '.join(self.tickers[:10])}"
                  f"{'...' if len(self.tickers) > 10 else ''}")

        # Reset reconnect delay on successful connection
        self._reconnect_delay = INITIAL_RECONNECT_DELAY

    def _on_message(self, ws, message):
        """
        Called for every message received from the RTPR WebSocket.

        Message types:
            "connected"  — Server confirms the connection is authenticated.
            "subscribed" — Server confirms which tickers we're subscribed to.
            "ping"       — Server heartbeat. We must reply with "pong" or
                           the server will disconnect us after 90 seconds.
            "article"    — A new press release! This is what we're here for.
            "error"      — Something went wrong (bad key, rate limit, etc.).
        """
        try:
            data = json.loads(message)
            msg_type = data.get("type", "")

            # ---- Connection confirmation ----
            if msg_type == "connected":
                print(f"[RTPR] {data.get('message', 'Connected')}")

            # ---- Subscription confirmation ----
            elif msg_type == "subscribed":
                print(f"[RTPR] {data.get('message', 'Subscribed')}")

            # ---- Heartbeat: reply with pong to stay connected ----
            # RTPR sends a ping every ~30 seconds. If we don't reply
            # within 90 seconds, the server closes the connection.
            # We also use the ping as a heartbeat tick to check whether
            # it's time to reload the earnings calendar for a new day.
            elif msg_type == "ping":
                ws.send(json.dumps({"type": "pong"}))
                self._check_daily_refresh()

            # ---- New article: pass to the callback ----
            elif msg_type == "article":
                article_data = data.get("data", {})

                # Call the callback with the article dict.
                # main.py sets this up to route articles to the
                # earnings surprise checker.
                if self.on_article:
                    self.on_article(article_data)

            # ---- Error from server ----
            elif msg_type == "error":
                error_code = data.get("code", "UNKNOWN")
                error_msg = data.get("message", "")
                print(f"[RTPR] Error [{error_code}]: {error_msg}")

                # If the API key is invalid, print a helpful message
                if error_code in ("INVALID_KEY", "UNAUTHORIZED"):
                    print(
                        "[RTPR] Your API key appears to be invalid. "
                        "Check your .env file and make sure RTPR_API_KEY "
                        "is set to a valid key from https://rtpr.io/dashboard"
                    )

        except json.JSONDecodeError:
            # The message wasn't valid JSON — unusual but not fatal
            print(f"[RTPR] Could not parse message: {message[:200]}")
        except Exception as e:
            print(f"[RTPR] Error handling message: {e}")

    def _on_error(self, ws, error):
        """
        Called when a WebSocket error occurs (network issue, etc.).
        The connection will be closed after this, triggering _on_close.
        """
        print(f"[RTPR] WebSocket error: {error}")

    def _on_close(self, ws, close_status_code, close_msg):
        """
        Called when the WebSocket connection is closed.

        Common close codes from RTPR:
            4000 — Missing apiKey query parameter
            4001 — Replaced by a new connection (same key connected elsewhere)
            4003 — Invalid API key
            4004 — Trial expired
            4005 — Connection revoked
        """
        print(f"[RTPR] WebSocket closed (code={close_status_code}, "
              f"reason={close_msg})")

    # ========================================================================
    # Daily Refresh
    # ========================================================================

    def _check_daily_refresh(self):
        """
        Called on every ping (every ~30 seconds). Checks whether a new
        trading day has started and whether it's at or past DAILY_REFRESH_HOUR_ET
        (5 AM ET by default). If both are true and on_new_day was provided,
        calls on_new_day() to reload the earnings calendar and estimates.

        Why on ping?
            The WebSocket ping is the only recurring event we get for free
            from the main loop — no extra thread needed. 5 AM ET has no
            earnings press releases, so there is no risk of the refresh
            overlapping with article processing (everything runs in the same
            thread in the same order).

        Why 5 AM ET?
            Finnhub and FMP calendar data for the new trading day is available
            by then. Pre-market earnings (typically 6-8 AM ET) won't arrive
            until after the refresh, so estimates are ready in time.
        """
        if self.on_new_day is None:
            return

        from datetime import datetime as _dt
        now_et = _dt.now(EASTERN_TZ)
        today = now_et.date()

        # Only refresh once per calendar day, and only after the target hour.
        if today != self._last_loaded_date and now_et.hour >= DAILY_REFRESH_HOUR_ET:
            print(
                f"\n[RTPR] New trading day detected ({today}). "
                f"Reloading earnings calendar at {now_et.strftime('%H:%M ET')}..."
            )
            try:
                self.on_new_day()
                self._last_loaded_date = today
                print(f"[RTPR] Earnings calendar refreshed for {today}.")
            except Exception as e:
                print(f"[RTPR] Daily refresh failed: {e} — will retry on next ping.")

    # ========================================================================
    # Main Run Loop (with auto-reconnect)
    # ========================================================================

    def run(self):
        """
        Connect to RTPR and stream articles forever.

        If the connection drops, automatically reconnects with exponential
        backoff (starting at 5 seconds, capped at 60 seconds). This method
        blocks indefinitely — it's designed to be the last call in main().
        """
        print(f"[RTPR] Connecting to {RTPR_WS_BASE_URL}...")

        while True:
            try:
                # Create a new WebSocket connection.
                # websocket-client's WebSocketApp handles the event loop.
                ws = websocket.WebSocketApp(
                    self.ws_url,
                    on_open=self._on_open,
                    on_message=self._on_message,
                    on_error=self._on_error,
                    on_close=self._on_close,
                )

                # run_forever() blocks until the connection is closed.
                # sslopt disables strict cert checking to avoid issues
                # on some systems.
                ws.run_forever(sslopt={"cert_reqs": ssl.CERT_NONE})

            except KeyboardInterrupt:
                # User pressed Ctrl+C — exit cleanly
                print("\n[RTPR] Shutting down (Ctrl+C)...")
                return

            except Exception as e:
                print(f"[RTPR] Unexpected error: {e}")

            # ---- Reconnect with exponential backoff ----
            print(f"[RTPR] Reconnecting in {self._reconnect_delay} seconds...")
            time.sleep(self._reconnect_delay)

            # Double the delay for next time, capped at the maximum
            self._reconnect_delay = min(
                self._reconnect_delay * 2,
                MAX_RECONNECT_DELAY,
            )
