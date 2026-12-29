"""Acceptance tests for the temp desk: M10 timesheets, invoicing and credit control, and M11 redeployment."""
import inspect
import re
from datetime import timedelta
from decimal import Decimal

from app.core.money import money
from app.db import now
from app.models import Approval, AtsWrite, ComplianceItem, Invoice, Message, Offer, Task, TempOrder, Timesheet, Worker
from app.modules import m10, m11


def week(api):
    return api.get("/m10/overview")


# --- M10 -----------------------------------------------------------------------------------------

def test_m10_flags_seeded_errors_with_reasons(consultant, db, record):
    r = consultant.get("/m10/check")
    seeded = {s.id: s.seeded_error for s in db.query(Timesheet) if s.seeded_error}
    hit = {f["id"]: f["flags"] for f in r["flagged"]}
    caught = [i for i in seeded if i in hit]
    false = [i for i in hit if i not in seeded]
    assert r["checked"] == 200 and len(seeded) == 10
    assert len(caught) >= 9 and all(hit[i] and all(len(x) > 15 for x in hit[i]) for i in caught)
    opted = db.query(Worker).filter_by(opted_out=True).one()
    assert not any(f["worker"] == opted.name for f in r["flagged"])   # 55 hours with a signed opt-out is fine
    record("M10", "200 synthetic timesheets, 10 seeded errors: at least 9 flagged with a reason", f"{len(caught)} of 10 flagged, {len(false)} false alarms")


def test_m10_missing_and_unapproved_listed_and_chased(consultant, db, public):
    ov = week(consultant)
    assert ov["counts"]["missing"] == len(ov["missing"]) >= 5 and ov["counts"]["awaiting"] > 0
    ids = consultant.post("/m10/chase/missing")["approval_ids"]
    assert len(ids) == len(ov["missing"]) and db.query(Message).filter_by(direction="out").count() == 0
    assert consultant.post("/m10/chase/missing")["approval_ids"] == []      # no second chase while one is waiting
    first = ov["missing"][0]
    w = db.get(Worker, first["worker_id"])
    page = public.get(f"/public/worker/{w.token}")
    assert str(ov["week"]) in [str(d) for d in page["due"]]
    public.post(f"/public/worker/{w.token}/timesheet", {"week_ending": str(ov["week"]), "days": [8, 8, 8, 8, 8, 0, 0]})
    db.expire_all()
    a = db.query(Approval).filter_by(kind="timesheet_chase", object_id=w.id).one()
    assert a.status == "withdrawn"                                           # the timesheet arrived first
    clients = consultant.post("/m10/chase/approvals")["approval_ids"]
    assert clients and all("/ts/" in db.get(Approval, i).body for i in clients)


def test_m10_client_approves_or_queries_in_one_click(consultant, db, public):
    s = db.query(Timesheet).filter_by(status="submitted", seeded_error=None).first()
    assert public.get(f"/public/timesheet/{s.token}")["status"] == "submitted"
    public.post(f"/public/timesheet/{s.token}", {"decision": "query"}, code=422)
    public.post(f"/public/timesheet/{s.token}", {"decision": "query", "note": "Friday was a half day"})
    db.expire_all()
    w = db.get(Worker, s.worker_id)
    assert db.get(Timesheet, s.id).status == "queried" and db.query(Task).filter_by(owner_id=w.owner_id, module="M10").count()
    other = db.query(Timesheet).filter(Timesheet.status == "submitted", Timesheet.seeded_error.is_(None), Timesheet.id != s.id).first()
    public.post(f"/public/timesheet/{other.token}", {"decision": "approve"})
    db.expire_all()
    assert db.get(Timesheet, other.id).status == "approved"
    public.get("/public/timesheet/not-a-token", code=404)


