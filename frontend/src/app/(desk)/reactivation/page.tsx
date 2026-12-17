"use client";
import { useEffect, useState } from "react";
import { InlineApproval } from "@/components/approval";
import { Badge, Bars, Button, Card, Empty, Evidence, Fail, inputCls, Loading, Note, Page, Region, Table } from "@/components/ui";
import { Any, api, COUNTRY, day, n, stamp } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

const TONE: Record<string, "brand" | "plain" | "wait" | "stop"> = { Active: "plain", Reactivatable: "brand", "Needs re-consent": "wait", Expired: "stop" };
const TABS = [["match", "Match to open jobs"], ["records", "Every record"], ["delete", "Deletion queue"]] as const;

export default function Reactivation() {
  const { me, region, say } = useApp();
  const { data: s, error, reload } = useLoad("/m2/summary");
  const { busy, run } = useAct();
  const [tab, setTab] = useState<string>(me.user.role === "compliance" ? "delete" : "match");
  if (error) return <Page title="Database reactivation" lead=""><Fail text={error} retry={reload} /></Page>;
  if (!s) return <Loading />;
  const counts: Record<string, number> = region ? s.by_country[region] ?? {} : s.counts;
  const save = (p: string, name: string, open = false) => api.file(p, name, open).catch((e) => say(e.message, true));
  return (
    <Page title="Database reactivation" lead="Sorts every candidate record into contact, ask again or delete, then matches the ones you can contact to your open jobs."
      side={<>{s.audited && <><Button small onClick={() => save("/m2/report.pdf", "database-audit.pdf")}>PDF report</Button><Button small onClick={() => save("/m2/report.csv", "database-audit.csv")}>CSV</Button></>}
        {me.user.role !== "owner" && <Button kind={s.audited ? "quiet" : "main"} busy={busy === "audit"} onClick={() => run("audit", async () => { const r = await api.post("/m2/audit"); return `${n(r.records)} records classified in ${r.seconds} seconds.`; })}>{s.audited ? "Run audit again" : `Audit ${n(s.total)} records`}</Button>}</>}>
      {!s.audited ? <Card><Empty>{n(s.total)} candidate records have no status yet. {me.user.role === "owner" ? "A consultant or compliance lead can run the audit." : "The audit reads every record, applies each country's retention and consent settings, and gives a reason for each result."}</Empty></Card> : (
        <>
          <div className="grid gap-5 lg:grid-cols-[1.2fr_1fr]">
            <Card title={`Status of ${n(Object.values(counts).reduce((a, b) => a + b, 0))} records`}><Bars rows={["Active", "Reactivatable", "Needs re-consent", "Expired"].map((k) => ({ label: k, value: counts[k] ?? 0 }))} /></Card>
            <Card title="What the statuses mean"><dl className="space-y-1.5 text-sm">{[["Active", "in contact within six months"], ["Reactivatable", "quiet, and you may message them"], ["Needs re-consent", "quiet, with no valid consent. In Germany and the Netherlands you may only call and ask"], ["Expired", "past the retention limit, deletion only"]].map(([a, b]) => <div key={a} className="flex items-baseline gap-2"><dt><Badge tone={TONE[a]}>{a}</Badge></dt><dd>{b}</dd></div>)}</dl><p className="mt-3 text-sm text-soft">Retention periods are placeholders until each client&apos;s counsel confirms them.</p></Card>
          </div>
          <div role="group" aria-label="View" className="flex flex-wrap gap-1.5">{TABS.map(([k, l]) => <Button key={k} small kind={tab === k ? "main" : "quiet"} aria-pressed={tab === k} onClick={() => setTab(k)}>{l}</Button>)}</div>
          {tab === "match" ? <Matches /> : tab === "records" ? <Records /> : <Deletions />}
        </>
      )}
    </Page>
  );
}

