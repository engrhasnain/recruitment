"use client";
import { Bars, Card, Empty, Fail, Loading, Note, Page, Stat, Table } from "@/components/ui";
import { Any, n } from "@/lib/api";
import { useLoad } from "@/lib/app";

const MOD: Record<string, string> = { M1: "Client pipeline", M2: "Reactivation", M3: "Submission packs", M4: "Job intake", M6: "Client feedback", M7: "Offers" };
const TASK: Record<string, string> = { bd_outreach: "Outreach draft", reactivation: "Candidate message", submission_pack: "Submission pack", feedback_nudge: "Feedback nudge", touchpoint: "Touchpoint message", counter_offer: "Talking points", job_brief: "Job brief", reply_class: "Reply sorting" };
const mins = (m: number) => (m >= 120 ? `${n(Math.round(m / 60))} h` : `${n(m)} min`);

export default function Usage() {
  const { data: u, error } = useLoad("/usage");
  const { data: d } = useLoad("/dashboard");
  if (error) return <Page title="Time and AI cost" lead=""><Fail text={error} /></Page>;
  if (!u || !d) return <Loading />;
  const t = d.time_saved, by: Record<string, number> = {};
  u.rows.forEach((r: Any) => (by[r.module] = (by[r.module] ?? 0) + r.cost_usd));
  return (
    <Page title="Time and AI cost" lead="Timings are measured while you use this demo. Token use is logged for every AI task, by module.">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4"><Stat label="Time against the manual baseline" value={mins(t.minutes_saved)} note="Assumed baseline minus measured time" /><Stat label={`AI cost, ${u.estimated ? "estimated" : "actual"}`} value={`$${u.total_usd.toFixed(3)}`} note={`${n(u.rows.reduce((a: number, r: Any) => a + r.calls, 0))} AI tasks`} /><Stat label="AI cost per placement" value={u.per_placement.measured ? `$${u.per_placement.usd.toFixed(3)}` : "Not yet"} note={`Estimate from ${u.per_placement.measured} of ${u.per_placement.steps} AI steps used so far`} /><Stat label="Tokens" value={n(u.rows.reduce((a: number, r: Any) => a + r.tokens_in + r.tokens_out, 0))} /></div>
      <Note tone="wait"><strong>The manual baselines are assumptions, not client results.</strong> Replace them with the prospect&apos;s own numbers. The measured time covers drafting and checking only. It leaves out the minutes a person spends reading and approving.</Note>
      <Card flush title="Time by task">{!t.rows.length ? <Empty>Use any module and its timing appears here.</Empty> : <Table head={["Task", { t: "Times", right: true }, { t: "Measured here", right: true }, { t: "Assumed by hand", right: true }]}>{t.rows.map((r: Any) => <tr key={r.task}><td className="font-medium">{r.task}</td><td className="num text-right">{r.count}</td><td className="num text-right">{r.measured_seconds < 1 ? "under 1 s" : `${r.measured_seconds} s`}</td><td className="num text-right">{mins(r.baseline_minutes)}</td></tr>)}</Table>}</Card>
      <div className="grid gap-5 lg:grid-cols-[1.7fr_1fr]">
        <Card flush title="AI tasks">{!u.rows.length ? <Empty>No AI task has run yet.</Empty> : <Table head={["Module", "Task", "Mode", { t: "Runs", right: true }, { t: "Tokens", right: true }, { t: "Cost", right: true }]}>{u.rows.map((r: Any, i: number) => <tr key={i}><td>{MOD[r.module] ?? r.module}</td><td>{TASK[r.task] ?? r.task}</td><td>{r.mode === "live" ? r.model : r.mode === "fallback" ? "Fallback template" : `Offline, priced as ${r.model}`}</td><td className="num text-right">{r.calls}</td><td className="num text-right">{n(r.tokens_in + r.tokens_out)}</td><td className="num text-right">${r.cost_usd.toFixed(4)}</td></tr>)}</Table>}</Card>
        <Card title="Cost by module (US cents)">{Object.keys(by).length ? <Bars rows={Object.entries(by).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ label: MOD[k] ?? k, value: Math.round(v * 10000) / 100 }))} unit="c" /> : <p className="text-soft">Nothing to show yet.</p>}{u.estimated && <p className="mt-4 text-sm text-soft">In offline mode no AI is called and nothing is charged. The cost is an estimate from text length at Claude list prices.</p>}<p className="mt-3 text-sm text-soft">Cost per placement assumes one brief, outreach email, candidate message, pack, nudge and counter-offer prep, plus nine check-in messages.</p></Card>
      </div>
    </Page>
  );
}
