"""Changing a country rule, and checking match results for uneven outcomes.

Compliance proposes a change, the owner approves it. Until then every module keeps the old value.
"""
import time
from collections import defaultdict
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..core import approvals, audit, match, regions
from ..core.security import current_user, role
from ..db import get_db, now
from ..models import Approval, Candidate, Job, Setting
from ..settings import AGENCY, REGIONS

router = APIRouter(prefix="/rules", tags=["Rules"])
LABEL = {"b2b_email": "Cold email to clients", "candidate_message_needs_consent": "Messages to candidates", "retention_months": "Keeping candidate data",
         "pay_range_required": "Pay range in job ads", "ask_pay_history": "Asking about pay history", "ai_selection": "AI in selection"}


class Change(BaseModel):
    country: str
    key: str
    months: int | None = None
    confirmed_by: str = ""
    confirmed_on: date | None = None


@router.post("/changes")
def propose(body: Change, db=Depends(get_db), user=Depends(role("compliance"))):
    if body.country not in REGIONS or body.key not in LABEL:
        raise HTTPException(422, "Unknown setting.")
    old, who = REGIONS[body.country][body.key]["value"], body.confirmed_by.strip()[:120]
    new = body.months if body.key == "retention_months" and body.months else old
    if body.key == "retention_months" and not 1 <= new <= 120:
        raise HTTPException(422, "Choose between 1 and 120 months.")
    if new == old and not who:
        raise HTTPException(422, "Change the value, or say which lawyer confirmed it.")
    if who and (body.confirmed_on or now().date()) > now().date():
        raise HTTPException(422, "The confirmation date cannot be in the future.")
    name = f"{REGIONS[body.country]['name']}: {LABEL[body.key].lower()}"
    if any(a.payload["key"] == body.key for a in db.query(Approval).filter_by(kind="setting_change", status="pending", region=body.country)):
        raise HTTPException(409, "A change to this setting is already waiting for the owner.")
    on = (body.confirmed_on or now().date()).isoformat() if who else None
    text = [f"Change from {old} to {new} months." if new != old else "The value stays the same.", f"Confirmed by {who} on {on}." if who else "Not confirmed by counsel. The warning stays."]
    a = approvals.create(db, user, module="CORE", kind="setting_change", title=name, channel="setting", region=body.country, needs_role="owner", body=" ".join(text),
                         object_type="setting", evidence=[{"ref": f"RULE:{body.key}", "label": "Today", "text": REGIONS[body.country][body.key]["text"]}],
                         rule="Settings change only after the owner approves.", payload={"key": body.key, "value": new, "confirmed_by": who, "confirmed_on": on})
    db.commit()
    return {"approval_id": a.id}


@approvals.handler("setting_change")
def _apply(db, a, user):
    p = a.payload
    old = REGIONS[a.region][p["key"]]
    same = p["value"] == old["value"]     # a confirmation belongs to the value it was given for
    db.add(Setting(country=a.region, key=p["key"], value=p["value"], confirmed_by=p["confirmed_by"] or (old.get("confirmed_by") if same else None),
                   confirmed_on=p["confirmed_on"] or (old["confirmed_on"] if same else None), approved_by=user.name, at=now()))
    db.flush()
    regions.apply_saved(db)
    return "Setting saved" + (". Run the database audit again to apply it." if p["key"] == "retention_months" and not same else "")


# --- Uneven outcomes ----------------------------------------------------------------------------------

BANDS = [(0, 29, "Under 30"), (30, 39, "30 to 39"), (40, 49, "40 to 49"), (50, 200, "50 and over")]
LIMIT = AGENCY["fairness"]["flag_below"]


def band(c, today):
    age = int((today - c.date_of_birth).days / 365.25)
    return next(n for lo, hi, n in BANDS if lo <= age <= hi)


@router.post("/fairness")
def fairness(db=Depends(get_db), user=Depends(current_user)):
    """Who reaches the top 25 for each open job, by age band. Age is used here only and never in the score."""
    t = time.perf_counter()
    pools, today = defaultdict(list), now().date()
    for c in db.query(Candidate).filter(Candidate.merged_into.is_(None), Candidate.anonymised_at.is_(None)):
        pools[c.country, c.sector].append(c)
    seen, top, alt, jobs, unknown, views = defaultdict(int), defaultdict(int), defaultdict(int), 0, set(), {}
    for job in db.query(Job).filter_by(status="open"):
        jobs += 1
        scored = []
        for c in pools[job.country, job.sector]:
            if c.id not in views:
                views[c.id] = match.scoring_view(c)
            s = match.score(c, job, views[c.id])
            years = 10 * any(e["ref"] == "ATS:years" for e in s["evidence"])     # points from the minimum-years rule
            scored.append((s["score"], s["score"] - years, c))
            if c.date_of_birth:
                seen[band(c, today)] += 1
            else:
                unknown.add(c.id)
        for out, k in ((top, 0), (alt, 1)):
            for x in sorted(scored, key=lambda x: (-x[k], x[2].id))[:25]:
                if x[2].date_of_birth:
                    out[band(x[2], today)] += 1

    def rates(out):
        r = {b: out[b] / seen[b] for *_, b in BANDS if seen[b]}
        best = max(r.values(), default=0) or 1
        return r, {b: x / best for b, x in r.items()}

    (rate, ratio), (_, without) = rates(top), rates(alt)
    rows = [{"group": b, "compared": seen[b], "shortlisted": top[b], "rate": round(100 * rate[b], 1), "ratio": round(ratio[b], 2), "without_years": round(without[b], 2), "flag": ratio[b] < LIMIT} for b in rate]
    flagged = [x["group"] for x in rows if x["flag"]]
    audit.log(db, user, "fairness_checked", "instance", 0, f"{jobs} jobs by age band. Flagged: {', '.join(flagged) or 'none'}")
    db.commit()
    return {"rows": rows, "jobs": jobs, "unknown_age": len(unknown), "limit": LIMIT, "seconds": round(time.perf_counter() - t, 1)}
