"""M11 Temp redeployment.

Spots assignments that are ending, ranks the open temp orders for each worker, and drafts offers to
workers and extension requests to clients. Workers with an expired or missing check never appear in
a match list. A consultant confirms every move: nothing is assigned automatically.
"""
import secrets
from datetime import datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..adapters.ats import ats
from ..core import approvals, audit, llm
from ..core.security import current_user, role
from ..db import get_db, now
from ..models import Approval, Candidate, Client, ComplianceItem, Contact, Offer, Task, TempOrder, User, Worker
from ..settings import AGENCY, REGIONS, TEMP
from .m9 import blockers

router = APIRouter(prefix="/m11", tags=["M11 Redeployment"])
public = APIRouter(prefix="/public", tags=["Worker and client pages"])
ALERTS = sorted(TEMP["redeploy_alert_days"])
WINDOW = ALERTS[-1]
MIN_SCORE = 35
LIVE = ("drafted", "sent", "accepted")


def today():
    return now().date()


def left(w):
    return (w.assignment_end - today()).days


def threshold(n):
    return next((a for a in ALERTS if 0 <= n <= a), None)


def money(country, rate, unit):
    return f"{REGIONS[country]['symbol']}{rate:,.2f} per {'hour' if unit == 'hour' else 'day'}"


def ending_workers(db, region=None):
    q = db.query(Worker).filter(Worker.status == "working", Worker.assignment_end >= today(), Worker.assignment_end <= today() + timedelta(days=WINDOW))
    if region:
        q = q.filter(Worker.country == region)
    return sorted(q, key=left)


def flag_ending(db):
    """Creates one task per worker per alert step (14, 7 and 3 days). Safe to run as often as you like."""
    made = 0
    for w in ending_workers(db):
        t = threshold(left(w))
        title = f"Assignment ends within {t} days: {w.name}, {db.get(Client, w.client_id).name}"
        if not db.query(Task).filter_by(owner_id=w.owner_id, title=title).count():
            raised = datetime.combine(w.assignment_end - timedelta(days=t), time(7))   # the morning the step was reached
            db.add(Task(owner_id=w.owner_id, title=title, module="M11", at=min(now(), raised),
                        detail=f"Ends {w.assignment_end:%A %d %B}. Open Redeployment to see the best open orders, or ask the client about an extension."))
            audit.log(db, "Redeployment check", "ending_alert", "worker", w.id, f"{t}-day alert, ends {w.assignment_end:%d %b}")
            made += 1
    if made:
        db.commit()
    return made


def checks_blocking(db, w):
    return blockers(db.query(ComplianceItem).filter_by(worker_id=w.id).all())


def free_from(w):
    return max(today(), w.assignment_end + timedelta(days=1)) if w.status == "working" else today()


def score(w, o, available):
    """Points and the plain reasons behind them. None when the order is not in the worker's field."""
    if o.role == w.role:
        pts, why = 50, [f"Same role: {o.role}"]
    elif o.sector == w.sector:
        pts, why = 20, [f"Same field ({o.sector.lower()}), different role: {o.role}"]
    else:
        return None
    shared = [s for s in o.skills if s in w.skills]
    pts += 5 * len(shared)
    if shared:
        why.append("Skills match: " + ", ".join(shared))
    gaps = [s for s in o.skills if s not in w.skills]
    if o.city == w.city:
        pts += 15
        why.append(f"Same city: {o.city}")
    else:
        why.append(f"Different city: {o.city}")
    if o.pay_rate >= w.rate:
        pts += 10
        why.append(f"Pays {money(o.country, o.pay_rate, o.unit)}, same or more than now ({money(w.country, w.rate, w.unit)})")
    elif o.pay_rate < w.rate * 0.95:
        pts -= 10
        why.append(f"Pays less than now: {money(o.country, o.pay_rate, o.unit)} against {money(w.country, w.rate, w.unit)}")
    else:
        why.append(f"Pays {money(o.country, o.pay_rate, o.unit)}, a little below now")
    gap = (o.start_date - available).days
    if gap < 0:
        pts -= 15
        why.append(f"Starts {o.start_date:%a %d %b}, before {w.name.split()[0]} is free on {available:%a %d %b}")
    elif gap <= 7:
        pts += 10
        why.append("Starts the day they are free" if gap == 0 else f"Starts {gap} day{'s' * (gap != 1)} after they are free")
    else:
        pts -= 5
        why.append(f"Starts {gap} days after they are free")
    return {"score": pts, "reasons": why, "gaps": gaps}


