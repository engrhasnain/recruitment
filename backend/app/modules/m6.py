"""M6 Client feedback chasing and interview scheduling."""
import time
from collections import Counter
from datetime import datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from ..adapters.ats import ats
from ..core import approvals, audit, llm, regions
from ..core.security import current_user, role
from ..db import get_db, now
from ..models import Approval, CalendarEvent, Candidate, Client, Contact, Interview, Job, Submission, Task, Timing, User
from ..settings import AGENCY, SECRET

router = APIRouter(prefix="/m6", tags=["M6 Feedback and scheduling"])
public = APIRouter(prefix="/public", tags=["Client and booking pages"])
CFG = AGENCY["m6"]


def waiting_state(s):
    h = int((now() - s.sent_at).total_seconds() // 3600)
    return h, "at_risk" if h >= CFG["at_risk_hours"] else "due" if h >= CFG["feedback_hours"] else "fresh"


def nudges_pending(db):
    return {a.object_id for a in db.query(Approval).filter_by(kind="feedback_nudge", status="pending")}


@router.get("/submissions")
def submissions(region: str | None = None, mine: bool = False, db=Depends(get_db), user=Depends(current_user)):
    q = (db.query(Submission, Candidate.name, Client.name, Client.country, Job.title, Contact.name, Contact.phone, User.name)
         .join(Candidate, Candidate.id == Submission.candidate_id).join(Client, Client.id == Submission.client_id).join(Job, Job.id == Submission.job_id)
         .join(Contact, Contact.id == Submission.contact_id).join(User, User.id == Submission.consultant_id))
    if region:
        q = q.filter(Client.country == region)
    if mine:
        q = q.filter(Submission.consultant_id == user.id)
    pend, rows = nudges_pending(db), []
    for s, cand, cl, country, job, contact, phone, cons in q:
        h, state = waiting_state(s)
        rows.append({"id": s.id, "candidate": cand, "client": cl, "country": country, "job": job, "contact": contact, "phone": phone, "consultant": cons, "sent_at": s.sent_at,
                     "hours": h, "state": state if s.status == "awaiting" else None, "status": s.status, "reason": s.reason, "nudge_pending": s.id in pend,
                     "last_nudge_at": s.last_nudge_at, "token": s.token})
    rows.sort(key=lambda r: (r["status"] != "awaiting", -r["hours"]))
    reasons = Counter(r["reason"] for r in rows if r["status"] == "passed" and r["reason"])
    return {"submissions": rows, "counts": Counter(r["status"] for r in rows), "due": sum(r["state"] in ("due", "at_risk") for r in rows),
            "at_risk": sum(r["state"] == "at_risk" for r in rows), "pass_reasons": reasons.most_common(), "feedback_hours": CFG["feedback_hours"], "at_risk_hours": CFG["at_risk_hours"]}


class Nudge(BaseModel):
    subject: str
    body: str


class Batch(BaseModel):
    ids: list[int] | None = None


@router.post("/nudges")
def nudges(body: Batch, db=Depends(get_db), user=Depends(role("consultant"))):
    """Drafts today's batch. The consultant approves the whole batch in one click."""
    pend, made, skipped = nudges_pending(db), [], 0
    q = db.query(Submission).filter_by(status="awaiting", consultant_id=user.id)
    if body.ids is not None:
        q = q.filter(Submission.id.in_(body.ids))
    for s in q.order_by(Submission.sent_at):
        started = time.perf_counter()
        h, state = waiting_state(s)
        recent = s.last_nudge_at and now() - s.last_nudge_at < timedelta(hours=CFG["feedback_hours"])
        k = db.get(Contact, s.contact_id)
        if state == "fresh" or s.id in pend or recent or regions.suppressed(db, k.email):
            skipped += 1
            continue
        c, cl, j = db.get(Candidate, s.candidate_id), db.get(Client, s.client_id), db.get(Job, s.job_id)
        first, days, link = c.name.split()[0], h // 24, f"/f/{s.token}"

        def offline():
            return Nudge(subject=f"{first} for {j.title}: a quick yes or no?",
                         body=f"Hi {k.name.split()[0]},\n\nI sent you {first}'s profile for the {j.title} role {days} days ago. Could you let me know where you stand? One click is enough:\n{link}\n\n"
                              f"If it is a no, the reason helps me send you better people.\n\nThanks,\n{user.name}")

        def accept(o):
            if link not in o.body:
                raise ValueError("feedback link missing")

        d, meta = llm.run(db, module="M6", prompt="feedback_nudge", schema=Nudge, offline=offline, accept=accept,
                          inputs={"contact_first_name": k.name.split()[0], "candidate_first_name": first, "job": j.title, "days_waiting": days, "link": link, "consultant": user.name})
        a = approvals.create(db, user, module="M6", kind="feedback_nudge", title=f"Nudge {k.name}, {cl.name}, about {first}", channel="email", region=cl.country, recipient=k.name,
                             recipient_email=k.email, subject=d.subject, body=d.body, meta=meta, object_type="submission", object_id=s.id, rule="Existing client with an open job. Nudge wording uses the approved template.",
                             evidence=[{"ref": f"ATS:submission {s.id}", "label": "Sent", "text": f"{s.sent_at:%d %b %Y, %H:%M}, {h} hours without a reply"}])
        db.add(Timing(task="feedback_nudge", seconds=time.perf_counter() - started))
        made.append(a.id)
    db.commit()
    return {"approval_ids": made, "skipped": skipped}


@approvals.handler("feedback_nudge")
def _nudge(db, a, user):
    s = db.get(Submission, a.object_id)
    if s.status != "awaiting":
        raise approvals.Blocked("The client has already replied, so the nudge was not sent.")
    out = approvals.send(db, a)
    s.last_nudge_at = now()
    ats.log_activity(db, "submission", s.id, "Feedback nudge sent")
    return out


# --- One-click client feedback --------------------------------------------------------------------

REASONS = ["Not enough experience", "Salary too high", "Missing a core skill", "Role changed or on hold", "Other"]


def by_token(db, token):
    s = db.query(Submission).filter_by(token=token).first()
    if not s:
        raise HTTPException(404, "This link is not valid.")
    return s


@public.get("/feedback/{token}")
def feedback_page(token: str, db=Depends(get_db)):
    s = by_token(db, token)
    c, j = db.get(Candidate, s.candidate_id), db.get(Job, s.job_id)
    return {"agency": AGENCY["agency"]["name"], "consultant": db.get(User, s.consultant_id).name, "client": db.get(Client, s.client_id).name, "contact": db.get(Contact, s.contact_id).name.split()[0],
            "candidate": c.name.split()[0], "title": c.title, "years": c.years, "skills": c.skills[:6], "job": j.title, "sent_at": s.sent_at, "status": s.status, "reasons": REASONS}


class Feedback(BaseModel):
    choice: str
    reason: str = ""


@public.post("/feedback/{token}")
def feedback(token: str, body: Feedback, db=Depends(get_db)):
    s = by_token(db, token)
    if body.choice not in ("interested", "interview", "passed"):
        raise HTTPException(422, "Choose Interested, Interview or Pass.")
    if body.choice == "passed" and not body.reason.strip():
        raise HTTPException(422, "Choose a reason, so we can send better matches.")
    if s.status == body.choice:
        return {"ok": True, "status": s.status}
    ats.write(db, "submission", s.id, {"status": body.choice, "reason": body.reason.strip()[:200] or None, "responded_at": now()})
    for a in db.query(Approval).filter_by(kind="feedback_nudge", object_id=s.id, status="pending"):
        a.status, a.result, a.decided_by, a.decided_at = "withdrawn", "The client replied first", "Feedback handler", now()
    audit.log(db, "Client contact", "client_feedback", "submission", s.id, f"Status set to {body.choice}" + (f": {body.reason.strip()[:200]}" if body.reason.strip() else ""),
              actor_type="external", client_id=s.client_id)
    if body.choice == "interview":
        booking_draft(db, s, None)
    db.commit()
    return {"ok": True, "status": s.status}


# --- Interview booking ------------------------------------------------------------------------------

def people(s):
    return [f"user:{s.consultant_id}", f"contact:{s.contact_id}", f"candidate:{s.candidate_id}"]


def free_slots(db, s, limit=12):
    who, start = people(s), now().replace(minute=0, second=0)
    busy = {e.start_at for e in db.query(CalendarEvent).filter(CalendarEvent.person.in_(who), CalendarEvent.start_at >= start)}
    out, day = [], start + timedelta(days=1)
    while len(out) < limit:
        if day.weekday() < 5:
            free = [t for h in (9, 10, 11, 13, 14, 15, 16) if (t := day.replace(hour=h)) not in busy]
            out += free[::2][:3]
        day += timedelta(days=1)
    return out[:limit]


def booking_draft(db, s, old):
    c, cl, j = db.get(Candidate, s.candidate_id), db.get(Client, s.client_id), db.get(Job, s.job_id)
    user = db.get(User, s.consultant_id)
    if db.query(Approval).filter_by(kind="booking_link", object_id=s.id, status="pending").first():
        return None
    link = f"/b/{jwt.encode({'s': s.id, 'use': 'book'}, SECRET, algorithm='HS256')}"
    first = c.name.split()[0]
    lead = f"We missed you at the {cl.name} interview. If you are still interested, pick a new time here:" if old else f"Good news: {cl.name} would like to meet you about the {j.title} role. Pick a time that suits you:"
    return approvals.create(db, user, module="M6", kind="booking_link", title=f"{'Rebooking' if old else 'Interview booking'} link to {c.name}", channel="email", region=cl.country, recipient=c.name,
                            recipient_email=c.email, subject=f"{'Rebook your' if old else 'Your'} interview with {cl.name}", body=f"Hi {first},\n\n{lead}\n{link}\n\nBest wishes,\n{user.name}",
                            object_type="submission", object_id=s.id, payload={"link": link}, rule="Only times free in both the consultant's and the client's calendar are offered.",
                            evidence=[{"ref": f"ATS:submission {s.id}", "label": "Client feedback", "text": "Missed interview" if old else f"Interview requested {now():%d %b %Y, %H:%M}"}],
                            meta={"model": "approved template", "prompt_version": "booking_link@1.0"})


@approvals.handler("booking_link")
def _booking(db, a, user):
    out = approvals.send(db, a)
    ats.log_activity(db, "submission", a.object_id, "Interview booking link sent to candidate")
    return out


def open_booking(db, token):
    try:
        d = jwt.decode(token, SECRET, algorithms=["HS256"])
        s = db.get(Submission, d["s"]) if d.get("use") == "book" else None
    except (jwt.PyJWTError, KeyError):
        s = None
    if not s:
        raise HTTPException(404, "This link is not valid.")
    return s


def current(db, sid):
    return db.query(Interview).filter_by(submission_id=sid, status="booked").order_by(Interview.id.desc()).first()


@public.get("/booking/{token}")
def booking_page(token: str, db=Depends(get_db)):
    s = open_booking(db, token)
    i = current(db, s.id)
    return {"agency": AGENCY["agency"]["name"], "candidate": db.get(Candidate, s.candidate_id).name.split()[0], "client": db.get(Client, s.client_id).name, "job": db.get(Job, s.job_id).title,
            "consultant": db.get(User, s.consultant_id).name, "booked": i.start_at if i else None, "slots": [] if i else free_slots(db, s)}


class Slot(BaseModel):
    start_at: datetime


@public.post("/booking/{token}")
def book(token: str, body: Slot, db=Depends(get_db)):
    s = open_booking(db, token)
    return do_book(db, s, body.start_at.replace(tzinfo=None))


def do_book(db, s, at):
    if current(db, s.id):
        raise HTTPException(409, "An interview is already booked.")
    if at <= now() or at.weekday() > 4 or at.hour not in range(9, 17) or at.minute:
        raise HTTPException(422, "Choose one of the times shown.")
    i = Interview(submission_id=s.id, start_at=at, status="booked", reminders=[str(at - timedelta(hours=h)) for h in (24, 2)])
    db.add(i)
    db.flush()
    db.add_all([CalendarEvent(person=p, start_at=at, title="Interview", interview_id=i.id) for p in people(s)])
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "That time has just been taken. Choose another one.") from None
    ats.write(db, "submission", s.id, {"status": "interview"})
    audit.log(db, "Candidate", "interview_booked", "submission", s.id, f"{at:%d %b %Y, %H:%M}. Calendar entries made for consultant, client and candidate", actor_type="external", client_id=s.client_id)
    db.commit()
    return {"ok": True, "start_at": at}


