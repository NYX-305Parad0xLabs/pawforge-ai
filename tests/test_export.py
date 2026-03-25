from pathlib import Path
import json

from pawforge_ai.orchestrator.controller import orchestrator


def test_openclaw_export_contains_agents():
    data = orchestrator.export_openclaw()
    assert "agents" in data
    assert "DailyPetTrendResearch" in data["skills"]


def test_openclaw_export_file_matches_runtime():
    runtime = orchestrator.export_openclaw()
    path = Path("exports/openclaw/pawforge_openclaw_ready.json")
    file_payload = json.loads(path.read_text(encoding="utf-8"))
    assert runtime == file_payload
