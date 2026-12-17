import { Badge, Card, Note, Page } from "@/components/ui";

const M = [
  ["Timesheets, invoicing and credit control", "Temp and contract agencies lose margin to missing timesheets, billing errors and slow collection.", ["Reads timesheets from a portal, email or photo", "Flags hours over the limit, wrong rates and duplicates", "Prepares invoice drafts for your accounting software", "Never moves money and never calculates tax"]],
  ["Temp redeployment", "When an assignment ends, the worker often drops back into the pool unnoticed.", ["Alerts 14, 7 and 3 days before an assignment ends", "Ranks open roles for each worker, with evidence", "Leaves out anyone with an expired check", "The resource manager approves every assignment"]],
  ["Fee protection and client terms", "Clients sometimes hire a candidate directly after you sent the CV.", ["Logs every introduction with date, contact and terms", "Warns before a candidate is sent to the same client twice", "Exports a dated timeline for a dispute in one click", "Uses your own records only"]],
  ["GDPR requests and retention", "Access and deletion requests are handled by hand, across several systems.", ["Finds every record linked to a person", "Prepares the export or deletion for approval", "Tracks the deadline for each country", "Logs what changed and where"]],
  ["Candidate fraud and identity flags", "AI-written CVs, fake profiles and stand-in interviewees are a growing concern.", ["Flags shared phone numbers and near-identical CVs", "Flags overlapping employment dates", "Starts an identity check for high-risk roles", "Flags are for a person to review and never block anyone"]],
] as const;

export default function Roadmap() {
  return (
    <Page title="Roadmap modules" lead="Five more modules run on the same approval queue, audit log and region rules. They are not part of this demo.">
      <Note tone="link"><strong>Built during deployment.</strong> These are descriptions, not working screens. The introduction log and the already-introduced notice already run inside Submission packs.</Note>
      <div className="grid gap-5 md:grid-cols-2">{M.map(([t, why, does]) => <Card key={t} title={t} side={<Badge tone="link">Built during deployment</Badge>}><p>{why}</p><ul className="mt-3 list-disc space-y-1 pl-5 text-sm">{does.map((d) => <li key={d}>{d}</li>)}</ul></Card>)}</div>
    </Page>
  );
}
