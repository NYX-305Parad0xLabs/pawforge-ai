from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable, Dict, List, Optional, Protocol, TYPE_CHECKING

from pydantic import BaseModel, Field


if TYPE_CHECKING:
    import httpx  # noqa: F401


class ProviderConfig(BaseModel):
    name: str
    credentials_ref: str
    dry_run: bool = True
    endpoint: Optional[str] = None
    credentials: Dict[str, str] = Field(default_factory=dict)
    timeout: float = Field(10.0)


class ProviderHealth(BaseModel):
    healthy: bool
    details: str
    configured: bool = False
    mode: str = "dry-run"
    missing_requirements: List[str] = Field(default_factory=list)


class ProviderAdapter(ABC):
    def __init__(self, config: ProviderConfig):
        self.config = config

    @abstractmethod
    def health(self) -> ProviderHealth:
        ...

    @abstractmethod
    def dry_run(self) -> bool:
        ...

    def set_dry_run(self, value: bool) -> None:
        self.config.dry_run = value

    @abstractmethod
    def execute(self, payload: Dict[str, str]) -> Dict[str, str]:
        ...


class RetryPolicy(Protocol):
    def should_retry(self, attempt: int, error: Exception) -> bool:
        ...
