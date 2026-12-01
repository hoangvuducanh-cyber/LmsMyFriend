import base64
import secrets
import time
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

import requests


BASE = "https://lms.hcmut.edu.vn"
_CAS_HOST = "sso.hcmut.edu.vn"
_TIMEOUT = 60  # HCMUT LMS often takes 30-40s around class start
_TOKEN_PREFIX = "moodlemobile://token="


class LoginError(Exception):
    pass


class InvalidToken(RuntimeError):
    """Moodle rejected the token itself (expired/revoked), as opposed to the LMS being down."""


class _CASFormParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "form":
            self.current = (attributes.get("action") or "", set(), {})
            self.forms.append(self.current)
        elif tag == "input" and self.current and "disabled" not in attributes:
            name = attributes.get("name")
            if name:
                _, fields, hidden = self.current
                input_type = (attributes.get("type") or "").lower()
                if input_type == "hidden":
                    hidden[name] = attributes.get("value") or ""
                else:
                    fields.add(name)

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None


def _parse_cas_form(html: str, page_url: str) -> tuple[str, dict[str, str]]:
    parser = _CASFormParser()
    parser.feed(html)
    parser.close()
    for action, fields, hidden in parser.forms:
        if {"username", "password"} <= fields:
            return urljoin(page_url, action.strip()), hidden
    raise LoginError("CAS login form changed: username/password form not found.")


def _decode_token(url: str) -> str:
    if not url.startswith(_TOKEN_PREFIX):
        raise LoginError("Moodle did not return a mobile token URL.")
    payload = unquote(url[len(_TOKEN_PREFIX):])
    try:
        fields = base64.b64decode(payload, validate=True).decode("utf-8").split(":::")
    except ValueError:
        raise LoginError("Moodle returned an invalid mobile token encoding.") from None
    if len(fields) not in (2, 3) or not fields[0] or not fields[1]:
        raise LoginError("Moodle returned an invalid mobile token payload.")
    return fields[1]


def get_token(username: str, password: str) -> str:
    try:
        with requests.Session() as session:
            login = session.get(f"{BASE}/login/index.php?authCAS=CAS", timeout=_TIMEOUT)
            login.raise_for_status()
            action, hidden = _parse_cas_form(login.text, login.url)
            target = urlsplit(action)
            if target.scheme != "https" or target.hostname != _CAS_HOST:
                raise LoginError("CAS login form changed: unexpected credential form destination.")

            auth = session.post(
                action, data={**hidden, "username": username, "password": password}, timeout=_TIMEOUT
            )
            if auth.status_code in (401, 403) or urlsplit(auth.url).hostname == _CAS_HOST:
                raise LoginError("CAS sign-in was rejected. Check the LMS username and password.")
            auth.raise_for_status()

            url = f"{BASE}/admin/tool/mobile/launch.php"
            params = {
                "service": "moodle_mobile_app",
                "passport": secrets.token_hex(16),
                "urlscheme": "moodlemobile",
            }
            for _ in range(10):
                response = session.get(url, params=params, allow_redirects=False, timeout=_TIMEOUT)
                response.raise_for_status()
                location = response.headers.get("Location")
                if not response.is_redirect or not location:
                    break
                if location.startswith(_TOKEN_PREFIX):
                    return _decode_token(location)
                url = urljoin(response.url, location)
                if urlsplit(url).scheme != "https":
                    break
                params = None
    except requests.RequestException as error:
        raise LoginError(f"CAS or Moodle mobile login request failed ({type(error).__name__}).") from None
    raise LoginError("Moodle mobile login completed without returning a token.")


def _flatten_params(params: dict) -> dict:
    flat = {}

    def add(key, value):
        if isinstance(value, dict):
            children = value.items()
        elif isinstance(value, (list, tuple)):
            children = enumerate(value)
        else:
            flat[key] = int(value) if isinstance(value, bool) else value
            return
        for child, item in children:
            add(f"{key}[{child}]", item)

    for key, value in params.items():
        add(key, value)
    return flat


def call(token: str, wsfunction: str, **params) -> dict | list:
    response = requests.post(
        f"{BASE}/webservice/rest/server.php",
        data={
            **_flatten_params(params),
            "wstoken": token,
            "wsfunction": wsfunction,
            "moodlewsrestformat": "json",
        },
        timeout=_TIMEOUT,
    )
    try:
        result = response.json()
    except ValueError:
        response.raise_for_status()
        raise RuntimeError(f"{wsfunction}: Moodle did not return valid JSON.") from None
    if isinstance(result, dict) and "exception" in result:
        if result.get("errorcode") == "invalidtoken":
            raise InvalidToken(f"{wsfunction}: {result.get('message') or 'invalid token'}")
        raise RuntimeError(f"{wsfunction}: {result.get('message') or result['exception']}")
    response.raise_for_status()
    if not isinstance(result, (dict, list)):
        raise RuntimeError(f"{wsfunction}: Moodle returned an unexpected response.")
    return result


