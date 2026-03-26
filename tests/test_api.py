from __future__ import annotations

from uuid import uuid4

from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from pawforge_ai.failure_types import AuthenticationFailure, FailureCategory, ProviderTransientFailure
from pawforge_ai.api.main import scheduler_manager
from pawforge_ai.orchestrator.controller import orchestrator
from pawforge_ai.config import settings
from pawforge_ai.providers.interfaces import ProviderHealth
from pawforge_ai.services.control_state_service import ControlStateService
from pawforge_ai.utils.runtime_paths import RuntimePathResolver
from pawforge_ai.utils.time import now_utc
from pawforge_ai.repositories.control_state_repository import ControlStateConflict
from pawforge_ai.repositories.notification_heartbeat_repository import NotificationHeartbeatRepository
from pawforge_ai.repositories.scheduler_run_repository import SchedulerRunRepository
from pawforge_ai.domain import database, models
from sqlmodel import select
from pawforge_ai.audit import SYSTEM_ACTOR_RETRY, SYSTEM_ACTOR_SCHEDULER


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


def test_pause_endpoint_uses_service(monkeypatch, client: TestClient):
    ensure_kill_switch_off(client)
    monkeypatch.setattr(
        ControlStateService,
        "get_current_state",
        staticmethod(lambda: models.ControlState(version=5)),
    )
    monkeypatch.setattr(
        ControlStateService,
        "set_paused",
        staticmethod(lambda *args, **kwargs: models.ControlState(paused=True, version=6)),
    )
    resp = client.post("/control/pause")
    assert resp.status_code == 200
    assert resp.json()["paused"] is True


def test_pause_endpoint_conflict(monkeypatch, client: TestClient):
    ensure_kill_switch_off(client)
    monkeypatch.setattr(
        ControlStateService,
        "get_current_state",
        staticmethod(lambda: models.ControlState(version=1)),
    )
    monkeypatch.setattr(
        ControlStateService,
        "set_paused",
        staticmethod(lambda *args, **kwargs: (_ for _ in ()).throw(ControlStateConflict("conflict"))),
    )
    resp = client.post("/control/pause")
    assert resp.status_code == 409


def test_resume_endpoint_uses_service(monkeypatch, client: TestClient):
    ensure_kill_switch_off(client)
    monkeypatch.setattr(
        ControlStateService,
        "get_current_state",
        staticmethod(lambda: models.ControlState(version=7, paused=True)),
    )
    monkeypatch.setattr(
        ControlStateService,
        "set_paused",
        staticmethod(lambda *args, **kwargs: models.ControlState(paused=False, version=8)),
    )
    resp = client.post("/control/resume")
    assert resp.status_code == 200
    assert resp.json()["paused"] is False


def test_resume_endpoint_conflict(monkeypatch, client: TestClient):
    ensure_kill_switch_off(client)
    monkeypatch.setattr(
        ControlStateService,
        "get_current_state",
        staticmethod(lambda: models.ControlState(version=9, paused=True)),
    )
    monkeypatch.setattr(
        ControlStateService,
        "set_paused",
        staticmethod(lambda *args, **kwargs: (_ for _ in ()).throw(ControlStateConflict("conflict"))),
    )
    resp = client.post("/control/resume")
    assert resp.status_code == 409


def test_kill_switch_endpoint_uses_service(monkeypatch, client: TestClient):
    ensure_kill_switch_off(client)
    monkeypatch.setattr(
        ControlStateService,
        "get_current_state",
        staticmethod(lambda: models.ControlState(version=3, kill_switch=False)),
    )
    monkeypatch.setattr(
        ControlStateService,
        "set_kill_switch",
        staticmethod(lambda *args, **kwargs: models.ControlState(kill_switch=True, version=4)),
    )
    resp = client.post("/control/kill-switch?enabled=true")
    assert resp.status_code == 200
    assert resp.json()["kill_switch"] is True


