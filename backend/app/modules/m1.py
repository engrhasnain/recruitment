"""M1 Client pipeline engine: lapsed clients, hiring signals, outreach drafts, replies."""
import re
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func

from ..adapters.ats import ats
from ..adapters.enrichment import contact_data
from ..core import approvals, audit, llm, regions
from ..core.match import an, months_since
from ..core.security import current_user, role
from ..db import get_db, now
from ..models import Approval, Client, Contact, HiringSignal, Job, Message, Placement, Submission, Suppression, Task, Timing, User
from ..settings import AGENCY, REGIONS

router = APIRouter(prefix="/m1", tags=["M1 Client pipeline"])
CFG = AGENCY["m1"]


def mine(db, months=None, region=None):
    """Ranks quiet clients. Value is fees paid, discounted the longer the client has been silent."""
    months = months or CFG["lapsed_after_months"]
    last_sub = dict(db.query(Submission.client_id, func.max(Submission.sent_at)).group_by(Submission.client_id).all())
    open_jobs = {c for (c,) in db.query(Job.client_id).filter(Job.status == "open")}
    signals = {}
    for s in db.query(HiringSignal).order_by(HiringSignal.seen_on):
        signals[s.client_id] = s
    owners = {u.id: u.name for u in db.query(User)}
    q = db.query(Client.id, func.count(Placement.id), func.sum(Placement.fee), func.max(Placement.offer_accepted_at)).join(Placement).group_by(Client.id)
    stats = {cid: (n, fees, last) for cid, n, fees, last in q}
    fx = {"GB": 1, "US": 0.78, "DE": 0.85, "NL": 0.85}   # demo-only rates, used for ranking and never shown
    rows = []
    for c in db.query(Client):
        if c.id not in stats or (region and c.country != region) or c.id in open_jobs:
            continue
        n, fees, last = stats[c.id]
        last_contact = max(last, last_sub.get(c.id, last))
        quiet = months_since(last_contact)
        if quiet < months:
            continue
        sig = signals.get(c.id)
        score = fees * fx[c.country] * (0.97 ** (quiet - months)) * (1.35 if sig else 1)
        rows.append({"id": c.id, "name": c.name, "sector": c.sector, "city": c.city, "country": c.country, "placements": n, "fees": fees,
                     "fees_text": regions.money(c.country, fees), "last_placement": last.date(), "last_contact": last_contact.date(), "quiet_months": quiet,
                     "owner": owners[c.owner_id], "signal": {"headline": sig.headline, "source": sig.source, "seen_on": sig.seen_on} if sig else None, "_s": score,
                     "reason": f"{n} placement{'s' * (n != 1)} worth {regions.money(c.country, fees)}, quiet for {quiet} months" + (f", and {sig.headline[len(c.name) + 1:]}" if sig else "")})
    rows.sort(key=lambda x: -x["_s"])
    top = rows[0]["_s"] if rows else 1
    for i, x in enumerate(rows, 1):
        x["rank"], x["score"] = i, max(1, round(x.pop("_s") / top * 100))
    return rows


@router.get("/lapsed")
def lapsed(region: str | None = None, months: int | None = None, db=Depends(get_db), user=Depends(current_user)):
    if region and region not in REGIONS:
        raise HTTPException(422, "Unknown region.")
    t = time.perf_counter()
    rows = mine(db, months, region)
    secs = time.perf_counter() - t
    total = db.query(func.count(Placement.id)).scalar()
    db.add(Timing(task="lapsed_client_research", seconds=secs))
    db.commit()
    return {"seconds": round(secs, 2), "placements_scanned": total, "found": len(rows), "clients": rows[:CFG["top_n"]], "months": months or CFG["lapsed_after_months"]}


def channel_for(db, k, country):
    if regions.suppressed(db, k.email):
        return "blocked", "This contact opted out. They are suppressed in every sequence."
    return regions.b2b_channel(country, email_consent=k.email_consent, sole_trader=k.sole_trader)


