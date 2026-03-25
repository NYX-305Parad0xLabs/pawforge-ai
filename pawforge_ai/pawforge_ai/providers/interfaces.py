from abc import ABC, abstractmethod
from typing import Protocol

from pydantic import BaseModel


class ProviderConfig(BaseModel):
    name: str
    credentials_ref: str
    dry_run: bool = True


class ProviderHealth(BaseModel):
    healthy: bool
    details: str


class ProviderAbort(Exception):
    pass


class ProviderAdapter(ABC):
    def __init__(self, config: ProviderConfig):
        self.config = config

    @abstractmethod
    def health(self) -> ProviderHealth:
        ...

    @abstractmethod
    def dry_run(self) -> bool:
        ...

    @abstractmethod
    def execute(self, payload: dict) -> dict:
        ...


class RetryPolicy(Protocol):
    def should_retry(self, attempt: int, error: Exception) -> bool:
        ...
