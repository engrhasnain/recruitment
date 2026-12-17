"use client";
import Link from "next/link";
import { useState } from "react";
import { Any, api } from "@/lib/api";
import { useAct, useApp, useLoad } from "@/lib/app";
import { Badge, Button, Card, Field, inputCls, Note } from "./ui";

const SAMPLE = "Riley Thornfield\nSenior Backend Engineer\nriley.thornfield@mail.example\n+44 0000 004412\nBackend engineer in London with 9 years of experience in payments and logistics.\nExperience\nSenior Backend Engineer, Copperlane Software, Apr 2020 to present\n- Built Python services that handle order updates for 6 partner companies\n- Tuned PostgreSQL queries and brought the slowest report down by 34%\nBackend Engineer, Millbrook Data, Jan 2017 to Mar 2020\n- Moved 4 services to AWS and lowered hosting costs by 21%";
const EMPTY = { name: "", email: "", phone: "", title: "", city: "", years: "0", notes: "" };

/** Upload or paste a CV, check what was read, then create the ATS record with the original file attached. */
export function CvCard() {
  const { me } = useApp();
  const { data: opt } = useLoad("/m8/options");
  const { busy, run } = useAct();
  const [file, setFile] = useState<File | null>(null);
  const [text, setText] = useState(SAMPLE);
  const [cv, setCv] = useState<Any>(null);
  const [f, setF] = useState(EMPTY);
  const [made, setMade] = useState<Any>(null);
  const show = (r: Any) => {
    const v = (k: string) => r.fields[k]?.value ?? "";
    const pick = (list: string[], x: string) => list.find((o) => o.toLowerCase() === x.toLowerCase()) ?? "";
    setCv(r);
    setMade(null);
    setF({ ...EMPTY, name: v("Name"), email: v("Email"), phone: v("Phone"), title: pick(opt?.titles ?? [], v("Job title")), city: pick((opt?.cities ?? []).map((c: Any) => c.name), v("Location")), years: v("Years of experience") || "0" });
  };
  const read = (x: File | null) => run("cv", async () => { if (x && x.size > 4 * 1024 * 1024) throw new Error("This file is larger than 4 MB."); return show(x ? await api.upload("/m8/cv-file", x) : await api.post("/m8/parse-cv", { text })); }, true);
  const save = () => run("save", async () => {
    const body = file ?? new File([text], "pasted-cv.txt", { type: "text/plain" });
    setMade(await api.upload(`/m8/candidates?${new URLSearchParams(f)}`, body));
    return "Record created in the ATS, with the original CV attached.";
  });
  const set = (k: keyof typeof EMPTY) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <Card title="Add a candidate from a CV">
      <Field label="CV file" hint="Word, PDF or plain text, up to 4 MB. Use invented details only in this demo."><input type="file" accept=".docx,.pdf,.txt" className={`${inputCls} text-sm`} onChange={(e) => { const x = e.target.files?.[0] ?? null; setFile(x); setCv(null); setMade(null); if (x) read(x); }} /></Field>
      {!file && <><Field label="Or paste the text"><textarea rows={6} className={`${inputCls} mt-3 text-sm`} value={text} onChange={(e) => { setText(e.target.value); setCv(null); setMade(null); }} /></Field><Button className="mt-2" disabled={!text.trim()} busy={busy === "cv"} onClick={() => read(null)}>Read the CV</Button></>}
      {file && busy === "cv" && <p role="status" className="mt-3 text-sm text-soft">Reading the CV…</p>}
      {cv && (
        <>
          <dl className="mt-4 divide-y divide-line text-sm">
            {Object.entries(cv.fields).map(([k, v]: [string, Any]) => <div key={k} className="grid grid-cols-[150px_1fr] gap-2 py-1.5"><dt className="text-soft">{k}</dt><dd className="min-w-0 break-words">{v ? <>{v.value} <span className="font-mono text-[12px] text-soft">{v.ref}</span></> : <Badge tone="wait">Missing, left blank</Badge>}</dd></div>)}
            <div className="grid grid-cols-[150px_1fr] gap-2 py-1.5"><dt className="text-soft">Skills</dt><dd>{cv.skills.map((s: Any) => s.value).join(", ") || "None recognised"}</dd></div>
            <div className="grid grid-cols-[150px_1fr] gap-2 py-1.5"><dt className="text-soft">Jobs</dt><dd>{cv.history.length ? cv.history.map((h: Any) => `${h.title}, ${h.company}`).join("; ") : <Badge tone="wait">No dated jobs found</Badge>}</dd></div>
          </dl>
          {made ? (
            <div className="mt-4"><Note tone="brand"><strong>Record {made.id} created for {made.name}.</strong> {made.job_id ? <><Link className="text-link underline" href={`/packs?job=${made.job_id}`}>Build a submission pack</Link>.</> : "No open job has this title in this country."} <button className="text-link underline" onClick={() => run("orig", () => api.file(`/m8/candidates/${made.id}/file`, file?.name ?? "pasted-cv.txt"), true)}>Download the original</button>.</Note></div>
          ) : me.user.role === "consultant" && (
            <form className="mt-4 grid gap-3 rounded-md bg-page p-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save(); }}>
              <p className="text-sm font-semibold sm:col-span-2">Check the details, then add the record</p>
              <Field label="Name"><input required maxLength={80} className={inputCls} value={f.name} onChange={set("name")} /></Field>
              <Field label="Email"><input required type="email" className={inputCls} value={f.email} onChange={set("email")} /></Field>
              <Field label="Phone"><input maxLength={40} className={inputCls} value={f.phone} onChange={set("phone")} /></Field>
              <Field label="Years of experience"><input required type="number" min={0} max={60} className={inputCls} value={f.years} onChange={set("years")} /></Field>
              <Field label="Job title"><select required className={inputCls} value={f.title} onChange={set("title")}><option value="">Choose…</option>{opt?.titles.map((t: string) => <option key={t}>{t}</option>)}</select></Field>
              <Field label="Location"><select required className={inputCls} value={f.city} onChange={set("city")}><option value="">Choose…</option>{opt?.cities.map((c: Any) => <option key={c.name} value={c.name}>{c.name}, {opt.countries[c.country]}</option>)}</select></Field>
              <div className="sm:col-span-2"><Field label="Call notes (optional)" hint="One note per line, for example: Available with 1 month notice."><textarea rows={3} className={`${inputCls} text-sm`} value={f.notes} onChange={set("notes")} /></Field></div>
              <div className="sm:col-span-2"><Button type="submit" kind="main" busy={busy === "save"}>Add to the ATS</Button></div>
            </form>)}
        </>)}
    </Card>
  );
}
