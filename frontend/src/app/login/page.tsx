"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, Field, inputCls } from "@/components/ui";
import { api, setToken } from "@/lib/api";

const PEOPLE = [
  { email: "eleanor@tarnwick.example", name: "Eleanor Marsh", role: "Owner", does: "Sees the pipeline, risk, data quality and cost" },
  { email: "daniel@tarnwick.example", name: "Daniel Okafor", role: "Consultant", does: "Approves outreach, submissions and offers" },
  { email: "ingrid@tarnwick.example", name: "Ingrid Vos", role: "Compliance", does: "Signs off checks and approves deletions" },
  { email: "omar@tarnwick.example", name: "Omar Haddad", role: "Finance", does: "Approves invoices, reminders and escalations" },
];

export default function Login() {
  const router = useRouter();
  const [email, setEmail] = useState(PEOPLE[1].email);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function go(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setToken((await api.post("/login", { email, password })).token);
      router.replace("/");
    } catch (x) {
      setError((x as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-dvh lg:grid-cols-[1.1fr_1fr]">
      <div className="flex flex-col justify-between gap-10 bg-brand-dark p-8 text-white sm:p-14">
        <p className="text-lg font-bold">Tarnwick Talent</p>
        <div className="max-w-lg">
          <h1 className="text-4xl font-bold leading-[1.1] tracking-tight">The admin is drafted. You decide what goes out.</h1>
          <p className="mt-5 text-lg text-white/80">Outreach, CV packs, client chasing and compliance, prepared from your own records. Every line shows <mark>where it came from</mark>.</p>
        </div>
        <p className="text-sm text-white/70">Demo on a fictional agency. Every person, company and document is generated, and no message leaves this system.</p>
      </div>
      <form onSubmit={go} className="mx-auto flex w-full max-w-md flex-col justify-center gap-5 p-8">
        <h2 className="text-2xl font-bold tracking-tight">Sign in</h2>
        <fieldset className="space-y-2">
          <legend className="mb-2 text-sm font-medium">Choose a role</legend>
          {PEOPLE.map((p) => (
            <label key={p.email} className={`flex cursor-pointer gap-3 rounded-md border p-3 ${email === p.email ? "border-brand bg-brand-tint" : "border-line bg-card hover:bg-wash"}`}>
              <input type="radio" name="who" className="mt-1 accent-brand" checked={email === p.email} onChange={() => setEmail(p.email)} />
              <span><span className="font-semibold">{p.role}</span>, {p.name}<span className="block text-sm text-soft">{p.does}</span></span>
            </label>
          ))}
        </fieldset>
        <Field label="Password"><input type="password" required autoFocus autoComplete="current-password" className={inputCls} value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        {error && <p role="alert" className="text-stop">{error}</p>}
        <Button type="submit" kind="main" busy={busy}>Sign in</Button>
      </form>
    </main>
  );
}
