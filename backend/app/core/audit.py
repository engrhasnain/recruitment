from ..models import AuditEvent


def log(db, actor, action, object_type, object_id, detail="", *, actor_type=None, client_id=None, model="", prompt_version=""):
    """Append-only. Detail text carries record IDs and facts about the action, not contact details."""
    name = actor if isinstance(actor, str) else actor.name
    kind = actor_type or ("system" if isinstance(actor, str) else "person")
    db.add(AuditEvent(actor=name, actor_type=kind, action=action, object_type=object_type, object_id=object_id or 0,
                      client_id=client_id, detail=detail, model=model, prompt_version=prompt_version))
