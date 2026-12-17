"use client";
import { useState } from "react";
import { Badge, Bars, Button, Card, Empty, Fail, Loading, Page, Region, Stat, Table } from "@/components/ui";
import { Any, api, slot } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

const NAME: Record<string, string> = { awaiting: "Waiting", interested: "Interested", interview: "Interview", passed: "Passed" };
const ago = (h: number) => (h < 48 ? `${h} h` : `${Math.floor(h / 24)} days`);

export default function Feedback() {
  const { me, region } = useApp();
  const consultant = me.user.role === "consultant";
  const [mine, setMine] = useState(consultant);
  const [tab, setTab] = useState("due");
  const { data: d, error, reload } = useLoad(`/m6/submissions?mine=${mine}${region ? `&region=${region}` : ""}`);
  const { data: iv } = useLoad<Any[]>("/m6/interviews");
  const { busy, run } = useAct();
  if (error) return <Page title="Client feedback" lead=""><Fail text={error} retry={reload} /></Page>;
  if (!d) return <Loading />;
  const rows: Any[] = d.submissions.filter((s: Any) => (tab === "due" ? s.state === "at_risk" || s.state === "due" : tab === "fresh" ? s.state === "fresh" : s.status !== "awaiting"));
  const ready = d.submissions.filter((s: Any) => (s.state === "due" || s.state === "at_risk") && !s.nudge_pending && !s.last_nudge_at).length;
  return (
    <Page title="Client feedback" lead="Every CV you send starts a timer. When a client goes quiet, the nudge is already drafted, and the client answers with one click."
      side={<>{consultant && <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="accent-brand" checked={mine} onChange={(e) => setMine(e.target.checked)} />Only mine</label>}
        {consultant && mine && <Button kind="main" disabled={!ready || !!busy} busy={busy === "nudge"} onClick={() => run("nudge", async () => { const r = await api.post("/m6/nudges", {}); return `${r.approval_ids.length} nudges drafted. Approve them together in Approvals.`; })}>Draft today&apos;s nudges{ready && !region ? ` (${ready})` : ""}</Button>}</>}>
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Waiting for a client" value={d.counts.awaiting ?? 0} />
        <Stat label={`No reply after ${d.feedback_hours} hours`} value={d.due} tone={d.due ? "wait" : undefined} />
        <Stat label="At risk, over 5 days" value={d.at_risk} tone={d.at_risk ? "stop" : undefined} note="Worth a phone call" />
        <Stat label="Interviews" value={d.counts.interview ?? 0} />
      </div>
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Show">{[["due", "Needs chasing"], ["fresh", "Recently sent"], ["answered", "Answered"]].map(([k, l]) => <Button key={k} small kind={tab === k ? "main" : "quiet"} aria-pressed={tab === k} onClick={() => setTab(k)}>{l}</Button>)}</div>
      <Card flush>
        {!rows.length ? <Empty>{tab === "due" ? "No client is overdue." : "Nothing here yet."}</Empty> : (
          <Table head={["Candidate", "Client", "Waiting", "Status", "Client page"]}>
            {rows.slice(0, 60).map((s) => (
              <tr key={s.id}><td><span className="font-medium">{s.candidate}</span><span className="block text-sm text-soft">{s.job}</span></td><td>{s.client}<span className="mt-1 flex flex-wrap items-center gap-2 text-sm text-soft"><Region code={s.country} />{s.contact}</span></td>
                <td className="num whitespace-nowrap">{s.status === "awaiting" ? ago(s.hours) : "Answered"}</td>
                <td>{s.state === "at_risk" ? <><Badge tone="stop">At risk</Badge><span className="mt-1 block whitespace-nowrap text-sm text-soft">Call {s.phone}</span></> : s.state === "due" ? <Badge tone="wait">Nudge due</Badge> : <Badge tone={s.status === "passed" ? "plain" : "brand"}>{NAME[s.status]}</Badge>}{s.nudge_pending && <span className="mt-1 block text-sm text-soft">Nudge waiting for approval</span>}{s.last_nudge_at && s.status === "awaiting" && <span className="mt-1 block text-sm text-soft">Nudged</span>}{s.reason && <span className="mt-1 block text-sm text-soft">{s.reason}</span>}</td>
                <td><a className="text-link underline" target="_blank" rel="noreferrer" href={`/f/${s.token}`}>Open</a></td></tr>))}
          </Table>)}
      </Card>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Interviews booked" flush>{!iv?.length ? <Empty>When a client clicks Interview, the candidate gets a booking link to approve here. Booked times appear in this list.</Empty> : (
          <ul className="divide-y divide-line">{iv.map((i) => (
            <li key={i.id} className="flex flex-wrap items-center gap-3 px-5 py-3"><div className="min-w-0 flex-1"><p className="font-medium">{slot(i.start_at)}</p><p className="text-sm text-soft">{i.candidate}, {i.job}, {i.client}</p>{i.missing_outcome ? <p className="mt-1 text-sm"><Badge tone="stop">Possible no-show</Badge> <span className="text-soft">Nobody has recorded attendance.</span></p> : <p className="text-sm text-soft">Reminders: {i.reminders.map(slot).join(" and ")}</p>}</div>
              {i.status === "booked" ? (i.missing_outcome && consultant ? <div className="flex gap-2"><Button small disabled={!!busy} onClick={() => run("iv", async () => { await api.post(`/m6/interviews/${i.id}`, { outcome: "done" }); return "Interview marked as attended."; })}>Attended</Button><Button small kind="danger" disabled={!!busy} onClick={() => run("iv", async () => { await api.post(`/m6/interviews/${i.id}`, { outcome: "no_show" }); return "No-show recorded. A rebooking link is waiting in Approvals."; })}>No-show</Button></div> : <Badge tone="brand">Booked</Badge>) : <Badge tone={i.status === "done" ? "plain" : "stop"}>{i.status === "done" ? "Attended" : "No-show"}</Badge>}</li>))}</ul>)}</Card>
        <Card title="Why clients pass">{d.pass_reasons.length ? <Bars rows={d.pass_reasons.map(([label, value]: [string, number]) => ({ label, value }))} /> : <p className="text-soft">No pass reasons recorded yet.</p>}</Card>
      </div>
    </Page>
  );
}
