"use client";
import { useEffect, useState } from "react";
import { Any, api } from "@/lib/api";

/** Frame for pages that candidates and clients open from a link. No sign-in. */
export const Public = ({ agency, children, wide }: { agency?: string; children: React.ReactNode; wide?: boolean }) => (
  <div className="flex min-h-dvh flex-col">
    <header className="bg-brand-dark px-5 py-4 text-lg font-bold text-white">{agency ?? "Tarnwick Talent"}</header>
    <main className={`mx-auto w-full flex-1 px-5 py-8 ${wide ? "max-w-2xl" : "max-w-xl"}`}>{children}</main>
    <footer className="px-5 py-4 text-center text-sm text-soft">Demo on a fictional agency with generated data.</footer>
  </div>
);

export function usePublic(path: string) {
  const [data, setData] = useState<Any>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.get(path).then(setData, (e) => setError(e.message));
  }, [path]);
  return { data, error, setData };
}
export const Message = ({ title, children }: { title: string; children?: React.ReactNode }) => <div className="rounded-lg border border-line bg-card p-6"><h1 className="text-2xl font-bold tracking-tight">{title}</h1><div className="mt-2 text-soft">{children}</div></div>;
