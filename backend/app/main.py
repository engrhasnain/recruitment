"""API entry point: sign-in, approvals, audit, dashboard and demo controls. Modules plug in below."""
import csv
import hmac
import io
import os
import time
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response  # noqa: E402
from pydantic import BaseModel  # noqa: E402
from sqlalchemy import func  # noqa: E402

from . import seed  # noqa: E402
from .core import approvals, audit, llm, regions  # noqa: E402
from .core.security import current_user, make_token  # noqa: E402
from .db import PG, SNAPSHOT, engine, advance, clock_offset_hours, get_db, has_snapshot, load_clock, now, restore_snapshot, Session  # noqa: E402
from .models import Approval, AtsWrite, AuditEvent, Client, Job, LlmUsage, Placement, Submission, Task, Timing, User  # noqa: E402
from .modules import m1, m2, m3, m4, m5, m6, m7, m8, m9, m10, m11, rules  # noqa: E402
from .settings import AGENCY, CONFIG, DEMO_PASSWORD, REGIONS, SECRET  # noqa: E402


@asynccontextmanager
async def lifespan(_):
    """Loads the agency on first start, after a data or configuration change, and when its dates have aged."""
    if PG:
        # Hosted: the data is loaded once with `python -m app.seed`. On Vercel many copies start at once,
        # so none of them loads it by itself; elsewhere a missing load is done here.
        if not os.environ.get("VERCEL") and not has_snapshot():
            seed.build()
    else:
        here = Path(__file__).parent
        sources = [here / "seed.py", here / "cv_lines.py", here / "models.py", here / "db.py", *CONFIG.glob("*.json")]
        built = SNAPSHOT.stat().st_mtime if has_snapshot() else 0
        if built < max(f.stat().st_mtime for f in sources) or time.time() - built > 2 * 86400:
            seed.build()
    with Session() as db:
        regions.apply_saved(db)
    yield


app = FastAPI(title="Recruitment Agency AI Platform (demo)", lifespan=lifespan)
api = APIRouter(prefix="/api")


@app.middleware("http")
async def shared_state(request: Request, call_next):
    """Every running copy of the app reads the demo clock and the approved rule changes from the database."""
    if request.url.path.startswith("/api/") and request.url.path not in ("/api/health", "/api/demo/load"):
        with Session() as db:
            load_clock(db)
            regions.apply_saved(db)
    return await call_next(request)


class Login(BaseModel):
    email: str
    password: str


@api.post("/login")
def login(body: Login, db=Depends(get_db)):
    u = db.query(User).filter(func.lower(User.email) == body.email.strip().lower()).first()
    if not u or body.password != DEMO_PASSWORD:
        raise HTTPException(401, "That email and password do not match.")
    audit.log(db, u, "signed_in", "user", u.id)
    db.commit()
    return {"token": make_token(u), "user": person(u)}


def person(u):
    return {"id": u.id, "name": u.name, "role": u.role, "title": u.title, "email": u.email}


@api.get("/me")
def me(db=Depends(get_db), user=Depends(current_user)):
    pending = db.query(Approval).filter_by(status="pending", needs_role=user.role)
    return {"user": person(user), "agency": AGENCY["agency"]["name"], "llm": llm.mode(), "llm_provider": llm.provider(), "now": now(), "clock_offset_hours": clock_offset_hours(), "pending": pending.count(),
            "regions": {k: {"name": v["name"], "currency": v["symbol"]} for k, v in REGIONS.items()}, "unconfirmed_rules": regions.unconfirmed()}


# --- Approval queue --------------------------------------------------------------------------------

