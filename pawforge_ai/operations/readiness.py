from __future__ import annotations

from typing import Any, Dict, List, Sequence

from sqlmodel import select

from pawforge_ai.alerting import AlertManager
from pawforge_ai.config import settings
from pawforge_ai.control import control_state
from pawforge_ai.domain import database, models
from pawforge_ai.providers.interfaces import ProviderAdapter, ProviderHealth
from pawforge_ai.utils.time import now_utc


class ReadinessManager:
    def __init__(self, providers: Dict[str, ProviderAdapter], alert_manager: AlertManager):
        self.providers = providers
        self.alert_manager = alert_manager
        self.last_preflight: Dict[str, Any] | None = None

    def _gather_provider_health(self, live_check: bool) -> Dict[str, ProviderHealth]:
        provider_details: Dict[str, ProviderHealth] = {}
        for name, adapter in self.providers.items():
            previous_mode = adapter.config.dry_run
            if live_check:
                adapter.config.dry_run = False
            health = adapter.health()
            provider_details[name] = health
            if live_check:
                adapter.config.dry_run = previous_mode
        return provider_details

    def run_preflight(self, scheduler_health: Dict[str, Any]) -> Dict[str, Any]:
        blockers: List[str] = []
        provider_details = self._gather_provider_health(live_check=True)
        missing = settings.live_mode_missing_credentials()
        if missing:
            blockers.append(f"Missing credentials: {', '.join(missing)}")
        for name, health in provider_details.items():
            if not health.healthy:
                blockers.append(f"{name} health issue: {health.details}")
            if not health.configured:
                blockers.append(f"{name} not configured for live mode")
        if settings.scheduler_enabled and not scheduler_health.get("running", False):
            blockers.append("Scheduler is not running")
        if control_state.kill_switch:
            blockers.append("Kill switch is engaged")
        healthy = len(blockers) == 0
        with database.get_session() as session:
            failures = session.exec(select(models.FailureEvent)).all()
            dead_letters = session.exec(select(models.DeadLetterEntry)).all()
        result = {
            "healthy": healthy,
            "blockers": blockers,
            "timestamp": now_utc().isoformat(),
            "provider_health": {
                name: health.model_dump()
                for name, health in provider_details.items()
            },
            "scheduler_status": scheduler_health,
            "failure_count": len(failures),
            "dead_letter_count": len(dead_letters),
        }
        if blockers:
            details = "; ".join(blockers)
            self.alert_manager.log(models.AlertSeverity.CRITICAL, "Readiness blockers detected", details=details)
        else:
            self.alert_manager.resolve_readiness_alerts()
        self.last_preflight = result
        return result

    def _readiness_classification(self, pending_alerts: Sequence[models.AlertEvent]) -> str:
        if not self.last_preflight:
            return "not ready"
        if not self.last_preflight.get("healthy"):
            return "not ready"
        if pending_alerts:
            return "pre-production-ready"
        return "production candidate"

    def readiness_snapshot(self, scheduler_health: Dict[str, Any]) -> Dict[str, Any]:
        provider_health = self._gather_provider_health(live_check=False)
        with database.get_session() as session:
            failures = session.exec(select(models.FailureEvent)).all()
            dead_letters = session.exec(select(models.DeadLetterEntry)).all()
        pending_alerts = self.alert_manager.list_alerts(resolved=False)
        return {
            "environment": settings.environment.value,
            "live_enabled": control_state.live_enabled,
            "dry_run": control_state.dry_run,
            "kill_switch": control_state.kill_switch,
            "last_preflight": self.last_preflight,
            "scheduler": scheduler_health,
            "providers": {name: health.model_dump() for name, health in provider_health.items()},
            "failure_count": len(failures),
            "dead_letter_count": len(dead_letters),
            "open_alerts": [alert.model_dump() for alert in pending_alerts],
            "readiness_classification": self._readiness_classification(pending_alerts),
        }