def test_m10_invoice_totals_match_assignment_rates_exactly(finance, db, record):
    r = finance.post("/m10/invoices/draft")
    assert r["approval_ids"] and r["held_back"] > 0
    n = 0
    for aid in r["approval_ids"]:
        a = db.get(Approval, aid)
        inv = db.get(Invoice, a.object_id)
        sheets = db.query(Timesheet).filter_by(invoice_id=inv.id).all()
        assert sheets and all(s.status == "approved" for s in sheets)
        for s in sheets:
            w = db.get(Worker, s.worker_id)
            assert s.charge_rate == w.charge_rate and s.rate == w.rate      # exactly the assignment rates
        assert Decimal(str(inv.net)) == sum(money(s.hours, db.get(Worker, s.worker_id).charge_rate) for s in sheets)
        assert f"{inv.net:,.2f}" in a.body and "Tax is added by our accounting system" in a.body
        n += 1
    flagged = {f["id"] for f in finance.get("/m10/check")["flagged"]}
    assert not db.query(Timesheet).filter(Timesheet.id.in_(flagged), Timesheet.invoice_id.isnot(None)).count()   # nothing flagged is invoiced
    assert finance.post("/m10/invoices/draft")["approval_ids"] == []                                         # no double invoicing
    record("M10", "Invoice totals match the assignment rates exactly", f"{n} of {n} invoice drafts, to the cent; flagged sheets held back")


def test_m10_finance_approves_every_invoice_and_escalation(finance, consultant, db, record):
    aid = finance.post("/m10/invoices/draft")["approval_ids"][0]
    a = db.get(Approval, aid)
    assert a.needs_role == "finance" and consultant.approve(aid)[0]["status"] == "error"
    consultant.post("/m10/invoices/draft", code=403)
    assert finance.approve(aid)[0]["status"] == "approved"
    db.expire_all()
    inv = db.get(Invoice, a.object_id)
    assert inv.status == "sent" and inv.due_on == inv.issued_on + timedelta(days=inv.terms_days)
    assert db.query(Message).filter_by(approval_id=aid).count() == 1
    old = next(i for i in finance.get("/m10/credit")["invoices"] if i["can_escalate"])
    eid = finance.post(f"/m10/credit/{old['id']}/escalate")["approval_id"]
    assert db.get(Approval, eid).needs_role == "finance" and consultant.approve(eid)[0]["status"] == "error"
    assert finance.approve(eid)[0]["status"] == "approved"
    db.expire_all()
    assert db.query(Task).filter(Task.module == "M10", Task.title.like("Call %")).count() == 1
    kinds = {a.kind: a.needs_role for a in db.query(Approval).filter(Approval.kind.in_(["invoice_send", "credit_escalation", "credit_reminder"]))}
    assert set(kinds.values()) == {"finance"}
    record("M10", "Finance approves every invoice send and every escalation", "Consultant decisions refused; finance approval required and recorded")


def test_m10_a_rejected_invoice_frees_its_timesheets(finance, db):
    aid = finance.post("/m10/invoices/draft")["approval_ids"][0]
    inv_id = db.get(Approval, aid).object_id
    finance.post("/approvals/decide", {"ids": [aid], "decision": "reject"})
    db.expire_all()
    assert db.get(Invoice, inv_id).status == "void" and not db.query(Timesheet).filter_by(invoice_id=inv_id).count()


def test_m10_corrections_and_duplicates(consultant, db):
    flagged = consultant.get("/m10/check")["flagged"]
    dup = next(f for f in flagged if any(x.startswith("Same worker") for x in f["flags"]))
    rate = next(f for f in flagged if any(x.startswith("Pay rate") for x in f["flags"]))
    over = next(f for f in flagged if any("weekly limit" in x for x in f["flags"]))
    consultant.post(f"/m10/sheets/{dup['id']}/resolve", {"action": "void", "note": "Sent twice"})
    consultant.post(f"/m10/sheets/{rate['id']}/resolve", {"action": "correct", "fix_rate": True})
    consultant.post(f"/m10/sheets/{over['id']}/resolve", {"action": "accept"}, code=422)       # a reason is required
    consultant.post(f"/m10/sheets/{over['id']}/resolve", {"action": "accept", "note": "Client confirmed the overtime in writing"})
    left = {f["id"] for f in consultant.get("/m10/check")["flagged"]}
    assert not left & {dup["id"], rate["id"], over["id"]}
    db.expire_all()
    s = db.get(Timesheet, rate["id"])
    assert s.rate == db.get(Worker, s.worker_id).rate


def test_m10_pasted_timesheet_is_extracted_for_checking(consultant, db):
    w = db.query(Worker).filter_by(status="working", unit="hour").order_by(Worker.id.desc()).first()
    wk = m10.open_week()
    text = f"Hi, here are my hours for w/e {wk:%d/%m/%Y}.\nMon 8\nTue 8\nWed 7.5\nThu 8\nFri 6 hrs\nThanks, {w.name}"
    r = consultant.post("/m10/extract", {"text": text})
    assert r["worker_id"] == w.id and r["week_ending"] == str(wk) and r["days"] == [8, 8, 7.5, 8, 6, 0, 0] and not r["warnings"]
    assert not db.query(Timesheet).filter_by(source="email", worker_id=w.id, week_ending=wk).count()     # nothing saved until a person saves it
    consultant.post("/m10/sheets", {"worker_id": w.id, "week_ending": str(wk), "days": r["days"]})
    consultant.post("/m10/sheets", {"worker_id": w.id, "week_ending": str(wk + timedelta(days=1)), "days": r["days"]}, code=422)


