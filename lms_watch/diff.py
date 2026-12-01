import re
from datetime import datetime, timedelta, timezone
from hashlib import sha1
from unicodedata import normalize


IMPORTANT = [
    "thi", "kiểm tra", "giữa kỳ", "giữa kì", "cuối kỳ", "cuối kì", "điểm danh",
    "đổi phòng", "hoãn", "nghỉ", "quiz", "deadline", "exam", "midterm", "final",
]
_IMPORTANT_PATTERN = re.compile(
    r"\b(?:" + "|".join(map(re.escape, IMPORTANT)) + r")\b", re.IGNORECASE
)
_LMS_TZ = timezone(timedelta(hours=7))
_SEEN_KEYS = ("modules", "announcements", "notifications", "messages", "available")
_THRESHOLDS = {"24h": 24 * 3600, "2h": 2 * 3600}


def diff(state: dict, snap: dict, now: int) -> tuple[list[str], dict]:
    old_seen = state.get("seen", {})
    current = {key: set(snap.get(key, {})) for key in _SEEN_KEYS if key != "available"}
    current["available"] = {
        module_id for module_id, module in snap["modules"].items() if module.get("available", True)
    }
    seen = {key: set(old_seen.get(key, current[key])) for key in _SEEN_KEYS}
    courses = snap["courses"]
    if "courses" in state:
        known_courses = set(state["courses"])
    else:
        old_modules = set(old_seen.get("modules", []))
        known_courses = {
            module["course"] for module_id, module in snap["modules"].items()
            if module_id in old_modules
        }
    sections = snap.get("sections", {})
    section_hashes = {
        section_id: sha1(section["text"].encode("utf-8")).hexdigest()[:12]
        for section_id, section in sections.items()
    }
    events = snap["events"]
    reminded = {
        event_id: sorted(set(thresholds))
        for event_id, thresholds in sorted(state.get("reminded", {}).items())
        if event_id in events
    }
    new_state = {
        "seen": {key: sorted(seen[key] | current[key]) for key in _SEEN_KEYS},
        "courses": sorted(known_courses.union(courses)),
        "sections": {**state.get("sections", {}), **section_hashes},  # keep old: a course that failed to load must not look edited next run
        "reminded": reminded,
    }
    if "seen" not in state:
        return [f"✅ Bắt đầu theo dõi {len(courses)} môn trên LMS."], new_state

    messages = []
    reported_urls = set()
    for module_id in sorted(current["available"] - seen["available"]):
        module = snap["modules"][module_id]
        if module["course"] not in known_courses:
            continue
        course = courses.get(module["course"], module["course"])
        modname = module["modname"]
        if module_id in seen["modules"]:
            prefix = "🔴 QUIZ ĐÃ MỞ" if modname == "quiz" else "🔓 ĐÃ MỞ"
        else:
            prefix = "🔴 QUIZ MỚI" if modname == "quiz" else "🆕"
        messages.append(f"{prefix} [{course}] {modname}: {module['name']}\n{module['url']}")
        reported_urls.add(module["url"].split("#")[0])

    for discussion_id in sorted(current["announcements"] - seen["announcements"]):
        announcement = snap["announcements"][discussion_id]
        if announcement["course"] not in known_courses:
            continue
        course = courses.get(announcement["course"], announcement["course"])
        messages.append(
            f"📢 [{course}] {announcement['subject']}\n{announcement['message']}\n{announcement['url']}"
        )
        reported_urls.add(announcement["url"].split("#")[0])

    if "sections" in state:
        old_sections = state["sections"]
        for section_id, section in sorted(sections.items()):
            if section["course"] in known_courses and old_sections.get(section_id) != section_hashes[section_id]:
                course = courses.get(section["course"], section["course"])
                messages.append(f"📝 [{course}] {section['name']}: {section['text']}\n{section['url']}")

    for notification_id in sorted(current["notifications"] - seen["notifications"]):
        notification = snap["notifications"][notification_id]
        url = notification["url"]
        if not url or url.split("#")[0] not in reported_urls:  # forum notifications link discuss.php?d=X#pY
            messages.append(f"🔔 {notification['subject']}\n{url}")

    for message_id in sorted(current["messages"] - seen["messages"]):
        message = snap["messages"][message_id]
        messages.append(f"✉️ {message['from']}: {message['text']}\n{message['url']}")

    for event_id, event in sorted(events.items()):
        remaining = event["timesort"] - now
        sent = set(reminded.get(event_id, []))
        reached = {label for label, seconds in _THRESHOLDS.items() if 0 < remaining <= seconds}
        if reached - sent:
            reminded[event_id] = sorted(sent | reached)
            course = courses.get(event["course"], event["course"])
            hours, minutes = divmod(remaining // 60, 60)
            due = datetime.fromtimestamp(event["timesort"], _LMS_TZ)
            messages.append(
                f"⏰ Còn {hours}h {minutes}m — [{course}] {event['name']} "
                f"hết hạn lúc {due:%H:%M %d/%m}\n{event['url']}"
            )

    return [
        f"❗ {message}" if _IMPORTANT_PATTERN.search(normalize("NFC", message)) else message
        for message in messages
    ], new_state
