from __future__ import annotations

from fastapi.testclient import TestClient
from pawforge_ai.control import control_state
from pawforge_ai.failure_types import AuthenticationFailure, FailureCategory, ProviderTransientFailure
from pawforge_ai.api.main import scheduler_manager
from pawforge_ai.orchestrator.controller import orchestrator
from pawforge_ai.config import settings
from pawforge_ai.providers.interfaces import ProviderHealth


def ensure_kill_switch_off(client: TestClient) -> None:
    client.post("/control/kill-switch?enabled=false")


def test_workflow_triggers_default_to_dry_run(client: TestClient):
    ensure_kill_switch_off(client)
    for endpoint in (
        "/workflows/research/run",
        "/workflows/design/run",
        "/workflows/listing/run",
        "/workflows/social/run",
        "/workflows/optimize/run",
    ):
        resp = client.post(endpoint)
        assert resp.status_code == 200
        assert resp.json()["status"] == "dry_run"


def test_control_plane_routes(client: TestClient):
    ensure_kill_switch_off(client)
    assert client.get("/health").status_code == 200
    assert client.get("/providers/health").status_code == 200
    assert client.get("/status/scheduler").status_code == 200
    assert client.get("/status/readiness").status_code == 200

    resp = client.post("/control/pause")
    assert resp.json()["paused"] is True
    resp = client.post("/control/resume")
    assert resp.json()["paused"] is False
    resp = client.post("/control/kill-switch?enabled=true")
    assert resp.json()["kill_switch"] is True
    response = client.post("/workflows/research/run")
    assert response.status_code == 423
    assert "kill switch" in response.text.lower()
    client.post("/control/kill-switch?enabled=false")


def test_readiness_reports(client: TestClient):
    ensure_kill_switch_off(client)
    readiness = client.get("/status/readiness").json()
    assert "providers" in readiness
    assert "dead_letter_count" in readiness
    assert "failure_count" in readiness
    preflight = client.post("/readiness/preflight").json()
    assert "blockers" in preflight
    assert preflight["healthy"] is False
    live_status = client.get("/live-mode").json()
    assert live_status["live_enabled"] is False




def test_readiness_classification_transitions(client: TestClient):
    ensure_kill_switch_off(client)
    snapshot = client.get( /status/readiness).json()
    assert snapshot[readiness_classification] == not ready
    client.post(/readiness/preflight).json()
    updated = client.get(/status/readiness).json()
    assert updated[readiness_classification] == production candidate

def test_readiness_preflight_records_provider_details(client: TestClient):
    ensure_kill_switch_off(client)
    preflight = client.post("/readiness/preflight").json()
    assert "timestamp" in preflight
    assert preflight["timestamp"].endswith("+00:00")
    provider_health = preflight["provider_health"]
    assert provider_health
    for detail in provider_health.values():
        assert "details" in detail and detail["details"]


def test_provider_health_reports_configuration(client: TestClient):
    ensure_kill_switch_off(client)
    health = client.get("/providers/health").json()
    assert isinstance(health, dict)
    for name, status in health.items():
        assert "configured" in status
        assert "mode" in status
        assert status["mode"] in ("dry-run", "live")


def test_live_mode_requires_confirm(client: TestClient):
    ensure_kill_switch_off(client)
    response = client.post("/live-mode/enable")
    assert response.status_code == 412
    errors = response.json()
    assert "Pass `confirm=true`" in errors["detail"]
    confirmed = client.post("/live-mode/enable?confirm=true")
    assert confirmed.status_code == 412


def test_live_mode_enable_requires_operator_and_logs(client: TestClient):
    ensure_kill_switch_off(client)
    response = client.post("/live-mode/enable?confirm=true")
    assert response.status_code == 412
    response = client.post("/live-mode/enable?confirm=true&operator=ops")
    assert response.status_code == 412
    audits = client.get("/live-mode/audit").json()
    assert any(event["action"] in {"enable_attempt", "enable"} for event in audits)


def test_alerts_endpoint_tracks_blockers(client: TestClient):
    ensure_kill_switch_off(client)
    client.post("/readiness/preflight")
    alerts = client.get("/alerts").json()
    assert alerts
    assert any("Readiness blockers detected" in alert["message"] for alert in alerts)
    resolved = client.post(f"/alerts/{alerts[0]["id"]}/resolve").json()
    assert resolved["resolved"] is True


def test_readiness_alerts_for_provider_degradation(client: TestClient, monkeypatch):
    ensure_kill_switch_off(client)
    bad_health = ProviderHealth(healthy=False, details="auth failed", configured=True, mode="live")
    monkeypatch.setattr(orchestrator.providers["Printify"], "health", lambda: bad_health)
    preflight = client.post("/readiness/preflight").json()
    assert not preflight["healthy"]
    alerts = client.get("/alerts").json()
    assert any("Readiness blockers detected" in alert["message"] for alert in alerts)


def test_provider_health_reports_missing_requirements(client: TestClient):
    ensure_kill_switch_off(client)
    health = client.get("/providers/health").json()
    assert "Printify" in health
    assert "missing_requirements" in health["Printify"]
    assert "PRINTIFY_API_KEY" in health["Printify"]["missing_requirements"]


def test_alert_summary_tracks_preflight_blockers(client: TestClient):
    ensure_kill_switch_off(client)
    client.post("/readiness/preflight")
    summary = client.get("/alerts/summary").json()
    assert summary["total"] >= 1
    assert summary["by_severity"]["critical"] >= 1


def test_live_mode_enable_blocked_by_readiness(client: TestClient):
    ensure_kill_switch_off(client)
    response = client.post("/live-mode/enable?confirm=true&operator=ops")
    assert response.status_code == 412
    detail = response.json()["detail"]
    assert "blockers" in detail
    audits = client.get("/live-mode/audit").json()
    assert any(event["action"] == "enable_attempt" and not event["success"] for event in audits)


