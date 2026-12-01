import json
import os
import sys
import time
from pathlib import Path

from . import lms, telegram, zalo
from .diff import diff

STATE = Path(__file__).resolve().parent.parent / "state.json"
ENV = STATE.with_name(".env")


def load_env():
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            k, sep, v = line.partition("=")
            if sep and not line.lstrip().startswith("#"):
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def main(dry_run: bool) -> int:
    load_env()
    sys.stdout.reconfigure(encoding="utf-8")  # Windows console is cp1252; messages contain emoji
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}

    def out(msgs):
        for m in msgs:
            if dry_run:
                print(m, "\n---")
            elif os.environ.get("TELEGRAM_BOT_TOKEN"):  # Telegram wins when configured (Zalo fallback)
                telegram.send(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"], m)
            else:
                zalo.send(os.environ["ZALO_BOT_TOKEN"], os.environ["ZALO_CHAT_ID"], m)

    codes = tuple(c.strip() for c in os.environ.get("COURSES", "").split(",") if c.strip())

    def snapshot():
        # A saved mobile-app token avoids an SSO login every run (looks like the Moodle app syncing).
        if os.environ.get("LMS_TOKEN"):
            try:
                return lms.fetch_snapshot(os.environ["LMS_TOKEN"], codes)
            except lms.InvalidToken as e:  # only a dead token needs SSO; LMS outages must not hammer SSO with the password
                print(f"LMS_TOKEN rejected, logging in instead: {e}", file=sys.stderr)
        return lms.fetch_snapshot(lms.get_token(os.environ["LMS_USER"], os.environ["LMS_PASS"]), codes)

    try:
        try:
            snap = snapshot()
        except Exception as e:  # LMS is often slow at class start: retry once before counting a failure
            print(f"retrying after: {e}", file=sys.stderr)
            time.sleep(20)
            snap = snapshot()
    except Exception as e:  # LMS down / password changed: alert once on the 3rd failure in a row
        state["fail_count"] = state.get("fail_count", 0) + 1
        print(f"LMS error #{state['fail_count']}: {e}", file=sys.stderr)
        if state["fail_count"] == 3:
            out([f"⚠️ LMS watcher lỗi 3 lần liên tiếp: {e}"])
        if not dry_run:
            STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        return 0  # not a red run (GitHub would email each time); the 3-strike alert above is the signal

    msgs, new_state = diff(state, snap, int(time.time()))
    out(msgs)  # send before saving: if Zalo fails, state isn't advanced and messages retry next run
    new_state["fail_count"] = 0
    if not dry_run:
        STATE.write_text(json.dumps(new_state, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    print(f"{len(msgs)} message(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main("--dry-run" in sys.argv))
