from __future__ import annotations

import os

from sqlmodel import Session, SQLModel, create_engine

DATABASE_URL = os.getenv("PAWFORGE_DATABASE_URL", "sqlite:///./data/pawforge.db")
engine = create_engine(DATABASE_URL, echo=False, connect_args={"check_same_thread": False} if "sqlite" in DATABASE_URL else {})


def init_db() -> None:
    SQLModel.metadata.create_all(engine)


def get_session():
    return Session(engine)
