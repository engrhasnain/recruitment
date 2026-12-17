"""One test per acceptance criterion in section 5 of the spec, plus the seven design principles."""
import inspect
import io
import re
import time
from datetime import timedelta

import pytest
from docx import Document
from pypdf import PdfReader
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

from app.core import approvals, llm, match
from app.db import now
from app.models import (Approval, AtsWrite, AuditEvent, CalendarEvent, Candidate, CandidateFile, Chat, Client, ComplianceItem, Contact, Interview, Job, LlmUsage, Message, Placement, SeedTruth, Submission, Suppression, Touchpoint, User, Worker)
from app.modules import m4, m5, m6


def email_contact(api, country="GB"):
    for c in api.get(f"/m1/lapsed?region={country}")["clients"]:
        for k in api.get(f"/m1/clients/{c['id']}")["contacts"]:
            if k["channel"] == "email":
                return c, k
    raise AssertionError("no emailable contact")


# --- M1 ------------------------------------------------------------------------------------------------

def test_m1_ranked_top_50_with_reasons(consultant, record):
    t = time.perf_counter()
    r = consultant.get("/m1/lapsed")
    secs = time.perf_counter() - t
    assert secs < 60 and r["placements_scanned"] >= 2000 and len(r["clients"]) == 50
    assert all(c["reason"] for c in r["clients"])
    assert [c["score"] for c in r["clients"]] == sorted((c["score"] for c in r["clients"]), reverse=True)
    record("M1", "Ranked top 50 lapsed clients from 2,000 placements in under 60 seconds, each with a reason", f"{secs:.2f} s, 50 of 50 with a reason")


def test_m1_every_draft_cites_a_real_fact(consultant, db, record):
    n = 0
    for c in consultant.get("/m1/lapsed?region=GB")["clients"][:15]:
        k = next((k for k in consultant.get(f"/m1/clients/{c['id']}")["contacts"]), None)
        a = db.get(Approval, consultant.post("/m1/draft", {"contact_id": k["id"]})["approval_id"])
        ev = next(e for e in a.evidence if e["ref"].startswith("ATS:placement"))
        p = db.get(Placement, int(ev["ref"].split()[-1]))
        assert p.client_id == c["id"] and p.title in a.body and f"{p.offer_accepted_at:%B %Y}" in a.body
        n += 1
    record("M1", "Every draft contains a verifiable fact and shows its source", f"{n} of {n} drafts")


def test_m1_nothing_sends_without_approval(consultant, db, record):
    _, k = email_contact(consultant)
    aid = consultant.post("/m1/draft", {"contact_id": k["id"]})["approval_id"]
    assert db.query(Message).filter_by(direction="out").count() == 0
    assert consultant.approve(aid)[0]["status"] == "approved"
    db.expire_all()
    m = db.query(Message).filter_by(direction="out").one()
    assert m.approval_id == aid and db.get(Approval, aid).decided_by == "Daniel Okafor"
    db.add(Message(direction="out", channel="email", party="x", email="x@mail.example", body="x"))
    with pytest.raises(IntegrityError):     # the database itself refuses an unapproved send
        db.commit()
    db.rollback()
    with pytest.raises(approvals.Blocked):
        approvals.send(db, Approval(status="pending"))
    record("M1", "Zero messages sent without a recorded approval", "Blocked in the approval code and by a database constraint")


def test_an_emptied_draft_is_not_sent(consultant, db):
    _, k = email_contact(consultant)
    aid = consultant.post("/m1/draft", {"contact_id": k["id"]})["approval_id"]
    for subject, body in (("Hello", "   "), ("  ", "A real message"), ("Hello", "")):
        r = consultant.approve(aid, subject=subject, body=body)[0]
        assert r["status"] == "error" and "empty" in r["result"]
    db.expire_all()
    assert db.get(Approval, aid).status == "pending" and db.query(Message).filter_by(direction="out").count() == 0
    assert consultant.approve(aid, subject="Hello", body="A real message")[0]["status"] == "approved"


def test_m1_unsubscribe_suppresses_everywhere(consultant, db, record):
    _, k = email_contact(consultant)
    consultant.approve(consultant.post("/m1/draft", {"contact_id": k["id"]})["approval_id"])
    waiting = consultant.post("/m1/draft", {"contact_id": k["id"]})["approval_id"]
    t = time.perf_counter()
    r = consultant.post("/m1/replies", {"email": k["email"], "text": "Please remove me from your list."})
    secs = time.perf_counter() - t
    assert r["label"] == "Unsubscribe" and secs < 60
    assert db.get(Approval, waiting).status == "withdrawn"
    assert db.query(Suppression).filter_by(email=k["email"].lower()).count() == 1
    consultant.post("/m1/draft", {"contact_id": k["id"]}, code=409)
    record("M1", "Unsubscribe reply suppresses the contact in every sequence within one minute", f"{secs:.2f} s, waiting drafts withdrawn")


@pytest.mark.parametrize("reply,label", [("Yes, call me on Tuesday", "Interested"), ("Not right now, try next quarter", "Not now"), ("I am out of the office until Monday", "Out of office"), ("STOP", "Unsubscribe")])
def test_m1_reply_classes(consultant, reply, label):
    _, k = email_contact(consultant)
    consultant.approve(consultant.post("/m1/draft", {"contact_id": k["id"]})["approval_id"])
    assert consultant.post("/m1/replies", {"email": k["email"], "text": reply})["label"] == label


def test_region_switch_changes_behaviour(consultant, db, record):
    _, k = email_contact(consultant)
    assert consultant.post("/m1/preview", {"contact_id": k["id"], "preview_country": "GB"})["channel"] == "email"
    assert consultant.post("/m1/preview", {"contact_id": k["id"], "preview_country": "DE"})["channel"] == "linkedin_task"
    assert db.query(Approval).count() == 0      # a preview saves nothing
    kd = db.query(Contact).join(Client).filter(Client.country == "DE", Contact.email_consent.is_(False)).first()
    r = consultant.post("/m1/draft", {"contact_id": kd.id})
    assert r["channel"] == "linkedin_task"
    assert "LinkedIn task" in consultant.approve(r["approval_id"])[0]["result"]
    assert db.query(Message).count() == 0
    record("Core", "Region switch changes behaviour: a German contact gets a LinkedIn task instead of an email", "Confirmed, no email created")