def test_dead_letter_alert_when_threshold_exceeded(client: TestClient, monkeypatch):
    ensure_kill_switch_off(client)
    monkeypatch.setattr(settings, "readiness_blocker_threshold", 1)
    orchestrator.record_failure("AlertSkill", 11, ProviderTransientFailure("boom"))
    alerts = client.get("/alerts").json()
    assert any(
        alert["category"] == "dead_letter" and "Dead letter queue growth" in alert["message"]
        for alert in alerts
    )


def test_repeated_failure_alert(client: TestClient):
    ensure_kill_switch_off(client)
    failure = AuthenticationFailure("auth fail")
    orchestrator.record_failure("RepeatSkill", 22, failure)
    orchestrator.record_failure("RepeatSkill", 22, failure)
    alerts = client.get("/alerts").json()
    assert any(
        alert["category"] == "failure"
        and "Repeated failures for RepeatSkill" in alert["message"]
        for alert in alerts
    )


def test_scheduler_health_alert_when_stopped(client: TestClient):
    ensure_kill_switch_off(client)
    scheduler_manager.shutdown(wait=False)
    client.get("/status/scheduler")
    alerts = client.get("/alerts").json()
    assert any(alert["category"] == "scheduler" for alert in alerts)
    scheduler_manager.start()


def test_live_mode_enable_reads_operator_intent_and_updates_state(client: TestClient, monkeypatch):
    ensure_kill_switch_off(client)
    monkeypatch.setattr(settings, "live_mode_missing_credentials", lambda: [])
    healthy = ProviderHealth(healthy=True, details="ok", configured=True, mode="live")
    for name in orchestrator.providers:
        monkeypatch.setattr(orchestrator.providers[name], "health", lambda healthy=healthy: healthy)
    assert client.post("/live-mode/enable?confirm=true&operator=ops").status_code == 200
    response = client.get("/live-mode/audit").json()
    assert response
    assert control_state.live_enabled is True
    assert control_state.dry_run is False

def test_data_endpoints_return_seeded_records(client: TestClient, sample_data: dict):
    ensure_kill_switch_off(client)
    idea_list = client.get("/ideas").json()
    assert any(idea["id"] == sample_data["idea_id"] for idea in idea_list)
    assert client.get(f"/ideas/{sample_data['idea_id']}").status_code == 200

    asset_list = client.get("/assets").json()
    assert any(asset["id"] == sample_data["asset_id"] for asset in asset_list)
    assert client.get(f"/assets/{sample_data['asset_id']}").status_code == 200

    listings = client.get("/listings").json()
    assert any(item["id"] == sample_data["listing_id"] for item in listings)
    assert client.get(f"/listings/{sample_data['listing_id']}").status_code == 200

    social_posts = client.get("/social/posts").json()
    assert any(post["id"] == sample_data["social_post_id"] for post in social_posts)
    queue = client.get("/social/queue").json()
    assert queue and queue[0]["status"] == "queued"

    run_list = client.get("/runs").json()
    assert any(item["id"] == sample_data["run_id"] for item in run_list)
    run = client.get(f"/runs/{sample_data['run_id']}").json()
    assert run["name"] == "seed-run"
    job_list = client.get("/jobs").json()
    assert any(item["id"] == sample_data["job_id"] for item in job_list)
    job = client.get(f"/jobs/{sample_data['job_id']}").json()
    assert job["job_name"] == "seed-job"


def test_approval_and_policy_routes_work(client: TestClient, sample_data: dict):
    ensure_kill_switch_off(client)
    approvals = client.get("/approvals").json()
    assert approvals
    request = approvals[0]
    assert "decisions" in request
    client.post(f"/approvals/{sample_data['approval_request_id']}/approve")
    updated = client.get("/approvals").json()
    assert any(req["status"] == "approved" for req in updated)

    policies = client.get("/policies/evaluations").json()
    assert any(policy["name"] == "default-policy" for policy in policies)

    batch = orchestrator.record_failure(
        "DesignSkill",
        sample_data["run_id"],
        ProviderTransientFailure("provider hiccup"),
    )
    failures = client.get("/failures").json()
    assert any(entry["skill_name"] == "DesignSkill" for entry in failures)
    assert any(entry["category"] == FailureCategory.PROVIDER_TRANSIENT.value for entry in failures)

    dead_letters = client.get("/dead-letter").json()
    assert dead_letters
    dl_id = dead_letters[0]["id"]
    retry = client.post(f"/dead-letter/{dl_id}/retry")
    assert retry.status_code == 200
    assert retry.json()["status"] == "retried"
    assert any(entry["status"] == "retried" for entry in client.get("/dead-letter").json())


def test_reports_and_exports_match_runtime(client: TestClient, sample_data: dict):
    ensure_kill_switch_off(client)
    report = client.get("/reports/optimization").json()
    assert report["winners"]
    assert client.get(f"/reports/optimization/{sample_data['report_id']}").status_code == 200

    generated = client.post("/exports/openclaw/generate").json()
    exported = client.get("/exports/openclaw").json()
    assert exported == generated
    runtime_snapshot = orchestrator.export_openclaw()
    assert set(exported["agents"]) == set(runtime_snapshot["agents"])


def test_kill_switch_blocks_all_workflows(client: TestClient):
    client.post("/control/kill-switch?enabled=true")
    for endpoint in (
        "/workflows/research/run",
        "/workflows/design/run",
        "/workflows/listing/run",
        "/workflows/social/run",
        "/workflows/optimize/run",
    ):
        response = client.post(endpoint)
        assert response.status_code == 423
        assert "kill switch" in response.text.lower()
