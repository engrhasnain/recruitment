"""M5 Candidate engagement and screening.

The chat follows a script and rubric the consultant approved beforehand, which is how it can reply in
seconds and still keep a person in charge. Nothing in this file can reject a candidate: a low score
only changes which review list the conversation appears in.
"""
import json
import re
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..adapters.ats import ats
from ..core import audit, regions
from ..core.security import current_user, role
from ..db import get_db, now
from ..models import Chat, Client, Job, Task, User
from ..settings import AGENCY, CONFIG, REGIONS

router = APIRouter(prefix="/m5", tags=["M5 Screening"])
public = APIRouter(prefix="/public/chat", tags=["Candidate chat"])
SCRIPT = json.loads((CONFIG / "chat.json").read_text(encoding="utf-8"))
LANGS = [k for k, v in SCRIPT.items() if isinstance(v, dict)]
STEPS = ["availability", "location", "interest", "skill", "salary", "work_auth"]
NAMES = {"availability": "Availability", "location": "Location", "interest": "Role interest", "skill": "Core skill", "salary": "Salary expectation", "work_auth": "Work authorisation"}


def place(city, remote):
    return city, remote if remote and remote != "Not stated" else None


def questions(country, city, remote, pay, skill, lang="en"):
    """The six questions the chat asks for one job. The brief shows this same list before it is approved."""
    t, f = SCRIPT[lang], {"city": city, "remote": remote, "pay": pay, "skill": skill}
    keys = {"location": "location" if remote else "location_open", "salary": "salary" if pay else "salary_open"}
    return {k: REGIONS[country]["work_auth_question"] if k == "work_auth" else t[keys.get(k, k)].format(**f) for k in STEPS}


def skill_for(job):
    return (job.ad or {}).get("screen_skill") or (job.must[0] if job.must else job.title)


def say(chat, key, job, db):
    t, agency = SCRIPT[chat.language], AGENCY["agency"]["name"]
    pay = f"{regions.money(job.country, job.salary_min)}{' to ' if chat.language == 'en' else ' - '}{regions.money(job.country, job.salary_max)}" if job.salary_min else None
    if key in STEPS:
        return questions(job.country, *place(job.city, job.remote), pay, skill_for(job), chat.language)[key]
    return t[key].format(name=chat.candidate_name.split()[0], agency=agency, job=job.title, city=job.city,
                         consultant=db.get(User, job.owner_id).name)


def grade(step, text, job):
    """0 = unclear or does not fit, 1 = partly, 2 = fits. Always returns the reason."""
    t = text.lower()
    no = re.search(r"\b(no|not|cannot|can't|nein|nicht|nee|niet)\b", t)
    yes = re.search(r"\b(yes|yeah|sure|works|fine|happy|ja|passt|gerne|prima|klopt)\b", t)
    if step == "availability":
        if re.search(r"immediate|now|straight away|sofort|direct|[1-4] ?(week|woche|wek)|two weeks|1 month|one month|a month|ein(en)? monat|een maand", t):
            return 2, "Can start within about a month"
        return (1, "Longer notice period") if re.search(r"month|monat|maand|week|woche|\d", t) else (0, "No clear start date")
    if step == "location":
        return (2, f"Confirms {job.city}") if yes and not no else (0, "Location may not suit") if no else (1, "Not clear, ask again")
    if step == "interest":
        return (2, "Gives specific reasons") if len(t.split()) >= 8 else (1, "Short answer, worth exploring on a call")
    if step == "skill":
        hits = [m for m in job.must if m.lower() in t]
        if hits and len(t.split()) >= 10:
            return 2, f"Gives an example and mentions {', '.join(hits)}"
        return (1, "Example given, but the skill is not named") if len(t.split()) >= 10 else (0, "No example given")
    if step == "salary":
        nums = [int(a + (b or "")) * (1000 if not b and int(a) < 1000 else 1) for a, b in re.findall(r"(\d{2,3})[,. ]?(\d{3})?", t)]
        if not nums:
            return 1, "No figure given"
        if not job.salary_max:
            return 1, "No pay range set for this job"
        return (2, "Inside the range") if min(nums) <= job.salary_max else (0, "Above the range")
    if re.search(r"sponsor|permit|visa|genehmigung|vergunning|not sure|unsicher", t) and not re.search(r"\b(no|not|without|don't|kein\w*|geen)\b.{0,20}(sponsor|permit|visa|genehmigung|vergunning)", t):
        return 1, "May need support. A consultant should check."
    return (2, "Says they are entitled to work") if yes else (1, "Not clear. A consultant should check.")


def add(chat, who, text):
    chat.messages = [*chat.messages, {"from": who, "text": text, "at": str(now())}]


def public_view(chat, job, db):
    return {"token": chat.token, "status": "open" if chat.status == "in_progress" else "finished", "messages": chat.messages, "agency": AGENCY["agency"]["name"], "job": job.title, "city": job.city, "step": min(chat.step, len(STEPS)), "steps": len(STEPS)}


