"""M9 Compliance and onboarding tracker. Records that checks were done; makes no legal decision."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..adapters.ats import ats
from ..core import approvals, audit
from ..core.security import current_user, role
from ..db import get_db, now
from ..models import Approval, Candidate, Client, ComplianceItem, Worker
from ..settings import AGENCY, COMPLIANCE, REGIONS

router = APIRouter(prefix="/m9", tags=["M9 Compliance"])
ALERTS = sorted(AGENCY["m9"]["expiry_alert_days"])


def checklist(country, kind):
    try:
        return COMPLIANCE[country][kind]
    except KeyError:
        raise HTTPException(404, "No checklist is configured for that country and worker type.") from None


def bucket(d):
    """7, 14 or 30 day alert, 0 for expired, None when nothing is due."""
    if d is None:
        return None
    left = (d - now().date()).days
    return 0 if left < 0 else next((a for a in ALERTS if left <= a), None)


def blockers(items):
    out = []
    for i in items:
        if i.status != "signed_off":
            out.append(f"{i.name}: {'waiting for sign-off' if i.status == 'received' else 'missing'}")
        elif i.expires_on and i.expires_on < now().date():
            out.append(f"{i.name}: expired on {i.expires_on:%d %b %Y}")
    return out


def view(db, w):
    items = db.query(ComplianceItem).filter_by(worker_id=w.id).order_by(ComplianceItem.id).all()
    stop = blockers(items)
    return {"id": w.id, "name": w.name, "country": w.country, "type": w.type, "client": db.get(Client, w.client_id).name, "role": w.role, "start": w.assignment_start, "end": w.assignment_end, "ready": w.ready, "status": w.status, "umbrella": w.umbrella,
            "blockers": stop, "complete": len(items) - len(stop), "total": len(items),
            "items": [{"id": i.id, "name": i.name, "status": i.status, "evidence_ref": i.evidence_ref, "expires_on": i.expires_on, "alert": bucket(i.expires_on), "checked_by": i.checked_by, "checked_at": i.checked_at,
                       "can_expire": i.name in COMPLIANCE["expiring"]} for i in items]}


@router.get("/workers")
def workers(region: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    q = db.query(Worker)
    if region:
        q = q.filter(Worker.country == region)
    rows = [view(db, w) for w in q]
    pend = {a.payload.get("item_id") for a in db.query(Approval).filter_by(kind="document_chase", status="pending")}
    alerts = sorted([{"worker_id": w["id"], "worker": w["name"], "country": w["country"], "item_id": i["id"], "item": i["name"], "expires_on": i["expires_on"], "alert": i["alert"], "chasing": i["id"] in pend}
                     for w in rows for i in w["items"] if i["alert"] is not None], key=lambda x: x["expires_on"])
    rows.sort(key=lambda w: (not w["blockers"], w["status"] == "available", w["start"]))
    return {"workers": rows, "alerts": alerts, "types": {c: list(v) for c, v in COMPLIANCE.items() if c in REGIONS}}


@router.get("/checklist")
def preview(country: str, type: str, user=Depends(current_user)):
    return {"items": [{"name": n, "can_expire": n in COMPLIANCE["expiring"]} for n in checklist(country, type)]}


def get_item(db, iid):
    i = db.get(ComplianceItem, iid)
    if not i:
        raise HTTPException(404, "Check not found.")
    return i


class Evidence(BaseModel):
    evidence_ref: str
    expires_on: date | None = None


@router.post("/items/{iid}/evidence")
def evidence(iid: int, body: Evidence, db=Depends(get_db), user=Depends(role("compliance", "consultant"))):
    """Stores a reference to the evidence, not a copy of the ID document."""
    i = get_item(db, iid)
    if not body.evidence_ref.strip():
        raise HTTPException(422, "Enter an evidence reference.")
    if i.name in COMPLIANCE["expiring"] and not body.expires_on:
        raise HTTPException(422, "This check can expire. Enter the expiry date.")
    if body.expires_on and body.expires_on <= now().date():
        raise HTTPException(422, "That date has already passed.")
    i.evidence_ref, i.expires_on, i.status, i.checked_by, i.checked_at = body.evidence_ref.strip()[:60], body.expires_on, "received", None, None
    audit.log(db, user, "evidence_recorded", "worker", i.worker_id, f"{i.name}: reference recorded")
    db.commit()
    return view(db, db.get(Worker, i.worker_id))


@router.post("/items/{iid}/sign-off")
def sign_off(iid: int, db=Depends(get_db), user=Depends(role("compliance"))):
    i = get_item(db, iid)
    if i.status != "received":
        raise HTTPException(409, "Record the evidence before signing off." if i.status == "missing" else "Already signed off.")
    i.status, i.checked_by, i.checked_at = "signed_off", user.name, now()
    audit.log(db, user, "check_signed_off", "worker", i.worker_id, f"{i.name}: checked")
    db.commit()
    return view(db, db.get(Worker, i.worker_id))


@router.post("/workers/{wid}/ready")
def ready(wid: int, db=Depends(get_db), user=Depends(role("compliance"))):
    w = db.get(Worker, wid)
    if not w:
        raise HTTPException(404, "Worker not found.")
    stop = blockers(db.query(ComplianceItem).filter_by(worker_id=wid).all())
    if stop:
        audit.log(db, "Safety rules", "ready_blocked", "worker", wid, f"{len(stop)} checks incomplete")
        db.commit()
        raise HTTPException(409, "Not ready to start. " + "; ".join(stop) + ".")
    w.ready = True
    ats.log_activity(db, "candidate", w.candidate_id, "Marked ready to start")
    audit.log(db, user, "ready_to_start", "worker", wid, "All required checks complete")
    db.commit()
    return view(db, w)


@router.post("/items/{iid}/chase")
def chase(iid: int, db=Depends(get_db), user=Depends(role("compliance"))):
    i = get_item(db, iid)
    w = db.get(Worker, i.worker_id)
    if any(a.payload.get("item_id") == iid for a in db.query(Approval).filter_by(kind="document_chase", status="pending")):
        raise HTTPException(409, "A chasing message is already waiting for approval.")
    c = db.get(Candidate, w.candidate_id)
    why = f"expires on {i.expires_on:%d %B %Y}" if i.expires_on and i.expires_on >= now().date() else f"expired on {i.expires_on:%d %B %Y}" if i.expires_on else "is still missing"
    a = approvals.create(db, user, module="M9", kind="document_chase", title=f"Ask {w.name} for: {i.name}", channel="email", region=w.country, needs_role="compliance", recipient=w.name, recipient_email=c.email,
                         subject=f"We need an update: {i.name}", body=f"Hi {w.name.split()[0]},\n\nOur record of your {i.name[0].lower() + i.name[1:]} {why}. Please send us an up-to-date version so your assignment is not interrupted.\n\n"
                         f"Do not send bank details by email. Our payroll provider collects those through its own secure form.\n\nThank you,\n{user.name}", object_type="worker", object_id=w.id, payload={"item_id": iid},
                         evidence=[{"ref": f"CHECK:{i.id}", "label": i.name, "text": f"Status: {i.status.replace('_', ' ')}" + (f", expires {i.expires_on:%d %b %Y}" if i.expires_on else "")}],
                         meta={"model": "approved template", "prompt_version": "document_chase@1.0"}, rule="Message to a current worker about their own assignment.")
    db.commit()
    return {"approval_id": a.id}


@approvals.handler("document_chase")
def _send(db, a, user):
    return approvals.send(db, a)
