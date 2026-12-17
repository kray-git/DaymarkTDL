from datetime import datetime, timezone
import os
from flask import Blueprint, g, jsonify, request
from google.cloud.firestore_v1 import SERVER_TIMESTAMP
from ..auth import require_user
from ..firebase_admin import admin_status, get_db
from ..services.tasks_service import classify_task, normalize_list_id, parse_datetime, serialize_task, validate_task_payload

api = Blueprint("api", __name__)
MAX_TASKS = 500
MAX_LISTS = 25


def user_ref(db=None):
    return (db or get_db()).collection("users").document(g.uid)


def task_ref(task_id, db=None):
    return user_ref(db).collection("tasks").document(task_id)


def list_ref(list_id, db=None):
    return user_ref(db).collection("lists").document(list_id)


def read_task(doc):
    return serialize_task(doc.id, doc.to_dict() or {})


def timestamp_from(data, field):
    parsed = parse_datetime(data.get(field))
    if not parsed:
        return None
    return parsed


@api.get("/health")
def health():
    return jsonify({"ok": True, "service": "daymark-api", "firebaseAdmin": admin_status()})


@api.get("/public-config")
def public_config():
    """Return only Firebase Web SDK identifiers required by the browser."""
    firebase = {
        "apiKey": os.getenv("FIREBASE_WEB_API_KEY", "").strip(),
        "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN", "").strip(),
        "projectId": os.getenv("FIREBASE_PROJECT_ID", "").strip(),
        "appId": os.getenv("FIREBASE_WEB_APP_ID", "").strip(),
    }
    configured = all(firebase.values())
    response = jsonify({"configured": configured, "firebase": firebase if configured else None})
    response.headers["Cache-Control"] = "no-store"
    return response


@api.get("/bootstrap")
@require_user
def bootstrap():
    ref = user_ref()
    lists = [{"id": doc.id, **(doc.to_dict() or {})} for doc in ref.collection("lists").stream()]
    task_docs = list(ref.collection("tasks").limit(MAX_TASKS).stream())
    tasks = [read_task(doc) for doc in task_docs]
    return jsonify({"lists": lists, "tasks": tasks, "truncated": len(tasks) >= MAX_TASKS})


@api.get("/profile")
@require_user
def profile():
    claims = g.user
    return jsonify({"uid": g.uid, "email": claims.get("email"), "emailVerified": bool(claims.get("email_verified")), "name": claims.get("name")})


@api.post("/lists")
@require_user
def create_list():
    data = request.get_json(silent=True) or {}
    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 48:
        return jsonify({"error": "List name must be between 1 and 48 characters."}), 400
    lists_ref = user_ref().collection("lists")
    if len(list(lists_ref.limit(MAX_LISTS).stream())) >= MAX_LISTS:
        return jsonify({"error": f"A workspace can have up to {MAX_LISTS} lists. Delete one before creating another."}), 409
    ref = lists_ref.document()
    now = datetime.now(timezone.utc)
    payload = {"name": name.strip(), "createdAt": now, "updatedAt": now}
    ref.set(payload)
    return jsonify({"list": {"id": ref.id, "name": payload["name"], "createdAt": now.isoformat(), "updatedAt": now.isoformat()}}), 201


@api.patch("/lists/<list_id>")
@require_user
def update_list(list_id):
    data = request.get_json(silent=True) or {}
    name = data.get("name")
    if set(data) != {"name"} or not isinstance(name, str) or not name.strip() or len(name.strip()) > 48:
        return jsonify({"error": "Provide a list name between 1 and 48 characters."}), 400
    ref = list_ref(list_id)
    if not ref.get().exists:
        return jsonify({"error": "List not found."}), 404
    ref.update({"name": name.strip(), "updatedAt": SERVER_TIMESTAMP})
    return jsonify({"list": {"id": list_id, "name": name.strip()}})


