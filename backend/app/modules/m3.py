"""M3 Candidate write-ups and submission packs. Every claim cites a CV line or a call note."""
import re
import secrets
import time
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from ..adapters.ats import ats
from ..core import approvals, audit, llm, match, regions
from ..core.documents import pack_docx, pack_pdf
from ..core.security import current_user, role
from ..db import get_db, now
from ..models import Approval, Candidate, Client, Contact, Job, Placement, Submission, Timing
from ..settings import AGENCY
from .m2 import get_job, live

router = APIRouter(prefix="/m3", tags=["M3 Submission packs"])
REMOVE = AGENCY["m3"]["remove_from_client_cv"]


class Claim(BaseModel):
    requirement: str
    claim: str
    ref: str


class Pack(BaseModel):
    claims: list[Claim]
    gaps: list[str]
    email_subject: str
    email_body: str


def get_candidate(db, cid):
    c = db.get(Candidate, cid)
    if not c or c.anonymised_at:
        raise HTTPException(404, "Candidate not found.")
    return c


@router.get("/shortlist")
def shortlist(job_id: int, db=Depends(get_db), user=Depends(current_user)):
    """People the consultant has spoken to about this job, plus any reactivated candidate who confirmed."""
    job = get_job(db, job_id)
    placed = {p for (p,) in db.query(Placement.candidate_id).filter_by(recent=True)}
    out = []
    for c in live(db).filter(Candidate.country == job.country, Candidate.sector == job.sector):
        spoke = c.title == job.title and any(f"working in {job.city}" in n for n in c.call_notes or [])
        back = bool(c.audit_reason and c.audit_reason.startswith("Confirmed"))
        new = c.source == "CV upload" and c.title == job.title
        if (spoke or back or new) and c.id not in placed:
            s = match.score(c, job)
            if s["score"] >= 40:
                out.append({"id": c.id, "name": c.name, "title": c.title, "city": c.city, "score": s["score"], "notes": len(c.call_notes or []), "back": back, "new": new,
                            "introduced": introduced(db, c.id, job.client_id)})
    return sorted(out, key=lambda x: -x["score"])[:12]


@router.get("/sources")
def sources(candidate_id: int, db=Depends(get_db), user=Depends(current_user)):
    c = get_candidate(db, candidate_id)
    return {"cv": match.cv(c), "notes": c.call_notes or []}


def introduced(db, cid, client_id):
    """Previously-introduced notice (M12), using only the agency's own introduction log."""
    cl = db.get(Client, client_id)
    since = now() - timedelta(days=cl.protection_months * 30.4)
    s = db.query(Submission).filter(Submission.candidate_id == cid, Submission.client_id == client_id, Submission.sent_at >= since).order_by(Submission.sent_at.desc()).first()
    return f"Already introduced to {cl.name} on {s.sent_at:%d %B %Y}, inside the {cl.protection_months}-month protection period." if s else None


def check(claims, lines):
    """Drops any claim whose source does not exist or does not support the requirement."""
    good, dropped = [], []
    for c in claims:
        m = re.fullmatch(r"(CV|NOTE):(\d+)", c.ref.strip())
        text = lines.get(c.ref.strip()) if m else None
        numbers = set(re.findall(r"\d+", c.claim))
        supported = text and (c.requirement.lower() in text.lower() or any(w in text.lower() for w in c.requirement.lower().split() if len(w) > 4) or m.group(1) == "NOTE")
        if supported and numbers <= set(re.findall(r"\d+", text.replace(",", "") + " " + text)):
            good.append({**c.model_dump(), "source": text})
        else:
            dropped.append(c.requirement)
    return good, dropped


class PackIn(BaseModel):
    candidate_id: int
    job_id: int


