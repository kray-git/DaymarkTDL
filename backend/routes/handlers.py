from datetime import datetime, timezone
import hashlib
import os
from firebase_admin import auth as firebase_auth
from flask import Blueprint, g, jsonify, request
from google.cloud.firestore_v1 import SERVER_TIMESTAMP
from ..auth import require_user
from ..firebase_admin import admin_status, get_db
from ..services.tasks_service import classify_task, normalize_list_id, parse_datetime, serialize_task, validate_task_payload

api = Blueprint("api", __name__)
MAX_TASKS = 500
MAX_LISTS = 50
MAX_LIST_MEMBERS = 15


def user_ref(db=None):
    return (db or get_db()).collection("users").document(g.uid)


def task_ref(task_id, db=None):
    return user_ref(db).collection("tasks").document(task_id)


def list_ref(list_id, db=None):
    return user_ref(db).collection("lists").document(list_id)


def user_doc(uid, db=None):
    return (db or get_db()).collection("users").document(uid)


def invitation_ref(uid, invite_id, db=None):
    return user_doc(uid, db).collection("invitations").document(invite_id)


def invite_id_for(owner_uid, list_id, recipient_uid):
    value = f"{owner_uid}:{list_id}:{recipient_uid}"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def list_access(owner_uid, list_id, db=None):
    """Return (list ref, snapshot, role), or None when the caller has no access."""
    db = db or get_db()
    ref = user_doc(owner_uid, db).collection("lists").document(list_id)
    snapshot = ref.get()
    if not snapshot.exists:
        return None
    if owner_uid == g.uid:
        return ref, snapshot, "owner"
    member = ref.collection("members").document(g.uid).get()
    if not member.exists:
        return None
    role = (member.to_dict() or {}).get("role")
    if role != "editor":
        return None
    return ref, snapshot, role


def task_context(task_id):
    """Resolve a task and enforce owner/member access for every task operation."""
    raw_owner_uid = request.args.get("ownerUid")
    owner_uid = (raw_owner_uid or g.uid).strip()
    if not owner_uid or len(owner_uid) > 128 or "/" in owner_uid:
        return None
    ref = user_doc(owner_uid).collection("tasks").document(task_id)
    snapshot = ref.get()
    if not snapshot.exists:
        return None
    task = snapshot.to_dict() or {}
    if owner_uid != g.uid:
        list_id = normalize_list_id(task.get("listId"))
        if not list_id or not list_access(owner_uid, list_id):
            return None
        role = "editor"
    else:
        role = "owner"
    return ref, snapshot, task, owner_uid, role


def decorated_task(task_id, data, owner_uid):
    task = serialize_task(task_id, data)
    task["ownerUid"] = owner_uid
    return task


