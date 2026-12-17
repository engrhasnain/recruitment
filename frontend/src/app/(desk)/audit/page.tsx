"use client";
import { useState } from "react";
import { Badge, Button, Card, Empty, Fail, inputCls, Loading, Page, Table } from "@/components/ui";
import { Any, api, n, stamp } from "@/lib/api";
import { useApp, useLoad } from "@/lib/app";

const words = (s: string) => (s[0].toUpperCase() + s.slice(1)).replace(/_/g, " ");

export default function Audit() {
  const { say } = useApp();
  const [tab, setTab] = useState("log");
  const [action, setAction] = useState("");
  const [type, setType] = useState("");
  const [oid, setOid] = useState("");
  const [days, setDays] = useState("");
  const q = new URLSearchParams({ ...(action && { action }), ...(type && { object_type: type }), ...(oid && { object_id: oid }), ...(days && { days }) }).toString();
  const { data: d, error } = useLoad(`/audit?${q}`);
  const { data: ats } = useLoad<Any[]>("/ats-writes");
  return (
    <Page title="Audit log" lead="Who did what, when, to which record, and which model and prompt version was used. Entries cannot be changed or removed from the application."
      side={<><div className="flex gap-1.5" role="group" aria-label="View"><Button small kind={tab === "log" ? "main" : "quiet"} aria-pressed={tab === "log"} onClick={() => setTab("log")}>Events</Button><Button small kind={tab === "ats" ? "main" : "quiet"} aria-pressed={tab === "ats"} onClick={() => setTab("ats")}>Written back to the ATS</Button></div><Button small onClick={() => api.file(`/audit.csv?${q}`, "audit-log.csv").catch((e) => say(e.message, true))}>Export CSV</Button></>}>
      {error ? <Fail text={error} /> : !d ? <Loading /> : tab === "ats" ? (
        <Card flush title="Latest changes sent to the mock ATS">{!ats?.length ? <Empty>Nothing has been written back yet.</Empty> : <Table head={["When", "Record", "What", "Change"]}>{ats.map((w) => <tr key={w.id}><td className="whitespace-nowrap">{stamp(w.at)}</td><td className="whitespace-nowrap">{words(w.entity)} {w.entity_id}</td><td>{words(w.operation)}</td><td className="min-w-72 text-sm">{w.changes.note ?? Object.entries(w.changes).map(([k, v]) => `${words(k)}: ${Array.isArray(v) ? v.join(", ") : v === null ? "cleared" : v}`).join("; ")}</td></tr>)}</Table>}</Card>
      ) : (
        <Card flush title={`${n(d.total)} events`} side={<div className="flex flex-wrap gap-2 text-sm"><select aria-label="Action" className={`${inputCls} !w-auto`} value={action} onChange={(e) => setAction(e.target.value)}><option value="">Every action</option>{d.actions.map((a: string) => <option key={a} value={a}>{words(a)}</option>)}</select><select aria-label="Record type" className={`${inputCls} !w-auto`} value={type} onChange={(e) => setType(e.target.value)}><option value="">Every record type</option>{d.types.map((a: string) => <option key={a} value={a}>{words(a)}</option>)}</select><input aria-label="Record number" inputMode="numeric" placeholder="Record no." className={`${inputCls} !w-28`} value={oid} onChange={(e) => setOid(e.target.value.replace(/\D/g, ""))} /><select aria-label="Period" className={`${inputCls} !w-auto`} value={days} onChange={(e) => setDays(e.target.value)}><option value="">Any time</option><option value="1">Last day</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option></select></div>}>
          {!d.events.length ? <Empty>No event matches those filters.</Empty> : <Table head={["When", "Who", "Action", "Record", "Detail", "Model and prompt"]}>{d.events.map((e: Any) => <tr key={e.id}><td className="whitespace-nowrap">{stamp(e.at)}</td><td className="whitespace-nowrap">{e.actor}{e.actor_type !== "person" && <span className="ml-2"><Badge>{words(e.actor_type)}</Badge></span>}</td><td className="whitespace-nowrap font-medium">{words(e.action)}</td><td className="whitespace-nowrap">{words(e.object_type)} {e.object_id || ""}</td><td className="min-w-64">{e.detail}</td><td className="font-mono text-[12px] text-soft">{[e.model, e.prompt_version].filter(Boolean).join(" ")}</td></tr>)}</Table>}
        </Card>)}
    </Page>
  );
}
