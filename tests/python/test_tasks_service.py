from datetime import datetime, timezone, timedelta
from backend.services.tasks_service import classify_task, parse_datetime, validate_task_payload


def test_server_group_logic_and_boundary():
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    assert classify_task({"scheduledStart": now + timedelta(seconds=1), "scheduledEnd": now + timedelta(hours=1)}, now) == "upcoming"
    assert classify_task({"scheduledStart": now - timedelta(minutes=1), "scheduledEnd": now}, now) == "due"
    assert classify_task({"scheduledStart": now - timedelta(hours=1), "scheduledEnd": now - timedelta(seconds=1)}, now) == "missed"
    assert classify_task({"scheduledStart": now, "scheduledEnd": now, "completedAt": now}, now) == "completed"
    assert classify_task({"scheduledStart": None, "scheduledEnd": None}, now) == "anytime"


def test_schedule_is_optional_but_partial_windows_are_rejected():
    plain = {"title": "Buy milk", "listId": "list-1"}
    assert validate_task_payload(plain) is None
    assert validate_task_payload({**plain, "scheduledStart": None, "scheduledEnd": None}) is None
    assert "both start and end" in validate_task_payload({**plain, "scheduledStart": "2026-12-14T09:00:00Z"})
    assert validate_task_payload({**plain, "scheduledStart": "2026-12-14T09:00:00Z", "scheduledEnd": "2026-12-14T10:00:00Z"}) is None


def test_parse_datetime_normalizes_utc():
    parsed = parse_datetime("2026-12-14T13:00:00+01:00")
    assert parsed == datetime(2026, 12, 14, 12, tzinfo=timezone.utc)


def test_payload_validation_rejects_invalid_or_untrusted_fields():
    valid = {"title": "Read", "listId": "list-1", "scheduledStart": "2026-12-14T09:00:00Z", "scheduledEnd": "2026-12-14T10:00:00Z"}
    assert validate_task_payload(valid) is None
    assert "later than start" in validate_task_payload({**valid, "scheduledEnd": "2026-12-14T08:00:00Z"})
    assert "cannot be changed" in validate_task_payload({**valid, "completedAt": "x"})