def test_m10_credit_control_ageing_and_reminders(finance, db, record):
    c = finance.get("/m10/credit")
    gb = c["totals"]["£"]
    assert all(gb[b] > 0 for b in c["buckets"]) and len(c["disputed"]) == 2
    ids = finance.post("/m10/credit/remind", {})["approval_ids"]
    assert ids and db.query(Message).filter_by(direction="out").count() == 0
    for aid in ids:
        a = db.get(Approval, aid)
        inv = db.get(Invoice, a.object_id)
        assert inv.status == "sent" and inv.number in a.body and f"{inv.net:,.2f}" in a.body
    assert not any(db.get(Invoice, db.get(Approval, i).object_id).status == "disputed" for i in ids)    # disputes are not chased
    paid = c["invoices"][0]
    finance.post(f"/m10/invoices/{paid['id']}/record-payment", {})
    db.expire_all()
    assert db.get(Invoice, paid["id"]).status == "paid"
    record("M10", "Credit control: ageing buckets, reminder drafts, escalation list", f"{c['overdue']} overdue invoices, {len(ids)} reminder drafts, 2 disputes held")


def test_m10_no_code_path_moves_money(record):
    src = inspect.getsource(m10)
    assert not re.search(r"\b(httpx|requests|urllib|smtplib|stripe|gocardless|bacs|sepa|ach)\b", src, re.I)
    posts = sorted(r.path for r in m10.router.routes if "POST" in r.methods)
    allowed = {"/m10/sheets/{sid}/resolve", "/m10/sheets/{sid}/client-approved", "/m10/extract", "/m10/sheets", "/m10/chase/missing", "/m10/chase/approvals",
               "/m10/invoices/draft", "/m10/credit/remind", "/m10/credit/{iid}/escalate", "/m10/invoices/{iid}/record-payment", "/m10/invoices/{iid}/dispute"}
    assert set(posts) == allowed                                        # a new action has to be added here on purpose
    assert "tax" not in " ".join(re.findall(r"def (\w+)", src)).lower()
    record("M10", "No code path initiates a payment, payroll submission or tax calculation", "Route allow-list and source scan; payroll is a file export")


def test_m10_exports(finance):
    pay = finance.get("/m10/export/payroll.csv")
    assert pay.text.splitlines()[0].lstrip("\ufeff").startswith("Worker,Worker type,Paid through") and len(pay.text.splitlines()) > 10
    finance.post("/m10/invoices/draft")
    inv = finance.get("/m10/export/invoices.csv")
    assert "TT-" in inv.text


# --- M11 -----------------------------------------------------------------------------------------

def test_m11_alerts_at_14_7_and_3_days(consultant, db, record):
    consultant.get("/m11/overview")
    titles = [t.title for t in db.query(Task).filter_by(module="M11")]
    ending = m11.ending_workers(db)
    assert ending and len(titles) == len(ending)
    assert {re.search(r"within (\d+)", t).group(1) for t in titles} == {"3", "7", "14"}
    consultant.get("/m11/overview")
    assert db.query(Task).filter_by(module="M11").count() == len(titles)      # no duplicates
    consultant.post("/demo/advance", {"hours": 24 * 5})
    consultant.get("/tasks")
    db.expire_all()
    assert db.query(Task).filter_by(module="M11").count() > len(titles)       # crossing a step raises a new alert
    record("M11", "Alerts at 14, 7 and 3 days before an assignment ends", f"{len(titles)} alerts on day one, more as dates move")


def test_m11_ranked_matches_or_a_reason(consultant, record):
    ov = consultant.get("/m11/overview")
    n = 0
    for w in ov["ending"] + ov["bench"]:
        assert len(w["matches"]) >= 3 or w["reason"]
        assert [m["score"] for m in w["matches"]] == sorted((m["score"] for m in w["matches"]), reverse=True)
        assert all(m["reasons"] for m in w["matches"])
        n += 1
    assert sum(len(w["matches"]) >= 3 for w in ov["ending"]) >= 3
    record("M11", "A ranked list of at least 3 matches, or the reason none exist", f"{n} of {n} workers")


