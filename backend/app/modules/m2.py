"""M2 Database reactivation and re-permissioning."""
import csv
import io
import time
from collections import Counter
from datetime import date

import jwt
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import func, or_

from ..adapters.ats import ats
from ..core import approvals, audit, llm, match, regions
from ..core.security import current_user, role
from ..db import get_db, now
from ..models import Approval, AtsWrite, Candidate, CandidateFile, Client, ConsentRecord, DeletionLog, Job, Message, Placement, Suppression, Task, Timing
from ..settings import AGENCY, REGIONS, SECRET

router = APIRouter(prefix="/m2", tags=["M2 Reactivation"])
public = APIRouter(prefix="/public/confirm", tags=["Candidate page"])
STATUSES = ["Active", "Reactivatable", "Needs re-consent", "Expired"]
ACTIVE_MONTHS = AGENCY["m2"]["active_months"]


def live(db):
    return db.query(Candidate).filter(Candidate.merged_into.is_(None), Candidate.anonymised_at.is_(None))


def classify(c):
    idle, keep, name = match.months_since(c.last_activity), regions.rule(c.country, "retention_months"), REGIONS[c.country]["name"]
    if idle > keep:
        return "Expired", f"No activity for {idle} months. {name} retention setting is {keep} months."
    if idle <= ACTIVE_MONTHS:
        return "Active", f"Active {idle} month{'s' * (idle != 1)} ago."
    if not c.consent and regions.rule(c.country, "candidate_message_needs_consent"):
        return "Needs re-consent", f"Quiet for {idle} months with no valid consent. {name} requires it before a message."
    if not c.consent and idle > keep * 0.75:
        return "Needs re-consent", f"Quiet for {idle} months, no consent on record and close to the {keep}-month limit."
    return "Reactivatable", f"Quiet for {idle} months, inside the {keep}-month limit" + (", consent on record." if c.consent else ".")


@router.post("/audit")
def run_audit(db=Depends(get_db), user=Depends(role("consultant", "compliance"))):
    t = time.perf_counter()
    rows = live(db).all()
    updates = []
    for c in rows:
        status, reason = classify(c)
        updates.append({"id": c.id, "audit_status": status, "audit_reason": reason})
    db.bulk_update_mappings(Candidate, updates)
    secs = time.perf_counter() - t
    db.add(Timing(task="database_audit", seconds=secs))
    audit.log(db, user, "database_audited", "instance", 0, f"{len(rows):,} records classified")
    db.commit()
    return {"seconds": round(secs, 1), "records": len(rows), **_summary(db)}


def _summary(db):
    counts = dict(live(db).with_entities(Candidate.audit_status, func.count()).group_by(Candidate.audit_status).all())
    by = {}
    for country, status, n in live(db).with_entities(Candidate.country, Candidate.audit_status, func.count()).group_by(Candidate.country, Candidate.audit_status):
        by.setdefault(country, {})[status or "Not audited"] = n
    return {"audited": None not in counts and bool(counts), "counts": {s: counts.get(s, 0) for s in STATUSES}, "by_country": by, "total": sum(counts.values()),
            "reactivated": db.query(AtsWrite).filter_by(entity="candidate", operation="update").with_entities(AtsWrite.entity_id).distinct().count(),
            "deleted": db.query(DeletionLog).count()}


@router.get("/summary")
def summary(db=Depends(get_db), user=Depends(current_user)):
    return _summary(db)


