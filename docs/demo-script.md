# 20-minute demo script

## Before the call

1. Start the backend and the frontend with the two commands in `README.md`, then open http://127.0.0.1:3100.
2. Open three browser tabs and sign in once in each. The password is `demo1234`.
   - Tab 1: **Owner** (Eleanor)
   - Tab 2: **Consultant** (Daniel)
   - Tab 3: **Compliance** (Ingrid)
   - Tab 4, only for a temp or contract agency: **Finance** (Omar)
3. Press **Reset demo** in any tab, then refresh the other two.
4. Have `docs/sample-cv.docx` ready if you plan to show the CV upload.

Say at the start: "This is a fictional agency. Every person and company is generated, and nothing you see is really sent."

## 0 to 2 min: Owner dashboard (tab 1)

- Point to **Clients silent over 5 days** and **Placements at risk**.
- Open with a question: "Which of these numbers could you tell me today for your own agency?"

## 2 to 7 min: Client pipeline (tab 2)

1. Choose **UK** at the top, then **Client pipeline**.
2. Read one reason aloud. "These are past clients, ranked by what they were worth and who is hiring again."
3. Press **Open** on the first client. Show the past placements and the hiring signal.
4. Under "What if this contact were in", press **Germany**. The email turns into a LinkedIn task.
5. Press **Draft email**. Show the yellow evidence lines next to the draft.
6. Press **Approve and send**. "Nothing goes out until a named person does this."
7. Press **Opt out**, then **Receive reply**. The contact is blocked everywhere.

## 7 to 11 min: Database reactivation (tab 2)

1. Press **All regions**, open **Database reactivation**, then **Audit 10,000 records**. It takes about a second.
2. Explain the four statuses. Expired records can only be deleted.
3. Press **Evidence** on one match, then **Select top 5** and **Draft 5 messages**.
4. Open **Approvals**. Open one message and click **Open the candidate page**. Fill it in as the candidate and confirm.
5. Back in **Approvals**, press **Select all**, then **Approve**.
6. Return to **Database reactivation**, open **Deletion queue** and press **Queue oldest 100**. The consultant cannot approve it.
7. Switch to tab 3, open **Approvals** and approve the deletion as Ingrid.

## 11 to 14 min: Submission packs (tab 2)

1. Open **Submission packs**. The person who confirmed is marked **Reactivated**.
2. Press **Build pack** on **Chloe Fairley**. The other people with call notes mostly have no gaps to show.
3. Click a source tag such as `CV:12`. The line lights up in the CV.
4. Point to the gap: no evidence of REST API design. "If something is missing, it says so. It does not guess."
5. Press **Open PDF** to show the branded version without contact details.
6. Press **Approve and send**. The introduction is logged with date and terms, which protects the fee.

## 14 to 17 min: Client feedback and offers (tab 2)

1. Once the pack is approved, click **Open the client feedback page** in the email and press **I want to interview**. The page does not work before approval, because nothing has been sent yet.
2. Open **Client feedback**. Press **Draft today's nudges**, then approve them together in **Approvals**.
3. Open **Offers and guarantees**, then the first placement. Walk through the dated risk signals.
4. Press **Prepare for a counter-offer**. The points come from what the candidate said on the call.

## 17 to 19 min: Quick tour (tab 2, then tab 3)

- **Job intake and ads**: choose the German email and press **Build the brief**. The ad is blocked until a pay range is added.
- **Candidate screening**: press **Open as a candidate**. The first message says it is an AI assistant.
- **Data clean-up**: duplicates, with the reasons they match.
- **Compliance** (tab 3): the first worker is on assignment with an expired check. Open the second one, who cannot start until every check is signed off.

For a temp or contract agency, swap the quick tour for the temp desk below.

## 19 to 20 min: Close (tab 1)

- **Audit log**: everything you just did is listed, with names.
- **Four-week install**: what happens each week and what the client needs to provide. Say: "Demos run on our cloud. Once you buy, it runs in your own cloud account."

## Temp desk, 5 minutes (for a temp or contract agency)

1. Tab 2, **Timesheets and invoices**. "Last week: 41 people expected, 37 timesheets in, 6 missing, 10 flagged."
2. Read two flags aloud: 62 hours with no signed opt-out, and a pay rate that does not match the assignment. Press **Void duplicate** on a sheet sent twice, and **Use assignment rate** on the rate one.
3. Press **Draft reminders** under Missing timesheets. Show one in **Approvals** and click **Open the worker timesheet page**: the worker fills in the week on a phone.
4. Paste an emailed timesheet into **Timesheet sent by email or text** and press **Read the hours**. Nothing is saved until a person checks it.
5. Scroll to **Margin by assignment**: pay, charge and margin per worker, before employer costs.
6. Tab 2, **Redeployment**. The first card ends within 3 days and has no matches, because a right-to-work check has expired. On the next card, read the reasons on the top match, then press **Draft offer** and **Approve and send**. Click **Open the worker page** and press **Yes, I want it**. Back in Redeployment, press **Confirm assignment**: "Saying yes moves nothing. A consultant confirms."
7. Tab 4 (Finance), **Timesheets and invoices**, **Draft invoices**. Every line is an approved timesheet at the assignment rate. Approve one in **Approvals**.
8. **Credit control**: what clients owe by age. Press **Draft reminders**, then **Escalate** on an account over 60 days. "It never moves money, runs payroll or calculates tax."

## Extras, if there is time or someone asks

These are not in the 20 minutes. Each takes about a minute.

| Show | Where | What to do |
|---|---|---|
| A new CV becomes a submission pack | Tab 2, **Data clean-up**, "Add a candidate from a CV" | Upload `docs/sample-cv.docx`, check the fields, press **Add to the ATS**, then follow the link to build the pack. |
| A missing phone number | Tab 2, **Client pipeline**, open a client | Press **Look up phone number**. The number comes from a mock data provider. |
| A German candidate without consent | Tab 2, **Database reactivation**, choose a job in Germany | Press **Call for consent**. A call task appears on the dashboard, with the page to fill in together. |
| A changed country rule | Tab 3, **Region rules**, press **Change** | Propose a new retention period. In tab 1, the owner approves it in **Approvals**. The old value stays until then. |
| Fairness | Tab 3, **Region rules**, "Check for uneven results" | It takes a few seconds. It shows that people under 30 reach the top 25 less often, and that the minimum-years rule causes it. |
| A missed interview | Tab 2, **Client feedback** | Press **Skip 1 day** until an interview shows **Possible no-show**, then press **No-show** to draft a rebooking link. |

## If they ask

| Question | Answer |
|---|---|
| Is the AI live? | The label at the top says which mode is on. "Offline drafting" means rules and templates write the drafts, not an AI model. |
| Are these time savings real? | The seconds are measured here. The manual times are assumptions. Use your own numbers. |
| Does it connect to our ATS? | The demo uses a mock ATS. We check what your vendor allows before we promise write-back. |
| Is it GDPR compliant? | It is built to support compliance. Your counsel confirms each country's rules, and unconfirmed rules show a warning. |
| Is it fair? | It never scores on name, age or address. The built-in check compares age groups only, on generated data. It does not replace an independent audit. |
| Can it reject candidates? | No. It scores and flags. Closing a conversation needs a signed-in consultant and a written reason. |

## To trigger timers

**Skip 1 day** moves the demo clock forward, so feedback timers, expiry alerts and interviews move on. **Reset demo** puts it back.
