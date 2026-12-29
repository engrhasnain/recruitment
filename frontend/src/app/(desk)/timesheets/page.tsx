"use client";
import clsx from "clsx";
import Link from "next/link";
import { useState } from "react";
import { InlineApproval } from "@/components/approval";
import { Badge, Button, Card, Empty, Fail, Field, inputCls, Loading, Note, Page, Region, Stat, Table } from "@/components/ui";
import { Any, api, day, stamp } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const TYPE: Record<string, string> = { temp: "Temp", contract: "Contractor", umbrella: "Umbrella" };
const ST: Record<string, [string, "brand" | "wait" | "stop" | "plain"]> = { approved: ["Client approved", "brand"], submitted: ["Waiting for client", "wait"], queried: ["Queried by client", "stop"], void: ["Void", "plain"] };
const INV: Record<string, [string, "brand" | "wait" | "stop" | "plain" | "link"]> = { draft: ["Waiting for finance", "wait"], sent: ["Sent", "link"], paid: ["Paid", "brand"], disputed: ["Disputed", "stop"], void: ["Rejected", "plain"] };
const cash = (sym: string, x: number) => `${sym}${x.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const units = (x: number, unit: string) => `${x.toLocaleString("en-GB")} ${unit === "day" ? (x === 1 ? "day" : "days") : x === 1 ? "hour" : "hours"}`;

export default function Timesheets() {
  const [tab, setTab] = useState<"week" | "credit">("week");
  return (
    <Page title="Timesheets and invoices" lead="Checks every timesheet against its assignment, chases what is missing, drafts invoices for approved hours and keeps track of what clients owe. It never pays anyone, runs payroll or calculates tax."
      side={<div role="tablist" aria-label="View" className="flex gap-1 rounded-md border border-line bg-card p-1">{([["week", "This week"], ["credit", "Credit control"]] as const).map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={clsx("rounded px-3 py-1.5 text-sm font-medium", tab === k ? "bg-brand text-white" : "hover:bg-wash")}>{l}</button>)}</div>}>
      {tab === "week" ? <Week /> : <Credit />}
    </Page>
  );
}

function Drafted({ ids, what, onClose }: { ids: number[]; what: string; onClose: () => void }) {
  if (ids.length === 1) return <Card title={what} side={<Button small onClick={onClose}>Close</Button>}><InlineApproval id={ids[0]} onDone={onClose} /></Card>;
  return <Note tone={ids.length ? "brand" : "plain"}>{ids.length ? <>{ids.length} {what.toLowerCase()} are waiting in <Link href="/approvals" className="font-medium underline">Approvals</Link>. Nothing is sent until someone approves them.</> : `Nothing new to draft: every ${what.toLowerCase().replace(/s$/, "")} is already waiting or not needed.`} <button className="ml-2 underline" onClick={onClose}>Dismiss</button></Note>;
}

function Week() {
  const { me, region } = useApp();
  const { data: d, error, reload } = useLoad(`/m10/overview${region ? `?region=${region}` : ""}`);
  const { busy, run } = useAct();
  const [drafted, setDrafted] = useState<{ ids: number[]; what: string } | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  if (error) return <Fail text={error} retry={reload} />;
  if (!d) return <Loading />;
  const desk = me.user.role === "consultant" || me.user.role === "finance";
  const finance = me.user.role === "finance";
  const flagged = d.sheets.filter((s: Any) => s.flags.length);
  const waiting = d.sheets.filter((s: Any) => s.status === "submitted" && !s.flags.length);
  const draft = (key: string, path: string, what: string) => run(key, async () => { const r = await api.post(path); setDrafted({ ids: r.approval_ids, what }); });
  return (
    <>
      <p className="text-soft">Week of <strong className="text-ink">{day(d.monday)} to {day(d.week)}</strong>. {d.cutoff_text} {d.cutoff_passed ? <Badge tone="wait">Cut-off passed</Badge> : <Badge>Cut-off {stamp(d.cutoff)}</Badge>}</p>
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <Stat label="Workers expected" value={d.counts.expected} /><Stat label="Timesheets in" value={d.counts.received} note={`${d.counts.approved} approved by the client`} />
        <Stat label="Missing" value={d.counts.missing} tone={d.counts.missing ? "wait" : undefined} /><Stat label="Waiting for client" value={d.counts.awaiting} tone={d.counts.awaiting ? "wait" : undefined} />
        <Stat label="Flagged by the checks" value={d.counts.flagged} tone={d.counts.flagged ? "stop" : undefined} />
      </div>
      {drafted && <Drafted {...drafted} onClose={() => { setDrafted(null); reload(); }} />}

      <Card flush title={`Checks: ${flagged.length} timesheet${flagged.length === 1 ? "" : "s"} to look at`} side={<span className="text-sm text-soft">{d.limits}</span>}>
        {!flagged.length ? <Empty>Every timesheet this week matches its assignment.</Empty> : <ul className="divide-y divide-line">{flagged.map((s: Any) => <Flagged key={s.id} s={s} desk={desk} open={open === s.id} toggle={() => setOpen(open === s.id ? null : s.id)} />)}</ul>}
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card flush title={`Missing timesheets (${d.missing.length})`} side={desk && !!d.missing.length && <Button small kind="main" busy={busy === "cm"} disabled={!!busy} onClick={() => draft("cm", "/m10/chase/missing", "Reminders to workers")}>Draft reminders</Button>}>
          {!d.missing.length ? <Empty>Everyone has sent theirs.</Empty> : <ul className="divide-y divide-line">{d.missing.map((m: Any) => <li key={m.worker_id} className="flex flex-wrap items-center gap-2 px-5 py-3"><div className="min-w-0 flex-1"><p className="font-medium">{m.worker}</p><p className="text-sm text-soft">{m.role}, {m.client}. Consultant: {m.owner}</p></div><Region code={m.country} />{m.chasing && <Badge>Reminder drafted</Badge>}</li>)}</ul>}
        </Card>
        <Card flush title={`Waiting for client approval (${waiting.length})`} side={desk && !!waiting.length && <Button small kind="main" busy={busy === "ca"} disabled={!!busy} onClick={() => draft("ca", "/m10/chase/approvals", "Approval requests to clients")}>Draft approval requests</Button>}>
          {!waiting.length ? <Empty>Nothing is waiting for a client.</Empty> : <ul className="max-h-[420px] divide-y divide-line overflow-y-auto">{waiting.map((s: Any) => <li key={s.id} className="flex flex-wrap items-center gap-2 px-5 py-3"><div className="min-w-0 flex-1"><p className="font-medium">{s.worker} <span className="font-normal text-soft">at {s.client}</span></p><p className="text-sm text-soft">{units(s.hours, s.unit)}, sent {stamp(s.submitted_at)} by {s.source}</p></div>{desk && <Button small busy={busy === `ok${s.id}`} disabled={!!busy} onClick={() => run(`ok${s.id}`, async () => { await api.post(`/m10/sheets/${s.id}/client-approved`, {}); return `Client approval recorded for ${s.worker}.`; })} title="The client approved by email or phone">Record approval</Button>}</li>)}</ul>}
        </Card>
      </div>

      {desk && <Pasted onSaved={reload} />}

      <Card flush title="Ready to invoice" side={<div className="flex flex-wrap gap-2">{finance && <Button small kind="main" busy={busy === "inv"} disabled={!!busy} onClick={() => draft("inv", "/m10/invoices/draft", "Invoice drafts")}>Draft invoices</Button>}
        {desk && <><Button small onClick={() => run("pay", async () => { await api.file(`/m10/export/payroll.csv?week=${d.week}`, `payroll-week-ending-${d.week}.csv`); })}>Payroll file</Button><Button small onClick={() => run("lines", async () => { await api.file(`/m10/export/invoices.csv?week=${d.week}`, `invoices-week-ending-${d.week}.csv`); })}>Invoice lines</Button></>}</div>}>
        <p className="border-b border-line px-5 py-3 text-sm text-soft">An invoice only includes timesheets the client approved and the checks passed. Amounts are net: the accounting system adds tax on the formal invoice. {!finance && "Finance drafts and approves every invoice."}</p>
        <Table head={["Client", { t: "Ready", right: true }, { t: "Net", right: true }, "Held back", "Invoice"]}>
          {d.ready.map((c: Any) => { const inv = d.invoices.filter((i: Any) => i.client_id === c.client_id); return (
            <tr key={c.client_id}><td><span className="font-medium">{c.client}</span> <Region code={c.country} /></td><td className="num text-right">{c.ready}</td><td className="num text-right">{c.ready ? cash(c.sym, c.net) : "–"}</td>
              <td className="text-sm text-soft">{c.held.length ? c.held.join(". ") : "–"}</td><td>{inv.length ? inv.map((i: Any) => <span key={i.id} className="mr-2 inline-flex items-center gap-1.5"><span className="num text-sm">{i.number}</span><Badge tone={INV[i.status][1]}>{INV[i.status][0]}</Badge></span>) : c.invoiced ? <Badge>Invoiced</Badge> : "–"}</td></tr>); })}
        </Table>
      </Card>

      <Card flush title="Margin by assignment" side={<span className="text-sm text-soft">{d.margin_note}</span>}>
        <Table head={["Worker", "Client", { t: "Pay rate", right: true }, { t: "Charge rate", right: true }, { t: "Margin", right: true }, { t: "This week", right: true }, { t: "Gross margin", right: true }]}>
          {d.margin.map((m: Any) => <tr key={m.worker_id}><td><span className="font-medium">{m.worker}</span><span className="block text-sm text-soft">{m.role}, {TYPE[m.type]}</span></td><td>{m.client}</td><td className="num text-right">{cash(m.sym, m.pay_rate)}</td><td className="num text-right">{cash(m.sym, m.charge_rate)}</td>
            <td className="num text-right">{cash(m.sym, m.margin_per_unit)} <span className="text-soft">({m.margin_pct}%)</span></td><td className="num text-right">{m.units ? units(m.units, m.unit) : "–"}</td><td className="num text-right font-medium">{m.units ? cash(m.sym, m.gross_margin) : "–"}</td></tr>)}
        </Table>
      </Card>

      <Card flush title={`All timesheets this week (${d.sheets.length})`}>
        <Table head={["#", "Worker", "Client", ...DAYS, { t: "Total", right: true }, "Status"]}>
          {d.sheets.map((s: Any) => <tr key={s.id} className={s.status === "void" ? "text-soft line-through" : ""}><td className="num text-soft">{s.id}</td><td className="font-medium">{s.worker}</td><td>{s.client}</td>{s.days.map((h: number, i: number) => <td key={i} className="num text-right">{h || ""}</td>)}<td className="num text-right font-medium">{units(s.hours, s.unit)}</td>
            <td><span className="flex flex-wrap gap-1"><Badge tone={ST[s.status][1]}>{ST[s.status][0]}</Badge>{!!s.flags.length && <Badge tone="stop">Flagged</Badge>}{s.resolution && <Badge>{s.resolution}</Badge>}</span></td></tr>)}
        </Table>
      </Card>
    </>
  );
}

function Flagged({ s, desk, open, toggle }: { s: Any; desk: boolean; open: boolean; toggle: () => void }) {
  const { busy, run } = useAct();
  const [note, setNote] = useState("");
  const [days, setDays] = useState<number[]>(s.days);
  const dup = s.flags.some((f: string) => f.startsWith("Same worker"));
  const rate = s.flags.some((f: string) => f.startsWith("Pay rate"));
  const act = (key: string, body: Any, msg: string) => run(key, async () => { await api.post(`/m10/sheets/${s.id}/resolve`, body); return msg; });
  return (
    <li className="px-5 py-3">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <p className="font-medium">{s.worker} <span className="font-normal text-soft">{s.role} at {s.client}, timesheet {s.id}, {units(s.hours, s.unit)}, sent by {s.source}</span></p>
          <ul className="mt-1 space-y-0.5">{s.flags.map((f: string) => <li key={f} className="text-stop">{f}</li>)}</ul>
        </div>
        <Badge tone={ST[s.status][1]}>{ST[s.status][0]}</Badge>
        {desk && <div className="flex flex-wrap gap-2">
          {dup && <Button small kind="danger" busy={busy === "v"} disabled={!!busy} onClick={() => act("v", { action: "void", note: "Sent twice" }, "Duplicate voided.")}>Void duplicate</Button>}
          {rate && <Button small busy={busy === "r"} disabled={!!busy} onClick={() => act("r", { action: "correct", fix_rate: true }, "Pay rate set to the assignment rate.")}>Use assignment rate</Button>}
          <Button small onClick={toggle}>{open ? "Close" : "Edit or accept"}</Button></div>}
      </div>
      {open && <div className="mt-3 grid gap-3 rounded-md bg-page p-3 lg:grid-cols-2">
        <form onSubmit={(e) => { e.preventDefault(); act("d", { action: "correct", days, note: "Hours corrected" }, "Hours corrected. The client is asked to approve again."); }}>
          <p className="mb-2 text-sm font-medium">Correct the {s.unit === "day" ? "days" : "hours"}</p>
          <div className="grid grid-cols-7 gap-1.5">{DAYS.map((n, i) => <label key={n} className="text-center text-sm"><span className="text-soft">{n}</span><input type="number" min={0} max={24} step={0.5} aria-label={n} className={`${inputCls} num !px-1 text-center`} value={days[i]} onChange={(e) => setDays(days.map((x, k) => (k === i ? Number(e.target.value) : x)))} /></label>)}</div>
          <Button type="submit" small kind="main" className="mt-2" busy={busy === "d"}>Save hours</Button>
        </form>
        <form onSubmit={(e) => { e.preventDefault(); act("a", { action: "accept", note }, "Accepted with your note."); }}>
          <Field label="Or accept it as it is" hint="Say who confirmed it. The note is kept in the audit log."><textarea required rows={2} className={inputCls} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Site manager confirmed the overtime in writing" /></Field>
          <Button type="submit" small className="mt-2" busy={busy === "a"}>Accept</Button>
        </form>
      </div>}
    </li>
  );
}

function Pasted({ onSaved }: { onSaved: () => void }) {
  const { busy, run } = useAct();
  const [text, setText] = useState("");
  const [x, setX] = useState<Any>(null);
  return (
    <Card title="Timesheet sent by email or text">
      <div className="grid gap-5 lg:grid-cols-2">
        <form onSubmit={(e) => { e.preventDefault(); run("x", async () => setX(await api.post("/m10/extract", { text }))); }}>
          <Field label="Paste the message" hint="The hours are read out for you to check. Nothing is saved until you press Save."><textarea rows={6} maxLength={4000} className={inputCls} value={text} onChange={(e) => setText(e.target.value)} placeholder={"Hi, my hours for w/e 20/12:\nMon 8, Tue 8, Wed 7.5, Thu 8, Fri 6\nThanks, …"} /></Field>
          <Button type="submit" className="mt-3" busy={busy === "x"} disabled={!text.trim()}>Read the hours</Button>
        </form>
        {!x ? <p className="self-center text-soft">The extracted worker, week and hours appear here.</p> : (
          <div className="space-y-3">
            <p><span className="text-soft">Worker:</span> <strong>{x.worker ?? "not found"}</strong>{x.week_ending && <><span className="ml-3 text-soft">Week ending:</span> <strong>{day(x.week_ending)}</strong></>}</p>
            <div className="grid grid-cols-7 gap-1.5 text-center text-sm">{DAYS.map((n, i) => <label key={n}><span className="text-soft">{n}</span><input type="number" min={0} max={24} step={0.5} aria-label={n} className={`${inputCls} num !px-1 text-center`} value={x.days[i]} onChange={(e) => setX({ ...x, days: x.days.map((v: number, k: number) => (k === i ? Number(e.target.value) : v)) })} /></label>)}</div>
            {x.warnings.map((w: string) => <Note key={w} tone="wait">{w}</Note>)}
            {x.note && <Note tone="wait">{x.note}</Note>}
            <p className="text-sm text-soft">Read by {x.model} ({x.prompt_version}).</p>
            <Button kind="main" disabled={!x.worker_id || !x.week_ending || !!busy} busy={busy === "s"} onClick={() => run("s", async () => { await api.post("/m10/sheets", { worker_id: x.worker_id, week_ending: x.week_ending, days: x.days, source: "email" }); setX(null); setText(""); onSaved(); return "Timesheet saved. The checks run on it now."; })}>Save timesheet</Button>
          </div>)}
      </div>
    </Card>
  );
}

function Credit() {
  const { me, region } = useApp();
  const { data: d, error, reload } = useLoad(`/m10/credit${region ? `?region=${region}` : ""}`);
  const { busy, run } = useAct();
  const [drafted, setDrafted] = useState<{ ids: number[]; what: string } | null>(null);
  const [show, setShow] = useState<"overdue" | "all">("overdue");
  if (error) return <Fail text={error} retry={reload} />;
  if (!d) return <Loading />;
  const finance = me.user.role === "finance";
  const rows = d.invoices.filter((i: Any) => i.status === "sent" && (show === "all" || i.days_overdue > 0));
  const LABEL: Record<string, string> = { current: "Not yet due", "1-30": "1 to 30 days", "31-60": "31 to 60 days", "61-90": "61 to 90 days", "90+": "Over 90 days" };
  return (
    <>
      <Card flush title="What clients owe, by age" side={finance && <Button small kind="main" busy={busy === "rem"} disabled={!!busy} onClick={() => run("rem", async () => setDrafted({ ids: (await api.post("/m10/credit/remind", {})).approval_ids, what: "Payment reminders" }))}>Draft reminders</Button>}>
        <Table head={["Currency", ...d.buckets.map((b: string) => ({ t: LABEL[b], right: true }))]}>
          {Object.entries(d.totals as Record<string, Record<string, number>>).map(([sym, t]) => <tr key={sym}><td className="font-medium">{sym}</td>{d.buckets.map((b: string) => <td key={b} className={clsx("num text-right", (b === "61-90" || b === "90+") && t[b] > 0 && "font-semibold text-stop")}>{t[b] ? cash(sym, t[b]) : "–"}</td>)}</tr>)}
        </Table>
        <p className="border-t border-line px-5 py-3 text-sm text-soft">Reminders get firmer with age: {d.reminders.map((r: Any) => `${r.text.toLowerCase()} after ${r.after_days} days`).join(", ")}. Accounts more than {d.escalate_after_days} days overdue can be escalated. Disputed invoices are never chased automatically.</p>
      </Card>
      {drafted && <Drafted {...drafted} onClose={() => { setDrafted(null); reload(); }} />}
      <Card flush title={`Unpaid invoices (${rows.length})`} side={<div className="flex gap-1">{(["overdue", "all"] as const).map((k) => <button key={k} aria-pressed={show === k} onClick={() => setShow(k)} className={clsx("rounded px-2.5 py-1 text-sm", show === k ? "bg-brand text-white" : "hover:bg-wash")}>{k === "overdue" ? "Overdue" : "All unpaid"}</button>)}</div>}>
        {!rows.length ? <Empty>Nothing is overdue.</Empty> : <Table head={["Invoice", "Client", { t: "Net", right: true }, "Due", { t: "Overdue", right: true }, "Reminders", ""]}>
          {rows.map((i: Any) => <tr key={i.id}><td className="num">{i.number}<span className="block text-sm text-soft">week ending {day(i.week_ending)}</span></td><td><span className="font-medium">{i.client}</span><span className="block text-sm text-soft">Account owner: {i.owner}</span></td>
            <td className="num text-right">{cash(i.sym, i.net)}</td><td>{day(i.due_on)}</td><td className="num text-right">{i.days_overdue ? <Badge tone={i.days_overdue > 60 ? "stop" : "wait"}>{i.days_overdue} days</Badge> : "–"}</td>
            <td className="text-sm">{i.reminders ? `${i.reminders} sent` : "None"}{i.reminder_pending && <span className="block"><Badge>Drafted</Badge></span>}{i.escalated_at && <span className="block"><Badge tone="stop">Escalated</Badge></span>}</td>
            <td>{finance && <div className="flex flex-wrap justify-end gap-2">
              {i.can_escalate && !i.escalation_pending && <Button small kind="danger" busy={busy === `e${i.id}`} disabled={!!busy} onClick={() => run(`e${i.id}`, async () => setDrafted({ ids: [(await api.post(`/m10/credit/${i.id}/escalate`)).approval_id], what: "Escalation" }))}>Escalate</Button>}
              <Button small busy={busy === `p${i.id}`} disabled={!!busy} title="Record a payment the accounting system already shows" onClick={() => run(`p${i.id}`, async () => { await api.post(`/m10/invoices/${i.id}/record-payment`, {}); return `${i.number} marked as paid.`; })}>Mark paid</Button>
              <Button small disabled={!!busy} onClick={() => { const note = prompt("What does the client dispute?"); if (note) run(`d${i.id}`, async () => { await api.post(`/m10/invoices/${i.id}/dispute`, { note }); return `${i.number} marked as disputed. It will not be chased.`; }); }}>Dispute</Button></div>}</td></tr>)}
        </Table>}
      </Card>
      <Card flush title={`Disputed (${d.disputed.length})`}>
        {!d.disputed.length ? <Empty>No open disputes.</Empty> : <ul className="divide-y divide-line">{d.disputed.map((i: Any) => <li key={i.id} className="flex flex-wrap items-center gap-3 px-5 py-3"><div className="min-w-0 flex-1"><p className="font-medium">{i.number}, {i.client} <span className="num font-normal">{cash(i.sym, i.net)}</span></p><p className="text-sm text-soft">{i.dispute_note}</p></div>
          {finance && <Button small onClick={() => run(`o${i.id}`, async () => { await api.post(`/m10/invoices/${i.id}/dispute`, { open: false }); return "Dispute closed. The invoice is back in credit control."; })}>Close dispute</Button>}</li>)}</ul>}
      </Card>
      <p className="text-sm text-soft">Payments are recorded from the accounting system. This platform does not collect, send or move money.</p>
    </>
  );
}
