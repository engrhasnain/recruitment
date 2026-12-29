"""Schema. Personal-data fields carry info={"pii": True} so export and erasure can find them."""
from datetime import date, datetime

from sqlalchemy import DDL, JSON, CheckConstraint, ForeignKey, Index, String, event
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, now

PII = {"pii": True}


def pk():
    return mapped_column(primary_key=True, autoincrement=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = pk()
    name: Mapped[str]
    email: Mapped[str] = mapped_column(unique=True)
    role: Mapped[str]  # owner | consultant | compliance | finance
    title: Mapped[str]


class Client(Base):
    __tablename__ = "clients"
    id: Mapped[int] = pk()
    name: Mapped[str]
    sector: Mapped[str]
    city: Mapped[str]
    country: Mapped[str] = mapped_column(index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    fee_pct: Mapped[float]
    guarantee_days: Mapped[int]
    protection_months: Mapped[int]
    terms_version: Mapped[str]


class Contact(Base):
    __tablename__ = "contacts"
    id: Mapped[int] = pk()
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    name: Mapped[str] = mapped_column(info=PII)
    role: Mapped[str]
    email: Mapped[str] = mapped_column(index=True, info=PII)
    phone: Mapped[str] = mapped_column(info=PII)
    email_consent: Mapped[bool] = mapped_column(default=False)
    sole_trader: Mapped[bool] = mapped_column(default=False)


class Candidate(Base):
    __tablename__ = "candidates"
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(info=PII)
    email: Mapped[str] = mapped_column(index=True, info=PII)
    phone: Mapped[str] = mapped_column(index=True, info=PII)
    address: Mapped[str] = mapped_column(info=PII)
    date_of_birth: Mapped[date | None] = mapped_column(info=PII)
    city: Mapped[str | None] = mapped_column(info=PII)
    country: Mapped[str] = mapped_column(index=True)
    title: Mapped[str | None]
    sector: Mapped[str] = mapped_column(index=True)
    skills: Mapped[list] = mapped_column(JSON)
    years: Mapped[int]
    history: Mapped[list] = mapped_column(JSON, info=PII)
    salary_expectation: Mapped[int | None]
    availability: Mapped[str | None]
    ats_status: Mapped[str]
    source: Mapped[str]
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime]
    last_activity: Mapped[datetime]
    consent: Mapped[bool]
    consent_at: Mapped[datetime | None]
    audit_status: Mapped[str | None] = mapped_column(index=True)  # Active | Reactivatable | Needs re-consent | Expired
    audit_reason: Mapped[str | None]
    merged_into: Mapped[int | None]
    anonymised_at: Mapped[datetime | None]
    cv_lines: Mapped[list | None] = mapped_column(JSON, info=PII)
    call_notes: Mapped[list | None] = mapped_column(JSON, info=PII)
    move_reasons: Mapped[list | None] = mapped_column(JSON, info=PII)


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = pk()
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"))
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str]
    sector: Mapped[str]
    city: Mapped[str]
    country: Mapped[str]
    salary_min: Mapped[int | None]
    salary_max: Mapped[int | None]
    must: Mapped[list] = mapped_column(JSON)
    nice: Mapped[list] = mapped_column(JSON)
    min_years: Mapped[int]
    remote: Mapped[str]
    status: Mapped[str] = mapped_column(default="open")
    opened_at: Mapped[datetime]
    ad: Mapped[dict | None] = mapped_column(JSON)


class Submission(Base):
    """Also the introduction log that fee protection (M12) reads."""
    __tablename__ = "submissions"
    id: Mapped[int] = pk()
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"))
    consultant_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    sent_at: Mapped[datetime]
    channel: Mapped[str] = mapped_column(default="email")
    terms_version: Mapped[str]
    status: Mapped[str] = mapped_column(index=True)  # awaiting | interested | interview | passed
    reason: Mapped[str | None]
    responded_at: Mapped[datetime | None]
    last_nudge_at: Mapped[datetime | None]
    token: Mapped[str] = mapped_column(index=True)


