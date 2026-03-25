from __future__ import annotations

import logging
from typing import Any, Dict, List

from pawforge_ai.domain import database, models
from pawforge_ai.services.agents import (
    ApprovalGate,
    DesignAgent,
    OptimizationAgent,
    ProductAgent,
    ResearchAgent,
    SocialAgent,
)
from sqlmodel import select

logger = logging.getLogger("pawforge_ai.orchestrator")


class Orchestrator:
    def __init__(self):
        database.init_db()
        self.research_agent = ResearchAgent()
        self.design_agent = DesignAgent()
        self.product_agent = ProductAgent()
        self.social_agent = SocialAgent()
        self.optimization_agent = OptimizationAgent()
        self.approval_gate = ApprovalGate()
        self.skills = {
            "DailyPetTrendResearch": self._skill_research,
            "AIPetDesignGenerator": self._skill_design,
            "PrintifyShopifyAutoLister": self._skill_product,
            "MultiPlatformSocialManager": self._skill_social,
            "WeeklyOptimizer": self._skill_optimization,
            "OneTimeApprovalNotifier": self._skill_approval,
        }

    def provider_health(self) -> Dict[str, Any]:
        return {"Printify": "healthy", "Shopify": "healthy", "Instagram": "healthy"}

    def trigger(self, skill_name: str) -> bool:
        return skill_name in self.skills

    def run_skill(self, skill_name: str) -> None:
        if not self.trigger(skill_name):
            return
        skill_fn = self.skills[skill_name]
        run = models.WorkflowRun(name=skill_name)
        with database.get_session() as session:
            session.add(run)
            session.commit()
            session.refresh(run)
        logger.info("Running skill %s", skill_name)
        try:
            skill_fn()
            run.status = "completed"
        except Exception as exc:
            run.status = "failed"
            logger.exception("Skill %s failed", skill_name)
        finally:
            with database.get_session() as session:
                session.add(run)
                session.commit()

    def list_runs(self) -> List[Dict[str, Any]]:
        with database.get_session() as session:
            runs = session.exec(select(models.WorkflowRun)).all()
        return [run.dict() for run in runs]

    def list_jobs(self) -> List[Dict[str, Any]]:
        with database.get_session() as session:
            jobs = session.exec(select(models.JobExecution)).all()
        return [job.dict() for job in jobs]

    def list_product_ideas(self) -> List[Dict[str, Any]]:
        with database.get_session() as session:
            ideas = session.exec(select(models.ProductIdea)).all()
        return [idea.dict() for idea in ideas]

    def list_design_assets(self) -> List[Dict[str, Any]]:
        with database.get_session() as session:
            assets = session.exec(select(models.DesignAsset)).all()
        return [asset.dict() for asset in assets]

    def list_social_posts(self) -> List[Dict[str, Any]]:
        with database.get_session() as session:
            posts = session.exec(select(models.SocialPost)).all()
        return [post.dict() for post in posts]

    def latest_weekly_report(self) -> Dict[str, Any]:
        with database.get_session() as session:
            report = session.exec(
                select(models.WeeklyOptimizationReport)
                .order_by(models.WeeklyOptimizationReport.week_of.desc())
            ).first()
        return report.dict() if report else {}

    def export_openclaw(self) -> Dict[str, Any]:
        return {
            "agents": list(self.skills.keys()),
            "skills": list(self.skills.keys()),
            "schedules": {
                "DailyPetTrendResearch": "0 8 * * *",
                "WeeklyOptimizer": "0 8 * * SUN",
            },
            "approval_gate": {"state": self.approval_gate.state},
        }

    def _skill_research(self) -> None:
        ideas = self.research_agent.run()
        self.design_agent.run(ideas)

    def _skill_design(self) -> None:
        with database.get_session() as session:
            ideas = session.exec(select(models.ProductIdea)).all()
        self.design_agent.run(ideas)

    def _skill_product(self) -> None:
        with database.get_session() as session:
            prompts = session.exec(select(models.DesignAsset)).all()
        self.product_agent.run(prompts)

    def _skill_social(self) -> None:
        with database.get_session() as session:
            listings = session.exec(select(models.ProductListing)).all()
        self.social_agent.run(listings)

    def _skill_optimization(self) -> None:
        self.optimization_agent.run()

    def _skill_approval(self) -> None:
        self.approval_gate.approve(1)


orchestrator = Orchestrator()
