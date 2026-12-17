"""Explainable matching.

Scoring only ever sees the fields in scoring_view(). Name, photo, date of birth, address, contact
details and anything else that could stand in for a protected characteristic are never passed in.
"""
import re

from ..db import now


def an(phrase):
    """"engineering company" -> "an engineering company"."""
    return f"{'an' if phrase[:1].lower() in 'aeiou' or phrase.startswith(('HR', 'FP')) else 'a'} {phrase}"


def months_since(when):
    return max(0, round((now() - when).days / 30.4))


def cv(c):
    """Numbered CV lines. Built from the structured record when no original file is stored."""
    if c.cv_lines:
        return c.cv_lines
    out = [c.name, c.title or "", f"{c.email} | {c.phone}", c.address,
           *([f"Date of birth: {c.date_of_birth:%d %B %Y}"] if c.date_of_birth else []),
           "PROFILE", f"{c.title or 'Professional'} with {c.years} years of experience in {c.sector.lower()}.",
           "SKILLS", ", ".join(c.skills), "EXPERIENCE"]
    for h in c.history:
        out.append(f"{h['from']} to {h['to'] or 'present'}: {h['title']}, {h['company']}")
        out += [f"- {p}" for p in h["points"]]
    return out


# Contact details, dates of birth and similar, wherever an uploaded CV puts them.
PERSONAL = re.compile(r"@|\+\d[\d ()-]{7,}\d|\b(?:\d[ ()-]?){9,}\d\b|linkedin\.com|^(address|date of birth|dob|born|age|nationality|marital status|gender)\b", re.I)


def scoring_view(c):
    private = {c.name, c.address, f"{c.email} | {c.phone}"}
    lines = [(i, t) for i, t in enumerate(cv(c), 1) if t not in private and not PERSONAL.search(t)]
    return {"skills": c.skills, "title": c.title, "years": c.years, "city": c.city, "country": c.country, "lines": lines,
            "idle_months": months_since(c.last_activity), "availability": c.availability}


def find_line(lines, term):
    """Prefer a line that shows the skill in use over the plain skills list."""
    low = term.lower()
    lines = [(i, x) for i, x in lines if low in x.lower()]
    if not lines:
        return None
    rx = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.I)   # whole words, so SQL does not match PostgreSQL
    hits = [(i, x) for i, x in lines if rx.search(x)]
    return next((h for h in hits if h[1].startswith("-")), hits[0] if hits else None)


def score(c, job, view=None):
    v = view or scoring_view(c)
    ev, gaps, pts = [], [], 0.0
    weight = 55 / max(1, len(job.must))
    for skill in job.must:
        hit = find_line(v["lines"], skill)
        if hit:
            pts += weight
            ev.append({"ref": f"CV:{hit[0]}", "label": skill, "text": hit[1]})
        else:
            gaps.append(f"No evidence of {skill}")
    for skill in job.nice:
        hit = find_line(v["lines"], skill)
        if hit:
            pts += 10 / max(1, len(job.nice))
            ev.append({"ref": f"CV:{hit[0]}", "label": f"{skill} (nice to have)", "text": hit[1]})
    if v["title"] and (v["title"] == job.title or v["title"].split()[-1] == job.title.split()[-1]):
        pts += 15 if v["title"] == job.title else 9
        ev.append({"ref": "CV:2", "label": "Role history", "text": v["title"]})
    if v["years"] >= job.min_years:
        pts += 10
        ev.append({"ref": "ATS:years", "label": "Experience", "text": f"{v['years']} years against {job.min_years} asked"})
    else:
        gaps.append(f"{v['years']} years of experience against {job.min_years} asked")
    if v["city"] == job.city:
        pts += 10
        ev.append({"ref": "ATS:city", "label": "Location", "text": v["city"]})
    elif v["city"] is None:
        gaps.append("Location missing on the record")
    elif job.remote != "Office":
        pts += 5
        ev.append({"ref": "ATS:city", "label": "Location", "text": f"{v['city']}, role is {job.remote.lower()}"})
    else:
        gaps.append(f"Based in {v['city']}, role is in {job.city}")
    return {"score": round(min(pts, 100)), "evidence": ev, "gaps": gaps}