function Matches() {
  const { me, region } = useApp();
  const { data: jobs } = useLoad<Any[]>(`/m2/jobs${region ? `?region=${region}` : ""}`);
  const [job, setJob] = useState<number | null>(null);
  const jid = jobs?.some((j) => j.id === job) ? job : jobs?.[0]?.id;
  const { data: m, error } = useLoad(jid ? `/m2/matches?job_id=${jid}` : null);
  const { busy, run } = useAct();
  const [pick, setPick] = useState<number[]>([]);
  const [open, setOpen] = useState<number | null>(null);
  useEffect(() => { setPick([]); setOpen(null); }, [jid]);
  if (!jobs) return <Loading />;
  const usable: Any[] = m?.matches.filter((x: Any) => !x.blocked && !x.already) ?? [];
  const can = me.user.role === "consultant";
  return (
    <Card flush title="Dormant candidates for" side={<select aria-label="Open job" className={`${inputCls} !w-auto max-w-full`} value={jid ?? ""} onChange={(e) => setJob(Number(e.target.value))}>{jobs.map((j) => <option key={j.id} value={j.id}>{j.title}, {j.client}, {j.city} ({COUNTRY[j.country]})</option>)}</select>}>
      {error ? <div className="p-5"><Fail text={error} /></div> : !m ? <Loading /> : !m.matches.length ? <Empty>No dormant candidate scores 40 or more for this job.</Empty> : (
        <>
          <div className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-3 text-sm"><span className="text-soft">{n(m.searched)} dormant records compared. Name, age, photo and address are never used in the score.</span>
            {can && <span className="ml-auto flex items-center gap-2"><Button small onClick={() => setPick(usable.slice(0, 5).map((x) => x.id))}>Select top 5</Button><Button small kind="main" disabled={!pick.length || !!busy} busy={busy === "camp"} onClick={() => run("camp", async () => { const r = await api.post("/m2/campaign", { job_id: jid, candidate_ids: pick }); setPick([]); return `${r.drafted} message${r.drafted === 1 ? "" : "s"} drafted and waiting in Approvals.${r.blocked.length ? ` ${r.blocked.length} blocked: ${r.blocked[0].reason}` : ""}`; })}>Draft {pick.length || ""} message{pick.length === 1 ? "" : "s"}</Button></span>}</div>
          <ul className="divide-y divide-line">{m.matches.map((x: Any) => (
            <li key={x.id} className="px-5 py-3">
              <div className="flex flex-wrap items-center gap-3">
                {can && <input type="checkbox" className="accent-brand" aria-label={`Select ${x.name}`} disabled={!!x.blocked || x.already} checked={pick.includes(x.id)} onChange={(e) => setPick(e.target.checked ? [...pick, x.id] : pick.filter((p) => p !== x.id))} />}
                <span className="num w-9 text-right text-lg font-bold">{x.score}</span>
                <div className="min-w-0 flex-1"><p><span className="font-semibold">{x.name}</span> <span className="text-soft">{x.title ?? "No job title"}, {x.city ?? "no location"}</span></p><p className="text-sm text-soft">{x.blocked ?? x.reason}</p></div>
                {x.already && <Badge>Already drafted</Badge>}{can && x.can_call && (x.calling ? <Badge tone="link">Call task made</Badge> : <Button small busy={busy === `call${x.id}`} disabled={!!busy} onClick={() => run(`call${x.id}`, async () => { await api.post("/m2/consent-calls", { job_id: jid, candidate_id: x.id }); return "Call task added to your dashboard, with the page to fill in together."; })}>Call for consent</Button>)}<Badge tone={TONE[x.status]}>{x.status}</Badge><Button small aria-expanded={open === x.id} onClick={() => setOpen(open === x.id ? null : x.id)}>Evidence</Button>
              </div>
              {open === x.id && <div className="mt-3 grid gap-4 rounded-md bg-page p-4 md:grid-cols-[1.6fr_1fr]"><Evidence items={x.evidence} title="Why this score" /><div className="text-sm"><h3 className="font-semibold">Gaps</h3>{x.gaps.length ? <ul className="mt-2 list-disc pl-4">{x.gaps.map((g: string) => <li key={g}>{g}</li>)}</ul> : <p className="mt-2 text-soft">None found against this job.</p>}</div></div>}
            </li>))}</ul>
        </>
      )}
    </Card>
  );
}

