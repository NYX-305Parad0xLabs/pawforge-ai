from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from sqlmodel import Field, SQLModel


class WorkflowRun(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    started_at: datetime = Field(default_factory=datetime.utcnow)
    finished_at: Optional[datetime] = None
    status: str = "pending"
    metadata: Optional[str] = None


class JobExecution(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: int = Field(foreign_key="workflowrun.id")
    job_name: str
    started_at: datetime = Field(default_factory=datetime.utcnow)
    finished_at: Optional[datetime] = None
    result: Optional[str] = None
    errors: Optional[str] = None


class TrendSignal(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    provider: str
    term: str
    score: float
    source_notes: Optional[str] = None
    captured_at: datetime = Field(default_factory=datetime.utcnow)


class ProductIdea(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    breed: Optional[str]
    species: str
    design_prompt: str
    social_angle: str
    keywords: List[str] = Field(sa_column_kwargs={"type_": "jsonb"})
    hashtags: List[str] = Field(sa_column_kwargs={"type_": "jsonb"})
    expected_virality: float
    commercial_intent: float
    confidence: float
    source_notes: List[str] = Field(sa_column_kwargs={"type_": "jsonb"})
    created_at: datetime = Field(default_factory=datetime.utcnow)


class DesignPrompt(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    idea_id: int = Field(foreign_key="productidea.id")
    provider: str
    prompt_text: str
    mood: Optional[str] = None
    metadata: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class DesignAsset(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    prompt_id: int = Field(foreign_key="designprompt.id")
    provider: str
    asset_path: str
    share_link: Optional[str] = None
    model_used: Optional[str] = None
    seed: Optional[str] = None
    variant_tags: List[str] = Field(sa_column_kwargs={"type_": "jsonb"})
    created_at: datetime = Field(default_factory=datetime.utcnow)


class MockupAsset(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    asset_id: int = Field(foreign_key="designasset.id")
    mockup_provider: str
    mockup_path: str
    metadata: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ProductListing(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    idea_id: int = Field(foreign_key="productidea.id")
    printify_id: str
    shopify_id: Optional[str] = None
    title: str
    description: str
    tags: List[str] = Field(sa_column_kwargs={"type_": "jsonb"})
    price: float
    margin: float
    status: str = "draft"
    created_at: datetime = Field(default_factory=datetime.utcnow)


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
    started_at: datetime = Field(default_factory=datetime.utcnow)
    finished_at: Optional[datetime] = None


class SocialPost(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    idea_id: int = Field(foreign_key="productidea.id")
    provider: str
    format: str
    content: str
    status: str = "queued"
    scheduled_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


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
    received_at: datetime = Field(default_factory=datetime.utcnow)


class SuggestedReply(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    message_id: int = Field(foreign_key="communitymessage.id")
    reply_text: str
    assigned_to: Optional[str] = None


class ApprovalRequest(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    payload_summary: str
    status: str = "pending"
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ApprovalDecision(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    request_id: int = Field(foreign_key="approvalrequest.id")
    approved: bool
    reviewer: Optional[str] = None
    decision_notes: Optional[str] = None
    decided_at: datetime = Field(default_factory=datetime.utcnow)


class WeeklyOptimizationReport(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    week_of: datetime
    winners: List[str] = Field(sa_column_kwargs={"type_": "jsonb"})
    losers: List[str] = Field(sa_column_kwargs={"type_": "jsonb"})
    report_body: Optional[str] = None


class WinningDesignMemory(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    listing_id: int = Field(foreign_key="productlisting.id")
    score: float
    insights: Optional[str] = None
    captured_at: datetime = Field(default_factory=datetime.utcnow)


class ProviderCredentialRef(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    provider: str
    reference_key: str
    last_rotated: datetime = Field(default_factory=datetime.utcnow)


class RiskPolicy(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    first_run_requires_approval: bool = True
    auto_approve_if_confidence_gte: float = 90.0
    disallowed_content_keywords: List[str] = Field(sa_column_kwargs={"type_": "jsonb"})
    max_daily_listing_count: int = 12
    max_daily_post_count: int = 7


class ConfidenceScore(SQLModel, table=False):
    value: float
    reasoning: Optional[str] = None


class ExperimentRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    hypothesis: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: Optional[str] = None
