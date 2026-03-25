from __future__ import annotations

from typing import Dict

from pawforge_ai.providers.interfaces import ProviderAdapter, ProviderConfig, ProviderHealth


class LocalStorageAdapter(ProviderAdapter):
    def health(self) -> ProviderHealth:
        return ProviderHealth(healthy=True, details="Local storage ready")

    def dry_run(self) -> bool:
        return self.config.dry_run

    def execute(self, payload: Dict[str, str]) -> Dict[str, str]:
        return {"status": "stored", "path": payload.get("path")}
