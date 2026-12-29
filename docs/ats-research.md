# ATS research: what recruitment agencies use (UK, US, Germany, Netherlands)

Scope: recruitment agencies with 10 to 150 staff, doing both permanent and temp/contract placements. Our product sits on top of the agency's existing ATS. Research date: 23 Dec 2026.

Note on numbers: no vendor-neutral market-share survey exists for agency ATS in any of the four countries. Where you see a customer count, it is the vendor's own claim. Everything else says "no public figure".

## 1. Short answer

1. **Bullhorn** is the only ATS that is big in all four countries. It has a full read/write REST API and an event feed. Building our own Bullhorn integration costs $5,000 a year through its partner programme, and AI vendors need 2 Bullhorn customers under contract before they can join. Until then, each client can ask Bullhorn for API keys for its own account.
2. Each country also has its own local systems. In the UK these are Vincere, Firefish and Mercury. Germany uses zvoove (which now owns Landwehr and Prosoft). The Netherlands uses Carerix and Mysolution (which owns OTYS) for the front office and Easyflex for temp payroll. The US uses JobDiva, Avionté and Ceipal.
3. The most open APIs belong to Carerix, Firefish, Tracker, Bullhorn (once you have keys) and JobAdder. In all five the agency or partner can get keys and write data back.
4. The hardest to connect are zvoove One and Landwehr L1 (no public API), Vincere (only with a partner agreement) and Manatal and Recruit CRM (top plans only).
5. Plan: build Bullhorn first, Carerix second, and Vincere third if a partner agreement comes through (otherwise Firefish). For the long tail, use a unified ATS API (Kombo, StackOne, Unified.to) rather than building each one ourselves.

## 2. Most-used agency ATS by country

Sizes and strengths come from vendor positioning and review sites (G2/Capterra). They are not market-share data.

**UK**

| ATS (vendor) | Typical agency size | Perm/temp | Notes |
|---|---|---|---|
| Bullhorn | 5 to 1,000+ users | Both | Seen as the industry standard. Bullhorn claims 10,000+ firms worldwide. |
| Vincere / "Access Vincere Evo" (Access Group) | 5 to 100 users | Both | UK-born. Part of Access Group since 2022. Timesheets through Access tools. |
| Firefish | 5 to 50 users | Both, mostly perm | UK-built. Capterra 4.6/5 (291 reviews). Has a timesheet resource in its API. |
| Mercury xRM | 20 to 500 users | Both | Built on Microsoft Dynamics 365. |
| JobAdder | 5 to 50 users | Both | Origin is Australia/NZ. Strong in UK SMEs. |
| Access Recruitment CRM (Access Group) | 100+ users | Both, strong temp | Separate product from Vincere. Has a timesheet portal and pay & bill. |
| Voyager Infinity | 5 to 100 users | Both, strong temp | Online timesheets, plus a "Mid-Office" for invoicing. |
| Tracker | 10 to 200 users | Both | Open API released to all customers in Feb 2026. |

**US**

| ATS (vendor) | Typical agency size | Perm/temp | Notes |
|---|---|---|---|
| Bullhorn | All sizes | Both | Market leader by reputation. 4,500+ of its customers are small firms. |
| JobDiva | 20 to 500+ users | Both, strong contract | IT, healthcare and VMS-heavy staffing. Front and back office. |
| Avionté | 10 to 300 users | Temp-first | Native payroll, billing and timesheets. Light industrial. |
| Ceipal | 10 to 300 users | Both, IT contract | Cheap per seat. Popular in IT staffing. |
| Crelate | 5 to 100 users | Mostly perm/search | Cloud ATS and CRM. |
| Loxo | 1 to 50 users | Mostly perm/search | ATS, CRM and sourcing in one. |
| Recruit CRM | 1 to 50 users | Both | Global SMB tool. |
| TempWorks (extra) | 10 to 300 users | Temp-first | Runs payroll in-house. Worth adding if temp-heavy US clients come up. |

**Germany**

