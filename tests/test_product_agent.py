from __future__ import annotations

from sqlmodel import select

from pawforge_ai.config import settings
from pawforge_ai.domain import database, models
from pawforge_ai.providers.interfaces import ProviderAdapter, ProviderConfig, ProviderHealth
from pawforge_ai.services.agents import ProductAgent


class StubAdapter(ProviderAdapter):
    def __init__(self, name: str):
        super().__init__(ProviderConfig(name=name, credentials_ref=f"{name}-stub"))

    def health(self) -> ProviderHealth:
        return ProviderHealth(healthy=True, details="stub health")

    def dry_run(self) -> bool:
        return True

    def execute(self, payload: dict) -> dict:
        return {"status": "stub", "product_id": f"{self.config.name}-id"}


def test_product_agent_listing_idempotency():
    with database.get_session() as session:
        idea = models.ProductIdea(
            title="Idempotent Idea",
            breed="Shiba",
            species="dog",
            design_prompt="Idempotent prompt",
            social_angle="Idempotent angle",
            keywords=["shiba"],
            hashtags=["#shibainu"],
            expected_virality=60.0,
            commercial_intent=70.0,
            confidence=80.0,
            source_notes=["idempotent seed"],
        )
        session.add(idea)
        session.commit()
        session.refresh(idea)
        prompt = models.DesignPrompt(
            idea_id=idea.id,
            provider="openai",
            prompt_text="Prompt text",
        )
        session.add(prompt)
        session.commit()
        session.refresh(prompt)
        asset = models.DesignAsset(
            prompt_id=prompt.id,
            provider="openai",
            asset_path="assets/idempotent.png",
            variant_tags=["shirt"],
        )
        session.add(asset)
        session.commit()
        session.refresh(asset)
    agent = ProductAgent(
        printify_adapter=StubAdapter("Printify"),
        shopify_adapter=StubAdapter("Shopify"),
        settings=settings,
    )
    first = agent.run([asset])
    second = agent.run([asset])
    assert len(first) == 1
    assert len(second) == 1
    with database.get_session() as session:
        listings = session.exec(select(models.ProductListing)).all()
        operations = session.exec(select(models.IdempotentOperation)).all()
        attempts = session.exec(select(models.PublishAttempt)).all()
    assert len(listings) == 1
    assert len(operations) == 1
    assert len(attempts) == 2
