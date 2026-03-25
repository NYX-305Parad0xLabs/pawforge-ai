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


class InstagramAdapter(ProviderAdapter):
    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self.graph_url = config.endpoint or "https://graph.facebook.com"
        self.user_id = config.credentials.get("user_id")
        self.access_token = config.credentials.get("access_token")
        self._client: Optional[httpx.Client] = None

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            timeout = httpx.Timeout(self.config.timeout)
            self._client = httpx.Client(timeout=timeout)
        return self._client

    def _headers(self) -> Dict[str, str]:
        return {"Content-Type": "application/json"}

    def health(self) -> ProviderHealth:
        configured = bool(self.user_id and self.access_token)
        if not configured:
            missing = []
            if not self.user_id:
                missing.append("INSTAGRAM_USER_ID")
            if not self.access_token:
                missing.append("INSTAGRAM_ACCESS_TOKEN")
            return ProviderHealth(
                healthy=False,
                details=f"Missing Instagram config ({', '.join(missing)})",
                configured=False,
                mode="dry-run",
                missing_requirements=missing,
            )
        if self.dry_run():
            return ProviderHealth(
                healthy=True,
                details="Dry-run mode - skipping Graph API call",
                configured=True,
                mode="dry-run",
            )
        try:
            resp = self.client.get(
                f"{self.graph_url}/{self.user_id}",
                params={"access_token": self.access_token, "fields": "id"},
            )
            resp.raise_for_status()
            return ProviderHealth(
                healthy=True,
                details="Instagram account reachable",
                configured=True,
                mode="live",
            )
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 401:
                return ProviderHealth(healthy=False, details="Instagram access token invalid")
            if status == 403:
                return ProviderHealth(healthy=False, details="Instagram permissions denied")
            if status == 429:
                return ProviderHealth(healthy=False, details="Instagram rate limited")
            return ProviderHealth(healthy=False, details=f"HTTP {status}")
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
            return {"status": "dry_run", "provider": "Instagram"}
        if not self.user_id:
            raise ValidationFailure("Instagram user_id required")
        if not self.access_token:
            raise AuthenticationFailure("Instagram access token required")
        image_url = payload.get("image_url")
        caption = payload.get("caption", "")
        if not image_url:
            raise ValidationFailure("image_url required for Instagram media")
        params = {"image_url": image_url, "caption": caption, "access_token": self.access_token}
        try:
            create_resp = self.client.post(f"{self.graph_url}/{self.user_id}/media", params=params)
            create_resp.raise_for_status()
            creation_id = create_resp.json().get("id")
            if not creation_id:
                raise ProviderPermanentFailure("Instagram creation id missing", details=create_resp.text)
            publish_resp = self.client.post(
                f"{self.graph_url}/{self.user_id}/media_publish",
                params={"creation_id": creation_id, "access_token": self.access_token},
            )
            publish_resp.raise_for_status()
            return {"status": "scheduled", "caption": caption}
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            message = exc.response.text
            if status == 401:
                raise AuthenticationFailure("Instagram unauthorized", details=message)
            if status == 403:
                raise AuthorizationFailure("Instagram denied", details=message)
            if status == 429:
                raise ProviderRateLimitFailure("Instagram rate limit", details=message)
            if status >= 500:
                raise ProviderTransientFailure("Instagram backend error", details=message)
            raise ProviderPermanentFailure("Instagram rejected request", details=message)
        except httpx.HTTPError as exc:
            raise ProviderTransientFailure("Instagram transport failure", details=str(exc))
