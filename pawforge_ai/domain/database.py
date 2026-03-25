from __future__ import annotations

import os
from threading import Lock
from typing import Iterator

from sqlmodel import SQLModel, Session, create_engine

from pawforge_ai.domain import models

DATABASE_URL = os.environ.get("PAWFORGE_DATABASE_URL", "sqlite:///./pawforge_ai.sqlite3")
_engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
)
engine = _engine
_init_lock = Lock()
_initialized = False


def init_db() -> None:
    global _initialized
    with _init_lock:
        if _initialized:
            return
        SQLModel.metadata.create_all(_engine)
        _initialized = True


def get_session(**kwargs) -> Iterator[Session]:
    return Session(_engine, **kwargs)


def reset_db() -> None:
    global _initialized
    with _init_lock:
        SQLModel.metadata.drop_all(_engine)
        SQLModel.metadata.create_all(_engine)
        _initialized = True


__all__ = ["engine", "init_db", "get_session", "reset_db"]
