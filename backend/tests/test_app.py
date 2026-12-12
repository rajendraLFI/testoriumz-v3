import re
from collections.abc import Callable

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from structlog.testing import capture_logs

from testoriumz.config import Settings
from testoriumz.errors import ConflictError
from testoriumz.main import create_app
from testoriumz.platform.store import UserRecord

SignIn = Callable[..., tuple[TestClient, UserRecord]]


async def _broken() -> None:
    raise ConnectionError("database down")


def test_health_answers_without_a_session(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok"}}


def test_health_reports_a_failed_check(app: FastAPI, client: TestClient) -> None:
    app.state.health_checks = {"database": _broken}
    response = client.get("/api/health")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "checks": {"database": "error"}}
    assert "database down" not in response.text


def test_app_error_becomes_its_status_and_shape(app: FastAPI, client: TestClient) -> None:
    async def conflict() -> None:
        raise ConflictError("version_changed", "Changed since you loaded it", {"rev": "3"})

    app.add_api_route("/api/test/conflict", conflict)
    response = client.get("/api/test/conflict")
    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json() == {
        "type": "urn:testoriumz:problem:version_changed",
        "title": "Conflict",
        "status": 409,
        "detail": "Changed since you loaded it",
        "code": "version_changed",
        "details": {"rev": "3"},
    }


def test_unexpected_error_is_500_and_logged(app: FastAPI, client: TestClient) -> None:
    async def boom() -> None:
        raise RuntimeError("secret internals")

    app.add_api_route("/api/test/boom", boom)
    with capture_logs() as logs:
        response = client.get("/api/test/boom")
    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
    assert response.json()["status"] == 500
    assert "secret internals" not in response.text
    assert response.headers["x-correlation-id"]
    assert any(entry["event"] == "unhandled_error" for entry in logs)


def test_unknown_route_uses_the_error_shape(client: TestClient) -> None:
    response = client.get("/api/no-such-route")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_bad_input_uses_the_error_shape(sign_in: SignIn) -> None:
    admin, _ = sign_in("admin")
    response = admin.post("/api/jobs/demo", json={"steps": 0})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "invalid_input"
    assert body["details"]["errors"][0]["loc"] == ["body", "steps"]


def test_correlation_id_is_echoed_and_logged(client: TestClient) -> None:
    with capture_logs() as logs:
        response = client.get("/api/health", headers={"X-Correlation-Id": "abc-123"})
    assert response.headers["x-correlation-id"] == "abc-123"
    request_logs = [entry for entry in logs if entry["event"] == "request"]
    assert request_logs and request_logs[0]["correlation_id"] == "abc-123"
    assert request_logs[0]["status"] == 200


@pytest.mark.parametrize("sent", [None, "bad id!", "x" * 200])
def test_correlation_id_is_generated_when_missing_or_unsafe(
    client: TestClient, sent: str | None
) -> None:
    headers = {"X-Correlation-Id": sent} if sent else {}
    response = client.get("/api/health", headers=headers)
    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["x-correlation-id"])


def test_routes_need_a_session() -> None:
    """V1 has one way in: a session. (The full walk over every route is in
    test_platform_api.py.)"""
    app = create_app(Settings(_env_file=None, env="test"))
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/jobs/01970000-0000-7000-8000-000000000000")
    assert response.status_code == 401
    assert response.json()["code"] == "not_signed_in"


def test_model_names_come_from_settings() -> None:
    settings = Settings(_env_file=None, model_fast="model-a")
    assert settings.model_for("fast") == "model-a"
    with pytest.raises(ValueError, match="TZ_MODEL_REASONING"):
        settings.model_for("reasoning")
