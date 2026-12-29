"""M10 Timesheets, invoicing and credit control.

Checks timesheets, drafts invoices and reminders, and exports files for payroll and accounts.
It never moves money, never submits payroll and never calculates tax: amounts are net, and the
accounting system adds tax when it issues the formal invoice. Finance approves every invoice and
every escalation before anything leaves the agency.
"""
import csv
import io
import re
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from ..adapters.ats import ats
from ..core import approvals, audit, llm
from ..core.money import money
from ..core.security import current_user, role
from ..db import get_db, now
from ..models import Approval, Candidate, Client, Contact, Invoice, Task, Timesheet, User, Worker
from ..settings import AGENCY, REGIONS, TEMP

router = APIRouter(prefix="/m10", tags=["M10 Timesheets and invoicing"])
public = APIRouter(prefix="/public", tags=["Worker and client pages"])
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DESK = ("consultant", "finance")
BUCKETS = ["current", "1-30", "31-60", "61-90", "90+"]
MARGIN_NOTE = "Gross margin before employer costs (holiday pay, employer taxes or social charges, pension)."


def open_week(d=None):
    """The last full Monday to Sunday week: the one being processed now."""
    d = d or now().date()
    return d - timedelta(days=d.weekday() + 1)


def cutoff(week):
    return datetime.combine(week + timedelta(days=1), time(TEMP["cutoff"]["hour"]))


def sym(country):
    return REGIONS[country]["symbol"]


def unit_word(unit, n=2):
    return ("hour" if unit == "hour" else "day") + ("s" if n != 1 else "")


def rate_txt(country, rate, unit):
    return f"{sym(country)}{rate:,.2f}/{'hr' if unit == 'hour' else 'day'}"


def approver(db, client_id):
    return db.query(Contact).filter_by(client_id=client_id).order_by(Contact.id).first()


def accounts(db, client_id):
    return db.query(Contact).filter_by(client_id=client_id).order_by(Contact.id.desc()).first()


def check(s, w, earlier):
    """The validation rules. `earlier` holds the other live sheets for the same worker and week.
    Returns plain-language reasons; an empty list means the sheet passed."""
    if s.status == "void" or s.resolution:
        return []
    out = []
    if not s.hours:
        out.append("No hours entered")
    if s.unit == "hour" and s.hours > w.max_hours:
        out.append(f"{s.hours:g} hours is over the {w.max_hours:g}-hour weekly limit" + ("" if w.opted_out else " and there is no signed opt-out"))
    if s.unit == "day" and s.hours > 6:
        out.append(f"{s.hours:g} days in one week")
    if s.client_id == w.client_id:    # rate and dates belong to this assignment; older sheets for an earlier one are not compared
        if abs(s.rate - w.rate) > 0.004:
            out.append(f"Pay rate {rate_txt(w.country, s.rate, s.unit)} does not match the assignment rate {rate_txt(w.country, w.rate, w.unit)}")
        monday = s.week_ending - timedelta(days=6)
        for k, h in enumerate(s.days or []):
            day = monday + timedelta(days=k)
            if h and day < w.assignment_start:
                out.append(f"Hours on {day:%a %d %b}, before the assignment started on {w.assignment_start:%a %d %b}")
            elif h and day > w.assignment_end:
                out.append(f"Hours on {day:%a %d %b}, after the assignment ended on {w.assignment_end:%a %d %b}")
    first = next((e for e in earlier if e.id < s.id), None)
    if first:
        out.append(f"Same worker and week as timesheet {first.id} ({first.source}, {first.submitted_at:%d %b %H:%M})")
    return out


def flag_map(db, sheets):
    workers = {w.id: w for w in db.query(Worker)}
    groups = {}
    for s in sheets:
        if s.status != "void":
            groups.setdefault((s.worker_id, s.week_ending), []).append(s)
    return {s.id: check(s, workers[s.worker_id], groups.get((s.worker_id, s.week_ending), [])) for s in sheets}, workers


def expected(db, week):
    """Workers whose assignment covers part of the week."""
    monday = week - timedelta(days=6)
    return [w for w in db.query(Worker).filter(Worker.assignment_start <= week, Worker.assignment_end >= monday)]


def pending_ids(db, kind, key="object_id"):
    return {(a.object_id if key == "object_id" else a.payload.get(key)) for a in db.query(Approval).filter_by(kind=kind, status="pending")}


def sheet_row(db, s, w, flags, names):
    cl = names[s.client_id]
    return {"id": s.id, "worker_id": w.id, "worker": w.name, "type": w.type, "role": w.role, "client_id": s.client_id, "client": cl.name, "country": cl.country, "sym": sym(cl.country),
            "unit": s.unit, "days": s.days, "hours": s.hours, "rate": s.rate, "charge_rate": s.charge_rate, "pay": float(money(s.hours, s.rate)), "charge": float(money(s.hours, s.charge_rate)),
            "status": s.status, "source": s.source, "submitted_at": s.submitted_at, "approved_by": s.approved_by, "approved_at": s.approved_at, "week_ending": s.week_ending,
            "flags": flags, "resolution": s.resolution, "resolved_by": s.resolved_by, "note": s.note, "invoice_id": s.invoice_id}


