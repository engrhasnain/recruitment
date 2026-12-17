"use client";
import { Download, Plus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { InlineApproval } from "@/components/approval";
import { Badge, Button, Card, Empty, Fail, inputCls, Loading, Note, Page } from "@/components/ui";
import { Any, api, COUNTRY } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

export default function Packs() {
  const { me, region } = useApp();
  const { data: jobs, error } = useLoad<Any[]>(`/m2/jobs${region ? `?region=${region}` : ""}`);
  const [job, setJob] = useState<number | null>(null);
  useEffect(() => { const q = Number(new URLSearchParams(window.location.search).get("job")); if (q) setJob(q); }, []);
  const [pack, setPack] = useState<number | null>(null);
  const { busy, run } = useAct();
  const jid = jobs?.some((j) => j.id === job) ? job : jobs?.[0]?.id;
  const { data: people } = useLoad<Any[]>(jid ? `/m3/shortlist?job_id=${jid}` : null);
  const j = jobs?.find((x) => x.id === jid);
  useEffect(() => setPack(null), [jid]);
  return (
    <Page title="Submission packs" lead="Turns a CV and your call notes into a branded CV, a summary against the client's requirements and a submission email. Click any claim to see the line it came from.">
      {error ? <Fail text={error} /> : !jobs ? <Loading /> : (
        <Card flush title="Job" side={<select aria-label="Job" className={`${inputCls} !w-auto max-w-full`} value={jid ?? ""} onChange={(e) => setJob(Number(e.target.value))}>{jobs.map((x) => <option key={x.id} value={x.id}>{x.title}, {x.client}, {x.city} ({COUNTRY[x.country]})</option>)}</select>}>
          {j && <p className="border-b border-line px-5 py-3 text-sm"><span className="font-medium">Must have:</span> {j.must.join(", ")}{j.pay && <>. <span className="font-medium">Pay:</span> {j.pay}</>}</p>}
          {!people ? <Loading /> : !people.length ? <Empty>No one has been interviewed for this job yet.</Empty> : (
            <ul className="divide-y divide-line">{people.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-3 px-5 py-3"><span className="num w-9 text-right text-lg font-bold">{p.score}</span><div className="min-w-0 flex-1"><span className="font-semibold">{p.name}</span> <span className="text-soft">{p.title}, {p.city ?? "no location"}</span><p className="text-sm text-soft">{p.notes ? `${p.notes} call notes on record` : "No call notes yet"}{p.introduced && `. ${p.introduced}`}</p></div>
                {p.back && <Badge tone="brand">Reactivated</Badge>}{p.new && <Badge tone="brand">New CV</Badge>}
                {me.user.role === "consultant" && <Button small kind="main" busy={busy === `p${p.id}`} disabled={!!busy} onClick={() => run(`p${p.id}`, async () => { const r = await api.post("/m3/pack", { candidate_id: p.id, job_id: jid }); setPack(r.approval_id); return `Pack drafted in ${r.seconds} seconds.`; })}>Build pack</Button>}</li>))}</ul>
          )}
        </Card>
      )}
      {pack && <Editor key={pack} id={pack} />}
    </Page>
  );
}