def test_uk_sole_trader_needs_consent(consultant, db):
    k = db.query(Contact).join(Client).filter(Client.country == "GB", Contact.sole_trader.is_(True)).first()
    assert consultant.post("/m1/draft", {"contact_id": k.id})["channel"] == "linkedin_task"


def test_three_touches_maximum(consultant):
    _, k = email_contact(consultant)
    for _ in range(3):
        consultant.approve(consultant.post("/m1/draft", {"contact_id": k["id"]})["approval_id"])
    consultant.post("/m1/draft", {"contact_id": k["id"]}, code=409)


# --- M2 ------------------------------------------------------------------------------------------------

def test_m2_audit_gives_every_record_a_status(consultant, db, record):
    r = consultant.post("/m2/audit")
    assert r["seconds"] < 600 and r["records"] == 10000 and sum(r["counts"].values()) == 10000
    assert db.query(Candidate).filter((Candidate.audit_status.is_(None)) | (Candidate.audit_reason.is_(None))).count() == 0
    assert all(r["counts"].values())
    record("M2", "10,000 records audited in under 10 minutes, every record has a status and a reason", f"{r['seconds']} s, 10,000 of 10,000")


def test_m2_campaign_never_reaches_expired_or_unconsented(consultant, db, record):
    consultant.post("/m2/audit")
    expired = [c.id for c in db.query(Candidate).filter_by(audit_status="Expired").limit(20)]
    no_consent = [c.id for c in db.query(Candidate).filter(Candidate.country.in_(["DE", "NL"]), Candidate.consent.is_(False), Candidate.audit_status != "Expired").limit(20)]
    r = consultant.post("/m2/campaign", {"job_id": 1, "candidate_ids": expired + no_consent})
    assert r["drafted"] == 0 and len(r["blocked"]) == 40 and all(b["reason"] for b in r["blocked"])
    # A record that expires between drafting and approval is stopped at the moment of sending
    ok = next(m for m in consultant.get("/m2/matches?job_id=1")["matches"] if not m["blocked"])
    consultant.post("/m2/campaign", {"job_id": 1, "candidate_ids": [ok["id"]]})
    a = db.query(Approval).filter_by(kind="reactivation").one()
    db.get(Candidate, ok["id"]).audit_status = "Expired"
    db.commit()
    assert consultant.approve(a.id)[0]["status"] == "blocked" and db.query(Message).count() == 0
    record("M2", "Campaign cannot send to Expired records or without consent where consent is required", "40 of 40 blocked when drafting, and checked again at sending")


def test_m2_candidate_update_reaches_ats(consultant, public, db, record):
    consultant.post("/m2/audit")
    m = next(m for m in consultant.get("/m2/matches?job_id=1")["matches"] if not m["blocked"])
    assert m["evidence"]
    consultant.post("/m2/campaign", {"job_id": 1, "candidate_ids": [m["id"]]})
    a = db.query(Approval).filter_by(kind="reactivation").one()
    assert "pay history" not in a.body.lower() and "current salary" not in a.body.lower()
    consultant.approve(a.id)
    token = a.payload["link"].split("/")[-1]
    public.get(f"/public/confirm/{token}")
    public.post(f"/public/confirm/{token}", {"availability": "2 weeks", "city": "Leeds", "title": "Senior Backend Engineer", "consent": False}, code=422)
    t = time.perf_counter()
    public.post(f"/public/confirm/{token}", {"availability": "2 weeks", "city": "Leeds", "title": "Senior Backend Engineer", "salary_expectation": 88000, "consent": True})
    secs = time.perf_counter() - t
    db.expire_all()
    c = db.get(Candidate, m["id"])
    assert (c.city, c.salary_expectation, c.audit_status) == ("Leeds", 88000, "Active") and secs < 60
    assert db.query(AtsWrite).filter_by(entity="candidate", entity_id=c.id, operation="update").count() == 1
    assert any(x["id"] == c.id and x["back"] for x in consultant.get("/m3/shortlist?job_id=1"))
    record("M2", "A candidate's page update appears in the ATS within one minute", f"{secs:.2f} s")


def test_m2_reports_export(consultant, record):
    consultant.post("/m2/audit")
    rows = consultant.get("/m2/report.csv").text.strip().splitlines()
    assert len(rows) == 10001
    pdf = "".join(p.extract_text() for p in PdfReader(io.BytesIO(consultant.get("/m2/report.pdf").content)).pages)
    assert "10,000 records" in pdf and "Needs re-consent" in pdf
    record("M2", "Audit report exports as PDF and CSV", "Both exported, CSV holds 10,000 records")


def test_m2_deletion_needs_compliance_and_is_logged(consultant, compliance, db):
    consultant.post("/m2/audit")
    r = consultant.post("/m2/deletions", {"size": 25})
    ids = db.get(Approval, r["approval_id"]).payload["ids"]
    assert consultant.approve(r["approval_id"])[0]["status"] == "error"
    assert db.query(Candidate).filter(Candidate.anonymised_at.is_not(None)).count() == 0
    before = {c.id: (c.name, c.email) for c in db.query(Candidate).filter(Candidate.id.in_(ids))}
    compliance.approve(r["approval_id"])
    db.expire_all()
    for c in db.query(Candidate).filter(Candidate.id.in_(ids)):
        assert c.name == f"Deleted record {c.id}" and not c.phone and not c.address and c.date_of_birth is None and c.history == [] and c.email != before[c.id][1]
    assert compliance.get("/m2/summary")["deleted"] == 25
    assert db.query(Placement).filter(Placement.candidate_id.in_(ids), ~Placement.candidate_name.startswith("Deleted")).count() == 0


# --- M3 ------------------------------------------------------------------------------------------------

def make_pack(api, db, job_id=1, idx=0):
    c = api.get(f"/m3/shortlist?job_id={job_id}")[idx]
    r = api.post("/m3/pack", {"candidate_id": c["id"], "job_id": job_id})
    return c, r, api.get(f"/m3/pack/{r['approval_id']}")