| ATS (vendor) | Typical agency size | Perm/temp | Notes |
|---|---|---|---|
| zvoove (zvoove One, zvoove Recruit) | 10 to 500 staff | Temp (Zeitarbeit) first | Bought Landwehr and Prosoft. Covers payroll, scheduling, DMS and the work app. |
| Landwehr L1 (now part of zvoove) | 10 to 500 staff | Temp first | Windows software that covers sales through payroll prep and invoicing. Has a migration path to zvoove One. |
| Bullhorn | 10 to 150 users | Both, perm-led | Present in Germany and has a German site. Got Connexys in 2018. Starter costs €85/user/month (per a comparison site). |
| coveto | 5 to 100 users | Perm (Personalvermittlung) | German cloud ATS. Has a REST API. |
| Vincere, JobAdder, Manatal | Small | Mostly perm | Show up in German comparison lists. Smaller share. |

**Netherlands**

| ATS (vendor) | Typical agency size | Perm/temp | Notes |
|---|---|---|---|
| Bullhorn (incl. Connexys) | 10 to 1,000+ users | Both | Claims 300+ Dutch customers. |
| Carerix | 10 to 300 users | Both (werving, uitzenden, detachering) | Strong in recruitment and candidate management. |
| Mysolution | 10 to 500 users | Both, strong flex | Runs on Salesforce. Adds hours, invoicing and payroll. |
| OTYS (owned by Mysolution since 2020) | 5 to 100 users | Mostly perm | Cloud ATS. Has the OWS API. |
| Easyflex | 5 to 300 staff | Temp first | Back office for collective-agreement (CAO) payroll, plus planning and invoicing. Often runs next to Carerix or Bullhorn. |

## 3. API and integration comparison

"Write" means create or update candidates, notes and placements. "Events" means webhooks or an event feed.

| ATS | Public REST API | Access route / cost | Write | Events | Temp / back-office | Price signal |
|---|---|---|---|---|---|---|
| **Bullhorn** | Yes (REST, JSON) | Client gets keys through a support ticket. A vendor product needs the partner programme: $5k/yr (sandbox and 200k calls/month), $1–4k one-off build check, 15% revenue share after 14 mutual customers. AI vendors need 2 Bullhorn customers under contract first. | Yes (PUT/POST on all entities) | Yes, event subscriptions (pulled on a schedule, not pushed) | Placements, timesheets, pay/bill through Bullhorn Back Office and partners | Starter $99, Core $165 per user/month (UK £80 / £120). Pro and Max by quote. |
| **Vincere** | Yes (REST v2, OAuth) | Only for vendors with a Vincere partner agreement. Keys are issued per client through support. | Yes (per third-party connectors) | Yes, webhooks | Timesheets through Access tools | From £69/user/month |
| **JobAdder** | Yes (REST v2, OAuth2) | Free developer account, but JobAdder must approve the app in writing | Yes | Yes, webhooks (about 41 event types) | Placements, invoice events | No public price (one quote: €124/user/month) |
| **Firefish** | Yes (Public API, OAuth2) | API terms only. The client switches on scopes in its own settings. Firefish tests the app. | Yes (candidates, contacts, companies, placement details) | No public figure | Timesheets resource | No public price |
| **Mercury xRM** | Through the Dynamics 365 / Dataverse Web API | Client's own Microsoft tenant. Confirm with Mercury. | Yes (Dataverse) | Dataverse webhooks/plug-ins (platform feature) | Partners for pay & bill | No public price |
| **Access Recruitment CRM** | No public docs found | Through Access Group | No public figure | No public figure | Timesheet portal. Pay & bill link only sends data one way. | No public price |
| **Voyager Infinity** | No public docs found | Ask the vendor | No public figure | No public figure | Timesheets and Mid-Office | No public price |
| **Tracker** | Yes (REST, Swagger, region-based) | Open to all Tracker customers since Feb 2026 | Yes (lead to invoice) | Yes, webhooks | Payroll and back-office integrations | No public price |
| **Recruit CRM** | Yes (REST) | Business plan or higher | Yes (POST/PUT) | No public webhook contract | Basic | No public figure |
| **Loxo** | Yes (REST, ReadMe docs) | Paid API feature. Admin creates the key. | Yes | Yes (10 object types) | No | From $149/user/month |
| **Crelate** | Yes (REST v3, OpenAPI) | API key, self-serve | Yes | Webhooks only on higher plans or as a paid add-on | No | From $85/user/month |
| **JobDiva** | Yes (Swagger 2.0) | API user with a client ID. Partner status unclear. | Yes | None in the specs. Must poll. | Strong contract and VMS. Back office. | No public price |
| **Avionté** | Yes (Front and Back Office APIs) | Paid "Certified Integration" or client package | Yes | Yes. Event-based, and keys that poll can be suspended. | Native payroll, billing, timesheets | No public price |
| **Ceipal** | Yes (ATS v2) | Keys through account rep | Partial (applicants, submissions) | No public figure | Workforce module | About $10–25/user/month (aggregators) |
| **Manatal** | Yes (Open API v3) | Enterprise Plus plan only. Support turns it on. | Partial (API "work in progress") | No public figure | No | About $35/user/month for the entry plan |
| **zvoove** | zvoove Recruit: API keys for applicant/job feeds only. zvoove One: no public API. | Through zvoove or certified partners | Limited (applicants and jobs) | No public figure | Full payroll, scheduling, DMS | No public price |
| **Landwehr L1** | No public API | Ask Landwehr or zvoove | No public figure | No public figure | Payroll prep, invoicing | No public price |
| **coveto** | Yes (REST, X-API-Key) | Client creates the key in settings | Yes (per connectors) | No public figure | No | No public figure |
| **Carerix** | Yes (GraphQL v1, OIDC) | Client creates an API client in "Identity Access" (self-serve) | Yes (mutations) | Yes, webhooks API (api.carerix.io/webhooks/v1) | Uitzenden and detachering | No public price |
| **Mysolution** | Salesforce APIs plus MSR APIs (Swagger) | Client creates a Salesforce "connected app" | Yes (Salesforce REST) | Salesforce platform events (confirm) | Hours, invoicing, payroll | No public price |
| **OTYS** | Yes (OWS API) | Through OTYS / Mysolution | Yes (per connectors) | Listed, unconfirmed | No | No public price |
| **Easyflex** | Yes (EF2GO REST) | Bearer key created in Admin. 3-month grant through koppelingen@easyflex.nl. | Yes (some fields) | No public figure | CAO payroll, hours, invoicing | No public price |