@router.get("/overview")
def overview(week: date | None = None, region: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    week = week or open_week()
    clients = {c.id: c for c in db.query(Client)}
    sheets = db.query(Timesheet).filter(Timesheet.week_ending == week).order_by(Timesheet.id).all()
    flags, workers = flag_map(db, sheets)
    if region:
        sheets = [s for s in sheets if clients[s.client_id].country == region]
    rows = [sheet_row(db, s, workers[s.worker_id], flags[s.id], clients) for s in sheets]
    have = {s.worker_id for s in sheets if s.status != "void"}
    chasing, nudging = pending_ids(db, "timesheet_chase"), pending_ids(db, "approval_chase")
    missing = [{"worker_id": w.id, "worker": w.name, "role": w.role, "client": clients[w.client_id].name, "country": w.country, "type": w.type, "chasing": w.id in chasing,
                "owner": db.get(User, w.owner_id).name} for w in expected(db, week) if w.id not in have and (not region or w.country == region)]
    live = [r for r in rows if r["status"] != "void"]
    ready = {}
    for r in live:
        c = ready.setdefault(r["client_id"], {"client_id": r["client_id"], "client": r["client"], "country": r["country"], "sym": r["sym"], "ready": 0, "held": [], "net": 0.0, "invoiced": 0})
        if r["invoice_id"]:
            c["invoiced"] += 1
        elif r["status"] == "approved" and not r["flags"]:
            c["ready"] += 1
            c["net"] = round(c["net"] + r["charge"], 2)
        else:
            c["held"].append(f"{r['worker']}: " + ("; ".join(r["flags"]) if r["flags"] else "waiting for client approval" if r["status"] == "submitted" else r["status"]))
    invoices = db.query(Invoice).filter(Invoice.week_ending == week, Invoice.status != "void").all()
    return {"week": week, "monday": week - timedelta(days=6), "cutoff": cutoff(week), "cutoff_passed": now() >= cutoff(week), "cutoff_text": TEMP["cutoff"]["text"],
            "counts": {"expected": len([w for w in expected(db, week) if not region or w.country == region]), "received": len(live),
                       "approved": sum(r["status"] == "approved" for r in live), "awaiting": sum(r["status"] == "submitted" for r in live), "queried": sum(r["status"] == "queried" for r in live),
                       "missing": len(missing), "flagged": sum(bool(r["flags"]) for r in live)},
            "sheets": rows, "missing": missing, "awaiting_clients": sorted({r["client_id"] for r in live if r["status"] == "submitted"} - nudging),
            "ready": sorted(ready.values(), key=lambda c: -c["ready"]), "margin": margin(db, week, region), "margin_note": MARGIN_NOTE,
            "invoices": [inv_row(db, i, clients) for i in invoices], "limits": TEMP["hours_limit"]["text"]}


@router.get("/check")
def check_all(db=Depends(get_db), user=Depends(current_user)):
    """Runs every rule over every stored timesheet."""
    sheets = db.query(Timesheet).order_by(Timesheet.id).all()
    flags, workers = flag_map(db, sheets)
    hit = [{"id": s.id, "worker": workers[s.worker_id].name, "week_ending": s.week_ending, "flags": flags[s.id]} for s in sheets if flags[s.id]]
    return {"checked": len(sheets), "flagged": hit}


def margin(db, week, region=None):
    units = {}
    for s in db.query(Timesheet).filter(Timesheet.week_ending == week, Timesheet.status != "void"):
        units[s.worker_id] = max(units.get(s.worker_id, 0), s.hours)
    out = []
    for w in db.query(Worker).filter(Worker.status == "working").order_by(Worker.id):
        if region and w.country != region:
            continue
        per = float(money(1, w.charge_rate) - money(1, w.rate))
        u = units.get(w.id, 0)
        out.append({"worker_id": w.id, "worker": w.name, "role": w.role, "type": w.type, "client": db.get(Client, w.client_id).name, "country": w.country, "sym": sym(w.country), "unit": w.unit,
                    "pay_rate": w.rate, "charge_rate": w.charge_rate, "margin_per_unit": per, "margin_pct": round(100 * per / w.charge_rate, 1) if w.charge_rate else 0,
                    "units": u, "gross_margin": float(money(u, w.charge_rate) - money(u, w.rate))})
    return out


# --- Corrections and approvals recorded by the desk ----------------------------------------------

def get_sheet(db, sid):
    s = db.get(Timesheet, sid)
    if not s:
        raise HTTPException(404, "Timesheet not found.")
    return s


class Resolve(BaseModel):
    action: str   # accept | correct | void
    note: str = ""
    days: list[float] | None = None
    fix_rate: bool = False


@router.post("/sheets/{sid}/resolve")
def resolve(sid: int, body: Resolve, db=Depends(get_db), user=Depends(role(*DESK))):
    s = get_sheet(db, sid)
    w = db.get(Worker, s.worker_id)
    if s.invoice_id:
        raise HTTPException(409, "This timesheet is already on an invoice.")
    note = body.note.strip()[:300]
    if body.action == "void":
        s.status, s.resolution, s.resolved_by, s.note = "void", "voided", user.name, note or "Voided"
        detail = "Voided" + (f": {note}" if note else "")
    elif body.action == "accept":
        if not note:
            raise HTTPException(422, "Write why this is correct, for example who confirmed it.")
        s.resolution, s.resolved_by, s.note = "accepted", user.name, note
        detail = f"Flag accepted: {note}"
    elif body.action == "correct":
        changed = []
        if body.fix_rate and s.rate != w.rate:
            changed.append(f"pay rate {s.rate:.2f} to {w.rate:.2f}")
            s.rate, s.charge_rate = w.rate, w.charge_rate
        if body.days is not None:
            if len(body.days) != 7 or any(d < 0 or d > 24 for d in body.days):
                raise HTTPException(422, "Enter seven days, each between 0 and 24.")
            changed.append(f"{s.hours:g} to {sum(body.days):g} {unit_word(s.unit)}")
            s.days, s.hours, s.status, s.approved_by, s.approved_at = list(body.days), float(sum(body.days)), "submitted", None, None   # new hours need the client again
        if not changed:
            raise HTTPException(422, "Nothing to correct.")
        s.resolution, s.resolved_by, s.note = "corrected", user.name, note or "Corrected: " + ", ".join(changed)
        detail = "Corrected: " + ", ".join(changed)
    else:
        raise HTTPException(422, "Choose accept, correct or void.")
    audit.log(db, user, "timesheet_resolved", "timesheet", s.id, detail, client_id=s.client_id)
    db.commit()
    return {"ok": True, "status": s.status, "resolution": s.resolution}


class Recorded(BaseModel):
    note: str = ""


@router.post("/sheets/{sid}/client-approved")
def client_approved(sid: int, body: Recorded, db=Depends(get_db), user=Depends(role(*DESK))):
    """The client approved by email or phone; the desk records it."""
    s = get_sheet(db, sid)
    if s.status != "submitted":
        raise HTTPException(409, f"This timesheet is {s.status}.")
    k = approver(db, s.client_id)
    s.status, s.approved_by, s.approved_at = "approved", f"{k.name} (by email, recorded by {user.name})", now()
    audit.log(db, user, "timesheet_approved", "timesheet", s.id, f"Client approval recorded{': ' + body.note.strip()[:200] if body.note.strip() else ''}", client_id=s.client_id)
    db.commit()
    return {"ok": True}


# --- Timesheets sent as text: extracted, then checked by a person before saving -------------------

class Pasted(BaseModel):
    text: str


class Extracted(BaseModel):
    worker_name: str | None = None
    week_ending: str | None = None
    days: list[float | None] = []
    warnings: list[str] = []


DAY_RE = {k: re.compile(rf"\b{k}[a-z]*\.?\s*[:\-=]?\s*(\d{{1,2}}(?:[.,]\d{{1,2}})?)\s*(?:h|hrs?|hours?)?\b", re.I) for k in DAYS}
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_text(text, names):
    """Offline extractor: day names followed by numbers, a date, and a known worker name."""
    warn, days = [], []
    for k in DAYS:
        m = DAY_RE[k].search(text)
        days.append(float(m.group(1).replace(",", ".")) if m else 0.0)
    if not any(days):
        warn.append("No hours found next to day names.")
    week = None
    m = re.search(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})\b", text)
    m2 = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:\s+(\d{4}))?", text, re.I)
    try:
        if m:
            y = int(m.group(3))
            week = date(y + 2000 if y < 100 else y, int(m.group(2)), int(m.group(1)))
        elif m2:
            week = date(int(m2.group(3) or now().year), MONTHS[m2.group(2).lower()[:3]], int(m2.group(1)))
    except ValueError:
        week = None
    if not week:
        warn.append("No week-ending date found.")
    low = text.lower()
    who = next((n for n in names if n.lower() in low), None) or next((n for n in names if n.split()[-1].lower() in low and n.split()[0].lower() in low), None)
    if not who:
        warn.append("The worker's name did not match anyone on assignment.")
    return Extracted(worker_name=who, week_ending=week.isoformat() if week else None, days=days, warnings=warn)