def test_m3_pack_is_fast_and_fully_traceable(consultant, db, record):
    claims, slowest, packs = 0, 0, 0
    for job in range(1, 13):
        for c in consultant.get(f"/m3/shortlist?job_id={job}")[:2]:
            r = consultant.post("/m3/pack", {"candidate_id": c["id"], "job_id": job})
            p = consultant.get(f"/m3/pack/{r['approval_id']}")
            slowest, packs = max(slowest, r["seconds"]), packs + 1
            assert p["doc"]["claims"]
            for x in p["doc"]["claims"]:
                kind, n = x["ref"].split(":")
                line = (p["cv"] if kind == "CV" else p["notes"])[int(n) - 1]
                assert line == x["source"]
                assert x["requirement"].lower() in line.lower() or kind == "NOTE"
                claims += 1
    assert slowest < 30
    record("M3", "Draft pack produced in under 30 seconds", f"Slowest of {packs} packs: {slowest:.2f} s")
    record("M3", "100 percent of summary claims traceable to a source line", f"{claims} of {claims} claims")


def test_m3_gaps_are_listed_not_guessed(consultant, db):
    job = db.get(Job, 1)
    gap = next(c for c in consultant.get("/m3/shortlist?job_id=1") if job.must[-1] not in db.get(Candidate, c["id"]).skills)
    r = consultant.post("/m3/pack", {"candidate_id": gap["id"], "job_id": 1})
    doc = consultant.get(f"/m3/pack/{r['approval_id']}")["doc"]
    assert any(g.startswith(job.must[-1]) for g in doc["gaps"]) and job.must[-1] not in [c["requirement"] for c in doc["claims"]]


def test_m3_invented_claims_are_dropped():
    from app.modules.m3 import Claim, check
    lines = {"CV:12": "- Used Python to cut turnaround time by 30%"}
    good, dropped = check([Claim(requirement="Python", claim="Cut turnaround time by 30% using Python.", ref="CV:12"), Claim(requirement="Python", claim="Cut turnaround time by 60%.", ref="CV:12"),
                           Claim(requirement="Kafka", claim="Expert in Kafka.", ref="CV:99"), Claim(requirement="AWS", claim="Knows AWS.", ref="CV:12")], lines)
    assert len(good) == 1 and len(dropped) == 3


def test_m3_word_and_pdf_on_20_cvs(consultant, db, record):
    done = 0
    for job in range(1, 25):
        for c in consultant.get(f"/m3/shortlist?job_id={job}")[:1]:
            if done == 20:
                break
            r = consultant.post("/m3/pack", {"candidate_id": c["id"], "job_id": job})
            person = db.get(Candidate, c["id"])
            doc = Document(io.BytesIO(consultant.get(f"/m3/pack/{r['approval_id']}/docx").content))
            word = "\n".join(p.text for p in doc.paragraphs)
            pdf = PdfReader(io.BytesIO(consultant.get(f"/m3/pack/{r['approval_id']}/pdf").content))
            ptext = "\n".join(p.extract_text() for p in pdf.pages)
            assert doc.sections[0].header.paragraphs[0].text == "Tarnwick Talent" and "Tarnwick Talent" in ptext
            for t in (word, ptext):
                assert "Summary against your requirements" in t and "Curriculum vitae" in t and person.history[0]["company"] in t
                for private in (person.email, person.phone, person.address, "Date of birth"):
                    assert private not in t
            assert 2 <= len(pdf.pages) <= 3 and all(len(p.extract_text()) > 150 for p in pdf.pages)
            done += 1
    assert done == 20
    record("M3", "Word and PDF match the template on 20 varied CVs", "20 of 20 exported, contact details removed, no blank or overflowing pages")


def test_m3_send_is_logged_as_introduction(consultant, db):
    c, r, p = make_pack(consultant, db)
    assert db.query(Submission).filter_by(candidate_id=c["id"], job_id=1).count() == 0
    res = consultant.approve(r["approval_id"])[0]
    assert "Introduction logged" in res["result"]
    s = db.query(Submission).filter_by(candidate_id=c["id"], job_id=1).one()
    assert s.terms_version and s.sent_at
    again = consultant.post("/m3/pack", {"candidate_id": c["id"], "job_id": 1})
    assert "Already introduced" in consultant.get(f"/m3/pack/{again['approval_id']}")["notice"]


# --- M6 ------------------------------------------------------------------------------------------------

def test_m6_click_updates_ats(public, db, record):
    s = db.query(Submission).filter_by(status="awaiting").first()
    t = time.perf_counter()
    public.post(f"/public/feedback/{s.token}", {"choice": "passed"}, code=422)
    public.post(f"/public/feedback/{s.token}", {"choice": "passed", "reason": "Salary too high"})
    secs = time.perf_counter() - t
    db.expire_all()
    assert (db.get(Submission, s.id).status, db.get(Submission, s.id).reason) == ("passed", "Salary too high")
    assert db.query(AtsWrite).filter_by(entity="submission", entity_id=s.id).count() == 1 and secs < 60
    record("M6", "A feedback click updates the ATS status within one minute", f"{secs:.2f} s")


def test_m6_every_silent_submission_is_listed(consultant, db, record):
    r = consultant.get("/m6/submissions")
    listed = {x["id"] for x in r["submissions"] if x["state"] == "at_risk"}
    expect = {s.id for s in db.query(Submission).filter_by(status="awaiting") if now() - s.sent_at >= timedelta(hours=120)}
    assert listed == expect and len(listed) == 20
    record("M6", "Every submission past the threshold without a reply is on the at-risk list", f"{len(listed)} of {len(expect)}")


def test_m6_batch_nudge_one_click(consultant, db):
    r = consultant.post("/m6/nudges", {})
    assert len(r["approval_ids"]) >= 8 and db.query(Message).count() == 0
    res = consultant.approve(*r["approval_ids"])
    assert all(x["status"] == "approved" for x in res) and db.query(Message).count() == len(res)
    assert consultant.post("/m6/nudges", {})["approval_ids"] == []     # not nudged twice in a row


def test_m6_no_double_booking_in_50_cases(consultant, public, db, record):
    subs = db.query(Submission).filter(Submission.status.in_(["awaiting", "interested", "interview"])).limit(50).all()
    assert len(subs) == 50
    for s in subs:
        db.expire_all()
        at = m6.free_slots(db, db.get(Submission, s.id))[0]
        m6.do_book(db, db.get(Submission, s.id), at)
    ev = db.query(CalendarEvent).filter(CalendarEvent.interview_id.is_not(None)).all()
    assert len(ev) == 150
    everything = [(e.person, e.start_at) for e in db.query(CalendarEvent)]
    assert len(everything) == len(set(everything))
    record("M6", "A booking creates calendar events for everyone with no double-booking in 50 cases", "50 bookings, 150 calendar entries, 0 clashes")


