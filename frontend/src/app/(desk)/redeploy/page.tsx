"use client";
import { useState } from "react";
import { InlineApproval } from "@/components/approval";
import { Badge, Button, Card, Empty, Fail, inputCls, Loading, Note, Page, Region, Stat, Table } from "@/components/ui";
import { Any, api, day } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

const OFFER: Record<string, [string, "brand" | "wait" | "stop" | "plain" | "link"]> = {
  drafted: ["Waiting for approval", "wait"], sent: ["Sent, waiting for an answer", "link"], accepted: ["Accepted: confirm it", "brand"], declined: ["Declined", "stop"], confirmed: ["Confirmed", "brand"], withdrawn: ["Withdrawn", "plain"] };

export default function Redeploy() {
  const { region } = useApp();
  const { data: d, error, reload } = useLoad(`/m11/overview${region ? `?region=${region}` : ""}`);
  const [tab, setTab] = useState<"ending" | "bench">("ending");
  if (error) return <Page title="Redeployment" lead=""><Fail text={error} retry={reload} /></Page>;
  if (!d) return <Loading />;
  const open = d.orders.reduce((n: number, o: Any) => n + o.headcount - o.filled, 0);
  const list = tab === "ending" ? d.ending : d.bench;
  return (
    <Page title="Redeployment" lead={`Finds the next assignment for temps before their current one ends. Alerts come at ${d.alert_days.join(", ")} days. Offers and extension requests wait for approval, and a consultant confirms every move: nothing is assigned automatically.`}>
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Ending within 14 days" value={d.ending.length} tone={d.ending.some((w: Any) => w.alert === 3) ? "wait" : undefined} />
        <Stat label="Available now" value={d.bench.length} note="Finished and ready for work" />
        <Stat label="Open places on orders" value={open} note={`${d.orders.length} orders`} />
        <Stat label="Offers waiting for an answer" value={d.offers.filter((o: Any) => o.status === "sent").length} />
      </div>
      <div role="tablist" aria-label="Workers" className="flex gap-1">
        {([["ending", `Ending soon (${d.ending.length})`], ["bench", `Available now (${d.bench.length})`]] as const).map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`rounded px-3 py-1.5 text-sm font-medium ${tab === k ? "bg-brand text-white" : "border border-line bg-card hover:bg-wash"}`}>{l}</button>)}
      </div>
      {!list.length ? <Card><Empty>{tab === "ending" ? "No assignments end in the next 14 days." : "Nobody is waiting for work."}</Empty></Card> : list.map((w: Any) => <WorkerCard key={w.id} w={w} />)}
      <Card flush title={`Open temp orders (${d.orders.length})`}>
        <Table head={["Role", "Client", "City", "Starts", { t: "Weeks", right: true }, "Pay", { t: "Filled", right: true }]}>
          {d.orders.map((o: Any) => <tr key={o.id}><td><span className="font-medium">{o.role}</span><span className="block text-sm text-soft">{o.shift}</span></td><td>{o.client} <Region code={o.country} /></td><td>{o.city}</td><td>{day(o.start_date)}</td><td className="num text-right">{o.weeks}</td><td className="num">{o.pay}</td><td className="num text-right">{o.filled} of {o.headcount}</td></tr>)}
        </Table>
      </Card>
    </Page>
  );
}