@router.post("/pack")
def pack(body: PackIn, db=Depends(get_db), user=Depends(role("consultant"))):
    started = time.perf_counter()
    c, job = get_candidate(db, body.candidate_id), get_job(db, body.job_id)
    if db.query(Approval).filter_by(kind="submission", status="pending", object_id=c.id).filter(Approval.payload["job_id"].as_integer() == job.id).first():
        raise HTTPException(409, "A pack for this candidate and job is already waiting for approval.")
    cl, k = db.get(Client, job.client_id), db.get(Contact, job.contact_id)
    if regions.suppressed(db, k.email):
        raise HTTPException(409, "The client contact has opted out.")
    view, notes = match.scoring_view(c), c.call_notes or []
    lines = {f"CV:{i}": t for i, t in view["lines"]} | {f"NOTE:{i}": t for i, t in enumerate(notes, 1)}
    first = c.name.split()[0]

    def offline():
        claims, gaps = [], []
        for req in job.must + job.nice:
            hit = match.find_line(view["lines"], req)
            if hit and hit[1].startswith("-"):
                claims.append(Claim(requirement=req, claim=hit[1][2:] + ".", ref=f"CV:{hit[0]}"))
            elif hit:
                claims.append(Claim(requirement=req, claim=f"Lists {req} as a core skill.", ref=f"CV:{hit[0]}"))
            elif req in job.must:
                gaps.append(f"{req}: no evidence in the CV or call notes. Worth asking about at interview.")
        for i, n in enumerate(notes, 1):
            if n.startswith("Available") or n.startswith("Happy with"):
                claims.append(Claim(requirement="Availability" if n.startswith("Available") else "Working pattern", claim=n, ref=f"NOTE:{i}"))
        if not notes:
            gaps.append("Availability: no call notes on record. Confirm before interview.")
        top = [x.requirement for x in claims if x.requirement in job.must][:3]
        listed = ", ".join(top[:-1]) + f" and {top[-1]}" if len(top) > 1 else "".join(top)
        text = (f"Hi {k.name.split()[0]},\n\nI would like to introduce {first} for your {job.title} role. The attached summary maps {first}'s experience to each of your requirements, "
                f"including {listed}." + (f"\n\nTo be open about the gaps: I have no evidence yet of {', '.join(g.split(':')[0] for g in gaps)}, so that is worth covering at interview." if gaps else "")
                + f"\n\nWould you like to meet {first}?\n\nBest wishes,\n{user.name}\n{AGENCY['agency']['name']}")
        return Pack(claims=claims, gaps=gaps, email_subject=f"{job.title}: {first} for your shortlist", email_body=text)

    d, meta = llm.run(db, module="M3", prompt="submission_pack", schema=Pack, offline=offline,
                      inputs={"candidate_first_name": first, "job": {"title": job.title, "must": job.must, "nice": job.nice, "client": cl.name}, "lines": lines,
                              "contact_first_name": k.name.split()[0], "consultant": user.name})
    claims, dropped = check(d.claims, lines)
    private = [c.name, c.email, c.phone, c.address]
    doc = {"name": c.name, "title": c.title or job.title, "job": job.title, "client": cl.name, "claims": claims, "gaps": d.gaps,
           "cv": {"profile": f"{c.title or 'Professional'} with {c.years} years of experience in {c.sector.lower()}.", "skills": c.skills,
                  "experience": [{"title": h["title"], "company": h["company"], "dates": f"{h['from']} to {h['to'] or 'present'}", "points": h["points"]} for h in c.history]}}
    assert not any(x and x in str(doc["cv"]) for x in private[1:])
    token = secrets.token_hex(12)
    d.email_body += f"\n\nReply in one click (interested, interview or pass):\n/f/{token}"
    a = approvals.create(db, user, module="M3", kind="submission", title=f"Submit {c.name} to {cl.name}", channel="email", region=job.country, recipient=k.name, recipient_email=k.email,
                         subject=d.email_subject, body=d.email_body, meta=meta, object_type="candidate", object_id=c.id, rule=f"Removed from the client CV by policy: {', '.join(x.replace('_', ' ') for x in REMOVE)}.",
                         evidence=[{"ref": x["ref"], "label": x["requirement"], "text": x["source"]} for x in claims], payload={"job_id": job.id, "token": token, "link": f"/f/{token}", "doc": doc, "notice": introduced(db, c.id, cl.id), "dropped": dropped})
    secs = time.perf_counter() - started
    db.add(Timing(task="submission_pack", seconds=secs))
    db.commit()
    return {"approval_id": a.id, "seconds": round(secs, 2)}


