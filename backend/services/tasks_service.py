from datetime import datetime, timezone


def parse_datetime(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def classify_task(task, now=None):
    now = now or datetime.now(timezone.utc)
    if task.get("completedAt"):
        return "completed"
    start = task.get("scheduledStart")
    end = task.get("scheduledEnd")
    if not start and not end:
        return "anytime"
    if not start or not end:
        return "upcoming"
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    if now < start:
        return "upcoming"
    if now <= end:
        return "due"
    return "missed"


def normalize_list_id(value):
    """A task may sit outside every list; empty values mean "no list"."""
    if not isinstance(value, str):
        return None
    return value.strip() or None


def validate_task_payload(data, partial=False):
    if not isinstance(data, dict):
        return "Send a JSON object."
    allowed = {"title", "listId", "scheduledStart", "scheduledEnd", "timezone"}
    unexpected = set(data) - allowed
    if unexpected:
        return "Task contains fields that cannot be changed here."
    if not partial and "title" not in data:
        return "A task needs a title."
    schedule_fields = {"scheduledStart", "scheduledEnd"}
    if not partial and len(schedule_fields.intersection(data)) == 1:
        return "Provide both start and end times, or leave the schedule empty."
    if "title" in data and (not isinstance(data["title"], str) or not data["title"].strip() or len(data["title"].strip()) > 140):
        return "Task title must be between 1 and 140 characters."
    if "listId" in data:
        raw_list = data["listId"]
        if raw_list not in (None, "") and (not isinstance(raw_list, str) or not raw_list.strip() or len(raw_list.strip()) > 64):
            return "Choose a valid list."
    start = parse_datetime(data.get("scheduledStart")) if "scheduledStart" in data and data.get("scheduledStart") is not None else None
    end = parse_datetime(data.get("scheduledEnd")) if "scheduledEnd" in data and data.get("scheduledEnd") is not None else None
    if "scheduledStart" in data and data.get("scheduledStart") is not None and not start:
        return "Start time must be a valid date and time."
    if "scheduledEnd" in data and data.get("scheduledEnd") is not None and not end:
        return "End time must be a valid date and time."
    if not partial and (start is None) != (end is None):
        return "Provide both start and end times, or leave the schedule empty."
    if start and end and end <= start:
        return "End time must be later than start time."
    if "timezone" in data and (not isinstance(data["timezone"], str) or len(data["timezone"]) > 80):
        return "Timezone must be a valid short label."
    return None


def serialize_value(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if value.tzinfo else value.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
    if hasattr(value, "isoformat") and not isinstance(value, str):
        try:
            return value.isoformat()
        except (TypeError, ValueError):
            return value
    return value


def serialize_task(task_id, data):
    clean = {key: serialize_value(value) for key, value in data.items()}
    clean["id"] = task_id
    clean.setdefault("listId", None)
    clean.setdefault("scheduledStart", None)
    clean.setdefault("scheduledEnd", None)
    clean.setdefault("noteText", "")
    clean.setdefault("startedAt", None)
    clean.setdefault("completedAt", None)
    clean.setdefault("completionMode", None)
    return clean
