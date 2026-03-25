from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from pawforge_ai.config import RuntimeEnvironment, settings
from pawforge_ai.utils.time import now_utc


class ControlState(BaseModel):
    paused: bool = False
    kill_switch: bool = True
    dry_run: bool = True
    live_enabled: bool = False
    environment: RuntimeEnvironment = RuntimeEnvironment.LOCAL
    last_updated: Optional[str] = None

    def snapshot(self) -> dict:
        return self.dict()

    def mark(self, action: str) -> dict:
        timestamp = now_utc()
        self.last_updated = f"{action} @ {timestamp.isoformat()}"
        return self.snapshot()


control_state = ControlState(
    kill_switch=settings.outbound_kill_switch,
    dry_run=settings.global_dry_run,
    environment=settings.environment,
)
