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


class ShopifyAdapter(ProviderAdapter):
    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self.store_url = (config.endpoint or config.credentials.get("store_url", "")).rstrip("/")
        self.api_version = config.credentials.get("api_version")
        self.access_token = config.credentials.get("access_token")
        self._client: Optional[httpx.Client] = None

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            timeout = httpx.Timeout(self.config.timeout)
            self._client = httpx.Client(timeout=timeout)
        return self._client

    def _headers(self) -> Dict[str, str]:
        return {
            "Content-Type": "application/json",
            "X-Shopify-Access-Token": self.access_token or "",
        }

    def _graphql_url(self) -> str:
        version = self.api_version or "2024-10"
        return f"{self.store_url}/admin/api/{version}/graphql.json"

    def health(self) -> ProviderHealth:
        configured = bool(self.store_url and self.access_token)
        if not configured:
            missing = []
            if not self.store_url:
                missing.append("SHOPIFY_STORE_URL")
            if not self.access_token:
                missing.append("SHOPIFY_ADMIN_TOKEN")
            return ProviderHealth(
                healthy=False,
                details=f"Missing Shopify config ({', '.join(missing)})",
                configured=False,
                mode="dry-run",
                missing_requirements=missing,
            )
        if self.dry_run():
            return ProviderHealth(
                healthy=True,
                details="Dry-run mode - skip GraphQL ping",
                configured=True,
                mode="dry-run",
            )
        try:
            url = f"{self.store_url}/admin/api/{self.api_version or '2024-10'}/shop.json"
            resp = self.client.get(url, headers=self._headers())
            resp.raise_for_status()
            return ProviderHealth(
                healthy=True,
                details="Shopify shop info reachable",
                configured=True,
                mode="live",
            )
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 401:
                return ProviderHealth(
                    healthy=False,
                    details="Shopify authentication failed",
                    configured=True,
                    mode="live",
                )
            if status == 403:
                return ProviderHealth(
                    healthy=False,
                    details="Shopify access denied",
                    configured=True,
                    mode="live",
                )
            if status == 429:
                return ProviderHealth(
                    healthy=False,
                    details="Shopify rate limited",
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
            return {"status": "dry_run", "provider": "Shopify"}
        if not self.store_url:
            raise ValidationFailure("Shopify store URL required")
        if not self.access_token:
            raise AuthenticationFailure("Shopify admin token required")
        mutation = """
            mutation productCreate($input: ProductInput!) {
                productCreate(input: $input) {
                    product {
                        id
                    }
                    userErrors {
                        field
                        message
                    }
                }
            }
        """
        variables = {
            "input": {
                "title": payload.get("title", "PawForge product"),
                "bodyHtml": payload.get("description", ""),
                "tags": payload.get("tags", []),
                "vendor": payload.get("vendor") or "PawForge AI",
                "productType": payload.get("product_type", "Pet Merch"),
            }
        }
        try:
            response = self.client.post(
                self._graphql_url(),
                headers=self._headers(),
                json={"query": mutation, "variables": variables},
            )
            response.raise_for_status()
            body = response.json()
            errors = body.get("data", {}).get("productCreate", {}).get("userErrors", [])
            if errors:
                raise ProviderPermanentFailure("Shopify GraphQL error", details=str(errors))
            product_data = body.get("data", {}).get("productCreate", {}).get("product", {})
            product_id = product_data.get("id")
            return {"status": "created", "product_id": product_id}
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            message = exc.response.text
            if status == 401:
                raise AuthenticationFailure("Shopify unauthorized", details=message)
            if status == 403:
                raise AuthorizationFailure("Shopify access denied", details=message)
            if status == 429:
                raise ProviderRateLimitFailure("Shopify rate limit", details=message)
            if status >= 500:
                raise ProviderTransientFailure("Shopify backend error", details=message)
            raise ProviderPermanentFailure("Shopify rejected post", details=message)
        except httpx.HTTPError as exc:
            raise ProviderTransientFailure("Shopify transport failure", details=str(exc))
