from __future__ import annotations

from pawforge_ai.utils.time import now_utc
from typing import List

import structlog
from sqlmodel import select

from pawforge_ai.config import settings
from pawforge_ai.control import control_state
from pawforge_ai.domain import database, models
from pawforge_ai.failure_types import PawForgeFailure
from pawforge_ai.providers.interfaces import ProviderAdapter

logger = structlog.get_logger("pawforge_ai.services").bind(component="agents")


class ResearchAgent:
    def run(self) -> List[models.ProductIdea]:
        idea = models.ProductIdea(
            title="Nightscape Breed Hoodie",
            breed="Labrador Retriever",
            species="dog",
            design_prompt="Night skyline with a Labrador and constellations, neon glow, hoodie mockup.",
            social_angle="Pet parent cosmic adventure story",
            keywords=["Labrador", "night", "hoodie"],
            hashtags=["#PetCosmos", "#LabLife"],
            expected_virality=67.0,
            commercial_intent=80.0,
            confidence=74.0,
            source_notes=["Google Trends shows Labradors climbing in winter"],
        )
        with database.get_session() as session:
            session.add(idea)
            session.commit()
            session.refresh(idea)
        logger.info("ResearchAgent produced idea", title=idea.title, idea_id=idea.id)
        return [idea]


class DesignAgent:
    def run(self, ideas: List[models.ProductIdea]) -> List[models.DesignAsset]:
        assets: List[models.DesignAsset] = []
        with database.get_session() as session:
            for idea in ideas:
                prompt = models.DesignPrompt(
                    idea_id=idea.id,
                    provider="openai",
                    prompt_text=idea.design_prompt,
                )
                session.add(prompt)
                session.commit()
                session.refresh(prompt)
                asset = models.DesignAsset(
                    prompt_id=prompt.id,
                    provider="openai",
                    asset_path=f"assets/{idea.id}/design.png",
                    variant_tags=["hoodie", "neon"],
                )
                session.add(asset)
                session.commit()
                session.refresh(asset)
                assets.append(asset)
        logger.info("DesignAgent created assets", count=len(assets))
        return assets


class ProductAgent:
    def __init__(self, printify_adapter: ProviderAdapter, shopify_adapter: ProviderAdapter, settings):
        self.printify_adapter = printify_adapter
        self.shopify_adapter = shopify_adapter
        self.settings = settings
        self.logger = logger.bind(component="ProductAgent")

    def run(self, assets: List[models.DesignAsset]) -> List[models.ProductListing]:
        listings: List[models.ProductListing] = []
        with database.get_session() as session:
            for asset in assets:
                operation_key = f"listing:asset:{asset.id}"
                operation = session.exec(
                    select(models.IdempotentOperation).where(
                        models.IdempotentOperation.operation_key == operation_key
                    )
                ).first()
                if operation and operation.resource_id:
                    existing = session.get(models.ProductListing, operation.resource_id)
                    if existing:
                        listings.append(existing)
                        continue
                prompt = session.get(models.DesignPrompt, asset.prompt_id)
                idea_id = prompt.idea_id if prompt else 0
                title = prompt.prompt_text if prompt else "Auto publish"
                listing = models.ProductListing(
                    idea_id=idea_id,
                    printify_id="printify_stub",
                    shopify_id="shopify_stub",
                    title=f"{title} - auto",
                    description=f"Auto generated product for {title}",
                    tags=["pet", "hoodie"],
                    price=45.0,
                    margin=0.5,
                    status="draft",
                )
                session.add(listing)
                session.commit()
                session.refresh(listing)
                payload = {
                    "title": listing.title,
                    "description": listing.description,
                    "tags": listing.tags,
                    "blueprint_id": self.settings.printify_blueprint_id,
                    "product_type": "Pet Merch",
                    "vendor": "PawForge AI",
                }
                try:
                    printify_result = self._publish_with_attempt(
                        session,
                        listing,
                        "Printify",
                        self.printify_adapter,
                        payload,
                    )
                    listing.printify_id = printify_result.get("product_id", listing.printify_id)
                    shopify_result = self._publish_with_attempt(
                        session,
                        listing,
                        "Shopify",
                        self.shopify_adapter,
                        payload,
                    )
                    listing.shopify_id = shopify_result.get("product_id", listing.shopify_id)
                    listing.status = "published"
                except PawForgeFailure:
                    listing.status = "failed"
                    session.add(listing)
                    session.commit()
                    raise
                finally:
                    session.add(listing)
                    session.commit()
                if operation:
                    operation.resource_id = listing.id
                    operation.last_run = now_utc()
                    session.add(operation)
                else:
                    operation = models.IdempotentOperation(
                        operation_key=operation_key,
                        operation_type="listing_publish",
                        resource_id=listing.id,
                    )
                    session.add(operation)
                session.commit()
                listings.append(listing)
        self.logger.info("ProductAgent published listings", count=len(listings))
        return listings

    def _publish_with_attempt(
        self,
        session,
        listing: models.ProductListing,
        provider_name: str,
        adapter: ProviderAdapter,
        payload: dict,
    ) -> dict:
        attempt = models.PublishAttempt(
            listing_id=listing.id,
            provider=provider_name,
            status="started",
        )
        session.add(attempt)
        session.commit()
        session.refresh(attempt)
        try:
            result = adapter.execute(payload)
            attempt.status = result.get("status", "success")
            attempt.response = str(result)
            attempt.finished_at = now_utc()
            session.add(attempt)
            session.commit()
            return result
        except PawForgeFailure as exc:
            attempt.status = "failed"
            attempt.response = str(exc)
            attempt.finished_at = now_utc()
            session.add(attempt)
            session.commit()
            raise


