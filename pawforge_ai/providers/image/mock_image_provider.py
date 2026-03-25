from __future__ import annotations

from typing import Dict

from pawforge_ai.providers.interfaces import ProviderAdapter, ProviderConfig, ProviderHealth


class MockImageProvider(ProviderAdapter):
    def health(self) -> ProviderHealth:
        return ProviderHealth(healthy=True, details="Image generator placeholder")

    def dry_run(self) -> bool:
        return self.config.dry_run

    def execute(self, payload: Dict[str, str]) -> Dict[str, str]:
        return {"status": "generated", "asset": payload.get("idea")}