function Records() {
  const { region } = useApp();
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => setPage(1), [status, q, region]);
  const p = new URLSearchParams({ page: String(page), ...(status && { status }), ...(q && { q }), ...(region && { region }) });
  const { data, error } = useLoad(`/m2/records?${p}`);
  return (
    <Card flush title={data ? `${n(data.total)} records` : "Records"} side={<div className="flex flex-wrap gap-2"><input aria-label="Search name or job title" placeholder="Name or job title" className={`${inputCls} !w-52`} value={q} onChange={(e) => setQ(e.target.value)} /><select aria-label="Status" className={`${inputCls} !w-auto`} value={status} onChange={(e) => setStatus(e.target.value)}><option value="">Every status</option>{Object.keys(TONE).map((t) => <option key={t}>{t}</option>)}</select></div>}>
      {error ? <div className="p-5"><Fail text={error} /></div> : !data ? <Loading /> : !data.records.length ? <Empty>No record matches that search.</Empty> : (
        <><Table head={["Candidate", "Country", "Status", "Reason", "Consent"]}>{data.records.map((r: Any) => <tr key={r.id}><td><span className="font-medium">{r.name}</span><span className="block text-sm text-soft">{r.title ?? "No job title"}</span></td><td><Region code={r.country} /></td><td><Badge tone={TONE[r.status]}>{r.status}</Badge></td><td className="min-w-64">{r.reason}</td><td>{r.consent ? "Yes" : "No"}</td></tr>)}</Table>
          <div className="flex items-center justify-between border-t border-line px-5 py-3 text-sm"><Button small disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button><span className="num">Page {n(data.page)} of {n(data.pages)}</span><Button small disabled={page >= data.pages} onClick={() => setPage(page + 1)}>Next</Button></div></>
      )}
    </Card>
  );
}

function Deletions() {
  const { me } = useApp();
  const { data: d, error } = useLoad("/m2/deletions");
  const { busy, run } = useAct();
  const [last, setLast] = useState<number | null>(null);
  if (error) return <Fail text={error} />;
  if (!d) return <Loading />;
  return (
    <div className="space-y-5">
      <Card flush title={`${n(d.expired)} expired records${d.waiting ? `, ${n(d.waiting)} waiting for approval` : ""}`} side={me.user.role !== "owner" && <div className="flex gap-2">{[100, 500].map((k) => <Button key={k} small disabled={!!busy || d.expired <= d.waiting} busy={busy === `d${k}`} onClick={() => run(`d${k}`, async () => { const r = await api.post("/m2/deletions", { size: k }); setLast(r.approval_id); return `${r.records} records queued. A compliance lead has to approve the deletion.`; })}>Queue oldest {k}</Button>)}</div>}>
        {d.sample.length ? <Table head={["Candidate", "Country", "Last activity", "Reason"]}>{d.sample.slice(0, 10).map((r: Any) => <tr key={r.id}><td className="font-medium">{r.name}</td><td><Region code={r.country} /></td><td className="whitespace-nowrap">{day(r.last_activity)}</td><td>{r.reason}</td></tr>)}</Table> : <Empty>Nothing left to queue.</Empty>}
      </Card>
      {last && <Card title="Deletion batch"><InlineApproval id={last} /></Card>}
      <Card flush title="Deletion log">{d.log.length ? <Table head={["Record", "Method", "Fields cleared", "Reason", "Approved by"]}>{d.log.map((l: Any) => <tr key={`${l.candidate_id}-${l.at}`}><td className="num">{l.candidate_id}</td><td>{l.method}</td><td className="num">{l.fields}</td><td>{l.reason}</td><td className="whitespace-nowrap">{l.approved_by}, {stamp(l.at)}</td></tr>)}</Table> : <Empty>No record has been deleted yet.</Empty>}</Card>
      <Note>Deleting here overwrites names, contact details, dates of birth and work history in the database, the mock ATS, and any stored messages and drafts. The log keeps the record number only.</Note>
    </div>
  );
}
