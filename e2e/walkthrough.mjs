// Drives the 20-minute demo script in a real browser, start to finish.
// Usage: node walkthrough.mjs [runs=1] [screenshot folder]
import { mkdirSync } from "node:fs";
import { chromium } from "playwright-core";

const BASE = process.env.DEMO_URL ?? "http://127.0.0.1:3100";
const runs = Number(process.argv[2] ?? 1), shots = process.argv[3];
if (shots) mkdirSync(shots, { recursive: true });
const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL ?? "msedge" });
let failed = 0;

for (let run = 1; run <= runs; run++) {
  const started = Date.now(), problems = [];
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
  const watch = (p) => {
    p.on("pageerror", (e) => problems.push(`page error: ${e.message}`));
    p.on("console", (m) => m.type() === "error" && problems.push(`console: ${m.text()}`));
    p.on("response", (r) => r.status() >= 500 && problems.push(`${r.status()} ${r.url()}`));
    p.setDefaultTimeout(process.env.DEMO_URL ? 60000 : 15000);   // a hosted site over a slow line needs longer
    return p;
  };
  let step = "", k = 0;
  const shot = async (p, name) => shots && run === 1 && p.screenshot({ path: `${shots}/${String(++k).padStart(2, "0")}-${name}.png`, fullPage: true });
  const signIn = async (role) => {
    const p = watch(await context.newPage());
    await p.goto(`${BASE}/login`);
    await p.getByRole("radio", { name: new RegExp(`^${role}`) }).check();
    await p.getByLabel("Password").fill("demo1234");
    await p.getByRole("button", { name: "Sign in" }).click();
    await p.getByRole("heading", { name: /^Good / }).waitFor();
    return p;
  };
  const nav = async (p, label) => p.getByRole("navigation").getByRole("link", { name: new RegExp(`^${label}`) }).click();
  const btn = (p, name) => p.getByRole("button", { name, exact: typeof name === "string" });
  const toast = async (p, re) => p.locator("[aria-live=polite]").getByText(re).last().waitFor();

  try {
    step = "owner dashboard (0 to 2 min)";
    const owner = await signIn("Owner");
    owner.on("dialog", (d) => d.accept());
    await btn(owner, "Reset demo").click();
    await toast(owner, /Demo reset/);
    await owner.getByText("Placements at risk").first().waitFor();
    await shot(owner, "owner-dashboard");

    step = "client pipeline (2 to 7 min)";
    const c = await signIn("Consultant");
    await nav(c, "Client pipeline");
    await btn(c, "UK").click();
    await c.getByRole("button", { name: "Open" }).first().click();
    await c.getByText("Email allowed.").waitFor();
    await c.getByText("What if this contact were in").locator("..").getByRole("button", { name: "Germany" }).click();
    await c.getByText("Germany rules: LinkedIn task").waitFor();
    await shot(c, "pipeline-region-switch");
    await btn(c, "Look up phone number").click();
    await toast(c, /Phone number added/);
    await btn(c, "Draft email").click();
    await btn(c, /Approve and send/).waitFor();
    await shot(c, "pipeline-draft");
    await btn(c, /Approve and send/).click();
    await toast(c, /Sent \(simulated/);
    await btn(c, "Opt out").click();
    await btn(c, "Receive reply").click();
    await c.getByText("Do not contact.").waitFor();
    await shot(c, "pipeline-opt-out");
    await btn(c, "Germany").first().click();
    await c.getByRole("button", { name: "Open" }).first().click();
    await c.getByText("LinkedIn or phone task, not email.").waitFor();
    await btn(c, "All regions").click();

    step = "database reactivation (7 to 11 min)";
    await nav(c, "Database reactivation");
    await btn(c, /^Audit 10,000 records/).click();
    await c.getByText("Dormant candidates for").waitFor();
    await btn(c, "Select top 5").click();
    await c.getByRole("button", { name: "Evidence" }).first().click();
    await shot(c, "reactivation-matches");
    await btn(c, "Draft 5 messages").click();
    await toast(c, /5 messages drafted/);
    await btn(c, "Deletion queue").click();
    await btn(c, "Queue oldest 100").click();
    await c.getByText(/Waiting for someone in the compliance role/).first().waitFor();
    await shot(c, "reactivation-deletion-queue");
    await nav(c, "Approvals");
    await c.getByLabel(/^Select all/).check();
    await c.getByRole("button", { name: /^Reactivation message/ }).first().click();
    await shot(c, "approvals");
    const link = await c.getByRole("link", { name: "Open the candidate page" }).first().getAttribute("href");
    await btn(c, "Approve 5").click();
    await toast(c, /5 approved/);

    step = "consent call for a German candidate";
    await nav(c, "Database reactivation");
    await btn(c, "Germany").click();
    const ask = btn(c, "Call for consent").first();
    const jobs = c.getByLabel("Open job");
    await jobs.waitFor();
    for (let i = 0; i < await jobs.locator("option").count() && !(await ask.isVisible()); i++) { await jobs.selectOption({ index: i }); await c.waitForTimeout(700); }
    await ask.click();
    await toast(c, /Call task added/);
    await btn(c, "All regions").click();
    await nav(c, "Dashboard");
    await c.getByText(/to ask for consent/).waitFor();
    await c.getByRole("link", { name: "Open the candidate page" }).waitFor();
    await shot(c, "consent-call");

    step = "candidate confirmation page";
    const phone = watch(await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage());
    await phone.goto(BASE + link);
    await phone.getByLabel("When could you start?").selectOption("2 weeks");
    await phone.getByLabel("Where are you based?").fill("London");
    await phone.getByRole("checkbox").check();
    await shot(phone, "candidate-page");
    await btn(phone, "Confirm my details").click();
    await phone.getByText(/^Thank you/).waitFor();

    step = "compliance approves the deletion batch";
    const comp = await signIn("Compliance");
    await nav(comp, "Approvals");
    await comp.getByRole("button", { name: /^Anonymise 100/ }).click();
    await btn(comp, /Approve deletion/).click();
    await toast(comp, /100 records anonymised/);

    step = "submission pack (11 to 14 min)";
    await nav(c, "Submission packs");
    await c.getByText("Reactivated").first().waitFor();
    await c.getByRole("listitem").filter({ hasText: "Chloe Fairley" }).getByRole("button", { name: "Build pack" }).click();
    // The gap is flagged in either mode; the AI words it its own way, so match the requirement only.
    await c.getByText(/REST API design/).or(c.locator("textarea").filter({ hasText: /REST API design/ })).or(c.locator('input[value*="REST API design"]')).first().waitFor();
    await c.getByText("What ").first().waitFor();
    await c.getByTitle("Show the source line").first().click();
    await c.getByText("Open the client feedback page").waitFor();
    await shot(c, "submission-pack");
    const dl = c.waitForEvent("download");
    await btn(c, "Word").click();
    if (shots && run === 1) await (await dl).saveAs(`${shots}/pack.docx`); else await dl;
    const fb = await c.getByRole("link", { name: "Open the client feedback page" }).getAttribute("href");
    await btn(c, /Approve and send/).click();
    await toast(c, /Introduction logged/);

    step = "client feedback and booking (14 to 17 min)";
    await phone.goto(BASE + fb);
    await btn(phone, "I want to interview").waitFor();
    await shot(phone, "client-feedback-page");
    await btn(phone, "I want to interview").click();
    await phone.getByText("Great, we will set it up").waitFor();
    await nav(c, "Client feedback");
    await btn(c, /^Draft today/).click();
    await toast(c, /nudges drafted/);
    await shot(c, "client-feedback");
    await nav(c, "Approvals");
    await c.getByRole("button", { name: /^Interview booking link/ }).click();
    const book = await c.getByRole("link", { name: "Open the booking page" }).getAttribute("href");
    await c.getByLabel(/^Select all/).check();
    await btn(c, /^Approve \d+$/).click();
    await toast(c, /\d+ approved/);
    await phone.goto(BASE + book);
    await phone.getByRole("main").getByRole("button").first().click();
    await phone.getByText(/^You are booked for/).waitFor();
    await shot(phone, "booking-page");

    step = "offers and guarantees (14 to 17 min)";
    await nav(c, "Offers and guarantees");
    await c.getByRole("button", { name: "Open" }).first().click();
    await btn(c, "Prepare for a counter-offer").click();
    await c.getByText(/^Talking points/).waitFor();
    await c.getByRole("button", { name: "Draft message" }).first().click();
    await btn(c, /Approve and send/).waitFor();
    await shot(c, "offers");
    await btn(c, /Approve and send/).click();
    await toast(c, /Sent \(simulated/);

    step = "lighter modules (17 to 19 min)";
    await nav(c, "Job intake and ads");
    await btn(c, /^German email/).click();
    await btn(c, "Build the brief").click();
    await c.getByText("This ad cannot be exported yet").waitFor();
    await shot(c, "intake-pay-gate");
    await c.getByLabel("From (€)").fill("58000");
    await c.getByLabel("To (€)").fill("72000");
    await btn(c, "Add pay range").click();
    await btn(c, "Use neutral wording").click();
    await c.getByLabel("Ask for an example of").selectOption({ index: 1 });
    await c.getByText(/Tell me about a recent piece of work/).waitFor();
    await btn(c, "Approve brief").click();
    await btn(c, "Send ad for approval").click();
    await btn(c, /Approve and publish/).click();
    await toast(c, /Published to the mock job board/);
    await phone.goto(`${BASE}/chat/1`);
    await phone.getByLabel("Your name").fill("Sam Rivers");
    await btn(phone, "Start the chat").click();
    for (const a of ["2 weeks notice", "Yes, hybrid in London works for me", "I want to build payment systems with a small and careful team", "I used Python last year to rebuild our billing service from end to end", "About 85,000", "Yes"]) {
      await phone.getByLabel("Your answer").fill(a);
      await btn(phone, "Send").click();
      await phone.getByText(`You: ${a}`, { exact: true }).waitFor();
    }
    await phone.getByText(/that is everything/).waitFor();
    await shot(phone, "candidate-chat");
    await nav(c, "Candidate screening");
    await c.getByText("Ready for review").first().waitFor();
    await shot(c, "screening");
    await btn(c, "Move forward").click();
    await toast(c, /moved forward/);
    await nav(c, "Data clean-up");
    await btn(c, "Select first 10").click();
    await shot(c, "data-clean-up");
    await btn(c, "Propose 10 merges").click();
    await toast(c, /10 merges waiting/);
    step = "candidate from a CV file";
    await c.getByLabel(/^CV file/).setInputFiles(new URL("../docs/sample-cv.docx", import.meta.url).pathname.replace(/^\/([A-Z]:)/, "$1").replaceAll("%20", " "));
    await c.getByText("Check the details, then add the record").waitFor();
    await c.getByLabel(/^Call notes/).fill("Available with 1 month notice.\nHappy with hybrid working in London.");
    await btn(c, "Add to the ATS").click();
    await c.getByText(/created for Robin Ashcombe/).waitFor();
    await shot(c, "cv-upload");
    await c.getByRole("link", { name: "Build a submission pack" }).click();
    await c.getByRole("listitem").filter({ hasText: "Robin Ashcombe" }).getByRole("button", { name: "Build pack" }).click();
    await c.getByText("Copperlane Software").first().waitFor();
    await shot(c, "cv-upload-pack");

    step = "lighter modules (17 to 19 min)";
    await nav(comp, "Compliance");
    await comp.getByText("Already on assignment. Renew this check now.").waitFor();
    await comp.getByRole("button", { name: /\d\/\d/ }).nth(1).click();
    await comp.getByText("Blocked from starting.").waitFor();
    await shot(comp, "compliance");

    step = "owner approves a rule change";
    await nav(comp, "Region rules");
    await btn(comp, "Change keeping candidate data, United Kingdom").click();
    await comp.getByLabel("Months to keep a quiet record").fill("36");
    await btn(comp, "Ask the owner to approve").click();
    await toast(comp, /Sent to the owner/);
    await btn(comp, "Run the check").click();
    await comp.getByText("Reached top 25").waitFor({ timeout: 60000 });
    await shot(comp, "fairness");
    await nav(owner, "Approvals");
    await owner.getByRole("button", { name: /^United Kingdom: keeping candidate data/ }).click();
    await btn(owner, "Approve change").waitFor();
    await shot(owner, "owner-approval");
    await btn(owner, "Approve change").click();
    await toast(owner, /Setting saved/);
    await nav(owner, "Region rules");
    await owner.getByText("36 months").waitFor();

    step = "possible no-show";
    for (let i = 0; i < 4; i++) { await btn(c, /^Skip 1 day/).click(); await c.waitForTimeout(900); }
    await nav(c, "Client feedback");
    await c.getByText("Possible no-show").first().waitFor();
    await btn(c, "No-show").first().click();
    await toast(c, /rebooking link/);
    await nav(owner, "Dashboard");
    await owner.getByText(/AI cost for one placement/).waitFor();

    step = "control screens and install plan (19 to 20 min)";
    for (const [label, name] of [["Audit log", "audit"], ["Region rules", "rules"], ["Time and AI cost", "usage"], ["Roadmap modules", "roadmap"], ["Four-week install", "deployment"]]) {
      await nav(owner, label);
      await owner.getByRole("heading", { level: 1, name: label }).waitFor();
      await owner.waitForTimeout(300);
      await shot(owner, name);
    }
    await btn(owner, "Reset demo").click();
    await toast(owner, /Demo reset/);
    if (problems.length) throw new Error("errors were reported by the browser");
    console.log(`Run ${run}: PASS in ${((Date.now() - started) / 1000).toFixed(1)} s`);
  } catch (e) {
    failed++;
    console.log(`Run ${run}: FAIL at "${step}": ${e.message.split("\n").slice(0, 6).join(" | ")}`);
    if (shots) for (const [i, p] of browser.contexts().flatMap((x) => x.pages()).entries()) await p.screenshot({ path: `${shots}/fail-${i}.png`, fullPage: true }).catch(() => {});
  }
  [...new Set(problems)].forEach((p) => console.log("  ", p));
  await context.close();
}
await browser.close();
process.exit(failed ? 1 : 0);
