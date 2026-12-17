"use client";
import Link from "next/link";
import { Badge, Bars, Button, Card, Empty, Fail, Linked, Loading, Page, Region, Stat } from "@/components/ui";
import { Any, api, COUNTRY, day, n, stamp } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

const LEAD: Record<string, string> = {
  owner: "Pipeline, risk and data health across the agency.",
  consultant: "What needs you today, and what is at risk.",
  compliance: "Open checks, deletions waiting for you and the state of the database.",
};

export default function Dashboard() {
  const { me, region } = useApp();
  const { data: d, error, reload } = useLoad(`/dashboard?x=1${region ? `&region=${region}` : ""}`);
  const { data: tasks } = useLoad<Any[]>("/tasks");
  const { run, busy } = useAct();
  if (error) return <Page title="Dashboard" lead=""><Fail text={error} retry={reload} /></Page>;
  if (!d) return <Loading />;
  const s = d.submissions, hours = Math.round(d.time_saved.minutes_saved / 60);
  return (
    <Page title={`Good ${new Date(me.now).getHours() < 12 ? "morning" : new Date(me.now).getHours() < 18 ? "afternoon" : "evening"}, ${me.user.name.split(" ")[0]}`} lead={LEAD[me.user.role]}
      side={me.pending > 0 && <Link href="/approvals" className="rounded-md bg-brand px-4 py-2 font-medium text-white hover:bg-brand-dark">Review {me.pending} waiting draft{me.pending > 1 ? "s" : ""}</Link>}>
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Open jobs" value={d.open_jobs} note={`${n(d.placements_year)} placements in 12 months`} />
        <Stat label="Fill rate" value={`${d.fill_rate}%`} note="Placements in 12 months, against those plus open jobs" />
        <Stat label="Clients silent over 5 days" value={d.silent_clients} tone={d.silent_clients ? "wait" : undefined} note={<Link className="text-link underline" href="/feedback">Draft nudges</Link>} />
        <Stat label="Placements at risk" value={d.at_risk.length} tone={d.at_risk.length ? "stop" : undefined} note={`${d.ending_soon.length} guarantee${d.ending_soon.length === 1 ? "" : "s"} ending within 14 days`} />
      </div>
      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <Card title="Placements at risk" side={<Link className="text-sm text-link underline" href="/offers">All offers and guarantees</Link>} flush>
          {d.at_risk.length ? (
            <ul className="divide-y divide-line">
              {d.at_risk.map((p: Any) => (
                <li key={p.id} className="px-5 py-3.5">
                  <div className="flex flex-wrap items-center gap-2"><Link href={`/offers?id=${p.id}`} className="font-semibold hover:underline">{p.candidate}</Link><span className="text-soft">{p.title}, {p.client}</span><span className="ml-auto flex gap-2"><Region code={p.country} /><Badge tone="stop">Risk {p.risk}</Badge></span></div>
                  <ul className="mt-1.5 text-sm">{p.signals.slice(0, 3).map((x: Any, i: number) => <li key={i}><mark>{x.detail}</mark> <span className="text-soft">{day(x.date)}</span></li>)}</ul>
                </li>
              ))}
            </ul>
          ) : <Empty>No placements show risk signals in this region.</Empty>}
        </Card>
        <div className="space-y-5">
          <Card title="Submissions in flight"><Bars rows={[{ label: "Waiting for client", value: s.awaiting ?? 0 }, { label: "Interested", value: s.interested ?? 0 }, { label: "Interview", value: s.interview ?? 0 }, { label: "Passed", value: s.passed ?? 0 }]} /></Card>
          {me.user.role !== "compliance" && <Card title="Clients gone quiet"><p><span className="num text-2xl font-bold">{d.lapsed}</span> past clients have not hired through you for over a year.</p><Link href="/pipeline" className="mt-2 inline-block text-link underline">See who is worth calling first</Link></Card>}
        </div>
      </div>
      {!!tasks?.length && (
        <Card title={`Your tasks (${tasks.length})`} flush>
          <ul className="divide-y divide-line">{tasks.slice(0, 8).map((t) => (
            <li key={t.id} className="flex items-start justify-between gap-4 px-5 py-3"><div className="min-w-0"><p className="font-medium">{t.title}</p><p className="text-sm text-soft"><Linked text={t.detail} /></p><p className="text-[13px] text-soft">{stamp(t.at)}</p></div>
              <Button small busy={busy === `t${t.id}`} onClick={() => run(`t${t.id}`, async () => { await api.post(`/tasks/${t.id}/done`); return "Task done."; })}>Done</Button></li>))}</ul>
        </Card>
      )}
      <div className="grid gap-5 lg:grid-cols-3">
        <Card title="Candidate database" side={<Link className="text-sm text-link underline" href="/reactivation">Open</Link>}>
          {d.database.audited ? <Bars rows={Object.entries((region ? d.database.by_country[region] : d.database.counts) ?? {}).map(([label, value]) => ({ label, value: value as number }))} />
            : <p className="text-soft">{n(d.database.total)} records have not been audited yet. Run the audit to see which can be contacted and which must go.</p>}
        </Card>
        <Card title={`Data quality: ${d.quality.team} of 100`} side={<Link className="text-sm text-link underline" href="/hygiene">Open</Link>}><Bars max={100} rows={[...d.quality.consultants.slice(0, 3), ...d.quality.consultants.slice(-3)].map((c: Any) => ({ label: c.name, value: c.score, note: `${n(c.missing)} records with gaps` }))} /><p className="mt-3 text-sm text-soft">Highest three and lowest three consultants.</p></Card>
        <Card title="Time and cost in this demo" side={<Link className="text-sm text-link underline" href="/usage">Details</Link>}>
          <p><span className="num text-2xl font-bold">{hours ? `${n(hours)} h` : `${n(d.time_saved.minutes_saved)} min`}</span> of drafting and checking, against an assumed manual baseline.</p>
          <p className="mt-3"><span className="num text-2xl font-bold">${d.ai_cost_usd.toFixed(2)}</span> {d.ai_cost_estimated ? "estimated" : "actual"} AI cost for the same work.</p>
          <p className="mt-3">{d.per_placement.measured ? <><span className="num text-2xl font-bold">${d.per_placement.usd.toFixed(2)}</span> AI cost for one placement, from {d.per_placement.measured} of {d.per_placement.steps} steps used so far.</> : <span className="text-soft">AI cost per placement appears once a draft has been made.</span>}</p>
          <p className="mt-3 text-sm text-soft">Baselines are assumptions, not client results. {region && `Shown for all regions, not only ${COUNTRY[region]}.`}</p>
        </Card>
      </div>
    </Page>
  );
}