@router.post("/extract")
def extract(body: Pasted, db=Depends(get_db), user=Depends(role(*DESK))):
    text = body.text.strip()[:4000]
    if not text:
        raise HTTPException(422, "Paste the timesheet text first.")
    names = [w.name for w in db.query(Worker).filter(Worker.status != "starting")]
    d, meta = llm.run(db, module="M10", prompt="timesheet_extract", schema=Extracted, offline=lambda: parse_text(text, names), inputs={"text": text})
    w = next((x for x in db.query(Worker).order_by((Worker.status == "working").desc(), Worker.id) if d.worker_name and x.name.lower() == d.worker_name.strip().lower()), None)
    days = [float(x or 0) for x in (d.days or [])][:7]
    days += [0.0] * (7 - len(days))
    warn = list(d.warnings)
    week = None
    try:
        week = date.fromisoformat(d.week_ending) if d.week_ending else None
    except ValueError:
        warn.append("The week-ending date could not be read.")
    if week and week.weekday() != 6:
        warn.append(f"{week:%a %d %b} is not a Sunday. Check the week-ending date.")
    if d.worker_name and not w:
        warn.append(f"No worker called {d.worker_name} is on assignment.")
    return {"worker_id": w.id if w else None, "worker": w.name if w else d.worker_name, "unit": w.unit if w else "hour", "week_ending": week, "days": days, "hours": sum(days),
            "warnings": warn, "model": meta["model"], "prompt_version": meta["prompt_version"], "note": meta["note"]}


class NewSheet(BaseModel):
    worker_id: int
    week_ending: date
    days: list[float]
    source: str = "email"


def add_sheet(db, w, week, days, source, actor):
    if week.weekday() != 6:
        raise HTTPException(422, "The week must end on a Sunday.")
    if week > now().date() + timedelta(days=6) or week < now().date() - timedelta(days=63):
        raise HTTPException(422, "That week is outside the last eight weeks.")
    if len(days) != 7 or any(d < 0 or d > 24 for d in days) or not sum(days):
        raise HTTPException(422, "Enter seven days, each between 0 and 24, with at least one day worked.")
    s = Timesheet(worker_id=w.id, client_id=w.client_id, week_ending=week, days=[float(d) for d in days], hours=float(sum(days)), rate=w.rate, charge_rate=w.charge_rate, unit=w.unit,
                  status="submitted", source=source, submitted_at=now(), seeded_error=None, token=llm_token())
    db.add(s)
    db.flush()
    audit.log(db, actor, "timesheet_received", "timesheet", s.id, f"Worker {w.id}, week ending {week:%d %b}: {s.hours:g} {unit_word(w.unit)} ({source})",
              actor_type="external" if actor == "Worker" else None, client_id=w.client_id)
    for a in db.query(Approval).filter_by(kind="timesheet_chase", object_id=w.id, status="pending"):
        if a.payload.get("week") == str(week):
            a.status, a.result, a.decided_by, a.decided_at = "withdrawn", "The timesheet arrived first", "Timesheet handler", now()
    return s


