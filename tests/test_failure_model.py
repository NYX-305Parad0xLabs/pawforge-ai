from __future__ import annotations

from pawforge_ai.failure_types import (
    FailureCategory,
    ManualReviewRequiredFailure,
    ProviderTransientFailure,
)
from pawforge_ai.orchestrator.controller import orchestrator


def test_failure_classification_and_dead_letter_roundtrip():
    failure = ManualReviewRequiredFailure("needs human review")
    orchestrator.record_failure("DesignAgent", 99, failure)
    failures = orchestrator.list_failures()
    assert failures
    event = failures[-1]
    assert event["category"] == FailureCategory.MANUAL_REVIEW_REQUIRED.value
    assert event["retryable"] is False

    dead_letters = orchestrator.list_dead_letters()
    assert dead_letters
    entry = dead_letters[-1]
    assert entry["status"] == "pending"
    assert entry["failure_category"] == FailureCategory.MANUAL_REVIEW_REQUIRED.value
    assert entry["retryable"] is False
    assert entry["operator_hint"] is None

    retry_status = orchestrator.retry_dead_letter(entry["id"])
    assert retry_status is True
    updated_entry = orchestrator.list_dead_letters()[-1]
    assert updated_entry["status"] == "retried"


def test_provider_transient_failure_is_retryable():
    orchestrator.record_failure("ProductAgent", 102, ProviderTransientFailure("timeout"))
    event = orchestrator.list_failures()[-1]
    assert event["retryable"] is True


def test_failure_occurrence_and_dead_letter_metadata():
    failure = ProviderTransientFailure(
        "timeout twice",
        operator_hint="check network",
        remediation="retry shortly",
    )
    orchestrator.record_failure("ProductAgent", 200, failure)
    orchestrator.record_failure("ProductAgent", 200, failure)
    event = orchestrator.list_failures()[-1]
    assert event["occurrence_count"] >= 2
    assert event["operator_hint"] == "check network"
    dead_letters = orchestrator.list_dead_letters()
    entry = dead_letters[-1]
    assert entry["reason"] is not None
    assert entry["failure_category"] == FailureCategory.PROVIDER_TRANSIENT.value
    assert entry["retryable"] is True
    assert entry["operator_hint"] == "check network"
    assert entry["remediation"] == "retry shortly"
    assert entry["retry_history"] is not None
    retry = orchestrator.retry_dead_letter(entry["id"])
    assert retry is True
    updated = orchestrator.list_dead_letters()[-1]
    assert "retried:" in updated["retry_history"]
    assert updated["operator_notes"] == "retried via API"