@api.delete("/lists/<list_id>")
@require_user
def delete_list(list_id):
    ref = list_ref(list_id)
    if not ref.get().exists:
        return jsonify({"error": "List not found."}), 404
    db = get_db()
    docs = list(user_ref(db).collection("tasks").where("listId", "==", list_id).stream())
    for offset in range(0, len(docs), 450):
        batch = db.batch()
        for doc in docs[offset:offset + 450]:
            batch.delete(doc.reference)
        batch.commit()
    ref.delete()
    return jsonify({"ok": True, "deletedTasks": len(docs)})


@api.post("/tasks")
@require_user
def create_task():
    data = request.get_json(silent=True) or {}
    error = validate_task_payload(data)
    if error:
        return jsonify({"error": error}), 400
    user = user_ref()
    list_id = normalize_list_id(data.get("listId"))
    if list_id and not user.collection("lists").document(list_id).get().exists:
        return jsonify({"error": "That list does not belong to your workspace."}), 400
    now = datetime.now(timezone.utc)
    start, end = timestamp_from(data, "scheduledStart"), timestamp_from(data, "scheduledEnd")
    task = {"listId": list_id, "title": data["title"].strip(), "scheduledStart": start, "scheduledEnd": end,
            "timezone": data.get("timezone") or "UTC", "startedAt": None, "noteText": "", "completedAt": None,
            "completionMode": None, "createdAt": now, "updatedAt": now}
    ref = user.collection("tasks").document()
    ref.set(task)
    return jsonify({"task": serialize_task(ref.id, task)}), 201


@api.patch("/tasks/<task_id>")
@require_user
def update_task(task_id):
    data = request.get_json(silent=True) or {}
    error = validate_task_payload(data, partial=True)
    if error:
        return jsonify({"error": error}), 400
    ref = task_ref(task_id)
    snapshot = ref.get()
    if not snapshot.exists:
        return jsonify({"error": "Task not found."}), 404
    current = snapshot.to_dict() or {}
    if "listId" in data:
        data = dict(data)
        data["listId"] = normalize_list_id(data.get("listId"))
        if data["listId"] and not list_ref(data["listId"]).get().exists:
            return jsonify({"error": "That list does not belong to your workspace."}), 400
    merged = dict(current)
    merged.update(data)
    if "scheduledStart" in data:
        merged["scheduledStart"] = timestamp_from(data, "scheduledStart")
    if "scheduledEnd" in data:
        merged["scheduledEnd"] = timestamp_from(data, "scheduledEnd")
    has_start, has_end = bool(merged.get("scheduledStart")), bool(merged.get("scheduledEnd"))
    if has_start != has_end:
        return jsonify({"error": "Provide both start and end times, or leave the schedule empty."}), 400
    if has_start and merged["scheduledEnd"] <= merged["scheduledStart"]:
        return jsonify({"error": "End time must be later than start time."}), 400
    update = {key: value for key, value in data.items()}
    if "scheduledStart" in data: update["scheduledStart"] = timestamp_from(data, "scheduledStart")
    if "scheduledEnd" in data: update["scheduledEnd"] = timestamp_from(data, "scheduledEnd")
    update["updatedAt"] = datetime.now(timezone.utc)
    if "title" in update: update["title"] = update["title"].strip()
    ref.update(update)
    merged.update(update)
    return jsonify({"task": serialize_task(task_id, merged)})


@api.delete("/tasks/<task_id>")
@require_user
def delete_task(task_id):
    ref = task_ref(task_id)
    if not ref.get().exists:
        return jsonify({"error": "Task not found."}), 404
    ref.delete()
    return jsonify({"ok": True})


@api.post("/tasks/<task_id>/start")
@require_user
def start_task(task_id):
    ref = task_ref(task_id)
    snapshot = ref.get()
    if not snapshot.exists:
        return jsonify({"error": "Task not found."}), 404
    task = snapshot.to_dict() or {}
    if task.get("completedAt"):
        return jsonify({"error": "Reopen this task before starting it again."}), 409
    now = datetime.now(timezone.utc)
    group = classify_task(task, now)
    if group not in {"due", "anytime"}:
        return jsonify({"error": "A scheduled task can only be started during its time window."}), 409
    started_at = task.get("startedAt") or now
    ref.update({"startedAt": started_at, "updatedAt": now})
    task.update({"startedAt": started_at, "updatedAt": now})
    return jsonify({"task": serialize_task(task_id, task)})


