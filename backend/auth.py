from functools import wraps
from flask import g, jsonify, request
from firebase_admin import auth as firebase_auth
from .firebase_admin import get_admin_app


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
        except Exception:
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