def list_ui_data(doc_id, data, owner_uid, *, shared=False, share_id=None):
    return {"id": doc_id, **(data or {}), "ownerUid": owner_uid,
            "isShared": shared, "shareId": share_id}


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
    db = get_db()
    ref = user_ref(db)
    lists = [list_ui_data(doc.id, doc.to_dict() or {}, g.uid) for doc in ref.collection("lists").stream()]
    task_docs = list(ref.collection("tasks").limit(MAX_TASKS).stream())
    tasks = [decorated_task(doc.id, doc.to_dict() or {}, g.uid) for doc in task_docs]
    seen = {(g.uid, doc.id) for doc in task_docs}

    # A recipient-side index makes shared workspaces discoverable without scanning every user.
    for share_doc in ref.collection("sharedLists").stream():
        share = share_doc.to_dict() or {}
        owner_uid, list_id = share.get("ownerUid"), share.get("listId")
        if not owner_uid or not list_id:
            continue
        access = list_access(owner_uid, list_id, db)
        if not access:
            continue
        list_ref_for_share, list_snapshot, _role = access
        list_data = list_snapshot.to_dict() or {}
        lists.append(list_ui_data(list_id, list_data, owner_uid, shared=True, share_id=share_doc.id))
        shared_docs = list(user_doc(owner_uid, db).collection("tasks").where("listId", "==", list_id).limit(MAX_TASKS).stream())
        for doc in shared_docs:
            key = (owner_uid, doc.id)
            if key in seen:
                continue
            seen.add(key)
            tasks.append(decorated_task(doc.id, doc.to_dict() or {}, owner_uid))

    invitation_docs = ref.collection("invitations").where("status", "==", "pending").stream()
    invitations = [{"id": doc.id, **(doc.to_dict() or {})} for doc in invitation_docs]
    return jsonify({"lists": lists, "tasks": tasks[:MAX_TASKS], "invitations": invitations,
                    "truncated": len(tasks) >= MAX_TASKS})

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
    snapshot = ref.get()
    if not snapshot.exists:
        return jsonify({"error": "List not found."}), 404
    clean_name = name.strip()
    ref.update({"name": clean_name, "updatedAt": SERVER_TIMESTAMP})

    db = get_db()
    members = list(ref.collection("members").stream())
    invitations = list(ref.collection("invitations").where("status", "==", "pending").stream())
    updates = []
    for member in members:
        share_id = invite_id_for(g.uid, list_id, member.id)
        shared_ref = user_doc(member.id, db).collection("sharedLists").document(share_id)
        if shared_ref.get().exists:
            updates.append((shared_ref, {"listName": clean_name}))
    for invitation in invitations:
        invite = invitation.to_dict() or {}
        recipient_uid = invite.get("recipientUid")
        if recipient_uid:
            recipient_ref = invitation_ref(recipient_uid, invitation.id, db)
            if recipient_ref.get().exists:
                updates.append((recipient_ref, {"listName": clean_name}))
    for offset in range(0, len(updates), 450):
        batch = db.batch()
        for ref_to_update, values in updates[offset:offset + 450]:
            batch.update(ref_to_update, values)
        if updates[offset:offset + 450]:
            batch.commit()
    return jsonify({"list": {"id": list_id, "name": clean_name}})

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

    related = []
    for member in ref.collection("members").stream():
        share_id = invite_id_for(g.uid, list_id, member.id)
        related.extend([
            member.reference,
            user_doc(member.id, db).collection("sharedLists").document(share_id),
            invitation_ref(member.id, share_id, db),
        ])
    for invitation in ref.collection("invitations").stream():
        invite = invitation.to_dict() or {}
        recipient_uid = invite.get("recipientUid")
        related.append(invitation.reference)
        if recipient_uid:
            related.append(invitation_ref(recipient_uid, invitation.id, db))
    unique_related = {related_ref.path: related_ref for related_ref in related}
    related = list(unique_related.values())
    for offset in range(0, len(related), 450):
        batch = db.batch()
        for related_ref in related[offset:offset + 450]:
            batch.delete(related_ref)
        batch.commit()
    ref.delete()
    return jsonify({"ok": True, "deletedTasks": len(docs)})