@router.get("/clients/{cid}")
def client(cid: int, db=Depends(get_db), user=Depends(current_user)):
    c = db.get(Client, cid)
    if not c:
        raise HTTPException(404, "Client not found.")
    ps = db.query(Placement).filter_by(client_id=cid).order_by(Placement.offer_accepted_at.desc()).all()
    out = []
    for k in db.query(Contact).filter_by(client_id=cid):
        ch, why = channel_for(db, k, c.country)
        sent = db.query(Message).filter_by(email=k.email, direction="out", module="M1").count()
        pending = db.query(Approval).filter_by(recipient_email=k.email, module="M1", status="pending").count()
        out.append({"id": k.id, "name": k.name, "role": k.role, "email": k.email, "phone": k.phone, "sole_trader": k.sole_trader, "email_consent": k.email_consent,
                    "channel": ch, "why": why, "touches": sent, "pending": pending})
    msgs = db.query(Message).filter(Message.email.in_([x["email"] for x in out])).order_by(Message.id.desc()).limit(10)
    return {"id": c.id, "name": c.name, "country": c.country, "sector": c.sector, "city": c.city, "fee_pct": c.fee_pct, "terms": c.terms_version,
            "owner": db.get(User, c.owner_id).name, "contacts": out, "max_touches": CFG["max_touches"],
            "placements": [{"id": p.id, "title": p.title, "date": p.offer_accepted_at.date(), "fee": regions.money(p.country, p.fee), "candidate": p.candidate_name} for p in ps[:8]],
            "signals": [{"id": s.id, "headline": s.headline, "source": s.source, "seen_on": s.seen_on} for s in db.query(HiringSignal).filter_by(client_id=cid)],
            "messages": [{"id": m.id, "direction": m.direction, "channel": m.channel, "subject": m.subject, "body": m.body, "at": m.at, "label": m.label, "email": m.email} for m in msgs]}


@router.post("/contacts/{kid}/lookup")
def lookup(kid: int, db=Depends(get_db), user=Depends(role("consultant"))):
    """Fills a missing phone number from the agency's data provider and writes it to the ATS with its source."""
    k = db.get(Contact, kid)
    if not k:
        raise HTTPException(404, "Contact not found.")
    if regions.suppressed(db, k.email):
        raise HTTPException(409, "This contact opted out, so nothing was looked up.")
    if k.phone:
        raise HTTPException(409, "This contact already has a phone number.")
    found = contact_data.lookup(k, db.get(Client, k.client_id).country)
    if not found:
        return {"found": False, "source": contact_data.name}
    ats.write(db, "contact", k.id, found)
    audit.log(db, user, "contact_enriched", "contact", k.id, f"Phone number added. Source: {contact_data.name}", client_id=k.client_id)
    db.commit()
    return {"found": True, "source": contact_data.name}


class Outreach(BaseModel):
    subject: str
    body: str


def compose(db, user, c, k, channel, country, touch):
    p = db.query(Placement).filter_by(client_id=c.id).order_by(Placement.offer_accepted_at.desc()).first()
    s = db.query(HiringSignal).filter_by(client_id=c.id).order_by(HiringSignal.seen_on.desc()).first()
    ev = [{"ref": f"ATS:placement {p.id}", "label": "Past placement", "text": f"{p.title}, accepted {p.offer_accepted_at:%B %Y}, fee {regions.money(p.country, p.fee)}"}]
    if s:
        ev.append({"ref": f"SIGNAL:{s.id}", "label": s.source, "text": f"{s.headline} (seen {s.seen_on:%d %b %Y})"})
    news = f"I saw that {s.headline[0].lower() + s.headline[1:] if not s.headline.startswith(c.name) else s.headline}." if s else f"I have not spoken to {c.name} for a while and wanted to check in."
    past = f"We placed {an(p.title)} with you in {p.offer_accepted_at:%B %Y}"
    ask = {1: "Would a 15-minute call next week be useful?", 2: "Is there someone else on the team I should speak to about this?",
           3: "If now is not the right time, tell me when to get back in touch and I will leave it there."}[touch]

    def offline():
        body = (f"Hi {k.name.split()[0]},\n\n{news}\n\n{past}, so I know the kind of person who does well with your team. "
                f"If you are hiring in {c.sector.lower()} this quarter, I can send two or three people worth meeting.\n\n{ask}\n\nBest wishes,\n{user.name}\n{AGENCY['agency']['name']}")
        if channel == "linkedin_task":
            body = f"Hi {k.name.split()[0]}, {news[0].lower() + news[1:] if not news.startswith('I ') else news} {past}. {ask}\n{user.name}, {AGENCY['agency']['name']}"
        return Outreach(subject=f"{c.name}: {p.title} and your {c.sector.lower()} hiring" if touch == 1 else f"Following up: {c.name}", body=body)

    d, meta = llm.run(db, module="M1", prompt="bd_outreach", schema=Outreach, offline=offline,
                      inputs={"first_name": k.name.split()[0], "client": c.name, "sector": c.sector, "touch_number": touch, "channel": channel, "consultant": user.name,
                              "agency": AGENCY["agency"]["name"], "facts": ev})
    body = d.body + (regions.footer(country) if channel == "email" else "")
    return d.subject, body, ev, meta


