from __future__ import annotations

from typing import Dict, List, Optional

from sqlmodel import select

from pawforge_ai.domain import database, models
from pawforge_ai.utils.time import now_utc


class AlertManager:
    def log(
        self,
        severity: models.AlertSeverity,
        message: str,
        details: Optional[str] = None,
        category: Optional[str] = None,
        run_id: Optional[int] = None,
    ) -> models.AlertEvent:
        with database.get_session() as session:
            event = models.AlertEvent(
                severity=severity,
                message=message,
                details=details,
                category=category,
                run_id=run_id,
            )
            session.add(event)
            session.commit()
            session.refresh(event)
        return event

    def list_alerts(self, resolved: Optional[bool] = None) -> List[models.AlertEvent]:
        with database.get_session() as session:
            query = select(models.AlertEvent)
            if resolved is not None:
                query = query.where(models.AlertEvent.resolved == resolved)
            results = session.exec(query).all()
        return results

    def resolve_alert(self, alert_id: int, resolved_by: Optional[str] = None) -> models.AlertEvent | None:
        with database.get_session() as session:
            alert = session.get(models.AlertEvent, alert_id)
            if not alert:
                return None
            alert.resolved = True
            alert.resolved_at = now_utc()
            session.add(alert)
            session.commit()
            session.refresh(alert)
        return alert

    def resolve_readiness_alerts(self) -> None:
        with database.get_session() as session:
            query = select(models.AlertEvent).where(
                models.AlertEvent.message.like("Readiness blockers%"),
                models.AlertEvent.resolved == False,
            )
            for alert in session.exec(query).all():
                alert.resolved = True
                alert.resolved_at = now_utc()
                session.add(alert)
            session.commit()

    def has_open_alert(self, message_contains: str, category: Optional[str] = None) -> bool:
        with database.get_session() as session:
            query = select(models.AlertEvent).where(models.AlertEvent.resolved == False)
            if category:
                query = query.where(models.AlertEvent.category == category)
            query = query.where(models.AlertEvent.message.contains(message_contains))
            return session.exec(query).first() is not None

    def summary(self) -> Dict[str, object]:
        with database.get_session() as session:
            alerts = session.exec(select(models.AlertEvent)).all()
        by_severity: Dict[str, int] = {severity.value: 0 for severity in models.AlertSeverity}
        pending = []
        for alert in alerts:
            by_severity[alert.severity.value] += 1
            if not alert.resolved:
                pending.append(alert.model_dump())
        total = len(alerts)
        resolved = sum(1 for alert in alerts if alert.resolved)
        return {"total": total, "resolved": resolved, "pending": pending, "by_severity": by_severity}