@api.post("/lists/<list_id>/invitations")
@require_user
def invite_to_list(list_id):
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "Send a JSON object with an email address."}), 400
    email = data.get("email")
    if not isinstance(email, str) or not email.strip() or len(email.strip()) > 254:
        return jsonify({"error": "Enter a valid email address."}), 400
    email = email.strip().lower()
    owner_list_ref = list_ref(list_id)
    list_snapshot = owner_list_ref.get()
    if not list_snapshot.exists:
        return jsonify({"error": "List not found."}), 404
    try:
        recipient = firebase_auth.get_user_by_email(email)
    except firebase_auth.UserNotFoundError:
        return jsonify({"error": "No Daymark account was found for that email."}), 404
    if recipient.uid == g.uid:
        return jsonify({"error": "You already own this list."}), 400
    if not recipient.email_verified:
        return jsonify({"error": "That account must verify its email before you can invite it."}), 400

    db = get_db()
    member_ref = owner_list_ref.collection("members").document(recipient.uid)
    if member_ref.get().exists:
        return jsonify({"error": "That person is already a member."}), 409
    invite_id = invite_id_for(g.uid, list_id, recipient.uid)
    owner_invite_ref = owner_list_ref.collection("invitations").document(invite_id)
    recipient_invite_ref = invitation_ref(recipient.uid, invite_id, db)
    prior = owner_invite_ref.get()
    if prior.exists and (prior.to_dict() or {}).get("status") == "pending":
        return jsonify({"error": "An invitation is already pending."}), 409
    members = list(owner_list_ref.collection("members").stream())
    pending = list(owner_list_ref.collection("invitations").where("status", "==", "pending").stream())
    if len(members) + len(pending) >= MAX_LIST_MEMBERS:
        return jsonify({"error": f"A list can have up to {MAX_LIST_MEMBERS} members or pending invitations."}), 409

    list_data = list_snapshot.to_dict() or {}
    invite_data = {"ownerUid": g.uid, "listId": list_id, "listName": list_data.get("name", "Shared list"),
                   "recipientUid": recipient.uid, "recipientEmail": recipient.email or email,
                   "ownerEmail": g.user.get("email", ""), "status": "pending", "createdAt": SERVER_TIMESTAMP}
    batch = db.batch()
    batch.set(owner_invite_ref, invite_data)
    batch.set(recipient_invite_ref, invite_data)
    batch.commit()
    return jsonify({"ok": True, "status": "pending"}), 201


@api.get("/invitations")
@require_user
def get_invitations():
    docs = user_ref().collection("invitations").where("status", "==", "pending").stream()
    return jsonify({"invitations": [{"id": doc.id, **(doc.to_dict() or {})} for doc in docs]})


@api.post("/invitations/<invite_id>/accept")
@require_user
def accept_invitation(invite_id):
    db = get_db()
    recipient_ref = invitation_ref(g.uid, invite_id, db)
    recipient_snapshot = recipient_ref.get()
    if not recipient_snapshot.exists:
        return jsonify({"error": "Invitation not found."}), 404
    invite = recipient_snapshot.to_dict() or {}
    if invite.get("recipientUid") != g.uid:
        return jsonify({"error": "Invitation not found."}), 404
    if invite.get("status") == "accepted":
        return jsonify({"ok": True, "status": "accepted"})
    if invite.get("status") != "pending":
        return jsonify({"error": "This invitation is no longer available."}), 409

    owner_uid, list_id = invite.get("ownerUid"), invite.get("listId")
    owner_list_ref = user_doc(owner_uid, db).collection("lists").document(list_id)
    list_snapshot = owner_list_ref.get()
    if not list_snapshot.exists:
        return jsonify({"error": "The shared list no longer exists."}), 404
    owner_invite_ref = owner_list_ref.collection("invitations").document(invite_id)
    owner_invite_snapshot = owner_invite_ref.get()
    if not owner_invite_snapshot.exists or (owner_invite_snapshot.to_dict() or {}).get("status") != "pending":
        return jsonify({"error": "This invitation is no longer available."}), 409

    batch = db.batch()
    batch.set(owner_list_ref.collection("members").document(g.uid), {
        "email": g.user.get("email", ""), "name": g.user.get("name", ""), "role": "editor", "addedAt": SERVER_TIMESTAMP,
    })
    batch.update(owner_invite_ref, {"status": "accepted", "acceptedAt": SERVER_TIMESTAMP})
    batch.update(recipient_ref, {"status": "accepted", "acceptedAt": SERVER_TIMESTAMP})
    batch.set(user_ref(db).collection("sharedLists").document(invite_id), {
        "ownerUid": owner_uid, "listId": list_id,
        "listName": (list_snapshot.to_dict() or {}).get("name", invite.get("listName", "Shared list")),
        "role": "editor", "sharedAt": SERVER_TIMESTAMP,
    })
    batch.commit()
    return jsonify({"ok": True, "status": "accepted"})


