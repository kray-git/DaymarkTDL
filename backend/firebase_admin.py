"""Lazy Firebase Admin initialization. Secrets are read only on the server."""
import json
import os
import firebase_admin
from firebase_admin import credentials, firestore


def get_admin_app():
    try:
        return firebase_admin.get_app()
    except ValueError:
        pass
    raw = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")
    if raw:
        credential = credentials.Certificate(json.loads(raw))
    else:
        # Local development may use GOOGLE_APPLICATION_CREDENTIALS / ADC.
        credential = credentials.ApplicationDefault()
    options = {}
    project_id = os.getenv("FIREBASE_PROJECT_ID")
    if project_id:
        options["projectId"] = project_id
    return firebase_admin.initialize_app(credential, options or None)


def get_db():
    app = get_admin_app()
    database_id = os.getenv("FIRESTORE_DATABASE_ID")
    return firestore.client(app=app, database_id=database_id) if database_id else firestore.client(app=app)
