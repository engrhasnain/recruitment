"use client";
import { useState } from "react";
import { Badge, Button, Card, Empty, Fail, inputCls, Loading, Note, Page, Region } from "@/components/ui";
import { Any, api, COUNTRY, stamp } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

const S: Record<string, [string, "brand" | "wait" | "plain" | "link"]> = { in_progress: ["Chatting now", "link"], ready_for_review: ["Ready for review", "brand"], needs_review: ["Needs a closer look", "wait"], human_requested: ["Asked for a person", "wait"], moved_forward: ["Moved forward", "brand"], closed_by_consultant: ["Closed by a consultant", "plain"] };
const MARK = ["Unclear", "Partly", "Fits"];

export default function Screening() {
  const { me, region } = useApp();
  const { data: chats, error, reload } = useLoad<Any[]>("/m5/chats");
  const { data: jobs } = useLoad<Any[]>(`/m2/jobs${region ? `?region=${region}` : ""}`);
  const [job, setJob] = useState("");
  const [id, setId] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const { busy, run } = useAct();
  const rows = chats?.filter((c) => !region || c.country === region) ?? [];
  const c = rows.find((x) => x.id === id) ?? rows[0];
  const jid = jobs?.some((j) => String(j.id) === job) ? job : String(jobs?.[0]?.id ?? "");
  const decide = (decision: string) => run(decision, async () => { await api.post(`/m5/chats/${c.id}/decide`, { decision, note }); setNote(""); return decision === "forward" ? `${c.name} moved forward.` : `Conversation with ${c.name} closed.`; });
  return (
    <Page title="Candidate screening" lead="Answers new applicants within seconds, day or night, using a script you approved. It scores answers and shows them to you. It cannot reject anyone."
      side={<><select aria-label="Job for the chat" className={`${inputCls} !w-72`} value={jid} onChange={(e) => setJob(e.target.value)}>{jobs?.map((j) => <option key={j.id} value={j.id}>{j.title}, {j.city} ({COUNTRY[j.country]})</option>)}</select><a href={`/chat/${jid}`} target="_blank" rel="noreferrer" className="rounded-md bg-brand px-4 py-2 font-medium text-white hover:bg-brand-dark">Open as a candidate</a><Button onClick={reload}>Refresh</Button></>}>
      {error ? <Fail text={error} retry={reload} /> : !chats ? <Loading /> : !rows.length ? <Card><Empty>No conversations yet. Choose a job and open the chat as a candidate to see it from their side.</Empty></Card> : (
        <div className="grid gap-5 lg:grid-cols-[320px_minmax(0,1fr)]">
          <Card flush title="Conversations"><ul className="divide-y divide-line">{rows.map((x) => <li key={x.id}><button aria-pressed={c.id === x.id} onClick={() => setId(x.id)} className={`w-full px-5 py-3 text-left ${c.id === x.id ? "bg-brand-tint" : "hover:bg-page"}`}><span className="flex items-center justify-between gap-2"><span className="font-medium">{x.name}</span><span className="num text-sm">{x.points}/{x.max}</span></span><span className="block text-sm text-soft">{x.job}</span><span className="mt-1 block"><Badge tone={S[x.status][1]}>{S[x.status][0]}</Badge></span></button></li>)}</ul></Card>
          <Card title={<span className="flex flex-wrap items-center gap-2">{c.name}<span className="font-normal text-soft">{c.job}, {c.client}</span><Region code={c.country} /></span>} side={<Badge tone={S[c.status][1]}>{S[c.status][0]}</Badge>}>
            <div className="grid gap-6 xl:grid-cols-2">
              <div><h3 className="text-sm font-semibold">Score and evidence</h3><p className="text-[13px] text-soft">{c.rubric_by ? `Rubric approved by ${c.rubric_by}.` : "No rubric approval on record."} Script {c.script}.</p>
                {c.scores.length ? <ul className="mt-3 space-y-3 text-sm">{c.scores.map((s: Any) => <li key={s.step}><p className="flex justify-between gap-2"><span className="font-medium">{s.label}</span><span className="text-soft">{MARK[s.points]} ({s.points}/{s.max})</span></p><p><mark>&ldquo;{s.quote}&rdquo;</mark></p><p className="text-soft">{s.reason}</p></li>)}</ul> : <p className="mt-3 text-sm text-soft">No answers scored yet.</p>}</div>
              <div><h3 className="text-sm font-semibold">Full conversation</h3><ul className="mt-3 max-h-[460px] space-y-2 overflow-y-auto text-sm">{c.messages.map((m: Any, i: number) => <li key={i} className={m.from === "candidate" ? "ml-8 rounded-md bg-brand-tint p-3" : "mr-8 rounded-md bg-page p-3"}><span className="block text-[12px] text-soft">{m.from === "candidate" ? c.name : "AI assistant"}, {stamp(m.at)}</span>{m.text}</li>)}</ul></div>
            </div>
            {me.user.role === "consultant" && !["moved_forward", "closed_by_consultant", "in_progress"].includes(c.status) && <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-line pt-4"><input aria-label="Note" placeholder="Your note (needed to close)" className={`${inputCls} min-w-56 flex-1 !w-auto`} value={note} onChange={(e) => setNote(e.target.value)} /><Button kind="main" busy={busy === "forward"} disabled={!!busy} onClick={() => decide("forward")}>Move forward</Button><Button busy={busy === "close"} disabled={!!busy || !note.trim()} onClick={() => decide("close")}>Close conversation</Button></div>}
            {c.status === "needs_review" && <div className="mt-4"><Note tone="wait">Some answers were unclear or outside the rubric. The candidate has only been told that a consultant will read their answers.</Note></div>}
          </Card>
        </div>)}
    </Page>
  );
}
