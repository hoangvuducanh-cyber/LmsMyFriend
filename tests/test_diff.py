import base64
import json
from pathlib import Path
from unicodedata import normalize
from urllib.parse import quote

import pytest

from lms_watch import lms
from lms_watch.diff import diff


NOW = 1_700_000_000
URL = f"{lms.BASE}/mod/assign/view.php?id=1"


@pytest.fixture
def snap():
    return {
        "courses": {"1": "Giải tích"},
        "modules": {},
        "announcements": {},
        "notifications": {},
        "events": {},
    }


def add_event(snap, due):
    snap["events"]["1"] = {
        "course": "1", "name": "Bài tập", "modname": "assign", "timesort": due, "url": URL,
    }


def test_first_run_only_reports_startup_and_baselines_items(snap):
    snap["modules"]["10"] = {"course": "1", "modname": "quiz", "name": "Tuần 1", "url": URL}
    snap["announcements"]["20"] = {"course": "1", "subject": "Lịch thi", "message": "", "url": URL}
    snap["notifications"]["30"] = {"subject": "Thông báo", "url": URL}
    add_event(snap, NOW + 3600)

    messages, state = diff({}, snap, NOW)
    assert messages == ["✅ Bắt đầu theo dõi 1 môn trên LMS."]
    assert state == {
        "seen": {
            "modules": ["10"], "announcements": ["20"], "notifications": ["30"],
            "messages": [], "available": ["10"],
        },
        "courses": ["1"],
        "sections": {},
        "reminded": {},
    }
    messages, _ = diff(state, snap, NOW + 60)
    assert len(messages) == 1
    assert messages[0].startswith("⏰ Còn 0h 59m")


def test_new_quiz_module(snap):
    _, state = diff({}, snap, NOW)
    snap["modules"]["10"] = {"course": "1", "modname": "quiz", "name": "Tuần 1", "url": URL}
    messages, state = diff(state, snap, NOW)
    assert messages == [f"❗ 🔴 QUIZ MỚI [Giải tích] quiz: Tuần 1\n{URL}"]

    module = snap["modules"].pop("10")
    _, state = diff(state, snap, NOW)
    snap["modules"]["10"] = module
    assert diff(state, snap, NOW)[0] == []


@pytest.mark.parametrize(
    ("subject", "prefix"),
    [
        ("Lịch THI", "❗ "),
        ("Tài liệu cần thiết", ""),
        (normalize("NFD", "Tài liệu cần thiết"), ""),
        ("Lịch kiểm tra", "❗ "),
    ],
)
def test_new_announcement_and_important_keyword_boundaries(snap, subject, prefix):
    snap["courses"]["7"] = "Vật lý"
    _, state = diff({}, snap, NOW)
    del snap["courses"]["7"]
    snap["announcements"]["20"] = {
        "course": "7", "subject": subject, "message": "Xem chi tiết", "url": URL,
    }
    assert diff(state, snap, NOW)[0] == [f"{prefix}📢 [7] {subject}\nXem chi tiết\n{URL}"]


@pytest.mark.parametrize(("modname", "prefix"), [("assign", "🔓 ĐÃ MỞ"), ("quiz", "❗ 🔴 QUIZ ĐÃ MỞ")])
def test_locked_module_is_announced_once_when_it_opens(snap, modname, prefix):
    _, state = diff({}, snap, NOW)
    snap["modules"]["10"] = {
        "course": "1", "modname": modname, "name": "Tuần 1", "url": URL, "available": False,
    }

    messages, state = diff(state, snap, NOW)
    assert messages == []
    assert state["seen"]["modules"] == ["10"]
    assert state["seen"]["available"] == []

    snap["modules"]["10"]["available"] = True
    snap["notifications"]["30"] = {"subject": "Hoạt động mới", "url": URL + "#activity"}
    messages, state = diff(state, snap, NOW)
    assert messages == [f"{prefix} [Giải tích] {modname}: Tuần 1\n{URL}"]
    assert state["seen"]["available"] == ["10"]
    assert diff(state, snap, NOW)[0] == []


def test_new_course_history_is_absorbed_silently(snap):
    _, state = diff({}, snap, NOW)
    snap["courses"]["2"] = "Vật lý"
    snap["modules"]["10"] = {"course": "2", "modname": "assign", "name": "Bài tập", "url": URL}
    snap["announcements"]["20"] = {"course": "2", "subject": "Tài liệu", "message": "Mới", "url": URL}
    snap["sections"] = {"40": {"course": "2", "name": "Tuần 1", "text": "Giới thiệu", "url": URL}}

    messages, state = diff(state, snap, NOW)
    assert messages == []
    assert state["courses"] == ["1", "2"]
    assert diff(state, snap, NOW)[0] == []

    snap["modules"]["11"] = snap["modules"]["10"].copy()
    assert diff(state, snap, NOW)[0] == [f"🆕 [Vật lý] assign: Bài tập\n{URL}"]


