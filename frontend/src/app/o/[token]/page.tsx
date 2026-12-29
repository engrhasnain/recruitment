"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Message, Public, usePublic } from "@/components/public";
import { Button, Field, inputCls } from "@/components/ui";
import { api, day } from "@/lib/api";

export default function OfferAnswer() {
  const { token } = useParams<{ token: string }>();
  const { data: d, error, setData } = usePublic(`/public/offer/${token}`);
  const [no, setNo] = useState(false);
  const [reason, setReason] = useState("");
  const [fail, setFail] = useState("");
  const [busy, setBusy] = useState("");
  if (error) return <Public><Message title="This page is not available">{error}</Message></Public>;
  if (!d) return <Public><p role="status">Loading…</p></Public>;
  const ext = d.kind === "extension";
  const send = async (answer: string) => {
    setBusy(answer);
    setFail("");
    try { const r = await api.post(`/public/offer/${token}`, { answer, reason }); setData({ ...d, status: r.status }); } catch (e) { setFail((e as Error).message); } finally { setBusy(""); }
  };
  if (d.status === "accepted" || d.status === "confirmed") return <Public agency={d.agency}><Message title="Thank you, that is a yes">{ext ? `${d.consultant} will confirm the new end date of ${day(d.new_end)} with you.` : `${d.consultant} will confirm the details and your start with you. Nothing changes until then.`}</Message></Public>;
  if (d.status === "declined") return <Public agency={d.agency}><Message title="Thank you for letting us know">{ext ? "The assignment ends on the planned date." : "We will keep looking for the right next assignment for you."}</Message></Public>;
  if (d.status !== "sent") return <Public agency={d.agency}><Message title="This has closed">Please contact {d.consultant} if you have a question.</Message></Public>;
  return (
    <Public agency={d.agency}>
      {ext ? <>
        <h1 className="text-2xl font-bold tracking-tight">Extend {d.worker}&apos;s assignment?</h1>
        <p className="mt-2 text-soft">{d.role} at {d.client}. It now ends on {day(d.current_end)}.</p>
        <div className="mt-5 rounded-lg border border-line bg-card p-5"><p>Extend by <strong>{d.weeks} weeks</strong>, to <strong>{day(d.new_end)}</strong>, on the same rate and shift.</p></div>
      </> : <>
        <h1 className="text-2xl font-bold tracking-tight">Hi {d.name}, here is your next assignment</h1>
        <div className="mt-5 space-y-1.5 rounded-lg border border-line bg-card p-5">
          <p className="text-lg font-semibold">{d.role}</p><p>{d.client}, {d.city}</p><p>Starts {day(d.start_date)}, for about {d.weeks} weeks</p><p>{d.shift}</p><p className="num font-medium">{d.pay}</p>
        </div>
      </>}
      {no ? (
        <form className="mt-5 space-y-4" onSubmit={(e) => { e.preventDefault(); send("decline"); }}><Field label="Can you tell us why? (optional)"><input className={inputCls} maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} /></Field><div className="flex gap-3"><Button type="submit" kind="main" busy={busy === "decline"}>Send</Button><Button onClick={() => setNo(false)}>Back</Button></div></form>
      ) : <div className="mt-5 grid gap-3"><Button kind="main" className="py-3" busy={busy === "accept"} disabled={!!busy} onClick={() => send("accept")}>{ext ? "Yes, extend it" : "Yes, I want it"}</Button><Button className="py-3" disabled={!!busy} onClick={() => setNo(true)}>{ext ? "No, end as planned" : "No, thank you"}</Button></div>}
      {fail && <p role="alert" className="mt-4 text-stop">{fail}</p>}
      <p className="mt-6 text-sm text-soft">Sent by {d.consultant}. {ext ? "Your answer goes straight to them." : "Saying yes does not commit you until your consultant confirms it with you."}</p>
    </Public>
  );
}