class _PlainTextParser(HTMLParser):
    _BREAKS = {"br", "div", "p", "li", "ul", "ol", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden = tag
        elif tag in self._BREAKS:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = None
        elif tag in self._BREAKS:
            self.parts.append(" ")

    def handle_data(self, data):
        if self.hidden is None:
            self.parts.append(data)


def _plain_text(html: str) -> str:
    parser = _PlainTextParser()
    parser.feed(html or "")
    parser.close()
    return " ".join("".join(parser.parts).split())


def _course_items(token: str, course_id: int) -> tuple[dict, dict, dict]:
    contents = call(token, "core_course_get_contents", courseid=course_id)
    modules = {
        str(module["id"]): {
            "course": str(course_id),
            "name": _plain_text(module["name"]),
            "modname": module["modname"],
            "url": module.get("url") or "",
            "available": bool(module.get("uservisible", True)),
        }
        for section in contents
        for module in section["modules"]
    }
    sections = {}
    for section in contents:
        text = _plain_text(section.get("summary", ""))
        if text:
            sections[str(section["id"])] = {
                "course": str(course_id),
                "name": _plain_text(section.get("name", "")),
                "text": text[:500],
                "url": f"{BASE}/course/view.php?id={course_id}#section-{section.get('section', 0)}",
            }
    announcements = {}
    forums = call(token, "mod_forum_get_forums_by_courses", courseids=[course_id])
    for forum in forums:
        name = forum.get("name", "").lower()
        if forum["type"] != "news" and "thông báo" not in name and "announcement" not in name:
            continue
        result = call(token, "mod_forum_get_forum_discussions", forumid=forum["id"])
        for discussion in result["discussions"]:
            # Moodle's `id` is the first post ID, while `discussion` identifies the thread.
            discussion_id = str(discussion["discussion"])
            announcements[discussion_id] = {
                "course": str(course_id),
                "subject": _plain_text(discussion["subject"]),
                "message": _plain_text(discussion["message"])[:500],
                "time": int(discussion["created"]),
                "url": f"{BASE}/mod/forum/discuss.php?d={discussion_id}",
            }
    return modules, announcements, sections


def _private_messages(token: str, userid: int) -> dict:
    try:
        result = call(token, "core_message_get_conversations", userid=userid, limitnum=50)
    except (RuntimeError, requests.RequestException):
        return {}
    messages = {}
    for conv in result["conversations"]:
        members = {member["id"]: member["fullname"] for member in conv["members"]}
        # shortcut: Moodle returns only the latest message per conversation here.
        for msg in conv["messages"]:
            if msg["useridfrom"] != userid:
                messages[str(msg["id"])] = {
                    "from": members.get(msg["useridfrom"], conv.get("name") or ""),
                    "text": _plain_text(msg["text"])[:500],
                    "time": int(msg["timecreated"]),
                    "url": f"{BASE}/message/index.php?convid={conv['id']}",
                }
    return messages


def fetch_snapshot(token: str, codes: tuple = ()) -> dict:
    """codes: course codes like "CO2003" to watch; empty = every in-progress course."""
    userid = call(token, "core_webservice_get_site_info")["userid"]
    enrollment = call(token, "core_course_get_enrolled_courses_by_timeline_classification", classification="inprogress")
    courses = {}
    modules = {}
    announcements = {}
    sections = {}
    video_names = {}
    for course in enrollment["courses"]:
        course_id = course["id"]
        name = _plain_text(course["fullname"])
        segs = set(course.get("shortname", "").upper().split("_"))
        if codes and not any(c.upper() in segs for c in codes):
            continue
        if course.get("shortname", "").startswith("VIDEO_"):  # HCMUT video archives: keep name for deadlines, skip crawl
            video_names[str(course_id)] = name
            continue
        courses[str(course_id)] = name
        try:
            course_modules, course_announcements, course_sections = _course_items(token, course_id)
        except (RuntimeError, requests.RequestException):
            continue
        modules.update(course_modules)
        announcements.update(course_announcements)
        sections.update(course_sections)

    popup = call(token, "message_popup_get_popup_notifications", useridto=userid, limit=50)
    notifications = {
        str(item["id"]): {
            "subject": _plain_text(item["subject"]),
            "text": _plain_text(item.get("fullmessagehtml") or item.get("fullmessage") or item.get("smallmessage"))[:500],
            "time": int(item["timecreated"]),
            "url": item.get("contexturl") or "",
        }
        for item in popup["notifications"]
    }
    calendar = call(token, "core_calendar_get_action_events_by_timesort", timesortfrom=int(time.time()), limitnum=50)
    events = {}
    for item in calendar["events"]:
        course_id = (item.get("course") or {}).get("id", item.get("courseid", ""))
        url = item.get("url") or (item.get("action") or {}).get("url") or item.get("viewurl") or ""
        # Action-event exports may identify the module only in the activity URL.
        path = urlsplit(url).path.strip("/").split("/")
        modname = item.get("modulename") or (path[1] if len(path) > 2 and path[0] == "mod" else "")
        if codes and str(course_id) not in courses and str(course_id) not in video_names:
            continue  # deadline of a course the user doesn't take
        events[str(item["id"])] = {
            "course": str(course_id),
            "name": _plain_text(item["name"]),
            "modname": modname,
            "timesort": int(item["timesort"]),
            "url": url,
        }
    return {
        "courses": {**video_names, **courses},
        "modules": modules,
        "announcements": announcements,
        "sections": sections,
        "notifications": notifications,
        "messages": _private_messages(token, userid),
        "events": events,
    }
