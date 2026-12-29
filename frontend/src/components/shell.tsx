"use client";
import clsx from "clsx";
import { Activity, BriefcaseBusiness, ChartNoAxesColumn, CheckCheck, DatabaseZap, FileText, FolderSync, Gauge, Globe, Handshake, LogOut, Map, Menu, MessageSquareText, MessagesSquare, Receipt, Repeat, RotateCcw, ShieldCheck, TimerReset, Workflow } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, COUNTRY } from "@/lib/api";
import { useAct, useApp } from "@/lib/app";

const NAV = [
  { head: "", items: [["/", "Dashboard", Gauge], ["/approvals", "Approvals", CheckCheck]] },
  { head: "Win clients", items: [["/pipeline", "Client pipeline", Handshake]] },
  { head: "Find and screen", items: [["/reactivation", "Database reactivation", DatabaseZap], ["/intake", "Job intake and ads", BriefcaseBusiness], ["/screening", "Candidate screening", MessagesSquare]] },
  { head: "Submit and close", items: [["/packs", "Submission packs", FileText], ["/feedback", "Client feedback", MessageSquareText], ["/offers", "Offers and guarantees", Activity]] },
  { head: "Temp desk", items: [["/timesheets", "Timesheets and invoices", Receipt], ["/redeploy", "Redeployment", Repeat]] },
  { head: "Operate", items: [["/hygiene", "Data clean-up", FolderSync], ["/compliance", "Compliance", ShieldCheck]] },
  { head: "Control", items: [["/audit", "Audit log", ChartNoAxesColumn], ["/rules", "Region rules", Globe], ["/usage", "Time and AI cost", TimerReset]] },
  { head: "Next", items: [["/roadmap", "Roadmap modules", Map], ["/deployment", "Four-week install", Workflow]] },
] as const;

export function Shell({ children }: { children: React.ReactNode }) {
  const { me, region, setRegion, signOut } = useApp();
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const { busy, run } = useAct();
  useEffect(() => setOpen(false), [path]);

  return (
    <div className="lg:grid lg:min-h-dvh lg:grid-cols-[248px_minmax(0,1fr)]">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-card focus:px-3 focus:py-2">Skip to content</a>
      <div className={clsx("bg-brand-dark text-white lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col", open && "flex flex-col")}>
        <div className="flex items-center justify-between px-5 py-4">
          <div><p className="text-lg font-bold leading-tight">{me.agency}</p><p className="text-[13px] text-white/70">Demo on a fictional agency</p></div>
          <button className="rounded p-2 lg:hidden" aria-label="Menu" aria-expanded={open} onClick={() => setOpen(!open)}><Menu size={22} /></button>
        </div>
        <nav aria-label="Main" className={clsx("flex-1 overflow-y-auto px-3 pb-4", open ? "block" : "hidden lg:block")}>
          {NAV.map((g) => (
            <div key={g.head} className="mt-3 first:mt-0">
              {g.head && <p className="px-2 pb-1 text-[13px] text-white/60">{g.head}</p>}
              {g.items.map(([href, label, Icon]) => (
                <Link key={href} href={href} aria-current={path === href ? "page" : undefined} className={clsx("flex items-center gap-2.5 rounded-md px-2 py-1.5 text-[14.5px]", path === href ? "bg-white text-brand-dark font-semibold" : "text-white/90 hover:bg-white/10")}>
                  <Icon size={17} aria-hidden />{label}
                  {href === "/approvals" && me.pending > 0 && <span className="num ml-auto rounded bg-marker px-1.5 text-[13px] font-semibold text-ink">{me.pending}</span>}
                </Link>
              ))}
            </div>
          ))}
        </nav>
        <div className={clsx("items-center justify-between border-t border-white/15 px-5 py-3", open ? "flex" : "hidden lg:flex")}>
          <div className="min-w-0"><p className="truncate font-medium">{me.user.name}</p><p className="truncate text-[13px] text-white/70">{me.user.title}</p></div>
          <button onClick={signOut} className="rounded p-2 hover:bg-white/10" aria-label="Sign out" title="Sign out"><LogOut size={18} /></button>
        </div>
      </div>
      <div className="min-w-0">
        <div className="sticky top-0 z-20 flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-card px-4 py-2.5 sm:px-8">
          <div role="group" aria-label="Region" className="flex flex-wrap gap-1">
            {["", ...Object.keys(me.regions)].map((r) => (
              <button key={r} aria-pressed={region === r} onClick={() => setRegion(r)} className={clsx("rounded px-2.5 py-1 text-sm font-medium", region === r ? "bg-brand text-white" : "text-soft hover:bg-wash")}>{r ? COUNTRY[r] : "All regions"}</button>
            ))}
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-2 text-sm">
            <span className="text-soft" title={me.llm_provider === "free" ? "Drafts are written by a free model. Use fake data only." : me.llm === "live" ? "Drafts are written by Claude" : "No API key is set, so drafts come from the built-in offline engine"}>{me.llm_provider === "free" ? "AI: free model" : me.llm === "live" ? "AI: Claude" : "AI: offline drafting"}</span>
            <button disabled={!!busy} className="rounded border border-line px-2.5 py-1 font-medium hover:bg-wash disabled:opacity-50" title={me.clock_offset_hours ? `The demo clock is ${Math.round(me.clock_offset_hours / 24)} day(s) ahead` : "Move the demo clock to trigger timers"}
              onClick={() => run("clock", async () => { await api.post("/demo/advance", { hours: 24 }); return "The demo clock moved forward one day."; })}>Skip 1 day{me.clock_offset_hours ? ` (+${Math.round(me.clock_offset_hours / 24)})` : ""}</button>
            <button disabled={!!busy} className="inline-flex items-center gap-1.5 rounded border border-line px-2.5 py-1 font-medium hover:bg-wash disabled:opacity-50"
              onClick={() => confirm("Reset the demo? Everything done since it was loaded will be cleared.") && run("reset", async () => { await api.post("/demo/reset"); setRegion(""); return "Demo reset to a clean state."; })}><RotateCcw size={14} aria-hidden />Reset demo</button>
          </div>
        </div>
        <main id="main">{children}</main>
      </div>
    </div>
  );
}
