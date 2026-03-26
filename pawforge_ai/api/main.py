from __future__ import annotations

from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
import json
from typing import Any, Dict, List

from fastapi import Depends, FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder

from pawforge_ai.config import settings
from pawforge_ai.domain import database, models
from pawforge_ai.logging_config import configure_structlog
from pawforge_ai.orchestrator.controller import orchestrator
from pawforge_ai.scheduler import SchedulerManager
from pawforge_ai.utils.time import now_utc
from sqlmodel import select
from pawforge_ai.repositories.control_state_repository import ControlStateConflict
from pawforge_ai.repositories.scheduler_run_repository import SchedulerRunRepository
from pawforge_ai.services.control_state_service import ControlStateService
from pawforge_ai.utils.runtime_paths import RuntimePathResolver
from pawforge_ai.api.auth import OperatorIdentity, OperatorRole, get_operator_identity

logger = configure_structlog().bind(component="api")

scheduler_manager = SchedulerManager(orchestrator.run_skill, orchestrator.alert_manager)

operator_identity_dependency = partial(get_operator_identity, OperatorRole.operator)
viewer_identity_dependency = partial(get_operator_identity, OperatorRole.viewer)


def _open_export_file(filename: str) -> Dict[str, Any]:
    path = RuntimePathResolver.exports_dir() / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"{filename} missing")
    return json.loads(path.read_text(encoding="utf-8"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()
    if settings.scheduler_enabled:
        scheduler_manager.start()
    yield
    if settings.scheduler_enabled:
        scheduler_manager.shutdown(wait=False)


app = FastAPI(
    title="PawForge AI Control API",
    description="Control plane for the automated PawForge AI workflow.",
    lifespan=lifespan,
)


def _control_action_response(action: str, state: models.ControlState) -> Dict[str, Any]:
    payload = state.model_dump()
    payload['last_updated'] = action + ' @ ' + now_utc().isoformat()
    payload['action'] = action
    return payload


def _resolve_operator_identity(operator_override: str | None, identity: OperatorIdentity) -> str:
    return operator_override or identity.subject


def _log_control_action(action: str, identity: OperatorIdentity, state: models.ControlState, extra: Dict[str, Any] | None = None) -> None:
    log_payload = {
        "action": action,
        "operator": identity.subject,
        "role": identity.role.name,
        "version": state.version,
    }
    if extra:
        log_payload.update(extra)
    logger.info("control.action", **log_payload)

def _ensure_not_paused() -> models.ControlState:
    state = ControlStateService.get_current_state()
    if state.paused:
        raise HTTPException(status_code=409, detail='Control plane paused')
    return state

def _run_skill(skill: str, identity: OperatorIdentity, operator_override: str | None = None) -> Dict[str, Any]:
    state = ControlStateService.get_current_state()
    if state.kill_switch:
        raise HTTPException(status_code=423, detail="Outbound kill switch enabled")
    operator_subject = _resolve_operator_identity(operator_override, identity)
    orchestrator.run_skill(skill, operator=operator_subject)
    status = "dry_run" if state.dry_run and not state.live_enabled else "triggered"
    logger.info(
        "workflow.triggered",
        skill=skill,
        status=status,
        operator=operator_subject,
        role=identity.role.name,
    )
    return {"status": status, "skill": skill}


def _get_entity(model: type[models.SQLModel], entity_id: int) -> Dict[str, Any]:
    with database.get_session() as session:
        entity = session.get(model, entity_id)
    if not entity:
        raise HTTPException(status_code=404, detail=f"{model.__name__} {entity_id} not found")
    return entity.model_dump()


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok", "framework": "FastAPI"}


@app.get("/providers/health")
def providers_health(_: OperatorIdentity = Depends(viewer_identity_dependency)) -> Dict[str, Any]:
    return orchestrator.provider_health()

@app.get("/alerts")
def alerts(resolved: bool | None = None, _: OperatorIdentity = Depends(viewer_identity_dependency)) -> List[Dict[str, Any]]:
    return orchestrator.list_alerts(resolved)

@app.post("/alerts/{alert_id}/resolve")
def resolve_alert(alert_id: int, identity: OperatorIdentity = Depends(operator_identity_dependency)) -> Dict[str, Any]:
    resolved = orchestrator.resolve_alert(alert_id)
    if not resolved:
        logger.warning("alert.resolve.failed", alert_id=alert_id, operator=identity.subject, role=identity.role.name)
        raise HTTPException(status_code=404, detail="Alert not found")
    logger.info("alert.resolve.success", alert_id=alert_id, operator=identity.subject, role=identity.role.name)
    return resolved


@app.get("/alerts/summary")
def alerts_summary(_: OperatorIdentity = Depends(viewer_identity_dependency)) -> Dict[str, Any]:
    return orchestrator.alert_summary()


@app.post("/control/pause")
def pause_control(expected_version: int | None = None, identity: OperatorIdentity = Depends(operator_identity_dependency)) -> Dict[str, Any]:
    current = ControlStateService.get_current_state()
    version = expected_version if expected_version is not None else current.version
    try:
        new_state = ControlStateService.set_paused(True, expected_version=version, actor=identity.subject)
    except ControlStateConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    _log_control_action("pause", identity, new_state)
    return _control_action_response("pause", new_state)


@app.post("/control/resume")
def resume_control(identity: OperatorIdentity = Depends(operator_identity_dependency)) -> Dict[str, Any]:
    current = ControlStateService.get_current_state()
    version = current.version
    try:
        new_state = ControlStateService.set_paused(False, expected_version=version, actor=identity.subject)
    except ControlStateConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    _log_control_action("resume", identity, new_state)
    return _control_action_response("resume", new_state)


@app.post("/control/kill-switch")
def kill_switch(enabled: bool = True, identity: OperatorIdentity = Depends(operator_identity_dependency)) -> Dict[str, Any]:
    current = ControlStateService.get_current_state()
    version = current.version
    try:
        new_state = ControlStateService.set_kill_switch(enabled, expected_version=version, actor=identity.subject)
    except ControlStateConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    _log_control_action("kill_switch", identity, new_state, extra={"enabled": enabled})
    return _control_action_response("kill_switch", new_state)


@app.get("/status/scheduler")
def scheduler_status() -> Dict[str, Any]:
    return scheduler_manager.health()


@app.get("/status/recoverable-runs")
def status_recoverable_runs(_: OperatorIdentity = Depends(viewer_identity_dependency)) -> Dict[str, Any]:
    runs = SchedulerRunRepository.find_manual_recoverable_runs()
    payload = [
        {
            "scheduler_run_id": run.scheduler_run_id,
            "job_name": run.job_name,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "lease_expires_at": run.lease_expires_at.isoformat() if run.lease_expires_at else None,
            "status": run.status,
            "recovery_recommended": True,
            "recovery_reason": "Lease expired without completion; manual review required",
            "manual_recovery_steps": [
                "Inspect job logs and failure events",
                "Validate provider health, throttling, and credentials",
                "Confirm export snapshot/notification readiness before rerun",
                "Trigger the workflow manually with explicit operator context"
            ],
            "recommended_checks": [
                "Scheduler health (recoverable/orphan counts)",
                "Provider health summary from /status/readiness",
                "Latest export_snapshot_age_seconds"
            ],
            "safe_to_rerun": True,
            "rerun_cautions": [
                "Ensure dry_run or kill_switch states are appropriate",
                "Avoid overlapping dedupe keys by waiting for existing run_id cleanup"
            ],
        }
        for run in runs
    ]
    return {"recoverable_runs": payload}


@app.get("/status/readiness")
def readiness_status(_: OperatorIdentity = Depends(viewer_identity_dependency)) -> Dict[str, Any]:
    return orchestrator.readiness_status(scheduler_manager.health())


@app.get("/status/rollout-readiness")
def rollout_readiness_status(_: OperatorIdentity = Depends(viewer_identity_dependency)) -> Dict[str, Any]:
    scheduler_health = scheduler_manager.health()
    payload = orchestrator.rollout_readiness(scheduler_health)
    return jsonable_encoder(payload)


@app.post("/readiness/preflight")
def trigger_preflight() -> Dict[str, Any]:
    return orchestrator.run_preflight(scheduler_manager.health())


@app.get("/live-mode")
def live_mode_status() -> Dict[str, Any]:
    state = ControlStateService.get_current_state()
    return {
        "live_enabled": state.live_enabled,
        "dry_run": state.dry_run,
        "kill_switch": state.kill_switch,
        "environment": state.environment,
    }

@app.get("/live-mode/audit")
def live_mode_audit(limit: int = 5, _: OperatorIdentity = Depends(viewer_identity_dependency)) -> List[Dict[str, Any]]:
    return orchestrator.list_live_mode_events(limit=limit)


@app.post("/live-mode/enable")
def enable_live_mode(
    operator: str | None = None,
    reason: str | None = None,
    confirm: bool = False,
    identity: OperatorIdentity = Depends(operator_identity_dependency),
) -> Dict[str, Any]:
    operator_id = _resolve_operator_identity(operator, identity)
    if not confirm:
        raise HTTPException(status_code=412, detail="Pass `confirm=true` to enable live mode")
    scheduler_status = scheduler_manager.health()
    preflight = orchestrator.run_preflight(scheduler_status)
    success = preflight.get("healthy") is True and not preflight.get("blockers")
    state = ControlStateService.get_current_state()
    if state.kill_switch:
        orchestrator.record_live_mode_event("enable", operator_id, reason, False, preflight)
        logger.warning(
            "live_mode.enable.failed",
            reason="kill_switch",
            operator=operator_id,
            role=identity.role.name,
            kill_switch=True,
        )
        raise HTTPException(status_code=412, detail="Kill switch must be disabled before enabling live mode")
    orchestrator.record_live_mode_event("enable_attempt", operator_id, reason, success, preflight)
    if not success:
        logger.warning(
            "live_mode.enable.failed",
            reason="preflight_blockers",
            operator=operator_id,
            role=identity.role.name,
            blockers=preflight.get("blockers"),
        )
        raise HTTPException(status_code=412, detail={"blockers": preflight.get("blockers")})
    orchestrator.set_provider_live_mode(True)
    live_state = ControlStateService.set_live_enabled(True, expected_version=state.version, actor=operator_id)
    final_state = ControlStateService.set_dry_run(False, expected_version=live_state.version, actor=operator_id)
    logger.info(
        "Live mode enabled",
        preflight=preflight,
        operator=operator_id,
        role=identity.role.name,
    )
    orchestrator.record_live_mode_event("enable", operator_id, reason, True, preflight)
    return {"live_enabled": final_state.live_enabled, "preflight": preflight}


@app.post("/workflows/research/run")
def trigger_research(
    operator: str | None = None,
    identity: OperatorIdentity = Depends(operator_identity_dependency),
) -> Dict[str, Any]:
    _ensure_not_paused()
    return _run_skill("DailyPetTrendResearch", identity, operator_override=operator)


@app.post("/workflows/design/run")
def trigger_design(
    operator: str | None = None,
    identity: OperatorIdentity = Depends(operator_identity_dependency),
) -> Dict[str, Any]:
    _ensure_not_paused()
    return _run_skill("AIPetDesignGenerator", identity, operator_override=operator)


@app.post("/workflows/listing/run")
def trigger_listing(
    operator: str | None = None,
    identity: OperatorIdentity = Depends(operator_identity_dependency),
) -> Dict[str, Any]:
    _ensure_not_paused()
    return _run_skill("PrintifyShopifyAutoLister", identity, operator_override=operator)


@app.post("/workflows/social/run")
def trigger_social(
    operator: str | None = None,
    identity: OperatorIdentity = Depends(operator_identity_dependency),
) -> Dict[str, Any]:
    _ensure_not_paused()
    return _run_skill("MultiPlatformSocialManager", identity, operator_override=operator)


@app.post("/workflows/optimize/run")
def trigger_optimization(
    operator: str | None = None,
    identity: OperatorIdentity = Depends(operator_identity_dependency),
) -> Dict[str, Any]:
    _ensure_not_paused()
    return _run_skill("WeeklyOptimizer", identity, operator_override=operator)


@app.get("/workflows/research")
def list_skills() -> List[str]:
    return list(orchestrator.skills.keys())


@app.get("/ideas")
def ideas() -> List[Dict[str, Any]]:
    return orchestrator.list_product_ideas()


@app.get("/ideas/{idea_id}")
def idea_detail(idea_id: int) -> Dict[str, Any]:
    return _get_entity(models.ProductIdea, idea_id)


@app.get("/assets")
def assets() -> List[Dict[str, Any]]:
    return orchestrator.list_design_assets()


@app.get("/assets/{asset_id}")
def asset_detail(asset_id: int) -> Dict[str, Any]:
    return _get_entity(models.DesignAsset, asset_id)


@app.get("/listings")
def listings() -> List[Dict[str, Any]]:
    with database.get_session() as session:
        listings = session.exec(select(models.ProductListing)).all()
    return [listing.model_dump() for listing in listings]


@app.get("/listings/{listing_id}")
def listing_detail(listing_id: int) -> Dict[str, Any]:
    return _get_entity(models.ProductListing, listing_id)


@app.get("/social/posts")
def social_posts() -> List[Dict[str, Any]]:
    return orchestrator.list_social_posts()


@app.get("/social/posts/{post_id}")
def social_post_detail(post_id: int) -> Dict[str, Any]:
    return _get_entity(models.SocialPost, post_id)


@app.get("/social/queue")
def social_queue() -> List[Dict[str, Any]]:
    with database.get_session() as session:
        queued = session.exec(
            select(models.SocialPost).where(models.SocialPost.status == "queued")
        ).all()
    return [post.model_dump() for post in queued]


@app.get("/approvals")
def approvals(_: OperatorIdentity = Depends(viewer_identity_dependency)) -> List[Dict[str, Any]]:
    with database.get_session() as session:
        requests = session.exec(select(models.ApprovalRequest)).all()
        return orchestrator.list_approval_requests_with_actor()


@app.post("/approvals/{approval_id}/approve")
def approve_request(
    approval_id: int,
    operator: str | None = None,
    identity: OperatorIdentity = Depends(operator_identity_dependency),
) -> Dict[str, Any]:
    with database.get_session() as session:
        request = session.get(models.ApprovalRequest, approval_id)
    if not request:
        raise HTTPException(status_code=404, detail="Approval request missing")
    operator_id = _resolve_operator_identity(operator, identity)
    decision = orchestrator.approval_gate.approve(request.run_id or approval_id, reviewer=operator_id)
    logger.info(
        "approval.request.updated",
        approval_id=approval_id,
        action="approve",
        operator=operator_id,
        role=identity.role.name,
    )
    return decision.model_dump()


@app.post("/approvals/{approval_id}/reject")
def reject_request(
    approval_id: int,
    operator: str | None = None,
    identity: OperatorIdentity = Depends(operator_identity_dependency),
) -> Dict[str, Any]:
    with database.get_session() as session:
        request = session.get(models.ApprovalRequest, approval_id)
    if not request:
        raise HTTPException(status_code=404, detail="Approval request missing")
    operator_id = _resolve_operator_identity(operator, identity)
    decision = orchestrator.approval_gate.reject(request.run_id or approval_id, reviewer=operator_id)
    logger.info(
        "approval.request.updated",
        approval_id=approval_id,
        action="reject",
        operator=operator_id,
        role=identity.role.name,
    )
    return decision.model_dump()


@app.get("/policies/evaluations")
def policy_evaluations() -> List[Dict[str, Any]]:
    with database.get_session() as session:
        policies = session.exec(select(models.RiskPolicy)).all()
    return [policy.model_dump() for policy in policies]


@app.get("/runs")
def runs() -> List[Dict[str, Any]]:
    return orchestrator.list_runs()


@app.get("/runs/{run_id}")
def run_detail(run_id: int) -> Dict[str, Any]:
    return _get_entity(models.WorkflowRun, run_id)


@app.get("/jobs")
def jobs() -> List[Dict[str, Any]]:
    return orchestrator.list_jobs()


@app.get("/jobs/{job_id}")
def job_detail(job_id: int) -> Dict[str, Any]:
    return _get_entity(models.JobExecution, job_id)


@app.get("/failures")
def failures() -> List[Dict[str, Any]]:
    return orchestrator.list_failures()


@app.get("/dead-letter")
def dead_letter(_: OperatorIdentity = Depends(viewer_identity_dependency)) -> List[Dict[str, Any]]:
    return orchestrator.list_dead_letters()


@app.post("/dead-letter/{item_id}/retry")
def retry_dead_letter(item_id: int, identity: OperatorIdentity = Depends(operator_identity_dependency)) -> Dict[str, Any]:
    if not orchestrator.retry_dead_letter(item_id):
        raise HTTPException(status_code=404, detail="Dead letter entry missing")
    logger.info(
        "dead_letter.retry",
        item_id=item_id,
        operator=identity.subject,
        role=identity.role.name,
    )
    return {"status": "retried", "item": item_id}


@app.get("/reports/optimization")
def optimization_reports() -> Dict[str, Any]:
    return orchestrator.latest_weekly_report()


@app.get("/reports/optimization/{report_id}")
def optimization_report_detail(report_id: int) -> Dict[str, Any]:
    return _get_entity(models.WeeklyOptimizationReport, report_id)


@app.get("/exports/openclaw")
def export_openclaw() -> Dict[str, Any]:
    try:
        return _open_export_file("pawforge_openclaw_ready.json")
    except HTTPException:
        return orchestrator.export_openclaw()


@app.post("/exports/openclaw/generate")
def generate_export(identity: OperatorIdentity = Depends(operator_identity_dependency)) -> Dict[str, Any]:
    payload = orchestrator.export_openclaw()
    exports_path = RuntimePathResolver.exports_dir() / "pawforge_openclaw_ready.json"
    exports_path.parent.mkdir(parents=True, exist_ok=True)
    encoded = jsonable_encoder(payload)
    exports_path.write_text(json.dumps(encoded, indent=2), encoding="utf-8")
    logger.info(
        "export.generate",
        operator=identity.subject,
        role=identity.role.name,
        filename=str(exports_path),
    )
    return payload
