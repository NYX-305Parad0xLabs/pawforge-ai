from __future__ import annotations

from typing import Any, List

import logging
import structlog
from structlog.stdlib import LoggerFactory

from pawforge_ai.config import settings


def configure_structlog() -> structlog.BoundLogger:
    timestamper = structlog.processors.TimeStamper(fmt="iso")
    processors: List[Any] = [
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        timestamper,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer(),
    ]
    structlog.configure(
        processors=processors,
        context_class=dict,
        logger_factory=LoggerFactory(),
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        cache_logger_on_first_use=True,
    )
    logger = structlog.get_logger("pawforge_ai")
    logger = logger.bind(environment=settings.environment.value, dry_run=settings.global_dry_run)
    return logger
