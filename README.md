# Recruitment Agency AI Platform: demo

A working demo of the platform described in `source/`. It runs on a fictional agency, Tarnwick Talent, with generated data. No real message, call or job post leaves it.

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

**Reset demo** (top right) restores the clean state. To present, follow `docs/demo-script.md`.

## Online (Vercel)

Live at https://recruitment-agency-ai-demo.vercel.app, on free plans only (Vercel Hobby and Neon free). Two Vercel projects share this repo:

| Project | Folder | Settings it needs |
|---|---|---|
| `recruitment-agency-ai-demo` (website) | `frontend` | `AGENCY_API_URL=https://recruitment-agency-ai-demo-api.vercel.app` |
| `recruitment-agency-ai-demo-api` (API) | `backend` | `DATABASE_URL` (added by the Neon integration), `AGENCY_SECRET` (long random value) |

Both run in Frankfurt (`fra1`), next to the database. The website passes `/api/*` on to the API project, so people only ever use one address.

Deploy from each folder with `vercel deploy --prod`. After a deploy that changes the data model, or to refresh the dates, reload the data on the server (about 20 seconds):

```
curl -X POST https://recruitment-agency-ai-demo-api.vercel.app/api/demo/load -H "x-load-key: <AGENCY_SECRET>"
```

Online, the demo clock and approved rule changes are kept in the database, because Vercel runs several copies of the API at once. Uploaded CVs are limited to 4 MB, because Vercel refuses requests over 4.5 MB.

## AI mode

Without a key, drafts come from the offline drafting engine: rules and templates that use the same inputs, evidence checks and approval steps. No AI model is called.

To use Claude, create `backend/.env` and restart:

```
ANTHROPIC_API_KEY=your-key
```

Set `AGENCY_LLM_MODE=offline` to force offline mode even with a key. Models and prices are in `backend/app/config/agency.json`. If a live call fails, the offline draft is used and flagged on screen.

Live mode has been tested with simulated responses only. Run the walkthrough once with a real key before showing it to anyone.

## Layout

```
backend/app/
  config/      Agency settings, region rules, checklists, word list, chat script
  core/        Approvals, audit, regions, matching, AI service, documents, sign-in
  adapters/    ATS interface, the mock ATS and a mock contact data provider
  modules/     m1 to m9, one file per module, plus the country rule changes and fairness check
  seed.py      Synthetic data generator
frontend/src/  Web app, plus the candidate and client pages
e2e/           Browser run of the whole demo script
docs/          Demo script, product description, acceptance report, sample CV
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
```

The browser run resets the demo.

## Vary the data for a prospect

Edit the `seed` section, agency name or colours in `backend/app/config/agency.json` and restart. The data is rebuilt when a config file changes, or after two days so that dates stay current. Country weights, sectors and job titles are at the top of `backend/app/seed.py`.

## Where this differs from the spec

| Spec | Demo | Why |
|---|---|---|
| PostgreSQL with vector search | SQLite and skill matching | One file, no server on the presenter's laptop, reset in under a second |
| Celery or Temporal | Timers worked out from the demo clock | Nothing runs in the background, and time can be skipped |
| Microsoft or Google sign-in | Three demo accounts | Single sign-on needs a client tenant |
| One-command client deployment | Two commands on one laptop, or the two Vercel projects above | Infrastructure code depends on whose cloud is used, which is still an open question |

## Not built

- Modules M10 to M14, which the spec marks as built during deployment. They are described on the Roadmap screen.
- Real ATS, email, calendar, job board, messaging and contact data connections.
- SMS, WhatsApp and interview reminders. Reminders are listed on screen, not sent.
- CSV import, and reading scanned CVs. Word, text-based PDF and plain text CVs can be uploaded.
- A fairness check on anything except age. Gender and ethnicity are not held. The independent audit some places require is separate.
- Owner approval of templates and scoring rules. Only the retention period and counsel's confirmation can be changed on screen. The rest is edited in config files.
- Screening questions written freely for each job. The chat asks six set questions, filled in with the job's place and the skill the consultant picks.
- Live evaluation of AI output. The tests cover the offline engine and the safety checks around a live model.
- The teaser and walkthrough recordings.
- A security review. The online copy holds invented data only. Do not load real personal data into it, and anyone with the link and the demo password can use it and press Reset.
