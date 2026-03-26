from __future__ import annotations

from enum import IntEnum
from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from pawforge_ai.config import settings
from pawforge_ai.logging_config import configure_structlog

logger = configure_structlog().bind(component="api_auth")
security = HTTPBearer(auto_error=False)


class OperatorRole(IntEnum):
    viewer = 10
    operator = 20
    admin = 30


class OperatorIdentity:
    __slots__ = ("role", "subject", "token_mask")

    def __init__(self, role: OperatorRole, subject: str, token_mask: str) -> None:
        self.role = role
        self.subject = subject
        self.token_mask = token_mask


def _mask_token(token: str) -> str:
    if len(token) <= 6:
        return token
    return f"{token[:6]}..."


def get_operator_identity(
    required_role: OperatorRole = OperatorRole.viewer,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> OperatorIdentity:
    if not credentials:
        logger.warning("auth.missing_token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header missing",
        )
    token = credentials.credentials
    descriptor = settings.api_auth_tokens.get(token)
    masked_token = _mask_token(token)
    if not descriptor:
        logger.warning("auth.invalid_token", token=masked_token)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization token",
        )
    role_name = descriptor.get("role", "").lower()
    subject = descriptor.get("subject", role_name or "operator")
    try:
        role = OperatorRole[role_name]
    except KeyError:
        logger.error("auth.invalid_role_config", role=role_name, token=masked_token)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token role configuration",
        )
    if role < required_role:
        logger.warning(
            "auth.insufficient_role",
            provided_role=role.name,
            required_role=required_role.name,
            operator=subject,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient privileges",
        )
    identity = OperatorIdentity(role=role, subject=subject, token_mask=masked_token)
    logger.info("auth.success", role=role.name, subject=subject)
    return identity
