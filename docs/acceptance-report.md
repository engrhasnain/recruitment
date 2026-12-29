# Acceptance report

Run on 23 December 2026, 23:10, on synthetic data, using the offline drafting engine. Suite result: PASS (99 tests).

| Module | Criterion from the spec | Measured |
|---|---|---|
| Core | Audit log cannot be edited from the application | Update and delete both refused by the database |
| Core | Check for uneven outcomes runs and is logged (age bands only, no gender or ethnicity is held) | 60 jobs in 3.0 s. Flagged for review: Under 30 |
| Core | Demo resets from one button | 1.28 s |
| Core | If the AI call fails, a clear message is shown and nothing disappears | Template draft kept in the queue with a warning |
| Core | Name, date of birth, address and contact details never reach scoring | Score unchanged when they change |
| Core | Region switch changes behaviour: a German contact gets a LinkedIn task instead of an email | Confirmed, no email created |
| Core | The owner approves settings | Rule unchanged until the owner approved it, then used by the next audit |
| Demo | The 20-minute script runs without errors three times in a row | 3 of 3 at API level |
| M1 | Every draft contains a verifiable fact and shows its source | 15 of 15 drafts |
| M1 | Ranked top 50 lapsed clients from 2,000 placements in under 60 seconds, each with a reason | 0.10 s, 50 of 50 with a reason |
| M1 | Unsubscribe reply suppresses the contact in every sequence within one minute | 0.03 s, waiting drafts withdrawn |
| M1 | Zero messages sent without a recorded approval | Blocked in the approval code and by a database constraint |
| M10 | 200 synthetic timesheets, 10 seeded errors: at least 9 flagged with a reason | 10 of 10 flagged, 0 false alarms |
| M10 | Credit control: ageing buckets, reminder drafts, escalation list | 18 overdue invoices, 12 reminder drafts, 2 disputes held |
| M10 | Finance approves every invoice send and every escalation | Consultant decisions refused; finance approval required and recorded |
| M10 | Invoice totals match the assignment rates exactly | 10 of 10 invoice drafts, to the cent; flagged sheets held back |
| M10 | No code path initiates a payment, payroll submission or tax calculation | Route allow-list and source scan; payroll is a file export |
| M11 | A ranked list of at least 3 matches, or the reason none exist | 25 of 25 workers |
| M11 | Alerts at 14, 7 and 3 days before an assignment ends | 7 alerts on day one, more as dates move |
| M11 | Offers and extensions go through approval; the worker accepts in one click; a consultant confirms | Accepting changes nothing until confirmed; ATS write logged |
| M11 | Workers with expired compliance never appear in a match list | 2 blocked workers excluded; send re-checked |
| M2 | 10,000 records audited in under 10 minutes, every record has a status and a reason | 2.3 s, 10,000 of 10,000 |
| M2 | A candidate's page update appears in the ATS within one minute | 0.02 s |
| M2 | Audit report exports as PDF and CSV | Both exported, CSV holds 10,000 records |
| M2 | Campaign cannot send to Expired records or without consent where consent is required | 40 of 40 blocked when drafting, and checked again at sending |
| M2 | No written message without consent in Germany or the Netherlands | Blocked, and a phone call task is offered instead |
| M3 | 100 percent of summary claims traceable to a source line | 145 of 145 claims |
| M3 | A CV file becomes a branded pack | Word CV read, 4 of 4 essential skills traced, contact details removed |
| M3 | Draft pack produced in under 30 seconds | Slowest of 21 packs: 0.04 s |
| M3 | Word and PDF match the template on 20 varied CVs | 20 of 20 exported, contact details removed, no blank or overflowing pages |
| M4 | At least 90 percent of seeded biased phrases flagged in 20 ads | 60 of 60. These phrases are on the configured word list; wording outside the list is not caught |
| M4 | Brief produced in under 20 seconds | 0.07 s |
| M4 | Export blocked when a required pay range is missing | German brief blocked until a range was added |
| M5 | AI disclosure in the first message in every configured language | English, German, Dutch |
| M5 | First reply in under 10 seconds on 95 percent of messages | Slowest of 18: 15 ms |
| M5 | No code path sets a rejected status automatically | Worst possible answers go to the review list, and closing needs a signed-in consultant and a reason |
| M5 | Transcript and score evidence stored and visible | 6 of 6 answers scored with the candidate's own words |
| M6 | A booking creates calendar events for everyone with no double-booking in 50 cases | 50 bookings, 150 calendar entries, 0 clashes |
| M6 | A feedback click updates the ATS status within one minute | 0.10 s |
| M6 | Every submission past the threshold without a reply is on the at-risk list | 20 of 20 |
| M7 | Each risk alert lists at least one observable signal with its date | 5 of 5 alerts |
| M7 | Guarantee dashboard lists every active placement with days left and a 14-day flag | 25 of 25 listed, 3 flagged |
| M7 | Touchpoint schedule created within 5 seconds of an accepted offer | 0.07 s, 9 touchpoints |
| M8 | 90 percent of suggested merges correct, 85 percent of seeded duplicates found | 100% correct, 90% found |
| M8 | An email to a known contact is logged within two minutes | 0.02 s, simulated email |
| M8 | No merge without a recorded approval | Confirmed |
| M9 | Checklist generated in under 5 seconds for every worker type and country | 9 combinations, slowest 0.04 s |
| M9 | Expiry alerts fire at the configured intervals in a time-shifted test | 30, 14, 7 days and expired |
| M9 | Ready-to-start gate blocks an incomplete placement | Blocked, then released after every sign-off |