def test_m11_expired_compliance_never_matched(consultant, db, record):
    ov = consultant.get("/m11/overview")
    blocked = [w for w in ov["ending"] + ov["bench"] if w["blockers"]]
    assert blocked and all(not w["matches"] and "checks" in w["reason"] for w in blocked)
    w = blocked[0]
    order = db.query(TempOrder).filter_by(country=w["country"], status="open").first()
    consultant.post("/m11/offers", {"worker_id": w["id"], "order_id": order.id}, code=409)
    # a check that expires after the draft also stops the send
    good = next(x for x in ov["ending"] if x["matches"])
    aid = consultant.post("/m11/offers", {"worker_id": good["id"], "order_id": good["matches"][0]["id"]})["approval_id"]
    item = db.query(ComplianceItem).filter(ComplianceItem.worker_id == good["id"], ComplianceItem.expires_on.isnot(None)).first()
    item.expires_on = now().date() - timedelta(days=1)
    db.commit()
    assert consultant.approve(aid)[0]["status"] == "blocked"
    record("M11", "Workers with expired compliance never appear in a match list", f"{len(blocked)} blocked workers excluded; send re-checked")


def test_m11_offer_accept_then_a_person_confirms(consultant, db, public, record):
    ov = consultant.get("/m11/overview")
    w = next(x for x in ov["ending"] if len(x["matches"]) >= 3)
    m = w["matches"][0]
    r = consultant.post("/m11/offers", {"worker_id": w["id"], "order_id": m["id"]})
    assert db.query(Message).filter_by(direction="out").count() == 0
    off = db.get(Offer, r["offer_id"])
    public.get(f"/public/offer/{off.token}", code=404)                    # not live until approved and sent
    assert consultant.approve(r["approval_id"])[0]["status"] == "approved"
    db.expire_all()
    assert f"/o/{off.token}" in db.query(Message).filter_by(approval_id=r["approval_id"]).one().body
    assert public.get(f"/public/offer/{off.token}")["role"] == m["role"]
    assert public.get(f"/public/worker/{db.get(Worker, w['id']).token}")["offers"]
    public.post(f"/public/offer/{off.token}", {"answer": "accept"})
    db.expire_all()
    wk = db.get(Worker, w["id"])
    assert db.get(Offer, off.id).status == "accepted" and wk.client_id == w["client_id"]     # accepting moves nothing
    consultant.post(f"/m11/offers/{off.id}/confirm")
    db.expire_all()
    wk, order = db.get(Worker, w["id"]), db.get(TempOrder, m["id"])
    assert wk.client_id == order.client_id and wk.role == order.role and wk.rate == order.pay_rate and order.filled == m["filled"] + 1
    assert db.query(AtsWrite).filter_by(entity="worker", entity_id=wk.id, operation="update").count() == 1
    consultant.post(f"/m11/offers/{off.id}/confirm", code=409)
    record("M11", "Offers and extensions go through approval; the worker accepts in one click; a consultant confirms", "Accepting changes nothing until confirmed; ATS write logged")


def test_m11_extension_request_to_client(consultant, db, public):
    w = m11.ending_workers(db)[-1]
    end = w.assignment_end
    r = consultant.post("/m11/extensions", {"worker_id": w.id, "weeks": 4})
    a = db.get(Approval, r["approval_id"])
    assert a.kind == "extension_request" and a.status == "pending"
    consultant.post("/m11/extensions", {"worker_id": w.id, "weeks": 4}, code=409)
    consultant.approve(r["approval_id"])
    db.expire_all()
    off = db.get(Offer, r["offer_id"])
    page = public.get(f"/public/offer/{off.token}")
    assert page["kind"] == "extension" and page["new_end"] == str(end + timedelta(weeks=4))
    public.post(f"/public/offer/{off.token}", {"answer": "accept"})
    consultant.post(f"/m11/offers/{off.id}/confirm")
    db.expire_all()
    assert db.get(Worker, w.id).assignment_end == end + timedelta(weeks=4)


def test_m11_never_assigns_automatically():
    src = inspect.getsource(m11)
    writers = [f for f in re.findall(r"^def (\w+)\(", src, re.M) if "ats.write" in inspect.getsource(getattr(m11, f))]
    assert writers == ["confirm"]
