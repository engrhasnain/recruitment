"""M8 ATS data hygiene and activity logging."""
import re
import time
from collections import defaultdict
from datetime import timedelta
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func

from ..adapters.ats import ats
from ..core import approvals, audit, regions
from ..core.cvfile import MAX_BYTES, Unreadable, read_text
from ..core.match import PERSONAL
from ..core.security import current_user, role
from ..db import get_db, now
from ..models import Approval, AtsWrite, Candidate, CandidateFile, ConsentRecord, Contact, Job, Placement, Submission, User
from ..settings import AGENCY, REGIONS
from .m2 import classify, live
from .m4 import CITY_OF, SKILLS, TITLES

router = APIRouter(prefix="/m8", tags=["M8 Data hygiene"])
STALE = AGENCY["m8"]["stale_months"]


def parts(name):
    """Returns (first, last) whichever way round the name was typed."""
    if "," in name:
        last, first = [x.strip() for x in name.split(",", 1)]
    else:
        first, _, last = name.partition(" ")
    return first.strip(".").lower(), last.lower()


def similar(a, b):
    (f1, l1), (f2, l2) = parts(a), parts(b)
    return l1 == l2 and (f1 == f2 or (min(len(f1), len(f2)) == 1 and f1[0] == f2[0]))


def duplicates(db):
    cols = db.query(Candidate.id, Candidate.name, Candidate.email, Candidate.phone, Candidate.history, Candidate.created_at, Candidate.title, Candidate.country).filter(
        Candidate.merged_into.is_(None), Candidate.anonymised_at.is_(None)).all()
    groups = defaultdict(list)
    for c in cols:
        groups["email", c.email.lower()].append(c)
        groups["phone", re.sub(r"\D", "", c.phone)].append(c)
        if c.history:
            h = c.history[0]
            groups["history", parts(c.name)[1], h["company"], h["title"], h["from"]].append(c)
    found = {}
    for key, rows in groups.items():
        for i, a in enumerate(rows):
            for b in rows[i + 1:]:
                if not similar(a.name, b.name):
                    continue
                keep, drop = sorted([a, b], key=lambda x: (x.created_at, x.id))
                p = found.setdefault((keep.id, drop.id), {"keep": keep, "drop": drop, "evidence": []})
                same = {"email": f"Same email: {a.email}", "phone": f"Same phone: {a.phone}", "history": f"Same job history: {key[3]} at {key[2]} from {key[4]}" if key[0] == "history" else ""}[key[0]]
                p["evidence"].append({"ref": f"ATS:{key[0]}", "label": key[0].capitalize(), "text": same})
    out = []
    for p in found.values():
        p["evidence"].append({"ref": "ATS:name", "label": "Name", "text": f"{p['keep'].name} / {p['drop'].name}"})
        p["confidence"] = min(99, 45 + 25 * (len(p["evidence"]) - 1) + (10 if p["keep"].name == p["drop"].name else 0))
        out.append(p)
    return sorted(out, key=lambda p: (-p["confidence"], p["keep"].id))


@router.get("/duplicates")
def list_duplicates(db=Depends(get_db), user=Depends(current_user)):
    t = time.perf_counter()
    rows = duplicates(db)
    pend = {a.payload["drop"] for a in db.query(Approval).filter_by(kind="merge", status="pending")}
    return {"seconds": round(time.perf_counter() - t, 2), "found": len(rows), "waiting": len(pend),
            "pairs": [{"keep": {"id": p["keep"].id, "name": p["keep"].name, "email": p["keep"].email, "title": p["keep"].title}, "drop": {"id": p["drop"].id, "name": p["drop"].name, "email": p["drop"].email, "title": p["drop"].title},
                       "country": p["keep"].country, "evidence": p["evidence"], "confidence": p["confidence"]} for p in rows if p["drop"].id not in pend][:30]}


class Merge(BaseModel):
    pairs: list[list[int]]