@public.get("/jobs/{job_id}")
def intro(job_id: int, db=Depends(get_db)):
    j = db.get(Job, job_id)
    if not j or j.status != "open":
        raise HTTPException(404, "This job is no longer open.")
    return {"agency": AGENCY["agency"]["name"], "job": j.title, "city": j.city, "remote": j.remote, "languages": [{"code": k, "label": SCRIPT[k]["label"]} for k in LANGS]}


class Start(BaseModel):
    job_id: int
    name: str
    language: str = "en"


@public.post("")
def start(body: Start, db=Depends(get_db)):
    j = db.get(Job, body.job_id)
    if not j or j.status != "open":
        raise HTTPException(404, "This job is no longer open.")
    if not body.name.strip() or body.language not in LANGS:
        raise HTTPException(422, "Enter your name.")
    c = Chat(token=secrets.token_hex(16), job_id=j.id, candidate_name=body.name.strip()[:80], language=body.language, step=0, status="in_progress", messages=[], scores=[], created_at=now())
    db.add(c)
    add(c, "assistant", say(c, "hello", j, db))
    add(c, "assistant", say(c, STEPS[0], j, db))
    db.flush()
    audit.log(db, "Screening assistant", "chat_started", "chat", c.id, "AI disclosure shown", prompt_version=SCRIPT["version"])
    db.commit()
    return public_view(c, j, db)


def by_token(db, token):
    c = db.query(Chat).filter_by(token=token).first()
    if not c:
        raise HTTPException(404, "Conversation not found.")
    return c, db.get(Job, c.job_id)


@public.get("/{token}")
def read(token: str, db=Depends(get_db)):
    c, j = by_token(db, token)
    return public_view(c, j, db)


class Say(BaseModel):
    text: str


@public.post("/{token}")
def answer(token: str, body: Say, db=Depends(get_db)):
    t0 = time.perf_counter()
    c, j = by_token(db, token)
    text = body.text.strip()[:2000]
    if not text:
        raise HTTPException(422, "Type an answer first.")
    add(c, "candidate", text)
    if c.status != "in_progress":
        add(c, "assistant", say(c, "after", j, db))
    elif re.fullmatch(r"\W*(human|mensch|mens)\W*", text.lower()) or re.search(r"(speak|talk|sprechen|spreken|praten).{0,20}(human|person|someone|mensch|mens|jemand|iemand)", text.lower()):
        c.status = "human_requested"
        add(c, "assistant", say(c, "human", j, db))
        db.add(Task(owner_id=j.owner_id, title=f"Call {c.candidate_name}: asked to speak to a person", detail=f"{j.title}, {j.city}", module="M5", at=now()))
        audit.log(db, "Screening assistant", "human_requested", "chat", c.id, "Conversation handed to the consultant", prompt_version=SCRIPT["version"])
    else:
        step = STEPS[c.step]
        pts, why = grade(step, text, j)
        c.scores = [*c.scores, {"step": step, "label": NAMES[step], "points": pts, "max": 2, "reason": why, "quote": text}]
        c.step += 1
        if c.step < len(STEPS):
            add(c, "assistant", say(c, STEPS[c.step], j, db))
        else:
            total = sum(s["points"] for s in c.scores)
            c.status = "ready_for_review" if total >= 8 and all(s["points"] for s in c.scores) else "needs_review"
            add(c, "assistant", say(c, "done", j, db))
            audit.log(db, "Screening assistant", "screening_finished", "chat", c.id, f"{total} of {2 * len(STEPS)} points, sent to a consultant for review", prompt_version=SCRIPT["version"])
    db.commit()
    return {**public_view(c, j, db), "reply_ms": int((time.perf_counter() - t0) * 1000)}


@router.get("/chats")
def chats(db=Depends(get_db), user=Depends(current_user)):
    out = []
    for c in db.query(Chat).order_by(Chat.id.desc()).limit(100):
        j = db.get(Job, c.job_id)
        out.append({"id": c.id, "name": c.candidate_name, "job": j.title, "client": db.get(Client, j.client_id).name, "country": j.country, "status": c.status, "points": sum(s["points"] for s in c.scores), "max": 2 * len(STEPS),
                    "scores": c.scores, "messages": c.messages, "language": c.language, "created_at": c.created_at, "rubric_by": (j.ad or {}).get("screening_approved_by"), "script": SCRIPT["version"]})
    return out


class Decision(BaseModel):
    decision: str
    note: str = ""


@router.post("/chats/{cid}/decide")
def decide(cid: int, body: Decision, db=Depends(get_db), user=Depends(role("consultant"))):
    """Only a signed-in consultant can move a candidate forward or close the conversation."""
    c = db.get(Chat, cid)
    if not c or body.decision not in ("forward", "close"):
        raise HTTPException(422, "Choose move forward or close.")
    if body.decision == "close" and not body.note.strip():
        raise HTTPException(422, "Write a short reason. It is stored with your name.")
    c.status = "moved_forward" if body.decision == "forward" else "closed_by_consultant"
    ats.log_activity(db, "job", c.job_id, f"Screening {c.id}: {c.status.replace('_', ' ')} by {user.name}")
    audit.log(db, user, "screening_decision", "chat", c.id, c.status.replace("_", " ") + (f": {body.note.strip()[:200]}" if body.note.strip() else ""))
    db.commit()
    return {"ok": True}
