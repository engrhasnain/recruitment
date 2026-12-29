"""Synthetic data generator. Everything here is invented.

Emails use the reserved .example domain and phone numbers start with 0 after the country code,
so none can reach a real person. Change config/agency.json to vary the size or the random seed.

Run:  uv run python -m app.seed
"""
import random
import time
from datetime import date, datetime, timedelta

from sqlalchemy import insert

from .core.match import an
from .core.money import money
from .cv_lines import LINES, PLAIN
from .db import PG, Base, DemoState, Session, engine, fix_sequences, now, reset_clock, save_snapshot
from .models import (AuditEvent, CalendarEvent, Candidate, Client, ComplianceItem, ConsentRecord, Contact, HiringSignal, Invoice, Job,
                     Placement, RiskSignal, SeedTruth, Submission, TempOrder, Timesheet, User, Worker)
from .settings import AGENCY, COMPLIANCE, REGIONS, SIGNALS, TEMP

CITIES = {"GB": ["London", "Manchester", "Leeds", "Bristol", "Birmingham", "Edinburgh"],
          "US": ["New York", "Austin", "Chicago", "Boston", "Denver"],
          "DE": ["Berlin", "Munich", "Hamburg", "Cologne"], "NL": ["Amsterdam", "Rotterdam", "Utrecht", "Eindhoven"]}
DIAL = {"GB": "+44", "US": "+1", "DE": "+49", "NL": "+31"}
WEIGHTS = {"GB": 46, "US": 26, "DE": 16, "NL": 12}
PAY = {"GB": 1, "US": 1.45, "DE": 1.12, "NL": 1.08}
FIRST = {
    "GB": "Amelia Oliver Priya Callum Zainab Harry Megan Tariq Isla Rhys Chloe Kwame Freya Imran Holly Ewan Nia Jamal Poppy Dylan Aisha George Leah Samir Beth Conor Anika Toby Grace Marcus".split(),
    "US": "Jordan Emily Carlos Ashley Tyler Maya Brandon Sofia Ethan Keisha Logan Hannah Diego Madison Andre Olivia Kevin Grace Luis Naomi Aaron Jasmine Cole Mei Dante Rachel Omar Paige Victor Tessa".split(),
    "DE": "Lukas Anna Felix Lena Jonas Elif Maximilian Marie Emre Sophie Niklas Clara Tobias Aylin Moritz Johanna Stefan Greta Deniz Katrin Leon Miriam Florian Svenja Paul".split(),
    "NL": "Daan Emma Sem Fatima Lars Sanne Bram Noor Thijs Lotte Youssef Femke Ruben Iris Jeroen Anouk Niels Eva Milan Roos Koen Samira Joris Maud".split()}
LAST = {
    "GB": "Ashdown Bexley Patel Thornbury Okoye Wexford Hussain Pemberly Hale Ahmed Larkin Osei Whitlock Rahman Carrow Dunmore Mensah Fairley Khan Stroud Beckett Nkosi Marlow Sethi Garrick Underhill Adeyemi Colby Iqbal Penrose Tillman Drayton Vickers Sandhu Rowntree Ellery Boateng Haddon Kaur Winslow".split(),
    "US": "Ramirez Whitaker Nguyen Calloway Brooks Delgado Holloway Kim Prescott Vasquez Langston Chen Barrett Morales Fielding Washington Ortega Sutton Park Donovan Reyes Hollis Grant Castillo Mercer Coleman Tran Ellsworth Jimenez Harlan Booker Navarro Shaw Lindgren Pruitt Salazar Beaumont Osborne Cruz Whitfield".split(),
    "DE": "Brandt Yilmaz Hoffmann Krause Lindemann Vogel Demir Richter Baumann Kessler Arslan Winkler Seidel Koehler Aydin Falk Reinhardt Sommer Ziegler Kaya Albrecht Dietrich Lorenz Pohl Engel Haas Busch Kramer Voigt Thiel".split(),
    "NL": "Vermeer Bakker Haddad Visser Mulder Dekker Amrani Kuipers Hoekstra Brouwer Postma Verhoeven Scholten Benali Koster Huisman Prins Veenstra Maas Willems Timmer Kok Zijlstra Hofman Bosman Schouten".split()}
