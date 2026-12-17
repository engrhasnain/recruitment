"use client";
import { useEffect, useState } from "react";
import { InlineApproval } from "@/components/approval";
import { Badge, Button, Card, Fail, Field, inputCls, Loading, Note, Page, Region } from "@/components/ui";
import { Any, api, n } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

export default function Intake() {
  const { me } = useApp();
  const { data: samples, error } = useLoad<Any[]>("/m4/samples");
  const { busy, run } = useAct();
  const [pick, setPick] = useState(0);
  const [text, setText] = useState("");
  const [b, setB] = useState<Any>(null);
  useEffect(() => { if (samples && !text) setText(samples[0].text); }, [samples, text]);
  const can = me.user.role === "consultant";
  return (
    <Page title="Job intake and ads" lead="Turns a messy intake call into a structured brief, three ads, screening questions and a search string. Anything the client did not say is listed as a question, not filled in.">
      {error ? <Fail text={error} /> : !samples ? <Loading /> : (
        <Card title="Intake notes">
          <div className="flex flex-wrap gap-1.5">{samples.map((s, i) => <Button key={i} small kind={pick === i ? "main" : "quiet"} aria-pressed={pick === i} onClick={() => { setPick(i); setText(s.text); setB(null); }}>{s.label}</Button>)}</div>
          <textarea aria-label="Intake notes" rows={9} className={`${inputCls} mt-3 text-sm`} value={text} onChange={(e) => setText(e.target.value)} />
          <div className="mt-3 flex flex-wrap items-center gap-3"><Button kind="main" disabled={!can || !text.trim() || !!busy} busy={busy === "brief"} onClick={() => run("brief", async () => { const r = await api.post("/m4/briefs", { text, client_id: samples[pick].client.id }); setB(r); return `Brief ready in ${r.seconds} seconds.`; })}>Build the brief</Button><span className="text-sm text-soft">For {samples[pick].client.name}. {can ? "Edit the notes or paste your own." : "A consultant can build briefs."}</span></div>
        </Card>)}
      {b && <Brief key={b.id} b={b} setB={setB} />}
    </Page>
  );
}

