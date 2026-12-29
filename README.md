# Recruitment Agency AI Platform: demo

A working demo of the platform described in `source/`. It runs on a fictional agency, Tarnwick Talent, with generated data. No real message, call or job post leaves it.

Built: M1 to M11 (11 of the 14 modules), including the temp desk: timesheets, invoicing and credit control (M10) and temp redeployment (M11). The example agency is described in `docs/example-agency.md`. Demos and trial builds run on our cloud with invented data; a client who buys gets their own instance in their own cloud account, installed in four weeks (six for a larger agency or a second ATS).

## Start

Needs [uv](https://docs.astral.sh/uv/) and Node.js 20 or later.

Terminal 1, the FastAPI backend:

```
cd backend
uv sync
uv run uvicorn app.main:app --port 8100
```

Terminal 2, the React (Next.js) frontend:

```
cd frontend
npm install
npm run build
npm start
```

Open http://127.0.0.1:3100. While changing code, use `npm run dev` instead of the last two commands, and add `--reload` to the backend command.

| Role | Email | Password |
|---|---|---|
| Owner | eleanor@tarnwick.example | demo1234 |
| Consultant | daniel@tarnwick.example | demo1234 |
| Compliance | ingrid@tarnwick.example | demo1234 |
| Finance | omar@tarnwick.example | demo1234 |

**Reset demo** (top right) restores the clean state. To present, follow `docs/demo-script.md`.

## Online (Vercel)

Live at https://recruitment-agency-ai-demo.vercel.app, on free plans only (Vercel Hobby and Neon free). Two Vercel projects share this repo:

| Project | Folder | Settings it needs |
|---|---|---|
| `recruitment-agency-ai-demo` (website) | `frontend` | `AGENCY_API_URL=https://recruitment-agency-ai-demo-api.vercel.app` |
| `recruitment-agency-ai-demo-api` (API) | `backend` | `DATABASE_URL` (added by the Neon integration), `AGENCY_SECRET` (long random value) |

Both run in Frankfurt (`fra1`), next to the database. The website passes `/api/*` on to the API project, so people only ever use one address.

Deploy from each folder with `vercel deploy --prod`. After a deploy that changes the data model, or to refresh the dates, reload the data on the server (about 20 seconds). Reload it at least once a week and on the morning of a demo: the temp desk's "last week" of timesheets moves with the calendar.

```
curl -X POST https://recruitment-agency-ai-demo-api.vercel.app/api/demo/load -H "x-load-key: <AGENCY_SECRET>"
```

Online, the demo clock and approved rule changes are kept in the database, because Vercel runs several copies of the API at once. Uploaded CVs are limited to 4 MB, because Vercel refuses requests over 4.5 MB.

## AI mode

There are three ways to produce drafts. Every way uses the same inputs, evidence checks and approval steps.

| Setting | What writes the drafts | Cost |
|---|---|---|
| No key | The offline drafting engine: rules and templates. No AI model is called. | Free |
| `FREE_LLM_API_KEY` | A free model on Groq (`openai/gpt-oss-120b`). Use this for everyday demos. | Free |
| `ANTHROPIC_API_KEY` | Claude. Use this for a hot lead. | Paid per call |

**Free model (Groq).** Sign up at https://console.groq.com (no card needed) and create a key under API Keys. The free plan allows about 30 requests a minute, 1,000 a day and 8,000 tokens a minute on this model. Groq has cut these limits during 2026, and its docs now list 10 requests a minute and 100 a day as a base, so check your own limits at https://console.groq.com/settings/limits. One run through the demo makes about 20 to 30 calls. Free plans may keep or use what is sent to them. Only put fake data through a free model, never a client's real data.

Any other OpenAI-compatible provider works too. Change `FREE_LLM_BASE_URL` and `FREE_LLM_MODEL`. For example, Google Gemini uses `https://generativelanguage.googleapis.com/v1beta/openai` with `gemini-3.5-flash-lite`, and you get a key at https://aistudio.google.com/apikey. On Gemini's free plan Google may use prompts to improve its products. Its terms also allow only the paid plan for apps used by people in the UK or EU.

Create `backend/.env` with the lines you need, then restart the backend:

```
# Free model, for everyday demos
FREE_LLM_API_KEY=gsk_your-groq-key
# Optional, these are the defaults
FREE_LLM_BASE_URL=https://api.groq.com/openai/v1
FREE_LLM_MODEL=openai/gpt-oss-120b

# Claude, for a hot lead (paid)
ANTHROPIC_API_KEY=your-anthropic-key

# Optional: claude | free | offline. With no setting, Claude is used if its key is set, then the free model, then offline.
AGENCY_LLM_PROVIDER=free
```

If both keys are set, `AGENCY_LLM_PROVIDER=free` keeps a demo on the free model, and `AGENCY_LLM_PROVIDER=claude` switches it to Claude. `AGENCY_LLM_MODE=offline` forces offline mode even when a key is set. Claude models and prices are in `backend/app/config/agency.json`. Free models are not listed there, so they are recorded at a cost of 0. `/api/health` shows which provider is active.

If a live call fails, the offline draft is used and flagged on screen. A call fails when it is rate limited, times out, returns a server error or invalid JSON, or makes a claim the evidence checks reject.

**Online.** To set the same values on the API project, run these from `backend/`. Each command asks for the value. Then redeploy.

```
vercel link --project recruitment-agency-ai-demo-api
vercel env add FREE_LLM_API_KEY production
vercel env add AGENCY_LLM_PROVIDER production
vercel env add ANTHROPIC_API_KEY production
vercel deploy --prod
```

Skip `ANTHROPIC_API_KEY` until a hot lead needs Claude. To go back to the free model, run `vercel env rm ANTHROPIC_API_KEY production`, or set `AGENCY_LLM_PROVIDER` to `free`, then redeploy.

Live mode has been tested with simulated responses only. Run the walkthrough once with a real key before showing it to anyone.

## Layout

```
backend/app/
  config/      Agency settings, region rules, checklists, word list, chat script
  core/        Approvals, audit, regions, matching, AI service, documents, sign-in
  adapters/    ATS interface, the mock ATS and a mock contact data provider
  modules/     m1 to m11, one file per module, plus the country rule changes and fairness check
  seed.py      Synthetic data generator
frontend/src/  Web app, plus the candidate, client and worker pages (/c, /f, /b, /w, /o, /ts)
e2e/           Browser run of the whole demo script
docs/          Demo script, product description, example agency, ATS research, acceptance report, sample CV
```

Rules that matter when changing code:

- Outbound messages go through `core/approvals.py`. The database refuses one without an approval.
- Modules never call an ATS or a model directly. They use `adapters/ats.py` and `core/llm.py`.
- Country rules belong in `config/regions.json`, not in code. Changes the owner approves on screen are stored in the database and applied on top. **Reset demo** clears them.
- Change a prompt in `core/prompts.py` and raise its version. The audit log records it.

## Check it

```
cd backend && uv run pytest          # acceptance tests, rewrites docs/acceptance-report.md
cd e2e && npm ci && node walkthrough.mjs 3   # full script in Microsoft Edge, three times (demo must be running)
node tempdesk.mjs                            # the temp desk: timesheets, invoices, credit control, redeployment
```

The browser run resets the demo.

## Vary the data for a prospect

Edit the `seed` section, agency name or colours in `backend/app/config/agency.json` and restart. The data is rebuilt when a config file changes, or after two days so that dates stay current. Country weights, sectors and job titles are at the top of `backend/app/seed.py`. Temp roles, pay bands, markups, temp clients, timesheet cut-off and reminder steps are in `backend/app/config/temp.json`.

## Where this differs from the spec

| Spec | Demo | Why |
|---|---|---|
| PostgreSQL with vector search | SQLite and skill matching | One file, no server on the presenter's laptop, reset in under a second |
| Celery or Temporal | Timers worked out from the demo clock | Nothing runs in the background, and time can be skipped |
| Microsoft or Google sign-in | Four demo accounts | Single sign-on needs a client tenant |
| One-command client deployment | Two commands on one laptop, or the two Vercel projects above | Infrastructure code depends on whose cloud is used, which is still an open question |

## Not built

- Modules M12 to M14 (fee protection, GDPR requests, fraud flags), which the spec marks as built during deployment. They are described on the Roadmap screen.
- Reading timesheet photos. Timesheets come in through the worker page, or as pasted email or text that is read and then checked by a person.
- Posting invoices into an accounting system. Invoices are drafted, approved by finance and exported as CSV; the accounting system adds tax.
- Real ATS, email, calendar, job board, messaging and contact data connections.
- SMS, WhatsApp and interview reminders. Reminders are listed on screen, not sent.
- CSV import, and reading scanned CVs. Word, text-based PDF and plain text CVs can be uploaded.
- A fairness check on anything except age. Gender and ethnicity are not held. The independent audit some places require is separate.
- Owner approval of templates and scoring rules. Only the retention period and counsel's confirmation can be changed on screen. The rest is edited in config files.
- Screening questions written freely for each job. The chat asks six set questions, filled in with the job's place and the skill the consultant picks.
- Live evaluation of AI output. The tests cover the offline engine and the safety checks around a live model.
- The teaser and walkthrough recordings.
- A security review. The online copy holds invented data only. Do not load real personal data into it, and anyone with the link and the demo password can use it and press Reset.