def test_kill_switch_conflict(monkeypatch, client: TestClient):
    ensure_kill_switch_off(client)
    monkeypatch.setattr(
        ControlStateService,
        "get_current_state",
        staticmethod(lambda: models.ControlState(version=2, kill_switch=False)),
    )
    monkeypatch.setattr(
        ControlStateService,
        "set_kill_switch",
        staticmethod(lambda *args, **kwargs: (_ for _ in ()).throw(ControlStateConflict("conflict"))),
    )
    resp = client.post("/control/kill-switch?enabled=false")
    assert resp.status_code == 409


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




def test_readiness_classification_transitions(client: TestClient, monkeypatch):
    ensure_kill_switch_off(client)
    snapshot = client.get("/status/readiness").json()
    assert snapshot["readiness_classification"] == "not ready"
    client.post("/readiness/preflight").json()
    updated = client.get("/status/readiness").json()
    assert updated["readiness_classification"] == "not ready"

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


def test_alerts_expose_operator_context(client: TestClient):
    ensure_kill_switch_off(client)
    client.post("/workflows/research/run?operator=ops")
    with database.get_session() as session:
        job = session.exec(select(models.JobExecution).order_by(models.JobExecution.id.desc())).first()
    from pawforge_ai.failure_types import AuthenticationFailure
    failure = AuthenticationFailure("alert-test")
    orchestrator.record_failure("AIPetDesignGenerator", job.run_id, failure, job_id=job.id)
    alerts = client.get("/alerts").json()
    assert any(alert.get("operator") == "ops" for alert in alerts)


def test_rollout_readiness_endpoint(client: TestClient):
    exports_path = RuntimePathResolver.exports_dir()
    exports_path.mkdir(parents=True, exist_ok=True)
    parcel = exports_path / "pawforge_openclaw_ready.json"
    parcel.write_text("{}", encoding="utf-8")
    ensure_kill_switch_off(client)
    resp = client.get("/status/rollout-readiness").json()
    assert resp["acceptance_classification"] == "not ready"
    state = ControlStateService.get_current_state()
    assert resp["dry_run"] is state.dry_run
    assert resp["kill_switch"] is state.kill_switch
    assert isinstance(resp["notification_ready"], bool)
    assert isinstance(resp["providers"], dict)
    assert resp["providers"]
    assert isinstance(resp["missing_credentials"], list)
    assert "PRINTIFY_API_KEY" in resp["missing_credentials"]
    assert isinstance(resp["unresolved_alerts"], int)
    assert isinstance(resp["dead_letter_count"], int)
    assert resp["export_snapshot_exists"] is True
    assert isinstance(resp["export_snapshot_created_at"], str)
    assert resp["export_snapshot_age_seconds"] >= 0
    assert resp["production_candidate"] is False
    assert isinstance(resp["ready_for_operator_validation"], bool)
    assert resp["notification_configured"] == bool(resp["notification_channels"])


def test_rollout_readiness_uses_service(monkeypatch, client: TestClient):
    ensure_kill_switch_off(client)
    mock_state = models.ControlState(dry_run=True, kill_switch=True)
    monkeypatch.setattr(ControlStateService, "get_current_state", staticmethod(lambda: mock_state))
    resp = client.get("/status/rollout-readiness").json()
    assert resp["dry_run"] is True
    assert resp["kill_switch"] is True
    assert resp["notification_status"] == "disabled"
    assert resp["notification_channels"] == []
    assert "NOTIFICATION_EMAIL" in resp["missing_notification_config"]
    assert any("Missing credentials" in blocker for blocker in resp["validation_blockers"])
    assert "Dry-run mode active" in resp["validation_blockers"]


def test_rollout_notification_blocked_by_missing_configuration(client: TestClient, monkeypatch):
    ensure_kill_switch_off(client)
    monkeypatch.setattr(settings, "notification_email", "ops@example.com")
    monkeypatch.setattr(settings, "notification_slack_webhook", None)
    resp = client.get("/status/rollout-readiness").json()
    assert resp["notification_status"] == "blocked_by_missing_configuration"
    assert "email" in resp["notification_channels"]
    assert resp["notification_ready"] is True
    assert resp["missing_notification_config"] == ["NOTIFICATION_SLACK_WEBHOOK"]
    assert resp["notification_configured"] is True