class Interview(Base):
    __tablename__ = "interviews"
    id: Mapped[int] = pk()
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"))
    start_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(default="booked")  # booked | done | no_show
    reminders: Mapped[list] = mapped_column(JSON, default=list)
    flagged: Mapped[bool] = mapped_column(default=False)  # time passed, nobody recorded attendance


class CalendarEvent(Base):
    __tablename__ = "calendar_events"
    id: Mapped[int] = pk()
    person: Mapped[str] = mapped_column(index=True)  # user:1 | contact:5 | candidate:9
    start_at: Mapped[datetime]
    title: Mapped[str]
    interview_id: Mapped[int | None]
    __table_args__ = (Index("one_event_per_slot", "person", "start_at", unique=True),)


class Placement(Base):
    __tablename__ = "placements"
    id: Mapped[int] = pk()
    candidate_id: Mapped[int | None] = mapped_column(ForeignKey("candidates.id"))
    candidate_name: Mapped[str] = mapped_column(info=PII)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"))
    consultant_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str]
    salary: Mapped[int]
    fee: Mapped[int]
    country: Mapped[str]
    offer_accepted_at: Mapped[datetime]
    start_date: Mapped[date]
    original_start_date: Mapped[date]
    guarantee_end: Mapped[date]
    resignation_confirmed: Mapped[bool] = mapped_column(default=True)
    recent: Mapped[bool] = mapped_column(default=False, index=True)


class RiskSignal(Base):
    __tablename__ = "risk_signals"
    id: Mapped[int] = pk()
    placement_id: Mapped[int] = mapped_column(ForeignKey("placements.id"), index=True)
    kind: Mapped[str]
    detail: Mapped[str]
    seen_on: Mapped[date]
    weight: Mapped[int]


class Touchpoint(Base):
    __tablename__ = "touchpoints"
    id: Mapped[int] = pk()
    placement_id: Mapped[int] = mapped_column(ForeignKey("placements.id"), index=True)
    kind: Mapped[str]
    due_on: Mapped[date]
    purpose: Mapped[str]
    status: Mapped[str] = mapped_column(default="planned")  # planned | drafted | done | missed


class HiringSignal(Base):
    __tablename__ = "hiring_signals"
    id: Mapped[int] = pk()
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    type: Mapped[str]
    headline: Mapped[str]
    source: Mapped[str]
    seen_on: Mapped[date]


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[int] = pk()
    module: Mapped[str] = mapped_column(index=True)
    kind: Mapped[str]
    title: Mapped[str]
    recipient: Mapped[str] = mapped_column(default="", info=PII)
    recipient_email: Mapped[str] = mapped_column(default="", index=True, info=PII)
    channel: Mapped[str]
    subject: Mapped[str] = mapped_column(default="")
    body: Mapped[str] = mapped_column(default="", info=PII)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    region: Mapped[str]
    rule: Mapped[str] = mapped_column(default="")
    needs_role: Mapped[str]  # consultant | compliance
    owner_id: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(default=now)
    status: Mapped[str] = mapped_column(default="pending", index=True)
    decided_by: Mapped[str | None]
    decided_at: Mapped[datetime | None]
    edited: Mapped[bool] = mapped_column(default=False)
    result: Mapped[str | None]
    object_type: Mapped[str] = mapped_column(default="")
    object_id: Mapped[int] = mapped_column(default=0)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    model: Mapped[str] = mapped_column(default="")
    prompt_version: Mapped[str] = mapped_column(default="")


class Message(Base):
    """Simulated sends and received replies. approval_id is mandatory for anything outbound."""
    __tablename__ = "messages"
    id: Mapped[int] = pk()
    approval_id: Mapped[int | None] = mapped_column(ForeignKey("approvals.id"))
    direction: Mapped[str]  # out | in
    channel: Mapped[str]
    party: Mapped[str] = mapped_column(info=PII)
    email: Mapped[str] = mapped_column(index=True, info=PII)
    subject: Mapped[str] = mapped_column(default="")
    body: Mapped[str] = mapped_column(info=PII)
    label: Mapped[str | None]
    at: Mapped[datetime] = mapped_column(default=now)
    module: Mapped[str] = mapped_column(default="")
    __table_args__ = (CheckConstraint("direction = 'in' OR approval_id IS NOT NULL", name="outbound_needs_approval"),)


