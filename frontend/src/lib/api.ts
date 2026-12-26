/**
 * Talks to the Django API.
 *
 * The API address comes from NEXT_PUBLIC_API_URL (see .env.example);
 * it defaults to http://localhost:8000 for a laptop.
 * After login the access and refresh tokens are kept in the browser's
 * localStorage. When the access token expires, it is refreshed once.
 */
import { inUse } from "./idle";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

const ACCESS = "stayhub.access";
const REFRESH = "stayhub.refresh";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export const tokens = {
  get access() {
    return typeof window === "undefined" ? null : localStorage.getItem(ACCESS);
  },
  get refresh() {
    return typeof window === "undefined" ? null : localStorage.getItem(REFRESH);
  },
  set(access: string, refresh?: string) {
    localStorage.setItem(ACCESS, access);
    if (refresh) localStorage.setItem(REFRESH, refresh);
  },
  clear() {
    localStorage.removeItem(ACCESS);
    localStorage.removeItem(REFRESH);
  },
};

async function refreshAccess(): Promise<boolean> {
  const refresh = tokens.refresh;
  if (!refresh) return false;
  const r = await fetch(`${API_URL}/api/auth/token/refresh/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh }),
  });
  if (!r.ok) return false;
  const data = await r.json();
  tokens.set(data.access, data.refresh);
  return true;
}

export async function api<T = unknown>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (tokens.access) headers.set("Authorization", `Bearer ${tokens.access}`);
  let r: Response;
  try {
    r = await fetch(`${API_URL}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, `Cannot reach the StayHub server at ${API_URL}. Is the backend running?`);
  }
  if (r.status === 401 && retry && (await refreshAccess())) return api<T>(path, init, false);
  if (!r.ok) {
    let msg = r.status >= 500 ? "StayHub could not save or load this. Please try once more. If it happens again, tell the Super admin." : r.statusText;
    try {
      const body = await r.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body);
    } catch {}
    throw new ApiError(r.status, msg);
  }
  return r.json() as Promise<T>;
}

/** A picture that needs the login, as an address for <img>. The caller frees it with URL.revokeObjectURL. */
export async function pictureUrl(path: string, retry = true): Promise<string> {
  const r = await fetch(`${API_URL}${path}`, { headers: tokens.access ? { Authorization: `Bearer ${tokens.access}` } : {} });
  if (r.status === 401 && retry && (await refreshAccess())) return pictureUrl(path, false);
  if (!r.ok) throw new Error(r.statusText || `Error ${r.status}`);
  return URL.createObjectURL(await r.blob());
}

/** Open a PDF from the API (invoice, receipt) in a new browser tab, to view, print or save. */
export async function openPdf(path: string, retry = true): Promise<string | null> {
  const win = window.open("", "_blank");
  try {
    const r = await fetch(`${API_URL}${path}`, { headers: tokens.access ? { Authorization: `Bearer ${tokens.access}` } : {} });
    if (r.status === 401 && retry && (await refreshAccess())) {
      win?.close();
      return openPdf(path, false);
    }
    if (!r.ok) throw new Error(r.statusText || `Error ${r.status}`);
    const url = URL.createObjectURL(await r.blob());
    if (win) win.location.href = url;
    else window.location.href = url;
    return null;
  } catch (e) {
    win?.close();
    return e instanceof Error ? e.message : String(e);
  }
}

/** Download a file from the API. A `body` makes it a POST. Returns the error message (or null when it worked). */
export async function download(path: string, body?: unknown, retry = true): Promise<string | null> {
  const headers: Record<string, string> = tokens.access ? { Authorization: `Bearer ${tokens.access}` } : {};
  if (body) headers["Content-Type"] = "application/json";
  try {
    const r = await fetch(`${API_URL}${path}`, { method: body ? "POST" : "GET", headers, body: body ? JSON.stringify(body) : undefined });
    if (r.status === 401 && retry && (await refreshAccess())) return download(path, body, false);
    if (!r.ok) {
      const text = await r.text();
      try {
        const d = JSON.parse(text);
        return d.detail || text;
      } catch {
        return r.statusText || `Error ${r.status}`;
      }
    }
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") ?? "")?.[1] ?? "stayhub-file";
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
    return null;
  } catch {
    return `Cannot reach the StayHub server at ${API_URL}. Is the backend running?`;
  }
}

export async function login(username: string, password: string) {
  const data = await api<{ access: string; refresh: string }>(
    "/api/auth/token/",
    { method: "POST", body: JSON.stringify({ username, password }) },
    false,
  );
  tokens.set(data.access, data.refresh);
  inUse();
}

export type Page<T> = { count: number; next: string | null; previous: string | null; results: T[] };

export type MenuItem = { code: string; name: string; icon: string; route: string; access: "FULL" | "VIEW" };

export type Me = {
  id: number;
  username: string;
  name: string;
  role: { code: string; name: string } | null;
  level: number;
  is_super_admin: boolean;
  org_unit: { id: number; name: string; path: string; level: number } | null;
  govt_rate_eligible: boolean;
  approval_rights: string[];
  menu: MenuItem[];
  /** "first": the password was given by the Super admin; "old": it is too old. Then nothing else works. */
  password_due: "" | "first" | "old";
  min_length: number;
  /** Minutes without use before the page signs out; 0 = never. */
  idle_minutes: number;
};