def test_upgrading_legacy_state_baselines_new_keys(snap):
    state = {"seen": {"modules": ["10"], "announcements": [], "notifications": []}, "reminded": {}}
    snap["modules"]["10"] = {"course": "1", "modname": "quiz", "name": "Tuần 1", "url": URL}
    snap["sections"] = {"40": {"course": "1", "name": "Tuần 1", "text": "Giới thiệu", "url": URL}}
    snap["messages"] = {"50": {"from": "An", "text": "Chào bạn", "url": URL}}

    messages, state = diff(state, snap, NOW)
    assert messages == []
    assert state["courses"] == ["1"]
    assert state["seen"]["available"] == ["10"]
    assert state["seen"]["messages"] == ["50"]
    assert len(state["sections"]["40"]) == 12
    assert diff(state, snap, NOW)[0] == []


def test_section_text_change_is_announced_once(snap):
    snap["sections"] = {"40": {"course": "1", "name": "Tuần 1", "text": "Giới thiệu", "url": URL}}
    _, state = diff({}, snap, NOW)
    snap["sections"]["40"]["text"] = "Lịch thi"

    messages, state = diff(state, snap, NOW)
    assert messages == [f"❗ 📝 [Giải tích] Tuần 1: Lịch thi\n{URL}"]
    assert diff(state, snap, NOW)[0] == []
    saved = snap["sections"].pop("40")  # course failed to load this run
    _, state = diff(state, snap, NOW)
    snap["sections"]["40"] = saved
    assert diff(state, snap, NOW)[0] == []


def test_new_private_message_is_announced_once(snap):
    _, state = diff({}, snap, NOW)
    snap["messages"] = {"50": {"from": "An", "text": "Chào bạn", "url": URL}}
    messages, state = diff(state, snap, NOW)
    assert messages == [f"✉️ An: Chào bạn\n{URL}"]
    assert diff(state, snap, NOW)[0] == []


def test_notifications_dedupe_by_url_of_items_reported_in_the_same_run(snap):
    _, state = diff({}, snap, NOW)
    announcement_url = f"{lms.BASE}/mod/forum/discuss.php?d=20"
    snap["modules"]["10"] = {"course": "1", "modname": "assign", "name": "Bài tập", "url": URL}
    snap["announcements"]["20"] = {
        "course": "1", "subject": "Tài liệu", "message": "Xem chi tiết", "url": announcement_url,
    }
    snap["notifications"] = {
        "30": {"subject": "Bài đăng mới", "url": announcement_url},
        "31": {"subject": "Hoạt động mới", "url": URL},
        "32": {"subject": "Tài liệu", "url": "https://example.invalid/other"},
    }
    messages, state = diff(state, snap, NOW)
    assert messages == [
        f"🆕 [Giải tích] assign: Bài tập\n{URL}",
        f"📢 [Giải tích] Tài liệu\nXem chi tiết\n{announcement_url}",
        "🔔 Tài liệu\nhttps://example.invalid/other",
    ]
    assert state["seen"]["notifications"] == ["30", "31", "32"]
    snap["notifications"]["33"] = {"subject": "Bài tập", "url": URL}
    assert diff(state, snap, NOW)[0] == [f"🔔 Bài tập\n{URL}"]


def test_24h_and_2h_reminders_each_send_once(snap):
    add_event(snap, NOW + 24 * 3600)
    _, state = diff({}, snap, NOW - 60)
    assert diff(state, snap, NOW - 60)[0] == []

    messages, state = diff(state, snap, NOW)
    assert messages == [f"⏰ Còn 24h 0m — [Giải tích] Bài tập hết hạn lúc 05:13 16/11\n{URL}"]
    assert state["reminded"] == {"1": ["24h"]}
    assert diff(state, snap, NOW + 60)[0] == []
    assert diff(state, snap, NOW + 22 * 3600 - 1)[0] == []

    messages, state = diff(state, snap, NOW + 22 * 3600)
    assert messages == [f"⏰ Còn 2h 0m — [Giải tích] Bài tập hết hạn lúc 05:13 16/11\n{URL}"]
    assert state["reminded"] == {"1": ["24h", "2h"]}
    assert diff(state, snap, NOW + 23 * 3600)[0] == []


def test_both_reminder_thresholds_at_once_send_one_message(snap):
    _, state = diff({}, snap, NOW)
    add_event(snap, NOW + 3600 + 30 * 60)
    messages, state = diff(state, snap, NOW)
    assert messages == [f"⏰ Còn 1h 30m — [Giải tích] Bài tập hết hạn lúc 06:43 15/11\n{URL}"]
    assert state["reminded"] == {"1": ["24h", "2h"]}
    assert diff(state, snap, NOW + 15 * 60)[0] == []


