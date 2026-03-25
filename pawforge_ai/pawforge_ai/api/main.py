from fastapi import BackgroundTasks, FastAPI
from fastapi.responses import JSONResponse

from pawforge_ai.domain.models import JobExecution, WorkflowRun
from pawforge_ai.orchestrator.controller import orchestrator
from pawforge_ai.scheduler.scheduler import scheduler

app = FastAPI(title="PawForge AI Orchestrator", version="0.1.0")


@app.on_event("startup")
async def startup_event():
    scheduler.start()


@app.on_event("shutdown")
async def shutdown_event():
    scheduler.shutdown(wait=False)


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/health/providers")
def providers_health():
    return {"providers": orchestrator.provider_health()}


@app.post("/trigger/{skill_name}")
def trigger_skill(skill_name: str, background_tasks: BackgroundTasks):
    if not orchestrator.trigger(skill_name):
        return JSONResponse({"error": "Unknown skill"}, status_code=404)
    background_tasks.add_task(orchestrator.run_skill, skill_name)
    return {"status": "scheduled", "skill": skill_name}


@app.post("/approval/{run_id}")
def approve_batch(run_id: int):
    decision = orchestrator.approval_gate.approve(run_id)
    return {"approved": decision.approved, "reviewer": decision.reviewer}


@app.post("/reject/{run_id}")
def reject_batch(run_id: int):
    decision = orchestrator.approval_gate.reject(run_id)
    return {"approved": decision.approved, "reviewer": decision.reviewer}


@app.get("/runs")
def list_runs():
    return orchestrator.list_runs()


@app.get("/jobs")
def list_jobs():
    return orchestrator.list_jobs()


@app.get("/ideas")
def list_ideas():
    return orchestrator.list_product_ideas()


@app.get("/assets")
def list_assets():
    return orchestrator.list_design_assets()


@app.get("/social/queue")
def list_social_queue():
    return orchestrator.list_social_posts()


@app.get("/optimization/report")
def optimization_report():
    return orchestrator.latest_weekly_report()


@app.get("/exports/openclaw")
def openclaw_export():
    return orchestrator.export_openclaw()
