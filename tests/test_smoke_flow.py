from fastapi.testclient import TestClient

from pawforge_ai.failure_types import ProviderTransientFailure
from pawforge_ai.orchestrator.controller import orchestrator


def test_full_dry_run_flow(client: TestClient):
    client.post("/control/kill-switch?enabled=false")
    for endpoint in (
        "/workflows/research/run",
        "/workflows/design/run",
        "/workflows/listing/run",
        "/workflows/social/run",
    ):
        response = client.post(endpoint)
        assert response.status_code == 200
        assert response.json()["status"] == "dry_run"
    listings = client.get("/listings").json()
    assert listings
    social = client.get("/social/posts").json()
    assert any(post["status"] == "queued" for post in social)


def test_dead_letter_and_retry_flow(client: TestClient):
    client.post("/control/kill-switch?enabled=false")
    orchestrator.record_failure("ProductAgent", 201, ProviderTransientFailure("smoke", operator_hint="retry"))
    dead_letters = client.get("/dead-letter").json()
    assert dead_letters
    retry_resp = client.post(f"/dead-letter/{dead_letters[0]['id']}/retry")
    assert retry_resp.status_code == 200
    updated = client.get("/dead-letter").json()
    assert updated[-1]["status"] == "retried"
