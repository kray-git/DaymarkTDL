from pathlib import Path
from flask import Flask, jsonify, send_from_directory

PUBLIC_DIR = Path(__file__).resolve().parent.parent / "public"

def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=256 * 1024, JSON_SORT_KEYS=False)
    if test_config:
        app.config.update(test_config)

    from .routes import api
    app.register_blueprint(api, url_prefix="/api")

    # Vercel serves public/** from its CDN. These routes also make local Flask
    # development convenient without configuring Flask's static_folder.
    @app.get("/")
    def index():
        return send_from_directory(PUBLIC_DIR, "index.html")

    @app.get("/<path:asset_path>")
    def public_asset(asset_path):
        if asset_path.startswith("api/"):
            return jsonify({"error": "Not found"}), 404
        return send_from_directory(PUBLIC_DIR, asset_path)

    @app.errorhandler(413)
    def request_too_large(_error):
        return jsonify({"error": "Request body is too large."}), 413

    return app