def item(db, a, names):
    return {"id": a.id, "module": a.module, "kind": a.kind, "title": a.title, "recipient": a.recipient, "recipient_email": a.recipient_email, "channel": a.channel, "subject": a.subject, "body": a.body, "evidence": a.evidence,
            "region": a.region, "rule": a.rule, "needs_role": a.needs_role, "owner": names.get(a.owner_id), "created_at": a.created_at, "status": a.status, "decided_by": a.decided_by, "decided_at": a.decided_at,
            "edited": a.edited, "result": a.result, "model": a.model, "prompt_version": a.prompt_version, "ai_note": a.payload.get("ai_note"), "notice": a.payload.get("notice"), "flags": a.payload.get("flags"),
            "link": a.payload.get("link"), "object_type": a.object_type, "object_id": a.object_id}


@api.get("/approvals")
def list_approvals(status: str = "pending", module: str | None = None, region: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    names = {u.id: u.name for u in db.query(User)}
    q = db.query(Approval)
    q = q.filter(Approval.status == "pending") if status == "pending" else q.filter(Approval.status != "pending")
    if module:
        q = q.filter(Approval.module == module)
    if region:
        q = q.filter(Approval.region == region)
    q = q.order_by(Approval.id.desc() if status != "pending" else Approval.id)
    return {"items": [item(db, a, names) for a in q.limit(200)], "role": user.role}


class Decide(BaseModel):
    ids: list[int]
    decision: str
    subject: str | None = None
    body: str | None = None
    note: str = ""


@api.post("/approvals/decide")
def decide(body: Decide, db=Depends(get_db), user=Depends(current_user)):
    if body.decision not in ("approve", "reject") or not body.ids:
        raise HTTPException(422, "Choose items, then approve or reject them.")
    if len(body.ids) > 1 and body.body is not None:
        raise HTTPException(422, "Edit one item at a time.")
    results = []
    for aid in dict.fromkeys(body.ids):
        a = db.get(Approval, aid, with_for_update=True)   # a second click at the same moment waits, then sees it is decided
        if not a:
            results.append({"id": aid, "status": "error", "result": "Not found."})
            continue
        try:
            approvals.decide(db, a, user, body.decision, subject=body.subject, body=body.body, note=body.note)
            db.commit()
            results.append({"id": aid, "status": a.status, "result": a.result})
        except approvals.Blocked as e:
            db.rollback()
            results.append({"id": aid, "status": "error", "result": str(e)})
    return {"results": results}


# --- Audit log --------------------------------------------------------------------------------------

def audit_query(db, action, object_type, object_id, client_id, days):
    q = db.query(AuditEvent)
    for col, v in ((AuditEvent.action, action), (AuditEvent.object_type, object_type), (AuditEvent.object_id, object_id), (AuditEvent.client_id, client_id)):
        if v:
            q = q.filter(col == v)
    return q.filter(AuditEvent.at >= now() - timedelta(days=days)) if days else q


@api.get("/audit")
def audit_list(action: str | None = None, object_type: str | None = None, object_id: int | None = None, client_id: int | None = None, days: int | None = None, db=Depends(get_db), user=Depends(current_user)):
    q = audit_query(db, action, object_type, object_id, client_id, days)
    rows = q.order_by(AuditEvent.id.desc()).limit(300).all()
    return {"total": q.count(), "actions": sorted(a for (a,) in db.query(AuditEvent.action).distinct()), "types": sorted(a for (a,) in db.query(AuditEvent.object_type).distinct()),
            "events": [{"id": e.id, "at": e.at, "actor": e.actor, "actor_type": e.actor_type, "action": e.action, "object_type": e.object_type, "object_id": e.object_id, "detail": e.detail, "model": e.model, "prompt_version": e.prompt_version} for e in rows]}


def safe_cell(v):
    """Stops a spreadsheet from running text that starts like a formula."""
    s = str(v if v is not None else "")
    return "'" + s if s[:1] in "=+-@" else s


@api.get("/audit.csv")
def audit_csv(action: str | None = None, object_type: str | None = None, object_id: int | None = None, client_id: int | None = None, days: int | None = None, db=Depends(get_db), user=Depends(current_user)):
    f = io.StringIO()
    w = csv.writer(f)
    cols = ["id", "at", "actor", "actor_type", "action", "object_type", "object_id", "client_id", "detail", "model", "prompt_version"]
    w.writerow(cols)
    for e in audit_query(db, action, object_type, object_id, client_id, days).order_by(AuditEvent.id):
        w.writerow([safe_cell(getattr(e, c)) for c in cols])
    audit.log(db, user, "audit_exported", "instance", 0, "Audit log CSV")
    db.commit()
    return Response("﻿" + f.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=audit-log.csv"})


@api.get("/ats-writes")
def ats_writes(db=Depends(get_db), user=Depends(current_user)):
    return [{"id": w.id, "entity": w.entity, "entity_id": w.entity_id, "operation": w.operation, "changes": w.changes, "at": w.at} for w in db.query(AtsWrite).order_by(AtsWrite.id.desc()).limit(100)]


@api.get("/tasks")
def tasks(db=Depends(get_db), user=Depends(current_user)):
    m6.flag_missed(db)
    m11.flag_ending(db)
    return [{"id": t.id, "title": t.title, "detail": t.detail, "module": t.module, "at": t.at} for t in db.query(Task).filter_by(owner_id=user.id, done=False).order_by(Task.at.desc(), Task.id.desc())]


@api.post("/tasks/{tid}/done")
def task_done(tid: int, db=Depends(get_db), user=Depends(current_user)):
    t = db.get(Task, tid)
    if not t or t.owner_id != user.id:
        raise HTTPException(404, "Task not found.")
    t.done = True
    db.commit()
    return {"ok": True}


# --- Dashboard --------------------------------------------------------------------------------------

BASE = AGENCY["manual_baseline_minutes"]
TASK_NAMES = {"lapsed_client_research": "Finding quiet clients", "outreach_draft": "Client outreach drafts", "database_audit": "Database audit", "reactivation_draft": "Candidate messages", "submission_pack": "Submission packs",
              "job_brief": "Job briefs", "feedback_nudge": "Feedback nudges"}
ONCE = {"lapsed_client_research", "database_audit"}   # repeated runs count once


def time_saved(db):
    rows = []
    for task, n, secs in db.query(Timing.task, func.count(), func.sum(Timing.seconds)).group_by(Timing.task):
        n, secs = (1, secs / n) if task in ONCE else (n, secs)
        rows.append({"task": TASK_NAMES.get(task, task), "count": n, "measured_seconds": round(secs, 1), "baseline_minutes": BASE[task] * n})
    return {"rows": sorted(rows, key=lambda r: -r["baseline_minutes"]), "minutes_saved": round(sum(r["baseline_minutes"] - r["measured_seconds"] / 60 for r in rows))}


@api.get("/usage")
def usage(db=Depends(get_db), user=Depends(current_user)):
    rows = [{"module": m, "task": t, "mode": mode, "model": model, "calls": n, "tokens_in": i, "tokens_out": o, "cost_usd": round(c, 5), "avg_ms": round(ms)} for m, t, mode, model, n, i, o, c, ms in
            db.query(LlmUsage.module, LlmUsage.task, LlmUsage.mode, LlmUsage.model, func.count(), func.sum(LlmUsage.tokens_in), func.sum(LlmUsage.tokens_out), func.sum(LlmUsage.cost_usd), func.avg(LlmUsage.ms)).group_by(
                LlmUsage.module, LlmUsage.task, LlmUsage.mode, LlmUsage.model)]
    done = {}
    for r in rows:
        n, c = done.get(r["task"], (0, 0.0))
        done[r["task"]] = n + r["calls"], c + r["cost_usd"]
    steps = {k: v for k, v in AGENCY["steps_per_placement"].items() if k != "_note"}
    per = {"usd": round(sum(done[k][1] / done[k][0] * times for k, times in steps.items() if k in done), 4), "measured": sum(k in done for k in steps), "steps": len(steps)}
    return {"per_placement": per, "rows": rows, "total_usd": round(sum(r["cost_usd"] for r in rows), 4), "estimated": any(r["mode"] != "live" for r in rows) or not rows}


@api.get("/dashboard")
def dashboard(region: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    s = db.query(Submission.status, func.count()).join(Client, Client.id == Submission.client_id)
    jobs, pl = db.query(Job).filter(Job.status == "open"), db.query(Placement)
    if region:
        s, jobs, pl = s.filter(Client.country == region), jobs.filter(Job.country == region), pl.filter(Placement.country == region)
    year = pl.filter(Placement.offer_accepted_at >= now() - timedelta(days=365)).count()
    open_n = jobs.count()
    live = [p for p in m7.live_placements(db) if not region or p["country"] == region]
    waiting = [x for x in db.query(Submission).join(Client, Client.id == Submission.client_id).filter(Submission.status == "awaiting", *([Client.country == region] if region else []))]
    u = usage(db, user)
    subs = dict(s.group_by(Submission.status).all())
    sent = sum(subs.values())
    return {"open_jobs": open_n, "placements_year": year, "fill_rate": round(100 * year / max(1, year + open_n)), "submissions": subs, "interview_rate": round(100 * subs.get("interview", 0) / max(1, sent)),
            "silent_clients": sum(m6.waiting_state(x)[1] == "at_risk" for x in waiting), "at_risk": [p for p in live if p["risk"] >= 50], "ending_soon": [p for p in live if p["ending_soon"]], "protected": len(live),
            "database": m2._summary(db), "quality": m8.quality(db), "time_saved": time_saved(db), "ai_cost_usd": u["total_usd"], "ai_cost_estimated": u["estimated"], "per_placement": u["per_placement"], "pending": db.query(Approval).filter_by(status="pending").count(),
            "lapsed": len(m1.mine(db, region=region))}


@api.get("/regions")
def region_rules(user=Depends(current_user)):
    return REGIONS


# --- Demo controls ----------------------------------------------------------------------------------

@api.post("/demo/load")
def load_data(request: Request):
    """Hosted only: loads the demo data inside the hosting region, next to the database.
    Needs the instance secret, so only the person who set it up can run it. One load at a time."""
    if not PG or not hmac.compare_digest(request.headers.get("x-load-key", ""), SECRET):
        raise HTTPException(404, "Not found.")
    with engine.connect() as c:
        if not c.exec_driver_sql("SELECT pg_try_advisory_lock(7310)").scalar():
            raise HTTPException(409, "The data is already being loaded.")
        try:
            t = time.perf_counter()
            seed.build(verbose=False)
            with Session() as db:
                regions.apply_saved(db)
            return {"ok": True, "seconds": round(time.perf_counter() - t, 1)}
        finally:
            c.exec_driver_sql("SELECT pg_advisory_unlock(7310)")


@api.post("/demo/reset")
def reset(user=Depends(current_user), db=Depends(get_db)):
    t = time.perf_counter()
    db.close()   # end this request's own read first, or the restore would wait for it
    restore_snapshot()
    with Session() as db:
        regions.apply_saved(db)
    return {"ok": True, "seconds": round(time.perf_counter() - t, 2)}


class Forward(BaseModel):
    hours: int


@api.post("/demo/advance")
def forward(body: Forward, user=Depends(current_user)):
    if not 1 <= body.hours <= 24 * 60:
        raise HTTPException(422, "Choose between 1 hour and 60 days.")
    return {"now": advance(body.hours)}


@api.get("/health")
def health(db=Depends(get_db)):
    return {"ok": True, "clients": db.query(Client).count(), "llm": llm.mode(), "llm_provider": llm.provider()}


for r in (m1.router, m2.router, m2.public, m3.router, m4.router, m5.router, m5.public, m6.router, m6.public, m7.router, m8.router, m9.router, m10.router, m10.public, m11.router, m11.public, rules.router):
    api.include_router(r)
app.include_router(api)
