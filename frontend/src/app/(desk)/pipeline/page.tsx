"use client";
import { useEffect, useState } from "react";
import { InlineApproval } from "@/components/approval";
import { Badge, Button, Card, Empty, Evidence, Fail, Field, inputCls, Loading, Note, Page, Region, Table } from "@/components/ui";
import { Any, api, COUNTRY, day, n, stamp } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

const REPLIES = ["Yes, good timing. Can you call me on Thursday?", "Not right now, try again next quarter.", "I am out of the office until Monday.", "Please remove me from your list."];

export default function Pipeline() {
  const { me, region } = useApp();
  const { data, error, reload } = useLoad(`/m1/lapsed${region ? `?region=${region}` : ""}`);
  const [id, setId] = useState<number | null>(null);
  const [shown, setShown] = useState(15);
  useEffect(() => setId(null), [region]);
  return (
    <Page title="Client pipeline" lead="Past clients who stopped hiring through you, ranked by what they were worth, how long they have been quiet and whether they show signs of hiring again.">
      {error ? <Fail text={error} retry={reload} /> : !data ? <Loading /> : (
        <>
          <p className="text-sm text-soft">Checked {n(data.placements_scanned)} placements in {data.seconds} seconds. {data.found} clients have been quiet for {data.months} months or more{data.found > data.clients.length ? `, top ${data.clients.length} shown` : ""}.</p>
          {id && <ClientPanel id={id} close={() => setId(null)} canDraft={me.user.role === "consultant"} />}
          <Card flush>
            {!data.clients.length ? <Empty>No quiet clients in this region.</Empty> : (
              <Table head={["Rank", "Client", "Why now", { t: "Fees paid", right: true }, "Last contact", "Owner", ""]}>
                {data.clients.slice(0, shown).map((c: Any) => (
                  <tr key={c.id} className={id === c.id ? "bg-brand-tint" : ""}>
                    <td className="num font-semibold">{c.rank}</td>
                    <td><span className="font-semibold">{c.name}</span><span className="mt-1 flex flex-wrap items-center gap-2 text-sm text-soft"><Region code={c.country} />{c.sector}</span></td>
                    <td className="min-w-64">{c.reason}.{c.signal && <span className="mt-0.5 block text-sm text-soft">{c.signal.source}, {day(c.signal.seen_on)}</span>}</td>
                    <td className="num text-right">{c.fees_text}</td><td className="whitespace-nowrap">{day(c.last_contact)}</td><td className="whitespace-nowrap">{c.owner}</td>
                    <td className="text-right"><Button small onClick={() => { setId(c.id); window.scrollTo({ top: 0, behavior: "smooth" }); }}>Open</Button></td>
                  </tr>
                ))}
              </Table>
            )}
            {shown < data.clients.length && <div className="border-t border-line p-3 text-center"><Button small onClick={() => setShown(50)}>Show all {data.clients.length}</Button></div>}
          </Card>
        </>
      )}
    </Page>
  );
}