def test_m6_interview_request_to_booking_and_no_show(consultant, public, db):
    s = db.query(Submission).filter_by(status="awaiting", consultant_id=2).first()
    public.post(f"/public/feedback/{s.token}", {"choice": "interview"})
    a = db.query(Approval).filter_by(kind="booking_link").one()
    consultant.approve(a.id)
    token = a.payload["link"].split("/")[-1]
    slot = public.get(f"/public/booking/{token}")["slots"][0]
    public.post(f"/public/booking/{token}", {"start_at": slot})
    public.post(f"/public/booking/{token}", {"start_at": slot}, code=409)
    i = consultant.get("/m6/interviews")[0]
    assert len(i["reminders"]) == 2
    consultant.post("/demo/advance", {"hours": 24 * 6})
    assert consultant.get("/m6/interviews")[0]["missing_outcome"]
    assert consultant.post(f"/m6/interviews/{i['id']}", {"outcome": "no_show"})["approval_id"]


# --- M7 ------------------------------------------------------------------------------------------------

def test_m7_schedule_within_5_seconds(consultant, db, record):
    s = db.query(Submission).filter_by(status="interview").first()
    t = time.perf_counter()
    r = consultant.post("/m7/offer-accepted", {"submission_id": s.id, "salary": 70000})
    secs = time.perf_counter() - t
    kinds = [x["kind"] for x in r["touchpoints"]]
    assert secs < 5 and {"Day after acceptance", "Resignation week", "Counter-offer window", "Week before start", "Day before start", "Day one"} <= set(kinds)
    record("M7", "Touchpoint schedule created within 5 seconds of an accepted offer", f"{secs:.2f} s, {len(kinds)} touchpoints")


def test_m7_risk_alerts_show_dated_signals(consultant, record):
    risky = [p for p in consultant.get("/m7/placements")["placements"] if p["risk"]]
    assert len(risky) == 5 and all(p["signals"] and all(s["date"] and s["detail"] for s in p["signals"]) for p in risky)
    record("M7", "Each risk alert lists at least one observable signal with its date", f"{len(risky)} of {len(risky)} alerts")


def test_m7_guarantee_dashboard(consultant, db, record):
    rows = consultant.get("/m7/placements")["placements"]
    expect = {p.id for p in db.query(Placement).filter(Placement.recent.is_(True), Placement.guarantee_end >= now().date())}
    assert {p["id"] for p in rows} == expect
    assert all(p["ending_soon"] == (0 <= p["days_left"] <= 14) for p in rows) and sum(p["ending_soon"] for p in rows) >= 3
    record("M7", "Guarantee dashboard lists every active placement with days left and a 14-day flag", f"{len(rows)} of {len(expect)} listed, {sum(p['ending_soon'] for p in rows)} flagged")


def test_m7_touchpoint_and_talking_points(consultant, db):
    p = consultant.get("/m7/placements")["placements"][0]
    tp = next(t for t in consultant.get(f"/m7/placements/{p['id']}")["touchpoints"] if t["status"] == "planned")
    a = consultant.post(f"/m7/touchpoints/{tp['id']}/draft")
    assert consultant.approve(a["approval_id"])[0]["status"] == "approved"
    assert db.get(Touchpoint, tp["id"]).status == "done"
    pts = consultant.post(f"/m7/placements/{p['id']}/talking-points")
    reasons = db.get(Candidate, p["candidate_id"]).move_reasons
    assert all(any(r in x for x in pts["points"]) for r in reasons)


# --- M4 ------------------------------------------------------------------------------------------------

def test_m4_brief_and_pay_gate(consultant, db, record):
    uk, de, us = consultant.get("/m4/samples")
    t = time.perf_counter()
    b = consultant.post("/m4/briefs", {"text": uk["text"], "client_id": uk["client"]["id"]})
    secs = time.perf_counter() - t
    f = b["brief"]
    assert f["title"] == "Senior Backend Engineer" and {x["text"] for x in f["must"]} == {"Python", "PostgreSQL", "AWS", "REST API design"} and {x["text"] for x in f["nice"]} == {"Kubernetes", "Kafka"}
    assert (f["salary_min"], f["salary_max"], f["city"], f["remote"], f["min_years"]) == (75000, 92000, "London", "Hybrid", 5) and secs < 20
    g = consultant.post("/m4/briefs", {"text": de["text"], "client_id": de["client"]["id"]})
    assert g["brief"]["salary_min"] is None and any("pay range" in q for q in g["brief"]["open_questions"]) and g["blocked"]
    consultant.post(f"/m4/briefs/{g['id']}/approve")
    consultant.post(f"/m4/briefs/{g['id']}/publish", {"ad_index": 0}, code=409)
    r = consultant.c.patch(f"/api/m4/briefs/{g['id']}", json={"salary_min": 58000, "salary_max": 72000}, headers=consultant.h)
    assert r.status_code == 200 and r.json()["blocked"] is None
    a = consultant.post(f"/m4/briefs/{g['id']}/publish", {"ad_index": 0})
    assert consultant.approve(a["approval_id"])[0]["status"] == "approved"
    n = consultant.post("/m4/briefs", {"text": us["text"], "client_id": us["client"]["id"]})
    assert any("remote" in q for q in n["brief"]["open_questions"])
    record("M4", "Brief produced in under 20 seconds", f"{secs:.2f} s")
    record("M4", "Export blocked when a required pay range is missing", "German brief blocked until a range was added")


def test_m4_language_check_on_20_ads(record):
    phrases = ["young", "digital native", "recent graduate", "rockstar", "ninja", "guru", "dominant", "aggressive", "chairman", "salesman", "manpower", "his team", "guys", "handyman", "native speaker", "able-bodied", "no accent",
               "culture fit", "must be physically fit", "clean-shaven", "youthful", "waitress", "under 35", "nurturing"]
    ads, seeded, found = [], 0, 0
    for i in range(20):
        pick = [phrases[(i * 3 + k) % len(phrases)] for k in range(3)]
        ads.append((f"We want a {pick[0]} person for this role. Our client mentioned {pick[1].upper() if i % 2 else pick[1]}, and {pick[2]} too. Managing younger customers is part of the job.", pick))
    for ad, pick in ads:
        hits = {f["phrase"].lower() for f in m4.language_check(ad)}
        seeded += len(pick)
        found += sum(p in hits for p in pick)
        assert "younger" not in hits
        assert not m4.language_check(m4.neutral_ad(ad))
    assert found / seeded >= 0.9
    record("M4", "At least 90 percent of seeded biased phrases flagged in 20 ads", f"{found} of {seeded}. These phrases are on the configured word list; wording outside the list is not caught")