@api.post("/invitations/<invite_id>/decline")
@require_user
def decline_invitation(invite_id):
    db = get_db()
    recipient_ref = invitation_ref(g.uid, invite_id, db)
    snapshot = recipient_ref.get()
    if not snapshot.exists:
        return jsonify({"error": "Invitation not found."}), 404
    invite = snapshot.to_dict() or {}
    if invite.get("recipientUid") != g.uid:
        return jsonify({"error": "Invitation not found."}), 404
    if invite.get("status") != "pending":
        return jsonify({"error": "This invitation is no longer available."}), 409
    owner_ref = user_doc(invite.get("ownerUid"), db).collection("lists").document(invite.get("listId"))
    owner_invite_ref = owner_ref.collection("invitations").document(invite_id)
    batch = db.batch()
    batch.update(recipient_ref, {"status": "declined", "declinedAt": SERVER_TIMESTAMP})
    if owner_invite_ref.get().exists:
        batch.update(owner_invite_ref, {"status": "declined", "declinedAt": SERVER_TIMESTAMP})
    batch.commit()
    return jsonify({"ok": True, "status": "declined"})


@api.get("/lists/<list_id>/members")
@require_user
def get_list_members(list_id):
    owner_list_ref = list_ref(list_id)
    if not owner_list_ref.get().exists:
        return jsonify({"error": "List not found."}), 404
    members = [{"uid": g.uid, "email": g.user.get("email", ""), "role": "owner"}]
    members.extend({"uid": doc.id, **(doc.to_dict() or {})} for doc in owner_list_ref.collection("members").stream())
    invitations = [{"id": doc.id, **(doc.to_dict() or {})} for doc in owner_list_ref.collection("invitations").where("status", "==", "pending").stream()]
    return jsonify({"members": members, "invitations": invitations})


@api.delete("/lists/<list_id>/members/<member_uid>")
@require_user
def remove_list_member(list_id, member_uid):
    if member_uid == g.uid:
        return jsonify({"error": "The list owner cannot remove themselves."}), 400
    db = get_db()
    owner_list_ref = list_ref(list_id, db)
    if not owner_list_ref.get().exists:
        return jsonify({"error": "List not found."}), 404
    member_ref = owner_list_ref.collection("members").document(member_uid)
    if not member_ref.get().exists:
        return jsonify({"error": "Member not found."}), 404
    invite_id = invite_id_for(g.uid, list_id, member_uid)
    owner_invite_ref = owner_list_ref.collection("invitations").document(invite_id)
    recipient_invite_ref = invitation_ref(member_uid, invite_id, db)
    batch = db.batch()
    batch.delete(member_ref)
    batch.delete(user_doc(member_uid, db).collection("sharedLists").document(invite_id))
    for ref in (owner_invite_ref, recipient_invite_ref):
        if ref.get().exists:
            batch.update(ref, {"status": "revoked", "revokedAt": SERVER_TIMESTAMP})
    batch.commit()
    return jsonify({"ok": True})


@api.delete("/lists/<list_id>/invitations/<invite_id>")
@require_user
def revoke_list_invitation(list_id, invite_id):
    db = get_db()
    owner_list_ref = list_ref(list_id, db)
    if not owner_list_ref.get().exists:
        return jsonify({"error": "List not found."}), 404
    owner_invite_ref = owner_list_ref.collection("invitations").document(invite_id)
    snapshot = owner_invite_ref.get()
    if not snapshot.exists or (snapshot.to_dict() or {}).get("status") != "pending":
        return jsonify({"error": "Pending invitation not found."}), 404
    recipient_uid = (snapshot.to_dict() or {}).get("recipientUid")
    batch = db.batch()
    batch.update(owner_invite_ref, {"status": "revoked", "revokedAt": SERVER_TIMESTAMP})
    recipient_ref = invitation_ref(recipient_uid, invite_id, db)
    if recipient_ref.get().exists:
        batch.update(recipient_ref, {"status": "revoked", "revokedAt": SERVER_TIMESTAMP})
    batch.commit()
    return jsonify({"ok": True})