function ClientPanel({ id, close, canDraft }: { id: number; close: () => void; canDraft: boolean }) {
  const { me } = useApp();
  const { data: c, error } = useLoad(`/m1/clients/${id}`, [id]);
  const { busy, run } = useAct();
  const [contact, setContact] = useState<number | null>(null);
  const [draft, setDraft] = useState<number | null>(null);
  const [test, setTest] = useState<Any>(null);
  const [reply, setReply] = useState(REPLIES[0]);
  useEffect(() => { setContact(null); setDraft(null); setTest(null); }, [id]);
  if (error) return <Fail text={error} />;
  if (!c) return <Loading />;
  const k = c.contacts.find((x: Any) => x.id === contact) ?? c.contacts[0];
  const mail = k.channel === "email";
  const tryRegion = (r: string) => run(`r${r}`, async () => { setTest(await api.post("/m1/preview", { contact_id: k.id, preview_country: r })); }, true);
  return (
    <Card title={<span className="flex flex-wrap items-center gap-2">{c.name}<Region code={c.country} /></span>} side={<Button small onClick={close}>Close</Button>}>
      <div className="grid gap-6 lg:grid-cols-3">
        <div><h3 className="text-sm font-semibold">Past placements</h3><ul className="mt-2 space-y-1.5 text-sm">{c.placements.slice(0, 5).map((p: Any) => <li key={p.id} className="flex justify-between gap-3"><span>{p.title}<span className="text-soft">, {day(p.date)}</span></span><span className="num">{p.fee}</span></li>)}</ul></div>
        <div><h3 className="text-sm font-semibold">Hiring signals</h3>{c.signals.length ? <ul className="mt-2 space-y-2 text-sm">{c.signals.map((s: Any) => <li key={s.id}>{s.headline}<span className="block text-soft">{s.source}, {day(s.seen_on)}</span></li>)}</ul> : <p className="mt-2 text-sm text-soft">No signal found. The draft will use the past placement only.</p>}</div>
        <fieldset><legend className="text-sm font-semibold">Contact</legend>{c.contacts.map((x: Any) => (
          <label key={x.id} className="mt-2 flex gap-2 text-sm"><input type="radio" name="contact" className="mt-1 accent-brand" checked={k.id === x.id} onChange={() => { setContact(x.id); setDraft(null); setTest(null); }} /><span><span className="font-medium">{x.name}</span>, {x.role}{x.sole_trader && " (sole trader)"}<span className="block text-soft">{x.touches} of {c.max_touches} messages sent</span><span className="block text-soft">{x.phone || "No phone number on file"}</span></span></label>))}
          {canDraft && !k.phone && k.channel !== "blocked" && <Button small className="mt-2" busy={busy === "phone"} disabled={!!busy} onClick={() => run("phone", async () => { const r = await api.post(`/m1/contacts/${k.id}/lookup`); return r.found ? `Phone number added to the ATS. Source: ${r.source}.` : "The provider has no number for this contact."; })}>Look up phone number</Button>}</fieldset>
      </div>
      <div className="mt-5 border-t border-line pt-5">
        <Note tone={mail ? "brand" : k.channel === "blocked" ? "stop" : "link"}><strong>{mail ? "Email allowed." : k.channel === "blocked" ? "Do not contact." : "LinkedIn or phone task, not email."}</strong> {k.why}</Note>
        {canDraft && (
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Button kind="main" busy={busy === "draft"} disabled={!!busy || k.channel === "blocked" || k.pending > 0} onClick={() => run("draft", async () => { setTest(null); setDraft((await api.post("/m1/draft", { contact_id: k.id })).approval_id); })}>{mail ? "Draft email" : "Draft LinkedIn task"}</Button>
            {k.pending > 0 && !draft && <span className="text-sm text-soft">A draft for {k.name} is already in Approvals.</span>}
            <span className="ml-auto flex flex-wrap items-center gap-1.5 text-sm"><span className="text-soft">What if this contact were in</span>{Object.keys(me.regions).map((r) => <Button key={r} small busy={busy === `r${r}`} disabled={!!busy} aria-pressed={test?.country === r} onClick={() => tryRegion(r)}>{COUNTRY[r]}</Button>)}</span>
          </div>
        )}
        {test && (
          <div className="mt-4 rounded-md border border-dashed border-link p-4">
            <div className="flex flex-wrap items-center gap-2"><Badge tone="link">Preview only, nothing saved</Badge><span className="font-semibold">{COUNTRY[test.country]} rules: {test.channel === "email" ? "email draft" : test.channel === "blocked" ? "blocked" : "LinkedIn task"}</span></div>
            <p className="mt-2 text-sm text-soft">{test.why}</p>
            {test.body && <div className="mt-3 grid gap-5 lg:grid-cols-[1.35fr_1fr]"><p className="whitespace-pre-wrap rounded-md border border-line p-4">{test.subject && <strong className="mb-2 block">{test.subject}</strong>}{test.body}</p><div className="rounded-md bg-page p-4"><Evidence items={test.evidence} /></div></div>}
          </div>
        )}
        {draft && <div className="mt-5"><InlineApproval id={draft} /></div>}
        {k.touches > 0 && canDraft && k.channel !== "blocked" && (
          <div className="mt-5 flex flex-wrap items-end gap-3 rounded-md bg-page p-4">
            <div className="min-w-64 flex-1"><Field label={`Simulate a reply from ${k.name}`}><input className={inputCls} list="replies" value={reply} onChange={(e) => setReply(e.target.value)} /><datalist id="replies">{REPLIES.map((r) => <option key={r} value={r} />)}</datalist></Field></div>
            <div className="flex flex-wrap gap-1.5">{["Interested", "Not now", "Away", "Opt out"].map((l, i) => <Button key={l} small onClick={() => setReply(REPLIES[i])}>{l}</Button>)}</div>
            <Button kind="main" disabled={!!busy || !reply.trim()} busy={busy === "reply"} onClick={() => run("reply", async () => { const r = await api.post("/m1/replies", { email: k.email, text: reply }); return `${r.label}. ${r.result}`; })}>Receive reply</Button>
          </div>
        )}
        {!!c.messages.length && <div className="mt-5"><h3 className="text-sm font-semibold">Conversation</h3><ul className="mt-2 space-y-2 text-sm">{c.messages.map((m: Any) => <li key={m.id} className="flex flex-wrap gap-x-3 gap-y-1"><span className="text-soft">{stamp(m.at)}</span><span className="font-medium">{m.direction === "out" ? "Sent" : "Received"}</span>{m.label && <Badge tone={m.label === "Unsubscribe" ? "stop" : "brand"}>{m.label}</Badge>}<span className="min-w-0 flex-1 truncate">{m.direction === "out" ? m.subject : m.body}</span></li>)}</ul></div>}
      </div>
    </Card>
  );
}
