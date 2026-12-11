import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from structlog.testing import capture_logs

from testoriumz.config import Settings
from testoriumz.errors import ConflictError
from testoriumz.main import create_app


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
    assert response.json() == {
        "error": {
            "code": "version_changed",
            "message": "Changed since you loaded it",
            "details": {"rev": "3"},
        }
    }


def test_unexpected_error_is_500_and_logged(app: FastAPI, client: TestClient) -> None:
    async def boom() -> None:
        raise RuntimeError("secret internals")

    app.add_api_route("/api/test/boom", boom)
    with capture_logs() as logs:
        response = client.get("/api/test/boom")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret internals" not in response.text
    assert response.headers["x-correlation-id"]
    assert any(entry["event"] == "unhandled_error" for entry in logs)


def test_unknown_route_uses_the_error_shape(client: TestClient) -> None:
    response = client.get("/api/no-such-route")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_bad_input_uses_the_error_shape(client: TestClient) -> None:
    response = client.post("/api/jobs/demo", json={"steps": 0})
    assert response.status_code == 422
    body = response.json()["error"]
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


def test_routes_need_a_context_when_dev_auth_is_off() -> None:
    app = create_app(Settings(_env_file=None, env="test", dev_auth=False))
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/jobs/01970000-0000-7000-8000-000000000000")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_signed_in"


def test_dev_auth_is_refused_outside_local_and_test() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, env="production", dev_auth=True)


def test_model_names_come_from_settings() -> None:
    settings = Settings(_env_file=None, model_fast="model-a")
    assert settings.model_for("fast") == "model-a"
    with pytest.raises(ValueError, match="TZ_MODEL_REASONING"):
        settings.model_for("reasoning")
