/* eslint-disable @typescript-eslint/no-explicit-any */
export type Any = any;

const KEY = "agency-token";
export const getToken = () => (typeof window === "undefined" ? null : sessionStorage.getItem(KEY));
export const setToken = (t: string | null) => (t ? sessionStorage.setItem(KEY, t) : sessionStorage.removeItem(KEY));

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

async function call(method: string, path: string, body?: unknown, file?: File) {
  const token = getToken();
  let r: Response;
  try {
    r = await fetch(`/api${path}`, {
      method,
      headers: { ...(file ? { "Content-Type": "application/octet-stream", "X-File-Name": encodeURIComponent(file.name) } : {}), ...(body !== undefined ? { "Content-Type": "application/json" } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: file ?? (body !== undefined ? JSON.stringify(body) : undefined),
      cache: "no-store",
    });
  } catch {
    throw new ApiError("The server cannot be reached. Check that the demo is running.", 0);
  }
  if (!r.ok) {
    const d = await r.json().catch(() => null);
    const msg = typeof d?.detail === "string" ? d.detail : r.status === 422 ? "Some details are missing or not valid." : r.status === 413 ? "This file is too large. The limit is 4 MB." : "Something went wrong on the server. Try again.";
    throw new ApiError(msg, r.status);
  }
  return r;
}

export const api = {
  get: async (p: string): Promise<Any> => (await call("GET", p)).json(),
  post: async (p: string, b: unknown = {}): Promise<Any> => (await call("POST", p, b)).json(),
  put: async (p: string, b: unknown): Promise<Any> => (await call("PUT", p, b)).json(),
  patch: async (p: string, b: unknown): Promise<Any> => (await call("PATCH", p, b)).json(),
  upload: async (p: string, f: File): Promise<Any> => (await call("POST", p, undefined, f)).json(),
  /** Opens or saves a file through the signed-in session, so no token ends up in a link. */
  file: async (p: string, name: string, open = false) => {
    const tab = open ? window.open("", "_blank") : null;
    try {
      const url = URL.createObjectURL(await (await call("GET", p)).blob());
      if (tab) tab.location.href = url;
      else {
        const a = document.createElement("a");
        a.href = url;
        a.download = name;
        a.click();
      }
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (e) {
      tab?.close();
      throw e;
    }
  },
};

const D = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const T = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const S = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
export const day = (s: string) => D.format(new Date(s.length === 10 ? `${s}T12:00` : s));
export const stamp = (s: string) => T.format(new Date(s));
export const slot = (s: string) => S.format(new Date(s));
export const n = (x: number) => x.toLocaleString("en-GB");
export const COUNTRY: Record<string, string> = { GB: "UK", US: "US", DE: "Germany", NL: "Netherlands" };