@api.delete("/shared-lists/<share_id>")
@require_user
def leave_shared_list(share_id):
    db = get_db()
    share_ref = user_ref(db).collection("sharedLists").document(share_id)
    snapshot = share_ref.get()
    if not snapshot.exists:
        return jsonify({"error": "Shared list not found."}), 404
    share = snapshot.to_dict() or {}
    owner_uid, list_id = share.get("ownerUid"), share.get("listId")
    owner_list_ref = user_doc(owner_uid, db).collection("lists").document(list_id)
    member_ref = owner_list_ref.collection("members").document(g.uid)
    invite_ref = owner_list_ref.collection("invitations").document(share_id)
    recipient_invite_ref = invitation_ref(g.uid, share_id, db)
    batch = db.batch()
    batch.delete(share_ref)
    if member_ref.get().exists:
        batch.delete(member_ref)
    for ref in (invite_ref, recipient_invite_ref):
        if ref.get().exists:
            batch.update(ref, {"status": "revoked", "revokedAt": SERVER_TIMESTAMP})
    batch.commit()
    return jsonify({"ok": True})


@api.post("/tasks")
@require_user
def create_task():
    data = request.get_json(silent=True) or {}
    list_owner_uid = (data.pop("listOwnerUid", None) if isinstance(data, dict) else None) or g.uid
    error = validate_task_payload(data)
    if error:
        return jsonify({"error": error}), 400
    list_id = normalize_list_id(data.get("listId"))
    if list_id and "/" in list_id:
        return jsonify({"error": "Choose a valid list."}), 400
    if not isinstance(list_owner_uid, str) or not list_owner_uid.strip() or len(list_owner_uid) > 128 or "/" in list_owner_uid:
        return jsonify({"error": "Choose a valid list."}), 400
    if list_id:
        if not list_access(list_owner_uid, list_id):
            return jsonify({"error": "That list is not available to your account."}), 400
    elif list_owner_uid != g.uid:
        return jsonify({"error": "Tasks shared with others must be on a shared list."}), 400

    now = datetime.now(timezone.utc)
    start, end = timestamp_from(data, "scheduledStart"), timestamp_from(data, "scheduledEnd")
    task = {"listId": list_id, "title": data["title"].strip(), "scheduledStart": start, "scheduledEnd": end,
            "timezone": data.get("timezone") or "UTC", "startedAt": None, "noteText": "", "completedAt": None,
            "completionMode": None, "createdAt": now, "updatedAt": now, "createdByUid": g.uid}
    owner_tasks = user_doc(list_owner_uid).collection("tasks")
    if len(list(owner_tasks.limit(MAX_TASKS).stream())) >= MAX_TASKS:
        return jsonify({"error": f"A workspace can have up to {MAX_TASKS} tasks."}), 409
    ref = owner_tasks.document()
    ref.set(task)
    return jsonify({"task": decorated_task(ref.id, task, list_owner_uid)}), 201

@api.patch("/tasks/<task_id>")
@require_user
def update_task(task_id):
    data = request.get_json(silent=True) or {}
    error = validate_task_payload(data, partial=True)
    if error:
        return jsonify({"error": error}), 400
    context = task_context(task_id)
    if not context:
        return jsonify({"error": "Task not found."}), 404
    ref, _snapshot, current, owner_uid, role = context
    if role != "owner" and "listId" in data and normalize_list_id(data.get("listId")) != normalize_list_id(current.get("listId")):
        return jsonify({"error": "Only the list owner can move a shared task."}), 403
    if "listId" in data:
        list_id = normalize_list_id(data.get("listId"))
        if list_id and "/" in list_id:
            return jsonify({"error": "Choose a valid list."}), 400
        if list_id and not list_access(owner_uid, list_id):
            return jsonify({"error": "That list is not available to your account."}), 400
    merged = dict(current)
    merged.update(data)
    if "scheduledStart" in data: merged["scheduledStart"] = timestamp_from(data, "scheduledStart")
    if "scheduledEnd" in data: merged["scheduledEnd"] = timestamp_from(data, "scheduledEnd")
    has_start, has_end = bool(merged.get("scheduledStart")), bool(merged.get("scheduledEnd"))
    if has_start != has_end:
        return jsonify({"error": "Provide both start and end times, or leave the schedule empty."}), 400
    if has_start and merged["scheduledEnd"] <= merged["scheduledStart"]:
        return jsonify({"error": "End time must be later than start time."}), 400
    update = dict(data)
    if "listId" in update: update["listId"] = normalize_list_id(update["listId"])
    if "scheduledStart" in data: update["scheduledStart"] = timestamp_from(data, "scheduledStart")
    if "scheduledEnd" in data: update["scheduledEnd"] = timestamp_from(data, "scheduledEnd")
    update["updatedAt"] = datetime.now(timezone.utc)
    if "title" in update: update["title"] = update["title"].strip()
    ref.update(update)
    merged.update(update)
    return jsonify({"task": decorated_task(task_id, merged, owner_uid)})

