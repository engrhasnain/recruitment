"use client";
import { useState } from "react";
import { InlineApproval } from "@/components/approval";
import { Badge, Button, Card, Empty, Fail, Field, inputCls, Loading, Note, Page, Region, Stat } from "@/components/ui";
import { Any, api, COUNTRY, day } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

const T: Record<string, string> = { temp: "Temp", contract: "Contractor", umbrella: "Umbrella worker" };
const ST: Record<string, [string, "brand" | "wait" | "stop"]> = { signed_off: ["Signed off", "brand"], received: ["Waiting for sign-off", "wait"], missing: ["Missing", "stop"] };

export default function Compliance() {
  const { me, region } = useApp();
  const { data: d, error, reload } = useLoad(`/m9/workers${region ? `?region=${region}` : ""}`);
  const { busy, run } = useAct();
  const [id, setId] = useState<number | null>(null);
  const [draft, setDraft] = useState<number | null>(null);
  const [combo, setCombo] = useState("GB|umbrella");
  const { data: list } = useLoad(`/m9/checklist?country=${combo.split("|")[0]}&type=${combo.split("|")[1]}`);
  if (error) return <Page title="Compliance" lead=""><Fail text={error} retry={reload} /></Page>;
  if (!d) return <Loading />;
  const lead = me.user.role === "compliance";
  const w = d.workers.find((x: Any) => x.id === id) ?? d.workers[0];
  return (
    <Page title="Compliance" lead="Records which checks were done, by whom and when. Nobody can be marked ready to start until every required check is signed off.">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4"><Stat label="Workers tracked" value={d.workers.length} /><Stat label="Not ready to start" value={d.workers.filter((x: Any) => !x.ready).length} /><Stat label="Expiring within 30 days" value={d.alerts.filter((a: Any) => a.alert > 0).length} tone="wait" /><Stat label="Already expired" value={d.alerts.filter((a: Any) => a.alert === 0).length} tone={d.alerts.some((a: Any) => a.alert === 0) ? "stop" : undefined} /></div>
      <Card flush title="Expiry alerts">{!d.alerts.length ? <Empty>Nothing expires in the next 30 days.</Empty> : <ul className="divide-y divide-line">{d.alerts.slice(0, 10).map((a: Any) => (
        <li key={a.item_id} className="flex flex-wrap items-center gap-3 px-5 py-3"><Badge tone={a.alert === 0 ? "stop" : "wait"}>{a.alert === 0 ? "Expired" : `${a.alert}-day alert`}</Badge><div className="min-w-0 flex-1"><button className="font-medium hover:underline" onClick={() => setId(a.worker_id)}>{a.worker}</button><span className="text-soft">, {a.item}, {day(a.expires_on)}</span></div>{a.chasing ? <Badge>Message drafted</Badge> : lead && <Button small busy={busy === `c${a.item_id}`} disabled={!!busy} onClick={() => run(`c${a.item_id}`, async () => setDraft((await api.post(`/m9/items/${a.item_id}/chase`)).approval_id))}>Draft a chasing message</Button>}</li>))}</ul>}</Card>
      {draft && <Card title="Chasing message"><InlineApproval id={draft} onDone={() => setDraft(null)} /></Card>}
      {!w ? <Card><Empty>No workers in this region.</Empty></Card> : (
        <div className="grid gap-5 lg:grid-cols-[320px_minmax(0,1fr)]">
          <Card flush title="Workers"><ul className="max-h-[520px] divide-y divide-line overflow-y-auto">{d.workers.map((x: Any) => <li key={x.id}><button aria-pressed={w.id === x.id} onClick={() => setId(x.id)} className={`w-full px-5 py-3 text-left ${w.id === x.id ? "bg-brand-tint" : "hover:bg-page"}`}><span className="flex justify-between gap-2"><span className="font-medium">{x.name}</span><span className="num text-sm">{x.complete}/{x.total}</span></span><span className="block text-sm text-soft">{T[x.type]}, {COUNTRY[x.country]}</span></button></li>)}</ul></Card>
          <Card title={<span className="flex flex-wrap items-center gap-2">{w.name}<span className="font-normal text-soft">{w.role}, {w.client}</span><Region code={w.country} /></span>} side={w.ready && !w.blockers.length ? <Badge tone="brand">Ready</Badge> : w.ready ? <Badge tone="stop">{w.status === "available" ? "Lapsed check" : "Working with a lapsed check"}</Badge> : lead && <Button small kind="main" busy={busy === "ready"} onClick={() => run("ready", async () => { await api.post(`/m9/workers/${w.id}/ready`); return `${w.name} is ready to start.`; })}>Mark ready to start</Button>}>
            <p className="text-sm text-soft">{w.status === "available" ? "Last assignment" : "Assignment"} {day(w.start)} to {day(w.end)}.{w.umbrella && ` Paid through ${w.umbrella.company}. Due-diligence re-check due ${day(w.umbrella.recheck_on)}.`}</p>
            <ul className="mt-3 divide-y divide-line">{w.items.map((i: Any) => <Check key={i.id} i={i} lead={lead} owner={me.user.role === "owner"} busy={busy} run={run} />)}</ul>
            {!!w.blockers.length && <div className="mt-4"><Note tone="stop"><strong>{w.ready ? (w.status === "available" ? "Between assignments. Renew this check before any new work." : "Already on assignment. Renew this check now.") : "Blocked from starting."}</strong> {w.blockers.join(". ")}.</Note></div>}
          </Card>
        </div>)}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Checklist for a new worker" side={<select aria-label="Country and type" className={`${inputCls} !w-auto`} value={combo} onChange={(e) => setCombo(e.target.value)}>{Object.entries(d.types as Record<string, string[]>).flatMap(([c, ts]) => ts.map((t) => <option key={c + t} value={`${c}|${t}`}>{COUNTRY[c]}, {T[t].toLowerCase()}</option>))}</select>}><ul className="space-y-1.5">{list?.items.map((i: Any) => <li key={i.name} className="flex justify-between gap-3"><span>{i.name}</span>{i.can_expire && <span className="text-sm text-soft">has an expiry date</span>}</li>)}</ul></Card>
        <Card title="What is not stored here"><p>Bank details are collected through the payroll provider&apos;s own secure form. Identity documents stay where you keep them today, and this tracker holds only a reference and an expiry date.</p><p className="mt-3 text-sm text-soft">Checklists come from configuration and are confirmed by your compliance lead. The platform does not decide whether someone may legally work.</p></Card>
      </div>
    </Page>
  );
}