## 4. Recommendation

**Build real connections for these three, in this order:**

1. **Bullhorn: build first.** It is the only system with real reach in the UK, US, Netherlands and Germany. Its API is the most complete: every entity can be read and written, including candidates, notes, placements and timesheets, plus an event feed. The catch is the partner programme: $5k/yr, a 15% revenue share later, and an AI vendor needs 2 Bullhorn customers under contract before joining. So for the first 1–2 clients, run as a private integration using the client's own API keys (the client asks Bullhorn through a support ticket). Join the partner programme once we have 2 paying Bullhorn clients.
2. **Carerix: build second.** It is the strongest pick for the Netherlands and covers perm, temp and detachering. Its API is the most open in this list. The agency makes its own API client in settings, the GraphQL API supports writes, and there is a webhooks API. No partner fee was found. Plan an Easyflex connector next to it for Dutch temp payroll.
3. **Vincere: build third, but only if a partner agreement is signed.** It is a big UK system for agencies of our size. Without an agreement, Vincere will not issue keys, so start that talk now. If it stalls, build **Firefish** instead. Firefish is UK-only, but its API is open, and the agency switches on write scopes itself.

**Do not build yet:** zvoove and Landwehr. They lead the German temp market, but they have no open API. Ask zvoove about its partner route now, because there is no other way into the German temp market. Cover JobDiva, Avionté, Ceipal, JobAdder, OTYS, coveto, Loxo, Crelate and Recruit CRM through a unified ATS API (Kombo, StackOne, Unified.to or Merge). These cover many of these systems, but they write back less than they read, so test the writes before promising them.

**For the Friday demo:** keep our own adapter interface and fake data. Bullhorn's sandbox comes only with the partner fee, so do not depend on it for the demo.

## 5. Sources (accessed 2026-12-23)

