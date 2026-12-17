"""M7 Offer-to-start protection and guarantee tracking."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..adapters.ats import ats
from ..core import approvals, audit, llm
from ..core.security import current_user, role
from ..db import get_db, now
from ..models import Approval, Candidate, Client, Job, Placement, RiskSignal, Submission, Touchpoint, User
from ..settings import AGENCY

router = APIRouter(prefix="/m7", tags=["M7 Offer to start"])
CFG = AGENCY["m7"]


def schedule(db, p, seeded=False):
    """Creates the touchpoint plan the moment an offer is marked accepted."""
    acc, start = p.offer_accepted_at.date(), p.start_date
    plan = [("Day after acceptance", acc + timedelta(days=1), "Congratulate and confirm the next steps"),
            ("Resignation week", acc + timedelta(days=4), "Confirm the resignation has been handed in and accepted"),
            ("Counter-offer window", acc + timedelta(days=9), "Talk through any counter-offer and the reasons for moving"),
            ("Week before start", start - timedelta(days=7), "Confirm start date, place and first-day contact"),
            ("Day before start", start - timedelta(days=1), "Wish them luck and check for last questions"),
            ("Day one", start, "Check the first day went well")]
    plan += [(f"Guarantee check-in, day {d}", start + timedelta(days=d), "Check how the role is going with candidate and client")
             for d in CFG["checkin_days"] if start + timedelta(days=d) < p.guarantee_end]
    missed = {s.kind for s in db.query(RiskSignal).filter_by(placement_id=p.id)} if seeded else set()
    for kind, due, why in sorted(plan, key=lambda x: x[1]):
        status = "planned"
        if seeded and due < now().date():
            status = "missed" if "missed_touchpoint" in missed and kind == "Resignation week" else "done"
        db.add(Touchpoint(placement_id=p.id, kind=kind, due_on=due, purpose=why, status=status))


def risk(db, p):
    """Observable behaviour only. No inference about personality or emotion."""
    sig = db.query(RiskSignal).filter_by(placement_id=p.id).order_by(RiskSignal.seen_on.desc()).all()
    return min(100, sum(s.weight for s in sig)), [{"kind": s.kind, "detail": s.detail, "date": s.seen_on, "weight": s.weight} for s in sig]


def view(db, p):
    score, sig = risk(db, p)
    today = now().date()
    left = (p.guarantee_end - today).days
    nxt = (db.query(Touchpoint).filter(Touchpoint.placement_id == p.id, Touchpoint.status.in_(["planned", "drafted"])).order_by(Touchpoint.due_on).first())
    return {"id": p.id, "candidate": p.candidate_name, "candidate_id": p.candidate_id, "client": db.get(Client, p.client_id).name, "title": p.title,
            "country": p.country, "fee": p.fee, "consultant": db.get(User, p.consultant_id).name, "accepted_on": p.offer_accepted_at.date(),
            "start_date": p.start_date, "start_moved": p.start_date != p.original_start_date, "stage": "Started" if p.start_date <= today else "Before start",
            "guarantee_end": p.guarantee_end, "days_left": left, "ending_soon": 0 <= left <= CFG["guarantee_alert_days"], "risk": score, "signals": sig,
            "next": {"kind": nxt.kind, "due_on": nxt.due_on, "overdue": nxt.due_on < today} if nxt else None}


def live_placements(db):
    rows = [view(db, p) for p in db.query(Placement).filter_by(recent=True)]
    return sorted([r for r in rows if r["days_left"] >= 0], key=lambda r: (-r["risk"], r["days_left"]))


@router.get("/placements")
def placements(db=Depends(get_db), user=Depends(current_user)):
    return {"placements": live_placements(db), "alert_days": CFG["guarantee_alert_days"]}


def get_placement(db, pid):
    p = db.get(Placement, pid)
    if not p:
        raise HTTPException(404, "Placement not found.")
    return p


def detail(db, p):
    tps = db.query(Touchpoint).filter_by(placement_id=p.id).order_by(Touchpoint.due_on).all()
    return {**view(db, p), "touchpoints": [{"id": t.id, "kind": t.kind, "due_on": t.due_on, "purpose": t.purpose, "status": t.status} for t in tps]}


@router.get("/placements/{pid}")
def placement(pid: int, db=Depends(get_db), user=Depends(current_user)):
    return detail(db, get_placement(db, pid))


class Offer(BaseModel):
    submission_id: int
    salary: int
    start_in_days: int = 35


@router.post("/offer-accepted")
def offer_accepted(body: Offer, db=Depends(get_db), user=Depends(role("consultant"))):
    s = db.get(Submission, body.submission_id)
    if not s:
        raise HTTPException(404, "Submission not found.")
    if body.salary <= 0 or not 1 <= body.start_in_days <= 365:
        raise HTTPException(422, "Enter a salary and a start date within the next year.")
    if db.query(Placement).filter_by(candidate_id=s.candidate_id, client_id=s.client_id, recent=True).first():
        raise HTTPException(409, "An accepted offer is already recorded for this candidate and client.")
    c, cl, job = db.get(Candidate, s.candidate_id), db.get(Client, s.client_id), db.get(Job, s.job_id)
    start = now().date() + timedelta(days=body.start_in_days)
    p = Placement(candidate_id=c.id, candidate_name=c.name, client_id=cl.id, contact_id=s.contact_id, consultant_id=user.id, title=job.title, salary=body.salary,
                  fee=round(body.salary * cl.fee_pct / 100), country=cl.country, offer_accepted_at=now(), start_date=start, original_start_date=start,
                  guarantee_end=start + timedelta(days=cl.guarantee_days), resignation_confirmed=False, recent=True)
    db.add(p)
    db.flush()
    schedule(db, p)
    ats.log_activity(db, "placement", p.id, "Offer accepted, pre-boarding plan created")
    audit.log(db, user, "offer_accepted", "placement", p.id, "Touchpoint plan created", client_id=cl.id)
    db.commit()
    return detail(db, p)


class Draft(BaseModel):
    subject: str
    body: str


class Points(BaseModel):
    points: list[str]


@router.post("/touchpoints/{tid}/draft")
def draft(tid: int, db=Depends(get_db), user=Depends(role("consultant"))):
    t = db.get(Touchpoint, tid)
    if not t:
        raise HTTPException(404, "Touchpoint not found.")
    if t.status == "drafted":
        raise HTTPException(409, "A draft is already waiting for approval.")
    p = db.get(Placement, t.placement_id)
    c, cl = db.get(Candidate, p.candidate_id), db.get(Client, p.client_id)
    first = p.candidate_name.split()[0]
    lines = {"Day after acceptance": f"Congratulations again on accepting the {p.title} role at {cl.name}. I will be your contact right through to your first day.",
             "Resignation week": f"How did handing in your notice go? Once your leaving date is confirmed, send it to me and I will let {cl.name} know.",
             "Counter-offer window": "It is common to receive a counter-offer around now. If one comes up, call me before you reply and we can talk it through.",
             "Week before start": f"One week to go. You start at {cl.name} on {p.start_date:%d %B}. Is there anything you still need from me?",
             "Day before start": "All the best for tomorrow. Call me if anything comes up before you set off.",
             "Day one": "I hope your first day went well. How did it go?"}
    text = lines.get(t.kind, f"How are things going at {cl.name}? I would like to hear how you are settling in.")

    def offline():
        return Draft(subject=f"{t.kind}: your move to {cl.name}", body=f"Hi {first},\n\n{text}\n\nBest wishes,\n{user.name}")

    d, meta = llm.run(db, module="M7", prompt="touchpoint", schema=Draft, offline=offline,
                      inputs={"first_name": first, "role": p.title, "client": cl.name, "touchpoint": t.kind, "purpose": t.purpose, "start_date": p.start_date,
                              "consultant": user.name})
    a = approvals.create(db, user, module="M7", kind="touchpoint", title=f"{t.kind}: {p.candidate_name}", channel="email", region=p.country,
                         recipient=p.candidate_name, recipient_email=c.email, subject=d.subject, body=d.body, object_type="placement", object_id=p.id, meta=meta,
                         payload={"touchpoint_id": t.id}, rule="Candidate has an accepted offer and is already in contact with the agency.",
                         evidence=[{"ref": f"ATS:placement {p.id}", "label": "Start date", "text": f"{p.start_date:%d %B %Y}"},
                                   {"ref": f"PLAN:{t.id}", "label": t.kind, "text": t.purpose}])
    t.status = "drafted"
    db.commit()
    return {"approval_id": a.id}


@approvals.handler("touchpoint")
def _send(db, a, user):
    out = approvals.send(db, a)
    db.get(Touchpoint, a.payload["touchpoint_id"]).status = "done"
    ats.log_activity(db, "placement", a.object_id, f"Touchpoint sent: {a.title}")
    return out


@approvals.on_reject("touchpoint")
def _rejected(db, a, user):
    db.get(Touchpoint, a.payload["touchpoint_id"]).status = "planned"


@router.post("/touchpoints/{tid}/call")
def call_instead(tid: int, db=Depends(get_db), user=Depends(role("consultant"))):
    t = db.get(Touchpoint, tid)
    if not t:
        raise HTTPException(404, "Touchpoint not found.")
    for a in db.query(Approval).filter_by(kind="touchpoint", status="pending", object_id=t.placement_id):
        if a.payload.get("touchpoint_id") == tid:
            approvals.decide(db, a, user, "reject", note="Replaced with a call")
    t.status = "done"
    ats.log_activity(db, "placement", t.placement_id, f"{t.kind}: handled by phone")
    audit.log(db, user, "touchpoint_call", "placement", t.placement_id, f"{t.kind} handled by phone")
    db.commit()
    return {"ok": True}


@router.post("/placements/{pid}/talking-points")
def talking_points(pid: int, db=Depends(get_db), user=Depends(role("consultant"))):
    p = get_placement(db, pid)
    c = db.get(Candidate, p.candidate_id)
    reasons, notes = c.move_reasons or [], c.call_notes or []

    def src(x):
        return next((f"NOTE:{i}" for i, n in enumerate(notes, 1) if x.lower() in n.lower()), "ATS:move reasons")

    if not reasons:
        return {"points": [], "gap": "No reasons for moving are recorded. Ask the candidate before preparing for a counter-offer.", "meta": None}

    def offline():
        return Points(points=[f"You told me: \"{x}\". Has anything your employer offered changed that? [{src(x)}]" for x in reasons]
                      + [f"You chose the {p.title} role for those reasons. What would be different in twelve months if you stayed? [{src(reasons[0])}]"])

    d, meta = llm.run(db, module="M7", prompt="counter_offer", schema=Points, offline=offline,
                      inputs={"role": p.title, "reasons": [{"ref": src(x), "text": x} for x in reasons]})
    audit.log(db, user, "talking_points", "placement", pid, "Counter-offer talking points prepared", model=meta["model"], prompt_version=meta["prompt_version"])
    db.commit()
    return {"points": d.points, "gap": None, "meta": meta}
