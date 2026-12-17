"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { InlineApproval } from "@/components/approval";
import { Badge, Button, Card, Empty, Fail, Field, inputCls, Loading, Note, Page, Region, Table } from "@/components/ui";
import { Any, api, COUNTRY, day } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

export default function Offers() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

function Inner() {
  const { me, region } = useApp();
  const { data, error, reload } = useLoad("/m7/placements");
  const [id, setId] = useState<number | null>(Number(useSearchParams().get("id")) || null);
  const [add, setAdd] = useState(false);
  const rows: Any[] = (data?.placements ?? []).filter((p: Any) => !region || p.country === region);
  return (
    <Page title="Offers and guarantees" lead="Keeps in touch between yes and day one, shows when a placement starts to wobble, and counts down every guarantee."
      side={me.user.role === "consultant" && <Button kind="main" onClick={() => setAdd(!add)}>{add ? "Close" : "Record accepted offer"}</Button>}>
      {add && <NewOffer done={(x) => { setAdd(false); setId(x); }} />}
      {error ? <Fail text={error} retry={reload} /> : !data ? <Loading /> : (
        <>
          {id && <Detail key={id} id={id} close={() => setId(null)} />}
          <Card flush title={`${rows.length} placements inside their guarantee`}>
            {!rows.length ? <Empty>No active placement{region ? ` in ${COUNTRY[region]}` : ""}.</Empty> : (
              <Table head={["Candidate", "Client", "Start date", "Guarantee", "Risk", ""]}>
                {rows.map((p) => (
                  <tr key={p.id} className={id === p.id ? "bg-brand-tint" : ""}><td><span className="font-medium">{p.candidate}</span><span className="block text-sm text-soft">{p.title}</span></td><td>{p.client}<span className="mt-1 block"><Region code={p.country} /></span></td>
                    <td className="whitespace-nowrap">{day(p.start_date)}<span className="block text-sm text-soft">{p.stage}{p.start_moved && ", moved"}</span></td>
                    <td className="whitespace-nowrap"><span className="num font-medium">{p.days_left} days left</span><span className="block text-sm text-soft">Ends {day(p.guarantee_end)}</span>{p.ending_soon && <Badge tone="wait">Ends within 14 days</Badge>}</td>
                    <td className="min-w-56">{p.risk ? <><Badge tone={p.risk >= 50 ? "stop" : "wait"}>Risk {p.risk}</Badge><span className="mt-1 block text-sm">{p.signals[0].detail}</span></> : <span className="text-soft">No signals</span>}</td>
                    <td className="text-right"><Button small onClick={() => { setId(p.id); window.scrollTo({ top: 0, behavior: "smooth" }); }}>Open</Button></td></tr>))}
              </Table>)}
          </Card>
        </>)}
    </Page>
  );
}

function NewOffer({ done }: { done: (id: number) => void }) {
  const { data } = useLoad("/m6/submissions");
  const { busy, run } = useAct();
  const subs: Any[] = data?.submissions.filter((s: Any) => s.status === "interview") ?? [];
  const [sub, setSub] = useState("");
  const [salary, setSalary] = useState("");
  const [days, setDays] = useState("35");
  return (
    <Card title="Record an accepted offer">
      <form className="grid items-end gap-4 md:grid-cols-[2fr_1fr_1fr_auto]" onSubmit={(e) => { e.preventDefault(); run("offer", async () => { const r = await api.post("/m7/offer-accepted", { submission_id: Number(sub), salary: Number(salary), start_in_days: Number(days) }); done(r.id); return `${r.touchpoints.length} touchpoints planned.`; }); }}>
        <Field label="Candidate at interview stage"><select required className={inputCls} value={sub} onChange={(e) => setSub(e.target.value)}><option value="">Choose…</option>{subs.map((s) => <option key={s.id} value={s.id}>{s.candidate}, {s.job}, {s.client}</option>)}</select></Field>
        <Field label="Agreed salary"><input required type="number" min={1} className={inputCls} value={salary} onChange={(e) => setSalary(e.target.value)} /></Field>
        <Field label="Starts in (days)"><input required type="number" min={1} max={365} className={inputCls} value={days} onChange={(e) => setDays(e.target.value)} /></Field>
        <Button type="submit" kind="main" busy={busy === "offer"}>Save and plan</Button>
      </form>
    </Card>
  );
}