class DraftIn(BaseModel):
    contact_id: int
    preview_country: str | None = None


def load(db, body):
    k = db.get(Contact, body.contact_id)
    if not k:
        raise HTTPException(404, "Contact not found.")
    if body.preview_country and body.preview_country not in REGIONS:
        raise HTTPException(422, "Unknown region.")
    return k, db.get(Client, k.client_id)


@router.post("/preview")
def preview(body: DraftIn, db=Depends(get_db), user=Depends(role("consultant"))):
    """Region switch: shows how the same contact would be handled under another country's rules. Saves nothing."""
    k, c = load(db, body)
    country = body.preview_country or c.country
    if regions.suppressed(db, k.email):
        channel, why = channel_for(db, k, country)
    else:   # consent belongs to the real contact, so a what-if uses a contact without consent
        channel, why = regions.b2b_channel(country, email_consent=k.email_consent if country == c.country else False, sole_trader=k.sole_trader)
    if channel == "blocked":
        return {"channel": channel, "why": why, "country": country, "actual": country == c.country}
    subject, text, ev, meta = compose(db, user, c, k, channel, country, 1)
    db.commit()
    return {"channel": channel, "why": why, "country": country, "actual": country == c.country, "subject": subject if channel == "email" else "", "body": text, "evidence": ev, "meta": meta}


@router.post("/draft")
def draft(body: DraftIn, db=Depends(get_db), user=Depends(role("consultant"))):
    k, c = load(db, body)
    started = time.perf_counter()
    channel, why = channel_for(db, k, c.country)
    if channel == "blocked":
        raise HTTPException(409, why)
    if db.query(Approval).filter_by(recipient_email=k.email, module="M1", status="pending").first():
        raise HTTPException(409, "A draft for this contact is already waiting for approval.")
    touch = db.query(Message).filter_by(email=k.email, direction="out", module="M1").count() + 1
    if touch > CFG["max_touches"]:
        raise HTTPException(409, f"This contact has already had {CFG['max_touches']} messages. Leave it there or call them.")
    subject, text, ev, meta = compose(db, user, c, k, channel, c.country, touch)
    email = channel == "email"
    a = approvals.create(db, user, module="M1", kind="outreach", title=f"{'Email' if email else 'LinkedIn task'} to {k.name}, {c.name}", channel=channel, region=c.country,
                         recipient=k.name, recipient_email=k.email, subject=subject if email else "", body=text, evidence=ev, rule=why, object_type="client", object_id=c.id,
                         meta=meta, payload={"contact_id": k.id, "touch": touch})
    db.add(Timing(task="outreach_draft", seconds=time.perf_counter() - started))
    db.commit()
    return {"approval_id": a.id, "channel": channel}


