from __future__ import annotations

from enum import Enum
from typing import Optional


class FailureCategory(str, Enum):
    VALIDATION = "validation"
    AUTHENTICATION = "authentication"
    AUTHORIZATION = "authorization"
    PROVIDER_RATE_LIMIT = "provider_rate_limit"
    PROVIDER_TRANSIENT = "provider_transient"
    PROVIDER_PERMANENT = "provider_permanent"
    POLICY_DENIED = "policy_denied"
    DUPLICATE_OPERATION = "duplicate_operation"
    DEPENDENCY_UNAVAILABLE = "dependency_unavailable"
    MANUAL_REVIEW_REQUIRED = "manual_review_required"


class PawForgeFailure(Exception):
    category: FailureCategory = FailureCategory.PROVIDER_TRANSIENT
    retryable: bool = True

    def __init__(
        self,
        message: str,
        details: Optional[str] = None,
        operator_hint: Optional[str] = None,
        remediation: Optional[str] = None,
    ):
        super().__init__(message)
        self.details = details
        self.operator_hint = operator_hint
        self.remediation = remediation


class ValidationFailure(PawForgeFailure):
    category = FailureCategory.VALIDATION
    retryable = False


class AuthenticationFailure(PawForgeFailure):
    category = FailureCategory.AUTHENTICATION
    retryable = False


class AuthorizationFailure(PawForgeFailure):
    category = FailureCategory.AUTHORIZATION
    retryable = False


class ProviderRateLimitFailure(PawForgeFailure):
    category = FailureCategory.PROVIDER_RATE_LIMIT
    retryable = True


class ProviderTransientFailure(PawForgeFailure):
    category = FailureCategory.PROVIDER_TRANSIENT
    retryable = True


class ProviderPermanentFailure(PawForgeFailure):
    category = FailureCategory.PROVIDER_PERMANENT
    retryable = False


class PolicyDeniedFailure(PawForgeFailure):
    category = FailureCategory.POLICY_DENIED
    retryable = False


class DuplicateOperationFailure(PawForgeFailure):
    category = FailureCategory.DUPLICATE_OPERATION
    retryable = False


class DependencyUnavailableFailure(PawForgeFailure):
    category = FailureCategory.DEPENDENCY_UNAVAILABLE
    retryable = True


class ManualReviewRequiredFailure(PawForgeFailure):
    category = FailureCategory.MANUAL_REVIEW_REQUIRED
    retryable = False


def classify_failure(exception: Exception) -> PawForgeFailure:
    if isinstance(exception, PawForgeFailure):
        return exception
    return ProviderTransientFailure(str(exception))
