"use client";
import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Any, api, ApiError, getToken, setToken } from "./api";

type Toast = { id: number; text: string; bad?: boolean };
type Ctx = { me: Any; region: string; setRegion: (r: string) => void; refresh: () => Promise<void>; say: (t: string, bad?: boolean) => void; signOut: () => void; version: number };
const C = createContext<Ctx | null>(null);
export const useApp = () => useContext(C)!;

export function AppProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [me, setMe] = useState<Any>(null);
  const [region, setRegion] = useState("");
  const [version, setVersion] = useState(0);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [down, setDown] = useState("");
  const ids = useRef(0);

  const say = useCallback((text: string, bad = false) => {
    const id = ++ids.current;
    setToasts((t) => [...t.slice(-2), { id, text, bad }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), bad ? 8000 : 5000);
  }, []);
  const signOut = useCallback(() => {
    setToken(null);
    router.replace("/login");
  }, [router]);
  const refresh = useCallback(async () => {
    try {
      setMe(await api.get("/me"));
      setVersion((v) => v + 1);
      setDown("");
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) signOut();
      else setDown((e as Error).message);
    }
  }, [signOut]);

  useEffect(() => {
    if (!getToken()) router.replace("/login");
    else refresh();
  }, [refresh, router]);

  if (!me)
    return (
      <div className="grid min-h-dvh place-items-center p-6 text-soft" role="status">
        {down ? (
          <div className="text-center">
            <p className="text-ink">{down}</p>
            <button className="mt-3 rounded-md bg-brand px-4 py-2 font-medium text-white" onClick={refresh}>Try again</button>
          </div>
        ) : "Loading…"}
      </div>
    );
  return (
    <C.Provider value={{ me, region, setRegion, refresh, say, signOut, version }}>
      {children}
      <div className="pointer-events-none fixed inset-x-4 bottom-4 z-50 flex flex-col items-end gap-2" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`pointer-events-auto max-w-md rounded-md px-4 py-3 text-sm text-white shadow-lg ${t.bad ? "bg-stop" : "bg-ink"}`}>{t.text}</div>
        ))}
      </div>
    </C.Provider>
  );
}

/** Page and region. When either changes, old rows are cleared so nobody clicks a row from the last region. */
const scope = (path: string) => `${path.split("?")[0]}|${new URLSearchParams(path.split("?")[1]).get("region") ?? ""}`;

/** Loads data, keeps the old data on screen while refreshing, and reports errors in place. */
export function useLoad<T = Any>(path: string | null, deps: unknown[] = []) {
  const { version } = useApp();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  const last = useRef<string | null>(null);
  useEffect(() => {
    if (!path) {
      setData(null);
      return;
    }
    let live = true;
    if (!last.current || scope(last.current) !== scope(path)) setData(null);
    last.current = path;
    api.get(path).then((d) => live && (setData(d), setError("")), (e) => live && (setError(e.message), setData(null)));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, version, tick, ...deps]);
  return { data, error, reload: () => setTick((t) => t + 1), setData };
}

/** Runs one action at a time and shows the reason when it fails. */
export function useAct() {
  const { say, refresh } = useApp();
  const [busy, setBusy] = useState("");
  const run = useCallback(
    async (key: string, fn: () => Promise<string | void>, keep = false) => {
      setBusy(key);
      try {
        const msg = await fn();
        if (msg) say(msg);
        if (!keep) await refresh();
        return true;
      } catch (e) {
        say((e as Error).message, true);
        return false;
      } finally {
        setBusy("");
      }
    },
    [say, refresh],
  );
  return { busy, run };
}
