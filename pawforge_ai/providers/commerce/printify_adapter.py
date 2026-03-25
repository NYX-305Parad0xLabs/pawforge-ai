from __future__ import annotations

import httpx
from typing import Dict, Optional

from pawforge_ai.failure_types import (
    AuthenticationFailure,
    AuthorizationFailure,
    ProviderPermanentFailure,
    ProviderRateLimitFailure,
    ProviderTransientFailure,
    ValidationFailure,
)
from pawforge_ai.providers.interfaces import ProviderAdapter, ProviderConfig, ProviderHealth


class PrintifyAdapter(ProviderAdapter):
    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self.base_url = (config.endpoint or "https://api.printify.com/v1").rstrip("/")
        self.api_key = config.credentials.get("api_key")
        self.shop_id = config.credentials.get("shop_id")
        self._client: Optional[httpx.Client] = None

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            timeout = httpx.Timeout(self.config.timeout)
            self._client = httpx.Client(timeout=timeout)
        return self._client

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def health(self) -> ProviderHealth:
        configured = bool(self.api_key and self.shop_id)
        if not configured:
            missing = []
            if not self.api_key:
                missing.append("PRINTIFY_API_KEY")
            if not self.shop_id:
                missing.append("PRINTIFY_SHOP_ID")
            return ProviderHealth(
                healthy=False,
                details=f"Missing Printify config ({', '.join(missing)})",
                configured=False,
                mode="dry-run",
                missing_requirements=missing,
            )
        if self.dry_run():
            return ProviderHealth(
                healthy=True,
                details="Dry-run mode - health assumed",
                configured=True,
                mode="dry-run",
            )
        try:
            resp = self.client.get(f"{self.base_url}/shops.json", headers=self._headers())
            resp.raise_for_status()
            return ProviderHealth(
                healthy=True,
                details="Printify shop info reachable",
                configured=True,
                mode="live",
            )
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 401:
                return ProviderHealth(
                    healthy=False,
                    details="Authentication failed",
                    configured=True,
                    mode="live",
                )
            if status == 403:
                return ProviderHealth(
                    healthy=False,
                    details="Authorization denied",
                    configured=True,
                    mode="live",
                )
            if status == 429:
                return ProviderHealth(
                    healthy=False,
                    details="Rate limit hit",
                    configured=True,
                    mode="live",
                )
            return ProviderHealth(
                healthy=False,
                details=f"HTTP {status}",
                configured=True,
                mode="live",
            )
        except httpx.HTTPError as exc:
            return ProviderHealth(
                healthy=False,
                details=str(exc),
                configured=True,
                mode="live",
            )

    def dry_run(self) -> bool:
        return self.config.dry_run

    def execute(self, payload: Dict[str, str]) -> Dict[str, str]:
        if self.dry_run():
            return {"status": "dry_run", "provider": "Printify"}
        if not self.api_key:
            raise AuthenticationFailure("Missing Printify API key", details="PRINTIFY_API_KEY")
        if not self.shop_id:
            raise ValidationFailure("Printify shop id required", details="PRINTIFY_SHOP_ID")
        blueprint_id = payload.get("blueprint_id")
        if not blueprint_id:
            raise ValidationFailure("blueprint_id required for Printify product creation")
        body = {
            "title": payload.get("title", "PawForge product"),
            "description": payload.get("description", ""),
            "blueprint_id": blueprint_id,
            "print_provider_id": payload.get("print_provider_id"),
            "variants": payload.get("variants", []),
            "tags": payload.get("tags", []),
            "images": payload.get("images", []),
        }
        try:
            response = self.client.post(
                f"{self.base_url}/shops/{self.shop_id}/products.json",
                headers=self._headers(),
                json=body,
            )
            response.raise_for_status()
            data = response.json()
            product_id = str(data.get("id") or data.get("product_id") or data.get("product", {}).get("id"))
            return {"status": "created", "product_id": product_id, "body": body}
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            message = exc.response.text
            if status == 401:
                raise AuthenticationFailure("Printify unauthorized", details=message)
            if status == 403:
                raise AuthorizationFailure("Printify access denied", details=message)
            if status == 429:
                raise ProviderRateLimitFailure("Printify rate limit", details=message)
            if status >= 500:
                raise ProviderTransientFailure("Printify transient server error", details=message)
            raise ProviderPermanentFailure("Printify rejected payload", details=message)
        except httpx.HTTPError as exc:
            raise ProviderTransientFailure("Printify transport failure", details=str(exc))