def test_reminded_pruning_and_json_serializable_sorted_state(snap):
    add_event(snap, NOW)
    state = {
        "seen": {"modules": ["z", "a", "a"], "announcements": [], "notifications": []},
        "reminded": {"old": ["24h"], "1": ["2h", "24h"]},
    }
    before = json.loads(json.dumps(state))
    messages, new_state = diff(state, snap, NOW)
    assert messages == []
    assert state == before
    assert json.loads(json.dumps(new_state)) == {
        "seen": {"modules": ["a", "z"], "announcements": [], "notifications": [], "messages": [], "available": []},
        "courses": ["1"],
        "sections": {},
        "reminded": {"1": ["24h", "2h"]},
    }


@pytest.mark.parametrize("absolute", [False, True])
def test_parse_cas_form_resolves_action_and_collects_generic_hidden_fields(absolute):
    page_url = "https://sso.hcmut.edu.vn/cas/login?service=old"
    html = (Path(__file__).parent / "fixtures" / "cas_login.html").read_text(encoding="utf-8")
    if absolute:
        html = html.replace('action="login?', 'action="https://sso.hcmut.edu.vn/custom/login?')
    action, fields = lms._parse_cas_form(html, page_url)
    directory = "custom" if absolute else "cas"
    assert action == f"https://sso.hcmut.edu.vn/{directory}/login?service=moodle&lang=en"
    assert fields == {"execution": "e1s1", "_eventId": "submit", "new_field": "one&two", "empty": ""}


def test_missing_cas_form_raises_login_error():
    with pytest.raises(lms.LoginError, match="CAS login form changed"):
        lms._parse_cas_form("<form><input name='password'></form>", "https://sso.hcmut.edu.vn/cas/login")


@pytest.mark.parametrize("private", [b"", b":::fake-private"])
def test_decode_moodle_mobile_token(private):
    payload = base64.b64encode(b"fake-signature:::fake-token" + private).decode("ascii")
    assert lms._decode_token("moodlemobile://token=" + quote(payload, safe="")) == "fake-token"


def test_invalid_mobile_token_raises_login_error():
    with pytest.raises(lms.LoginError, match="invalid mobile token"):
        lms._decode_token("moodlemobile://token=not%20base64")


def test_flatten_moodle_params():
    assert lms._flatten_params({
        "courseids": [1, 2], "options": [{"name": "x", "values": ["a", "b"]}], "visible": False,
    }) == {
        "courseids[0]": 1, "courseids[1]": 2, "options[0][name]": "x",
        "options[0][values][0]": "a", "options[0][values][1]": "b", "visible": 0,
    }