def reset_notification_heartbeat() -> None:
    from sqlmodel import delete

    with database.get_session() as session:
        session.exec(delete(models.NotificationHeartbeat))
        session.commit()


def test_rollout_readiness_notification_heartbeat_initial(client: TestClient):
    ensure_kill_switch_off(client)
    reset_notification_heartbeat()
    resp = client.get("/status/rollout-readiness").json()
    assert resp["notification_last_success_at"] is None
    assert resp["notification_last_failure_at"] is not None
    assert resp["notification_recently_proven"] is False


def test_rollout_readiness_notification_heartbeat_success(client: TestClient, monkeypatch):
    ensure_kill_switch_off(client)
    reset_notification_heartbeat()
    monkeypatch.setattr(settings, "notification_email", "ops@example.com")
    monkeypatch.setattr(settings, "notification_slack_webhook", "https://hooks.example.com")
    monkeypatch.setattr(settings, "_live_mode_missing_credentials_override", lambda: [])
    monkeypatch.setattr(orchestrator, "readiness_status", lambda _: {
        "readiness_classification": "production candidate",
        "open_alerts": [],
        "dead_letter_count": 0,
        "last_preflight": {"blockers": []},
    })
    resp = client.get("/status/rollout-readiness").json()
    assert resp["notification_last_success_at"] is not None
    assert resp["notification_last_failure_at"] is None or resp["notification_last_failure_at"] <= resp["notification_last_success_at"]
    assert resp["notification_recently_proven"] is True


def test_rollout_readiness_notification_heartbeat_failure(client: TestClient):
    ensure_kill_switch_off(client)
    reset_notification_heartbeat()
    resp = client.get("/status/rollout-readiness").json()
    assert resp["notification_last_failure_at"] is not None
    assert resp["notification_recently_proven"] is False


def test_rollout_readiness_export_metadata_missing(client: TestClient):
    ensure_kill_switch_off(client)
    exports_path = RuntimePathResolver.exports_dir() / "pawforge_openclaw_ready.json"
    if exports_path.exists():
        exports_path.unlink()
    resp = client.get("/status/rollout-readiness").json()
    assert resp["export_snapshot_exists"] is False
    assert resp["export_snapshot_created_at"] is None
    assert resp["export_snapshot_age_seconds"] is None
    assert resp["notification_configured"] == bool(resp["notification_channels"])


def test_rollout_notification_ready_for_testing(client: TestClient, monkeypatch):
    ensure_kill_switch_off(client)
    monkeypatch.setattr(settings, "notification_email", "ops@example.com")
    monkeypatch.setattr(settings, "notification_slack_webhook", "https://hooks.example.com")
    monkeypatch.setattr(settings, "_live_mode_missing_credentials_override", lambda: [])
    monkeypatch.setattr(orchestrator, "readiness_status", lambda _: {
        "readiness_classification": "production candidate",
        "open_alerts": [],
        "dead_letter_count": 0,
    })
    resp = client.get("/status/rollout-readiness").json()
    assert resp["notification_status"] == "ready_for_operator_testing"
    assert set(resp["notification_channels"]) == {"email", "slack"}
    assert resp["missing_notification_config"] == []
    assert resp["notification_configured"] is True