function Brief({ b, setB }: { b: Any; setB: (b: Any) => void }) {
  const { busy, run } = useAct();
  const [ad, setAd] = useState(0);
  const [edit, setEdit] = useState(b.ads[0].text);
  const [lo, setLo] = useState("");
  const [hi, setHi] = useState("");
  const [appr, setAppr] = useState<number | null>(null);
  useEffect(() => setEdit(b.ads[ad].text), [b, ad]);
  const f = b.brief, cur = b.ads[ad];
  const src = (r?: string) => (r?.startsWith("INTAKE:") ? b.lines[Number(r.split(":")[1]) - 1] : undefined);
  const Row = ({ label, value, r }: { label: string; value: React.ReactNode; r?: string }) => <div className="grid grid-cols-[130px_1fr] gap-3 py-1.5 text-sm"><dt className="text-soft">{label}</dt><dd title={src(r)}>{value ?? <Badge tone="wait">Not stated</Badge>} {r && value && <span className="font-mono text-[12px] text-soft">{r}</span>}</dd></div>;
  return (
    <>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title={<span className="flex items-center gap-2">Brief<Region code={b.country} /></span>} side={b.status === "draft" ? <Button small kind="main" busy={busy === "ok"} disabled={!!busy} onClick={() => run("ok", async () => { setB(await api.post(`/m4/briefs/${b.id}/approve`)); return "Brief approved and job opened."; })}>Approve brief</Button> : <Badge tone="brand">Approved, job {b.job_id}</Badge>}>
          <dl className="divide-y divide-line">
            <Row label="Job title" value={f.title} r={f.refs.title} />
            <Row label="Must have" value={f.must.length ? f.must.map((x: Any) => x.text).join(", ") : null} r={f.must[0]?.ref} />
            <Row label="Nice to have" value={f.nice.length ? f.nice.map((x: Any) => x.text).join(", ") : null} r={f.nice[0]?.ref} />
            <Row label="Experience" value={f.min_years ? `${f.min_years}+ years` : null} r={f.refs.min_years} />
            <Row label="Pay range" value={f.salary_min ? `${b.currency}${n(f.salary_min)} to ${b.currency}${n(f.salary_max)}` : null} r={f.refs.salary_min} />
            <Row label="Location" value={f.city} r={f.refs.city} /><Row label="Remote policy" value={f.remote} r={f.refs.remote} /><Row label="Start" value={f.start} r={f.refs.start} /><Row label="Interviews" value={f.process} r={f.refs.process} />
          </dl>
          {!!f.open_questions.length && <div className="mt-4 rounded-md bg-wait-tint p-4 text-sm"><p className="font-semibold text-wait">Ask the client</p><ul className="mt-1 list-disc pl-5">{f.open_questions.map((q: string) => <li key={q}>{q}</li>)}</ul></div>}
        </Card>
        <Card title="Screening questions and search">
          <p className="mb-3 text-sm text-soft">The candidate chat asks exactly these questions once you approve the brief.</p>
          {b.status === "draft" && f.must.length > 1 && <div className="mb-3"><Field label="Ask for an example of"><select className={inputCls} value={f.screen_skill ?? f.must[0].text} disabled={!!busy} onChange={(e) => run("skill", async () => setB(await api.patch(`/m4/briefs/${b.id}`, { screen_skill: e.target.value })), true)}>{f.must.map((x: Any) => <option key={x.text}>{x.text}</option>)}</select></Field></div>}
          <ol className="list-decimal space-y-1.5 pl-5 text-sm">{b.screening.map((q: string) => <li key={q}>{q}</li>)}</ol>
          <h3 className="mt-4 text-sm font-semibold">Search string</h3><p className="mt-1 break-words rounded bg-page p-3 font-mono text-[13px]">{b.search || "Needs a job title first."}</p>
          {b.job_id && <p className="mt-4 text-sm"><a className="font-medium text-link underline" href={`/chat/${b.job_id}`} target="_blank" rel="noreferrer">Open the candidate chat for this job</a></p>}
        </Card>
      </div>
      <Card title="Job ad" side={<div className="flex gap-1.5">{b.ads.map((a: Any, i: number) => <Button key={a.name} small kind={ad === i ? "main" : "quiet"} aria-pressed={ad === i} onClick={() => setAd(i)}>{a.name}{a.flags.length ? ` (${a.flags.length})` : ""}</Button>)}</div>}>
        {b.blocked && (
          <div className="mb-4 rounded-md bg-stop-tint p-4"><p className="font-semibold text-stop">This ad cannot be exported yet</p><p className="mt-1 text-sm">{b.blocked}</p>
            <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); run("pay", async () => { setB(await api.patch(`/m4/briefs/${b.id}`, { salary_min: Number(lo), salary_max: Number(hi) })); return "Pay range added to the brief and every ad."; }); }}><div className="w-36"><Field label={`From (${b.currency})`}><input required type="number" min={1} className={inputCls} value={lo} onChange={(e) => setLo(e.target.value)} /></Field></div><div className="w-36"><Field label={`To (${b.currency})`}><input required type="number" min={1} className={inputCls} value={hi} onChange={(e) => setHi(e.target.value)} /></Field></div><Button type="submit" busy={busy === "pay"}>Add pay range</Button></form></div>)}
        <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
          <textarea aria-label="Ad text" rows={ad === 0 ? 20 : 6} disabled={b.status === "published"} className={`${inputCls} text-sm`} value={edit} onChange={(e) => setEdit(e.target.value)} />
          <div className="space-y-3">
            <h3 className="text-sm font-semibold">Language check</h3>
            {edit !== cur.text ? <Note>You changed the text. Save it to check the wording again.</Note> : cur.flags.length ? <ul className="space-y-2 text-sm">{cur.flags.map((x: Any, i: number) => <li key={i}><Badge tone="wait">{x.kind}</Badge> <mark>{x.phrase}</mark> {x.suggestion.startsWith("(") ? x.suggestion.slice(1, -1) : <>try &ldquo;{x.suggestion}&rdquo;</>}</li>)}</ul> : <p className="text-sm text-soft">No flagged wording found. The check uses a word list, so read the ad yourself too.</p>}
            <div className="flex flex-wrap gap-2 pt-2">
              {edit !== cur.text && <Button small kind="main" busy={busy === "ad"} onClick={() => run("ad", async () => { setB(await api.patch(`/m4/briefs/${b.id}`, { ad_index: ad, ad_text: edit })); return "Ad saved."; })}>Save text</Button>}
              {edit === cur.text && !!cur.flags.length && <Button small busy={busy === "fix"} onClick={() => run("fix", async () => { setB(await api.patch(`/m4/briefs/${b.id}`, { ad_index: ad, use_neutral: true })); return "Neutral wording applied. Read it through before publishing."; })}>Use neutral wording</Button>}
              <Button small kind="main" disabled={b.status !== "approved" || !!b.blocked || edit !== cur.text || !!busy || !!appr} busy={busy === "pub"} onClick={() => run("pub", async () => setAppr((await api.post(`/m4/briefs/${b.id}/publish`, { ad_index: ad })).approval_id))}>Send ad for approval</Button>
            </div>
            {b.status === "draft" && <p className="text-sm text-soft">Approve the brief before publishing an ad.</p>}
          </div>
        </div>
        {appr && <div className="mt-5 border-t border-line pt-5"><InlineApproval id={appr} onDone={() => { setAppr(null); api.get(`/m4/briefs/${b.id}`).then(setB); }} /></div>}
      </Card>
    </>
  );
}
