"""ATS adapter. Modules only use these methods, so a real ATS replaces this file and nothing else."""
from typing import Protocol

from ..models import AtsWrite, Candidate, Client, Contact, Job, Placement, Submission, TempOrder, Worker

ENTITIES = {"candidate": Candidate, "client": Client, "contact": Contact, "job": Job, "submission": Submission, "placement": Placement,
            "worker": Worker, "temp_order": TempOrder}


class AtsAdapter(Protocol):
    def read(self, db, entity: str, entity_id: int): ...
    def write(self, db, entity: str, entity_id: int, changes: dict): ...
    def log_activity(self, db, entity: str, entity_id: int, note: str): ...
    def changes_since(self, db, when): ...


class MockAts:
    """Same data shape as a real connector. Writes are recorded so the write-back is visible on screen."""
    name = "Mock ATS"

    def read(self, db, entity, entity_id):
        return db.get(ENTITIES[entity], entity_id)

    def write(self, db, entity, entity_id, changes):
        row = self.read(db, entity, entity_id)
        for k, v in changes.items():
            setattr(row, k, v)
        db.add(AtsWrite(entity=entity, entity_id=entity_id, operation="update",
                        changes={k: (v if isinstance(v, (int, float, bool, list, type(None))) else str(v)) for k, v in changes.items()}))
        return row

    def log_activity(self, db, entity, entity_id, note):
        db.add(AtsWrite(entity=entity, entity_id=entity_id, operation="note", changes={"note": note}))

    def changes_since(self, db, when):
        return db.query(AtsWrite).filter(AtsWrite.at >= when).order_by(AtsWrite.id).all()


ats = MockAts()