# --- M5 ------------------------------------------------------------------------------------------------

def chat(public, job_id, answers, language="en"):
    c = public.post("/public/chat", {"job_id": job_id, "name": "Test Person", "language": language})
    first, slow = c["messages"][0]["text"], []
    for a in answers:
        c = public.post(f"/public/chat/{c['token']}", {"text": a})
        slow.append(c["reply_ms"])
    return c, first, slow


def test_m5_fast_reply_disclosure_and_evidence(public, consultant, record):
    times = []
    for lang, word in (("en", "automated assistant, not a person"), ("de", "nicht mit einem Menschen"), ("nl", "niet met een persoon")):
        c, first, slow = chat(public, 1, ["2 weeks", "yes that works", "I want to build payment systems with a small and careful team", "I used Python last year to rebuild our billing service end to end", "85,000", "Yes"], lang)
        assert word in first and c["status"] == "finished"
        times += slow
    row = consultant.get("/m5/chats")[0]
    assert len(row["scores"]) == 6 and all(s["quote"] and s["reason"] for s in row["scores"]) and row["status"] == "ready_for_review"
    assert max(times) < 10000
    record("M5", "First reply in under 10 seconds on 95 percent of messages", f"Slowest of {len(times)}: {max(times)} ms")
    record("M5", "AI disclosure in the first message in every configured language", "English, German, Dutch")
    record("M5", "Transcript and score evidence stored and visible", "6 of 6 answers scored with the candidate's own words")


def test_m5_nothing_rejects_automatically(public, consultant, db, record):
    chat(public, 1, ["no idea", "no", "money", "no", "900,000", "not sure"])
    c = db.query(Chat).one()
    assert c.status == "needs_review"
    src = inspect.getsource(m5)
    assert not re.search(r"status\s*=\s*[\"'](rejected|declined)", src)
    assert src.count("closed_by_consultant") == 1 and 'role("consultant")' in src.split("def decide")[1].split(")):")[0]
    public.post(f"/m5/chats/{c.id}/decide", {"decision": "close", "note": "x"}, code=401)
    consultant.post(f"/m5/chats/{c.id}/decide", {"decision": "close"}, code=422)
    statuses = {v for (v,) in db.query(Chat.status)} | {v for (v,) in db.query(Candidate.ats_status).distinct()}
    assert not any("reject" in s.lower() for s in statuses)
    record("M5", "No code path sets a rejected status automatically", "Worst possible answers go to the review list, and closing needs a signed-in consultant and a reason")


def test_m5_human_handoff(public, consultant):
    chat(public, 1, ["HUMAN"])
    assert "asked to speak to a person" in consultant.get("/tasks")[0]["title"]


# --- M8 ------------------------------------------------------------------------------------------------

def test_m8_duplicate_precision_and_recall(db, record):
    from app.modules.m8 import duplicates
    truth = {frozenset((t.a, t.b)) for t in db.query(SeedTruth).filter_by(kind="duplicate")}
    found = {frozenset((p["keep"].id, p["drop"].id)) for p in duplicates(db)}
    hit = len(found & truth)
    precision, recall = hit / len(found), hit / len(truth)
    assert len(truth) == 200 and precision >= 0.9 and recall >= 0.85
    record("M8", "90 percent of suggested merges correct, 85 percent of seeded duplicates found", f"{precision:.0%} correct, {recall:.0%} found")


def test_m8_merge_needs_approval_and_logging_needs_consent(consultant, db, record):
    p = consultant.get("/m8/duplicates")["pairs"][0]
    a = consultant.post("/m8/merges", {"pairs": [[p["keep"]["id"], p["drop"]["id"]]]})["approval_ids"][0]
    assert db.get(Candidate, p["drop"]["id"]).merged_into is None
    consultant.approve(a)
    db.expire_all()
    assert db.get(Candidate, p["drop"]["id"]).merged_into == p["keep"]["id"]
    email = db.query(Contact).first().email
    consultant.post("/m8/autolog", {"email": email}, code=409)
    consultant.post("/m8/autolog/consent", {"granted": True})
    t = time.perf_counter()
    assert consultant.post("/m8/autolog", {"email": email, "subject": "Catch up"})["logged"]
    secs = time.perf_counter() - t
    assert not consultant.post("/m8/autolog", {"email": "friend@mail.example"})["logged"]
    record("M8", "An email to a known contact is logged within two minutes", f"{secs:.2f} s, simulated email")
    record("M8", "No merge without a recorded approval", "Confirmed")


def test_m8_parse_cv(consultant, db):
    c = db.get(Candidate, 1)
    r = consultant.post("/m8/parse-cv", {"text": "\n".join(match.cv(c))})
    assert r["fields"]["Email"]["value"] == c.email and {s["value"] for s in r["skills"]} >= set(c.skills)


# --- M9 ------------------------------------------------------------------------------------------------

def test_m9_checklists_for_every_type(compliance, record):
    slow = 0
    n = 0
    for country, kinds in compliance.get("/m9/workers")["types"].items():
        for k in kinds:
            t = time.perf_counter()
            assert compliance.get(f"/m9/checklist?country={country}&type={k}")["items"]
            slow, n = max(slow, time.perf_counter() - t), n + 1
    assert slow < 5
    record("M9", "Checklist generated in under 5 seconds for every worker type and country", f"{n} combinations, slowest {slow:.2f} s")