@router.post("/merges")
def propose(body: Merge, db=Depends(get_db), user=Depends(role("consultant"))):
    known = {(p["keep"].id, p["drop"].id): p for p in duplicates(db)}
    pend = {a.payload["drop"] for a in db.query(Approval).filter_by(kind="merge", status="pending")}
    ids = []
    for pair in body.pairs[:50]:
        p = known.get(tuple(pair))
        if not p or p["drop"].id in pend:
            continue
        a = approvals.create(db, user, module="M8", kind="merge", title=f"Merge two records for {p['keep'].name}", channel="ats_change", region=p["keep"].country, object_type="candidate", object_id=p["keep"].id,
                             body=f"Keep record {p['keep'].id}, fill its blank fields from record {p['drop'].id}, and move submissions and placements across.", evidence=p["evidence"], rule="No merge happens without a recorded approval.",
                             payload={"keep": p["keep"].id, "drop": p["drop"].id}, meta={"model": "matching rules", "prompt_version": "dedupe@1.0"})
        ids.append(a.id)
    db.commit()
    return {"approval_ids": ids}


@approvals.handler("merge")
def _merge(db, a, user):
    keep, drop = db.get(Candidate, a.payload["keep"]), db.get(Candidate, a.payload["drop"])
    if keep.merged_into or drop.merged_into or keep.anonymised_at or drop.anonymised_at:
        raise approvals.Blocked("One of these records has already been merged or deleted.")
    fill = {f: getattr(drop, f) for f in ("city", "title", "availability", "salary_expectation") if getattr(keep, f) is None and getattr(drop, f) is not None}
    if drop.last_activity > keep.last_activity:
        fill["last_activity"] = drop.last_activity
    if fill:
        ats.write(db, "candidate", keep.id, fill)
    for m in (Submission, Placement):
        db.query(m).filter(m.candidate_id == drop.id).update({"candidate_id": keep.id})
    ats.write(db, "candidate", drop.id, {"merged_into": keep.id})
    return f"Record {drop.id} merged into {keep.id}"


FIELDS = [("title", "job title"), ("city", "location"), ("availability", "availability"), ("salary_expectation", "salary expectation")]


def quality(db):
    """Share of complete fields plus freshness, per consultant."""
    cutoff = now() - timedelta(days=STALE * 30.4)
    names = {u.id: u.name for u in db.query(User).filter_by(role="consultant")}
    agg = defaultdict(lambda: {"records": 0, "filled": 0, "stale": 0, "missing": 0})
    for owner, last, *vals in live(db).with_entities(Candidate.owner_id, Candidate.last_activity, *[getattr(Candidate, f) for f, _ in FIELDS]):
        a = agg[owner]
        filled = sum(v is not None for v in vals)
        a["records"] += 1
        a["filled"] += filled
        a["missing"] += filled < len(vals)
        a["stale"] += last < cutoff
    out = [{"name": names[o], "records": a["records"], "missing": a["missing"], "stale": a["stale"], "score": round(70 * a["filled"] / (a["records"] * len(FIELDS)) + 30 * (1 - a["stale"] / a["records"]))} for o, a in agg.items()]
    out.sort(key=lambda x: -x["score"])
    n = sum(x["records"] for x in out) or 1
    return {"team": round(sum(x["score"] * x["records"] for x in out) / n), "consultants": out}


@router.get("/quality")
def get_quality(db=Depends(get_db), user=Depends(current_user)):
    gaps = [{"field": label, "missing": live(db).filter(getattr(Candidate, f).is_(None)).with_entities(func.count()).scalar()} for f, label in FIELDS]
    return {**quality(db), "gaps": gaps, "stale_months": STALE}


# --- Activity logging, with one-time consent per user --------------------------------------------

def has_consent(db, user):
    r = db.query(ConsentRecord).filter_by(person_type="user", person_id=user.id, channel="auto_logging").order_by(ConsentRecord.id.desc()).first()
    return bool(r and r.granted)


class Consent(BaseModel):
    granted: bool


@router.get("/autolog")
def autolog_status(db=Depends(get_db), user=Depends(current_user)):
    k = db.query(Contact).join(Submission, Submission.contact_id == Contact.id).filter(Submission.consultant_id == user.id).first()
    return {"granted": has_consent(db, user), "known_example": k.email if k else None}


