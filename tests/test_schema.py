from __future__ import annotations

from datetime import datetime, timezone

from pawforge_ai.domain import database, models


def test_list_fields_survive_sqlite_roundtrip():
    with database.get_session() as session:
        idea = models.ProductIdea(
            title="Schema Idea",
            breed="Corgi",
            species="dog",
            design_prompt="Schema prompt",
            social_angle="Schema angle",
            keywords=["corgi", "test"],
            hashtags=["#corgi", "#schema"],
            expected_virality=50.0,
            commercial_intent=65.0,
            confidence=85.0,
            source_notes=["schema test"],
        )
        session.add(idea)
        session.commit()
        session.refresh(idea)
        idea_id = idea.id
        report = models.WeeklyOptimizationReport(
            week_of=datetime.now(timezone.utc),
            winners=["Schema Winner"],
            losers=["Schema Loser"],
        )
        session.add(report)
        session.commit()
        session.refresh(report)
        report_id = report.id
    with database.get_session() as session:
        retrieved = session.get(models.ProductIdea, idea_id)
        assert isinstance(retrieved.keywords, list)
        assert retrieved.keywords == ["corgi", "test"]
        retrieved_report = session.get(models.WeeklyOptimizationReport, report_id)
        assert retrieved_report.winners == ["Schema Winner"]
        assert retrieved_report.losers == ["Schema Loser"]
