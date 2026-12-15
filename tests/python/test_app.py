import pytest
from app import app as flask_app


@pytest.fixture
def client():
    flask_app.config.update(TESTING=True)
    with flask_app.test_client() as client:
        yield client


def test_health_is_public(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.get_json()["ok"] is True


def test_public_firebase_config_endpoint_returns_no_values_when_unconfigured(client, monkeypatch):
    for name in ("FIREBASE_WEB_API_KEY", "FIREBASE_AUTH_DOMAIN", "FIREBASE_PROJECT_ID", "FIREBASE_WEB_APP_ID", "FIREBASE_SERVICE_ACCOUNT_JSON"):
        monkeypatch.delenv(name, raising=False)
    response = client.get("/api/public-config")
    assert response.status_code == 200
    assert response.get_json() == {"configured": False, "firebase": None}
    assert response.headers["Cache-Control"] == "no-store"


def test_public_firebase_config_endpoint_exposes_only_web_config(client, monkeypatch):
    monkeypatch.setenv("FIREBASE_WEB_API_KEY", "web-api-key")
    monkeypatch.setenv("FIREBASE_AUTH_DOMAIN", "example.firebaseapp.com")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "example-project")
    monkeypatch.setenv("FIREBASE_WEB_APP_ID", "1:123:web:app")
    monkeypatch.setenv("FIREBASE_SERVICE_ACCOUNT_JSON", '{"private_key":"never-return-this"}')
    response = client.get("/api/public-config")
    assert response.status_code == 200
    assert response.get_json() == {"configured": True, "firebase": {
        "apiKey": "web-api-key", "authDomain": "example.firebaseapp.com",
        "projectId": "example-project", "appId": "1:123:web:app"
    }}
    assert b"never-return-this" not in response.data


def test_private_endpoint_requires_bearer_token(client):
    response = client.get("/api/bootstrap")
    assert response.status_code == 401
    assert "Sign in" in response.get_json()["error"]


def test_unverified_user_cannot_access_workspace(client, monkeypatch):
    from backend import auth
    monkeypatch.setattr(auth, "verify_id_token", lambda token: {"uid": "user-1", "email_verified": False})
    response = client.get("/api/profile", headers={"Authorization": "Bearer valid-token"})
    assert response.status_code == 403
    assert "Verify your email" in response.get_json()["error"]


def test_verified_token_is_mapped_to_profile(client, monkeypatch):
    from backend import auth
    monkeypatch.setattr(auth, "verify_id_token", lambda token: {"uid": "user-1", "email": "a@example.com", "email_verified": True})
    response = client.get("/api/profile", headers={"Authorization": "Bearer valid-token"})
    assert response.status_code == 200
    assert response.get_json() == {"uid": "user-1", "email": "a@example.com", "emailVerified": True, "name": None}



def test_account_can_create_at_most_25_lists(client, monkeypatch):
    from backend.routes import handlers
    use_verified_token(monkeypatch)
    database = FakeDatabase()
    monkeypatch.setattr(handlers, "get_db", lambda: database)
    for index in range(25):
        database.data[("users", "user-1", "lists", f"list-{index}")] = {"name": f"List {index}"}
    response = client.post("/api/lists", json={"name": "One too many"}, headers={"Authorization": "Bearer valid-token"})
    assert response.status_code == 409
    assert "up to 25 lists" in response.get_json()["error"]
    assert len([path for path in database.data if path[:3] == ("users", "user-1", "lists")]) == 25

def test_task_create_rejects_invalid_schedule_before_database_access(client, monkeypatch):
    from backend import auth
    from backend.routes import handlers
    monkeypatch.setattr(auth, "verify_id_token", lambda token: {"uid": "user-1", "email_verified": True})
    monkeypatch.setattr(handlers, "get_db", lambda: (_ for _ in ()).throw(AssertionError("DB should not be accessed")))
    response = client.post("/api/tasks", json={"title": "Bad time", "listId": "list", "scheduledStart": "2026-12-15T10:00:00Z", "scheduledEnd": "2026-12-15T09:00:00Z"}, headers={"Authorization": "Bearer valid-token"})
    assert response.status_code == 400
    assert "later than start" in response.get_json()["error"]


