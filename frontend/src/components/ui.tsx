"use client";
import clsx from "clsx";
import { Loader2 } from "lucide-react";
import { Any, COUNTRY } from "@/lib/api";

type Tone = "plain" | "brand" | "wait" | "stop" | "link";
const TONE: Record<Tone, string> = { plain: "bg-wash text-ink", brand: "bg-brand-tint text-brand-dark", wait: "bg-wait-tint text-wait", stop: "bg-stop-tint text-stop", link: "bg-link-tint text-link" };

export const Badge = ({ tone = "plain", children }: { tone?: Tone; children: React.ReactNode }) => (
  <span className={clsx("inline-flex items-center gap-1 whitespace-nowrap rounded px-2 py-0.5 text-[13px] font-medium", TONE[tone])}>{children}</span>
);
export const Region = ({ code }: { code: string }) => <Badge>{COUNTRY[code] ?? code}</Badge>;

type Btn = React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: "main" | "quiet" | "danger"; busy?: boolean; small?: boolean };
export const Button = ({ kind = "quiet", busy, small, children, className, disabled, ...p }: Btn) => (
  <button type="button" {...p} disabled={disabled || busy}
    className={clsx("inline-flex items-center justify-center gap-2 rounded-md font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50", small ? "px-3 py-1.5 text-sm" : "px-4 py-2",
      kind === "main" && "bg-brand text-white hover:bg-brand-dark", kind === "quiet" && "border border-line bg-card hover:bg-wash", kind === "danger" && "border border-stop/40 bg-card text-stop hover:bg-stop-tint", className)}>
    {busy && <Loader2 size={15} className="animate-spin" aria-hidden />}
    {children}
  </button>
);

export const Card = ({ title, side, children, className, flush }: { title?: React.ReactNode; side?: React.ReactNode; children?: React.ReactNode; className?: string; flush?: boolean }) => (
  <section className={clsx("min-w-0 rounded-lg border border-line bg-card", className)}>
    {(title || side) && (
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3">
        <h2 className="font-semibold">{title}</h2>
        {side}
      </header>
    )}
    <div className={flush ? "" : "p-5"}>{children}</div>
  </section>
);

export const Page = ({ title, lead, side, children }: { title: string; lead: string; side?: React.ReactNode; children: React.ReactNode }) => (
  <div className="mx-auto max-w-[1320px] space-y-5 px-4 py-6 sm:px-8">
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-3xl">
        <h1 className="text-[26px] font-bold leading-tight tracking-tight">{title}</h1>
        <p className="mt-1 text-soft">{lead}</p>
      </div>
      {side && <div className="flex flex-wrap items-center gap-2">{side}</div>}
    </div>
    {children}
  </div>
);

export const Stat = ({ label, value, note, tone }: { label: string; value: React.ReactNode; note?: React.ReactNode; tone?: "wait" | "stop" }) => (
  <div className="min-w-0 rounded-lg border border-line bg-card px-5 py-4">
    <div className="text-sm text-soft">{label}</div>
    <div className={clsx("num mt-1 text-[28px] font-bold leading-none tracking-tight", tone === "stop" && "text-stop", tone === "wait" && "text-wait")}>{value}</div>
    {note && <div className="mt-2 text-sm text-soft">{note}</div>}
  </div>
);