- https://uk.cyberclick.net/digital-growth-playbook/best-crm-for-recruitment-agencies-uk-market-guide
- https://www.firefishsoftware.com/campaigns/best-recruitment-crms-5-vincere-alternatives
- https://www.bullhorn.com/uk/why-bullhorn/
- https://www.bullhorn.com/blog/applicant-tracking-system-usage-report/
- https://www.bullhorn.com/bullhorn-api-access-faqs/
- https://www.bullhorn.com/bullhorn-partner-program-faqs/
- https://www.bullhorn.com/partner-program-guide/
- https://www.bullhorn.com/small-agency-software/pricing/
- https://www.bullhorn.com/uk/small-agency-software/pricing/
- https://bullhorn.github.io/rest-api-docs
- https://bullhorn.github.io/Getting-Started-with-REST
- https://bullhorn.github.io/REST-API-Event-Subscriptions/
- https://www.bullhorn.com/nl/recruitment-software-nederland/
- https://www.bullhorn.com/blog/connecting-global-markets-connexys-bullhorns-first-european-acquisition/
- https://help.vincere.io/en/articles/11959078-what-are-the-requirements-and-policies-for-generating-api-keys-with-vincere
- https://help.vincere.io/en/articles/9618701-all-about-api-key-in-vincere
- https://nango.dev/docs/api-integrations/vincere
- https://zapier.com/apps/vincere/integrations/webhook
- https://theaccessgroup.com/en-gb/products/vincere
- https://www.capterra.com/p/152350/Vincere/pricing/
- https://jobadderapi.zendesk.com/hc/en-us/articles/360022511513-Webhooks
- https://jobadder.com/gb/api-terms/
- https://100hires.com/jobadder-pricing.html
- https://developer.firefishsoftware.com/view/metadata/2sA2xcaEyw
- https://www.firefishsoftware.com/api-terms
- https://tray.ai/connectors/firefish-integrations/
- https://www.capterra.co.uk/software/134452/mercury-xrm
- https://learn.microsoft.com/en-us/dynamics365/human-resources/hr-admin-integration-ats-api-introduction
- https://www.theaccessgroup.com/en-gb/recruitment/software/online-timesheets/
- https://help-accessrecruitmentcrm.theaccessgroup.com/en/articles/12943325-pay-and-bill-integration-can-timesheet-status-be-updated-to-paid
- https://www.voyagersoftware.com/temporary-recruitment-software
- https://www.tracker-rms.com/press-releases/tracker-open-api-recruitment-agencies-control/
- https://academy.tracker-rms.com/Home/Lesson/1272
- https://help.recruitcrm.io/en/articles/4411980-recruit-crm-api-documentation
- https://100hires.com/recruitcrm-api.html
- https://help.loxo.co/en/articles/446640-loxo-s-open-api
- https://100hires.com/loxo-api.html
- https://www.usecarly.com/blog/crelate-api/
- https://www.capterra.com/p/133064/Crelate-Talent/pricing/
- https://100hires.com/jobdiva-api.html
- https://developer.avionte.com/
- https://developer.avionte.com/docs/step-1-get-access-to-avionte-apis
- https://developer.ceipal.com/ceipal-ats-v2/ceipal-ats-v2-api-reference
- https://www.capterra.com/compare/76635-226634/Avionte-for-Staffing-Firms-vs-CEIPAL-ATS
- https://support.manatal.com/docs/open-api
- https://developers.manatal.com
- https://docs.kombo.dev/ats/connectors/zvooverecruit.md
- https://www.ki-syndikat.de/tools/zvoove/
- https://hackceleration.com/de/labs/vergleich/software-zeitarbeitsfirmen
- https://www.datakontext.com/media/pdf/30/8c/9b/Software-Zeitarbeit7kcfVch70tD9d.pdf
- https://unified.to/integrations/coveto
- https://docs.kombo.dev/ats/connectors/covetorest.md
- https://docs.carerix.io/graphql/welcome
- https://www.pkgstats.com/pkg:cx-webhooks
- https://www.mysolution.com/en/software/staffing-agency
- https://www.mysolution.com/en/feature-kennisbank/mysolution-msr-api-documentation-updated
- https://help.recruitrobin.com/nl/articles/8459365-hoe-koppel-ik-mysolution
- https://mysolution.com/en/blog/mysolution-strengthens-its-position-with-acquisition-of-otys
- https://unified.to/integrations/otys
- https://hackceleration.com/nl/labs/beste/software-uitzendbureau
- https://www.easyflex.net/dataservice/docs/Frontoffice%20%28EF2GO%29/Documentatie%20Frontoffice%20%28EF2GO%29%20API/
- https://www.getknit.dev/blog/a-detailed-evaluation-of-kombo-as-a-unified-hr-api-platform