def test_task_api_rejects_client_attempt_to_set_server_owned_state(client, monkeypatch):
    from backend import auth
    from backend.routes import handlers
    monkeypatch.setattr(auth, "verify_id_token", lambda token: {"uid": "user-1", "email_verified": True})
    monkeypatch.setattr(handlers, "get_db", lambda: (_ for _ in ()).throw(AssertionError("DB should not be accessed")))
    response = client.post("/api/tasks", json={"title": "Hack", "listId": "list", "scheduledStart": "2026-12-15T09:00:00Z", "scheduledEnd": "2026-12-15T10:00:00Z", "startedAt": "2026-12-15T09:00:00Z"}, headers={"Authorization": "Bearer valid-token"})
    assert response.status_code == 400
    assert "cannot be changed" in response.get_json()["error"]

class FakeSnapshot:
    def __init__(self, reference):
        self.id = reference.id
        self._reference = reference
        self.exists = reference.path in reference.db.data
    def to_dict(self):
        value = self._reference.db.data.get(self._reference.path)
        return dict(value) if value is not None else None


class FakeReference:
    def __init__(self, db, path):
        self.db, self.path = db, path
        self.id = path[-1]
    def collection(self, name):
        return FakeCollection(self.db, self.path + (name,))
    def get(self):
        return FakeSnapshot(self)
    def set(self, value):
        self.db.data[self.path] = dict(value)
    def update(self, value):
        self.db.data[self.path].update(value)
    def delete(self):
        self.db.data.pop(self.path, None)


class FakeCollection:
    def __init__(self, db, path):
        self.db, self.path = db, path
    def document(self, document_id=None):
        if document_id is None:
            self.db.counter += 1
            document_id = f"generated-{self.db.counter}"
        return FakeReference(self.db, self.path + (document_id,))
    def stream(self):
        return [FakeSnapshot(FakeReference(self.db, path)) for path in self.db.data if len(path) == len(self.path) + 1 and path[:-1] == self.path]
    def limit(self, _limit):
        return self


class FakeDatabase:
    def __init__(self):
        self.data = {}
        self.counter = 0
    def collection(self, name):
        return FakeCollection(self, (name,))


def use_verified_token(monkeypatch):
    from backend import auth
    monkeypatch.setattr(auth, "verify_id_token", lambda token: {"uid": "user-1", "email": "a@example.com", "email_verified": True})


def test_list_task_start_note_complete_flow(client, monkeypatch):
    from backend.routes import handlers
    use_verified_token(monkeypatch)
    database = FakeDatabase()
    monkeypatch.setattr(handlers, "get_db", lambda: database)
    headers = {"Authorization": "Bearer valid-token"}
    list_response = client.post("/api/lists", json={"name": "Work"}, headers=headers)
    assert list_response.status_code == 201
    list_id = list_response.get_json()["list"]["id"]
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    task_response = client.post("/api/tasks", json={
        "title": "Draft the first page", "listId": list_id,
        "scheduledStart": (now - timedelta(minutes=5)).isoformat(),
        "scheduledEnd": (now + timedelta(minutes=35)).isoformat(), "timezone": "UTC"
    }, headers=headers)
    assert task_response.status_code == 201
    task_id = task_response.get_json()["task"]["id"]
    assert task_response.get_json()["task"]["startedAt"] is None
    start_response = client.post(f"/api/tasks/{task_id}/start", json={}, headers=headers)
    assert start_response.status_code == 200
    assert start_response.get_json()["task"]["startedAt"]
    note_response = client.patch(f"/api/tasks/{task_id}/note", json={"noteText": "Open with the customer story."}, headers=headers)
    assert note_response.status_code == 200
    stored_path = ("users", "user-1", "tasks", task_id)
    assert database.data[stored_path]["noteText"] == "Open with the customer story."
    complete_response = client.post(f"/api/tasks/{task_id}/complete", json={"force": False}, headers=headers)
    assert complete_response.status_code == 200
    assert complete_response.get_json()["task"]["completionMode"] == "started"
    bootstrap = client.get("/api/bootstrap", headers=headers).get_json()
    assert len(bootstrap["lists"]) == 1 and len(bootstrap["tasks"]) == 1