export const Empty = ({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) => (
  <div className="px-5 py-10 text-center text-soft">
    <p>{children}</p>
    {action && <div className="mt-3">{action}</div>}
  </div>
);
export const Loading = () => <div className="px-5 py-10 text-center text-soft" role="status">Loading…</div>;
export const Fail = ({ text, retry }: { text: string; retry?: () => void }) => (
  <div className="rounded-lg border border-stop/30 bg-stop-tint px-5 py-4 text-stop">{text}{retry && <button className="ml-3 underline" onClick={retry}>Try again</button>}</div>
);
export const Note = ({ tone = "plain", children }: { tone?: Tone; children: React.ReactNode }) => <div className={clsx("rounded-md px-4 py-3 text-sm", TONE[tone])}>{children}</div>;

export const inputCls = "w-full rounded-md border border-line bg-card px-3 py-2 placeholder:text-soft/70";
export const Field = ({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) => (
  <label className="block">
    <span className="mb-1 block text-sm font-medium">{label}</span>
    {children}
    {hint && <span className="mt-1 block text-sm text-soft">{hint}</span>}
  </label>
);

export const Table = ({ head, children }: { head: (string | { t: string; right?: boolean })[]; children: React.ReactNode }) => (
  <div className="overflow-x-auto">
    <table className="w-full text-left text-[14px]">
      <thead className="border-b border-line text-[13px] text-soft">
        <tr>{head.map((h, i) => { const o = typeof h === "string" ? { t: h } : h; return <th key={i} scope="col" className={clsx("whitespace-nowrap px-4 py-2.5 font-medium first:pl-5 last:pr-5", "right" in o && o.right && "text-right")}>{o.t}</th>; })}</tr>
      </thead>
      <tbody className="divide-y divide-line [&_td]:px-4 [&_td]:py-3 [&_td]:align-top [&_td:first-child]:pl-5 [&_td:last-child]:pr-5">{children}</tbody>
    </table>
  </div>
);

/** One measure, one hue. The value is always written next to the bar. */
export const Bars = ({ rows, max, unit = "" }: { rows: { label: string; value: number; note?: string }[]; max?: number; unit?: string }) => {
  const top = max ?? Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="space-y-2.5">
      {rows.map((r) => (
        <li key={r.label} className="grid grid-cols-[minmax(110px,32%)_1fr_auto] items-center gap-3 text-sm" title={`${r.label}: ${r.value.toLocaleString("en-GB")}${unit}${r.note ? `, ${r.note}` : ""}`}>
          <span>{r.label}</span>
          <span className="h-3.5 border-l border-line"><span className="block h-full rounded-r bg-brand" style={{ width: `${Math.max(r.value ? 1 : 0, (r.value / top) * 100)}%` }} /></span>
          <span className="num min-w-12 text-right font-medium">{r.value.toLocaleString("en-GB")}{unit}</span>
        </li>
      ))}
    </ul>
  );
};

/** The evidence panel. The same on every screen: source reference, what it supports, and the line itself. */
export const Evidence = ({ items, title = "Evidence" }: { items: Any[]; title?: string }) => (
  <div>
    <h3 className="text-sm font-semibold">{title}</h3>
    {items.length ? (
      <ul className="mt-2 space-y-2">
        {items.map((e, i) => (
          <li key={i} className="grid grid-cols-[auto_1fr] gap-x-3 text-sm">
            <span className="mt-0.5 h-fit whitespace-nowrap rounded bg-wash px-1.5 py-0.5 font-mono text-[12px] text-soft">{e.ref}</span>
            <span><span className="font-medium">{e.label}. </span><mark>{String(e.text).replace(/^- /, "")}</mark></span>
          </li>
        ))}
      </ul>
    ) : <p className="mt-2 text-sm text-soft">No source lines are attached to this item.</p>}
  </div>
);

const LINKS: Record<string, string> = { c: "Open the candidate page", f: "Open the client feedback page", b: "Open the booking page", w: "Open the worker timesheet page", o: "Open the answer page", ts: "Open the client approval page" };

/** Plain text with the demo's own page links made clickable. */
export const Linked = ({ text }: { text: string }) => (
  <>
    {text.split(/(\/(?:[cfbwo]|ts)\/[\w.\-]+)/).map((p, i) => i % 2 ? (
      <a key={i} href={p} target="_blank" rel="noreferrer" className="break-all font-medium text-link underline">{LINKS[p.split("/")[1]] ?? "Open the page"}</a>
    ) : <span key={i}>{p}</span>)}
  </>
);
