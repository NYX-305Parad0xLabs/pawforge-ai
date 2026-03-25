from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import json
from typing import Any, Dict, List

from fastapi import FastAPI, HTTPException

from pawforge_ai.config import settings
from pawforge_ai.control import control_state
from pawforge_ai.domain import database, models
from pawforge_ai.logging_config import configure_structlog
from pawforge_ai.orchestrator.controller import orchestrator
from pawforge_ai.scheduler import SchedulerManager
from sqlmodel import select

logger = configure_structlog().bind(component="api")

scheduler_manager = SchedulerManager(orchestrator.run_skill, orchestrator.alert_manager)


def _open_export_file(filename: str) -> Dict[str, Any]:
    path = Path("exports/openclaw") / filename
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


def _run_skill(skill: str) -> Dict[str, Any]:
    if control_state.kill_switch:
        raise HTTPException(status_code=423, detail="Outbound kill switch enabled")
    orchestrator.run_skill(skill)
    status = (
        "dry_run"
        if control_state.dry_run and not control_state.live_enabled
        else "triggered"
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
def providers_health() -> Dict[str, Any]:
    return orchestrator.provider_health()

@app.get("/alerts")
def alerts(resolved: bool | None = None) -> List[Dict[str, Any]]:
    return orchestrator.list_alerts(resolved)

@app.post("/alerts/{alert_id}/resolve")
def resolve_alert(alert_id: int) -> Dict[str, Any]:
    resolved = orchestrator.resolve_alert(alert_id)
    if not resolved:
        raise HTTPException(status_code=404, detail="Alert not found")
    return resolved


@app.get("/alerts/summary")
def alerts_summary() -> Dict[str, Any]:
    return orchestrator.alert_summary()


@app.post("/control/pause")
def pause_control() -> Dict[str, Any]:
    control_state.paused = True
    return control_state.mark("pause")


@app.post("/control/resume")
def resume_control() -> Dict[str, Any]:
    control_state.paused = False
    return control_state.mark("resume")


@app.post("/control/kill-switch")
def kill_switch(enabled: bool = True) -> Dict[str, Any]:
    control_state.kill_switch = enabled
    if enabled:
        control_state.live_enabled = False
    return control_state.mark("kill_switch")


@app.get("/status/scheduler")
def scheduler_status() -> Dict[str, Any]:
    return scheduler_manager.health()


@app.get("/status/readiness")
def readiness_status() -> Dict[str, Any]:
    return orchestrator.readiness_status(scheduler_manager.health())


@app.post("/readiness/preflight")
def trigger_preflight() -> Dict[str, Any]:
    return orchestrator.run_preflight(scheduler_manager.health())


@app.get("/live-mode")
def live_mode_status() -> Dict[str, Any]:
    return {
        "live_enabled": control_state.live_enabled,
        "dry_run": control_state.dry_run,
        "kill_switch": control_state.kill_switch,
        "environment": settings.environment.value,
    }

@app.get("/live-mode/audit")
def live_mode_audit(limit: int = 5) -> List[Dict[str, Any]]:
    return orchestrator.list_live_mode_events(limit=limit)


@app.post("/live-mode/enable")
def enable_live_mode(
    operator: str | None = None,
    reason: str | None = None,
    confirm: bool = False,
) -> Dict[str, Any]:
    if not confirm:
        raise HTTPException(status_code=412, detail="Pass `confirm=true` to enable live mode")
    if not operator:
        raise HTTPException(status_code=412, detail="Operator identifier required to enable live mode")
    scheduler_status = scheduler_manager.health()
    preflight = orchestrator.run_preflight(scheduler_status)
    success = preflight.get("healthy") is True and not preflight.get("blockers")
    if control_state.kill_switch:
        orchestrator.record_live_mode_event("enable", operator, reason, False, preflight)
        raise HTTPException(status_code=412, detail="Kill switch must be disabled before enabling live mode")
    orchestrator.record_live_mode_event("enable_attempt", operator, reason, success, preflight)
    if not success:
        raise HTTPException(status_code=412, detail={"blockers": preflight.get("blockers")})
    orchestrator.set_provider_live_mode(True)
    control_state.live_enabled = True
    control_state.dry_run = False
    logger.info("Live mode enabled", preflight=preflight, operator=operator)
    orchestrator.record_live_mode_event("enable", operator, reason, True, preflight)
    return {"live_enabled": control_state.live_enabled, "preflight": preflight}


@app.post("/workflows/research/run")
def trigger_research() -> Dict[str, Any]:
    if control_state.paused:
        raise HTTPException(status_code=409, detail="Control plane paused")
    return _run_skill("DailyPetTrendResearch")


@app.post("/workflows/design/run")
def trigger_design() -> Dict[str, Any]:
    if control_state.paused:
        raise HTTPException(status_code=409, detail="Control plane paused")
    return _run_skill("AIPetDesignGenerator")


@app.post("/workflows/listing/run")
def trigger_listing() -> Dict[str, Any]:
    if control_state.paused:
        raise HTTPException(status_code=409, detail="Control plane paused")
    return _run_skill("PrintifyShopifyAutoLister")


@app.post("/workflows/social/run")
def trigger_social() -> Dict[str, Any]:
    if control_state.paused:
        raise HTTPException(status_code=409, detail="Control plane paused")
    return _run_skill("MultiPlatformSocialManager")


@app.post("/workflows/optimize/run")
def trigger_optimization() -> Dict[str, Any]:
    if control_state.paused:
        raise HTTPException(status_code=409, detail="Control plane paused")
    return _run_skill("WeeklyOptimizer")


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
def approvals() -> List[Dict[str, Any]]:
    with database.get_session() as session:
        requests = session.exec(select(models.ApprovalRequest)).all()
        return [
            {
                **request.model_dump(),
                "decisions": [
                    decision.model_dump()
                    for decision in session.exec(
                        select(models.ApprovalDecision).where(
                            models.ApprovalDecision.request_id == request.id
                        )
                    ).all()
                ],
            }
            for request in requests
        ]


@app.post("/approvals/{approval_id}/approve")
def approve_request(approval_id: int) -> Dict[str, Any]:
    with database.get_session() as session:
        request = session.get(models.ApprovalRequest, approval_id)
    if not request:
        raise HTTPException(status_code=404, detail="Approval request missing")
    decision = orchestrator.approval_gate.approve(request.run_id or approval_id)
    return decision.model_dump()


@app.post("/approvals/{approval_id}/reject")
def reject_request(approval_id: int) -> Dict[str, Any]:
    with database.get_session() as session:
        request = session.get(models.ApprovalRequest, approval_id)
    if not request:
        raise HTTPException(status_code=404, detail="Approval request missing")
    decision = orchestrator.approval_gate.reject(request.run_id or approval_id)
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
def dead_letter() -> List[Dict[str, Any]]:
    return orchestrator.list_dead_letters()


@app.post("/dead-letter/{item_id}/retry")
def retry_dead_letter(item_id: int) -> Dict[str, Any]:
    if not orchestrator.retry_dead_letter(item_id):
        raise HTTPException(status_code=404, detail="Dead letter entry missing")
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
def generate_export() -> Dict[str, Any]:
    payload = orchestrator.export_openclaw()
    path = Path("exports/openclaw") / "pawforge_openclaw_ready.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload
