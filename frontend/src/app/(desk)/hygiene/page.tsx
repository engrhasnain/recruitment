"use client";
import { useState } from "react";
import { Bars, Badge, Button, Card, Empty, Evidence, Fail, Field, inputCls, Loading, Note, Page, Region, Stat } from "@/components/ui";
import { CvCard } from "@/components/cv-card";
import { Any, api, n } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

export default function Hygiene() {
  const { me, region } = useApp();
  const can = me.user.role === "consultant";
  const { data: q, error } = useLoad("/m8/quality");
  const { data: d } = useLoad("/m8/duplicates");
  const { data: log, reload } = useLoad("/m8/autolog");
  const { busy, run } = useAct();
  const [pick, setPick] = useState<string[]>([]);
  const [email, setEmail] = useState("");
  const [res, setRes] = useState<Any>(null);
  if (error) return <Page title="Data clean-up" lead=""><Fail text={error} /></Page>;
  if (!q || !d) return <Loading />;
  const pairs: Any[] = d.pairs.filter((p: Any) => !region || p.country === region);
  const key = (p: Any) => `${p.keep.id}-${p.drop.id}`;
  return (
    <Page title="Data clean-up" lead="Finds duplicate and incomplete records, logs activity for you, and shows how complete each consultant's records are.">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4"><Stat label="Team data quality" value={`${q.team}/100`} /><Stat label="Suggested merges" value={d.found} note={`Found in ${d.seconds} s${d.waiting ? `, ${d.waiting} waiting for approval` : ""}`} /><Stat label="Records with gaps" value={n(q.consultants.reduce((a: number, c: Any) => a + c.missing, 0))} /><Stat label={`Untouched for ${q.stale_months} months`} value={n(q.consultants.reduce((a: number, c: Any) => a + c.stale, 0))} /></div>
      <div className="grid gap-5 lg:grid-cols-2"><Card title="Quality by consultant"><Bars max={100} rows={q.consultants.map((c: Any) => ({ label: c.name, value: c.score, note: `${n(c.missing)} with gaps, ${n(c.stale)} stale` }))} /><p className="mt-3 text-sm text-soft">70 points for complete fields, 30 for records touched in the last {q.stale_months} months.</p></Card><Card title="Missing fields"><Bars rows={q.gaps.map((g: Any) => ({ label: g.field[0].toUpperCase() + g.field.slice(1), value: g.missing }))} /></Card></div>
      <Card flush title="Possible duplicates" side={can && <div className="flex gap-2"><Button small onClick={() => setPick(pairs.slice(0, 10).map(key))}>Select first 10</Button><Button small kind="main" disabled={!pick.length || !!busy} busy={busy === "merge"} onClick={() => run("merge", async () => { const r = await api.post("/m8/merges", { pairs: pick.map((p) => p.split("-").map(Number)) }); setPick([]); return `${r.approval_ids.length} merges waiting in Approvals.`; })}>Propose {pick.length || ""} merge{pick.length === 1 ? "" : "s"}</Button></div>}>
        {!pairs.length ? <Empty>No duplicates in this list.</Empty> : <ul className="divide-y divide-line">{pairs.slice(0, 12).map((p) => (
          <li key={key(p)} className="grid gap-4 px-5 py-4 md:grid-cols-[1fr_1.4fr]"><label className="flex gap-3">{can && <input type="checkbox" className="mt-1 accent-brand" checked={pick.includes(key(p))} onChange={(e) => setPick(e.target.checked ? [...pick, key(p)] : pick.filter((x) => x !== key(p)))} />}<span className="text-sm"><span className="block text-[15px] font-semibold">{p.keep.name} and {p.drop.name}</span>Keep record {p.keep.id}, merge record {p.drop.id}<span className="mt-1 flex gap-2"><Region code={p.country} /><Badge tone={p.confidence >= 80 ? "brand" : "wait"}>{p.confidence}% match</Badge></span></span></label><Evidence items={p.evidence} title="Why they look the same" /></li>))}</ul>}
      </Card>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Automatic activity logging">{!can ? <p className="text-soft">Each consultant turns this on for their own mailbox.</p> : !log?.granted ? <><p>With your consent, emails to people already in the ATS are logged for you. Emails to anyone else are ignored.</p><Button kind="main" className="mt-3" busy={busy === "c"} onClick={() => run("c", async () => { await api.post("/m8/autolog/consent", { granted: true }); reload(); return "Activity logging is on."; })}>Turn on for my mailbox</Button></> : (
          <form onSubmit={(e) => { e.preventDefault(); run("l", async () => setRes(await api.post("/m8/autolog", { email, subject: "Catch-up call" })), true); }}><Field label="Simulate an email to" hint="Try a known contact, then any other address."><input required type="email" className={inputCls} value={email} onChange={(e) => setEmail(e.target.value)} /></Field><div className="mt-3 flex flex-wrap gap-2"><Button type="submit" kind="main" busy={busy === "l"}>Send test email</Button>{log.known_example && <Button onClick={() => setEmail(log.known_example)}>Use a known contact</Button>}<Button onClick={() => run("c", async () => { await api.post("/m8/autolog/consent", { granted: false }); setRes(null); reload(); return "Activity logging is off."; })}>Turn off</Button></div>{res && <div className="mt-3"><Note tone={res.logged ? "brand" : "plain"}>{res.result}</Note></div>}</form>)}</Card>
        <CvCard />
      </div>
    </Page>
  );
}