def get_pack(db, aid):
    a = db.get(Approval, aid)
    if not a or a.kind != "submission":
        raise HTTPException(404, "Submission pack not found.")
    return a


@router.get("/pack/{aid}")
def read_pack(aid: int, db=Depends(get_db), user=Depends(current_user)):
    a = get_pack(db, aid)
    c = db.get(Candidate, a.object_id)
    return {"id": a.id, "status": a.status, "result": a.result, "subject": a.subject, "body": a.body, "recipient": a.recipient, "rule": a.rule, "model": a.model, "prompt_version": a.prompt_version,
            "job_id": a.payload["job_id"], "doc": a.payload["doc"], "notice": a.payload["notice"], "dropped": a.payload["dropped"], "ai_note": a.payload.get("ai_note"), "cv": match.cv(c), "notes": c.call_notes or []}


class Edit(BaseModel):
    claims: list[dict]
    gaps: list[str]


@router.put("/pack/{aid}")
def edit_pack(aid: int, body: Edit, db=Depends(get_db), user=Depends(role("consultant"))):
    a = get_pack(db, aid)
    if a.status != "pending":
        raise HTTPException(409, "This pack has already been decided.")
    old = {x["ref"] + x["requirement"]: x for x in a.payload["doc"]["claims"]}
    claims = [{**old[key], "claim": str(x["claim"]).strip()[:600]} for x in body.claims if (key := x.get("ref", "") + x.get("requirement", "")) in old and str(x.get("claim", "")).strip()]
    doc = {**a.payload["doc"], "claims": claims, "gaps": [g.strip()[:300] for g in body.gaps if g.strip()]}
    a.payload, a.edited = {**a.payload, "doc": doc}, True
    a.evidence = [{"ref": x["ref"], "label": x["requirement"], "text": x["source"]} for x in claims]
    audit.log(db, user, "draft_edited", "approval", a.id, "Summary edited by the consultant")
    db.commit()
    return read_pack(aid, db, user)


@router.get("/pack/{aid}/{kind}")
def download(aid: int, kind: str, db=Depends(get_db), user=Depends(current_user)):
    a = get_pack(db, aid)
    if kind not in ("docx", "pdf"):
        raise HTTPException(404, "Choose docx or pdf.")
    data = pack_docx(a.payload["doc"]) if kind == "docx" else pack_pdf(a.payload["doc"])
    mime = "application/pdf" if kind == "pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return Response(data, media_type=mime, headers={"Content-Disposition": f'{"inline" if kind == "pdf" else "attachment"}; filename="submission-{aid}.{kind}"'})


@approvals.handler("submission")
def _send(db, a, user):
    out = approvals.send(db, a)
    job = db.get(Job, a.payload["job_id"])
    cl = db.get(Client, job.client_id)
    s = Submission(candidate_id=a.object_id, job_id=job.id, client_id=cl.id, contact_id=job.contact_id, consultant_id=user.id, sent_at=now(), channel="email",
                   terms_version=cl.terms_version, status="awaiting", token=a.payload["token"])
    db.add(s)
    db.flush()
    ats.log_activity(db, "submission", s.id, f"Candidate {a.object_id} submitted to client {cl.id} under {cl.terms_version}")
    audit.log(db, user, "introduction_logged", "candidate", a.object_id, f"Submission {s.id}, terms {cl.terms_version}", client_id=cl.id)
    return f"{out}. Introduction logged {s.sent_at:%d %b %Y, %H:%M} under {cl.terms_version}."
