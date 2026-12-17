"use client";
import { useMemo, useState } from "react";
import { ApprovalView, CHANNEL } from "@/components/approval";
import { Badge, Button, Card, Empty, Fail, Loading, Page } from "@/components/ui";
import { Any, api, COUNTRY, stamp } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

const MOD: Record<string, string> = { M1: "Client pipeline", M2: "Reactivation", M3: "Submission packs", M4: "Job ads", M6: "Client feedback", M7: "Offers", M8: "Data clean-up", M9: "Compliance", CORE: "Region rules" };

export default function Approvals() {
  const { me, region } = useApp();
  const [tab, setTab] = useState("pending");
  const [open, setOpen] = useState<number | null>(null);
  const [picked, setPicked] = useState<number[]>([]);
  const { data, error, reload } = useLoad(`/approvals?status=${tab}${region ? `&region=${region}` : ""}`, [tab]);
  const { busy, run } = useAct();
  const items: Any[] = useMemo(() => data?.items ?? [], [data]);
  const mine = items.filter((i) => i.needs_role === me.user.role && i.status === "pending");
  const chosen = picked.filter((p) => mine.some((m) => m.id === p));
  const bulk = (decision: string) =>
    run(decision, async () => {
      const r: Any[] = (await api.post("/approvals/decide", { ids: chosen, decision })).results;
      const ok = r.filter((x) => x.status === "approved" || x.status === "rejected").length, stopped = r.filter((x) => x.status === "blocked").length, failed = r.filter((x) => x.status === "error").length;
      setPicked([]);
      return `${ok} ${decision === "approve" ? "approved" : "rejected"}${stopped ? `, ${stopped} stopped by a safety rule` : ""}${failed ? `, ${failed} could not be decided` : ""}.`;
    });
  return (
    <Page title="Approvals" lead="Nothing leaves the agency until a named person approves it here. Open an item to see the draft, the rule and the evidence."
      side={<div role="group" aria-label="Show" className="flex gap-1">{[["pending", "Waiting"], ["done", "Decided"]].map(([k, l]) => <Button key={k} small kind={tab === k ? "main" : "quiet"} aria-pressed={tab === k} onClick={() => { setTab(k); setOpen(null); }}>{l}</Button>)}</div>}>
      {error ? <Fail text={error} retry={reload} /> : !data ? <Loading /> : (
        <Card flush title={tab === "pending" ? `${items.length} waiting` : `${items.length} decided`}
          side={tab === "pending" && mine.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <label className="mr-1 flex items-center gap-2 text-sm"><input type="checkbox" className="accent-brand" checked={chosen.length === mine.length} onChange={(e) => setPicked(e.target.checked ? mine.map((m) => m.id) : [])} />Select all {mine.length}</label>
              <Button small kind="main" disabled={!chosen.length || !!busy} busy={busy === "approve"} onClick={() => bulk("approve")}>Approve {chosen.length || ""}</Button>
              <Button small kind="danger" disabled={!chosen.length || !!busy} busy={busy === "reject"} onClick={() => bulk("reject")}>Reject {chosen.length || ""}</Button>
            </div>
          )}>
          {!items.length ? <Empty>{tab === "pending" ? "Nothing is waiting. Drafts you create in any module appear here." : "Nothing has been decided yet."}</Empty> : (
            <ul className="divide-y divide-line">
              {items.map((i) => (
                <li key={i.id}>
                  <div className="flex items-center gap-3 px-5 py-3 hover:bg-page">
                    {i.status === "pending" && i.needs_role === me.user.role ? <input type="checkbox" className="accent-brand" aria-label={`Select ${i.title}`} checked={picked.includes(i.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, i.id] : picked.filter((p) => p !== i.id))} /> : <span className="w-[13px]" />}
                    <button className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1 text-left" aria-expanded={open === i.id} onClick={() => setOpen(open === i.id ? null : i.id)}>
                      <span className="min-w-0 font-medium">{i.title}</span><span className="text-sm text-soft">{MOD[i.module]}, {CHANNEL[i.channel]}{i.channel !== "deletion" && `, ${COUNTRY[i.region]}`}</span>
                      <span className="ml-auto flex items-center gap-2 text-sm text-soft">{i.status !== "pending" ? <Badge tone={i.status === "approved" ? "brand" : i.status === "blocked" ? "stop" : "plain"}>{i.status[0].toUpperCase() + i.status.slice(1)}</Badge> : i.needs_role !== me.user.role && <Badge tone="wait">Needs {i.needs_role}</Badge>}{stamp(i.decided_at ?? i.created_at)}</span>
                    </button>
                  </div>
                  {open === i.id && <div className="border-t border-line px-5 py-5"><ApprovalView item={i} onDone={() => setOpen(null)} /></div>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
    </Page>
  );
}
