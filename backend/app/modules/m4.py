"""M4 Job intake to brief and job ad. Pay-range gate and language check come from configuration."""
import json
import re
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..adapters.ats import ats
from ..core import approvals, audit, llm, regions
from ..core.match import an
from ..core.security import current_user, role
from ..db import get_db, now
from ..models import Approval, Brief, Client, Contact, Job, Timing
from ..seed import CITIES, SECTORS
from ..settings import AGENCY, CONFIG, LANGUAGE, REGIONS
from . import m5

router = APIRouter(prefix="/m4", tags=["M4 Job intake"])
TITLES = {t: (s, d) for s, ts in SECTORS.items() for t, d in ts.items()}
SKILLS = sorted({k for _, (_, d) in TITLES.items() for k in d[0] + d[1]}, key=len, reverse=True)
CITY_OF = {c: k for k, cs in CITIES.items() for c in cs}
FLAGS = [(p, kind, alt) for kind, d in LANGUAGE.items() for p, alt in d.items()]


def language_check(text):
    out = []
    for phrase, kind, alt in FLAGS:
        for m in re.finditer(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", text, re.I):
            out.append({"phrase": m.group(0), "kind": {"age": "Age-coded", "gender": "Gender-coded", "exclusion": "Exclusionary"}[kind], "suggestion": alt, "start": m.start()})
    return sorted(out, key=lambda x: x["start"])


def neutral(text):
    for phrase, _, alt in sorted(FLAGS, key=lambda f: -len(f[0])):
        text = re.sub(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", "" if alt.startswith("(") else alt, text, flags=re.I)
    return re.sub(r" +([.,])", r"\1", re.sub(r" {2,}", " ", text)).strip()


class Item(BaseModel):
    text: str
    ref: str


class BriefData(BaseModel):
    title: str | None = None
    must: list[Item] = []
    nice: list[Item] = []
    min_years: int | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    city: str | None = None
    remote: str | None = None
    start: str | None = None
    process: str | None = None
    own_words: str | None = None
    refs: dict[str, str] = {}
    open_questions: list[str] = []


def extract(lines):
    d, refs = BriefData(), {}

    def put(field, value, i):
        if getattr(d, field) is None:
            setattr(d, field, value)
            refs[field] = f"INTAKE:{i}"

    for i, raw in enumerate(lines, 1):
        if raw.lower().startswith("consultant:"):
            continue
        t = re.sub(r"^\w+:\s*", "", raw) if raw.lower().startswith("client:") else raw
        low = t.lower()
        for title in TITLES:
            if title.lower() in low:
                put("title", title, i)
        for sentence in re.split(r"(?<=[.!?])\s+", t):
            s = sentence.lower()
            bonus = re.search(r"\b(bonus|nice to have|plus|ideally|advantage|preferred)\b", s)
            core = re.search(r"\b(must|need|needs|essential|required|solid)\b", s)
            for k in SKILLS:
                if re.search(rf"(?<!\w){re.escape(k.lower())}(?!\w)", s) and k not in [x.text for x in d.must + d.nice]:
                    if bonus:
                        d.nice.append(Item(text=k, ref=f"INTAKE:{i}"))
                    elif core:
                        d.must.append(Item(text=k, ref=f"INTAKE:{i}"))
        if m := re.search(r"(\d{1,2})\+? years", low):
            put("min_years", int(m.group(1)), i)
        if m := re.search(r"(\d{2,3})[,.]?(\d{3})\D{1,12}(\d{2,3})[,.]?(\d{3})\b", t):
            put("salary_min", int(m.group(1) + m.group(2)), i)
            put("salary_max", int(m.group(3) + m.group(4)), i)
        for c in CITY_OF:
            if c.lower() in low:
                put("city", c, i)
        if m := re.search(r"\b(hybrid|fully remote|remote|in the office|on site|office-based)\b", low):
            put("remote", {"hybrid": "Hybrid", "fully remote": "Remote", "remote": "Remote"}.get(m.group(1), "Office"), i)
        if m := re.search(r"start (?:by|in|on|from) ([^.?]+)", t, re.I):
            put("start", re.sub(r" if possible$", "", m.group(1)), i)
        if re.search(r"\b(stages?|interviews|technical interview)\b", low):
            put("process", re.sub(r"^(the|our) process (is|has) ", "", t, flags=re.I).rstrip(".").capitalize(), i)
        if language_check(t):
            put("own_words", t, i)
    d.refs = refs
    asks = {"title": "What is the job title?", "salary_min": "What is the pay range?", "city": "Where is the role based?", "remote": "What is the remote policy?", "start": "When should they start?",
            "process": "What does the interview process look like?", "min_years": "How many years of experience are needed?"}
    d.open_questions = [q for f, q in asks.items() if getattr(d, f) is None] + ([] if d.must else ["Which skills are essential?"])
    return d


def validate(d, lines):
    """Every reference must point at a real intake line, or the value is dropped."""
    ok = {f"INTAKE:{i}" for i in range(1, len(lines) + 1)}
    if any(x.ref not in ok for x in d.must + d.nice) or any(r not in ok for r in d.refs.values()):
        raise ValueError("citation not found in the intake notes")


def pay_text(d, country):
    return f"{regions.money(country, d['salary_min'])} to {regions.money(country, d['salary_max'])}" if d["salary_min"] and d["salary_max"] else None


def screening(d, country):
    must = [x["text"] for x in d["must"]]
    skill = d.get("screen_skill") or (must[0] if must else d["title"] or "[Skill missing]")
    return list(m5.questions(country, d["city"] or "[Location missing]", d["remote"], pay_text(d, country), skill).values())


def outputs(d, client, country):
    """Ads, screening questions and search string, built only from the brief."""
    title, where = d["title"] or "[Job title missing]", d["city"] or "[Location missing]"
    must, nice = [x["text"] for x in d["must"]], [x["text"] for x in d["nice"]]
    pay = pay_text(d, country)
    facts = [f"Location: {where}" + (f", {d['remote'].lower()}" if d["remote"] else ""), *([f"Pay: {pay}"] if pay else []), *([f"Start: {d['start']}"] if d["start"] else [])]
    words = re.sub(r"^honestly,? ", "", d["own_words"], flags=re.I) if d.get("own_words") else None
    words = words[0].upper() + words[1:] if words else None
    standard = "\n".join([f"{title}", "", f"Our client, {an(client.sector.lower())} company in {where}, is hiring {an(title)}.", *([words] if words else []), "", *facts, "", "What you will need", *[f"- {m}" for m in must],
                          *([f"- {d['min_years']}+ years of relevant experience"] if d["min_years"] else []), *(["", "Useful but not essential", *[f"- {n}" for n in nice]] if nice else []),
                          *(["", f"Interview process: {d['process']}"] if d["process"] else []), "", "To apply, send your CV. Ask us if you need any adjustments to the process."])
    short = f"{title}, {where}. " + (f"{pay}. " if pay else "") + (f"You bring {', '.join(must[:3])}. " if must else "") + "Apply with your CV and we will reply the same day."
    social = f"We are helping {an(client.sector.lower())} company in {where} hire {an(title)}." + (f" Pay is {pay}." if pay else "") + (f" It suits someone strong in {must[0]}" + (f" and {must[1]}." if len(must) > 1 else ".") if must else "") + " Know someone? Send them our way."
    family = title.split()[-1] if d["title"] else ""
    search = " AND ".join([f'("{title}" OR "{family}")'] + [f'"{m}"' for m in must[:3]] + ([f'({" OR ".join(chr(34) + n + chr(34) for n in nice)})'] if nice else [])) if d["title"] else ""
    ads = [{"name": "Standard", "text": standard}, {"name": "Short", "text": short}, {"name": "Social post", "text": social}]
    return {"ads": ads, "screening": screening(d, country), "search": search}


def gate(country, d):
    if regions.rule(country, "pay_range_required") and not (d["salary_min"] and d["salary_max"]):
        return f"{REGIONS[country]['name']}: {regions.text(country, 'pay_range_required')} Add a pay range to export or publish this ad."
    return None


def view(db, b):
    cl = db.get(Client, b.data["client_id"])
    return {"id": b.id, "status": b.status, "country": b.country, "client": {"id": cl.id, "name": cl.name}, "job_id": b.job_id, "lines": b.intake.splitlines(), "brief": b.data["brief"], "ads": [{**a, "flags": language_check(a["text"])} for a in b.data["ads"]],
            "screening": b.data["screening"], "search": b.data["search"], "blocked": gate(b.country, b.data["brief"]), "meta": b.data["meta"], "currency": REGIONS[b.country]["symbol"], "seconds": b.data["seconds"]}


@router.get("/samples")
def samples(db=Depends(get_db), user=Depends(current_user)):
    out = json.loads((CONFIG / "intake_samples.json").read_text(encoding="utf-8"))
    sector = {"GB": "Technology", "DE": "Engineering", "US": "Engineering"}
    for s in out:
        cl = db.query(Client).filter(Client.country == s["country"], Client.sector == sector[s["country"]]).order_by(Client.id.desc()).first()
        s["client"] = {"id": cl.id, "name": cl.name}
    return out


class Intake(BaseModel):
    text: str
    client_id: int


@router.post("/briefs")
def make_brief(body: Intake, db=Depends(get_db), user=Depends(role("consultant"))):
    cl = db.get(Client, body.client_id)
    lines = [x.strip() for x in body.text.strip().splitlines() if x.strip()]
    if not cl or not lines or len(body.text) > 40000:
        raise HTTPException(422, "Paste the intake notes and choose a client.")
    t = time.perf_counter()
    d, meta = llm.run(db, module="M4", prompt="job_brief", schema=BriefData, offline=lambda: extract(lines), accept=lambda o: validate(o, lines),
                      inputs={"lines": {f"INTAKE:{i}": x for i, x in enumerate(lines, 1)}, "known_titles": list(TITLES)})
    data = d.model_dump()
    secs = time.perf_counter() - t
    b = Brief(intake="\n".join(lines), country=cl.country, created_at=now(), data={"client_id": cl.id, "brief": data, "meta": meta, "seconds": round(secs, 2), **outputs(data, cl, cl.country)})
    db.add(b)
    db.add(Timing(task="job_brief", seconds=secs))
    db.flush()
    audit.log(db, user, "brief_drafted", "brief", b.id, "Brief drafted from intake notes", client_id=cl.id, model=meta["model"], prompt_version=meta["prompt_version"])
    db.commit()
    return view(db, b)


def get_brief(db, bid):
    b = db.get(Brief, bid)
    if not b:
        raise HTTPException(404, "Brief not found.")
    return b


@router.get("/briefs/{bid}")
def read_brief(bid: int, db=Depends(get_db), user=Depends(current_user)):
    return view(db, get_brief(db, bid))


class Patch(BaseModel):
    salary_min: int | None = None
    salary_max: int | None = None
    ad_index: int | None = None
    ad_text: str | None = None
    use_neutral: bool = False
    screen_skill: str | None = None


@router.patch("/briefs/{bid}")
def patch(bid: int, body: Patch, db=Depends(get_db), user=Depends(role("consultant"))):
    b = get_brief(db, bid)
    if b.status == "published":
        raise HTTPException(409, "This ad is already published.")
    data = dict(b.data)
    if body.salary_min is not None or body.salary_max is not None:
        if not body.salary_min or not body.salary_max or not 0 < body.salary_min <= body.salary_max:
            raise HTTPException(422, "Enter a lower and an upper figure, lowest first.")
        brief = {**data["brief"], "salary_min": body.salary_min, "salary_max": body.salary_max, "refs": {**data["brief"]["refs"], "salary_min": "CONSULTANT", "salary_max": "CONSULTANT"},
                 "open_questions": [q for q in data["brief"]["open_questions"] if "pay range" not in q]}
        data = {**data, "brief": brief, **outputs(brief, db.get(Client, data["client_id"]), b.country)}
    if body.screen_skill is not None:
        if b.status != "draft" or body.screen_skill not in [x["text"] for x in data["brief"]["must"]]:
            raise HTTPException(422, "Choose one of the essential skills before you approve the brief.")
        data["brief"] = {**data["brief"], "screen_skill": body.screen_skill}
        data["screening"] = screening(data["brief"], b.country)
    if body.ad_index is not None and 0 <= body.ad_index < len(data["ads"]):
        ads = [dict(a) for a in data["ads"]]
        if body.ad_text is not None:
            ads[body.ad_index]["text"] = body.ad_text[:8000]
        if body.use_neutral:
            ads[body.ad_index]["text"] = neutral_ad(ads[body.ad_index]["text"])
        data["ads"] = ads
    b.data = data
    audit.log(db, user, "brief_edited", "brief", b.id, "Neutral wording applied" if body.use_neutral else "Brief or ad edited")
    db.commit()
    return view(db, b)


def neutral_ad(text):
    return "\n".join(neutral(x) if language_check(x) else x for x in text.split("\n"))


@router.post("/briefs/{bid}/approve")
def approve_brief(bid: int, db=Depends(get_db), user=Depends(role("consultant"))):
    b = get_brief(db, bid)
    d = b.data["brief"]
    if b.status != "draft":
        raise HTTPException(409, "This brief is already approved.")
    if not d["title"] or not d["must"] or not d["city"]:
        raise HTTPException(409, "The brief still needs a title, a location and at least one essential skill.")
    cl = db.get(Client, b.data["client_id"])
    k = db.query(Contact).filter_by(client_id=cl.id).first()
    j = Job(client_id=cl.id, contact_id=k.id, owner_id=user.id, title=d["title"], sector=TITLES.get(d["title"], (cl.sector,))[0], city=d["city"], country=b.country, salary_min=d["salary_min"], salary_max=d["salary_max"],
            must=[x["text"] for x in d["must"]], nice=[x["text"] for x in d["nice"]], min_years=d["min_years"] or 0, remote=d["remote"] or "Not stated", status="open", opened_at=now(),
            ad={"screening_approved_by": user.name, "screen_skill": d.get("screen_skill")})
    db.add(j)
    db.flush()
    b.status, b.job_id = "approved", j.id
    ats.log_activity(db, "job", j.id, "Job opened from an approved brief")
    audit.log(db, user, "brief_approved", "brief", b.id, f"Job {j.id} opened, screening rubric approved", client_id=cl.id)
    db.commit()
    return view(db, b)


class Publish(BaseModel):
    ad_index: int


@router.post("/briefs/{bid}/publish")
def publish(bid: int, body: Publish, db=Depends(get_db), user=Depends(role("consultant"))):
    b = get_brief(db, bid)
    if b.status != "approved":
        raise HTTPException(409, "Approve the brief first." if b.status == "draft" else "This ad is already published.")
    if why := gate(b.country, b.data["brief"]):
        raise HTTPException(409, why)
    if not 0 <= body.ad_index < len(b.data["ads"]):
        raise HTTPException(422, "Choose an ad.")
    if db.query(Approval).filter_by(kind="job_ad", object_id=b.id, status="pending").first():
        raise HTTPException(409, "An ad for this job is already waiting for approval.")
    ad, flags = b.data["ads"][body.ad_index], language_check(b.data["ads"][body.ad_index]["text"])
    a = approvals.create(db, user, module="M4", kind="job_ad", title=f"Publish ad: {b.data['brief']['title']}", channel="job_board", region=b.country, recipient="Mock job board", body=ad["text"], object_type="brief", object_id=b.id,
                         meta=b.data["meta"], rule=f"{REGIONS[b.country]['name']}: {regions.text(b.country, 'pay_range_required')}",
                         evidence=[{"ref": x["ref"], "label": x["text"], "text": b.intake.splitlines()[int(x["ref"].split(":")[1]) - 1]} for x in b.data["brief"]["must"]], payload={"flags": flags})
    db.commit()
    return {"approval_id": a.id, "flags": len(flags)}


@approvals.handler("job_ad")
def _publish(db, a, user):
    b = db.get(Brief, a.object_id)
    if why := gate(b.country, b.data["brief"]):
        raise approvals.Blocked(why)
    b.status = "published"
    ats.log_activity(db, "job", b.job_id, "Ad published to the mock job board")
    return "Published to the mock job board (nothing was posted publicly)"


class Check(BaseModel):
    text: str


@router.post("/language-check")
def check(body: Check, user=Depends(current_user)):
    return {"flags": language_check(body.text[:20000]), "neutral": neutral_ad(body.text[:20000])}
