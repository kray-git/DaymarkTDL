import json
import logging
import os
import firebase_admin
from firebase_admin import credentials, firestore

LOGGER = logging.getLogger(__name__)


def load_service_account(raw):
    # Parsing the service-account JSON tolerantly
    text = raw.strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        try:
            text = json.loads(text)  # unwrap a quoted paste, unescaping the inner quotes
        except ValueError:
            text = text[1:-1].strip()
    elif len(text) >= 2 and text[0] == text[-1] == "'":
        text = text[1:-1].strip()
    info = json.loads(text)
    if isinstance(info, str):
        info = json.loads(info.strip())
    if not isinstance(info, dict):
        raise ValueError("service account JSON is not an object")
    key = info.get("private_key")
    if isinstance(key, str) and "\\n" in key:
        info["private_key"] = key.replace("\\n", "\n")
    return info


def admin_status():
    """For health checks diagnosis."""
    raw = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "")
    if not raw.strip():
        return {"ready": False, "reason": "service-account-json-missing"}
    try:
        info = load_service_account(raw)
    except Exception:
        return {"ready": False, "reason": "service-account-json-unreadable"}
    if not all(info.get(field) for field in ("project_id", "client_email", "private_key")):
        return {"ready": False, "reason": "service-account-json-incomplete"}
    project_id = os.getenv("FIREBASE_PROJECT_ID", "").strip()
    if project_id and info["project_id"] != project_id:
        return {"ready": False, "reason": "service-account-project-mismatch"}
    try:
        get_admin_app()
    except Exception:
        return {"ready": False, "reason": "admin-sdk-init-failed"}
    return {"ready": True, "reason": "ready"}


def get_admin_app():
    try:
        return firebase_admin.get_app()
    except ValueError:
        pass
    raw = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")
    if raw and raw.strip():
        credential = credentials.Certificate(load_service_account(raw))
    else:
        # Local development may use GOOGLE_APPLICATION_CREDENTIALS / ADC.
        credential = credentials.ApplicationDefault()
    options = {}
    project_id = os.getenv("FIREBASE_PROJECT_ID", "").strip()
    if project_id:
        options["projectId"] = project_id
    return firebase_admin.initialize_app(credential, options or None)


def get_db():
    app = get_admin_app()
    database_id = os.getenv("FIRESTORE_DATABASE_ID")
    return firestore.client(app=app, database_id=database_id) if database_id else firestore.client(app=app)
