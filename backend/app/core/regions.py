"""Reads country rules from configuration. Modules ask questions here and never hard-code a country."""
from copy import deepcopy

from ..models import Setting, Suppression
from ..settings import AGENCY, REGIONS

DEFAULTS = deepcopy(REGIONS)


def apply_saved(db):
    """Config file first, then the changes the owner approved. Called at start, on reset and on approval."""
    for country, rules in DEFAULTS.items():
        for k, v in rules.items():
            REGIONS[country][k] = deepcopy(v)
    for s in db.query(Setting).order_by(Setting.id):
        REGIONS[s.country][s.key].update(value=s.value, confirmed_on=s.confirmed_on, confirmed_by=s.confirmed_by)


def rule(country, key):
    return REGIONS[country][key]["value"]


def text(country, key):
    return REGIONS[country][key]["text"]


def money(country, amount):
    return f"{REGIONS[country]['symbol']}{amount:,.0f}"


def suppressed(db, email):
    return db.query(Suppression).filter(Suppression.email == email.lower()).first() is not None


def b2b_channel(country, *, email_consent, sole_trader):
    """Returns (channel, plain-English reason) for a client contact."""
    r = REGIONS[country]
    if email_consent:
        return "email", f"{r['name']}: this contact has given email consent."
    if rule(country, "b2b_email") == "consent":
        return "linkedin_task", f"{r['name']}: {text(country, 'b2b_email')}"
    if sole_trader and r["sole_trader_needs_consent"]:
        return "linkedin_task", f"{r['name']}: this contact is a sole trader, counts as an individual and has not given consent."
    return "email", f"{r['name']}: {text(country, 'b2b_email')}"


def candidate_contact_block(candidate):
    """Returns None when a candidate may be messaged, otherwise the reason they may not."""
    if candidate.anonymised_at:
        return "Record has been anonymised."
    if candidate.audit_status is None:
        return "Record has not been audited yet."
    if candidate.audit_status == "Expired":
        return "Expired record: past the retention period, so it can only be deleted."
    if rule(candidate.country, "candidate_message_needs_consent") and not candidate.consent:
        return f"No valid consent on record, and {REGIONS[candidate.country]['name']} requires it."
    return None


def footer(country):
    a = AGENCY["agency"]
    line = "\n\n--\nTo stop these messages, reply STOP and we will remove you straight away."
    if country == "US":
        line += f"\n{a['name']}, {a['address']}"
    return line


def unconfirmed():
    return sum(1 for r in REGIONS.values() for v in r.values() if isinstance(v, dict) and not v.get("confirmed_on"))