# title: (must-have skills, nice-to-have skills, UK pay band in thousands)
SECTORS = {
    "Technology": {
        "Senior Backend Engineer": (["Python", "PostgreSQL", "AWS", "REST API design"], ["Kubernetes", "Kafka"], (70, 95)),
        "Frontend Developer": (["React", "TypeScript", "Accessibility", "Automated testing"], ["Next.js", "Design systems"], (50, 72)),
        "Data Engineer": (["SQL", "Python", "Airflow", "Data modelling"], ["dbt", "Snowflake"], (62, 85)),
        "DevOps Engineer": (["Terraform", "AWS", "Kubernetes", "CI/CD pipelines"], ["Prometheus", "Go services"], (65, 90))},
    "Finance": {
        "Financial Controller": (["Month-end close", "IFRS reporting", "Budgeting", "Team leadership"], ["SAP", "Audit liaison"], (65, 88)),
        "FP&A Analyst": (["Financial modelling", "Forecasting", "Excel", "Variance analysis"], ["Power BI", "SQL"], (45, 62)),
        "Payroll Manager": (["End-to-end payroll", "Pension administration", "Payroll legislation", "Reconciliations"], ["Workday", "Process improvement"], (42, 58))},
    "Engineering": {
        "Mechanical Design Engineer": (["SolidWorks", "Tolerance analysis", "Design for manufacture", "Prototyping"], ["FEA", "Sheet metal"], (42, 60)),
        "Project Engineer": (["Project planning", "Site coordination", "Risk management", "Budget tracking"], ["Primavera P6", "NEC contracts"], (45, 65)),
        "Quality Manager": (["ISO 9001", "Root cause analysis", "Supplier audits", "CAPA"], ["Six Sigma", "IATF 16949"], (50, 70))},
    "Life Sciences": {
        "Clinical Research Associate": (["GCP", "Site monitoring", "Clinical documentation", "Patient safety reporting"], ["Veeva", "Oncology trials"], (45, 64)),
        "Regulatory Affairs Specialist": (["Regulatory submissions", "Technical files", "Labelling review", "Change control"], ["MDR", "eCTD"], (48, 68))},
    "Marketing": {
        "Digital Marketing Manager": (["Paid search", "Marketing analytics", "Campaign management", "Email automation"], ["HubSpot", "SEO"], (45, 62)),
        "Content Lead": (["Content strategy", "Copy editing", "Editorial planning", "Stakeholder management"], ["SEO", "Video production"], (42, 58))},
}
NAME_A = ("Alder Ashmarsh Bramwick Birchlow Brackenfell Brindlecote Calderwyn Cinderford Corvane Cranmoor Crestholm Dellmere Dunverley Duskwater Eastlorn Elmsgrave Eskdon Evenholt Fallowmere Farrowgate "
          "Fernhollow Foxlorne Glenholt Goldhurst Greymarch Hallowick Harrowmoor Hazelbrook Heronsgate Hollinvale Inverlode Ironmere Ivorstone Jarrowby Juniperre Kestrelby Kilnmarsh Kingsmoor Larkhollow Lindenforth "
          "Lowmarch Lynfold Maplethorne Marrowdale Merrowfield Millbrae Mosswick Netherby Northolme Oakhanger Oldcastor Orrinvale Pellworth Pinecastor Quarrydene Quillmore Ravensholt Redcairn Ridgewyn Rookhaven "
          "Saltmere Sedgewyn Silverbeck Skyrholt Stonelarch Summerlode Tallowmere Thornaby Tidewell Umberleigh Underwyn Valemont Vexford Wakeholm Westering Whinmoor Willowcastor Wrenfold Yarrowby Zephyrine").split()
NAME_B = {"Technology": ["Systems", "Software", "Digital", "Cloudworks"], "Finance": ["Capital", "Advisory", "Accounts Group", "Financial"],
          "Engineering": ["Engineering", "Fabrication", "Components", "Controls"], "Life Sciences": ["Biologics", "Diagnostics", "Therapeutics", "Clinical"],
          "Marketing": ["Media", "Brands", "Studios", "Commerce"]}
LEGAL = {"GB": "Ltd", "US": "Inc", "DE": "GmbH", "NL": "BV"}
CONTACT_ROLES = ["Head of Talent", "HR Director", "Operations Director", "Hiring Manager", "Managing Director"]
REASONS = ["Salary below expectations for the level", "Too little experience with the core tools", "Strong, but the role changed", "Notice period too long"]
MOVES = ["Wants more ownership of technical decisions", "Current employer has frozen promotions this year", "Looking for a shorter commute",
         "Wants a team with a clear training budget", "Current role has moved away from hands-on work"]
STAFF = [("Eleanor Marsh", "owner", "Managing Director"), ("Daniel Okafor", "consultant", "Senior Consultant"), ("Ingrid Vos", "compliance", "Compliance Lead"),
         ("Sophie Larkspur", "consultant", "Consultant"), ("Marcus Tennant", "consultant", "Consultant"), ("Aisha Rahimi", "consultant", "Senior Consultant"),
         ("Tom Brackley", "consultant", "Consultant"), ("Julia Steiner", "consultant", "Consultant, DACH"), ("Ben Holloway", "consultant", "Resourcer"),
         ("Nadia Petrov", "consultant", "Consultant"), ("Chris Adeyemi", "consultant", "Consultant"), ("Laura Finch", "consultant", "Senior Consultant"),
         ("Pieter de Wit", "consultant", "Consultant, Benelux"), ("Grace Monroe", "consultant", "Consultant, US"),
         ("Omar Haddad", "finance", "Finance Manager")]


