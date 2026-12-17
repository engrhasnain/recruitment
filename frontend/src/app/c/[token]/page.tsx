"use client";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Message, Public, usePublic } from "@/components/public";
import { Button, Field, inputCls } from "@/components/ui";
import { api } from "@/lib/api";

export default function Confirm() {
  const { token } = useParams<{ token: string }>();
  const { data: d, error } = usePublic(`/public/confirm/${token}`);
  const [f, setF] = useState({ availability: "", city: "", title: "", salary_expectation: "", consent: false });
  const [done, setDone] = useState("");
  const [fail, setFail] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (d) setF({ availability: d.availability ?? "", city: d.city ?? "", title: d.title ?? "", salary_expectation: d.salary_expectation ?? "", consent: false }); }, [d]);
  const send = async (path: string, body: object, then: string) => {
    setBusy(true);
    setFail("");
    try { await api.post(path, body); setDone(then); } catch (e) { setFail((e as Error).message); } finally { setBusy(false); }
  };
  if (error) return <Public><Message title="This page is not available">{error}</Message></Public>;
  if (!d) return <Public><p role="status">Loading…</p></Public>;
  if (done) return <Public agency={d.agency}><Message title={done === "yes" ? `Thank you, ${d.first_name}` : "Your request is with us"}>{done === "yes" ? "Your details are up to date, and your consultant can see them now." : "We have stopped all messages to you. A compliance lead will delete your record, and nobody can use it in the meantime."}</Message></Public>;
  return (
    <Public agency={d.agency}>
      <h1 className="text-2xl font-bold tracking-tight">Hi {d.first_name}, are these details still right?</h1>
      <p className="mt-2 text-soft">We have you in mind for this role: {d.job.title}, {d.job.city} ({d.job.remote.toLowerCase()}). Confirm your details and your consultant will be in touch.</p>
      <form className="mt-6 space-y-4 rounded-lg border border-line bg-card p-5" onSubmit={(e) => { e.preventDefault(); send(`/public/confirm/${token}`, { ...f, salary_expectation: f.salary_expectation ? Number(f.salary_expectation) : null }, "yes"); }}>
        <Field label="When could you start?"><select required className={inputCls} value={f.availability} onChange={(e) => setF({ ...f, availability: e.target.value })}><option value="">Choose…</option>{["Immediate", "2 weeks", "1 month", "3 months", "Not looking now"].map((x) => <option key={x}>{x}</option>)}</select></Field>
        <Field label="Where are you based?"><input required autoComplete="address-level2" className={inputCls} value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} /></Field>
        <Field label="What role are you interested in?"><input required className={inputCls} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label={`Salary you would expect (${d.currency}, optional)`} hint="Tell us what you want next. We do not ask what you earn or used to earn."><input type="number" min={1} className={inputCls} value={f.salary_expectation} onChange={(e) => setF({ ...f, salary_expectation: e.target.value })} /></Field>
        <label className="flex gap-3"><input type="checkbox" className="mt-1 size-4 shrink-0 accent-brand" checked={f.consent} onChange={(e) => setF({ ...f, consent: e.target.checked })} /><span className="text-sm">{d.agency} may keep my details and contact me about jobs. I can withdraw this at any time. Records are kept for up to {d.retention_months} months after our last contact.</span></label>
        {fail && <p role="alert" className="text-stop">{fail}</p>}
        <Button type="submit" kind="main" busy={busy} className="w-full">Confirm my details</Button>
      </form>
      <p className="mt-6 text-center"><button disabled={busy} className="text-link underline" onClick={() => confirm("Ask us to delete your record and stop all messages?") && send(`/public/confirm/${token}/delete`, {}, "delete")}>Delete my record instead</button></p>
    </Public>
  );
}
