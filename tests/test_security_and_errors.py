"""Security and error-shape regression tests."""
import pytest

pytestmark = pytest.mark.asyncio


async def test_validation_errors_use_standard_envelope(client):
    response = await client.post(
        "/api/v1/auth/login",
        json={"employee_code": "", "password": ""},
    )

    assert response.status_code == 422
    body = response.json()
    assert body["success"] is False
    assert body["message"] == "Validation failed"
    assert body["error"] == "RequestValidationError"
    assert isinstance(body["details"], list)


async def test_refresh_token_rotation_rejects_replay(client):
    login = await client.post(
        "/api/v1/auth/login",
        json={"employee_code": "SP001", "password": "sp123"},
    )
    assert login.status_code == 200, login.text
    refresh_token = login.json()["refresh_token"]

    first_refresh = await client.post(
        "/api/v1/auth/refresh",
        params={"refresh_token": refresh_token},
    )
    assert first_refresh.status_code == 200, first_refresh.text

    replay = await client.post(
        "/api/v1/auth/refresh",
        params={"refresh_token": refresh_token},
    )
    assert replay.status_code == 401
    assert replay.json()["success"] is False