def order_row(db, o):
    cl = db.get(Client, o.client_id)
    return {"id": o.id, "role": o.role, "sector": o.sector, "client": cl.name, "client_id": cl.id, "city": o.city, "country": o.country, "pay": money(o.country, o.pay_rate, o.unit),
            "pay_rate": o.pay_rate, "charge_rate": o.charge_rate, "start_date": o.start_date, "weeks": o.weeks, "shift": o.shift, "skills": o.skills, "headcount": o.headcount,
            "filled": o.filled, "status": o.status, "owner": db.get(User, o.owner_id).name}


def matches(db, w, orders=None):
    """Up to five ranked orders, and the reason when there are fewer than three."""
    stop = checks_blocking(db, w)
    if stop:
        return [], "Not shown in any match list until the checks are fixed: " + "; ".join(stop) + "."
    if w.unit != "hour":
        return [], "No open contract (day-rate) orders. Ask the client about an extension, or look at permanent roles."
    offered = {o.order_id for o in db.query(Offer).filter(Offer.worker_id == w.id, Offer.kind == "redeploy", Offer.status.in_(LIVE))}
    orders = orders if orders is not None else db.query(TempOrder).filter_by(status="open").all()
    available, ranked = free_from(w), []
    for o in orders:
        if o.country != w.country or o.filled >= o.headcount or o.id in offered or o.unit != w.unit:
            continue
        s = score(w, o, available)
        if s and s["score"] >= MIN_SCORE:
            ranked.append({**order_row(db, o), **s})
    ranked.sort(key=lambda m: (-m["score"], m["start_date"]))
    top = ranked[:5]
    reason = None
    tip = "Ask the current client about an extension, or look at nearby cities." if w.status == "working" else "New orders appear here as clients send them; nearby cities may help."
    if not top:
        reason = f"No open orders in {REGIONS[w.country]['name']} fit a {w.role}" + (" that are not already offered. " if offered else ". ") + tip
    elif len(top) < 3:
        reason = f"Only {len(top)} open order{'s' * (len(top) != 1)} fit. {tip}"
    return top, reason


def offer_row(db, o):
    w = db.get(Worker, o.worker_id)
    order = db.get(TempOrder, o.order_id) if o.order_id else None
    return {"id": o.id, "kind": o.kind, "worker_id": w.id, "worker": w.name, "status": o.status, "order": order_row(db, order) if order else None, "weeks": o.weeks,
            "created_at": o.created_at, "responded_at": o.responded_at, "reason": o.reason, "confirmed_by": o.confirmed_by, "link": f"/o/{o.token}"}


def worker_row(db, w):
    cl = db.get(Client, w.client_id)
    stop = checks_blocking(db, w)
    n = left(w)
    return {"id": w.id, "name": w.name, "role": w.role, "type": w.type, "sector": w.sector, "skills": w.skills, "client": cl.name, "client_id": cl.id, "city": w.city, "country": w.country,
            "pay": money(w.country, w.rate, w.unit), "start": w.assignment_start, "end": w.assignment_end, "days_left": n, "alert": threshold(n) if w.status == "working" else None,
            "status": w.status, "owner": db.get(User, w.owner_id).name, "owner_id": w.owner_id, "blockers": stop, "free_from": free_from(w)}