def test_m9_alerts_fire_at_30_14_7(compliance, db, record):
    w = db.query(ComplianceItem).filter(ComplianceItem.status == "signed_off", ComplianceItem.expires_on > now().date() + timedelta(days=100)).first()
    w.expires_on = now().date() + timedelta(days=40)
    db.commit()
    seen, day = [], 0
    for target in (39, 30, 14, 7, -1):
        step = (40 - target) - day
        compliance.post("/demo/advance", {"hours": 24 * step})
        day += step
        seen.append(next((a["alert"] for a in compliance.get("/m9/workers")["alerts"] if a["item_id"] == w.id), None))
    assert seen == [None, 30, 14, 7, 0]
    record("M9", "Expiry alerts fire at the configured intervals in a time-shifted test", "30, 14, 7 days and expired")


def test_m9_ready_gate(compliance, consultant, db, record):
    w = next(x for x in compliance.get("/m9/workers")["workers"] if x["blockers"] and not x["ready"])
    compliance.post(f"/m9/workers/{w['id']}/ready", code=409)
    for i in w["items"]:
        if i["status"] != "signed_off":
            exp = str(now().date() + timedelta(days=300)) if i["can_expire"] else None
            consultant.post(f"/m9/items/{i['id']}/evidence", {"evidence_ref": "DOC-TEST", "expires_on": exp})
            consultant.post(f"/m9/items/{i['id']}/sign-off", code=403)
            compliance.post(f"/m9/items/{i['id']}/sign-off")
    assert compliance.post(f"/m9/workers/{w['id']}/ready")["ready"] and db.get(Worker, w["id"]).ready
    record("M9", "Ready-to-start gate blocks an incomplete placement", "Blocked, then released after every sign-off")


# --- Platform core --------------------------------------------------------------------------------------

def test_audit_log_is_append_only(consultant, db, record):
    _, k = email_contact(consultant)
    consultant.approve(consultant.post("/m1/draft", {"contact_id": k["id"]})["approval_id"])
    e = db.query(AuditEvent).filter_by(action="approved").one()
    assert e.actor == "Daniel Okafor" and e.prompt_version.startswith("bd_outreach@") and e.model
    for sql in ("UPDATE audit_events SET actor='x'", "DELETE FROM audit_events"):
        with pytest.raises((IntegrityError, OperationalError, ProgrammingError)):   # SQLite and PostgreSQL report it differently
            db.execute(text(sql))
        db.rollback()
    record("Core", "Audit log cannot be edited from the application", "Update and delete both refused by the database")


def test_scoring_never_sees_protected_fields(db, record):
    c = db.query(Candidate).filter(Candidate.date_of_birth.is_not(None)).first()
    v = match.scoring_view(c)
    flat = str(v)
    assert not any(x in flat for x in (c.name, c.email, c.phone, c.address, "Date of birth"))
    job = db.get(Job, 1)
    before = match.score(c, job)
    c.name, c.date_of_birth, c.address = "Someone Else", None, "Elsewhere"
    assert match.score(c, job)["score"] == before["score"]
    db.rollback()
    record("Core", "Name, date of birth, address and contact details never reach scoring", "Score unchanged when they change")


