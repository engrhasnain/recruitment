"use client";
import { useState } from "react";
import { Badge, Button, Card, Fail, Field, inputCls, Loading, Note, Page, Table } from "@/components/ui";
import { Any, api, day, n } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";

const ROWS: [string, string][] = [["b2b_email", "Cold email to clients"], ["candidate_message_needs_consent", "Messages to candidates"], ["retention_months", "Keeping candidate data"], ["pay_range_required", "Pay range in job ads"], ["ask_pay_history", "Asking about pay history"], ["ai_selection", "AI in selection"]];
const show = (k: string, v: Any) => k === "retention_months" ? `${v} months` : k === "b2b_email" ? (v === "consent" ? "Consent needed first" : "Allowed with opt-out") : k === "candidate_message_needs_consent" ? (v ? "Consent needed first" : "Allowed with opt-out") : k === "pay_range_required" ? (v ? "Required" : "Not enforced") : k === "ask_pay_history" ? (v ? "Allowed" : "Never asked") : "A person decides";

export default function Rules() {
  const { me, region } = useApp();
  const { data, error } = useLoad("/regions");
  const [edit, setEdit] = useState("");
  if (error) return <Page title="Region rules" lead=""><Fail text={error} /></Page>;
  if (!data) return <Loading />;
  const list = Object.entries(data as Record<string, Any>).filter(([c]) => !region || c === region);
  const lead = me.user.role === "compliance";
  return (
    <Page title="Region rules" lead="Every module reads these settings before it drafts, sends, keeps or publishes anything. Compliance proposes a change, and it only takes effect when the owner approves it.">
      {me.unconfirmed_rules > 0 && <Note tone="wait"><strong>{me.unconfirmed_rules} settings are not confirmed by counsel.</strong> They are starting values from the product spec, not legal advice. Each one keeps its warning until a confirmation is recorded.</Note>}
      <div className={`grid gap-5 ${list.length > 1 ? "lg:grid-cols-2" : ""}`}>{list.map(([c, r]) => (
        <Card key={c} title={r.name}><dl className="divide-y divide-line">{ROWS.map(([k, label]) => {
          const open = edit === `${c}.${k}`;
          return (
            <div key={k} className="py-3 first:pt-0 last:pb-0">
              <dt className="flex flex-wrap items-center justify-between gap-2"><span className="font-medium">{label}</span><span className="flex flex-wrap items-center gap-2"><Badge tone="brand">{show(k, r[k].value)}</Badge>{r[k].confirmed_on ? <Badge>Confirmed</Badge> : <Badge tone="wait">Not confirmed</Badge>}{lead && <Button small aria-expanded={open} aria-label={`Change ${label.toLowerCase()}, ${r.name}`} onClick={() => setEdit(open ? "" : `${c}.${k}`)}>{open ? "Cancel" : "Change"}</Button>}</span></dt>
              <dd className="mt-1 text-sm text-soft">{r[k].text}{r[k].confirmed_on && ` Confirmed by ${r[k].confirmed_by} on ${day(r[k].confirmed_on)}.`}</dd>
              {open && <Change country={c} k={k} value={r[k].value} done={() => setEdit("")} />}
            </div>);
        })}</dl></Card>))}</div>
      <Fairness />
    </Page>
  );
}

function Change({ country, k, value, done }: { country: string; k: string; value: Any; done: () => void }) {
  const { busy, run } = useAct();
  const [months, setMonths] = useState(String(value));
  const [who, setWho] = useState("");
  const keep = k === "retention_months";
  return (
    <form className="mt-3 space-y-3 rounded-md bg-page p-4" onSubmit={(e) => { e.preventDefault(); run("save", async () => { await api.post("/rules/changes", { country, key: k, ...(keep ? { months: Number(months) } : {}), confirmed_by: who }); done(); return "Sent to the owner for approval. The old value stays until then."; }); }}>
      {keep && <Field label="Months to keep a quiet record"><input required type="number" min={1} max={120} className={inputCls} value={months} onChange={(e) => setMonths(e.target.value)} /></Field>}
      <Field label={keep ? "Confirmed by counsel (optional)" : "Confirmed by counsel"} hint="Name of the lawyer or firm. Today's date is recorded."><input required={!keep} maxLength={120} className={inputCls} value={who} onChange={(e) => setWho(e.target.value)} /></Field>
      <Button type="submit" kind="main" small busy={busy === "save"}>Ask the owner to approve</Button>
    </form>
  );
}

function Fairness() {
  const { busy, run } = useAct();
  const [r, setR] = useState<Any>(null);
  const flagged = r?.rows.filter((x: Any) => x.flag) ?? [];
  const cause = flagged.length > 0 && flagged.every((x: Any) => x.without_years >= r.limit);
  return (
    <Card flush={!!r} title="Check for uneven results" side={<Button small kind={r ? "quiet" : "main"} busy={busy === "fair"} onClick={() => run("fair", async () => setR(await api.post("/rules/fairness")), true)}>{r ? "Run again" : "Run the check"}</Button>}>
      {!r ? <p className="text-soft">Compares how often each age band reaches the top 25 for an open job. Age is used for this check only and never in a score. It takes a few seconds.</p> : (
        <>
          <Table head={["Age band", { t: "Compared", right: true }, { t: "Reached top 25", right: true }, { t: "Rate", right: true }, { t: "Against best group", right: true }, { t: "Without minimum years", right: true }, ""]}>
            {r.rows.map((x: Any) => <tr key={x.group}><td className="font-medium">{x.group}</td><td className="num text-right">{n(x.compared)}</td><td className="num text-right">{n(x.shortlisted)}</td><td className="num text-right">{x.rate}%</td><td className="num text-right">{x.ratio.toFixed(2)}</td><td className="num text-right">{x.without_years.toFixed(2)}</td><td className="text-right">{x.flag ? <Badge tone="wait">Review</Badge> : <Badge>Above {r.limit.toFixed(2)}</Badge>}</td></tr>)}
          </Table>
          <div className="space-y-2 border-t border-line px-5 py-4 text-sm">
            {flagged.length > 0 && <p><strong>{flagged.map((x: Any) => x.group).join(" and ")} reached the top 25 less often.</strong> {cause ? "The gap closes to above the limit when the minimum-years rule is left out, so review whether each job really needs that minimum." : "The minimum-years rule does not explain all of it. Review the scoring before using it with a client."}</p>}
            <p className="text-soft">{n(r.jobs)} open jobs, generated data. {n(r.unknown_age)} people have no date of birth and are left out. Gender and ethnicity are not held, so they are not checked. A ratio under {r.limit.toFixed(2)} is a prompt to look closer, not proof of bias. This is not the independent audit that New York City requires.</p>
          </div>
        </>)}
    </Card>
  );
}
