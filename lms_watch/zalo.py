"""Zalo Bot Platform client (sendMessage & getUpdates).

Official Zalo Bot Platform API references:
- sendMessage: https://bot.zaloplatforms.com/docs/apis/sendMessage/
  - Endpoint: POST https://bot-api.zaloplatforms.com/bot<BOT_TOKEN>/sendMessage
    (legacy alias https://bot-api.zapps.me/bot<BOT_TOKEN>/sendMessage also works)
  - JSON params: {"chat_id": str, "text": str} (optional: parse_mode, text_styles)
  - Text length limit: 1 to 2000 characters.
  - Response: {"ok": true, "result": {"message_id": "...", "date": ...}}
              or {"ok": false, "error_code": <int>, "description": "..."}
- getUpdates: https://bot.zaloplatforms.com/docs/apis/getUpdates/
  - Endpoint: POST https://bot-api.zaloplatforms.com/bot<BOT_TOKEN>/getUpdates
  - JSON params: {"timeout": "<seconds>"} (optional, default 30s; mutually exclusive with Webhook)
  - Response: {"ok": true, "result": {"event_name": "...", "message": {"chat": {"id": "..."}, ...}}}
    Note: returns a single update object per call (not a list like Telegram).
"""

from __future__ import annotations

import os
import sys
import requests

BASE_URL = "https://bot-api.zaloplatforms.com"
MAX_TEXT_LEN = 2000
TIMEOUT = 30


def _split_text(text: str, limit: int = MAX_TEXT_LEN) -> list[str]:
    """Split text into chunks of at most `limit` chars, preferring newline boundaries."""
    if not text:
        return []
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    current = ""

    def flush() -> None:
        nonlocal current
        if current:
            chunks.append(current)
            current = ""

    for line in text.splitlines(keepends=True):
        if len(line) <= limit:
            if len(current) + len(line) <= limit:
                current += line
            else:
                flush()
                current = line
        else:
            flush()
            remaining = line
            while len(remaining) > limit:
                cut = remaining.rfind(" ", 0, limit + 1)
                if cut <= 0:
                    cut = limit
                chunks.append(remaining[:cut])
                remaining = remaining[cut:].lstrip(" ")
            if remaining:
                current = remaining

    flush()
    return [c.strip("\n") or c for c in chunks if c]


def _post(bot_token: str, method: str, payload: dict) -> dict:
    url = f"{BASE_URL}/bot{bot_token}/{method}"
    try:
        resp = requests.post(url, json=payload, timeout=TIMEOUT)
    except requests.RequestException as exc:
        # the exception text contains the URL, which embeds the bot token
        raise RuntimeError(f"Zalo {method} request error: {type(exc).__name__}") from None

    try:
        data = resp.json()
    except ValueError as exc:
        raise RuntimeError(
            f"Zalo {method} returned non-JSON (HTTP {resp.status_code}): {resp.text[:200]}"
        ) from exc

    if not isinstance(data, dict):
        raise RuntimeError(f"Zalo {method} unexpected response: {data!r}")

    if resp.status_code >= 400 and data.get("ok") is not False:
        raise RuntimeError(f"Zalo {method} HTTP {resp.status_code}: {data}")

    return data


def send(bot_token: str, chat_id: str, text: str) -> None:
    """Send text via Zalo Bot Platform sendMessage, splitting over the 2000-char limit."""
    chunks = _split_text(text, MAX_TEXT_LEN)
    if not chunks:
        return

    for chunk in chunks:
        data = _post(bot_token, "sendMessage", {"chat_id": str(chat_id), "text": chunk})
        if not data.get("ok"):
            code = data.get("error_code")
            desc = data.get("description") or str(data)
            raise RuntimeError(f"Zalo sendMessage failed (code={code}): {desc}")


def _extract_chat_id(update: object) -> str | None:
    if not isinstance(update, dict):
        return None
    msg = update.get("message")
    if isinstance(msg, dict):
        chat = msg.get("chat")
        if isinstance(chat, dict) and chat.get("id"):
            return str(chat["id"])
        sender = msg.get("from")
        if isinstance(sender, dict) and sender.get("id"):
            return str(sender["id"])
    return None


def get_chat_ids(bot_token: str, max_polls: int = 20) -> list[str]:
    """Poll getUpdates to collect unique chat IDs from pending incoming messages."""
    seen: list[str] = []
    for i in range(max_polls):
        data = _post(bot_token, "getUpdates", {"timeout": "2"})
        if not data.get("ok"):
            code = data.get("error_code")
            desc = data.get("description") or str(data)
            # 408 = long-poll timeout with no new updates
            if code == 408:
                break
            if i == 0:
                raise RuntimeError(f"Zalo getUpdates failed (code={code}): {desc}")
            break

        result = data.get("result")
        if not result:
            break

        updates = result if isinstance(result, list) else [result]
        found_any = False
        for upd in updates:
            cid = _extract_chat_id(upd)
            if cid:
                found_any = True
                if cid not in seen:
                    seen.append(cid)
        if not found_any:
            break

    return seen


def _cli(argv: list[str]) -> int:
    token = argv[1] if len(argv) > 1 else os.environ.get("ZALO_BOT_TOKEN", "").strip()
    if not token:
        print("Usage: python -m lms_watch.zalo <ZALO_BOT_TOKEN>", file=sys.stderr)
        return 1

    try:
        ids = get_chat_ids(token)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if not ids:
        print("No chat_id found. Send a message to your bot on Zalo first, then run again.")
        return 0

    for cid in ids:
        print(cid)
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv))
