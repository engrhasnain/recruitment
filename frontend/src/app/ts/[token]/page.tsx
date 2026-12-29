"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Message, Public, usePublic } from "@/components/public";
import { Button, Field, inputCls } from "@/components/ui";
import { api, day } from "@/lib/api";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function ApproveTimesheet() {
  const { token } = useParams<{ token: string }>();
  const { data: d, error, setData } = usePublic(`/public/timesheet/${token}`);
  const [query, setQuery] = useState(false);
  const [note, setNote] = useState("");
  const [fail, setFail] = useState("");
  const [busy, setBusy] = useState("");
  if (error) return <Public><Message title="This page is not available">{error}</Message></Public>;
  if (!d) return <Public><p role="status">Loading…</p></Public>;
  const send = async (decision: string) => {
    setBusy(decision);
    setFail("");
    try { const r = await api.post(`/public/timesheet/${token}`, { decision, note }); setData({ ...d, status: r.status, note }); setQuery(false); } catch (e) { setFail((e as Error).message); } finally { setBusy(""); }
  };
  const unit = d.unit === "day" ? "days" : "hours";
  return (
    <Public agency={d.agency}>
      {d.status === "approved" ? <Message title="Thank you, it is approved">The timesheet goes on your next invoice.</Message>
        : d.status === "queried" ? <Message title="Thank you, we will look into it">Your note went to the consultant: “{d.note}”. They will send a corrected timesheet for approval.</Message>
          : d.status === "void" ? <Message title="This timesheet was cancelled">Nothing more is needed from you.</Message> : (
        <>
          <h1 className="text-2xl font-bold tracking-tight">Approve {d.worker}&apos;s timesheet</h1>
          <p className="mt-2 text-soft">{d.role} at {d.client}, week ending {day(d.week_ending)}.</p>
          <div className="mt-5 rounded-lg border border-line bg-card p-5">
            <div className="grid grid-cols-7 gap-1 text-center text-sm">{DAYS.map((n, i) => <div key={n}><p className="text-soft">{n}</p><p className="num mt-1 font-medium">{d.days[i] || "–"}</p></div>)}</div>
            <p className="mt-4 border-t border-line pt-3">Total: <strong className="num">{d.hours.toLocaleString("en-GB")} {unit}</strong></p>
          </div>
          {query ? (
            <form className="mt-5 space-y-4" onSubmit={(e) => { e.preventDefault(); send("query"); }}><Field label="What is wrong?"><textarea required rows={3} maxLength={300} className={inputCls} value={note} onChange={(e) => setNote(e.target.value)} placeholder="For example: Friday was a half day" /></Field><div className="flex gap-3"><Button type="submit" kind="main" busy={busy === "query"}>Send</Button><Button onClick={() => setQuery(false)}>Back</Button></div></form>
          ) : <div className="mt-5 grid gap-3"><Button kind="main" className="py-3" busy={busy === "approve"} disabled={!!busy} onClick={() => send("approve")}>Approve</Button><Button className="py-3" disabled={!!busy} onClick={() => setQuery(true)}>Something is wrong</Button></div>}
          {fail && <p role="alert" className="mt-4 text-stop">{fail}</p>}
        </>)}
    </Public>
  );
}