def llm_token():
    import secrets
    return secrets.token_hex(12)


@router.post("/sheets")
def create_sheet(body: NewSheet, db=Depends(get_db), user=Depends(role(*DESK))):
    w = db.get(Worker, body.worker_id)
    if not w:
        raise HTTPException(404, "Worker not found.")
    s = add_sheet(db, w, body.week_ending, body.days, body.source if body.source in ("email", "client portal") else "email", user)
    db.commit()
    return {"id": s.id}


# --- Chasing missing timesheets and client approvals --------------------------------------------

def chase_role(user):
    return user.role if user.role in DESK else "consultant"


@router.post("/chase/missing")
def chase_missing(week: date | None = None, db=Depends(get_db), user=Depends(role(*DESK))):
    week = week or open_week()
    ov = overview(week, None, db, user)
    made = []
    for m in ov["missing"]:
        if m["chasing"]:
            continue
        w = db.get(Worker, m["worker_id"])
        c = db.get(Candidate, w.candidate_id)
        link = f"/w/{w.token}"
        a = approvals.create(db, user, module="M10", kind="timesheet_chase", title=f"Ask {w.name} for the timesheet, week ending {week:%d %b}", channel="email", region=w.country,
                             needs_role=chase_role(user), recipient=w.name, recipient_email=c.email, subject=f"Your timesheet for the week ending {week:%d %B}",
                             body=f"Hi {w.name.split()[0]},\n\nWe have not received your timesheet for {m['client']}, week ending {week:%A %d %B}. "
                                  f"Please enter your {unit_word(w.unit)} here so you are paid on time:\n{link}\n\n{TEMP['cutoff']['text']}\n\nThank you,\n{user.name}",
                             object_type="worker", object_id=w.id, payload={"week": str(week), "link": link}, rule="Message to a current worker about their own assignment.",
                             evidence=[{"ref": f"ATS:worker {w.id}", "label": "Assignment", "text": f"{w.role} at {m['client']}, {w.assignment_start:%d %b} to {w.assignment_end:%d %b %Y}"}],
                             meta={"model": "approved template", "prompt_version": "timesheet_chase@1.0"})
        made.append(a.id)
    db.commit()
    return {"approval_ids": made}


@approvals.handler("timesheet_chase")
def _chase(db, a, user):
    week = date.fromisoformat(a.payload["week"])
    if db.query(Timesheet).filter(Timesheet.worker_id == a.object_id, Timesheet.week_ending == week, Timesheet.status != "void").count():
        raise approvals.Blocked("The timesheet has already arrived, so the reminder was not sent.")
    return approvals.send(db, a)


@router.post("/chase/approvals")
def chase_approvals(week: date | None = None, db=Depends(get_db), user=Depends(role(*DESK))):
    """One message per client contact, listing each timesheet waiting for them with its own approve link."""
    week = week or open_week()
    pend, made = pending_ids(db, "approval_chase"), []
    by_client = {}
    for s in db.query(Timesheet).filter(Timesheet.week_ending == week, Timesheet.status == "submitted").order_by(Timesheet.id):
        by_client.setdefault(s.client_id, []).append(s)
    for cid, rows in by_client.items():
        if cid in pend:
            continue
        cl, k = db.get(Client, cid), approver(db, cid)
        lines = "\n".join(f"- {db.get(Worker, s.worker_id).name}: {s.hours:g} {unit_word(s.unit, s.hours)}. Approve or query: /ts/{s.token}" for s in rows)
        a = approvals.create(db, user, module="M10", kind="approval_chase", title=f"Ask {k.name}, {cl.name}, to approve {len(rows)} timesheet{'s' * (len(rows) != 1)}", channel="email",
                             region=cl.country, needs_role=chase_role(user), recipient=k.name, recipient_email=k.email, subject=f"Timesheets to approve, week ending {week:%d %B}",
                             body=f"Hi {k.name.split()[0]},\n\nThese timesheets for the week ending {week:%A %d %B} are waiting for your approval:\n{lines}\n\n"
                                  f"One click on each link approves it, or lets you tell us what is wrong.\n\nThank you,\n{user.name}\n{AGENCY['agency']['name']}",
                             object_type="client", object_id=cid, payload={"week": str(week), "sheets": [s.id for s in rows], "link": f"/ts/{rows[0].token}"},
                             rule="Existing client. Approval request for timesheets of their own temporary workers.",
                             evidence=[{"ref": f"TS:{s.id}", "label": db.get(Worker, s.worker_id).name, "text": f"Submitted {s.submitted_at:%d %b %H:%M}"} for s in rows],
                             meta={"model": "approved template", "prompt_version": "approval_chase@1.0"})
        made.append(a.id)
    db.commit()
    return {"approval_ids": made}


@approvals.handler("approval_chase")
def _approval_chase(db, a, user):
    if not db.query(Timesheet).filter(Timesheet.id.in_(a.payload["sheets"]), Timesheet.status == "submitted").count():
        raise approvals.Blocked("The client has already approved these, so the reminder was not sent.")
    return approvals.send(db, a)


# --- Invoices ------------------------------------------------------------------------------------

