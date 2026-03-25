from typing import List

from sqlmodel import select

from pawforge_ai.domain import database, models


class RunRepository:
    @staticmethod
    def list_runs() -> List[models.WorkflowRun]:
        with database.get_session() as session:
            return session.exec(select(models.WorkflowRun)).all()