@router.post("/autolog/consent")
def autolog_consent(body: Consent, db=Depends(get_db), user=Depends(role("consultant"))):
    db.add(ConsentRecord(person_type="user", person_id=user.id, channel="auto_logging", basis="consent", granted=body.granted, source="Settings", at=now()))
    audit.log(db, user, "autolog_consent", "user", user.id, "Granted" if body.granted else "Withdrawn")
    db.commit()
    return {"granted": body.granted}


class Mail(BaseModel):
    email: str
    subject: str = ""


@router.post("/autolog")
def autolog(body: Mail, db=Depends(get_db), user=Depends(role("consultant"))):
    if not has_consent(db, user):
        raise HTTPException(409, "Turn on activity logging first. It needs your consent once.")
    e = body.email.strip().lower()
    k = db.query(Contact).filter(func.lower(Contact.email) == e).first()
    c = None if k else live(db).filter(func.lower(Candidate.email) == e).first()
    if not k and not c:
        return {"logged": False, "result": "Not logged. This address does not match a known contact or candidate."}
    kind, row = ("contact", k) if k else ("candidate", c)
    ats.log_activity(db, kind, row.id, f"Email logged: {body.subject.strip()[:120] or 'no subject'}")
    if c:
        c.last_activity = now()
    audit.log(db, "Activity logger", "activity_logged", kind, row.id, "Email matched to a known record")
    db.commit()
    return {"logged": True, "result": f"Logged against {row.name} ({kind} {row.id})."}


class Cv(BaseModel):
    text: str


@router.post("/parse-cv")
def parse_cv(body: Cv, user=Depends(current_user)):
    """Turns CV text into ATS fields with the line each came from. Missing fields stay blank."""
    if not body.text.strip():
        raise HTTPException(422, "Paste a CV first.")
    return parse(body.text)


async def upload(request):
    data = await request.body()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "This file is larger than 4 MB.")
    try:
        return data, read_text(data)
    except Unreadable as e:
        raise HTTPException(422, str(e)) from None


@router.post("/cv-file")
async def read_cv_file(request: Request, user=Depends(current_user)):
    """Reads an uploaded Word, PDF or text CV. Nothing is stored until it is added to the ATS."""
    _, text = await upload(request)
    return {**parse(text), "text": text}


DATES = re.compile(r"((?:[A-Za-z]{3,9}\.? )?(?:19|20)\d\d)\s*(?:to|until|-|\u2013|\u2014)\s*((?:[A-Za-z]{3,9}\.? )?(?:19|20)\d\d|present|now|current|today)", re.I)
HEADING = re.compile(r"^(profile|summary|skills|experience|employment|work history|education|references|interests|languages|certifications)\b.{0,20}$", re.I)


def history(lines):
    """Jobs with dates, as written. A line without dates is never turned into a job."""
    out, here = [], None
    for i, x in enumerate(lines):
        if m := DATES.search(x):
            name = (x[:m.start()] + x[m.end():]).strip(" :,|()-\u2013\u2014")
            if not name and i and not HEADING.match(lines[i - 1]):
                name = lines[i - 1]
                if here and here["points"] and here["points"][-1] == name:
                    here["points"].pop()
            title, _, company = next((name.partition(s) for s in (", ", " at ", " | ", " - ") if s in name), (name, "", ""))
            here = {"title": title.strip() or "Title not stated", "company": company.strip() or "Company not stated", "from": m.group(1), "to": None if m.group(2).lower() in ("present", "now", "current", "today") else m.group(2), "points": []}
            out.append(here)
        elif HEADING.match(x):
            here = None
        elif here and not PERSONAL.search(x):
            here["points"].append(x.removeprefix("- "))
    return [h for h in out if h["title"] != "Title not stated"]