def inv_row(db, i, clients=None):
    cl = (clients or {}).get(i.client_id) or db.get(Client, i.client_id)
    left = (now().date() - i.due_on).days if i.due_on else None
    return {"id": i.id, "number": i.number, "client_id": i.client_id, "client": cl.name, "country": cl.country, "sym": i.currency, "week_ending": i.week_ending, "net": i.net,
            "status": i.status, "issued_on": i.issued_on, "due_on": i.due_on, "paid_on": i.paid_on, "days_overdue": left if left and left > 0 and i.status in ("sent", "disputed") else 0,
            "lines": i.lines, "dispute_note": i.dispute_note, "reminders": i.reminders, "last_reminder_at": i.last_reminder_at, "escalated_at": i.escalated_at, "terms_days": i.terms_days}


def next_number(db, year):
    n = db.query(Invoice).count()
    return f"TT-{year}-{1181 + n:04d}"


def client_terms(db, cid):
    last = db.query(Invoice).filter_by(client_id=cid).order_by(Invoice.id.desc()).first()
    return last.terms_days if last else 30


def invoice_lines(db, sheets):
    return [{"sheet_id": s.id, "worker": db.get(Worker, s.worker_id).name, "role": db.get(Worker, s.worker_id).role, "units": s.hours, "unit": s.unit, "rate": s.charge_rate,
             "amount": float(money(s.hours, s.charge_rate))} for s in sheets]


@router.post("/invoices/draft")
def draft_invoices(week: date | None = None, db=Depends(get_db), user=Depends(role("finance"))):
    week = week or open_week()
    sheets = db.query(Timesheet).filter(Timesheet.week_ending == week, Timesheet.status != "void").order_by(Timesheet.id).all()
    flags, _ = flag_map(db, sheets)
    by_client, held = {}, 0
    for s in sheets:
        if s.invoice_id:
            continue
        if s.status == "approved" and not flags[s.id]:
            by_client.setdefault(s.client_id, []).append(s)
        else:
            held += 1
    made = []
    for cid, rows in by_client.items():
        cl, k = db.get(Client, cid), accounts(db, cid)
        lines = invoice_lines(db, rows)
        net = sum(money(x["units"], x["rate"]) for x in lines)
        inv = Invoice(number=next_number(db, now().year), client_id=cid, week_ending=week, net=float(net), currency=sym(cl.country), status="draft", lines=lines, terms_days=client_terms(db, cid))
        db.add(inv)
        db.flush()
        for s in rows:
            s.invoice_id = inv.id
        table = "\n".join(f"- {x['worker']}, {x['role']}: {x['units']:g} {unit_word(x['unit'], x['units'])} x {inv.currency}{x['rate']:,.2f} = {inv.currency}{x['amount']:,.2f}" for x in lines)
        a = approvals.create(db, user, module="M10", kind="invoice_send", title=f"Invoice {inv.number}: {cl.name}, {inv.currency}{net:,.2f} net", channel="email", region=cl.country,
                             needs_role="finance", recipient=k.name, recipient_email=k.email, subject=f"Invoice {inv.number}, temporary staff, week ending {week:%d %B %Y}",
                             body=f"Hi {k.name.split()[0]},\n\nPlease find below invoice {inv.number} for temporary staff supplied in the week ending {week:%A %d %B %Y}. "
                                  f"Every line matches a timesheet approved by your team.\n\n{table}\n\nNet total: {inv.currency}{net:,.2f}\n"
                                  f"Tax is added by our accounting system on the formal invoice. Payment terms: {inv.terms_days} days.\n\nThank you,\n{user.name}\nFinance, {AGENCY['agency']['name']}",
                             object_type="invoice", object_id=inv.id, payload={"client_id": cid},
                             rule="Invoice to an existing client for approved timesheets. Finance approves every invoice.",
                             evidence=[{"ref": f"TS:{x['sheet_id']}", "label": x["worker"], "text": f"Approved timesheet, {x['units']:g} {unit_word(x['unit'], x['units'])} at the assignment charge rate"} for x in lines],
                             meta={"model": "approved template", "prompt_version": "invoice@1.0"})
        made.append(a.id)
    audit.log(db, user, "invoices_drafted", "instance", 0, f"Week ending {week:%d %b}: {len(made)} invoice drafts, {held} timesheets held back")
    db.commit()
    return {"approval_ids": made, "held_back": held}


@approvals.handler("invoice_send")
def _invoice(db, a, user):
    inv = db.get(Invoice, a.object_id)
    if inv.status != "draft":
        raise approvals.Blocked(f"This invoice is {inv.status}.")
    rows = db.query(Timesheet).filter_by(invoice_id=inv.id).all()
    flags, _ = flag_map(db, rows)
    if any(s.status != "approved" or flags[s.id] for s in rows):
        raise approvals.Blocked("A timesheet on this invoice changed after the draft. Draft the invoice again.")
    if sum(money(s.hours, s.charge_rate) for s in rows) != money(inv.net, 1) or len(rows) != len(inv.lines):
        raise approvals.Blocked("The invoice total no longer matches its timesheets. Draft the invoice again.")
    out = approvals.send(db, a)
    inv.status, inv.issued_on = "sent", now().date()
    inv.due_on = inv.issued_on + timedelta(days=inv.terms_days)
    ats.log_activity(db, "client", inv.client_id, f"Invoice {inv.number} sent, {inv.currency}{inv.net:,.2f} net")
    return out


@approvals.on_reject("invoice_send")
def _invoice_rejected(db, a, user):
    inv = db.get(Invoice, a.object_id)
    inv.status = "void"
    for s in db.query(Timesheet).filter_by(invoice_id=inv.id):
        s.invoice_id = None


# --- Exports for payroll and accounts: files only, nothing is paid or submitted from here -----------

