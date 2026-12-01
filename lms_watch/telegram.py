"""Telegram Bot API sender (fallback when Zalo is down). Usage: python -m lms_watch.telegram <token> -> prints chat ids."""
import sys

import requests

from .zalo import _split_text

LIMIT = 4096  # Telegram sendMessage text limit


def _post(token: str, method: str, payload: dict) -> dict:
    try:
        data = requests.post(f"https://api.telegram.org/bot{token}/{method}", json=payload, timeout=30).json()
    except (requests.RequestException, ValueError) as exc:
        # the exception text contains the URL, which embeds the bot token
        raise RuntimeError(f"Telegram {method} error: {type(exc).__name__}") from None
    if not data.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {data.get('description')}")
    return data


def send(bot_token: str, chat_id: str, text: str) -> None:
    for chunk in _split_text(text, LIMIT):
        _post(bot_token, "sendMessage", {"chat_id": chat_id, "text": chunk, "disable_web_page_preview": True})


def get_chat_ids(bot_token: str) -> list[str]:
    ids = [str(u["message"]["chat"]["id"]) for u in _post(bot_token, "getUpdates", {})["result"] if "message" in u]
    return sorted(set(ids))


if __name__ == "__main__":
    print("\n".join(get_chat_ids(sys.argv[1])) or "No chat_id found. Send your bot a message first.")