def parse(text):
    lines = [re.sub(r"^[\u2022\u00b7\u25aa\u25cf\u2013*-]\s*", "- ", x.strip()) for x in text[:30000].splitlines() if x.strip()]

    def first(rx):
        for i, x in enumerate(lines, 1):
            if m := re.search(rx, x, re.I):
                return {"value": m.group(1) if m.groups() else m.group(0), "ref": f"CV:{i}"}
        return None

    skills = []
    for s in SKILLS:
        i = next((i for i, x in enumerate(lines, 1) if s.lower() in x.lower()), None)
        if i:
            skills.append({"value": s, "ref": f"CV:{i}"})
    fields = {"Name": {"value": lines[0], "ref": "CV:1"} if re.fullmatch(r"[^\d@]{3,60}", lines[0]) else None, "Email": first(r"[\w.+-]+@[\w-]+\.[\w.]+"), "Phone": first(r"\+?\d[\d ()-]{7,}\d"),
              "Job title": first("(" + "|".join(re.escape(t) for t in TITLES) + ")"), "Years of experience": first(r"(\d{1,2})\+? years"),
              "Location": first(r"\b(" + "|".join(re.escape(c) for c in CITY_OF) + r")\b")}
    return {"fields": fields, "skills": skills, "missing": [k for k, v in fields.items() if not v], "lines": lines, "history": history(lines)}


class NewCandidate(BaseModel):
    name: str
    email: str
    phone: str = ""
    title: str
    city: str
    years: int = 0
    notes: str = ""


@router.post("/candidates")
async def add_candidate(request: Request, db=Depends(get_db), user=Depends(role("consultant"))):
    """Creates the ATS record from the checked fields and keeps the original file with it."""
    data, text = await upload(request)
    try:
        f = NewCandidate(**request.query_params)
    except ValueError:
        raise HTTPException(422, "Fill in name, email, job title and location.") from None
    if not f.name.strip() or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", f.email.strip()) or f.title not in TITLES or f.city not in CITY_OF or not 0 <= f.years <= 60:
        raise HTTPException(422, "Fill in name, email, job title and location.")
    email = f.email.strip().lower()
    if regions.suppressed(db, email):
        raise HTTPException(409, "This person opted out or asked for deletion, so the record was not created.")
    old = live(db).filter(func.lower(Candidate.email) == email).first()
    if old:
        raise HTTPException(409, f"Record {old.id} already uses this email. Update that record instead of adding a second one.")
    p = parse(text)
    used = {x for h in p["history"] for x in h["points"]}
    cv = [f"- {x}" if not x.startswith("- ") and (x in used or (len(x.split()) > 4 and x.count(",") < 3 and not DATES.search(x))) else x for x in p["lines"]]
    c = Candidate(name=f.name.strip()[:80], email=email, phone=f.phone.strip()[:40], address="", city=f.city, country=CITY_OF[f.city], title=f.title, sector=TITLES[f.title][0], skills=[s["value"] for s in p["skills"]],
                  years=f.years, history=p["history"], ats_status="New", source="CV upload", owner_id=user.id, created_at=now(), last_activity=now(), consent=False, cv_lines=cv,
                  call_notes=[x.strip()[:300] for x in f.notes.splitlines() if x.strip()][:20] or None)
    c.audit_status, c.audit_reason = classify(c)
    db.add(c)
    db.flush()
    name = re.sub(r"[^\w .()-]", "_", unquote(request.headers.get("x-file-name", "")))[-100:] or "cv"
    db.add(CandidateFile(candidate_id=c.id, name=name, data=data))
    db.add(AtsWrite(entity="candidate", entity_id=c.id, operation="create", changes={"source": "CV upload", "fields": ["name", "email", "phone", "title", "city", "years", "skills", "history"], "file": "attached"}, at=now()))
    audit.log(db, user, "candidate_created", "candidate", c.id, "Record created from an uploaded CV, original file attached")
    db.commit()
    job = db.query(Job).filter_by(status="open", title=c.title, country=c.country).order_by(Job.id).first()
    return {"id": c.id, "name": c.name, "job_id": job.id if job else None}


@router.get("/options")
def options(user=Depends(current_user)):
    return {"titles": sorted(TITLES), "cities": [{"name": c, "country": k} for c, k in CITY_OF.items()], "countries": {k: v["name"] for k, v in REGIONS.items()}}


@router.get("/candidates/{cid}/file")
def original(cid: int, db=Depends(get_db), user=Depends(current_user)):
    f = db.query(CandidateFile).filter_by(candidate_id=cid).first()
    if not f:
        raise HTTPException(404, "There is no original file for this record.")
    return Response(f.data, media_type="application/octet-stream", headers={"Content-Disposition": "attachment; filename=original-cv", "X-Content-Type-Options": "nosniff"})