@api.post("/tasks/<task_id>/complete")
@require_user
def complete_task(task_id):
    data = request.get_json(silent=True) or {}
    force = data.get("force", False)
    if not isinstance(force, bool):
        return jsonify({"error": "Force must be true or false."}), 400
    ref = task_ref(task_id)
    snapshot = ref.get()
    if not snapshot.exists:
        return jsonify({"error": "Task not found."}), 404
    task = snapshot.to_dict() or {}
    if task.get("completedAt"):
        return jsonify({"task": serialize_task(task_id, task)})
    has_schedule = bool(task.get("scheduledStart") and task.get("scheduledEnd"))
    if not task.get("startedAt") and has_schedule and not force:
        return jsonify({"error": "Confirm force completion for a task that has not been started."}), 409
    now = datetime.now(timezone.utc)
    mode = "started" if task.get("startedAt") else "forced" if force else "standard"
    task.update({"completedAt": now, "completionMode": mode, "updatedAt": now})
    ref.update({"completedAt": now, "completionMode": mode, "updatedAt": now})
    return jsonify({"task": serialize_task(task_id, task)})


@api.post("/tasks/<task_id>/reopen")
@require_user
def reopen_task(task_id):
    ref = task_ref(task_id)
    snapshot = ref.get()
    if not snapshot.exists:
        return jsonify({"error": "Task not found."}), 404
    task = snapshot.to_dict() or {}
    task.update({"completedAt": None, "completionMode": None, "updatedAt": datetime.now(timezone.utc)})
    ref.update({"completedAt": None, "completionMode": None, "updatedAt": task["updatedAt"]})
    return jsonify({"task": serialize_task(task_id, task)})


@api.patch("/tasks/<task_id>/note")
@require_user
def update_note(task_id):
    data = request.get_json(silent=True) or {}
    note = data.get("noteText")
    if set(data) != {"noteText"} or not isinstance(note, str) or len(note) > 2000:
        return jsonify({"error": "Note must be text of up to 2,000 characters."}), 400
    ref = task_ref(task_id)
    snapshot = ref.get()
    if not snapshot.exists:
        return jsonify({"error": "Task not found."}), 404
    task = snapshot.to_dict() or {}
    if not task.get("startedAt"):
        return jsonify({"error": "Start this task before adding notes."}), 409
    now = datetime.now(timezone.utc)
    ref.update({"noteText": note, "updatedAt": now})
    return jsonify({"ok": True, "updatedAt": now.isoformat()})


@api.get("/analytics")
@require_user
def analytics():
    start = parse_datetime(request.args.get("from", ""))
    end = parse_datetime(request.args.get("to", ""))
    if not start or not end or end <= start:
        return jsonify({"error": "Provide a valid from and to date range."}), 400
    docs = user_ref().collection("tasks").limit(MAX_TASKS).stream()
    tasks = [doc.to_dict() or {} for doc in docs]
    scheduled = [task for task in tasks if start <= (task.get("scheduledEnd") or datetime.min.replace(tzinfo=timezone.utc)) < end]
    completed = [task for task in tasks if task.get("completedAt") and start <= task["completedAt"] < end]
    scheduled_completed = [task for task in completed if task.get("scheduledEnd")]
    on_time = [task for task in scheduled_completed if task["completedAt"] <= task["scheduledEnd"]]
    missed = [task for task in scheduled if not task.get("completedAt") and task.get("scheduledEnd") and task["scheduledEnd"] < datetime.now(timezone.utc)]
    forced = [task for task in completed if task.get("completionMode") == "forced"]
    return jsonify({"completed": len(completed), "scheduled": len(scheduled), "onTime": len(on_time), "onTimeRate": round(len(on_time) / len(scheduled_completed) * 100) if scheduled_completed else 0, "missed": len(missed), "forced": len(forced), "truncated": len(tasks) >= MAX_TASKS})
