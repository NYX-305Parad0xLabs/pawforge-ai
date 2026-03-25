from __future__ import annotations

from typing import Dict

from pawforge_ai.providers.interfaces import ProviderAdapter, ProviderConfig, ProviderHealth


class MockTrendProvider(ProviderAdapter):
    def health(self) -> ProviderHealth:
        return ProviderHealth(healthy=True, details="Mock trend feed")

    def dry_run(self) -> bool:
        return self.config.dry_run

    def execute(self, payload: Dict[str, str]) -> Dict[str, str]:
        return {"score": payload.get("term", "unknown"), "trend": "stable"}