def flag_missed(db):
    """An interview that is 30 minutes past with no attendance recorded becomes a task, once."""
    for i in db.query(Interview).filter(Interview.status == "booked", Interview.flagged.is_(False), Interview.start_at < now() - timedelta(minutes=30)).all():
        if db.query(Interview).filter_by(id=i.id, flagged=False).update({"flagged": True}):
            s = db.get(Submission, i.submission_id)
            name, cl = db.get(Candidate, s.candidate_id).name, db.get(Client, s.client_id).name
            db.add(Task(owner_id=s.consultant_id, title=f"Possible no-show: {name} at {cl}", module="M6", at=now(),
                        detail=f"The interview was due {i.start_at:%d %b, %H:%M} and nobody has recorded attendance. Mark it in Client feedback, and a rebooking link is drafted for a no-show."))
            audit.log(db, "Interview monitor", "possible_no_show", "submission", s.id, "No attendance recorded 30 minutes after the start")
    db.commit()


@router.get("/interviews")
def interviews(db=Depends(get_db), user=Depends(current_user)):
    flag_missed(db)
    out = []
    for i in db.query(Interview).order_by(Interview.start_at):
        s = db.get(Submission, i.submission_id)
        out.append({"id": i.id, "start_at": i.start_at, "status": i.status, "reminders": i.reminders, "missing_outcome": i.status == "booked" and i.flagged,
                    "candidate": db.get(Candidate, s.candidate_id).name, "client": db.get(Client, s.client_id).name, "job": db.get(Job, s.job_id).title})
    return out


class Outcome(BaseModel):
    outcome: str


@router.post("/interviews/{iid}")
def outcome(iid: int, body: Outcome, db=Depends(get_db), user=Depends(role("consultant"))):
    i = db.get(Interview, iid)
    if not i or body.outcome not in ("done", "no_show"):
        raise HTTPException(422, "Choose attended or no-show.")
    if i.status != "booked":
        raise HTTPException(409, "This interview already has an outcome.")
    i.status = body.outcome
    db.query(Task).filter(Task.module == "M6", Task.owner_id == db.get(Submission, i.submission_id).consultant_id, Task.detail.contains(f"{i.start_at:%d %b, %H:%M}")).update({"done": True}, synchronize_session=False)
    audit.log(db, user, "interview_outcome", "submission", i.submission_id, "Attended" if body.outcome == "done" else "No-show, rebooking link drafted")
    a = booking_draft(db, db.get(Submission, i.submission_id), i) if body.outcome == "no_show" else None
    db.commit()
    return {"ok": True, "approval_id": a.id if a else None}
