"""The approval queue. Nothing reaches a person outside the agency without passing through decide()."""
from collections import Counter

from ..db import now
from ..models import Approval, Message
from ..settings import AGENCY
from . import audit, regions

HANDLERS = {}
ON_REJECT = {}


class Blocked(Exception):
    """A safety rule stopped an approved action. The reason is shown to the user."""


def handler(kind):
    def wrap(fn):
        HANDLERS[kind] = fn
        return fn
    return wrap


def on_reject(kind):
    def wrap(fn):
        ON_REJECT[kind] = fn
        return fn
    return wrap


def create(db, user, *, module, kind, title, channel, region, evidence=(), needs_role="consultant", meta=None, owner_id=None, **kw):
    meta = meta or {}
    payload = dict(kw.pop("payload", {}) or {})
    if meta.get("note"):
        payload["ai_note"] = meta["note"]
    a = Approval(module=module, kind=kind, title=title, channel=channel, region=region, evidence=list(evidence),
                 needs_role=needs_role, owner_id=owner_id or user.id, model=meta.get("model", ""),
                 prompt_version=meta.get("prompt_version", ""), payload=payload, created_at=now(), **kw)
    db.add(a)
    db.flush()
    audit.log(db, user, "draft_created", "approval", a.id, f"{kind.replace('_', ' ').capitalize()} waiting for approval",
              model=a.model, prompt_version=a.prompt_version)
    return a


def decide(db, a, user, decision, *, subject=None, body=None, note=""):
    if a.status != "pending":
        raise Blocked(f"This item was already {a.status}.")
    if user.role != a.needs_role:
        raise Blocked(f"Only someone in the {a.needs_role} role can decide this item.")
    if decision == "approve" and body is not None and (not body.strip() or (a.subject and subject is not None and not subject.strip())):
        raise Blocked("The subject or message is empty. Write it before approving.")
    if body is not None and (body != a.body or (subject is not None and subject != a.subject)):
        a.body, a.subject, a.edited = body, subject if subject is not None else a.subject, True
        audit.log(db, user, "draft_edited", "approval", a.id, "Draft edited before the decision")
    a.decided_by, a.decided_at = user.name, now()
    if decision == "reject":
        a.status, a.result = "rejected", note or "Draft rejected, nothing was sent"
        if a.kind in ON_REJECT:
            ON_REJECT[a.kind](db, a, user)
        audit.log(db, user, "draft_rejected", "approval", a.id, a.result, model=a.model, prompt_version=a.prompt_version)
        return a
    a.status = "approved"
    db.flush()
    try:
        a.result = HANDLERS[a.kind](db, a, user)
    except Blocked as e:
        a.status, a.result = "blocked", str(e)
        audit.log(db, "Safety rules", "send_blocked", "approval", a.id, str(e))
        return a
    audit.log(db, user, "approved", "approval", a.id, a.result or "", model=a.model, prompt_version=a.prompt_version)
    return a


def send(db, a):
    """Simulated send. Re-checks every safety rule at the moment of sending, not only when drafting."""
    if a.status != "approved" or not a.decided_by:
        raise Blocked("No recorded approval.")
    if a.recipient_email and regions.suppressed(db, a.recipient_email):
        raise Blocked("This person has opted out. The message was not sent.")
    if a.channel == "email" and a.module == "M1":
        today = now().replace(hour=0, minute=0, second=0)
        sent = db.query(Message).join(Approval, Approval.id == Message.approval_id).filter(
            Message.module == "M1", Message.direction == "out", Message.at >= today, Approval.owner_id == a.owner_id).count()
        if sent >= AGENCY["m1"]["mailbox_daily_limit"]:
            raise Blocked("Daily sending limit for this mailbox reached.")
    db.add(Message(approval_id=a.id, direction="out", channel=a.channel, party=a.recipient, email=a.recipient_email.lower(),
                   subject=a.subject, body=a.body, at=now(), module=a.module))
    return "Sent (simulated: no real message leaves this demo)"


def counts(db):
    return Counter(s for (s,) in db.query(Approval.status))