@router.get("/records")
def records(status: str | None = None, region: str | None = None, q: str = "", page: int = 1, db=Depends(get_db), user=Depends(current_user)):
    rows = live(db)
    if status:
        rows = rows.filter(Candidate.audit_status == status)
    if region:
        rows = rows.filter(Candidate.country == region)
    if q.strip():
        like = f"%{q.strip()}%"
        rows = rows.filter(or_(Candidate.name.ilike(like), Candidate.title.ilike(like)))
    total = rows.count()
    page = max(1, page)
    out = rows.order_by(Candidate.id).offset((page - 1) * 25).limit(25)
    return {"total": total, "page": page, "pages": max(1, -(-total // 25)),
            "records": [{"id": c.id, "name": c.name, "title": c.title, "country": c.country, "city": c.city, "status": c.audit_status, "reason": c.audit_reason,
                         "last_activity": c.last_activity.date(), "consent": c.consent} for c in out]}


@router.get("/jobs")
def jobs(region: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    q = db.query(Job, Client).join(Client, Client.id == Job.client_id).filter(Job.status == "open")
    if region:
        q = q.filter(Job.country == region)
    return [{"id": j.id, "title": j.title, "client": c.name, "city": j.city, "country": j.country, "remote": j.remote, "must": j.must, "mine": j.owner_id == user.id,
             "pay": f"{regions.money(j.country, j.salary_min)} to {regions.money(j.country, j.salary_max)}" if j.salary_min else None} for j, c in q.order_by(Job.id)]


def get_job(db, jid):
    j = db.get(Job, jid)
    if not j:
        raise HTTPException(404, "Job not found.")
    return j


@router.get("/matches")
def matches(job_id: int, db=Depends(get_db), user=Depends(current_user)):
    """Dormant records only. Expired records never appear."""
    job = get_job(db, job_id)
    if not _summary(db)["audited"]:
        raise HTTPException(409, "Run the database audit first, so every record has a status.")
    t = time.perf_counter()
    pool = live(db).filter(Candidate.country == job.country, Candidate.sector == job.sector, Candidate.audit_status.in_(["Reactivatable", "Needs re-consent"])).all()
    drafted = {a.object_id for a in db.query(Approval).filter(Approval.module == "M2", Approval.kind == "reactivation", Approval.status.in_(["pending", "approved"]))}
    calling = {t for (t,) in db.query(Task.title).filter_by(module="M2", done=False)}
    rows = []
    for c in pool:
        s = match.score(c, job)
        if s["score"] >= 40:
            rows.append({"id": c.id, "name": c.name, "title": c.title, "city": c.city, "status": c.audit_status, "reason": c.audit_reason, "blocked": regions.candidate_contact_block(c),
                         "already": c.id in drafted, "can_call": can_call(db, c), "calling": call_title(c) in calling, **s})
    rows.sort(key=lambda x: (-x["score"], x["id"]))
    return {"searched": len(pool), "seconds": round(time.perf_counter() - t, 2), "matches": rows[:25]}


def call_title(c):
    return f"Call {c.name} (record {c.id}) to ask for consent"


def can_call(db, c):
    """Writing needs consent in some countries. A consultant may still phone and ask."""
    return c.audit_status == "Needs re-consent" and not c.consent and regions.rule(c.country, "candidate_message_needs_consent") and not regions.suppressed(db, c.email)


class Call(BaseModel):
    job_id: int
    candidate_id: int


@router.post("/consent-calls")
def consent_call(body: Call, db=Depends(get_db), user=Depends(role("consultant"))):
    job, c = get_job(db, body.job_id), db.get(Candidate, body.candidate_id)
    if not c or c.anonymised_at or not can_call(db, c):
        raise HTTPException(409, "This person does not need a consent call.")
    if db.query(Task).filter_by(title=call_title(c), done=False).first():
        raise HTTPException(409, "A call task for this person already exists.")
    db.add(Task(owner_id=user.id, title=call_title(c), module="M2", at=now(),
                detail=f"{c.phone}, about {job.title} in {job.city}. If they agree to stay on the list, fill in this page together: /c/{link_token(c.id, job.id)}"))
    audit.log(db, user, "consent_call_planned", "candidate", c.id, f"{REGIONS[c.country]['name']} needs consent before a message, so a call task was made")
    db.commit()
    return {"ok": True}


class Campaign(BaseModel):
    job_id: int
    candidate_ids: list[int]


class Msg(BaseModel):
    subject: str
    body: str


def link_token(cid, jid):
    return jwt.encode({"c": cid, "j": jid, "use": "confirm"}, SECRET, algorithm="HS256")


@router.post("/campaign")
def campaign(body: Campaign, db=Depends(get_db), user=Depends(role("consultant"))):
    job = get_job(db, body.job_id)
    made, blocked = 0, []
    for cid in dict.fromkeys(body.candidate_ids[:50]):
        started = time.perf_counter()
        c = db.get(Candidate, cid)
        if not c:
            continue
        why = regions.candidate_contact_block(c) or ("This person has opted out." if regions.suppressed(db, c.email) else None)
        if not why and db.query(Approval).filter_by(module="M2", kind="reactivation", object_id=cid, status="pending").first():
            why = "A draft is already waiting for approval."
        if why:
            blocked.append({"id": cid, "name": c.name, "reason": why})
            continue
        s, first = match.score(c, job), c.name.split()[0]
        link = f"/c/{link_token(cid, job.id)}"
        skills = [e["label"] for e in s["evidence"] if e["ref"].startswith("CV:") and e["label"] in job.must][:2]
        pay = f" Pay range: {regions.money(job.country, job.salary_min)} to {regions.money(job.country, job.salary_max)}." if job.salary_min else ""

        def offline():
            return Msg(subject=f"{job.title} in {job.city}: is the timing better now?",
                       body=f"Hi {first},\n\nWe last spoke in {c.last_activity:%B %Y}. I am working on {match.an(job.title)} role in {job.city} ({job.remote.lower()})."
                            f"{pay}" + (f" Your experience with {' and '.join(skills)} is what made me think of you." if skills else "")
                            + f"\n\nIf you are open to hearing more, confirm your details here. It takes about a minute, and you can ask us to delete your record on the same page:\n{link}\n\nBest wishes,\n{user.name}")

        def accept(o):
            if link not in o.body:
                raise ValueError("confirmation link missing")

        d, meta = llm.run(db, module="M2", prompt="reactivation", schema=Msg, offline=offline, accept=accept,
                          inputs={"first_name": first, "job": {"title": job.title, "city": job.city, "remote": job.remote, "pay": pay}, "last_contact": f"{c.last_activity:%B %Y}",
                                  "matching_skills": [e for e in s["evidence"] if e["label"] in skills], "link": link, "consultant": user.name})
        approvals.create(db, user, module="M2", kind="reactivation", title=f"Reactivation message to {c.name}", channel="email", region=c.country, recipient=c.name,
                         recipient_email=c.email, subject=d.subject, body=d.body + regions.footer(c.country), evidence=s["evidence"], meta=meta, object_type="candidate", object_id=cid,
                         rule=f"{REGIONS[c.country]['name']}: {regions.text(c.country, 'candidate_message_needs_consent')} Audit status: {c.audit_status}.", payload={"job_id": job.id, "link": link})
        db.add(Timing(task="reactivation_draft", seconds=time.perf_counter() - started))
        made += 1
    db.commit()
    return {"drafted": made, "blocked": blocked}


@approvals.handler("reactivation")
def _send(db, a, user):
    c = db.get(Candidate, a.object_id)
    why = regions.candidate_contact_block(c)
    if why:
        raise approvals.Blocked(why)
    out = approvals.send(db, a)
    ats.log_activity(db, "candidate", c.id, "Reactivation message sent")
    return out


# --- Candidate page -------------------------------------------------------------------------------

def open_link(db, token):
    try:
        d = jwt.decode(token, SECRET, algorithms=["HS256"])
        assert d["use"] == "confirm"
        c, j = db.get(Candidate, d["c"]), db.get(Job, d["j"])
    except (jwt.PyJWTError, KeyError, AssertionError):
        raise HTTPException(404, "This link is not valid.") from None
    if not c or c.anonymised_at:
        raise HTTPException(410, "This record has been deleted.")
    return c, j


@public.get("/{token}")
def confirm_page(token: str, db=Depends(get_db)):
    c, j = open_link(db, token)
    return {"agency": AGENCY["agency"]["name"], "first_name": c.name.split()[0], "availability": c.availability, "city": c.city, "title": c.title, "salary_expectation": c.salary_expectation,
            "currency": REGIONS[c.country]["symbol"], "country": REGIONS[c.country]["name"], "retention_months": regions.rule(c.country, "retention_months"),
            "job": {"title": j.title, "city": j.city, "remote": j.remote}}


class Confirm(BaseModel):
    availability: str
    city: str
    title: str
    salary_expectation: int | None = None
    consent: bool


@public.post("/{token}")
def confirm(token: str, body: Confirm, db=Depends(get_db)):
    c, _ = open_link(db, token)
    if not body.consent:
        raise HTTPException(422, "Tick the consent box to stay on our list, or ask us to delete your record.")
    if not body.city.strip() or not body.title.strip() or not body.availability.strip():
        raise HTTPException(422, "Fill in availability, location and role.")
    at = now()
    ats.write(db, "candidate", c.id, {"availability": body.availability.strip()[:60], "city": body.city.strip()[:60], "title": body.title.strip()[:80], "last_activity": at, "consent": True,
                                      "consent_at": at, **({"salary_expectation": body.salary_expectation} if body.salary_expectation and body.salary_expectation > 0 else {})})
    c.audit_status, c.audit_reason = "Active", f"Confirmed their own details on {at:%d %B %Y}."
    db.add(ConsentRecord(person_type="candidate", person_id=c.id, channel="email", basis="consent", granted=True, source="Candidate confirmation page", at=at))
    audit.log(db, "Candidate", "candidate_confirmed", "candidate", c.id, "Details and consent updated, written back to the ATS", actor_type="external")
    db.commit()
    return {"ok": True, "at": at}


@public.post("/{token}/delete")
def ask_delete(token: str, db=Depends(get_db)):
    c, _ = open_link(db, token)
    at = now()
    if not regions.suppressed(db, c.email):
        db.add(Suppression(email=c.email.lower(), reason="Asked for deletion", source="Candidate confirmation page", at=at))
    db.add(ConsentRecord(person_type="candidate", person_id=c.id, channel="all", basis="withdrawn", granted=False, source="Candidate confirmation page", at=at))
    ats.write(db, "candidate", c.id, {"consent": False, "consent_at": None})
    c.audit_status, c.audit_reason = "Expired", f"The candidate asked for deletion on {at:%d %B %Y}."
    audit.log(db, "Candidate", "deletion_requested", "candidate", c.id, "Added to the deletion queue", actor_type="external")
    db.commit()
    return {"ok": True}


# --- Deletion queue ---------------------------------------------------------------------------------

def queue(db):
    waiting = {i for a in db.query(Approval).filter_by(kind="deletion_batch", status="pending") for i in a.payload["ids"]}
    return waiting, live(db).filter(Candidate.audit_status == "Expired")


@router.get("/deletions")
def deletions(db=Depends(get_db), user=Depends(current_user)):
    waiting, q = queue(db)
    rows = [c for c in q.order_by(Candidate.last_activity).limit(400) if c.id not in waiting][:25]
    log = db.query(DeletionLog).order_by(DeletionLog.id.desc()).limit(10)
    return {"expired": q.count(), "waiting": len(waiting), "sample": [{"id": c.id, "name": c.name, "country": c.country, "last_activity": c.last_activity.date(), "reason": c.audit_reason} for c in rows],
            "log": [{"candidate_id": d.candidate_id, "method": d.method, "fields": len(d.fields), "reason": d.reason, "approved_by": d.approved_by, "at": d.at} for d in log]}


class Batch(BaseModel):
    size: int = 100


@router.post("/deletions")
def request_deletion(body: Batch, db=Depends(get_db), user=Depends(role("consultant", "compliance"))):
    waiting, q = queue(db)
    ids = [c for (c,) in q.with_entities(Candidate.id).order_by(Candidate.last_activity) if c not in waiting][:max(1, min(body.size, 5000))]
    if not ids:
        raise HTTPException(409, "There are no expired records left to queue.")
    regs = Counter(co for (co,) in db.query(Candidate.country).filter(Candidate.id.in_(ids[:900])))
    a = approvals.create(db, user, module="M2", kind="deletion_batch", title=f"Anonymise {len(ids)} expired candidate records", channel="deletion", region=regs.most_common(1)[0][0],
                         needs_role="compliance", payload={"ids": ids}, object_type="batch", object_id=ids[0],
                         body="Personal data fields will be overwritten in our database and in the ATS. A log entry is written for every record. This cannot be undone.",
                         evidence=[{"ref": f"ATS:candidate {c.id}", "label": REGIONS[c.country]["name"], "text": c.audit_reason} for c in db.query(Candidate).filter(Candidate.id.in_(ids[:8]))],
                         rule="Retention periods are placeholders until counsel confirms them.")
    db.commit()
    return {"approval_id": a.id, "records": len(ids)}


PII_FIELDS = [c.name for c in Candidate.__table__.columns if c.info.get("pii")]


def anonymise(db, c, user, reason):
    """Overwrites personal data on the record and wherever else the demo stores this person."""
    label = f"Deleted record {c.id}"
    for a in db.query(Approval).filter(Approval.recipient_email == c.email):
        a.recipient, a.recipient_email, a.body = label, "", "[removed]"
    db.query(Message).filter(Message.email == c.email.lower()).update({"party": label, "email": "", "body": "[removed]"})
    db.query(Placement).filter(Placement.candidate_id == c.id).update({"candidate_name": label})
    db.query(Task).filter_by(title=call_title(c)).delete()
    blank = {f: [] if f == "history" else None for f in PII_FIELDS}
    blank.update(name=label, email=f"deleted-{c.id}@deleted.example", phone="", address="")
    for k, v in blank.items():
        setattr(c, k, v)
    db.query(CandidateFile).filter_by(candidate_id=c.id).delete()
    c.salary_expectation, c.anonymised_at, c.consent, c.consent_at = None, now(), False, None
    db.add(AtsWrite(entity="candidate", entity_id=c.id, operation="anonymise", changes={"fields": PII_FIELDS}, at=now()))
    db.add(DeletionLog(candidate_id=c.id, method="anonymised", fields=PII_FIELDS, reason=reason, approved_by=user.name, at=now()))


@approvals.handler("deletion_batch")
def _delete(db, a, user):
    n = 0
    for cid in a.payload["ids"]:
        c = db.get(Candidate, cid)
        if c and not c.anonymised_at and c.audit_status == "Expired":   # skips anyone who came back since the batch was made
            anonymise(db, c, user, c.audit_reason)
            n += 1
    return f"{n} records anonymised and logged"


# --- Report -------------------------------------------------------------------------------------------

@router.get("/report.csv")
def report_csv(db=Depends(get_db), user=Depends(current_user)):
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["record_id", "country", "status", "reason", "last_activity", "consent"])
    for c in live(db).order_by(Candidate.id).yield_per(1000):
        w.writerow([c.id, c.country, c.audit_status or "Not audited", c.audit_reason or "", c.last_activity.date(), "yes" if c.consent else "no"])
    audit.log(db, user, "report_exported", "instance", 0, "Database audit CSV")
    db.commit()
    return Response("﻿" + f.getvalue(), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=database-audit-{date.today()}.csv"})


@router.get("/report.pdf")
def report_pdf(db=Depends(get_db), user=Depends(current_user)):
    from ..core.documents import audit_report
    s = _summary(db)
    audit.log(db, user, "report_exported", "instance", 0, "Database audit PDF")
    db.commit()
    return Response(audit_report(s), media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename=database-audit-{date.today()}.pdf"})
