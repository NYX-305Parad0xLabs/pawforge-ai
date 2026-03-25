from pawforge_ai.orchestrator.controller import orchestrator
from pawforge_ai.scheduler import SchedulerManager


def test_scheduler_manager_registers_jobs():
    manager = SchedulerManager(orchestrator.run_skill)
    manager.start()
    status = manager.health()
    assert "daily_research" in status["job_ids"]
    assert "weekly_optimizer" in status["job_ids"]
    manager.shutdown(wait=False)