function WorkerCard({ w }: { w: Any }) {
  const { me } = useApp();
  const { busy, run } = useAct();
  const [draft, setDraft] = useState<number | null>(null);
  const [weeks, setWeeks] = useState(4);
  const can = me.user.role === "consultant";
  const confirmer = can || me.user.role === "owner";
  const live = w.offers.filter((o: Any) => ["drafted", "sent", "accepted"].includes(o.status));
  const extending = live.some((o: Any) => o.kind === "extension");
  const offered = new Set(live.map((o: Any) => o.order?.id));
  return (
    <Card title={<span className="flex flex-wrap items-center gap-2">{w.name}<span className="font-normal text-soft">{w.role}, {w.pay}</span><Region code={w.country} /></span>}
      side={w.status === "working" ? <Badge tone={w.alert === 3 ? "stop" : "wait"}>Ends {day(w.end)}, in {w.days_left} day{w.days_left === 1 ? "" : "s"}</Badge> : <Badge tone="brand">Free since {day(w.end)}</Badge>}>
      <p className="text-sm text-soft">{w.status === "working" ? "Now at" : "Last at"} {w.client}, {w.city}. Skills: {w.skills.join(", ")}. Consultant: {w.owner}.</p>
      {!!w.blockers.length && <div className="mt-3"><Note tone="stop"><strong>Not offered any work.</strong> {w.blockers.join(". ")}. Renew it in Compliance first.</Note></div>}
      {!!w.offers.length && <ul className="mt-3 space-y-2">{w.offers.map((o: Any) => (
        <li key={o.id} className="flex flex-wrap items-center gap-2 rounded-md bg-page px-3 py-2 text-sm">
          <span className="min-w-0 flex-1">{o.kind === "extension" ? `Extension of ${o.weeks} weeks asked of the client` : `Offer: ${o.order.role}, ${o.order.client}, from ${day(o.order.start_date)}`}{o.reason && <span className="text-soft">. Reason: {o.reason}</span>}</span>
          <Badge tone={OFFER[o.status][1]}>{OFFER[o.status][0]}</Badge>
          {o.status === "sent" && <a href={o.link} target="_blank" rel="noreferrer" className="text-link underline">Open the {o.kind === "extension" ? "client" : "worker"} page</a>}
          {o.status === "accepted" && confirmer && <Button small kind="main" busy={busy === `c${o.id}`} disabled={!!busy} onClick={() => run(`c${o.id}`, async () => { await api.post(`/m11/offers/${o.id}/confirm`); return o.kind === "extension" ? "Extension confirmed and written to the ATS." : `${w.name} is confirmed for the new assignment. Written to the ATS.`; })}>Confirm assignment</Button>}
          {["sent", "accepted"].includes(o.status) && can && <Button small disabled={!!busy} onClick={() => run(`w${o.id}`, async () => { await api.post(`/m11/offers/${o.id}/withdraw`); return "Withdrawn."; })}>Withdraw</Button>}
        </li>))}</ul>}
      {draft && <div className="mt-4 rounded-md border border-line p-4"><InlineApproval id={draft} onDone={() => setDraft(null)} /></div>}
      {!!w.matches.length && <div className="-mx-5 mt-4 border-t border-line"><Table head={["Fit", "Order", "Starts", "Pay", "Why", ""]}>
        {w.matches.map((m: Any) => <tr key={m.id}><td className="num font-semibold">{m.score}</td><td><span className="font-medium">{m.role}</span><span className="block text-sm text-soft">{m.client}, {m.city}. {m.filled} of {m.headcount} filled</span></td><td className="whitespace-nowrap">{day(m.start_date)}<span className="block text-sm text-soft">{m.weeks} weeks</span></td><td className="num whitespace-nowrap">{m.pay}</td>
          <td className="text-sm"><ul className="space-y-0.5">{m.reasons.map((r: string) => <li key={r}>{r}</li>)}{!!m.gaps.length && <li className="text-soft">Not on their record: {m.gaps.join(", ")}</li>}</ul></td>
          <td>{can && (offered.has(m.id) ? <Badge>Offered</Badge> : <Button small busy={busy === `o${m.id}`} disabled={!!busy} onClick={() => run(`o${m.id}`, async () => setDraft((await api.post("/m11/offers", { worker_id: w.id, order_id: m.id })).approval_id))}>Draft offer</Button>)}</td></tr>)}
      </Table></div>}
      {w.reason && !w.blockers.length && <div className="mt-3"><Note tone="wait">{w.reason}</Note></div>}
      {w.status === "working" && can && !extending && !w.blockers.length && <form className="mt-4 flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); run("x", async () => setDraft((await api.post("/m11/extensions", { worker_id: w.id, weeks })).approval_id)); }}>
        <span className="text-sm">Or ask {w.client} to extend by</span><select aria-label="Weeks" className={`${inputCls} !w-auto`} value={weeks} onChange={(e) => setWeeks(Number(e.target.value))}>{[2, 4, 6, 8, 12].map((n) => <option key={n} value={n}>{n} weeks</option>)}</select>
        <Button type="submit" small busy={busy === "x"} disabled={!!busy}>Draft request</Button></form>}
    </Card>
  );
}