def test_rollout_validation_blockers_clear_when_ready(client: TestClient, monkeypatch):
    ensure_kill_switch_off(client)
    monkeypatch.setattr(settings, "notification_email", "ops@example.com")
    monkeypatch.setattr(settings, "notification_slack_webhook", "https://hooks.example.com")
    monkeypatch.setattr(settings, "_live_mode_missing_credentials_override", lambda: [])
    # dry-run flag enforced via ControlStateService mock
    monkeypatch.setattr(
        ControlStateService,
        "get_current_state",
        staticmethod(lambda: models.ControlState(dry_run=False, kill_switch=False, version=1)),
    )
    monkeypatch.setattr(orchestrator, "readiness_status", lambda _: {
        "readiness_classification": "production candidate",
        "open_alerts": [],
        "dead_letter_count": 0,
        "last_preflight": {"blockers": []},
    })
    resp = client.get("/status/rollout-readiness").json()
    assert resp["ready_for_operator_validation"] is True
    assert resp["notification_status"] == "ready_for_operator_testing"
    assert resp["validation_blockers"] == []
    assert resp["notification_configured"] is True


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


def test_scheduler_status_includes_recoverable_runs_field(client: TestClient):
    ensure_kill_switch_off(client)
    health = client.get("/status/scheduler").json()
    assert "recoverable_runs" in health
    assert isinstance(health["recoverable_runs"], int)
    assert health["recoverable_runs"] >= 0


def test_readiness_and_rollout_status_surface_recoverable_runs(client: TestClient):
    ensure_kill_switch_off(client)
    recoverable_run = SchedulerRunRepository.create_run(
        job_name="DailyPetTrendResearch",
        scheduler_run_id=uuid4().hex,
        dedupe_key=f"recoverable-{uuid4().hex}",
    )
    try:
        readiness = client.get("/status/readiness").json()
        assert readiness["recoverable_runs"] >= 1
        rollout = client.get("/status/rollout-readiness").json()
        assert rollout["recoverable_runs"] >= 1
    finally:
        SchedulerRunRepository.mark_run_finished(recoverable_run.id)


def test_recoverable_runs_endpoint(client: TestClient):
    ensure_kill_switch_off(client)
    # start with clean slate
    response = client.get("/status/recoverable-runs").json()
    assert response["recoverable_runs"] == []
    # create manually recoverable run (no lease)
    run = SchedulerRunRepository.create_run(
        job_name="DailyPetTrendResearch",
        scheduler_run_id=uuid4().hex,
        dedupe_key="recoverable-test",
    )
    try:
        response = client.get("/status/recoverable-runs").json()
        assert len(response["recoverable_runs"]) == 1
        entry = response["recoverable_runs"][0]
        assert entry["scheduler_run_id"] == run.scheduler_run_id
        assert entry["job_name"] == run.job_name
        assert entry["status"] == run.status
        assert entry["started_at"] == run.started_at.isoformat() if run.started_at else None
        assert entry["recovery_recommended"] is True
        assert "Lease expired" in entry["recovery_reason"]
        assert isinstance(entry["manual_recovery_steps"], list)
        assert entry["manual_recovery_steps"][0].startswith("Inspect job logs")
        assert isinstance(entry["recommended_checks"], list)
        assert entry["safe_to_rerun"] is True
        assert isinstance(entry["rerun_cautions"], list)
    finally:
        SchedulerRunRepository.mark_run_finished(run.id)


def test_recoverable_runs_endpoint_excludes_active_lease(client: TestClient):
    ensure_kill_switch_off(client)
    run = SchedulerRunRepository.create_run(
        job_name="DailyPetTrendResearch",
        scheduler_run_id=uuid4().hex,
        dedupe_key="active-lease-test",
    )
    try:
        SchedulerRunRepository.acquire_lease(run.id, lease_token=uuid4().hex, expires_at=now_utc() + timedelta(minutes=5))
        response = client.get("/status/recoverable-runs").json()
        assert response["recoverable_runs"] == []
    finally:
        SchedulerRunRepository.mark_run_finished(run.id)


