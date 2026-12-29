"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Message, Public, usePublic } from "@/components/public";
import { Button, inputCls } from "@/components/ui";
import { Any, api, day } from "@/lib/api";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const ST: Record<string, string> = { submitted: "Waiting for the client", approved: "Approved", queried: "Queried by the client", void: "Cancelled" };

export default function WorkerPortal() {
  const { token } = useParams<{ token: string }>();
  const { data: d, error, setData } = usePublic(`/public/worker/${token}`);
  const [days, setDays] = useState<number[]>([0, 0, 0, 0, 0, 0, 0]);
  const [fail, setFail] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState("");
  if (error) return <Public><Message title="This page is not available">{error}</Message></Public>;
  if (!d) return <Public><p role="status">Loading…</p></Public>;
  const week = d.due[0];
  const send = async () => {
    setBusy(true);
    setFail("");
    try {
      await api.post(`/public/worker/${token}/timesheet`, { week_ending: week, days });
      setSent(week);
      setData(await api.get(`/public/worker/${token}`));
      setDays([0, 0, 0, 0, 0, 0, 0]);
    } catch (e) { setFail((e as Error).message); } finally { setBusy(false); }
  };
  const total = days.reduce((a, b) => a + b, 0);
  return (
    <Public agency={d.agency}>
      <h1 className="text-2xl font-bold tracking-tight">Hi {d.name}</h1>
      <p className="mt-2 text-soft">{d.role} at {d.client}, {day(d.start)} to {day(d.end)}.</p>
      {sent && <div className="mt-5"><Message title="Thank you, your timesheet is in">It goes to {d.client} for approval. You do not need to do anything else.</Message></div>}
      {!!d.offers.length && <div className="mt-5 rounded-lg border border-brand/40 bg-brand-tint p-5"><p className="font-semibold">Your next assignment</p>{d.offers.map((o: Any) => <p key={o.link} className="mt-2">{o.role} in {o.city} from {day(o.start_date)}, {o.pay}. <a className="font-medium text-link underline" href={o.link}>See the offer</a></p>)}</div>}
      {week ? (
        <form className="mt-5 rounded-lg border border-line bg-card p-5" onSubmit={(e) => { e.preventDefault(); send(); }}>
          <p className="font-semibold">Timesheet for the week ending {day(week)}</p>
          <p className="mt-1 text-sm text-soft">Enter the {d.unit === "day" ? "days (1 for a full day)" : "hours"} you worked each day. {d.cutoff_text}</p>
          <div className="mt-4 grid grid-cols-7 gap-1.5 text-center text-sm">{DAYS.map((n, i) => <label key={n}><span className="text-soft">{n}</span><input type="number" inputMode="decimal" min={0} max={24} step={d.unit === "day" ? 0.5 : 0.25} aria-label={n} className={`${inputCls} num !px-1 text-center`} value={days[i] || ""} onChange={(e) => setDays(days.map((x, k) => (k === i ? Number(e.target.value) : x)))} /></label>)}</div>
          <p className="mt-3">Total: <strong className="num">{total.toLocaleString("en-GB")} {d.unit === "day" ? "days" : "hours"}</strong></p>
          <Button type="submit" kind="main" className="mt-4 w-full py-3" busy={busy} disabled={!total}>Send timesheet</Button>
          {fail && <p role="alert" className="mt-3 text-stop">{fail}</p>}
        </form>
      ) : !sent && <div className="mt-5"><Message title="You are up to date">There are no timesheets for you to send right now.</Message></div>}
      {!!d.recent.length && <div className="mt-6"><p className="text-sm font-semibold">Recent timesheets</p><ul className="mt-2 divide-y divide-line rounded-lg border border-line bg-card">{d.recent.map((r: Any) => <li key={r.week_ending} className="flex justify-between px-4 py-2.5 text-sm"><span>Week ending {day(r.week_ending)}</span><span className="text-soft">{r.hours.toLocaleString("en-GB")} {d.unit === "day" ? "days" : "hours"}, {ST[r.status]}</span></li>)}</ul></div>}
      <p className="mt-6 text-sm text-soft">Bank details are never asked for here. Our payroll provider collects them through its own secure form.</p>
    </Public>
  );
}