@approvals.handler("outreach")
def _send(db, a, user):
    k = db.get(Contact, a.payload["contact_id"])
    c = db.get(Client, k.client_id)
    channel, why = channel_for(db, k, c.country)
    if a.channel == "email" and channel != "email":
        raise approvals.Blocked(why)
    if a.channel == "linkedin_task":
        if regions.suppressed(db, k.email):
            raise approvals.Blocked("This person has opted out.")
        db.add(Task(owner_id=a.owner_id, title=f"Message {k.name} on LinkedIn", detail=a.body, module="M1", at=now()))
        ats.log_activity(db, "client", c.id, f"LinkedIn task created for contact {k.id}")
        return "LinkedIn task created for the consultant to send by hand"
    out = approvals.send(db, a)
    ats.log_activity(db, "client", c.id, f"Outreach email sent to contact {k.id}, touch {a.payload['touch']}")
    return out


class Reply(BaseModel):
    email: str
    text: str


class ReplyClass(BaseModel):
    label: str


LABELS = {"interested": "Interested", "not_now": "Not now", "unsubscribe": "Unsubscribe", "out_of_office": "Out of office"}


def classify(text):
    t = text.lower()
    if re.search(r"\b(stop|unsubscribe|remove me|opt out|do not contact|don't contact|take me off)\b", t):
        return "unsubscribe"
    if re.search(r"out of (the )?office|annual leave|on leave|on holiday|back on", t):
        return "out_of_office"
    if re.search(r"not (right )?now|no need|next (quarter|year)|not hiring|not looking|maybe later|no thanks", t):
        return "not_now"
    return "interested"


@router.post("/replies")
def reply(body: Reply, db=Depends(get_db), user=Depends(role("consultant"))):
    """Simulates a reply arriving in the consultant's mailbox."""
    email, text = body.email.lower().strip(), body.text.strip()
    k = db.query(Contact).filter(func.lower(Contact.email) == email).first()
    if not k or not text:
        raise HTTPException(422, "Choose a contact and type a reply.")
    if not db.query(Message).filter_by(email=email, direction="out", module="M1").first():
        raise HTTPException(409, "This contact has not been emailed yet, so there is nothing to reply to.")
    c = db.get(Client, k.client_id)

    def accept(o):
        if o.label not in LABELS:
            raise ValueError("unknown label")

    d, meta = llm.run(db, module="M1", prompt="reply_class", schema=ReplyClass, inputs={"reply": text}, offline=lambda: ReplyClass(label=classify(text)), accept=accept)
    label = "unsubscribe" if classify(text) == "unsubscribe" else d.label   # an opt-out is honoured even if the model disagrees
    db.add(Message(direction="in", channel="email", party=k.name, email=email, body=text, label=LABELS[label], at=now(), module="M1"))
    if label == "unsubscribe":
        db.add(Suppression(email=email, reason="Unsubscribe reply", source="M1 reply", at=now()))
        db.flush()
        n = 0
        for a in db.query(Approval).filter(Approval.recipient_email == k.email, Approval.status == "pending"):
            a.status, a.result, a.decided_by, a.decided_at = "withdrawn", "Contact opted out", "Safety rules", now()
            audit.log(db, "Safety rules", "draft_withdrawn", "approval", a.id, "Contact opted out")
            n += 1
        done = f"Suppressed in every sequence straight away. {n} waiting draft{'s' * (n != 1)} withdrawn."
        audit.log(db, "Reply handler", "contact_suppressed", "contact", k.id, "Unsubscribe reply honoured", client_id=c.id)
    else:
        titles = {"interested": f"Call {k.name} at {c.name}: interested", "not_now": f"Check back with {k.name} at {c.name} in 3 months", "out_of_office": f"Try {k.name} again when they return"}
        db.add(Task(owner_id=user.id, title=titles[label], detail=text, module="M1", at=now()))
        done = f"Task created: {titles[label]}."
        audit.log(db, "Reply handler", "reply_classified", "contact", k.id, LABELS[label], client_id=c.id, model=meta["model"], prompt_version=meta["prompt_version"])
    ats.log_activity(db, "contact", k.id, f"Reply received: {LABELS[label]}")
    db.commit()
    return {"label": LABELS[label], "result": done}