def build(verbose=True):
    cfg = AGENCY["seed"]
    r = random.Random(cfg["random_seed"])
    tokens = random.Random(cfg["random_seed"] + 1)
    started = time.perf_counter()
    reset_clock()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    t0 = now().replace(hour=9, minute=0, second=0)
    today = t0.date()
    truth = []

    def ago(days, hours=0):
        return t0 - timedelta(days=days, hours=hours)

    def pick_country():
        return r.choices(list(WEIGHTS), list(WEIGHTS.values()))[0]

    def employer():
        return f"{r.choice(NAME_A)} {r.choice(r.choice(list(NAME_B.values())))}"

    # --- People at the agency: 12 consultants, an owner, a compliance lead and a finance manager
    users = [dict(id=i, name=n, role=ro, title=t, email=f"{n.split()[0].lower()}@{AGENCY['agency']['domain']}") for i, (n, ro, t) in enumerate(STAFF, 1)]
    cons = [u["id"] for u in users if u["role"] == "consultant"]
    hero = cons[0]
    care = {c: 0.35 + 0.16 * i for i, c in enumerate(r.sample(cons, len(cons)))}
    owner_weights = [3.0] + [1.0] * (len(cons) - 1)

    # --- Clients and contacts. The first 37% have gone quiet, the rest are active.
    names, clients, contacts, by_client = set(), [], [], {}
    lapsed_n = round(cfg["clients"] * 0.37)
    for i in range(1, cfg["clients"] + 1):
        sector, country = r.choice(list(SECTORS)), pick_country()
        while True:
            nm = f"{r.choice(NAME_A)} {r.choice(NAME_B[sector])}"
            if nm not in names:
                names.add(nm)
                break
        sole = i % 37 == 0
        clients.append(dict(id=i, name=nm + ("" if sole else f" {LEGAL[country]}"), sector=sector, city=r.choice(CITIES[country]), country=country,
                            owner_id=r.choices(cons, owner_weights)[0], fee_pct=r.choice([17.5, 20, 20, 22.5, 25]), guarantee_days=r.choice([60, 90, 90, 120]),
                            protection_months=r.choice([6, 12, 12]), terms_version=f"ToB {r.choice(['2024-1', '2025-1', '2025-2', '2026-1'])}"))
        for _ in range(r.choice([1, 2, 2])):
            f, last = r.choice(FIRST[country]), r.choice(LAST[country])
            cid = len(contacts) + 1
            contacts.append(dict(id=cid, client_id=i, name=f"{f} {last}", role="Owner" if sole else r.choice(CONTACT_ROLES),
                                 email=f"{f}.{last}{cid}@{nm.split()[0]}-{i}.example".lower(), phone="" if i <= lapsed_n else f"{DIAL[country]} 00 {700000 + cid}",   # old contacts need a lookup
                                 email_consent=(r.random() < 0.15) if country == "DE" else False, sole_trader=sole))
            by_client.setdefault(i, []).append(contacts[-1])
    active = [c for c in clients if c["id"] > lapsed_n]
    all_titles = [(s, t) for s, d in SECTORS.items() for t in d]

    def person(cid, country=None, sector=None, title=None, idle=None, strong=False):
        country = country or pick_country()
        if not title:
            sector, title = r.choice(all_titles)
        must, nice, band = SECTORS[sector][title]
        skills = r.sample(must, len(must) if strong else r.choice([2, 3, 3, 4])) + r.sample(nice, r.choice([0, 1, 1, 2]))
        years = r.randint(5, 16) if strong else r.randint(1, 20)
        history, left, end = [], skills[:], None
        cursor = today.replace(day=1) - timedelta(days=r.randint(0, 120))
        for k in range(r.choice([2, 2, 3])):
            begin = cursor - timedelta(days=r.randint(500, 1500))
            use = [left.pop(0) for _ in range(min(2, len(left)))]
            history.append({"title": title if k < 2 else "Associate", "company": employer(), "from": f"{begin:%b %Y}", "to": f"{end:%b %Y}" if end else None,
                            "points": [r.choice(LINES[s]).format(p=r.randint(12, 45), n=r.randint(3, 14)) for s in use] or [r.choice(PLAIN)]})
            end = cursor = begin - timedelta(days=r.randint(5, 90))
        f, last = r.choice(FIRST[country]), r.choice(LAST[country])
        owner = r.choice(cons)
        slack = care[owner]
        days = idle if idle is not None else (r.randint(1, 180) if r.random() < 0.42 - 0.14 * slack else int(r.triangular(185, 2000, 260)))
        seen = ago(days, r.randint(0, 8))
        consent = r.random() < (0.45 if country in ("DE", "NL") else 0.7)
        return dict(id=cid, name=f"{f} {last}", email=f"{f}.{last}.{cid}@mail.example".lower(), phone=f"{DIAL[country]} 0{cid:07d}",
                    address=f"{r.randint(1, 180)} {r.choice(['Mill', 'Station', 'Garden', 'Bridge', 'Orchard'])} Street, {r.choice(CITIES[country])}",
                    date_of_birth=date(today.year - 22 - years - r.randint(0, 6), r.randint(1, 12), r.randint(1, 28)) if r.random() < 0.4 else None,
                    city=r.choice(CITIES[country]) if r.random() > 0.06 * slack else None, country=country, title=title if r.random() > 0.03 * slack else None, sector=sector,
                    skills=skills, years=years, history=history,
                    salary_expectation=round(r.uniform(*band) * PAY[country]) * 1000 if r.random() > 0.25 * slack else None,
                    availability=r.choice(["Immediate", "2 weeks", "1 month", "3 months"]) if r.random() > 0.3 * slack else None,
                    ats_status=r.choice(["New", "Screened", "Interviewed", "Placed before"]), source=r.choice(["Job board", "Referral", "LinkedIn profile", "Website"]),
                    owner_id=owner, created_at=seen - timedelta(days=r.randint(1, 900)), last_activity=seen, consent=consent,
                    consent_at=seen if consent else None, audit_status=None, audit_reason=None, merged_into=None, anonymised_at=None,
                    cv_lines=None, call_notes=None, move_reasons=None)

    # --- Open jobs: UK, US and two EU countries
    jobs = []
    for i, country in enumerate((["GB"] * 26 + ["US"] * 16 + ["DE"] * 10 + ["NL"] * 8)[:cfg["jobs"]], 1):
        if i == 1:
            cl, title = next(c for c in active if c["country"] == "GB" and c["sector"] == "Technology"), "Senior Backend Engineer"
        else:
            cl = r.choice([c for c in active if c["country"] == country])
            title = r.choice(list(SECTORS[cl["sector"]]))
        must, nice, band = SECTORS[cl["sector"]][title]
        jobs.append(dict(id=i, client_id=cl["id"], contact_id=by_client[cl["id"]][0]["id"], owner_id=hero if i % 4 == 1 else cl["owner_id"], title=title,
                         sector=cl["sector"], city="London" if i == 1 else cl["city"], country=country, salary_min=round(band[0] * PAY[country]) * 1000,
                         salary_max=round(band[1] * PAY[country]) * 1000, must=must, nice=nice, min_years=r.choice([3, 4, 5]),
                         remote="Hybrid" if i == 1 else r.choice(["Office", "Hybrid", "Remote"]), status="open", opened_at=ago(r.randint(3, 60)), ad=None))
    nj = len(jobs)
    names = {u["id"]: u["name"] for u in users}
    for j in jobs:      # past jobs opened through an approved brief, the same record m4 writes
        j["ad"] = {"screening_approved_by": names[j["owner_id"]]}

    # --- Candidates. Five strong people per job: two in conversation now, three dormant.
    total, dups, fraud = cfg["candidates"], cfg["duplicates"], cfg["fraud_profiles"]
    base = total - dups - fraud
    cands = []
    for i in range(1, base + 1):
        if i > nj * 5:
            cands.append(person(i))
            continue
        j, slot = jobs[(i - 1) % nj], (i - 1) // nj
        c = person(i, j["country"], j["sector"], j["title"], idle=[4, 12, 230, 300, 340][slot], strong=True)
        c["title"] = j["title"]
        if slot != 3:
            c["city"] = j["city"]
        c["consent"] = slot != 4
        c["consent_at"] = c["last_activity"] if c["consent"] else None
        if slot == 1:   # leaves one genuine gap for the submission pack to report
            gap = j["must"][-1]
            c["skills"] = [s for s in c["skills"] if s != gap]
            for h in c["history"]:
                h["points"] = [p for p in h["points"] if gap.lower() not in p.lower()] or [PLAIN[0]]
        if slot < 2:
            c["move_reasons"] = r.sample(MOVES, 2)
            c["salary_expectation"] = round((j["salary_min"] * 0.4 + j["salary_max"] * 0.6) / 1000) * 1000
            c["availability"] = r.choice(["2 weeks", "1 month"])
            c["call_notes"] = [f"Spoke for 20 minutes about the {j['title']} role.", f"Available with {c['availability']} notice.",
                               f"Salary expectation around {c['salary_expectation']:,}.", f"Happy with {j['remote'].lower()} working in {j['city']}.",
                               f"Reason for moving: {c['move_reasons'][0].lower()}.", f"Strongest example: {c['history'][0]['points'][0].lower()}.",
                               f"Also mentioned: {c['move_reasons'][1].lower()}."]
        cands.append(c)

    def dial(c, cid):
        return f"{DIAL[c['country']]} 0{cid:07d}"

    for k, at in enumerate(r.sample(range(nj * 5 + 100, base), dups)):
        src, cid, style = cands[at], base + k + 1, k % 10
        c = {**src, "id": cid, "created_at": src["created_at"] - timedelta(days=r.randint(30, 400)), "owner_id": r.choice(cons)}
        first, last = src["name"].split(" ", 1)
        if style < 4:      # same email, name written differently
            c["name"], c["phone"] = r.choice([f"{first[0]}. {last}", f"{first} {last.upper()}", f"{last}, {first}"]), dial(c, cid)
        elif style < 7:    # same phone, new email
            c["email"] = f"{first[0]}{last}{cid}@inbox.example".lower()
        elif style < 9:    # new contact details, same name and employment history
            c["email"], c["phone"] = f"{last}.{first}{cid}@inbox.example".lower(), dial(c, cid)
        else:              # hard case: new surname and new contact details
            c["name"], c["email"], c["phone"] = f"{first} {r.choice(LAST[c['country']])}", f"{first}{cid}@inbox.example".lower(), dial(c, cid)
        cands.append(c)
        truth.append(dict(kind="duplicate", a=src["id"], b=cid, note=f"style {style}"))
    for k in range(fraud):
        cid, src = base + dups + k + 1, cands[nj * 5 + 10 + k * 4]
        c = person(cid, src["country"])
        if k % 2:
            c["phone"], why = src["phone"], "same phone, different person"
        else:
            c.update(history=src["history"], skills=src["skills"], years=src["years"], title=src["title"], sector=src["sector"])
            why = "near-identical CV, different name"
        cands.append(c)
        truth.append(dict(kind="fraud", a=cid, b=src["id"], note=why))

    # --- Placement history: quiet clients stopped more than a year ago
    placements = []

    def placement(cl, accepted, cand=None, title=None, recent=False):
        title = title or r.choice(list(SECTORS[cl["sector"]]))
        salary = round(r.uniform(*SECTORS[cl["sector"]][title][2]) * PAY[cl["country"]]) * 1000
        start = (accepted + timedelta(days=r.randint(20, 60))).date()
        who = cand or r.choice(cands[nj * 5 + 100:base])
        placements.append(dict(id=len(placements) + 1, candidate_id=who["id"], candidate_name=who["name"], client_id=cl["id"],
                               contact_id=by_client[cl["id"]][0]["id"], consultant_id=cl["owner_id"], title=title, salary=salary, fee=round(salary * cl["fee_pct"] / 100),
                               country=cl["country"], offer_accepted_at=accepted, start_date=start, original_start_date=start,
                               guarantee_end=start + timedelta(days=cl["guarantee_days"]), resignation_confirmed=True, recent=recent))
        return placements[-1]

    for cl in clients:      # every client has placed at least once
        placement(cl, ago(r.randint(400, 1500) if cl["id"] <= lapsed_n else r.randint(130, 350)))
    while len(placements) < cfg["placements"]:
        cl = r.choice(clients)
        placement(cl, ago(r.randint(400, 1800) if cl["id"] <= lapsed_n else r.randint(130, 1800)))

    # --- Submissions in flight
    subs, pairs = [], set()

    def submission(hours, status, reason=None, job=None):
        while True:
            j = job or r.choice(jobs)
            c = cands[(j["id"] - 1) + nj * r.choice([2, 3])] if r.random() < 0.3 else cands[r.randrange(nj * 5, base)]
            if c["country"] == j["country"] and (c["id"], j["id"]) not in pairs:
                break
        pairs.add((c["id"], j["id"]))
        sent = now() - timedelta(hours=hours)
        subs.append(dict(id=len(subs) + 1, candidate_id=c["id"], job_id=j["id"], client_id=j["client_id"], contact_id=j["contact_id"], consultant_id=j["owner_id"],
                         sent_at=sent, channel="email", terms_version=clients[j["client_id"] - 1]["terms_version"], status=status, reason=reason,
                         responded_at=None if status == "awaiting" else sent + timedelta(hours=r.randint(5, 59)), last_nudge_at=None,
                         token=f"{tokens.getrandbits(96):024x}"))

    mine = [j for j in jobs if j["owner_id"] == hero]
    for k in range(cfg["silent_submissions"]):
        submission(r.randint(125, 260), "awaiting", job=r.choice(mine) if k < 8 else None)
    for k in range(50):
        submission(r.randint(2, 110), "awaiting", job=r.choice(mine) if k < 14 else None)
    for k in range(cfg["submissions"] - cfg["silent_submissions"] - 50):
        st = ["interested", "interview", "passed"][k % 3]
        submission(r.randint(60, 500), st, r.choice(REASONS) if st == "passed" else None)

    # --- Recent offers and placements. The first five carry observable risk signals.
    risks, recents = [], []
    for k in range(cfg["recent_placements"]):
        at = 1 + (k * 17) % (nj - 1)   # spreads placements across countries and leaves the first job open for the demo
        j, risky = jobs[at], k < cfg["risky_placements"]
        cl = clients[j["client_id"] - 1]
        accepted_days = [6, 11, 16, 9, 21][k] if risky else r.randint(12, 110)
        p = placement(cl, ago(accepted_days), cands[nj + at], j["title"], True)
        p["consultant_id"], p["contact_id"] = hero if k % 3 == 0 else j["owner_id"], j["contact_id"]
        start = p["offer_accepted_at"].date() + timedelta(days=35)
        if k in (8, 12, 17):   # three guarantees that end within 14 days
            p["guarantee_end"] = today + timedelta(days={8: 4, 12: 9, 17: 13}[k])
            start = p["guarantee_end"] - timedelta(days=cl["guarantee_days"])
            p["offer_accepted_at"] = datetime.combine(start - timedelta(days=30), t0.time())
        p["start_date"] = p["original_start_date"] = start
        if risky:
            p["resignation_confirmed"] = False
            sig = [("no_resignation_date", "No confirmed resignation date yet", 30), ("slow_replies", f"Reply time went from 2 hours to {r.randint(26, 52)} hours", 25),
                   ("missed_touchpoint", "Did not reply to the resignation-week check-in", 25), ("start_moved", "Asked to move the start date by two weeks", 20)]
            for kind, detail, weight in (sig if k == 0 else [sig[0], *r.sample(sig[1:], 1 + k % 2)]):
                risks.append(dict(placement_id=p["id"], kind=kind, detail=detail, seen_on=today - timedelta(days=r.randint(1, max(1, accepted_days - 5))), weight=weight))
                if kind == "start_moved":
                    p["start_date"] += timedelta(days=14)
        p["guarantee_end"] = p["start_date"] + timedelta(days=cl["guarantee_days"])
        recents.append(p["id"])

    # --- Temp desk (config/temp.json): temp clients, workers, open orders, timesheets and invoices.
    # Its own random stream, so changing it leaves the permanent-desk data exactly as it was.
    t, T = random.Random(cfg["random_seed"] + 7), TEMP
    temp_clients, ops, ap = {}, {}, {}
    desk = {"GB": [hero, 5, 7], "US": [14], "DE": [8], "NL": [13]}   # consultants who run the temp desk
    approver = {"Industrial and logistics": "Site Operations Manager", "Care": "Registered Manager", "Office support": "Office Manager"}
    for country, rows in T["clients"].items():
        for nm, sector, city in rows:
            cid = len(clients) + 1
            clients.append(dict(id=cid, name=nm, sector=sector, city=city, country=country, owner_id=t.choice(desk[country]), fee_pct=20, guarantee_days=60,
                                protection_months=12, terms_version="Temp ToB 2025-2"))
            temp_clients.setdefault(country, []).append(clients[-1])
            dom = nm.split()[0].lower()
            for role_name in (approver[sector], t.choice(["Accounts Payable Lead", "Finance Manager", "Purchase Ledger Supervisor"])):
                f, last = t.choice(FIRST[country]), t.choice(LAST[country])
                k = len(contacts) + 1
                contacts.append(dict(id=k, client_id=cid, name=f"{f} {last}", role=role_name, email=f"{f}.{last}{k}@{dom}-{cid}.example".lower(),
                                     phone=f"{DIAL[country]} 00 {700000 + k}", email_consent=False, sole_trader=False))
                by_client.setdefault(cid, []).append(contacts[-1])
            ops[cid], ap[cid] = by_client[cid][0], by_client[cid][1]

    W0 = today - timedelta(days=today.weekday() + 1)    # the last full week (Monday to Sunday): the one being processed now
    mon0 = W0 - timedelta(days=6)
    PATTERN = "GB GB US GB DE GB NL GB GB US GB DE GB NL GB US".split()
    CONTRACT_SECTOR = {"Contract Data Engineer": "Technology", "Interim Financial Controller": "Finance", "Contract Project Engineer": "Engineering"}
    ENDING = {13: 2, 14: 3, 15: 6, 16: 7, 17: 10, 18: 12, 19: 13}   # working assignments that end within 14 days
    taken = {x["a"] for x in truth} | {x["b"] for x in truth} | {s["candidate_id"] for s in subs} | {placements[p - 1]["candidate_id"] for p in recents}
    pool = [c for c in cands[nj * 5 + 200:base] if c["id"] not in taken]
    workers, items, expiring = [], [], set(COMPLIANCE["expiring"])
    for i in range(1, cfg["workers"] + 1):
        country = PATTERN[(i - 1) % len(PATTERN)]
        kind = "contract" if i % 11 == 0 else "umbrella" if country == "GB" and i % 13 == 0 else "temp"
        if i in (20, 24, 47):
            kind = "temp"
        status = "starting" if i <= 6 else "working" if i <= 46 else "available"
        if kind == "temp":
            sector = t.choices(list(T["roles"]), [55, 25, 20])[0]
            if i in (20, 24, 47):
                sector = "Industrial and logistics"
            role_name = t.choice(list(T["roles"][sector]))
            spec = T["roles"][sector][role_name]
            cl = t.choice([x for x in temp_clients[country] if x["sector"] == sector])
            unit, pay = "hour", round(t.uniform(*spec["pay"][country]) * 20) / 20
            charge, shift = round(pay * t.uniform(*T["markup"][country]), 2), spec["shift"]
        else:
            role_name = t.choice(list(T["contract_roles"]))
            spec, sector = T["contract_roles"][role_name], CONTRACT_SECTOR[role_name]
            cl = t.choice([x for x in active if x["country"] == country and x["sector"] == sector] or [x for x in active if x["country"] == country])
            unit, pay = "day", float(round(t.uniform(*spec["day"][country]) / 5) * 5)
            charge, shift = float(round(pay * t.uniform(*T["contract_markup"]))), "Mon to Fri, day rate"
        skills = t.sample(spec["skills"], t.choice([3, 4, 4]))
        c = next(x for x in pool if x["country"] == country and x["name"] not in {w["name"] for w in workers})   # one name, one worker: no mix-ups on screen
        pool.remove(c)
        before = t.choice([x for x in temp_clients[country] if x["id"] != cl["id"]])["name"] if kind == "temp" else employer()
        c.update(title=role_name, sector=sector, skills=skills, city=cl["city"], consent=True, consent_at=ago(t.randint(0, 6)), last_activity=ago(t.randint(0, 6)),
                 availability="Immediate" if status == "available" else "On assignment", salary_expectation=None, ats_status="Placed before",
                 history=[{"title": role_name, "company": cl["name"], "from": f"{today - timedelta(days=t.randint(60, 300)):%b %Y}", "to": None,
                           "points": [f"{role_name} on {shift[0].lower() + shift[1:]}", f"Strong attendance record; skills used: {', '.join(skills[:2]).lower()}"]},
                          {"title": role_name, "company": before, "from": f"{today - timedelta(days=t.randint(400, 900)):%b %Y}", "to": f"{today - timedelta(days=t.randint(320, 390)):%b %Y}",
                           "points": [f"Covered {t.choice(['peak season', 'long-term absence', 'a new contract start', 'a site move'])} for the client"]}])
        if status == "starting":
            start = today + timedelta(days=t.randint(3, 12))
            end = start + timedelta(weeks=t.choice([8, 12, 16]))
        elif status == "working":
            start = today - timedelta(days=t.randint(45, 200))
            end = today + timedelta(days=ENDING[i]) if i in ENDING else today + timedelta(days=t.choice([30, 45, 60, 90, 120]))
            if i == 20:
                start = mon0 + timedelta(days=2)    # a new starter who began on Wednesday
            if i == 21:
                start = mon0 - timedelta(days=14)
        else:
            end = mon0 + timedelta(days=3) if i == 47 else W0 - timedelta(days=7 * (i - 47)) if i <= 49 else today - timedelta(days=t.randint(40, 75))
            start = end - timedelta(days=t.randint(60, 300))
        owner = hero if i in (15, 17, 18) else cl["owner_id"] if cl["owner_id"] in desk[country] else t.choice(desk[country])
        workers.append(dict(id=i, candidate_id=c["id"], name=c["name"], country=country, type=kind, client_id=cl["id"], role=role_name, rate=pay, charge_rate=charge, unit=unit,
                            sector=sector, city=cl["city"], skills=skills, shift=shift, max_hours=60 if i == 24 else 48, opted_out=i == 24, status=status, owner_id=owner,
                            assignment_start=start, assignment_end=end, ready=status != "starting", token=f"{tokens.getrandbits(96):024x}",
                            umbrella={"company": f"{t.choice(NAME_A)} Umbrella (fictional)", "recheck_on": str(today + timedelta(days=t.randint(10, 180)))} if kind == "umbrella" else None))
        for k, nm in enumerate(COMPLIANCE[country][kind]):
            days = {7: 5, 8: 6, 9: 12, 10: 13, 11: 25, 12: 28, 13: -3, 60: -10}.get(i, t.randint(60, 700)) if nm in expiring else None
            done = status != "starting" or (k < 2 and i != 2)
            received = done or i % 2 == 0
            items.append(dict(worker_id=i, name=nm, status="signed_off" if done else ("received" if received else "missing"),
                              evidence_ref=f"DOC-{i:03d}-{k + 1}" if received else None, expires_on=today + timedelta(days=days) if days is not None and received else None,
                              checked_by="Ingrid Vos" if done else None, checked_at=ago(t.randint(5, 60)) if done else None))
    W = {w["id"]: w for w in workers}

    def week_days(w, monday):
        sh = w["shift"]
        if w["unit"] == "day":
            d = [1, 1, 1, 1, 1 if t.random() > 0.15 else 0, 0, 0]
        elif "12-hour" in sh:
            d = t.choice([[12, 12, 0, 0, 0, 12, 12], [0, 0, 12, 12, 12, 0, 0], [12, 0, 12, 0, 12, 0, 12], [0, 12, 12, 0, 0, 12, 0]])
        elif "some weekends" in sh:
            d = t.choice([[8, 8, 0, 8, 8, 0, 8], [8, 8, 8, 8, 0, 8, 0], [8, 8, 8, 8, 8, 0, 0]])
        elif "08:30" in sh or "09:00" in sh:
            d = t.choice([[7.5] * 5 + [0, 0], [7.5] * 5 + [0, 0], [7.5, 7.5, 7.5, 7.5, 0, 0, 0]])
        elif "5 out of 7" in sh:
            d = t.choice([[9, 9, 9, 0, 9, 9, 0], [9, 9, 9, 9, 9, 0, 0]])
        else:
            d = t.choice([[8] * 5 + [0, 0], [8] * 5 + [0, 0], [8] * 5 + [5, 0], [8, 8, 8, 8, 6, 0, 0]])
        return [h if w["assignment_start"] <= monday + timedelta(days=k) <= w["assignment_end"] else 0 for k, h in enumerate(d)]

    # The ten seeded errors, all in the open week. Worker 24 has a signed opt-out, so 55 hours is not an error.
    hourly = [w["id"] for w in workers if w["status"] == "working" and w["unit"] == "hour" and w["id"] not in ENDING and w["id"] not in (20, 21, 24)]
    over, mismatch, dup, missing = hourly[:3], hourly[3:6], hourly[6:8], hourly[8:12]
    missing += [w["id"] for w in workers if w["status"] == "working" and w["unit"] == "day" and w["id"] not in ENDING][:2]
    OVER_DAYS = [[12, 12, 12, 12, 10, 4, 0], [10.5, 10.5, 10.5, 10.5, 10.5, 6, 0], [12, 12, 12, 12, 12, 6, 0]]
    sheets, sid = [], 0

    def sheet(w, week, days, **kw):
        nonlocal sid
        sid += 1
        sheets.append(dict(id=sid, worker_id=w["id"], client_id=w["client_id"], week_ending=week, days=days, hours=float(sum(days)), rate=w["rate"], charge_rate=w["charge_rate"],
                           unit=w["unit"], token=f"{tokens.getrandbits(96):024x}", source="portal", invoice_id=None, note=None, resolution=None, resolved_by=None,
                           submitted_at=min(t0 - timedelta(hours=2), datetime.combine(week, t0.time()).replace(hour=t.randint(17, 21)) + timedelta(hours=t.randint(0, 30))), **kw))
        return sheets[-1]

    for back in range(4, -1, -1):
        week = W0 - timedelta(weeks=back)
        monday = week - timedelta(days=6)
        for w in workers:
            if w["status"] == "starting" or w["assignment_end"] < monday or w["assignment_start"] > week or (back == 0 and w["id"] in missing):
                continue
            days = week_days(w, monday)
            err = None
            if back == 0 and w["id"] in over:
                days, err = OVER_DAYS[over.index(w["id"])], "hours over limit"
            if back == 0 and w["id"] == 24:
                days = [10, 10, 10, 10, 10, 5, 0]
            if back == 0 and w["id"] == 20:
                days, err = [8, 8, 8, 8, 8, 0, 0], "outside assignment dates"     # claims Monday and Tuesday, before the start
            if back == 0 and w["id"] == 47:
                days, err = [8, 8, 8, 8, 8, 0, 0], "outside assignment dates"     # claims Friday, after the assignment ended
            if not sum(days):
                continue
            ap_name = ops[w["client_id"]]["name"] if w["client_id"] in ops else by_client[w["client_id"]][0]["name"]
            approved = back > 0 or t.random() < 0.6
            row = sheet(w, week, days, seeded_error=err, status="approved" if approved else "submitted", approved_by=ap_name if approved else None, approved_at=None)
            if approved:
                row["approved_at"] = min(t0 - timedelta(hours=1), row["submitted_at"] + timedelta(hours=t.randint(3, 40)))
            if back == 0 and w["id"] in mismatch:
                row["rate"] = round(w["rate"] + [1.5, 2.0, -1.25][mismatch.index(w["id"])], 2)
                row["seeded_error"] = "rate mismatch"
            if back == 0 and w["id"] in dup:     # sent again by email the next day
                again = sheet(w, week, list(days), seeded_error="duplicate", status="submitted", approved_by=None, approved_at=None)
                again["source"], again["submitted_at"] = "email", row["submitted_at"] + timedelta(hours=t.randint(20, 30))
    while len(sheets) > cfg["timesheets"]:   # keep the total at the configured size by trimming the oldest clean week
        sheets.remove(next(x for x in reversed(sheets) if x["week_ending"] == W0 - timedelta(weeks=4)))
    for n, x in enumerate(sorted(sheets, key=lambda x: (x["week_ending"], x["worker_id"], x["submitted_at"])), 1):
        x["id"] = n

    # --- Invoices: one per client per week. The last four weeks come from the timesheets above; older weeks are history.
    sym = {c: REGIONS[c]["symbol"] for c in REGIONS}
    terms = {c["id"]: t.choice(T["payment_days"]) for c in clients}
    slow = {temp_clients["GB"][2]["id"]: range(14, 23), temp_clients["US"][2]["id"]: range(3, 7), temp_clients["GB"][6]["id"]: range(7, 11)}
    disputes = {(temp_clients["GB"][0]["id"], 3): "Client says 6 hours on one shift were not worked. Waiting for the site sign-in sheet.",
                (temp_clients["NL"][0]["id"], 4): "The client's accounts team needs a purchase order number on the invoice before it can be paid."}
    groups = {}
    for x in sheets:
        if x["week_ending"] < W0:
            groups.setdefault((x["client_id"], x["week_ending"]), []).append(x)
    for back in range(5, 23):
        week = W0 - timedelta(weeks=back)
        monday = week - timedelta(days=6)
        covered = {w["client_id"] for w in workers if w["status"] != "starting" and w["assignment_start"] <= week and w["assignment_end"] >= monday}
        for w in workers:
            late = w["client_id"] in slow and w["client_id"] not in covered and w["status"] != "starting"   # the slow payers had people there before too
            if late:
                w = {**w, "assignment_start": monday, "assignment_end": week}
            if late or (w["status"] != "starting" and w["assignment_start"] <= week and w["assignment_end"] >= monday):
                days = week_days(w, monday)
                if sum(days):
                    groups.setdefault((w["client_id"], week), []).append(dict(id=None, worker_id=w["id"], hours=float(sum(days)), charge_rate=w["charge_rate"], unit=w["unit"]))
    invoices = []
    for n, ((cid, week), rows) in enumerate(sorted(groups.items(), key=lambda g: (g[0][1], g[0][0])), 1):
        cl = clients[cid - 1]
        lines = [{"sheet_id": x["id"], "worker": W[x["worker_id"]]["name"], "role": W[x["worker_id"]]["role"], "units": x["hours"], "unit": x["unit"], "rate": x["charge_rate"],
                  "amount": float(money(x["hours"], x["charge_rate"]))} for x in rows]
        issued = week + timedelta(days=2)
        due = issued + timedelta(days=terms[cid])
        back = (W0 - week).days // 7
        inv = dict(id=n, number=f"TT-{issued.year}-{1180 + n:04d}", client_id=cid, week_ending=week, net=float(sum(money(x["hours"], x["charge_rate"]) for x in rows)),
                   currency=sym[cl["country"]], lines=lines, terms_days=terms[cid], issued_on=issued, due_on=due, status="sent", paid_on=None, dispute_note=None,
                   reminders=0, last_reminder_at=None, escalated_at=None)
        if (cid, back) in disputes:
            inv["status"], inv["dispute_note"] = "disputed", disputes[(cid, back)]
        elif cid in slow and back in slow[cid]:
            if due < today - timedelta(days=7):
                inv["reminders"], inv["last_reminder_at"] = min(2, (today - due).days // 14), ago(t.randint(8, 12))
        else:
            paid = due + timedelta(days=t.randint(-6, 8))
            if paid < today:
                inv["status"], inv["paid_on"] = "paid", paid
        invoices.append(inv)
        for x in rows:
            if x["id"]:
                next(s for s in sheets if s["id"] == x["id"])["invoice_id"] = n

    # --- Open temp orders. Every assignment ending soon has some work to move to, except where the reason is the point.
    orders = []

    def order(cl, role_name, start_in, city=None):
        spec = T["roles"][cl["sector"]][role_name]
        pay = round(t.uniform(*spec["pay"][cl["country"]]) * 20) / 20
        orders.append(dict(id=len(orders) + 1, client_id=cl["id"], contact_id=ops[cl["id"]]["id"], owner_id=cl["owner_id"], role=role_name, sector=cl["sector"], city=city or cl["city"],
                           country=cl["country"], unit="hour", pay_rate=pay, charge_rate=round(pay * t.uniform(*T["markup"][cl["country"]]), 2), start_date=today + timedelta(days=start_in),
                           weeks=t.choice([4, 6, 8, 12, 26]), shift=spec["shift"], skills=t.sample(spec["skills"], 3), headcount=t.choice([1, 1, 2, 3, 4]), filled=0, status="open",
                           opened_at=ago(t.randint(1, 12))))

    for wid in (15, 16, 17, 18):
        w = W[wid]
        if w["unit"] != "hour":
            continue
        same = [c for c in temp_clients[w["country"]] if c["sector"] == w["sector"]]
        same = [c for c in same if c["id"] != w["client_id"]] or same
        order(same[0], w["role"], ENDING[wid] + 1)
        order(same[-1], w["role"], ENDING[wid] + t.randint(2, 6))
        order(t.choice(same), t.choice(list(T["roles"][same[0]["sector"]])), ENDING[wid] + t.randint(0, 9))
    for country, n in (("GB", 8), ("US", 3), ("DE", 3), ("NL", 2)):
        for _ in range(n):
            cl = t.choice(temp_clients[country])
            order(cl, t.choice(list(T["roles"][cl["sector"]])), t.randint(1, 21))

    # --- Hiring signals: a static file stands in for live feeds
    signals = []
    fees = {}
    for p in placements:
        fees[p["client_id"]] = fees.get(p["client_id"], 0) + p["fee"]
    quiet = sorted((c for c in clients if c["id"] <= lapsed_n), key=lambda c: -fees.get(c["id"], 0))
    best = [c for co in CITIES for c in [c for c in quiet if c["country"] == co][:4]]   # the presenter opens the top client in a country
    for cl in best + [c for c in quiet if c not in best][::2] + active[::6]:
        s = r.choice(SIGNALS)
        signals.append(dict(client_id=cl["id"], type=s["type"], source=s["source"], seen_on=today - timedelta(days=r.randint(1, 20)),
                            headline=s["headline"].format(company=cl["name"], n=r.randint(3, 9), sector=cl["sector"].lower(), city=r.choice(CITIES[cl["country"]]),
                                                          amt={"GB": "£12m", "US": "$20m"}.get(cl["country"], "€15m"), title=an(r.choice(list(SECTORS[cl["sector"]]))))))

    # --- Busy calendar slots for consultants and client contacts
    busy, taken = [], set()
    for who in [f"user:{u}" for u in cons] + [f"contact:{c}" for c in sorted({s["contact_id"] for s in subs})]:
        for _ in range(12):
            at = (t0 + timedelta(days=r.randint(1, 10))).replace(hour=r.randint(9, 16))
            if (who, at) not in taken:
                taken.add((who, at))
                busy.append(dict(person=who, start_at=at, title="Busy", interview_id=None))

    with Session() as db:
        for model, rows in [(User, users), (Client, clients), (Contact, contacts), (Candidate, cands), (Job, jobs), (Placement, placements), (Submission, subs),
                            (RiskSignal, risks), (Worker, workers), (ComplianceItem, items), (Timesheet, sheets), (Invoice, invoices), (TempOrder, orders),
                            (HiringSignal, signals), (CalendarEvent, busy),
                            (SeedTruth, truth)]:
            for k in range(0, len(rows), 2000):
                db.execute(insert(model), rows[k:k + 2000])
        fix_sequences(db.connection())
        db.add(DemoState(id=1, clock_offset_hours=0))
        db.execute(insert(ConsentRecord), [dict(person_type="candidate", person_id=c["id"], channel="email", basis="consent", granted=True, source="ATS import",
                                                at=c["consent_at"]) for c in cands if c["consent"]])
        db.flush()
        from .modules.m7 import schedule
        for pid in recents:
            schedule(db, db.get(Placement, pid), seeded=True)
        db.add(AuditEvent(actor="Demo loader", actor_type="system", action="demo_loaded", object_type="instance", object_id=0, at=now(),
                          detail=f"Synthetic agency loaded: {len(cands):,} candidates, {len(clients)} clients, {len(placements):,} placements"))
        db.commit()
    save_snapshot()
    if verbose:
        print(f"Loaded {AGENCY['agency']['name']} (synthetic) in {time.perf_counter() - started:.1f}s: {len(cands):,} candidates, {len(clients)} clients, "
              f"{len(placements):,} placements, {len(jobs)} jobs, {len(subs)} submissions, {len(workers)} workers, {len(sheets)} timesheets, {len(invoices)} invoices, {len(orders)} temp orders")


if __name__ == "__main__":
    build()
