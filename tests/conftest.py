from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict

import pytest
from fastapi.testclient import TestClient

from pawforge_ai.api.main import app, scheduler_manager
from pawforge_ai.config import settings
from pawforge_ai.domain import database, models
from pawforge_ai.orchestrator.controller import orchestrator
from pawforge_ai.repositories.control_state_repository import ControlStateConflict, ControlStateRepository


@pytest.fixture(autouse=True)
def reset_database():
    scheduler_manager.shutdown(wait=False)
    database.reset_db()
    yield
    database.reset_db()
    scheduler_manager.shutdown(wait=False)


DEFAULT_CONTROL_STATE = {
    "paused": False,
    "kill_switch": True,
    "dry_run": True,
    "live_enabled": False,
}


@pytest.fixture(autouse=True)
def reset_control_state():
    state = ControlStateRepository.create_default_state_if_missing()
    try:
        ControlStateRepository.update_state(
            expected_version=state.version,
            patch=DEFAULT_CONTROL_STATE,
            actor="tests",
        )
    except ControlStateConflict:
        new_state = ControlStateRepository.get_current_state()
        ControlStateRepository.update_state(
            expected_version=new_state.version,
            patch=DEFAULT_CONTROL_STATE,
            actor="tests",
        )
    orchestrator.set_provider_live_mode(False)
    yield


def _token_for_role(role: str) -> str:
    for token, entry in settings.api_auth_tokens.items():
        if entry.get("role") == role:
            return token
    raise RuntimeError(f"Missing API auth token for role {role}")


@pytest.fixture
def client() -> TestClient:
    headers = {"Authorization": f"Bearer {_token_for_role('operator')}"}
    with TestClient(app, headers=headers) as client:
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
