from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict

import pytest
from fastapi.testclient import TestClient

from pawforge_ai.api.main import app
from pawforge_ai.domain import database, models
from pawforge_ai.control import control_state
from pawforge_ai.orchestrator.controller import orchestrator


@pytest.fixture(autouse=True)
def reset_database():
    database.reset_db()
    yield


DEFAULT_CONTROL_STATE = control_state.model_dump()


@pytest.fixture(autouse=True)
def reset_control_state():
    for key, value in DEFAULT_CONTROL_STATE.items():
        setattr(control_state, key, value)
    orchestrator.set_provider_live_mode(False)
    yield


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as client:
        yield client


@pytest.fixture
def sample_data() -> Dict[str, int]:
    with database.get_session() as session:
        run = models.WorkflowRun(name="seed-run")
        session.add(run)
        session.commit()
        session.refresh(run)
        run_id = run.id
        idea = models.ProductIdea(
            title="Sample Idea",
            breed="Beagle",
            species="dog",
            design_prompt="Sample design prompt",
            social_angle="Sample social narrative",
            keywords=["beagle", "sample"],
            hashtags=["#beagle", "#pawforge"],
            expected_virality=55.0,
            commercial_intent=60.0,
            confidence=80.0,
            source_notes=["seed data"],
        )
        session.add(idea)
        session.commit()
        session.refresh(idea)
        idea_id = idea.id
        prompt = models.DesignPrompt(
            idea_id=idea.id,
            provider="openai",
            prompt_text="Sample prompt",
            prompt_metadata="seed prompt",
        )
        session.add(prompt)
        session.commit()
        session.refresh(prompt)
        asset = models.DesignAsset(
            prompt_id=prompt.id,
            provider="openai",
            asset_path="assets/sample.png",
            variant_tags=["sample"],
        )
        session.add(asset)
        session.commit()
        session.refresh(asset)
        asset_id = asset.id
        listing = models.ProductListing(
            idea_id=idea.id,
            printify_id="printify-sample",
            shopify_id="shopify-sample",
            title="Seed Listing",
            description="Seed description",
            tags=["seed", "merch"],
            price=39.0,
            margin=0.4,
            status="published",
        )
        session.add(listing)
        session.commit()
        session.refresh(listing)
        listing_id = listing.id
        post = models.SocialPost(
            idea_id=idea.id,
            provider="instagram",
            format="static",
            content="Sample post",
            status="queued",
        )
        session.add(post)
        session.commit()
        session.refresh(post)
        social_post_id = post.id
        job = models.JobExecution(
            run_id=run.id,
            job_name="seed-job",
            result="ok",
        )
        session.add(job)
        session.commit()
        session.refresh(job)
        job_id = job.id
        request = models.ApprovalRequest(
            run_id=run.id,
            payload_summary="Need approval",
        )
        session.add(request)
        session.commit()
        session.refresh(request)
        approval_request_id = request.id
        decision = models.ApprovalDecision(
            request_id=request.id,
            approved=False,
            reviewer="tester",
            decision_notes="seed note",
        )
        session.add(decision)
        report = models.WeeklyOptimizationReport(
            week_of=datetime.now(timezone.utc),
            winners=[listing.title],
            losers=[],
            report_body="weekly summary",
        )
        session.add(report)
        policy = models.RiskPolicy(name="default-policy")
        session.add(policy)
        session.commit()
        session.refresh(report)
        report_id = report.id
    return {
        "run_id": run_id,
        "idea_id": idea_id,
        "asset_id": asset_id,
        "listing_id": listing_id,
        "social_post_id": social_post_id,
        "approval_request_id": approval_request_id,
        "job_id": job_id,
        "report_id": report_id,
    }