function Check({ i, lead, owner, busy, run }: { i: Any; lead: boolean; owner: boolean; busy: string; run: ReturnType<typeof useAct>["run"] }) {
  const [open, setOpen] = useState(false);
  const [ref, setRef] = useState("");
  const [exp, setExp] = useState("");
  const [label, tone] = ST[i.status];
  return (
    <li className="py-3">
      <div className="flex flex-wrap items-center gap-3"><div className="min-w-0 flex-1"><p className="font-medium">{i.name}</p><p className="text-sm text-soft">{i.evidence_ref ?? "No evidence recorded"}{i.expires_on && `, expires ${day(i.expires_on)}`}{i.checked_by && `. Checked by ${i.checked_by}`}</p></div>
        {i.alert === 0 ? <Badge tone="stop">Expired</Badge> : <Badge tone={tone}>{label}</Badge>}
        {i.status === "received" && lead && i.alert !== 0 && <Button small kind="main" disabled={!!busy} busy={busy === `s${i.id}`} onClick={() => run(`s${i.id}`, async () => { await api.post(`/m9/items/${i.id}/sign-off`); return `${i.name} signed off.`; })}>Sign off</Button>}
        {!owner && (i.status === "missing" || i.alert !== null) && <Button small onClick={() => setOpen(!open)}>{open ? "Cancel" : i.status === "missing" ? "Add evidence" : "Renew"}</Button>}</div>
      {open && <form className="mt-3 flex flex-wrap items-end gap-3 rounded-md bg-page p-3" onSubmit={async (e) => { e.preventDefault(); if (await run(`e${i.id}`, async () => { await api.post(`/m9/items/${i.id}/evidence`, { evidence_ref: ref, expires_on: exp || null }); return "Evidence recorded. It now needs a sign-off."; })) setOpen(false); }}><div className="w-48"><Field label="Evidence reference"><input required className={inputCls} placeholder="DOC-123" value={ref} onChange={(e) => setRef(e.target.value)} /></Field></div>{i.can_expire && <div className="w-44"><Field label="Expiry date"><input required type="date" className={inputCls} value={exp} onChange={(e) => setExp(e.target.value)} /></Field></div>}<Button type="submit" kind="main" busy={busy === `e${i.id}`}>Save</Button></form>}
    </li>
  );
}