function Detail({ id, close }: { id: number; close: () => void }) {
  const { me } = useApp();
  const { data: p, error } = useLoad(`/m7/placements/${id}`);
  const { busy, run } = useAct();
  const [draft, setDraft] = useState<number | null>(null);
  const [talk, setTalk] = useState<Any>(null);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { if (talk) ref.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [talk]);
  if (error) return <Fail text={error} />;
  if (!p) return <Loading />;
  const can = me.user.role === "consultant", today = me.now.slice(0, 10);
  const next = p.touchpoints.find((t: Any) => t.status === "planned" || t.status === "missed")?.id;
  return (
    <Card title={<span className="flex flex-wrap items-center gap-2">{p.candidate}<span className="font-normal text-soft">{p.title}, {p.client}</span><Region code={p.country} /></span>} side={<Button small onClick={close}>Close</Button>}>
      <div className="grid gap-6 lg:grid-cols-[1fr_1.5fr]">
        <div className="space-y-4">
          {p.risk ? <div className="rounded-md bg-stop-tint p-4"><p className="font-semibold text-stop">Risk {p.risk} of 100</p><ul className="mt-2 space-y-2 text-sm">{p.signals.map((s: Any, i: number) => <li key={i} className="flex justify-between gap-3"><span><mark>{s.detail}</mark><span className="block text-soft">Seen {day(s.date)}</span></span><span className="num text-soft">+{s.weight}</span></li>)}</ul><p className="mt-3 text-[13px] text-soft">Only things that happened are counted. The score never guesses at mood or personality.</p></div> : <Note tone="brand">No risk signals recorded.</Note>}
          <dl className="grid grid-cols-2 gap-3 text-sm"><div><dt className="text-soft">Accepted</dt><dd className="font-medium">{day(p.accepted_on)}</dd></div><div><dt className="text-soft">Start date</dt><dd className="font-medium">{day(p.start_date)}</dd></div><div><dt className="text-soft">Guarantee ends</dt><dd className="font-medium">{day(p.guarantee_end)}</dd></div><div><dt className="text-soft">Days left</dt><dd className="num font-medium">{p.days_left}</dd></div></dl>
          {can && <Button busy={busy === "talk"} disabled={!!busy} onClick={() => run("talk", async () => setTalk(await api.post(`/m7/placements/${id}/talking-points`)), true)}>Prepare for a counter-offer</Button>}
        </div>
        <ol className="space-y-0">{p.touchpoints.map((t: Any) => (
          <li key={t.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-l-2 border-line py-2 pl-4"><div className="min-w-0 flex-1"><p className="font-medium">{t.kind} <span className="font-normal text-soft">{day(t.due_on)}</span></p><p className="text-sm text-soft">{t.purpose}</p></div>
            {t.status === "done" ? <Badge>Done</Badge> : t.status === "drafted" ? <Badge tone="wait">Draft waiting</Badge> : <>{t.status === "missed" ? <Badge tone="stop">Missed</Badge> : t.due_on < today && <Badge tone="wait">Overdue</Badge>}{can && <span className="flex gap-2"><Button small kind={t.id === next ? "main" : "quiet"} disabled={!!busy} busy={busy === `t${t.id}`} onClick={() => run(`t${t.id}`, async () => setDraft((await api.post(`/m7/touchpoints/${t.id}/draft`)).approval_id))}>Draft message</Button><Button small disabled={!!busy} onClick={() => run(`c${t.id}`, async () => { await api.post(`/m7/touchpoints/${t.id}/call`); return "Logged as a call."; })}>I called</Button></span>}</>}</li>))}</ol>
      </div>
      {talk && <div ref={ref} className="mt-5 rounded-md bg-page p-4"><h3 className="font-semibold">Talking points, from what {p.candidate.split(" ")[0]} told you</h3>{talk.gap ? <p className="mt-2">{talk.gap}</p> : <ul className="mt-2 list-disc space-y-1.5 pl-5">{talk.points.map((x: string) => <li key={x}>{x}</li>)}</ul>}</div>}
      {draft && <div className="mt-5 border-t border-line pt-5"><InlineApproval id={draft} /></div>}
    </Card>
  );
}
