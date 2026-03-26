from __future__ import annotations

from fastapi.testclient import TestClient

from pawforge_ai.api.main import app
from pawforge_ai.config import settings
from pawforge_ai.repositories.control_state_repository import ControlStateRepository


def _token_for_role(role: str) -> str:
    for token, entry in settings.api_auth_tokens.items():
        if entry.get("role") == role:
            return token
    raise RuntimeError(f"Missing API auth token for role {role}")


def _pause_control(client: TestClient, token: str) -> TestClient:
    state = ControlStateRepository.get_current_state()
    return client.post(
        "/control/pause",
        params={"expected_version": state.version},
        headers={"Authorization": f"Bearer {token}"},
    )


def test_missing_token_returns_401():
    with TestClient(app) as client:
        state = ControlStateRepository.get_current_state()
        response = client.post("/control/pause", params={"expected_version": state.version})
    assert response.status_code == 401


def test_invalid_token_returns_401():
    with TestClient(app) as client:
        state = ControlStateRepository.get_current_state()
        response = client.post(
            "/control/pause",
            params={"expected_version": state.version},
            headers={"Authorization": "Bearer invalid"},
        )
    assert response.status_code == 401


def test_viewer_token_cannot_pause_control():
    with TestClient(app) as client:
        state = ControlStateRepository.get_current_state()
        response = client.post(
            "/control/pause",
            params={"expected_version": state.version},
            headers={"Authorization": f"Bearer {_token_for_role('viewer')}"},
        )
    assert response.status_code == 403


def test_operator_token_allows_pause_control():
    with TestClient(app) as client:
        response = _pause_control(client, _token_for_role("operator"))
    assert response.status_code == 200