@router.get("/overview")
def overview(region: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    flag_ending(db)
    orders = db.query(TempOrder).filter_by(status="open").order_by(TempOrder.start_date).all()
    offers = db.query(Offer).order_by(Offer.id.desc()).all()

    def card(w):
        top, reason = matches(db, w, orders)
        mine = [offer_row(db, o) for o in offers if o.worker_id == w.id and o.status in LIVE + ("declined",)]
        return {**worker_row(db, w), "matches": top, "reason": reason, "offers": mine}

    bench = db.query(Worker).filter(Worker.status == "available")
    if region:
        bench = bench.filter(Worker.country == region)
        orders = [o for o in orders if o.country == region]
    return {"ending": [card(w) for w in ending_workers(db, region)], "bench": [card(w) for w in bench.order_by(Worker.assignment_end.desc())],
            "orders": [order_row(db, o) for o in orders], "alert_days": ALERTS, "offers": [offer_row(db, o) for o in offers[:40] if not region or db.get(Worker, o.worker_id).country == region]}


def get_worker(db, wid):
    w = db.get(Worker, wid)
    if not w:
        raise HTTPException(404, "Worker not found.")
    return w


class OfferIn(BaseModel):
    worker_id: int
    order_id: int


class Draft(BaseModel):
    subject: str
    body: str


@router.post("/offers")
def make_offer(body: OfferIn, db=Depends(get_db), user=Depends(role("consultant"))):
    w, o = get_worker(db, body.worker_id), db.get(TempOrder, body.order_id)
    if not o or o.status != "open" or o.filled >= o.headcount:
        raise HTTPException(409, "That order is no longer open.")
    if o.country != w.country:
        raise HTTPException(409, "That order is in another country.")
    stop = checks_blocking(db, w)
    if stop:
        audit.log(db, "Safety rules", "offer_blocked", "worker", w.id, f"{len(stop)} checks incomplete")
        db.commit()
        raise HTTPException(409, "Cannot offer new work until the checks are fixed: " + "; ".join(stop) + ".")
    if db.query(Offer).filter(Offer.worker_id == w.id, Offer.order_id == o.id, Offer.status.in_(LIVE)).count():
        raise HTTPException(409, "This worker already has an offer for that order.")
    cl, c = db.get(Client, o.client_id), db.get(Candidate, w.candidate_id)
    off = Offer(kind="redeploy", worker_id=w.id, order_id=o.id, status="drafted", token=secrets.token_hex(12), created_at=now())
    db.add(off)
    db.flush()
    link, pay, first = f"/o/{off.token}", money(o.country, o.pay_rate, o.unit), w.name.split()[0]
    ends = f"Your assignment at {db.get(Client, w.client_id).name} ends on {w.assignment_end:%A %d %B}. " if w.status == "working" else ""

    def offline():
        return Draft(subject=f"Your next assignment: {o.role} in {o.city}",
                     body=f"Hi {first},\n\n{ends}We have a {o.role} assignment with {cl.name} in {o.city}, starting {o.start_date:%A %d %B} for about {o.weeks} weeks.\n\n"
                          f"Shift: {o.shift}\nPay: {pay}\n\nCan you let me know if you want it? One click is enough:\n{link}\n\nThanks,\n{user.name}")

    def accept(d):
        if link not in d.body or f"{o.pay_rate:,.2f}" not in d.body:
            raise ValueError("link or pay rate missing")

    d, meta = llm.run(db, module="M11", prompt="redeploy_offer", schema=Draft, offline=offline, accept=accept,
                      inputs={"first_name": first, "current_assignment_end": str(w.assignment_end) if w.status == "working" else None, "role": o.role, "client": cl.name, "city": o.city,
                              "start_date": f"{o.start_date:%A %d %B}", "weeks": o.weeks, "shift": o.shift, "pay_rate": pay, "link": link, "consultant": user.name})
    a = approvals.create(db, user, module="M11", kind="redeploy_offer", title=f"Offer {w.name}: {o.role}, {cl.name}", channel="email", region=w.country, recipient=w.name,
                         recipient_email=c.email, subject=d.subject, body=d.body, meta=meta, object_type="offer", object_id=off.id, payload={"link": link},
                         rule="Message to a current worker about their own next assignment.",
                         evidence=[{"ref": f"ORDER:{o.id}", "label": "Open order", "text": f"{o.role}, {o.city}, from {o.start_date:%d %b}, {pay}, {o.filled} of {o.headcount} filled"},
                                   {"ref": f"ATS:worker {w.id}", "label": "Worker", "text": f"{w.role}, free from {free_from(w):%d %b}, all checks complete"}])
    off.approval_id = a.id
    db.commit()
    return {"approval_id": a.id, "offer_id": off.id}


@approvals.handler("redeploy_offer")
def _offer(db, a, user):
    off = db.get(Offer, a.object_id)
    o, w = db.get(TempOrder, off.order_id), db.get(Worker, off.worker_id)
    if off.status != "drafted":
        raise approvals.Blocked(f"This offer is {off.status}.")
    if checks_blocking(db, w):
        raise approvals.Blocked("A compliance check has expired or is missing since the draft, so the offer was not sent.")
    if o.status != "open" or o.filled >= o.headcount:
        raise approvals.Blocked("The order has been filled since the draft, so the offer was not sent.")
    out = approvals.send(db, a)
    off.status = "sent"
    ats.log_activity(db, "worker", w.id, f"Offered order {o.id}: {o.role}")
    return out


@approvals.on_reject("redeploy_offer")
@approvals.on_reject("extension_request")
def _offer_rejected(db, a, user):
    db.get(Offer, a.object_id).status = "withdrawn"


class ExtensionIn(BaseModel):
    worker_id: int
    weeks: int


@router.post("/extensions")
def ask_extension(body: ExtensionIn, db=Depends(get_db), user=Depends(role("consultant"))):
    w = get_worker(db, body.worker_id)
    if w.status != "working":
        raise HTTPException(409, "Only a current assignment can be extended.")
    if not 1 <= body.weeks <= 26:
        raise HTTPException(422, "Choose between 1 and 26 weeks.")
    if db.query(Offer).filter(Offer.worker_id == w.id, Offer.kind == "extension", Offer.status.in_(LIVE)).count():
        raise HTTPException(409, "An extension request is already open for this worker.")
    cl = db.get(Client, w.client_id)
    k = db.query(Contact).filter_by(client_id=cl.id).order_by(Contact.id).first()
    off = Offer(kind="extension", worker_id=w.id, weeks=body.weeks, status="drafted", token=secrets.token_hex(12), created_at=now())
    db.add(off)
    db.flush()
    link, new_end = f"/o/{off.token}", w.assignment_end + timedelta(weeks=body.weeks)
    a = approvals.create(db, user, module="M11", kind="extension_request", title=f"Ask {cl.name} to extend {w.name} by {body.weeks} weeks", channel="email", region=w.country,
                         recipient=k.name, recipient_email=k.email, subject=f"Extend {w.name.split()[0]}'s assignment?",
                         body=f"Hi {k.name.split()[0]},\n\n{w.name}'s assignment as {w.role} is due to end on {w.assignment_end:%A %d %B}. Would you like to extend it by {body.weeks} weeks, "
                              f"to {new_end:%A %d %B}, on the same rate and shift?\n\nOne click is enough:\n{link}\n\nThanks,\n{user.name}\n{AGENCY['agency']['name']}",
                         object_type="offer", object_id=off.id, payload={"link": link}, rule="Existing client. Question about its own current assignment.",
                         evidence=[{"ref": f"ATS:worker {w.id}", "label": "Assignment", "text": f"{w.role}, {w.assignment_start:%d %b} to {w.assignment_end:%d %b %Y}"}],
                         meta={"model": "approved template", "prompt_version": "extension_request@1.0"})
    off.approval_id = a.id
    db.commit()
    return {"approval_id": a.id, "offer_id": off.id}


@approvals.handler("extension_request")
def _extension(db, a, user):
    off = db.get(Offer, a.object_id)
    if off.status != "drafted":
        raise approvals.Blocked(f"This request is {off.status}.")
    out = approvals.send(db, a)
    off.status = "sent"
    ats.log_activity(db, "worker", off.worker_id, f"Extension of {off.weeks} weeks requested from the client")
    return out


def get_offer(db, oid):
    off = db.get(Offer, oid)
    if not off:
        raise HTTPException(404, "Offer not found.")
    return off


@router.post("/offers/{oid}/confirm")
def confirm(oid: int, db=Depends(get_db), user=Depends(role("consultant", "owner"))):
    """The only place an assignment changes. It needs an accepted offer and a person to confirm it."""
    off = get_offer(db, oid)
    if off.status != "accepted":
        raise HTTPException(409, "Only an accepted offer can be confirmed." if off.status != "confirmed" else "Already confirmed.")
    w = db.get(Worker, off.worker_id)
    if off.kind == "extension":
        new_end = w.assignment_end + timedelta(weeks=off.weeks)
        ats.write(db, "worker", w.id, {"assignment_end": new_end})
        detail = f"Assignment extended to {new_end:%d %b %Y}"
    else:
        o = db.get(TempOrder, off.order_id)
        stop = checks_blocking(db, w)
        if stop:
            raise HTTPException(409, "Cannot confirm until the checks are fixed: " + "; ".join(stop) + ".")
        if o.status != "open" or o.filled >= o.headcount:
            raise HTTPException(409, "The order was filled in the meantime.")
        start = max(o.start_date, free_from(w))
        ats.write(db, "worker", w.id, {"client_id": o.client_id, "role": o.role, "rate": o.pay_rate, "charge_rate": o.charge_rate, "city": o.city, "sector": o.sector, "shift": o.shift,
                                       "assignment_start": start, "assignment_end": start + timedelta(weeks=o.weeks), "status": "working"})
        filled = o.filled + 1
        ats.write(db, "temp_order", o.id, {"filled": filled, "status": "filled" if filled >= o.headcount else "open"})
        for other in db.query(Offer).filter(Offer.worker_id == w.id, Offer.id != off.id, Offer.status.in_(LIVE)):
            other.status = "withdrawn"
            for a in db.query(Approval).filter_by(object_type="offer", object_id=other.id, status="pending"):
                a.status, a.result, a.decided_by, a.decided_at = "withdrawn", "Another offer was confirmed", "Redeployment", now()
        detail = f"Moved to order {o.id}: {o.role}, from {start:%d %b %Y}"
    off.status, off.confirmed_by = "confirmed", user.name
    audit.log(db, user, "assignment_confirmed", "worker", w.id, detail)
    db.commit()
    return offer_row(db, off)


@router.post("/offers/{oid}/withdraw")
def withdraw(oid: int, db=Depends(get_db), user=Depends(role("consultant"))):
    off = get_offer(db, oid)
    if off.status not in LIVE:
        raise HTTPException(409, f"This offer is {off.status}.")
    off.status = "withdrawn"
    for a in db.query(Approval).filter_by(object_type="offer", object_id=off.id, status="pending"):
        a.status, a.result, a.decided_by, a.decided_at = "withdrawn", "Offer withdrawn", user.name, now()
    audit.log(db, user, "offer_withdrawn", "worker", off.worker_id, f"Offer {off.id} withdrawn")
    db.commit()
    return offer_row(db, off)


# --- One-click answers: the worker to an offer, the client to an extension ---------------------

def offers_for(db, w):
    out = []
    for off in db.query(Offer).filter_by(worker_id=w.id, kind="redeploy", status="sent"):
        o = db.get(TempOrder, off.order_id)
        out.append({"link": f"/o/{off.token}", "role": o.role, "city": o.city, "start_date": o.start_date, "pay": money(o.country, o.pay_rate, o.unit)})
    return out


def by_token(db, token):
    off = db.query(Offer).filter_by(token=token).first() if token else None
    if not off or off.status in ("drafted",):
        raise HTTPException(404, "This link is not valid.")
    return off


@public.get("/offer/{token}")
def offer_page(token: str, db=Depends(get_db)):
    off = by_token(db, token)
    w = db.get(Worker, off.worker_id)
    base = {"agency": AGENCY["agency"]["name"], "kind": off.kind, "status": off.status, "consultant": db.get(User, w.owner_id).name}
    if off.kind == "extension":
        return {**base, "worker": w.name, "role": w.role, "client": db.get(Client, w.client_id).name, "current_end": w.assignment_end,
                "new_end": w.assignment_end + timedelta(weeks=off.weeks), "weeks": off.weeks}
    o = db.get(TempOrder, off.order_id)
    return {**base, "name": w.name.split()[0], "role": o.role, "client": db.get(Client, o.client_id).name, "city": o.city, "start_date": o.start_date, "weeks": o.weeks,
            "shift": o.shift, "pay": money(o.country, o.pay_rate, o.unit)}


class Answer(BaseModel):
    answer: str
    reason: str = ""


@public.post("/offer/{token}")
def answer(token: str, body: Answer, db=Depends(get_db)):
    off = by_token(db, token)
    if body.answer not in ("accept", "decline"):
        raise HTTPException(422, "Choose Accept or Decline.")
    want = "accepted" if body.answer == "accept" else "declined"
    if off.status == want:
        return {"ok": True, "status": off.status}
    if off.status != "sent":
        raise HTTPException(409, "This offer has closed. Please contact your consultant." if off.kind == "redeploy" else "This request has closed. Please contact us.")
    off.status, off.responded_at, off.reason = want, now(), body.reason.strip()[:200] or None
    w = db.get(Worker, off.worker_id)
    who = "Worker" if off.kind == "redeploy" else "Client contact"
    what = "the offer" if off.kind == "redeploy" else f"the {off.weeks}-week extension"
    db.add(Task(owner_id=w.owner_id, title=f"{w.name}: {'accepted' if want == 'accepted' else 'declined'} {what}" if off.kind == "redeploy" else
                f"{db.get(Client, w.client_id).name} {want} {what} for {w.name}", module="M11", at=now(),
                detail="Open Redeployment and confirm the assignment." if want == "accepted" else (off.reason or "No reason given.")))
    audit.log(db, who, "offer_" + want, "worker", w.id, f"{off.kind.capitalize()} {off.id} {want}", actor_type="external", client_id=w.client_id)
    db.commit()
    return {"ok": True, "status": off.status}