class SocialAgent:
    def __init__(self, instagram_adapter: ProviderAdapter):
        self.adapter = instagram_adapter
        self.logger = logger.bind(component="SocialAgent")

    def run(self, listings: List[models.ProductListing]) -> List[models.SocialPost]:
        posts: List[models.SocialPost] = []
        with database.get_session() as session:
            for listing in listings:
                post = models.SocialPost(
                    idea_id=listing.idea_id,
                    provider="instagram",
                    format="carousel",
                    content=f"Sharing {listing.title} with pride.",
                    scheduled_at=now_utc(),
                )
                session.add(post)
                session.commit()
                session.refresh(post)
                image_url = f"https://assets.pawforge.ai/{listing.id}.png"
                payload = {
                    "image_url": image_url,
                    "caption": f"{listing.title} is live!",
                }
                try:
                    result = self.adapter.execute({k: v for k, v in payload.items() if v})
                    if result.get("status") != "dry_run":
                        post.status = result.get("status", post.status)
                except PawForgeFailure:
                    post.status = "failed"
                    session.add(post)
                    session.commit()
                    raise
                session.add(post)
                session.commit()
                posts.append(post)
        self.logger.info("SocialAgent queued posts", count=len(posts))
        return posts


class OptimizationAgent:
    def run(self) -> models.WeeklyOptimizationReport:
        with database.get_session() as session:
            winners = session.exec(select(models.ProductListing)).all()
            report = models.WeeklyOptimizationReport(
                week_of=now_utc(),
                winners=[listing.title for listing in winners][:3],
                losers=[],
                report_body="Auto-run weekly review.",
            )
            session.add(report)
            session.commit()
            session.refresh(report)
        logger.info("OptimizationAgent created report", report_id=report.id)
        return report


class ApprovalGate:
    def __init__(self):
        self.state = "required"
        self.last_decision: models.ApprovalDecision | None = None
        self.last_request: models.ApprovalRequest | None = None

    def _ensure_request(
        self,
        run_id: int,
        job_id: int | None = None,
        policy_id: int | None = None,
        context: str | None = None,
        created_by: str | None = None,
    ) -> models.ApprovalRequest:
        with database.get_session() as session:
            request = session.exec(
                select(models.ApprovalRequest).where(models.ApprovalRequest.run_id == run_id)
            ).first()
            if request:
                if job_id:
                    request.job_id = job_id
                if policy_id:
                    request.policy_id = policy_id
                if context:
                    request.decision_context = context
                if created_by:
                    request.created_by = created_by
                session.add(request)
                session.commit()
                session.refresh(request)
                return request
            new_request = models.ApprovalRequest(
                run_id=run_id,
                payload_summary=f"Workflow run {run_id}",
                job_id=job_id,
                policy_id=policy_id,
                decision_context=context,
                created_by=created_by,
            )
            session.add(new_request)
            session.commit()
            session.refresh(new_request)
            return new_request

    def _record_decision(
        self, request: models.ApprovalRequest, approved: bool
    ) -> models.ApprovalDecision:
        decision = models.ApprovalDecision(
            request_id=request.id,
            approved=approved,
            reviewer="system",
        )
        with database.get_session() as session:
            session.add(decision)
            request.status = "approved" if approved else "rejected"
            session.add(request)
            session.commit()
            session.refresh(decision)
            session.refresh(request)
        return decision

    def approve(
        self,
        run_id: int,
        job_id: int | None = None,
        policy_id: int | None = None,
        context: str | None = None,
        created_by: str | None = None,
    ) -> models.ApprovalDecision:
        request = self._ensure_request(
            run_id,
            job_id=job_id,
            policy_id=policy_id,
            context=context,
            created_by=created_by,
        )
        decision = self._record_decision(request, approved=True)
        self.state = "conditional"
        self.last_decision = decision
        self.last_request = request
        return decision

    def reject(
        self,
        run_id: int,
        job_id: int | None = None,
        policy_id: int | None = None,
        context: str | None = None,
        created_by: str | None = None,
    ) -> models.ApprovalDecision:
        request = self._ensure_request(
            run_id,
            job_id=job_id,
            policy_id=policy_id,
            context=context,
            created_by=created_by,
        )
        decision = self._record_decision(request, approved=False)
        self.state = "required"
        self.last_decision = decision
        self.last_request = request
        return decision