def test_roles_are_enforced(http, owner, compliance, consultant):
    owner.post("/m1/draft", {"contact_id": 1}, code=403)
    compliance.post("/m3/pack", {"candidate_id": 1, "job_id": 1}, code=403)
    _, k = email_contact(consultant)
    aid = consultant.post("/m1/draft", {"contact_id": k["id"]})["approval_id"]
    assert owner.approve(aid)[0]["status"] == "error"
    assert http.get("/api/dashboard").status_code == 401
    assert http.get("/api/approvals", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_failed_ai_call_falls_back_visibly(consultant, db, monkeypatch, record):
    monkeypatch.setattr(llm, "mode", lambda: "live")
    monkeypatch.setattr(llm, "_call", lambda *a: (_ for _ in ()).throw(RuntimeError("no connection")))
    _, k = email_contact(consultant)
    aid = consultant.post("/m1/draft", {"contact_id": k["id"]})["approval_id"]
    a = next(x for x in consultant.get("/approvals")["items"] if x["id"] == aid)
    assert a["body"] and "AI call failed" in a["ai_note"] and db.query(LlmUsage).filter_by(mode="fallback").count() == 1
    record("Core", "If the AI call fails, a clear message is shown and nothing disappears", "Template draft kept in the queue with a warning")


def test_live_answers_with_invented_claims_are_filtered(consultant, db, monkeypatch):
    from app.modules.m3 import Claim, Pack
    fake = Pack(claims=[Claim(requirement="Python", claim="Invented thing.", ref="CV:999")], gaps=[], email_subject="s", email_body="b")
    monkeypatch.setattr(llm, "mode", lambda: "live")
    monkeypatch.setattr(llm, "_call", lambda *a: (fake, 1000, 200))
    c = consultant.get("/m3/shortlist?job_id=1")[0]
    r = consultant.post("/m3/pack", {"candidate_id": c["id"], "job_id": 1})
    p = consultant.get(f"/m3/pack/{r['approval_id']}")
    assert p["doc"]["claims"] == [] and p["dropped"] == ["Python"]
    u = db.query(LlmUsage).filter_by(mode="live").one()
    assert u.cost_usd == pytest.approx((1000 * 4 + 200 * 20) / 1e6)


def test_reset_restores_clean_state(consultant, db, record):
    _, k = email_contact(consultant)
    consultant.approve(consultant.post("/m1/draft", {"contact_id": k["id"]})["approval_id"])
    consultant.post("/m2/audit")
    db.close()
    r = consultant.post("/demo/reset")
    assert consultant.get("/approvals?status=done")["items"] == [] and not consultant.get("/m2/summary")["audited"]
    record("Core", "Demo resets from one button", f"{r['seconds']} s")


def test_twenty_minute_script_three_times(http, record):
    """The full walkthrough in section 8, start to finish, three times in a row with a reset between."""
    from conftest import Api
    for _ in range(3):
        own, con, comp, pub = Api(http, "eleanor@tarnwick.example"), Api(http, "daniel@tarnwick.example"), Api(http, "ingrid@tarnwick.example"), Api(http)
        assert own.get("/dashboard")["at_risk"]
        _, k = email_contact(con)
        con.post("/m1/preview", {"contact_id": k["id"], "preview_country": "DE"})
        assert con.approve(con.post("/m1/draft", {"contact_id": k["id"]})["approval_id"])[0]["status"] == "approved"
        con.post("/m2/audit")
        ids = [m["id"] for m in con.get("/m2/matches?job_id=1")["matches"] if not m["blocked"]][:3]
        assert con.post("/m2/campaign", {"job_id": 1, "candidate_ids": ids})["drafted"] == len(ids) > 0
        items = con.get("/approvals")["items"]
        con.approve(*[i["id"] for i in items])
        pub.post(f"/public/confirm/{items[0]['link'].split('/')[-1]}", {"availability": "Immediate", "city": "London", "title": "Senior Backend Engineer", "consent": True})
        comp.approve(con.post("/m2/deletions", {"size": 50})["approval_id"])
        c = con.get("/m3/shortlist?job_id=1")[0]
        pk = con.post("/m3/pack", {"candidate_id": c["id"], "job_id": 1})
        link = con.get(f"/m3/pack/{pk['approval_id']}")["body"].split("/f/")[1].split()[0]
        assert con.approve(pk["approval_id"])[0]["status"] == "approved"
        pub.post(f"/public/feedback/{link}", {"choice": "interview"})
        con.approve(*con.post("/m6/nudges", {})["approval_ids"])
        p = con.get("/m7/placements")["placements"][0]
        con.post(f"/m7/placements/{p['id']}/talking-points")
        s = con.get("/m4/samples")[0]
        con.post("/m4/briefs", {"text": s["text"], "client_id": s["client"]["id"]})
        pub.post("/public/chat", {"job_id": 1, "name": "Sam"})
        con.get("/m8/duplicates"), con.get("/m8/quality"), comp.get("/m9/workers")
        assert own.get("/dashboard")["time_saved"]["minutes_saved"] > 0 and own.get("/audit")["total"] > 20
        own.post("/demo/reset")
    record("Demo", "The 20-minute script runs without errors three times in a row", "3 of 3 at API level")


# --- Pieces added after the spec review ------------------------------------------------------------------

def cv_docx():
    d = Document()
    for x in ["Morgan Ellery", "Senior Backend Engineer", "morgan.ellery@mail.example", "+44 00 9100231", "Address: 4 Sample Lane, London", "Backend engineer in London with 8 years of experience.", "Experience", "Senior Backend Engineer, Larkmere Software, Mar 2021 to present"]:
        d.add_paragraph(x)
    for x in ["Built Python services that settle 40,000 payments a day", "Tuned PostgreSQL queries and cut report time by 45%", "Moved 6 services to AWS"]:
        d.add_paragraph(x, style="List Bullet")
    d.add_paragraph("Backend Engineer, Hollowbrook Systems, Jun 2017 to Feb 2021")
    d.add_paragraph("Led REST API design for 3 partner platforms", style="List Bullet")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


NEW = {"name": "Morgan Ellery", "email": "morgan.ellery@mail.example", "phone": "+44 00 9100231", "title": "Senior Backend Engineer", "city": "London", "years": 8, "notes": "Available with 1 month notice.\nHappy with hybrid working in London."}


def send_file(api, url, data, code=200, **params):
    r = api.c.post("/api" + url, content=data, params=params, headers={**api.h, "x-file-name": "cv.docx"})
    assert r.status_code == code, r.text
    return r.json()


def test_new_cv_does_not_undo_the_audit(consultant):
    consultant.post("/m2/audit")
    send_file(consultant, "/m8/candidates", cv_docx(), **NEW)
    s = consultant.get("/m2/summary")
    assert s["audited"] and s["counts"]["Active"] > 0 and consultant.get("/m2/matches?job_id=1")


def test_cv_file_becomes_a_record_and_a_pack(consultant, db, record):
    raw = cv_docx()
    p = send_file(consultant, "/m8/cv-file", raw)
    assert p["fields"]["Email"]["value"] == NEW["email"] and p["fields"]["Location"]["value"] == "London" and len(p["history"]) == 2
    assert p["history"][0]["company"] == "Larkmere Software" and len(p["history"][0]["points"]) == 3
    c = send_file(consultant, "/m8/candidates", raw, **NEW)
    assert c["job_id"] and consultant.get(f"/m8/candidates/{c['id']}/file").content == raw
    send_file(consultant, "/m8/candidates", raw, code=409, **NEW)                       # same email twice
    assert any(x["id"] == c["id"] and x["new"] for x in consultant.get(f"/m3/shortlist?job_id={c['job_id']}"))
    aid = consultant.post("/m3/pack", {"candidate_id": c["id"], "job_id": c["job_id"]})["approval_id"]
    doc = consultant.get(f"/m3/pack/{aid}")["doc"]
    assert {"Python", "PostgreSQL", "AWS", "REST API design"} <= {x["requirement"] for x in doc["claims"]}
    for kind in ("docx", "pdf"):
        data = consultant.get(f"/m3/pack/{aid}/{kind}").content
        out = "\n".join(x.text for x in Document(io.BytesIO(data)).paragraphs) if kind == "docx" else "\n".join(x.extract_text() for x in PdfReader(io.BytesIO(data)).pages)
        assert "Larkmere" in out and NEW["email"] not in out and "9100231" not in out and "Sample Lane" not in out
    record("M3", "A CV file becomes a branded pack", "Word CV read, 4 of 4 essential skills traced, contact details removed")


def test_cv_upload_refuses_bad_files(consultant, owner):
    send_file(consultant, "/m8/cv-file", b"", code=422)
    send_file(consultant, "/m8/cv-file", b"%PDF-1.4 broken", code=422)
    send_file(consultant, "/m8/cv-file", b"PK\x03\x04 broken", code=422)
    send_file(consultant, "/m8/cv-file", b"\x00\x01\x02" * 50, code=422)
    send_file(consultant, "/m8/cv-file", b"a" * (4 * 1024 * 1024 + 1), code=413)
    send_file(owner, "/m8/candidates", cv_docx(), code=403, **NEW)
    send_file(consultant, "/m8/candidates", cv_docx(), code=422, **{**NEW, "title": "Wizard"})


def test_uploaded_file_is_erased_with_the_person(consultant, compliance, db):
    c = send_file(consultant, "/m8/candidates", cv_docx(), **NEW)
    row = db.get(Candidate, c["id"])
    row.audit_status, row.audit_reason, row.last_activity = "Expired", "test", now() - timedelta(days=9000)
    db.commit()
    compliance.approve(consultant.post("/m2/deletions", {"size": 1})["approval_id"])
    db.expire_all()
    assert db.get(Candidate, c["id"]).anonymised_at and db.query(CandidateFile).count() == 0
    consultant.get(f"/m8/candidates/{c['id']}/file", code=404)


def test_missing_phone_is_looked_up_with_its_source(consultant, public, db):
    c, k = email_contact(consultant)
    assert k["phone"] == ""
    assert "mock" in consultant.post(f"/m1/contacts/{k['id']}/lookup")["source"]
    assert next(x for x in consultant.get(f"/m1/clients/{c['id']}")["contacts"] if x["id"] == k["id"])["phone"]
    assert db.query(AtsWrite).filter_by(entity="contact", entity_id=k["id"]).count() == 1
    consultant.post(f"/m1/contacts/{k['id']}/lookup", code=409)


def test_german_candidate_without_consent_gets_a_call_not_a_message(consultant, public, db, record):
    consultant.post("/m2/audit")
    x = job = None
    for j in consultant.get("/m2/jobs?region=DE"):
        x = next((m for m in consultant.get(f"/m2/matches?job_id={j['id']}")["matches"] if m["can_call"]), None)
        if x:
            job = j["id"]
            break
    assert x and x["blocked"] and consultant.post("/m2/campaign", {"job_id": job, "candidate_ids": [x["id"]]})["drafted"] == 0
    consultant.post("/m2/consent-calls", {"job_id": job, "candidate_id": x["id"]})
    consultant.post("/m2/consent-calls", {"job_id": job, "candidate_id": x["id"]}, code=409)
    t = consultant.get("/tasks")[0]
    public.post("/public/confirm/" + t["detail"].split("/c/")[1], {"availability": "1 month", "city": "Berlin", "title": "Engineer", "consent": True})
    db.expire_all()
    assert db.get(Candidate, x["id"]).consent and db.get(Candidate, x["id"]).audit_status == "Active"
    record("M2", "No written message without consent in Germany or the Netherlands", "Blocked, and a phone call task is offered instead")


def test_brief_questions_are_the_ones_the_chat_asks(consultant, public):
    s = consultant.get("/m4/samples")[0]
    b = consultant.post("/m4/briefs", {"text": s["text"], "client_id": s["client"]["id"]})
    skill = b["brief"]["must"][1]["text"]
    b = consultant.c.patch(f"/api/m4/briefs/{b['id']}", json={"screen_skill": skill}, headers=consultant.h).json()
    assert any(skill in q for q in b["screening"])
    job = consultant.post(f"/m4/briefs/{b['id']}/approve")["job_id"]
    c = public.post("/public/chat", {"job_id": job, "name": "Sam Rivers"})
    for a in ["2 weeks", "yes", "I like it", "I did things", "70000", "yes"]:
        c = public.post(f"/public/chat/{c['token']}", {"text": a})
    asked = [m["text"] for m in c["messages"] if m["from"] == "assistant"][1:7]
    assert asked == b["screening"]


def test_possible_no_show_is_found_once(consultant, db):
    s = db.query(Submission).filter_by(status="awaiting", consultant_id=2).first()
    at = now() - timedelta(hours=1)
    db.add(Interview(submission_id=s.id, start_at=at, status="booked", reminders=[]))
    db.commit()
    consultant.get("/tasks")
    assert len([t for t in consultant.get("/tasks") if t["title"].startswith("Possible no-show")]) == 1
    i = consultant.get("/m6/interviews")[0]
    assert i["missing_outcome"] and consultant.post(f"/m6/interviews/{i['id']}", {"outcome": "no_show"})["approval_id"]
    assert not [t for t in consultant.get("/tasks") if t["title"].startswith("Possible no-show")]


def test_owner_approves_a_rule_change(owner, compliance, consultant, db, record):
    before = consultant.post("/m2/audit")["counts"]["Expired"]
    body = {"country": "GB", "key": "retention_months", "months": 36}
    consultant.post("/rules/changes", body, code=403)
    aid = compliance.post("/rules/changes", body)["approval_id"]
    compliance.post("/rules/changes", body, code=409)
    assert consultant.get("/regions")["GB"]["retention_months"]["value"] == 24
    assert compliance.approve(aid)[0]["status"] == "error" and owner.approve(aid)[0]["status"] == "approved"
    assert consultant.get("/regions")["GB"]["retention_months"]["value"] == 36
    assert consultant.post("/m2/audit")["counts"]["Expired"] < before
    n = owner.get("/me")["unconfirmed_rules"]
    owner.approve(compliance.post("/rules/changes", {"country": "GB", "key": "retention_months", "confirmed_by": "Example counsel"})["approval_id"])
    assert owner.get("/me")["unconfirmed_rules"] == n - 1 and owner.get("/regions")["GB"]["retention_months"]["value"] == 36
    owner.approve(compliance.post("/rules/changes", {"country": "GB", "key": "retention_months", "months": 30})["approval_id"])
    assert owner.get("/me")["unconfirmed_rules"] == n                # a new value needs a new confirmation
    owner.post("/demo/reset")
    assert owner.get("/regions")["GB"]["retention_months"]["value"] == 24
    record("Core", "The owner approves settings", "Rule unchanged until the owner approved it, then used by the next audit")


def test_fairness_check_by_age(compliance, db, record):
    r = compliance.post("/rules/fairness")
    assert len(r["rows"]) >= 3 and max(x["ratio"] for x in r["rows"]) == 1 and all(x["flag"] == (x["shortlisted"] / x["compared"] / max(y["shortlisted"] / y["compared"] for y in r["rows"]) < r["limit"]) for x in r["rows"])
    flagged = [x["group"] for x in r["rows"] if x["flag"]]
    record("Core", "Check for uneven outcomes runs and is logged (age bands only, no gender or ethnicity is held)", f"{r['jobs']} jobs in {r['seconds']} s. " + (f"Flagged for review: {', '.join(flagged)}" if flagged else "No group below 0.80"))
    assert db.query(AuditEvent).filter_by(action="fairness_checked").count() == 1


def test_cost_per_placement(consultant, owner, db):
    assert owner.get("/usage")["per_placement"]["measured"] == 0
    _, k = email_contact(consultant)
    consultant.post("/m1/draft", {"contact_id": k["id"]})
    make_pack(consultant, db)
    p = owner.get("/dashboard")["per_placement"]
    assert p["measured"] == 2 and p["steps"] == 7 and p["usd"] > 0