class Suppression(Base):
    __tablename__ = "suppressions"
    id: Mapped[int] = pk()
    email: Mapped[str] = mapped_column(index=True, info=PII)
    reason: Mapped[str]
    source: Mapped[str]
    at: Mapped[datetime] = mapped_column(default=now)


class ConsentRecord(Base):
    __tablename__ = "consents"
    id: Mapped[int] = pk()
    person_type: Mapped[str]
    person_id: Mapped[int] = mapped_column(index=True)
    channel: Mapped[str]
    basis: Mapped[str]
    granted: Mapped[bool]
    source: Mapped[str]
    at: Mapped[datetime] = mapped_column(default=now)


class AtsWrite(Base):
    """Every write-back the adapter sends to the (mock) ATS."""
    __tablename__ = "ats_writes"
    id: Mapped[int] = pk()
    entity: Mapped[str]
    entity_id: Mapped[int] = mapped_column(index=True)
    operation: Mapped[str]
    changes: Mapped[dict] = mapped_column(JSON, info=PII)
    at: Mapped[datetime] = mapped_column(default=now)


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[int] = pk()
    owner_id: Mapped[int]
    title: Mapped[str]
    detail: Mapped[str] = mapped_column(default="")
    module: Mapped[str]
    done: Mapped[bool] = mapped_column(default=False)
    at: Mapped[datetime] = mapped_column(default=now)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = pk()
    at: Mapped[datetime] = mapped_column(default=now, index=True)
    actor: Mapped[str]
    actor_type: Mapped[str]  # person | system | external
    action: Mapped[str] = mapped_column(index=True)
    object_type: Mapped[str] = mapped_column(index=True)
    object_id: Mapped[int] = mapped_column(index=True)
    client_id: Mapped[int | None] = mapped_column(index=True)
    detail: Mapped[str] = mapped_column(default="")
    model: Mapped[str] = mapped_column(default="")
    prompt_version: Mapped[str] = mapped_column(default="")


for _op in ("UPDATE", "DELETE"):
    event.listen(AuditEvent.__table__, "after_create", DDL(
        f"CREATE TRIGGER audit_no_{_op.lower()} BEFORE {_op} ON audit_events "
        "BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END").execute_if(dialect="sqlite"))
# PostgreSQL: the same rule as a trigger function. Reset uses TRUNCATE, which row triggers do not see.
event.listen(AuditEvent.__table__, "after_create", DDL(
    "CREATE OR REPLACE FUNCTION audit_append_only() RETURNS trigger LANGUAGE plpgsql AS "
    "$$ BEGIN RAISE EXCEPTION 'audit log is append-only'; END $$").execute_if(dialect="postgresql"))
event.listen(AuditEvent.__table__, "after_create", DDL(
    "CREATE TRIGGER audit_append_only BEFORE UPDATE OR DELETE ON audit_events "
    "FOR EACH ROW EXECUTE FUNCTION audit_append_only()").execute_if(dialect="postgresql"))


class DeletionLog(Base):
    __tablename__ = "deletion_log"
    id: Mapped[int] = pk()
    candidate_id: Mapped[int] = mapped_column(index=True)
    method: Mapped[str]
    fields: Mapped[list] = mapped_column(JSON)
    reason: Mapped[str]
    approved_by: Mapped[str]
    at: Mapped[datetime] = mapped_column(default=now)


