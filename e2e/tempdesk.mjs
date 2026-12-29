// Drives the temp desk in a real browser: timesheet checks, invoices, credit control, redeployment
// and the three one-click pages. Usage: node tempdesk.mjs [screenshot folder]
import { mkdirSync } from "node:fs";
import { chromium } from "playwright-core";

const BASE = process.env.DEMO_URL ?? "http://127.0.0.1:3100";
const shots = process.argv[2];
if (shots) mkdirSync(shots, { recursive: true });
const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL ?? "msedge" });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
const problems = [];
let k = 0, step = "";
const watch = (p) => {
  p.on("pageerror", (e) => problems.push(`page error: ${e.message}`));
  p.on("console", (m) => m.type() === "error" && problems.push(`console: ${m.text()}`));
  p.on("response", (r) => r.status() >= 500 && problems.push(`${r.status()} ${r.url()}`));
  p.on("dialog", (d) => d.accept());
  p.setDefaultTimeout(process.env.DEMO_URL ? 60000 : 15000);
  return p;
};
const shot = async (p, name) => shots && p.screenshot({ path: `${shots}/${String(++k).padStart(2, "0")}-${name}.png`, fullPage: true });
const signIn = async (role) => {
  const p = watch(await context.newPage());
  await p.goto(`${BASE}/login`);
  await p.getByRole("radio", { name: new RegExp(`^${role}`) }).check();
  await p.getByLabel("Password").fill("demo1234");
  await p.getByRole("button", { name: "Sign in" }).click();
  await p.getByRole("heading", { name: /^Good / }).waitFor();
  return p;
};
const nav = (p, label) => p.getByRole("navigation").getByRole("link", { name: new RegExp(`^${label}`) }).click();
const btn = (p, name) => p.getByRole("button", { name, exact: typeof name === "string" });
const toast = (p, re) => p.locator("[aria-live=polite]").getByText(re).last().waitFor();
const started = Date.now();

try {
  step = "reset";
  const con = await signIn("Consultant");
  await btn(con, "Reset demo").click();
  await toast(con, /Demo reset/);

  step = "timesheet checks";
  await nav(con, "Timesheets and invoices");
  await con.getByRole("heading", { name: /^Checks: 10 timesheets/ }).waitFor();
  await shot(con, "timesheets-week");
  await btn(con, "Void duplicate").first().click();
  await toast(con, /Duplicate voided/);
  await btn(con, "Use assignment rate").first().click();
  await toast(con, /assignment rate/);
  await con.getByRole("heading", { name: /^Checks: 8 timesheets/ }).waitFor();

  step = "chase missing and pasted timesheet";
  await btn(con, "Draft reminders").click();
  await con.getByText(/reminders to workers are waiting in/i).waitFor();
  const worker = (await con.locator("table").last().locator("tbody tr td:nth-child(2)").first().textContent()).trim();
  await con.getByLabel("Paste the message").fill(`Hi, my hours for w/e 20/12/2026: Mon 8, Tue 8, Wed 7.5, Thu 8, Fri 6. Thanks, ${worker}`);
  await btn(con, "Read the hours").click();
  await con.getByText(/^Read by .+\(timesheet_extract/).waitFor();   // offline engine or the AI model
  await shot(con, "pasted-timesheet");

  step = "redeployment offer";
  await nav(con, "Redeployment");
  await con.getByRole("heading", { name: "Redeployment" }).waitFor();
  await shot(con, "redeployment");
  await btn(con, "Draft offer").first().click();
  await btn(con, "Approve and send").click();
  await con.getByText("Sent, waiting for an answer").first().waitFor();
  const link = await con.getByRole("link", { name: "Open the worker page" }).first().getAttribute("href");

  step = "worker accepts";
  const pub = watch(await context.newPage());
  await pub.goto(`${BASE}${link}`);
  await pub.getByRole("heading", { name: /here is your next assignment/ }).waitFor();
  await shot(pub, "offer-page");
  await btn(pub, "Yes, I want it").click();
  await pub.getByRole("heading", { name: "Thank you, that is a yes" }).waitFor();

  step = "consultant confirms";
  await con.reload();
  await btn(con, "Confirm assignment").first().click();
  await toast(con, /confirmed for the new assignment/);

  step = "finance invoices";
  const fin = await signIn("Finance");
  await nav(fin, "Timesheets and invoices");
  await btn(fin, "Draft invoices").click();
  await fin.getByText(/invoice drafts are waiting in/i).waitFor();
  await nav(fin, "Approvals");
  await fin.getByText(/^Invoice TT-/).first().click();
  await btn(fin, "Approve and send").click();
  await toast(fin, /Sent|approved/i);
  await shot(fin, "finance-approvals");

  step = "credit control";
  await nav(fin, "Timesheets and invoices");
  await fin.getByRole("tab", { name: "Credit control" }).click();
  await fin.getByRole("heading", { name: "What clients owe, by age" }).waitFor();
  await btn(fin, "Draft reminders").click();
  await fin.getByText(/payment reminders are waiting in/i).waitFor();
  await btn(fin, "Escalate").first().click();
  await btn(fin, "Approve and send").click();
  await shot(fin, "credit-control");

  step = "client approval page";
  const ts = await (await fetch(`${BASE.replace("3100", "8100")}/api/health`)).ok;
  if (!ts) throw new Error("api not reachable");
  await con.bringToFront();
  await nav(con, "Timesheets and invoices");
  await btn(con, "Draft approval requests").click();
  await nav(con, "Approvals");
  await con.getByText(/^Ask .* to approve/).first().click();
  const tlink = await con.getByRole("link", { name: "Open the client approval page" }).first().getAttribute("href");
  await pub.goto(`${BASE}${tlink}`);
  await pub.getByRole("heading", { name: /^Approve .* timesheet$/ }).waitFor();
  await shot(pub, "client-approval");
  await btn(pub, "Approve").click();
  await pub.getByRole("heading", { name: "Thank you, it is approved" }).waitFor();

  step = "worker portal";
  await con.getByText(/^Ask .* for the timesheet/).first().click();
  const wlink = await con.getByRole("link", { name: "Open the worker timesheet page" }).first().getAttribute("href");
  await pub.goto(`${BASE}${wlink}`);
  await pub.getByText(/Timesheet for the week ending/).waitFor();
  for (const d of ["Mon", "Tue", "Wed", "Thu", "Fri"]) await pub.getByLabel(d, { exact: true }).fill("8");
  await shot(pub, "worker-portal");
  await btn(pub, "Send timesheet").click();
  await pub.getByRole("heading", { name: "Thank you, your timesheet is in" }).waitFor();

  step = "install and roadmap";
  await nav(con, "Four-week install");
  await con.getByRole("heading", { name: "Four-week install" }).waitFor();
  await nav(con, "Roadmap");
  await con.getByText("Three more modules run").waitFor();
  step = "done";
} catch (e) {
  problems.push(`failed at "${step}": ${e.message.split("\n")[0]}`);
  for (const p of context.pages()) await p.screenshot({ path: `${shots ?? "."}/fail-${context.pages().indexOf(p)}.png`, fullPage: true }).catch(() => {});
}
await browser.close();
const real = problems.filter((p) => !p.includes("favicon"));
console.log(real.length ? `FAIL in ${((Date.now() - started) / 1000).toFixed(1)} s\n- ${real.join("\n- ")}` : `PASS in ${((Date.now() - started) / 1000).toFixed(1)} s`);
process.exit(real.length ? 1 : 0);
