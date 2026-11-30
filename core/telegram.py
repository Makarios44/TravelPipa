"""
Telegram alerts for the team: new bookings, paid deposits, contacts, reviews and the daily to-do list.

Only outgoing calls to the Telegram Bot API (no server or webhook needed). Configure on Railway:
  TELEGRAM_BOT_TOKEN  — from @BotFather
  TELEGRAM_CHAT_ID    — your chat or group id (several separated by commas)
Messages go out in a background thread and never break or slow down the page.
"""
import html
import json
import logging
import threading
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)
API = "https://api.telegram.org/bot{token}/sendMessage"
LIMIT = 4000  # Telegram allows 4096 characters per message


def configured():
    return bool(settings.TELEGRAM_BOT_TOKEN and chat_ids())


def chat_ids():
    return [c.strip() for c in (settings.TELEGRAM_CHAT_ID or "").split(",") if c.strip()]


def esc(value):
    return html.escape(str(value if value is not None else ""), quote=False)


def _post(chat_id, text):
    body = json.dumps({"chat_id": chat_id, "text": text[:LIMIT], "parse_mode": "HTML",
                       "disable_web_page_preview": True}).encode()
    req = urllib.request.Request(API.format(token=settings.TELEGRAM_BOT_TOKEN), data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=8) as response:
        return json.loads(response.read() or b"{}").get("ok", False)


def send_now(text):
    """Send and wait (management commands, tests). Returns True when every chat got it."""
    if not configured():
        return False
    ok = True
    for chat_id in chat_ids():
        try:
            ok = _post(chat_id, text) and ok
        except Exception as exc:  # network, wrong token, bot blocked...
            logger.warning("Telegram message to %s failed: %s", chat_id, exc)
            ok = False
    return ok


def send(text):
    """Send in the background (requests): the visitor never waits for Telegram."""
    if not configured():
        return False
    if getattr(settings, "TELEGRAM_SYNC", False):  # tests
        return send_now(text)
    threading.Thread(target=send_now, args=(text,), daemon=True).start()
    return True