class LlmUsage(Base):
    __tablename__ = "llm_usage"
    id: Mapped[int] = pk()
    at: Mapped[datetime] = mapped_column(default=now)
    module: Mapped[str] = mapped_column(index=True)
    task: Mapped[str]
    mode: Mapped[str]  # live | offline | fallback
    model: Mapped[str]
    prompt_version: Mapped[str]
    tokens_in: Mapped[int]
    tokens_out: Mapped[int]
    cost_usd: Mapped[float]
    ms: Mapped[int]


class Setting(Base):
    """Owner-approved changes to the country rules. The newest row for a rule wins over the config file."""
    __tablename__ = "settings"
    id: Mapped[int] = pk()
    country: Mapped[str]
    key: Mapped[str]
    value: Mapped[int | str | bool] = mapped_column(JSON)
    confirmed_by: Mapped[str | None]
    confirmed_on: Mapped[str | None]
    approved_by: Mapped[str]
    at: Mapped[datetime]


class CandidateFile(Base):
    """The original CV, exactly as uploaded. Removed when the candidate is anonymised."""
    __tablename__ = "candidate_files"
    id: Mapped[int] = pk()
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id"), index=True)
    name: Mapped[str] = mapped_column(info=PII)
    data: Mapped[bytes] = mapped_column(info=PII)


class Timing(Base):
    """Time measured inside the demo, compared with a labelled baseline assumption."""
    __tablename__ = "timings"
    id: Mapped[int] = pk()
    at: Mapped[datetime] = mapped_column(default=now)
    task: Mapped[str]
    seconds: Mapped[float]
    items: Mapped[int] = mapped_column(default=1)


class Brief(Base):
    __tablename__ = "briefs"
    id: Mapped[int] = pk()
    intake: Mapped[str]
    country: Mapped[str]
    data: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(default="draft")  # draft | approved | published
    job_id: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(default=now)


class Chat(Base):
    __tablename__ = "chats"
    id: Mapped[int] = pk()
    token: Mapped[str] = mapped_column(index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"))
    candidate_id: Mapped[int | None]
    candidate_name: Mapped[str] = mapped_column(info=PII)
    language: Mapped[str] = mapped_column(default="en")
    step: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(default="in_progress")  # in_progress | ready_for_review | needs_review | human_requested | moved_forward | closed_by_consultant
    messages: Mapped[list] = mapped_column(JSON, default=list, info=PII)
    scores: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Worker(Base):
    """A temp or contractor and their current (or last) assignment."""
    __tablename__ = "workers"
    id: Mapped[int] = pk()
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id"))
    name: Mapped[str] = mapped_column(info=PII)
    country: Mapped[str]
    type: Mapped[str]  # temp | contract | umbrella
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    role: Mapped[str]
    rate: Mapped[float]  # pay rate per unit
    assignment_start: Mapped[date]
    assignment_end: Mapped[date]
    ready: Mapped[bool] = mapped_column(default=False)
    umbrella: Mapped[dict | None] = mapped_column(JSON)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), default=1)
    charge_rate: Mapped[float] = mapped_column(default=0)
    unit: Mapped[str] = mapped_column(default="hour")  # hour | day
    sector: Mapped[str] = mapped_column(default="")
    city: Mapped[str] = mapped_column(default="")
    skills: Mapped[list] = mapped_column(JSON, default=list)
    shift: Mapped[str] = mapped_column(default="")
    max_hours: Mapped[float] = mapped_column(default=48)
    opted_out: Mapped[bool] = mapped_column(default=False)  # signed opt-out of the 48-hour week
    status: Mapped[str] = mapped_column(default="working")  # starting | working | available
    token: Mapped[str] = mapped_column(default="", index=True)


class ComplianceItem(Base):
    __tablename__ = "compliance_items"
    id: Mapped[int] = pk()
    worker_id: Mapped[int] = mapped_column(ForeignKey("workers.id"), index=True)
    name: Mapped[str]
    status: Mapped[str]  # missing | received | signed_off
    evidence_ref: Mapped[str | None]
    expires_on: Mapped[date | None]
    checked_by: Mapped[str | None]
    checked_at: Mapped[datetime | None]


