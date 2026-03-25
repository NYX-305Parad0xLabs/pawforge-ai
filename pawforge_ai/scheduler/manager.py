from __future__ import annotations

from pawforge_ai.utils.time import now_utc
from typing import Any, Callable, Dict

from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

import structlog

from pawforge_ai.alerting import AlertManager
from pawforge_ai.control import control_state
from pawforge_ai.domain import models

logger = structlog.get_logger("pawforge_ai.scheduler").bind(component="scheduler")


class SchedulerManager:
    def __init__(self, run_skill: Callable[[str], None], alert_manager: AlertManager | None = None):
        self._scheduler = BackgroundScheduler()
        self._scheduler.add_listener(self._listener, EVENT_JOB_EXECUTED | EVENT_JOB_ERROR)
        self._run_skill = run_skill
        self._last_event: Dict[str, Any] = {}
        self._alert_manager = alert_manager
        self._health_alerted = False

    def _listener(self, event: Any) -> None:
        if event.exception:
            self._last_event = {
                "skill": getattr(event.job, "args", [None])[0],
                "status": "error",
                "timestamp": now_utc().isoformat() + "Z",
            }
            logger.error("Scheduled job error", **self._last_event)
            if self._alert_manager:
                self._alert_manager.log(
                    models.AlertSeverity.CRITICAL,
                    "Scheduled job error",
                    details=f"{self._last_event}",
                    category="scheduler",
                    run_id=None,
                )
        else:
            self._last_event = {
                "skill": getattr(event.job, "args", [None])[0],
                "status": "completed",
                "timestamp": now_utc().isoformat() + "Z",
            }
            logger.info("Scheduled job completed", **self._last_event)

    def _run_wrapper(self, skill_name: str) -> None:
        if control_state.kill_switch:
            logger.warning("Kill switch active; skipping scheduled skill", skill=skill_name)
            return
        if control_state.paused:
            logger.info("Scheduler paused; skipping skill", skill=skill_name)
            return
        try:
            self._run_skill(skill_name)
        except Exception as exc:
            logger.exception("Scheduled skill failed", skill=skill_name, error=str(exc))

    def _register_jobs(self) -> None:
        self._scheduler.remove_all_jobs()
        self._scheduler.add_job(
            self._run_wrapper,
            trigger=CronTrigger(hour=8, minute=0),
            args=["DailyPetTrendResearch"],
            id="daily_research",
            max_instances=1,
            replace_existing=True,
        )
        self._scheduler.add_job(
            self._run_wrapper,
            trigger=CronTrigger(day_of_week="sun", hour=8, minute=0),
            args=["WeeklyOptimizer"],
            id="weekly_optimizer",
            max_instances=1,
            replace_existing=True,
        )

    def start(self) -> None:
        if not self._scheduler.running:
            self._register_jobs()
            self._scheduler.start()
            logger.info("Scheduler started")
        else:
            logger.info("Scheduler already running")

    def shutdown(self, wait: bool = True) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=wait)
            logger.info("Scheduler shutdown")

    def refresh_jobs(self) -> None:
        self._register_jobs()
        logger.info("Scheduler jobs refreshed")

    def health(self) -> Dict[str, Any]:
        running = self._scheduler.running
        health = {
            "running": running,
            "job_ids": [job.id for job in self._scheduler.get_jobs()],
            "last_event": self._last_event,
            "paused": control_state.paused,
            "kill_switch": control_state.kill_switch,
        }
        if self._alert_manager:
            if not running and not self._health_alerted:
                self._alert_manager.log(
                    models.AlertSeverity.CRITICAL,
                    "Scheduler unavailable",
                    details="Scheduler is not running",
                    category="scheduler",
                )
                self._health_alerted = True
            elif running and self._health_alerted:
                self._alert_manager.log(
                    models.AlertSeverity.INFO,
                    "Scheduler resumed",
                    details="Scheduler restarted",
                    category="scheduler",
                )
                self._health_alerted = False
        return health
