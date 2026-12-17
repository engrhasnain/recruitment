"use client";
import { Check, PenLine, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Any, api, stamp } from "@/lib/api";
import { useAct, useApp } from "@/lib/app";
import { Badge, Button, Evidence, Field, inputCls, Linked, Note, Region } from "./ui";

export const CHANNEL: Record<string, string> = { email: "Email", linkedin_task: "LinkedIn task", deletion: "Deletion", job_board: "Job board", ats_change: "ATS change", setting: "Setting" };
const SEND: Record<string, string> = { email: "Approve and send", linkedin_task: "Approve and create task", deletion: "Approve deletion", job_board: "Approve and publish", ats_change: "Approve merge", setting: "Approve change" };

/** Draft, rule, evidence and decision, always in the same order. */
export function ApprovalView({ item, onDone, children }: { item: Any; onDone?: (r: Any) => void; children?: React.ReactNode }) {
  const { me } = useApp();
  const { busy, run } = useAct();
  const [edit, setEdit] = useState(false);
  const [subject, setSubject] = useState(item.subject);
  const [body, setBody] = useState(item.body);
  useEffect(() => {
    setSubject(item.subject);
    setBody(item.body);
    setEdit(false);
  }, [item.id, item.subject, item.body]);
  const can = item.status === "pending" && me.user.role === item.needs_role;
  const textual = ["email", "linkedin_task", "job_board"].includes(item.channel);

  const decide = (decision: string) =>
    run(decision, async () => {
      const r = (await api.post("/approvals/decide", { ids: [item.id], decision, ...(edit || body !== item.body || subject !== item.subject ? { subject, body } : {}) })).results[0];
      if (r.status === "error") throw new Error(r.result);
      onDone?.(r);
      return r.status === "blocked" ? `Stopped by a safety rule: ${r.result}` : r.result;
    });

  return (
    <div className="grid gap-5 lg:grid-cols-[1.35fr_1fr]">
      <div className="min-w-0 space-y-3">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <Badge tone={item.channel === "linkedin_task" ? "link" : item.channel === "deletion" ? "stop" : "brand"}>{CHANNEL[item.channel] ?? item.channel}</Badge>
          {item.channel !== "deletion" && <Region code={item.region} />}
          {item.recipient && <span className="text-soft">To {item.recipient}{item.recipient_email && item.channel === "email" ? `, ${item.recipient_email}` : ""}</span>}
        </div>
        {item.ai_note && <Note tone="wait">{item.ai_note}</Note>}
        {item.notice && <Note tone="wait">{item.notice}</Note>}
        {!!item.flags?.length && <Note tone="wait">This ad still has {item.flags.length} flagged phrase{item.flags.length > 1 ? "s" : ""}: {item.flags.map((f: Any) => f.phrase).join(", ")}.</Note>}
        {edit ? (
          <div className="space-y-3">
            {item.channel === "email" && <Field label="Subject"><input className={inputCls} value={subject} onChange={(e) => setSubject(e.target.value)} /></Field>}
            <Field label="Text"><textarea className={inputCls} rows={14} value={body} onChange={(e) => setBody(e.target.value)} /></Field>
          </div>
        ) : (
          <div className="rounded-md border border-line p-4">
            {subject && <p className="mb-2 border-b border-line pb-2 font-semibold">{subject}</p>}
            <p className="whitespace-pre-wrap break-words"><Linked text={body} /></p>
          </div>
        )}
        {children}
        {item.status === "pending" ? (
          can ? (
            <div className="flex flex-wrap gap-2">
              <Button kind="main" busy={busy === "approve"} disabled={!!busy || !body.trim() || (!!item.subject && !subject?.trim())} onClick={() => decide("approve")}><Check size={16} aria-hidden />{SEND[item.channel] ?? "Approve"}</Button>
              {textual && <Button onClick={() => setEdit(!edit)} disabled={!!busy}><PenLine size={15} aria-hidden />{edit ? "Preview" : "Edit"}</Button>}
              <Button kind="danger" busy={busy === "reject"} disabled={!!busy} onClick={() => decide("reject")}><X size={16} aria-hidden />Reject draft</Button>
            </div>
          ) : <p className="text-sm text-soft">Waiting for someone in the {item.needs_role} role to decide. You can read it, but not approve it.</p>
        ) : (
          <p className="text-sm"><Badge tone={item.status === "approved" ? "brand" : "stop"}>{item.status[0].toUpperCase() + item.status.slice(1)}</Badge> <span className="text-soft">by {item.decided_by}, {stamp(item.decided_at)}. {item.result}</span></p>
        )}
      </div>
      <aside className="min-w-0 space-y-4 rounded-md bg-page p-4">
        <Evidence items={item.evidence} />
        {item.rule && <div className="text-sm"><h3 className="font-semibold">Rule applied</h3><p className="mt-1 text-soft">{item.rule}</p></div>}
        <p className="border-t border-line pt-3 text-[13px] text-soft">Drafted {stamp(item.created_at)} for {item.owner}{item.model && <>, by {item.model}</>}{item.prompt_version && <>, <span className="font-mono text-[12px]">{item.prompt_version}</span></>}</p>
      </aside>
    </div>
  );
}

/** Loads one item from the queue by id and shows it inline, right where it was drafted. */
export function InlineApproval({ id, onDone }: { id: number; onDone?: (r: Any) => void }) {
  const { version } = useApp();
  const [item, setItem] = useState<Any>(null);
  useEffect(() => {
    let live = true;
    Promise.all([api.get("/approvals"), api.get("/approvals?status=done")]).then(([a, b]) => live && setItem([...a.items, ...b.items].find((x: Any) => x.id === id) ?? null)).catch(() => {});
    return () => {
      live = false;
    };
  }, [id, version]);
  return item ? <ApprovalView item={item} onDone={onDone} /> : <p className="text-soft" role="status">Loading the draft…</p>;
}