class Timesheet(Base):
    __tablename__ = "timesheets"
    id: Mapped[int] = pk()
    worker_id: Mapped[int] = mapped_column(ForeignKey("workers.id"), index=True)
    week_ending: Mapped[date] = mapped_column(index=True)
    hours: Mapped[float]  # units: hours, or days for day-rate contractors
    rate: Mapped[float]  # pay rate claimed on the sheet
    seeded_error: Mapped[str | None]  # answer key for the tests; modules never read it
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), default=1)
    charge_rate: Mapped[float] = mapped_column(default=0)
    unit: Mapped[str] = mapped_column(default="hour")
    days: Mapped[list] = mapped_column(JSON, default=list)  # Monday to Sunday
    status: Mapped[str] = mapped_column(default="submitted")  # submitted | approved | queried | void
    source: Mapped[str] = mapped_column(default="portal")  # portal | email | client portal
    submitted_at: Mapped[datetime] = mapped_column(default=now)
    approved_by: Mapped[str | None]
    approved_at: Mapped[datetime | None]
    invoice_id: Mapped[int | None] = mapped_column(index=True)
    token: Mapped[str] = mapped_column(default="", index=True)
    note: Mapped[str | None]
    resolution: Mapped[str | None]  # accepted | corrected, after a flag was checked
    resolved_by: Mapped[str | None]


class TempOrder(Base):
    """An open temp vacancy from a client."""
    __tablename__ = "temp_orders"
    id: Mapped[int] = pk()
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"))
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str]
    sector: Mapped[str]
    city: Mapped[str]
    country: Mapped[str]
    unit: Mapped[str] = mapped_column(default="hour")
    pay_rate: Mapped[float]
    charge_rate: Mapped[float]
    start_date: Mapped[date]
    weeks: Mapped[int]
    shift: Mapped[str]
    skills: Mapped[list] = mapped_column(JSON, default=list)
    headcount: Mapped[int] = mapped_column(default=1)
    filled: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(default="open")  # open | filled
    opened_at: Mapped[datetime] = mapped_column(default=now)


class Invoice(Base):
    """A client invoice. Net amounts only: the accounting system adds tax."""
    __tablename__ = "invoices"
    id: Mapped[int] = pk()
    number: Mapped[str]
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    week_ending: Mapped[date]
    net: Mapped[float]
    currency: Mapped[str]
    status: Mapped[str] = mapped_column(default="draft")  # draft | sent | paid | disputed | void
    lines: Mapped[list] = mapped_column(JSON, default=list)
    terms_days: Mapped[int] = mapped_column(default=30)
    issued_on: Mapped[date | None]
    due_on: Mapped[date | None]
    paid_on: Mapped[date | None]
    dispute_note: Mapped[str | None]
    reminders: Mapped[int] = mapped_column(default=0)
    last_reminder_at: Mapped[datetime | None]
    escalated_at: Mapped[datetime | None]


class Offer(Base):
    """A new assignment offered to a worker, or an extension asked of a client. A person confirms every change."""
    __tablename__ = "offers"
    id: Mapped[int] = pk()
    kind: Mapped[str]  # redeploy | extension
    worker_id: Mapped[int] = mapped_column(ForeignKey("workers.id"), index=True)
    order_id: Mapped[int | None]
    weeks: Mapped[int | None]
    status: Mapped[str] = mapped_column(default="drafted")  # drafted | sent | accepted | declined | confirmed | withdrawn
    token: Mapped[str] = mapped_column(index=True)
    approval_id: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(default=now)
    responded_at: Mapped[datetime | None]
    reason: Mapped[str | None]
    confirmed_by: Mapped[str | None]


class SeedTruth(Base):
    """Answer key for the acceptance tests. Modules never read this table."""
    __tablename__ = "seed_truth"
    id: Mapped[int] = pk()
    kind: Mapped[str] = mapped_column(index=True)
    a: Mapped[int]
    b: Mapped[int] = mapped_column(default=0)
    note: Mapped[str] = mapped_column(String, default="")
