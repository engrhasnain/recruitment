# The example agency: Tarnwick Talent

Tarnwick Talent is invented. Every person, company, email address and document in the demo is generated, so the app can be tested and shown without touching real data. Emails use the reserved `.example` domain and phone numbers cannot reach anyone.

The data is built to look like a mid-sized UK-headquartered agency with a permanent desk and a temp and contract desk, working in four countries.

## The agency

| | |
|---|---|
| Head office | London (fictional address) |
| Countries | UK (about half the work), US, Germany, Netherlands |
| Staff | 15: a managing director, 12 consultants, a compliance lead and a finance manager |
| Desks | Permanent (technology, finance, engineering, life sciences, marketing) and temp and contract (industrial and logistics, care, office support, plus day-rate contractors) |
| ATS | A mock ATS that behaves like a real connector; every write-back is logged |

Sign-in accounts (password `demo1234`): Eleanor Marsh (owner), Daniel Okafor (consultant), Ingrid Vos (compliance), Omar Haddad (finance).

## Permanent desk

- 300 clients, 37% of them quiet for more than a year. The clients won back first are those with the most past fees.
- 10,000 candidates, of whom 200 are planted duplicates and 20 are suspicious profiles (the same phone number, or a copied CV under another name).
- About 2,000 past placements with fees at 17.5 to 25%, 60 open jobs, 150 submissions (20 of them unanswered for more than 5 days).
- 25 recent placements, 5 of which show warning signs of dropping out (no resignation date, slower replies, a missed check-in, a moved start date).

## Temp and contract desk

| What | How many | Detail |
|---|---|---|
| Temp clients | 23 | Distribution centres, food and packaging plants, care homes, housing associations and office services. 10 UK, 5 US, 4 Germany, 4 Netherlands |
| Workers | 64 | 40 on assignment, 18 between assignments, 6 about to start. Temps on hourly rates, contractors on day rates, and UK contractors paid through an umbrella company |
| Roles | 12 | Warehouse operative, forklift driver, HGV class 2 driver, production operative, healthcare assistant, support worker, receptionist, administrator, accounts assistant, and three contract roles |
| Open temp orders | 28 | Start dates over the next three weeks, 1 to 4 places each |
| Timesheets | 200 | The last five weeks. Last week is open: some approved, some waiting for the client, 6 missing |
| Invoices | 492 | One per client per week, about five months back. Most are paid; some are 30, 60 and over 90 days overdue; 2 are disputed |

Pay and charge rates are illustrative, not market data. UK warehouse work pays about £12.90 to £13.60 an hour and is charged at about 1.34 to 1.42 times pay. In Germany and the Netherlands the markup is about 1.9 times, because employer costs are higher. Contractors are charged at 1.14 to 1.2 times their day rate. Everything is set in `backend/app/config/temp.json`.

### Planted on purpose, to test the platform

| What | Where it shows |
|---|---|
| 10 timesheet errors in last week: 3 over the 48-hour limit with no opt-out, 3 with the wrong pay rate, 2 sent twice, 2 with hours outside the assignment dates | Timesheets and invoices: all 10 are flagged, with no false alarms |
| One worker at 55 hours with a signed opt-out of the 48-hour week | Not flagged: the rule knows about the opt-out |
| 6 missing timesheets past the Monday 12:00 cut-off | Timesheets and invoices: reminders to workers |
| 3 slow-paying clients and 2 disputes | Credit control: ageing, reminders and escalation |
| 7 assignments ending within 14 days, at 2, 3, 6, 7, 10, 12 and 13 days | Redeployment: alerts at 14, 7 and 3 days, and ranked matches |
| A contractor ending in 2 days with an expired right-to-work check, and a worker between assignments with an expired work permit | Redeployment: never offered work, with the reason shown |
| A care worker in the Netherlands with no suitable open orders | Redeployment: the reason is shown, and an extension can be asked of the client |
| A compliance check expiring at 5, 6, 12, 13, 25 and 28 days | Compliance: 7, 14 and 30-day alerts |

## Rebuilding it

The data is rebuilt from `backend/app/seed.py` and the config files. On a laptop this happens automatically when a config file changes, and every two days so that the dates stay current. Online, it is reloaded with the `/api/demo/load` call in `README.md`; reload it at least once a week, because the "last week" of timesheets moves on with the calendar.

To make the agency look like a prospect, change the name, colours, countries or counts in `backend/app/config/agency.json`, and the roles, rates and clients in `backend/app/config/temp.json`.