function Editor({ id }: { id: number }) {
  const { say } = useApp();
  const { data: p, error, setData } = useLoad(`/m3/pack/${id}`);
  const { busy, run } = useAct();
  const [claims, setClaims] = useState<Any[]>([]);
  const [gaps, setGaps] = useState<string[]>([]);
  const [focus, setFocus] = useState("");
  const top = useRef<HTMLDivElement>(null);
  useEffect(() => { if (p) { setClaims(p.doc.claims); setGaps(p.doc.gaps); } }, [p]);
  useEffect(() => { top.current?.scrollIntoView({ behavior: "smooth", block: "start" }); }, []);
  useEffect(() => { if (focus) document.getElementById(`src-${focus}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [focus]);
  if (error) return <Fail text={error} />;
  if (!p) return <Loading />;
  const cited = new Set(claims.map((c) => c.ref));
  const open = p.status === "pending";
  const dirty = JSON.stringify([claims, gaps]) !== JSON.stringify([p.doc.claims, p.doc.gaps]);
  const line = (kind: string) => (t: string, i: number) => {
    const ref = `${kind}:${i + 1}`;
    return <li key={ref} id={`src-${ref}`} className={`grid grid-cols-[34px_1fr] gap-2 rounded px-1 py-0.5 ${focus === ref ? "bg-marker ring-2 ring-brand" : ""}`}><span className="num text-right font-mono text-[12px] leading-6 text-soft">{i + 1}</span><span className={/^[A-Z]{4,}$/.test(t) ? "mt-1 font-semibold" : ""}>{cited.has(ref) && focus !== ref ? <mark>{t}</mark> : t}</span></li>;
  };
  return (
    <div ref={top} className="scroll-mt-16 space-y-5">
      {p.notice && <Note tone="wait">{p.notice}</Note>}
      {p.ai_note && <Note tone="wait">{p.ai_note}</Note>}
      {!!p.dropped.length && <Note tone="wait">{p.dropped.length} claim{p.dropped.length > 1 ? "s were" : " was"} removed because no source line supported it: {p.dropped.join(", ")}.</Note>}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Source: CV and call notes" flush><div className="max-h-[560px] overflow-y-auto p-4 text-sm"><h3 className="mb-1 font-semibold">CV</h3><ol>{p.cv.map(line("CV"))}</ol>{!!p.notes.length && <><h3 className="mb-1 mt-4 font-semibold">Call notes</h3><ol>{p.notes.map(line("NOTE"))}</ol></>}</div></Card>
        <Card title={`What ${p.doc.client} will read`} side={open && <Button small kind="main" disabled={!dirty} busy={busy === "save"} onClick={() => run("save", async () => { setData(await api.put(`/m3/pack/${id}`, { claims, gaps })); return "Summary saved."; })}>Save changes</Button>}>
          <ul className="space-y-3">{claims.map((c, i) => (
            <li key={c.ref + c.requirement}><div className="flex items-center justify-between gap-2"><span className="text-sm font-semibold">{c.requirement}</span><span className="flex items-center gap-1"><button className={`rounded px-1.5 py-0.5 font-mono text-[12px] ${focus === c.ref ? "bg-marker" : "bg-wash hover:bg-marker"}`} onClick={() => setFocus(c.ref)} title="Show the source line">{c.ref}</button>{open && <button className="rounded p-1 text-soft hover:bg-wash" aria-label={`Remove ${c.requirement}`} onClick={() => setClaims(claims.filter((_, k) => k !== i))}><X size={15} /></button>}</span></div>
              {open ? <textarea aria-label={`Claim for ${c.requirement}`} rows={2} className={`${inputCls} mt-1 text-sm`} value={c.claim} onFocus={() => setFocus(c.ref)} onChange={(e) => setClaims(claims.map((x, k) => (k === i ? { ...x, claim: e.target.value } : x)))} /> : <p className="text-sm">{c.claim}</p>}</li>))}</ul>
          <h3 className="mt-5 text-sm font-semibold">Gaps, stated openly</h3>
          {gaps.length ? <ul className="mt-2 space-y-2">{gaps.map((g, i) => <li key={i} className="flex gap-2">{open ? <input aria-label={`Gap ${i + 1}`} className={`${inputCls} text-sm`} value={g} onChange={(e) => setGaps(gaps.map((x, k) => (k === i ? e.target.value : x)))} /> : <span className="text-sm">{g}</span>}{open && <button className="rounded p-1 text-soft hover:bg-wash" aria-label={`Remove gap ${i + 1}`} onClick={() => setGaps(gaps.filter((_, k) => k !== i))}><X size={15} /></button>}</li>)}</ul> : <p className="mt-1 text-sm text-soft">None. Every must-have has a source line.</p>}
          {open && <Button small className="mt-3" onClick={() => setGaps([...gaps, ""])}><Plus size={14} aria-hidden />Add a gap</Button>}
        </Card>
      </div>
      <Card title="Submission email" side={<div className="flex gap-2"><Button small disabled={dirty} title={dirty ? "Save your changes first" : undefined} onClick={() => api.file(`/m3/pack/${id}/docx`, `${p.doc.job} submission.docx`).catch((e) => say(e.message, true))}><Download size={14} aria-hidden />Word</Button><Button small disabled={dirty} title={dirty ? "Save your changes first" : undefined} onClick={() => api.file(`/m3/pack/${id}/pdf`, "", true).catch((e) => say(e.message, true))}>Open PDF</Button></div>}>
        {dirty ? <Note tone="wait">Save your changes to the summary before you approve the email.</Note> : <InlineApproval id={id} />}
      </Card>
    </div>
  );
}