def test_fetch_snapshot_maps_moodle_payloads_and_skips_failed_course(monkeypatch):
    discussion_url = f"{lms.BASE}/mod/forum/discuss.php?d=41"
    message_url = f"{lms.BASE}/message/index.php?convid=70"
    responses = {
        "core_webservice_get_site_info": ({}, {"userid": 9}),
        "core_course_get_enrolled_courses_by_timeline_classification": (
            {"classification": "inprogress"},
            {"courses": [{"id": 2, "fullname": "Vật lý"}, {"id": 1, "fullname": "Giải tích"}]},
        ),
        "core_course_get_contents": (
            {"courseid": 1},
            [{
                "id": 11, "section": 2, "name": "<b>Tuần 2</b>", "summary": f"<p>{'x' * 501}</p>",
                "modules": [
                    {"id": 31, "name": "Bài tập", "modname": "assign", "url": URL},
                    {"id": 32, "name": "Nhóm khác", "modname": "assign", "uservisible": False},
                ],
            }, {"modules": [], "summary": "<p> </p>"}],
        ),
        "mod_forum_get_forums_by_courses": (
            {"courseids": [1]}, [{"id": 19, "type": "general"}, {"id": 20, "type": "news"}],
        ),
        "mod_forum_get_forum_discussions": (
            {"forumid": 20},
            {"discussions": [{
                "id": 501, "discussion": 41, "subject": "<b>Thông báo</b>",
                "message": "<p>Một &amp; hai</p><p>Ba<script>hidden()</script></p>", "created": NOW,
            }]},
        ),
        "message_popup_get_popup_notifications": (
            {"useridto": 9, "limit": 50},
            {"notifications": [{
                "id": 51, "subject": "Thông báo", "fullmessagehtml": f"<b>{'x' * 501}</b>",
                "timecreated": NOW, "contexturl": discussion_url,
            }]},
        ),
        "core_calendar_get_action_events_by_timesort": (
            {"timesortfrom": NOW, "limitnum": 50},
            {"events": [{"id": 61, "course": {"id": 1}, "name": "Bài tập", "timesort": NOW + 3600, "url": URL}]},
        ),
        "core_message_get_conversations": (
            {"userid": 9, "limitnum": 50},
            {"conversations": [
                {"id": 70, "name": "Nhóm", "members": [{"id": 8, "fullname": "An"}], "messages": [
                    {"id": 71, "text": f"<b>{'y' * 501}</b>", "timecreated": str(NOW), "useridfrom": 8},
                ]},
                {"id": 72, "name": "Bình", "members": [], "messages": [
                    {"id": 73, "text": "Chào bạn", "timecreated": NOW, "useridfrom": 7},
                ]},
                {"id": 74, "name": "", "members": [], "messages": [
                    {"id": 75, "text": "Đã gửi", "timecreated": NOW, "useridfrom": 9},
                ]},
            ]},
        ),
    }

    def fake_call(token, wsfunction, **params):
        assert token == "fake-token"
        if wsfunction == "core_course_get_contents" and params == {"courseid": 2}:
            raise RuntimeError("course unavailable")
        expected_params, result = responses.pop(wsfunction)
        assert params == expected_params
        return result

    monkeypatch.setattr(lms, "call", fake_call)
    monkeypatch.setattr(lms.time, "time", lambda: NOW)
    assert lms.fetch_snapshot("fake-token") == {
        "courses": {"1": "Giải tích", "2": "Vật lý"},
        "modules": {
            "31": {"course": "1", "name": "Bài tập", "modname": "assign", "url": URL, "available": True},
            "32": {"course": "1", "name": "Nhóm khác", "modname": "assign", "url": "", "available": False},
        },
        "announcements": {"41": {
            "course": "1", "subject": "Thông báo", "message": "Một & hai Ba", "time": NOW, "url": discussion_url,
        }},
        "sections": {"11": {
            "course": "1", "name": "Tuần 2", "text": "x" * 500,
            "url": f"{lms.BASE}/course/view.php?id=1#section-2",
        }},
        "notifications": {"51": {"subject": "Thông báo", "text": "x" * 500, "time": NOW, "url": discussion_url}},
        "messages": {
            "71": {"from": "An", "text": "y" * 500, "time": NOW, "url": message_url},
            "73": {"from": "Bình", "text": "Chào bạn", "time": NOW, "url": f"{lms.BASE}/message/index.php?convid=72"},
        },
        "events": {"61": {
            "course": "1", "name": "Bài tập", "modname": "assign", "timesort": NOW + 3600, "url": URL,
        }},
    }
    assert responses == {}


@pytest.mark.parametrize("message_error", [RuntimeError, lms.requests.RequestException])
def test_fetch_snapshot_filters_shortname_segments_and_tolerates_message_failure(monkeypatch, message_error):
    responses = {
        "core_webservice_get_site_info": {"userid": 9},
        "core_course_get_enrolled_courses_by_timeline_classification": {"courses": [
            {"id": 1, "shortname": "79738_CO2003_X_CQ", "fullname": "Data Structures And Algorithms"},
            {"id": 2, "shortname": "SA", "fullname": "Student Activities"},
            {"id": 3, "shortname": "79738_LCN_MT_002890_CQ", "fullname": "LCN"},
            {"id": 4, "shortname": "VIDEO_SA_VI", "fullname": "Video archive"},
            {"id": 5, "shortname": "79738_SAB_X_CQ", "fullname": "Other course"},
        ]},
        "mod_forum_get_forums_by_courses": [],
        "message_popup_get_popup_notifications": {"notifications": []},
        "core_calendar_get_action_events_by_timesort": {"events": []},
    }
    crawled = []

    def fake_call(token, wsfunction, **params):
        if wsfunction == "core_course_get_contents":
            crawled.append(params["courseid"])
            return []
        if wsfunction == "core_message_get_conversations":
            raise message_error("messages unavailable")
        return responses[wsfunction]

    monkeypatch.setattr(lms, "call", fake_call)
    snapshot = lms.fetch_snapshot("fake-token", ("sa", "LCN"))
    assert snapshot["courses"] == {"2": "Student Activities", "3": "LCN", "4": "Video archive"}
    assert crawled == [2, 3]
    assert snapshot["messages"] == {}


@pytest.mark.parametrize(
    ("payload", "invalid"),
    [
        ({"exception": "moodle_exception", "errorcode": "invalidtoken", "message": "Invalid token"}, True),
        ({"exception": "moodle_exception", "errorcode": "generalexceptionmessage", "message": "OOM command not allowed"}, False),
    ],
)
def test_call_flags_only_invalid_token_errors(monkeypatch, payload, invalid):
    class Response:
        def json(self):
            return payload

        def raise_for_status(self):
            pass

    monkeypatch.setattr(lms.requests, "post", lambda *a, **k: Response())
    with pytest.raises(RuntimeError) as error:
        lms.call("tok", "core_webservice_get_site_info")
    assert isinstance(error.value, lms.InvalidToken) is invalid
