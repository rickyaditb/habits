from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from beaverhabits.app.crud import get_global_history_page, update_user_habit_list
from beaverhabits.app.db import User, engine
from beaverhabits.main import app
from beaverhabits.views import dummy_habit_list

PASSWORD = "TestPassword123!"
ADMIN_PASSWORD = "AdminPassword123!"


@pytest.fixture(name="client", scope="module")
async def client_fixture():
    with TestClient(app, raise_server_exceptions=True) as client:
        yield client
    await engine.dispose()


async def _register_and_login(
    client: TestClient,
    email: str,
    password: str,
) -> tuple[User, str]:
    resp = client.post("/auth/register", json={"email": email, "password": password})
    assert resp.status_code == 201
    user = User(**resp.json())

    resp = client.post(
        "/auth/login",
        data={"grant_type": "password", "username": email, "password": password},
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert resp.status_code == 200
    return user, resp.json()["access_token"]


def _history_payload() -> dict:
    data = dummy_habit_list([]).data
    data["habits"][0]["records"] = [
        {
            "day": "2026-04-24",
            "done": True,
            "completed_at": "2026-04-24T07:00:00+00:00",
            "text": "rebuilt",
        }
    ]
    for habit in data["habits"][1:]:
        habit["records"] = []
    return data


@pytest.fixture
async def admin_user(client: TestClient, monkeypatch):
    email = f"admin_history_{datetime.now().timestamp()}@test.com"
    monkeypatch.setattr("beaverhabits.configs.settings.ADMIN_EMAIL", email)
    user, token = await _register_and_login(client, email, ADMIN_PASSWORD)
    yield {"user": user, "headers": {"Authorization": f"Bearer {token}"}}


@pytest.fixture
async def regular_user(client: TestClient):
    email = f"regular_history_{datetime.now().timestamp()}@test.com"
    user, token = await _register_and_login(client, email, PASSWORD)
    yield {"user": user, "headers": {"Authorization": f"Bearer {token}"}}


async def test_admin_history_backfill_rebuilds_single_user(client: TestClient, admin_user, regular_user):
    await update_user_habit_list(regular_user["user"], _history_payload())

    response = client.post(
        "/api/v1/admin/history/backfill",
        params={"email": regular_user["user"].email},
        headers=admin_user["headers"],
    )
    assert response.status_code == 200
    assert response.json()["mode"] == "single-user"
    assert response.json()["rows_rebuilt"] == 1

    rows, total = await get_global_history_page(regular_user["user"], page=1, page_size=10)
    assert total == 1
    assert [row.text for row in rows] == ["rebuilt"]


async def test_non_admin_cannot_call_history_backfill(client: TestClient, regular_user):
    response = client.post(
        "/api/v1/admin/history/backfill",
        headers=regular_user["headers"],
    )
    assert response.status_code == 401