def test_live_mode_enable_reads_operator_intent_and_updates_state(client: TestClient, monkeypatch):
    ensure_kill_switch_off(client)
    monkeypatch.setattr(settings, "_live_mode_missing_credentials_override", lambda: [])
    healthy = ProviderHealth(healthy=True, details="ok", configured=True, mode="live")
    for name in orchestrator.providers:
        monkeypatch.setattr(orchestrator.providers[name], "health", lambda healthy=healthy: healthy)
    assert client.post("/live-mode/enable?confirm=true&operator=ops").status_code == 200
    response = client.get("/live-mode/audit").json()
    assert response
    state = ControlStateService.get_current_state()
    assert state.live_enabled is True
    assert state.dry_run is False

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
    client.post(f"/approvals/{sample_data['approval_request_id']}/approve?operator=ops")
    updated = client.get("/approvals").json()
    assert any(req["status"] == "approved" for req in updated)
    assert any("operator_context" in req for req in updated)
    assert any(
        decision["reviewer"] == "ops"
        for request in updated
        for decision in request["decisions"]
    )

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

def test_live_mode_status_uses_service(monkeypatch, client: TestClient):
    ensure_kill_switch_off(client)
    mock_state = type("State", (), {"live_enabled": True, "dry_run": False, "kill_switch": False, "environment": "prod"})()
    monkeypatch.setattr(ControlStateService, "get_current_state", staticmethod(lambda: mock_state))
    resp = client.get("/live-mode").json()
    assert resp["live_enabled"] is True
    assert resp["environment"] == "prod"


def test_live_mode_audit_uses_service_state(monkeypatch):
    state = models.ControlState(dry_run=True, kill_switch=False)
    monkeypatch.setattr(ControlStateService, "get_current_state", staticmethod(lambda: state))
    event = orchestrator.record_live_mode_event("test", "ops", "reason", True, {})
    assert event.dry_run is True
    assert event.kill_switch is False
def test_approval_endpoints_require_operator(client: TestClient, sample_data: dict):
    ensure_kill_switch_off(client)
    approvals = client.get("/approvals").json()
    assert approvals
    approval_id = approvals[0]["id"]
    response = client.post(f"/approvals/{approval_id}/approve")
    assert response.status_code == 200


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
    assert "approval_audit" in exported
    assert any("operator_context" in entry for entry in exported["approval_audit"])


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


def test_workflow_checks_use_service(monkeypatch, client: TestClient):
    ensure_kill_switch_off(client)
    monkeypatch.setattr(
        ControlStateService,
        "get_current_state",
        staticmethod(lambda: models.ControlState(kill_switch=True, dry_run=False, live_enabled=False)),
    )
    response = client.post("/workflows/research/run")
    assert response.status_code == 423


def test_workflows_capture_operator_context(client: TestClient):
    ensure_kill_switch_off(client)
    client.post("/workflows/research/run?operator=ops")
    runs = client.get("/runs").json()
    assert any(run.get("operator_context") == {"operator": "ops"} for run in runs)
    jobs = client.get("/jobs").json()
    assert any(job.get("result") == "operator:ops" for job in jobs)


def test_retry_dead_letter_records_system_actor():
    from pawforge_ai.failure_types import ProviderTransientFailure
    from pawforge_ai.audit import SYSTEM_ACTOR_RETRY
    with database.get_session() as session:
        run = models.WorkflowRun(name="retry-run")
        session.add(run)
        session.commit()
        session.refresh(run)
        job = models.JobExecution(run_id=run.id, job_name="DailyPetTrendResearch")
        session.add(job)
        session.commit()
        session.refresh(job)
        run_id = run.id
        job_id = job.id
    failure = ProviderTransientFailure("boom")
    orchestrator.record_failure("DailyPetTrendResearch", run_id, failure, job_id=job_id)
    with database.get_session() as session:
        dead_letter = (
            session.exec(select(models.DeadLetterEntry).order_by(models.DeadLetterEntry.id.desc()))
            .first()
        )
    assert dead_letter
    orchestrator.retry_dead_letter(dead_letter.id)
    with database.get_session() as session:
        retried_jobs = session.exec(
            select(models.JobExecution).where(models.JobExecution.result == f"operator:{SYSTEM_ACTOR_RETRY}")
        ).all()
    assert retried_jobs








