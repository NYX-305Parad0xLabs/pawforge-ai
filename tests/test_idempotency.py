from sqlmodel import select

from pawforge_ai.domain import database, models
from pawforge_ai.orchestrator.controller import orchestrator


def _create_seed_asset() -> int:
    with database.get_session() as session:
        idea = models.ProductIdea(
            title="Idempotent Test",
            breed="Beagle",
            species="dog",
            design_prompt="Idempotent prompt",
            social_angle="Test",
            keywords=["test"],
            hashtags=["#test"],
            expected_virality=50.0,
            commercial_intent=60.0,
            confidence=80.0,
            source_notes=["idempotency"],
        )
        session.add(idea)
        session.commit()
        session.refresh(idea)
        prompt = models.DesignPrompt(
            idea_id=idea.id,
            provider="test",
            prompt_text="prompt",
        )
        session.add(prompt)
        session.commit()
        session.refresh(prompt)
        asset = models.DesignAsset(
            prompt_id=prompt.id,
            provider="test",
            asset_path="/tmp/test.png",
            variant_tags=["test"],
        )
        session.add(asset)
        session.commit()
        session.refresh(asset)
        return asset.id


def test_product_agent_idempotent_runs():
    agent = orchestrator.product_agent
    asset_id = _create_seed_asset()
    with database.get_session() as session:
        asset = session.get(models.DesignAsset, asset_id)
    first_listings = agent.run([asset])
    assert len(first_listings) == 1
    with database.get_session() as session:
        listing = session.exec(select(models.ProductListing)).first()
        first_id = listing.id
        operations_before = session.exec(select(models.IdempotentOperation)).all()
        publish_before = session.exec(select(models.PublishAttempt)).all()
    with database.get_session() as session:
        asset = session.get(models.DesignAsset, asset_id)
    second_listings = agent.run([asset])
    assert len(second_listings) == 1
    with database.get_session() as session:
        operations_after = session.exec(select(models.IdempotentOperation)).all()
        listings = session.exec(select(models.ProductListing)).all()
        publish_after = session.exec(select(models.PublishAttempt)).all()
    assert len(operations_before) == len(operations_after) == 1
    assert len(listings) == 1
    assert listings[0].id == first_id
    assert len(publish_after) == len(publish_before)
