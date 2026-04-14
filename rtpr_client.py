"""
rtpr_client.py — WebSocket client for the RTPR real-time press release feed.

This file handles the entire WebSocket lifecycle:
    1. Connect to wss://ws.rtpr.io with your API key
    2. Subscribe to the tickers you care about
    3. Receive articles in real time and pass them to your callback
    4. Respond to server pings to keep the connection alive
    5. Automatically reconnect if the connection drops

How it fits in:
    main.py creates an RTPRClient with:
        - Your RTPR API key (from .env)
        - A list of tickers to subscribe to
        - A callback function that receives each article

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
        )
        client.run()  # Blocks forever, calls handle_article for each article

    Parameters:
        api_key (str):     Your RTPR API key.
        tickers (list):    Tickers to subscribe to. Use ["*"] for all.
        on_article (func): Callback function — called with a dict for each article.
    """

    def __init__(self, api_key, tickers, on_article):
        self.api_key = api_key
        self.tickers = tickers
        self.on_article = on_article

        # Build the WebSocket URL with the API key as a query parameter.
        # RTPR authenticates via this query param (not a header).
        self.ws_url = f"{RTPR_WS_BASE_URL}?apiKey={self.api_key}"

        # Track reconnect attempts for exponential backoff
        self._reconnect_delay = INITIAL_RECONNECT_DELAY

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
            elif msg_type == "ping":
                ws.send(json.dumps({"type": "pong"}))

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