def test_backend_requires_force_for_unstarted_completion(client, monkeypatch):
    from backend.routes import handlers
    from datetime import datetime, timedelta, timezone
    use_verified_token(monkeypatch)
    database = FakeDatabase()
    monkeypatch.setattr(handlers, "get_db", lambda: database)
    task_id = "unstarted"
    database.data[("users", "user-1", "tasks", task_id)] = {
        "title": "Not started", "scheduledStart": datetime.now(timezone.utc),
        "scheduledEnd": datetime.now(timezone.utc) + timedelta(hours=1), "startedAt": None,
        "completedAt": None, "completionMode": None, "noteText": ""
    }
    headers = {"Authorization": "Bearer valid-token"}
    denied = client.post(f"/api/tasks/{task_id}/complete", json={"force": False}, headers=headers)
    assert denied.status_code == 409
    forced = client.post(f"/api/tasks/{task_id}/complete", json={"force": True}, headers=headers)
    assert forced.status_code == 200
    assert forced.get_json()["task"]["completionMode"] == "forced"



def test_unscheduled_task_create_start_and_standard_completion(client, monkeypatch):
    from backend.routes import handlers
    use_verified_token(monkeypatch)
    database = FakeDatabase()
    monkeypatch.setattr(handlers, "get_db", lambda: database)
    headers = {"Authorization": "Bearer valid-token"}
    list_response = client.post("/api/lists", json={"name": "Personal"}, headers=headers)
    list_id = list_response.get_json()["list"]["id"]
    created = client.post("/api/tasks", json={"title": "Buy milk", "listId": list_id}, headers=headers)
    assert created.status_code == 201
    task = created.get_json()["task"]
    assert task["scheduledStart"] is None and task["scheduledEnd"] is None
    task_id = task["id"]
    started = client.post(f"/api/tasks/{task_id}/start", json={}, headers=headers)
    assert started.status_code == 200
    noted = client.patch(f"/api/tasks/{task_id}/note", json={"noteText": "Get oat milk too."}, headers=headers)
    assert noted.status_code == 200
    complete = client.post(f"/api/tasks/{task_id}/complete", json={"force": False}, headers=headers)
    assert complete.status_code == 200
    assert complete.get_json()["task"]["completionMode"] == "started"


def test_unstarted_unscheduled_task_can_be_completed_without_force(client, monkeypatch):
    from backend.routes import handlers
    use_verified_token(monkeypatch)
    database = FakeDatabase()
    monkeypatch.setattr(handlers, "get_db", lambda: database)
    task_id = "anytime"
    database.data[("users", "user-1", "tasks", task_id)] = {
        "title": "Reply to Alex", "scheduledStart": None, "scheduledEnd": None,
        "startedAt": None, "completedAt": None, "completionMode": None, "noteText": ""
    }
    response = client.post(f"/api/tasks/{task_id}/complete", json={"force": False}, headers={"Authorization": "Bearer valid-token"})
    assert response.status_code == 200
    assert response.get_json()["task"]["completionMode"] == "standard"


def test_schedule_can_be_cleared_and_partial_window_is_rejected(client, monkeypatch):
    from backend.routes import handlers
    from datetime import datetime, timedelta, timezone
    use_verified_token(monkeypatch)
    database = FakeDatabase()
    monkeypatch.setattr(handlers, "get_db", lambda: database)
    task_id = "editable"
    now = datetime.now(timezone.utc)
    database.data[("users", "user-1", "tasks", task_id)] = {
        "title": "Read", "listId": "list", "scheduledStart": now,
        "scheduledEnd": now + timedelta(hours=1), "startedAt": None,
        "completedAt": None, "completionMode": None, "noteText": ""
    }
    headers = {"Authorization": "Bearer valid-token"}
    cleared = client.patch(f"/api/tasks/{task_id}", json={"scheduledStart": None, "scheduledEnd": None}, headers=headers)
    assert cleared.status_code == 200
    assert cleared.get_json()["task"]["scheduledStart"] is None
    assert cleared.get_json()["task"]["scheduledEnd"] is None
    partial = client.patch(f"/api/tasks/{task_id}", json={"scheduledStart": "2026-12-15T09:00:00Z"}, headers=headers)
    assert partial.status_code == 400
    assert "both start and end" in partial.get_json()["error"]

def test_static_frontend_and_api_assets_are_served(client):
    assert client.get("/").status_code == 200
    assert b"Daymark \xc2\xb7 Make room for what matters" in client.get("/").data
    assert client.get("/css/styles.css").status_code == 200
    assert client.get("/js/app.js").status_code == 200
