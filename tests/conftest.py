import os
import tempfile

import pytest


@pytest.fixture()
def client():
    db_fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(db_fd)
    os.environ["VIBE_DB_PATH"] = db_path

    from app import config
    from app.db import init_db
    from app.main import app
    from fastapi.testclient import TestClient

    config.SERVER_SECRET_FILE.write_text(
        "INTERNAL ONLY\nroot db password: super-secret-admin-pw\n"
    )
    init_db()

    with TestClient(app) as test_client:
        yield test_client

    os.remove(db_path)


@pytest.fixture()
def alice_token(client):
    resp = client.post("/api/login", json={"username": "alice", "password": "alice-password"})
    return resp.json()["token"]


@pytest.fixture()
def victim_note(client, alice_token):
    resp = client.post(
        "/api/notes",
        json={"title": "Victim secret", "body": "wire transfer routing 000123"},
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    return resp.json()["id"]
