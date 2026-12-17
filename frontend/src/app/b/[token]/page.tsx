"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Message, Public, usePublic } from "@/components/public";
import { Button } from "@/components/ui";
import { api, slot } from "@/lib/api";

export default function Booking() {
  const { token } = useParams<{ token: string }>();
  const { data: d, error, setData } = usePublic(`/public/booking/${token}`);
  const [busy, setBusy] = useState("");
  const [fail, setFail] = useState("");
  const book = async (at: string) => {
    setBusy(at);
    setFail("");
    try { const r = await api.post(`/public/booking/${token}`, { start_at: at }); setData({ ...d, booked: r.start_at }); }
    catch (e) { setFail((e as Error).message); setData(await api.get(`/public/booking/${token}`).catch(() => d)); }
    finally { setBusy(""); }
  };
  if (error) return <Public><Message title="This page is not available">{error}</Message></Public>;
  if (!d) return <Public><p role="status">Loading…</p></Public>;
  return (
    <Public agency={d.agency}>
      {d.booked ? <Message title={`You are booked for ${slot(d.booked)}`}>Interview with {d.client} for the {d.job} role. We will remind you 24 hours and 2 hours before. Call {d.consultant} if anything changes.</Message> : (
        <><h1 className="text-2xl font-bold tracking-tight">Hi {d.candidate}, choose an interview time</h1><p className="mt-2 text-soft">With {d.client}, for the {d.job} role. These times are free for everyone.</p>{fail && <p role="alert" className="mt-4 text-stop">{fail}</p>}<div className="mt-5 grid gap-3 sm:grid-cols-2">{d.slots.map((s: string) => <Button key={s} className="py-3" busy={busy === s} disabled={!!busy} onClick={() => book(s)}>{slot(s)}</Button>)}</div></>)}
    </Public>
  );
}