def csv_response(rows, name):
    f = io.StringIO()
    w = csv.writer(f)
    for r in rows:
        w.writerow([("'" + str(v) if str(v)[:1] in "=+-@" else v) for v in r])
    return Response("\ufeff" + f.getvalue(), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={name}"})


@router.get("/export/payroll.csv")
def payroll_csv(week: date | None = None, db=Depends(get_db), user=Depends(role(*DESK))):
    week = week or open_week()
    rows = [["Worker", "Worker type", "Paid through", "Client", "Role", "Week ending", "Units", "Unit", "Pay rate", "Gross pay", "Currency"]]
    for s in db.query(Timesheet).filter(Timesheet.week_ending == week, Timesheet.status == "approved").order_by(Timesheet.id):
        w = db.get(Worker, s.worker_id)
        route = w.umbrella["company"] if w.umbrella else "Limited company invoice" if w.type == "contract" else "Agency payroll"
        rows.append([w.name, w.type, route, db.get(Client, s.client_id).name, w.role, s.week_ending, s.hours, s.unit, f"{s.rate:.2f}", f"{money(s.hours, s.rate)}", REGIONS[w.country]["currency"]])
    audit.log(db, user, "payroll_exported", "instance", 0, f"Payroll file for week ending {week:%d %b}: {len(rows) - 1} approved timesheets. For the payroll provider; nothing was paid.")
    db.commit()
    return csv_response(rows, f"payroll-week-ending-{week}.csv")


@router.get("/export/invoices.csv")
def invoices_csv(week: date | None = None, db=Depends(get_db), user=Depends(role(*DESK))):
    week = week or open_week()
    rows = [["Invoice", "Status", "Client", "Week ending", "Worker", "Role", "Units", "Unit", "Charge rate", "Net amount", "Currency"]]
    for i in db.query(Invoice).filter(Invoice.week_ending == week, Invoice.status.in_(["draft", "sent", "paid", "disputed"])).order_by(Invoice.id):
        cl = db.get(Client, i.client_id)
        for x in i.lines:
            rows.append([i.number, i.status, cl.name, i.week_ending, x["worker"], x["role"], x["units"], x["unit"], f"{x['rate']:.2f}", f"{x['amount']:.2f}", REGIONS[cl.country]["currency"]])
    audit.log(db, user, "invoices_exported", "instance", 0, f"Invoice lines for week ending {week:%d %b}, for the accounting system")
    db.commit()
    return csv_response(rows, f"invoices-week-ending-{week}.csv")


# --- Credit control ------------------------------------------------------------------------------

def bucket(days):
    return "current" if days <= 0 else "1-30" if days <= 30 else "31-60" if days <= 60 else "61-90" if days <= 90 else "90+"


def tone(days):
    return next((r for r in sorted(TEMP["reminders"], key=lambda r: -r["after_days"]) if days >= r["after_days"]), None)


@router.get("/credit")
def credit(region: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    clients = {c.id: c for c in db.query(Client)}
    rem, esc = pending_ids(db, "credit_reminder"), pending_ids(db, "credit_escalation")
    rows, totals = [], {}
    for i in db.query(Invoice).filter(Invoice.status.in_(["sent", "disputed"])).order_by(Invoice.due_on):
        cl = clients[i.client_id]
        if region and cl.country != region:
            continue
        r = inv_row(db, i, clients)
        days = (now().date() - i.due_on).days
        r.update(bucket=bucket(days), owner=db.get(User, cl.owner_id).name, reminder_pending=i.id in rem, escalation_pending=i.id in esc,
                 tone=(tone(days) or {}).get("tone"), can_escalate=days >= TEMP["escalate_after_days"] and not i.escalated_at and i.status == "sent")
        rows.append(r)
        if i.status == "sent":
            t = totals.setdefault(i.currency, {b: 0.0 for b in BUCKETS})
            t[r["bucket"]] = round(t[r["bucket"]] + i.net, 2)
    return {"buckets": BUCKETS, "totals": totals, "invoices": rows, "overdue": sum(1 for r in rows if r["status"] == "sent" and r["days_overdue"] > 0),
            "disputed": [r for r in rows if r["status"] == "disputed"], "escalate_after_days": TEMP["escalate_after_days"], "reminders": TEMP["reminders"]}


class Ids(BaseModel):
    ids: list[int] | None = None


class Reminder(BaseModel):
    subject: str
    body: str


@router.post("/credit/remind")
def remind(body: Ids, db=Depends(get_db), user=Depends(role("finance"))):
    pend, made, skipped = pending_ids(db, "credit_reminder"), [], 0
    q = db.query(Invoice).filter(Invoice.status == "sent", Invoice.due_on < now().date())
    if body.ids is not None:
        q = q.filter(Invoice.id.in_(body.ids))
    for i in q.order_by(Invoice.due_on):
        days = (now().date() - i.due_on).days
        tn = tone(days)
        if not tn or i.id in pend or (i.last_reminder_at and now() - i.last_reminder_at < timedelta(days=7)):
            skipped += 1
            continue
        cl, k = db.get(Client, i.client_id), accounts(db, i.client_id)
        amount, due = f"{i.currency}{i.net:,.2f}", f"{i.due_on:%d %B %Y}"

        def offline():
            open_by = {"friendly": f"A quick reminder that invoice {i.number} for {amount} was due on {due}. If it is already on its way, thank you and please ignore this.",
                       "firm": f"Invoice {i.number} for {amount} was due on {due} and is now {days} days overdue. Please let me know today when it will be paid, or if anything is stopping it.",
                       "escalate": f"Invoice {i.number} for {amount} was due on {due} and is now {days} days overdue, despite our earlier reminders. Please confirm a payment date this week."}[tn["tone"]]
            return Reminder(subject=f"Invoice {i.number}: {'reminder' if tn['tone'] == 'friendly' else f'{days} days overdue'}",
                            body=f"Hi {k.name.split()[0]},\n\n{open_by}\n\nIf there is a query on any line, tell me and I will sort it out.\n\nThank you,\n{user.name}\nFinance, {AGENCY['agency']['name']}")

        def accept(o):
            if i.number not in o.body or f"{i.net:,.2f}" not in o.body:
                raise ValueError("invoice number or amount missing")

        d, meta = llm.run(db, module="M10", prompt="credit_reminder", schema=Reminder, offline=offline, accept=accept,
                          inputs={"contact_first_name": k.name.split()[0], "invoice": i.number, "amount": amount, "due_date": due, "days_overdue": days, "tone": tn["tone"],
                                  "reminders_sent_before": i.reminders, "sender": user.name, "agency": AGENCY["agency"]["name"]})
        a = approvals.create(db, user, module="M10", kind="credit_reminder", title=f"{tn['text']}: {cl.name}, {i.number}, {days} days overdue", channel="email", region=cl.country,
                             needs_role="finance", recipient=k.name, recipient_email=k.email, subject=d.subject, body=d.body, meta=meta, object_type="invoice", object_id=i.id,
                             rule="Existing client. Reminder about its own unpaid invoice.",
                             evidence=[{"ref": f"INV:{i.number}", "label": "Invoice", "text": f"{amount} net, issued {i.issued_on:%d %b}, due {due}, {i.reminders} reminders sent before"}])
        made.append(a.id)
    db.commit()
    return {"approval_ids": made, "skipped": skipped}


@approvals.handler("credit_reminder")
def _remind(db, a, user):
    i = db.get(Invoice, a.object_id)
    if i.status != "sent":
        raise approvals.Blocked(f"This invoice is {i.status}, so the reminder was not sent.")
    out = approvals.send(db, a)
    i.reminders, i.last_reminder_at = i.reminders + 1, now()
    return out


@router.post("/credit/{iid}/escalate")
def escalate(iid: int, db=Depends(get_db), user=Depends(role("finance"))):
    i = db.get(Invoice, iid)
    if not i or i.status != "sent":
        raise HTTPException(404, "No unpaid invoice with that number.")
    days = (now().date() - i.due_on).days
    if days < TEMP["escalate_after_days"]:
        raise HTTPException(409, f"Escalation starts at {TEMP['escalate_after_days']} days overdue. This one is {max(days, 0)}.")
    if i.id in pending_ids(db, "credit_escalation"):
        raise HTTPException(409, "An escalation is already waiting for approval.")
    cl, k = db.get(Client, i.client_id), accounts(db, i.client_id)
    owner = db.get(User, cl.owner_id)
    late = db.query(Invoice).filter(Invoice.client_id == cl.id, Invoice.status == "sent", Invoice.due_on < now().date()).order_by(Invoice.due_on).all()
    total = sum(money(x.net, 1) for x in late)
    table = "\n".join(f"- {x.number}, week ending {x.week_ending:%d %b}: {x.currency}{x.net:,.2f}, due {x.due_on:%d %b %Y}" for x in late)
    a = approvals.create(db, user, module="M10", kind="credit_escalation", title=f"Escalate {cl.name}: {i.currency}{total:,.2f} overdue, oldest {days} days", channel="email", region=cl.country,
                         needs_role="finance", recipient=k.name, recipient_email=k.email, subject=f"Overdue account: {cl.name}",
                         body=f"Hi {k.name.split()[0]},\n\nThe invoices below are overdue, the oldest by {days} days, in total {i.currency}{total:,.2f}:\n{table}\n\n"
                              f"Please confirm a payment date by return. {owner.name}, your account manager, will also call you this week.\n\n{user.name}\nFinance, {AGENCY['agency']['name']}",
                         object_type="invoice", object_id=i.id, payload={"client_id": cl.id, "owner_id": cl.owner_id},
                         rule="Escalation of an existing client's overdue account. Finance approves every escalation.",
                         evidence=[{"ref": f"INV:{x.number}", "label": "Overdue", "text": f"{x.currency}{x.net:,.2f}, {(now().date() - x.due_on).days} days, {x.reminders} reminders"} for x in late],
                         meta={"model": "approved template", "prompt_version": "credit_escalation@1.0"})
    db.commit()
    return {"approval_id": a.id}


@approvals.handler("credit_escalation")
def _escalate(db, a, user):
    i = db.get(Invoice, a.object_id)
    if i.status != "sent":
        raise approvals.Blocked(f"This invoice is {i.status}, so the escalation was not sent.")
    out = approvals.send(db, a)
    cl = db.get(Client, i.client_id)
    for x in db.query(Invoice).filter(Invoice.client_id == cl.id, Invoice.status == "sent", Invoice.due_on < now().date()):
        x.escalated_at = now()
    db.add(Task(owner_id=cl.owner_id, title=f"Call {cl.name} about their overdue account", module="M10", at=now(),
                detail=f"Finance escalated invoice {i.number} and the other overdue invoices. Agree a payment date and note it in the ATS."))
    ats.log_activity(db, "client", cl.id, "Overdue account escalated by finance")
    return out


class Paid(BaseModel):
    paid_on: date | None = None


@router.post("/invoices/{iid}/record-payment")
def record_payment(iid: int, body: Paid, db=Depends(get_db), user=Depends(role("finance"))):
    """Records a payment the accounting system already shows. It does not move money."""
    i = db.get(Invoice, iid)
    if not i or i.status not in ("sent", "disputed"):
        raise HTTPException(409, "Only an unpaid invoice can be marked as paid.")
    i.status, i.paid_on = "paid", body.paid_on or now().date()
    for a in db.query(Approval).filter(Approval.kind.in_(["credit_reminder", "credit_escalation"]), Approval.object_id == i.id, Approval.status == "pending"):
        a.status, a.result, a.decided_by, a.decided_at = "withdrawn", "The invoice was paid", "Payment record", now()
    audit.log(db, user, "payment_recorded", "invoice", i.id, f"{i.number} paid on {i.paid_on:%d %b %Y} (as shown in the accounting system)", client_id=i.client_id)
    db.commit()
    return inv_row(db, i)


class Dispute(BaseModel):
    note: str = ""
    open: bool = True


@router.post("/invoices/{iid}/dispute")
def dispute(iid: int, body: Dispute, db=Depends(get_db), user=Depends(role("finance"))):
    i = db.get(Invoice, iid)
    if not i or i.status not in ("sent", "disputed"):
        raise HTTPException(409, "Only an unpaid invoice can be disputed.")
    if body.open and not body.note.strip():
        raise HTTPException(422, "Write what the client disputes.")
    i.status, i.dispute_note = ("disputed", body.note.strip()[:300]) if body.open else ("sent", i.dispute_note)
    audit.log(db, user, "dispute_opened" if body.open else "dispute_closed", "invoice", i.id, body.note.strip()[:300] or "Dispute closed", client_id=i.client_id)
    db.commit()
    return inv_row(db, i)


# --- Public pages: the worker enters a timesheet, the client approves one ------------------------

def worker_by_token(db, token):
    w = db.query(Worker).filter_by(token=token).first() if token else None
    if not w:
        raise HTTPException(404, "This link is not valid.")
    return w


def due_weeks(db, w):
    out = []
    for back in range(0, 3):
        week = open_week() - timedelta(weeks=back)
        monday = week - timedelta(days=6)
        if w.assignment_start <= week and w.assignment_end >= monday and not db.query(Timesheet).filter(
                Timesheet.worker_id == w.id, Timesheet.week_ending == week, Timesheet.status != "void").count():
            out.append(week)
    return out


@public.get("/worker/{token}")
def worker_page(token: str, db=Depends(get_db)):
    from .m11 import offers_for
    w = worker_by_token(db, token)
    recent = db.query(Timesheet).filter(Timesheet.worker_id == w.id, Timesheet.status != "void").order_by(Timesheet.week_ending.desc()).limit(4).all()
    return {"agency": AGENCY["agency"]["name"], "name": w.name.split()[0], "role": w.role, "client": db.get(Client, w.client_id).name, "unit": w.unit, "status": w.status,
            "start": w.assignment_start, "end": w.assignment_end, "due": due_weeks(db, w), "cutoff_text": TEMP["cutoff"]["text"],
            "recent": [{"week_ending": s.week_ending, "hours": s.hours, "status": s.status} for s in recent], "offers": offers_for(db, w)}


class WorkerSheet(BaseModel):
    week_ending: date
    days: list[float]


@public.post("/worker/{token}/timesheet")
def worker_sheet(token: str, body: WorkerSheet, db=Depends(get_db)):
    w = worker_by_token(db, token)
    if body.week_ending not in due_weeks(db, w):
        raise HTTPException(409, "That week is already in, or is not part of your assignment.")
    s = add_sheet(db, w, body.week_ending, body.days, "portal", "Worker")
    db.commit()
    return {"ok": True, "id": s.id}


def sheet_by_token(db, token):
    s = db.query(Timesheet).filter_by(token=token).first() if token else None
    if not s:
        raise HTTPException(404, "This link is not valid.")
    return s


@public.get("/timesheet/{token}")
def sheet_page(token: str, db=Depends(get_db)):
    s = sheet_by_token(db, token)
    w, cl = db.get(Worker, s.worker_id), db.get(Client, s.client_id)
    return {"agency": AGENCY["agency"]["name"], "client": cl.name, "worker": w.name, "role": w.role, "week_ending": s.week_ending, "days": s.days, "hours": s.hours, "unit": s.unit,
            "status": s.status, "note": s.note if s.status == "queried" else None}


class ClientDecision(BaseModel):
    decision: str
    note: str = ""


@public.post("/timesheet/{token}")
def sheet_decide(token: str, body: ClientDecision, db=Depends(get_db)):
    s = sheet_by_token(db, token)
    if body.decision not in ("approve", "query"):
        raise HTTPException(422, "Choose Approve or Query.")
    if s.status in ("void",) or s.invoice_id:
        raise HTTPException(409, "This timesheet can no longer be changed. Please contact us.")
    if body.decision == "query" and not body.note.strip():
        raise HTTPException(422, "Tell us what is wrong, so we can fix it.")
    k = approver(db, s.client_id)
    if body.decision == "approve":
        if s.status == "approved":
            return {"ok": True, "status": s.status}
        s.status, s.approved_by, s.approved_at = "approved", k.name, now()
    else:
        s.status, s.note, s.approved_by, s.approved_at = "queried", body.note.strip()[:300], None, None
        w = db.get(Worker, s.worker_id)
        db.add(Task(owner_id=w.owner_id, title=f"Timesheet queried: {w.name}, week ending {s.week_ending:%d %b}", module="M10", at=now(), detail=s.note))
    audit.log(db, "Client contact", "timesheet_" + ("approved" if body.decision == "approve" else "queried"), "timesheet", s.id, body.note.strip()[:200] or "Approved by the client",
              actor_type="external", client_id=s.client_id)
    db.commit()
    return {"ok": True, "status": s.status}
