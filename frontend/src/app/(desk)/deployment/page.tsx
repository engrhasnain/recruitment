import { Card, Note, Page, Table } from "@/components/ui";

const W = [
  ["Week 1", "Connect and configure", "ATS access and a data export, mailbox permissions, region rules confirmed by counsel. Your own instance set up in your own cloud account, with templates, rubrics and approval rules loaded.", "Access and data received, region rules confirmed"],
  ["Week 2", "Audit and tune", "Database audit run and shared. Chosen modules switched on and tuned on your data, with your branding on every output.", "The audit report"],
  ["Week 3", "Test and pilot", "Acceptance tests run on your data. Three to five consultants use it on live work in draft-only mode. Weak drafts are fixed daily.", "Acceptance tests pass on your data"],
  ["Week 4", "Go live", "Everyone trained, admin guide handed over, live sending switched on with approvals.", "Draft quality and approvals, by your pilot lead"],
];
const NEED = [["Signed data processing agreement", "Before any data moves"], ["A project lead and a compliance contact", "Kick-off"], ["ATS admin access, or a full data export", "End of week 1"], ["Mailbox and calendar permissions for pilot users", "End of week 1"], ["Counsel's confirmation of the region rules", "End of week 1"], ["CV and email templates, job-ad style, terms of business", "Week 2"], ["Three to five consultants for the pilot", "Week 3"]];

export default function Deployment() {
  return (
    <Page title="Four-week install" lead="One private instance for your agency, in your own cloud account, with its own database, storage and keys. Your ATS stays the system of record.">
      <ol className="space-y-3">{W.map(([w, t, d, g]) => <li key={w} className="rounded-lg border border-line bg-card p-5"><div className="grid gap-x-6 gap-y-1 md:grid-cols-[140px_1fr]"><p className="font-semibold text-brand">{w}</p><div><h2 className="font-semibold">{t}</h2><p>{d}</p>{g && <p className="mt-2 text-sm"><span className="font-semibold">You sign off:</span> {g}</p>}</div></div></li>)}</ol>
      <Card flush title="What we need from you"><Table head={["Item", "Needed by"]}>{NEED.map(([a, b]) => <tr key={a}><td>{a}</td><td className="whitespace-nowrap">{b}</td></tr>)}</Table></Card>
      <Note>Demos and trial builds run on our cloud with invented data. Once you buy, the platform runs in your own cloud account. Four weeks is the standard plan; a larger agency or a second ATS can take up to six. The standard scope is proposed as the platform core, one ATS connection and up to five modules. Further modules follow after go-live. ATS write-back depends on what your vendor allows, and we check that before promising it.</Note>
    </Page>
  );
}
