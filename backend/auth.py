from functools import wraps
import logging
from flask import g, jsonify, request
from firebase_admin import auth as firebase_auth
from .firebase_admin import admin_status, get_admin_app

LOGGER = logging.getLogger(__name__)


def verify_id_token(token):
    return firebase_auth.verify_id_token(token, app=get_admin_app(), check_revoked=True)


def require_user(handler):
    @wraps(handler)
    def wrapped(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            return jsonify({"error": "Sign in to continue."}), 401
        try:
            claims = verify_id_token(token.strip())
        except Exception as error:
            status = admin_status()
            if not status["ready"]:
                # The server credential is the real problem, not the visitor's session.
                LOGGER.error("Workspace API is not connected to Firebase: %s", status["reason"])
                return jsonify({
                    "error": "The workspace server is not connected to Firebase yet.",
                    "reason": status["reason"],
                }), 503
            LOGGER.warning("Rejected ID token: %s", type(error).__name__)
            return jsonify({"error": "Your session expired. Sign in again."}), 401
        uid = claims.get("uid")
        if not uid:
            return jsonify({"error": "The sign-in token is invalid."}), 401
        if not claims.get("email_verified", False):
            return jsonify({"error": "Verify your email before using your workspace."}), 403
        g.user = claims
        g.uid = uid
        return handler(*args, **kwargs)
    return wrapped
