from __future__ import annotations

from datetime import datetime
import json
from enum import Enum as PyEnum
from typing import List, Optional

from sqlalchemy import Column, String, Text
from sqlalchemy.types import TypeDecorator
from sqlmodel import Field, SQLModel

from pawforge_ai.config import settings
from pawforge_ai.failure_types import FailureCategory
from pawforge_ai.utils.time import now_utc


class JSONEncodedList(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return json.dumps(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return []
        return json.loads(value)


class WorkflowRun(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    started_at: datetime = Field(default_factory=now_utc)
    finished_at: Optional[datetime] = None
    status: str = "pending"
    run_metadata: Optional[str] = None


class JobExecution(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: int = Field(foreign_key="workflowrun.id")
    job_name: str
    started_at: datetime = Field(default_factory=now_utc)
    finished_at: Optional[datetime] = None
    result: Optional[str] = None
    errors: Optional[str] = None


class TrendSignal(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    provider: str
    term: str
    score: float
    source_notes: Optional[str] = None
    captured_at: datetime = Field(default_factory=now_utc)


class ProductIdea(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    breed: Optional[str]
    species: str
    design_prompt: str
    social_angle: str
    keywords: List[str] = Field(default_factory=list, sa_column=Column(JSONEncodedList))
    hashtags: List[str] = Field(default_factory=list, sa_column=Column(JSONEncodedList))
    expected_virality: float
    commercial_intent: float
    confidence: float
    source_notes: List[str] = Field(default_factory=list, sa_column=Column(JSONEncodedList))
    created_at: datetime = Field(default_factory=now_utc)


class DesignPrompt(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    idea_id: int = Field(foreign_key="productidea.id")
    provider: str
    prompt_text: str
    mood: Optional[str] = None
    prompt_metadata: Optional[str] = None
    created_at: datetime = Field(default_factory=now_utc)


class DesignAsset(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    prompt_id: int = Field(foreign_key="designprompt.id")
    provider: str
    asset_path: str
    share_link: Optional[str] = None
    model_used: Optional[str] = None
    seed: Optional[str] = None
    variant_tags: List[str] = Field(default_factory=list, sa_column=Column(JSONEncodedList))
    created_at: datetime = Field(default_factory=now_utc)


class MockupAsset(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    asset_id: int = Field(foreign_key="designasset.id")
    mockup_provider: str
    mockup_path: str
    mockup_metadata: Optional[str] = None
    created_at: datetime = Field(default_factory=now_utc)


class ProductListing(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    idea_id: int = Field(foreign_key="productidea.id")
    printify_id: str
    shopify_id: Optional[str] = None
    title: str
    description: str
    tags: List[str] = Field(default_factory=list, sa_column=Column(JSONEncodedList))
    price: float
    margin: float
    status: str = "draft"
    created_at: datetime = Field(default_factory=now_utc)


class ProductVariant(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    listing_id: int = Field(foreign_key="productlisting.id")
    variant_key: str
    size: Optional[str]
    color: Optional[str]
    printify_variant_id: Optional[str] = None


class PublishAttempt(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    listing_id: int = Field(foreign_key="productlisting.id")
    provider: str
    status: str
    response: Optional[str] = None
    started_at: datetime = Field(default_factory=now_utc)
    finished_at: Optional[datetime] = None


class SocialPost(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    idea_id: int = Field(foreign_key="productidea.id")
    provider: str
    format: str
    content: str
    status: str = "queued"
    scheduled_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=now_utc)


class SocialPostVariant(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    post_id: int = Field(foreign_key="socialpost.id")
    asset_id: Optional[int] = Field(foreign_key="designasset.id")
    platform_format: str
    caption: str


class CommunityMessage(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    channel: str
    content: str
    source_id: Optional[str] = None
    received_at: datetime = Field(default_factory=now_utc)


class SuggestedReply(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    message_id: int = Field(foreign_key="communitymessage.id")
    reply_text: str
    assigned_to: Optional[str] = None


class ApprovalRequest(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: Optional[int] = Field(default=None, foreign_key="workflowrun.id")
    job_id: Optional[int] = Field(default=None, foreign_key="jobexecution.id")
    policy_id: Optional[int] = Field(default=None, foreign_key="riskpolicy.id")
    decision_context: Optional[str] = None
    created_by: Optional[str] = None
    payload_summary: str
    status: str = "pending"
    created_at: datetime = Field(default_factory=now_utc)


class ApprovalDecision(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    request_id: int = Field(foreign_key="approvalrequest.id")
    approved: bool
    reviewer: Optional[str] = None
    decision_notes: Optional[str] = None
    decided_at: datetime = Field(default_factory=now_utc)


class WeeklyOptimizationReport(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    week_of: datetime
    winners: List[str] = Field(default_factory=list, sa_column=Column(JSONEncodedList))
    losers: List[str] = Field(default_factory=list, sa_column=Column(JSONEncodedList))
    report_body: Optional[str] = None


class WinningDesignMemory(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    listing_id: int = Field(foreign_key="productlisting.id")
    score: float
    insights: Optional[str] = None
    captured_at: datetime = Field(default_factory=now_utc)


class ProviderCredentialRef(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    provider: str
    reference_key: str
    last_rotated: datetime = Field(default_factory=now_utc)


class RiskPolicy(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    first_run_requires_approval: bool = True
    auto_approve_if_confidence_gte: float = 90.0
    disallowed_content_keywords: List[str] = Field(default_factory=list, sa_column=Column(JSONEncodedList))
    max_daily_listing_count: int = 12
    max_daily_post_count: int = 7


class ConfidenceScore(SQLModel, table=False):
    value: float
    reasoning: Optional[str] = None


class ExperimentRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    hypothesis: str
    created_at: datetime = Field(default_factory=now_utc)
    experiment_metadata: Optional[str] = None




class AlertSeverity(str, PyEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class AlertEvent(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    severity: AlertSeverity
    message: str
    details: Optional[str] = None
    category: Optional[str] = None
    run_id: Optional[int] = Field(default=None, foreign_key="workflowrun.id")
    operator: Optional[str] = None
    created_at: datetime = Field(default_factory=now_utc)
    resolved: bool = False
    resolved_at: Optional[datetime] = None


class LiveModeAudit(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    action: str
    operator: str
    reason: Optional[str] = None
    success: bool = False
    preflight_snapshot: Optional[str] = None
    blockers: Optional[str] = None
    dry_run: bool = False
    kill_switch: bool = False
    timestamp: datetime = Field(default_factory=now_utc)
class FailureEvent(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: Optional[int] = Field(default=None, foreign_key="workflowrun.id")
    skill_name: str
    category: FailureCategory
    message: str
    stack_trace: Optional[str] = None
    retryable: bool = True
    operator_hint: Optional[str] = None
    remediation: Optional[str] = None
    occurrence_count: int = Field(default=1)
    first_seen: datetime = Field(default_factory=now_utc)
    last_seen: datetime = Field(default_factory=now_utc)
    created_at: datetime = Field(default_factory=now_utc)


class DeadLetterEntry(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    failure_id: int = Field(foreign_key="failureevent.id")
    skill_name: str
    run_id: Optional[int] = Field(default=None, foreign_key="workflowrun.id")
    job_id: Optional[int] = Field(default=None, foreign_key="jobexecution.id")
    status: str = "pending"
    failure_category: FailureCategory
    retryable: bool
    reason: Optional[str] = None
    operator_hint: Optional[str] = None
    remediation: Optional[str] = None
    attempts: int = Field(default=0)
    last_attempt: datetime = Field(default_factory=now_utc)
    resolved: bool = False
    operator_notes: Optional[str] = None
    retry_history: Optional[str] = None
    created_at: datetime = Field(default_factory=now_utc)


class IdempotentOperation(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    operation_key: str = Field(sa_column=Column(String, unique=True, nullable=False))
    operation_type: str
    resource_id: Optional[int] = None
    status: str = "completed"
    last_run: datetime = Field(default_factory=now_utc)


class ControlState(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    paused: bool = Field(default=False, nullable=False)
    kill_switch: bool = Field(default=True, nullable=False)
    dry_run: bool = Field(default=True, nullable=False)
    live_enabled: bool = Field(default=False, nullable=False)
    environment: str = Field(default_factory=lambda: settings.environment.value, nullable=False)
    version: int = Field(default=1, nullable=False)
    updated_at: datetime = Field(default_factory=now_utc, nullable=False)
    updated_by: Optional[str] = None


class NotificationHeartbeat(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    last_success_at: Optional[datetime] = None
    last_failure_at: Optional[datetime] = None
    last_updated: datetime = Field(default_factory=now_utc)


class ManualRecoveryConfirmation(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    scheduler_run_id: str
    job_name: str
    operator: Optional[str] = None
    confirmed_at: datetime = Field(default_factory=now_utc)


class SchedulerRunExecution(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    job_name: str
    scheduler_run_id: str
    status: str = "pending"
    triggered_by: str = "scheduler"
    scheduled_for: Optional[datetime] = None
    dedupe_key: Optional[str] = None
    started_at: datetime = Field(default_factory=now_utc)
    finished_at: Optional[datetime] = None
    error_message: Optional[str] = None
    lease_token: Optional[str] = None
    lease_expires_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=now_utc)


class SchedulerRun(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    job_name: str
    run_id: str | None = None
    dedupe_key: str | None = None
    status: str
    triggered_by: str = 'scheduler'
    scheduled_for: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    worker_id: str | None = None
    error_message: str | None = None
    lease_token: str | None = None
    lease_expires_at: datetime | None = None
    created_at: datetime = Field(default_factory=now_utc)
