"""
nsbot entry point — starts the agent API server and the Telegram bot together.

Usage:
    nsbot            (via installed script after `uv pip install -e .`)
    python -m nsbot  (not wired; use the script)

The agent API runs in a background thread on 127.0.0.1:7654.
The Telegram bot runs in the main thread via its own event loop.
Both share the same process so a single Ctrl-C stops everything.
"""

import logging
import os
import sys
import threading
import time
from pathlib import Path

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger("nsbot")


# ---------------------------------------------------------------------------
# Resolve project root (two levels up from src/nsbot/__init__.py)
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def _ensure_project_on_path() -> None:
    """Make sure bot.py / agent_api.py / menus.py are importable."""
    root_str = str(PROJECT_ROOT)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)


# ---------------------------------------------------------------------------
# Agent API server thread
# ---------------------------------------------------------------------------
def _start_agent_server(host: str = "127.0.0.1", port: int = 7654) -> threading.Thread:
    """
    Start uvicorn in a daemon thread so it dies automatically when the main
    thread (the bot) exits.
    """
    import uvicorn  # noqa: PLC0415 — deferred to keep import order clean

    config = uvicorn.Config(
        "agent_api:app",
        host=host,
        port=port,
        log_level="info",
        loop="asyncio",
    )
    server = uvicorn.Server(config)

    def _run() -> None:
        try:
            server.run()
        except Exception:
            log.exception("Agent API server crashed")

    t = threading.Thread(target=_run, name="agent-api", daemon=True)
    t.start()
    log.info("Agent API starting on http://%s:%s", host, port)
    return t


def _wait_for_agent(host: str = "127.0.0.1", port: int = 7654, timeout: float = 15.0) -> bool:
    """Block until the agent API responds to /health, or timeout."""
    import socket

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=1):
                return True
        except OSError:
            time.sleep(0.3)
    return False


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main() -> None:
    _ensure_project_on_path()

    host = os.getenv("AGENT_HOST", "127.0.0.1")
    port = int(os.getenv("AGENT_PORT", "7654"))

    # Start the agent API in the background.
    _start_agent_server(host=host, port=port)

    log.info("Waiting for agent API to be ready…")
    if not _wait_for_agent(host=host, port=port):
        log.error("Agent API did not start within 15 s — aborting.")
        sys.exit(1)
    log.info("Agent API is up.")

    # Start the Telegram bot in the main thread.
    # bot.py's main() calls app.run_polling() which runs its own event loop.
    from bot import main as bot_main  # noqa: PLC0415

    log.info("Starting Telegram bot…")
    bot_main()
