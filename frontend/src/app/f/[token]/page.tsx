"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Message, Public, usePublic } from "@/components/public";
import { Button, Field, inputCls } from "@/components/ui";
import { api, day } from "@/lib/api";

const DONE: Record<string, [string, string]> = { interested: ["Thank you, we will keep them warm", "Your consultant will call you about the next step."], interview: ["Great, we will set it up", "The candidate gets a link showing only times that are free in your calendar too."], passed: ["Thank you for telling us", "Your reason goes straight to your consultant, so the next person is a better fit."] };

export default function Feedback() {
  const { token } = useParams<{ token: string }>();
  const { data: d, error, setData } = usePublic(`/public/feedback/${token}`);
  const [pass, setPass] = useState(false);
  const [reason, setReason] = useState("");
  const [fail, setFail] = useState("");
  const [busy, setBusy] = useState("");
  const send = async (choice: string) => {
    setBusy(choice);
    setFail("");
    try { const r = await api.post(`/public/feedback/${token}`, { choice, reason }); setData({ ...d, status: r.status }); setPass(false); } catch (e) { setFail((e as Error).message); } finally { setBusy(""); }
  };
  if (error) return <Public><Message title="This page is not available">{error}</Message></Public>;
  if (!d) return <Public><p role="status">Loading…</p></Public>;
  const done = DONE[d.status];
  return (
    <Public agency={d.agency}>
      {done ? <><Message title={done[0]}>{done[1]}</Message><p className="mt-6 text-center"><button className="text-link underline" onClick={() => setData({ ...d, status: "awaiting" })}>Change my answer</button></p></> : (
        <>
          <h1 className="text-2xl font-bold tracking-tight">Hi {d.contact}, what do you think of {d.candidate}?</h1>
          <p className="mt-2 text-soft">Sent by {d.consultant} on {day(d.sent_at)} for your {d.job} role.</p>
          <div className="mt-5 rounded-lg border border-line bg-card p-5"><p className="font-semibold">{d.title ?? d.job}, {d.years} years of experience</p><p className="mt-1">{d.skills.join(", ")}</p></div>
          {pass ? (
            <form className="mt-5 space-y-4" onSubmit={(e) => { e.preventDefault(); send("passed"); }}><Field label="What was the main reason?"><select required className={inputCls} value={reason} onChange={(e) => setReason(e.target.value)}><option value="">Choose…</option>{d.reasons.map((r: string) => <option key={r}>{r}</option>)}</select></Field><div className="flex gap-3"><Button type="submit" kind="main" busy={busy === "passed"}>Send</Button><Button onClick={() => setPass(false)}>Back</Button></div></form>
          ) : <div className="mt-5 grid gap-3"><Button kind="main" className="py-3" busy={busy === "interview"} disabled={!!busy} onClick={() => send("interview")}>I want to interview</Button><Button className="py-3" busy={busy === "interested"} disabled={!!busy} onClick={() => send("interested")}>Interested, call me</Button><Button className="py-3" disabled={!!busy} onClick={() => setPass(true)}>Not this one</Button></div>}
          {fail && <p role="alert" className="mt-4 text-stop">{fail}</p>}
        </>)}
    </Public>
  );
}