@api.delete("/tasks/<task_id>")
@require_user
def delete_task(task_id):
    context = task_context(task_id)
    if not context:
        return jsonify({"error": "Task not found."}), 404
    ref, _snapshot, _task, _owner_uid, _role = context
    ref.delete()
    return jsonify({"ok": True})


@api.post("/tasks/<task_id>/start")
@require_user
def start_task(task_id):
    context = task_context(task_id)
    if not context:
        return jsonify({"error": "Task not found."}), 404
    ref, _snapshot, task, owner_uid, _role = context
    if task.get("completedAt"):
        return jsonify({"error": "Reopen this task before starting it again."}), 409
    now = datetime.now(timezone.utc)
    group = classify_task(task, now)
    if group not in {"due", "anytime"}:
        return jsonify({"error": "A scheduled task can only be started during its time window."}), 409
    started_at = task.get("startedAt") or now
    ref.update({"startedAt": started_at, "updatedAt": now})
    task.update({"startedAt": started_at, "updatedAt": now})
    return jsonify({"task": decorated_task(task_id, task, owner_uid)})

@api.post("/tasks/<task_id>/complete")
@require_user
def complete_task(task_id):
    data = request.get_json(silent=True) or {}
    force = data.get("force", False)
    if not isinstance(force, bool):
        return jsonify({"error": "Force must be true or false."}), 400
    context = task_context(task_id)
    if not context:
        return jsonify({"error": "Task not found."}), 404
    ref, _snapshot, task, owner_uid, _role = context
    if task.get("completedAt"):
        return jsonify({"task": decorated_task(task_id, task, owner_uid)})
    has_schedule = bool(task.get("scheduledStart") and task.get("scheduledEnd"))
    if not task.get("startedAt") and has_schedule and not force:
        return jsonify({"error": "Confirm force completion for a task that has not been started."}), 409
    now = datetime.now(timezone.utc)
    mode = "started" if task.get("startedAt") else "forced" if force else "standard"
    task.update({"completedAt": now, "completionMode": mode, "updatedAt": now})
    ref.update({"completedAt": now, "completionMode": mode, "updatedAt": now})
    return jsonify({"task": decorated_task(task_id, task, owner_uid)})

@api.post("/tasks/<task_id>/reopen")
@require_user
def reopen_task(task_id):
    context = task_context(task_id)
    if not context:
        return jsonify({"error": "Task not found."}), 404
    ref, _snapshot, task, owner_uid, _role = context
    now = datetime.now(timezone.utc)
    task.update({"completedAt": None, "completionMode": None, "updatedAt": now})
    ref.update({"completedAt": None, "completionMode": None, "updatedAt": now})
    return jsonify({"task": decorated_task(task_id, task, owner_uid)})

@api.patch("/tasks/<task_id>/note")
@require_user
def update_note(task_id):
    data = request.get_json(silent=True) or {}
    note = data.get("noteText")
    if set(data) != {"noteText"} or not isinstance(note, str) or len(note) > 2000:
        return jsonify({"error": "Note must be text of up to 2,000 characters."}), 400
    context = task_context(task_id)
    if not context:
        return jsonify({"error": "Task not found."}), 404
    ref, _snapshot, task, _owner_uid, _role = context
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
