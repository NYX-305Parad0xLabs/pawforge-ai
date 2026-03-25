from __future__ import annotations

import json
import traceback
from typing import Any, Dict, List
from pawforge_ai.utils.time import now_utc

from sqlmodel import select

from pawforge_ai.config import settings
from pawforge_ai.control import control_state
from pawforge_ai.domain import database, models
from pawforge_ai.alerting import AlertManager
from pawforge_ai.failure_types import FailureCategory, PawForgeFailure, classify_failure
from pawforge_ai.logging_config import configure_structlog
from pawforge_ai.operations.readiness import ReadinessManager
from pawforge_ai.providers.commerce.printify_adapter import PrintifyAdapter
from pawforge_ai.providers.commerce.shopify_adapter import ShopifyAdapter
from pawforge_ai.providers.interfaces import ProviderConfig
from pawforge_ai.providers.social.instagram_adapter import InstagramAdapter
from pawforge_ai.services.agents import (
    ApprovalGate,
    DesignAgent,
    OptimizationAgent,
    ProductAgent,
    ResearchAgent,
    SocialAgent,
)

logger = configure_structlog()
logger = logger.bind(component="orchestrator")


class Orchestrator:
    def __init__(self):
        database.init_db()
        self.providers = self._build_providers()
        self.alert_manager = AlertManager()
        self.readiness = ReadinessManager(self.providers, self.alert_manager)
        self.research_agent = ResearchAgent()
        self.design_agent = DesignAgent()
        self.product_agent = ProductAgent(
            printify_adapter=self.providers["Printify"],
            shopify_adapter=self.providers["Shopify"],
            settings=settings,
        )
        self.social_agent = SocialAgent(self.providers["Instagram"])
        self.optimization_agent = OptimizationAgent()
        self.approval_gate = ApprovalGate()
        self.skills = {
            "DailyPetTrendResearch": self._skill_research,
            "AIPetDesignGenerator": self._skill_design,
            "PrintifyShopifyAutoLister": self._skill_product,
            "MultiPlatformSocialManager": self._skill_social,
            "WeeklyOptimizer": self._skill_optimization,
            "OneTimeApprovalNotifier": self._skill_approval,
        }

    def _build_providers(self) -> Dict[str, Any]:
        dry_run = settings.global_dry_run or not settings.live_mode_enabled
        return {
            "Printify": PrintifyAdapter(
                ProviderConfig(
                    name="Printify",
                    credentials_ref="printify",
                    dry_run=dry_run,
                    endpoint=settings.printify_endpoint,
                    credentials={
                        "api_key": settings.printify_api_key or "",
                        "shop_id": settings.printify_shop_id or "",
                    },
                )
            ),
            "Shopify": ShopifyAdapter(
                ProviderConfig(
                    name="Shopify",
                    credentials_ref="shopify",
                    dry_run=dry_run,
                    endpoint=settings.shopify_store_url,
                    credentials={
                        "store_url": settings.shopify_store_url or "",
                        "access_token": settings.shopify_admin_token or "",
                        "api_version": settings.shopify_api_version,
                    },
                )
            ),
            "Instagram": InstagramAdapter(
                ProviderConfig(
                    name="Instagram",
                    credentials_ref="instagram",
                    dry_run=dry_run,
                    endpoint=settings.instagram_graph_url,
                    credentials={
                        "user_id": settings.instagram_user_id or "",
                        "access_token": settings.instagram_access_token or "",
                    },
                )
            ),
        }

    def provider_health(self) -> Dict[str, Any]:
        health = {}
        for name, adapter in self.providers.items():
            status = adapter.health()
            health[name] = status.model_dump()
        return health

    def readiness_status(self, scheduler_health: Dict[str, Any]) -> Dict[str, Any]:
        return self.readiness.readiness_snapshot(scheduler_health)

    def run_preflight(self, scheduler_health: Dict[str, Any]) -> Dict[str, Any]:
        return self.readiness.run_preflight(scheduler_health)

    def trigger(self, skill_name: str) -> bool:
        return skill_name in self.skills

    def run_skill(self, skill_name: str) -> None:
        if not self.trigger(skill_name):
            logger.info("Skill %s skipped (unknown)", skill_name)
            return
        skill_fn = self.skills[skill_name]
        run = models.WorkflowRun(name=skill_name)
        run_id: int | None = None
        job_id: int | None = None
        with database.get_session() as session:
            session.add(run)
            session.commit()
            session.refresh(run)
            run_id = run.id
            job = models.JobExecution(run_id=run.id, job_name=skill_name)
            session.add(job)
            session.commit()
            session.refresh(job)
            job_id = job.id
        logger.info("Running skill", skill=skill_name, run_id=run_id)
        try:
            skill_fn()
            run.status = "completed"
        except Exception as exc:  # pragma: no cover
            run.status = "failed"
            failure = classify_failure(exc)
            logger.exception("Skill %s failed", skill_name, exc_info=exc)
            self.record_failure(skill_name, run_id, failure, job_id=job_id)
        finally:
            with database.get_session() as session:
                session.add(run)
                session.commit()

    def list_runs(self) -> List[Dict[str, Any]]:
        with database.get_session() as session:
            runs = session.exec(select(models.WorkflowRun)).all()
        return [run.model_dump() for run in runs]

    def list_jobs(self) -> List[Dict[str, Any]]:
        with database.get_session() as session:
            jobs = session.exec(select(models.JobExecution)).all()
        return [job.model_dump() for job in jobs]

    def list_product_ideas(self) -> List[Dict[str, Any]]:
        with database.get_session() as session:
            ideas = session.exec(select(models.ProductIdea)).all()
        return [idea.model_dump() for idea in ideas]

    def list_design_assets(self) -> List[Dict[str, Any]]:
        with database.get_session() as session:
            assets = session.exec(select(models.DesignAsset)).all()
        return [asset.model_dump() for asset in assets]

    def list_social_posts(self) -> List[Dict[str, Any]]:
        with database.get_session() as session:
            posts = session.exec(select(models.SocialPost)).all()
        return [post.model_dump() for post in posts]

    def latest_weekly_report(self) -> Dict[str, Any]:
        with database.get_session() as session:
            report = session.exec(
                select(models.WeeklyOptimizationReport)
                .order_by(models.WeeklyOptimizationReport.week_of.desc())
            ).first()
        return report.model_dump() if report else {}

    def export_openclaw(self) -> Dict[str, Any]:
        return {
            "agents": list(self.skills.keys()),
            "skills": list(self.skills.keys()),
            "schedules": {
                "DailyPetTrendResearch": "0 8 * * *",
                "WeeklyOptimizer": "0 8 * * SUN",
            },
            "approval_gate": {
                "state": self.approval_gate.state,
                "policy": {
                    "requires_first_approval": True,
                    "auto_approve_confidence": 90,
                },
            },
            "providers": list(self.providers.keys()),
            "provider_health": self.provider_health(),
            "failure_categories": [category.value for category in FailureCategory],
            "idempotent_operations": ["listing_publish"],
            "env_vars": [
                {
                    "name": "GLOBAL_DRY_RUN",
                    "purpose": "Keep workflows in dry-run mode until live enablement happens.",
                },
                {
                    "name": "OUTBOUND_KILL_SWITCH",
                    "purpose": "Block all outbound publishing from the control plane.",
                },
                {
                    "name": "PAWFORGE_LIVE_MODE",
                    "purpose": "Guard flag that gates live provider execution overrides.",
                },
                {
                    "name": "PAWFORGE_DATABASE_URL",
                    "purpose": "Override the default SQLite storage for production databases.",
                },
            ],
        }

    def record_failure(
        self,
        skill_name: str,
        run_id: int,
        failure: PawForgeFailure,
        job_id: int | None = None,
    ) -> models.FailureEvent:
        now = now_utc()
        with database.get_session() as session:
            existing = session.exec(
                select(models.FailureEvent).where(
                    models.FailureEvent.skill_name == skill_name,
                    models.FailureEvent.category == failure.category,
                    models.FailureEvent.message == str(failure),
                )
            ).first()
            stack = traceback.format_exc()
            if existing:
                existing.retryable = failure.retryable
                existing.stack_trace = stack
                existing.operator_hint = failure.operator_hint
                existing.remediation = failure.remediation
                existing.last_seen = now
                existing.occurrence_count += 1
                session.add(existing)
                session.commit()
                session.refresh(existing)
                event = existing
                self._log_repeated_failure_alert(skill_name, existing.occurrence_count)
            else:
                event = models.FailureEvent(
                    run_id=run_id,
                    skill_name=skill_name,
                    category=failure.category,
                    message=str(failure),
                    stack_trace=stack,
                    retryable=failure.retryable,
                    operator_hint=failure.operator_hint,
                    remediation=failure.remediation,
                    first_seen=now,
                    last_seen=now,
                    created_at=now,
                )
                session.add(event)
                session.commit()
                session.refresh(event)
            dead_letter = models.DeadLetterEntry(
                failure_id=event.id,
                skill_name=skill_name,
                run_id=run_id,
                job_id=job_id,
                status="pending",
                failure_category=failure.category,
                retryable=failure.retryable,
                reason=failure.operator_hint or str(failure),
                operator_hint=failure.operator_hint,
                remediation=failure.remediation,
                retry_history=f"created:{now.isoformat()}",
                created_at=now,
            )
            session.add(dead_letter)
            session.commit()
            session.refresh(dead_letter)
        self._alert_dead_letter_growth()
        if failure.category in {
            FailureCategory.AUTHENTICATION,
            FailureCategory.AUTHORIZATION,
            FailureCategory.PROVIDER_PERMANENT,
            FailureCategory.POLICY_DENIED,
            FailureCategory.MANUAL_REVIEW_REQUIRED,
        }:
            self.alert_manager.log(
                models.AlertSeverity.CRITICAL,
                f"{skill_name} failed ({failure.category.value})",
                details=str(failure),
                category=failure.category.value,
                run_id=run_id,
            )
        return event

    def list_failures(self) -> List[Dict[str, Any]]:
        with database.get_session() as session:
            events = session.exec(select(models.FailureEvent)).all()
        return [event.model_dump() for event in events]

    def list_dead_letters(self) -> List[Dict[str, Any]]:
        with database.get_session() as session:
            entries = session.exec(select(models.DeadLetterEntry)).all()
        return [entry.model_dump() for entry in entries]

    def retry_dead_letter(self, item_id: int) -> bool:
        with database.get_session() as session:
            entry = session.get(models.DeadLetterEntry, item_id)
            if not entry or entry.resolved:
                return False
            entry.attempts += 1
            entry.last_attempt = now_utc()
            skill_name = entry.skill_name
            session.add(entry)
            session.commit()
        self.run_skill(skill_name)
        with database.get_session() as session:
            entry = session.get(models.DeadLetterEntry, item_id)
            entry.status = "retried"
            entry.resolved = True
            history = entry.retry_history or ""
            entry.retry_history = f"{history};retried:{now_utc().isoformat()}"
            entry.operator_notes = "retried via API"
            session.add(entry)
            session.commit()
        return True

    def _log_repeated_failure_alert(self, skill_name: str, occurrence_count: int) -> None:
        if occurrence_count <= 1:
            return
        message = f"Repeated failures for {skill_name}"
        if not self.alert_manager.has_open_alert(message, category="failure"):
            self.alert_manager.log(
                models.AlertSeverity.WARNING,
                message,
                details=f"{occurrence_count} occurrences recorded",
                category="failure",
            )

    def _alert_dead_letter_growth(self) -> None:
        threshold = settings.readiness_blocker_threshold
        if threshold <= 0:
            return
        with database.get_session() as session:
            pending = session.exec(
                select(models.DeadLetterEntry).where(models.DeadLetterEntry.resolved == False)
            ).all()
        if len(pending) >= threshold:
            message = "Dead letter queue growth"
            if not self.alert_manager.has_open_alert(message, category="dead_letter"):
                self.alert_manager.log(
                    models.AlertSeverity.WARNING,
                    message,
                    details=f"{len(pending)} pending entries",
                    category="dead_letter",
                )

    def _skill_research(self) -> None:
        ideas = self.research_agent.run()
        self.design_agent.run(ideas)

    def _skill_design(self) -> None:
        with database.get_session() as session:
            ideas = session.exec(select(models.ProductIdea)).all()
        self.design_agent.run(ideas)

    def _skill_product(self) -> None:
        with database.get_session() as session:
            assets = session.exec(select(models.DesignAsset)).all()
        self.product_agent.run(assets)

    def _skill_social(self) -> None:
        with database.get_session() as session:
            listings = session.exec(select(models.ProductListing)).all()
        self.social_agent.run(listings)

    def _skill_optimization(self) -> None:
        self.optimization_agent.run()

    def _skill_approval(self) -> None:
        self.approval_gate.approve(1)



    def set_provider_live_mode(self, live: bool) -> None:
        for adapter in self.providers.values():
            adapter.set_dry_run(not live)

    def list_alerts(self, resolved: bool | None = None) -> List[Dict[str, Any]]:
        return [alert.model_dump() for alert in self.alert_manager.list_alerts(resolved)]

    def resolve_alert(self, alert_id: int) -> Dict[str, Any] | None:
        alert = self.alert_manager.resolve_alert(alert_id)
        return alert.model_dump() if alert else None

    def alert_summary(self) -> Dict[str, Any]:
        return self.alert_manager.summary()

    def record_live_mode_event(
        self,
        action: str,
        operator: str,
        reason: str | None,
        success: bool,
        preflight: Dict[str, Any],
    ) -> models.LiveModeAudit:
        with database.get_session() as session:
            audit = models.LiveModeAudit(
                action=action,
                operator=operator,
                reason=reason,
                success=success,
                preflight_snapshot=json.dumps(preflight),
                blockers="; ".join(preflight.get("blockers", [])),
                dry_run=control_state.dry_run,
                kill_switch=control_state.kill_switch,
            )
            session.add(audit)
            session.commit()
            session.refresh(audit)
        return audit

    def list_live_mode_events(self, limit: int = 5) -> List[Dict[str, Any]]:
        with database.get_session() as session:
            events = (
                session.exec(
                    select(models.LiveModeAudit).order_by(models.LiveModeAudit.timestamp.desc()).limit(limit)
                ).all()
            )
        return [event.model_dump() for event in events]

orchestrator = Orchestrator()


