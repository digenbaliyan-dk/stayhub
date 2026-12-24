/** Shapes returned by /api/reports/ and /api/accounting/, and the period helpers of both screens. */

import { toISO } from "./bookings";
import { inr2 } from "./utils";

type Money = number | string;
export type Cell = string | number | null;
export type Kind = "text" | "date" | "int" | "money" | "percent" | "rating";

export type TableData = {
  title: string;
  note: string;
  count: number;
  columns: { name: string; kind: Kind }[];
  rows: Cell[][];
  totals: Cell[] | null;
};

export type Places = {
  clusters: { id: number; name: string }[];
  properties: { id: number; name: string; cluster: number }[];
};

export type ReportOptions = Places & { reports: { key: string; name: string; about: string }[] };

export type Mis = {
  scope: string;
  period: string;
  days: number;
  compared_with: string;
  kpis: Record<"occupancy" | "adr" | "revpar" | "room_revenue" | "other_revenue" | "nights" | "available" | "commission" | "direct", Money>;
  change: Record<string, number | null>;
  daily: TableData;
  sites: TableData;
  room_types: TableData;
  clusters: TableData | null;
  guest_houses: TableData | null;
};

export type ExportRow = {
  id: number;
  system: "TALLY" | "STATE";
  system_name: string;
  scope: string;
  date_from: string;
  date_to: string;
  vouchers: number;
  total: Money;
  file_name: string;
  created_at: string;
  created_by_name: string;
};

export type Preview = {
  scope: string;
  period: string;
  vouchers: number;
  types: Record<string, number>;
  ledgers: { name: string; group: string; code: string; debit: Money; credit: Money; entries: number }[];
  debit: Money;
  credit: Money;
  no_code: number;
  checks: { text: string; link: string; stop: boolean }[];
  earlier: (ExportRow & { changed: boolean | null })[];
};

export type LedgerRow = {
  id: number;
  kind: "income" | "money" | "fixed";
  purpose: string;
  what: string;
  tally_ledger: string;
  tally_group: string;
  per_property: boolean;
  state_head_code: string;
};

/** What a report covers. Place is "" for everything, "c5" for a cluster, "p12" for a guest house. */
export type Period = { from: string; to: string; place: string };

export function query(p: Period): Record<string, string> {
  const q: Record<string, string> = { date_from: p.from, date_to: p.to };
  if (p.place) q[p.place[0] === "c" ? "cluster" : "property"] = p.place.slice(1);
  return q;
}

export const search = (p: Period) => new URLSearchParams(query(p)).toString();

const back = (d: Date, days: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() - days);

/** Named periods, worked out from today. */
export function presets(now = new Date()): { key: string; label: string; from: string; to: string }[] {
  const y = now.getFullYear();
  const m = now.getMonth();
  const fy = m >= 3 ? y : y - 1; // the financial year starts on 1 April
  const one = (key: string, label: string, a: Date, b: Date) => ({ key, label, from: toISO(a), to: toISO(b) });
  return [
    one("yesterday", "Yesterday", back(now, 1), back(now, 1)),
    one("7", "Last 7 days", back(now, 6), now),
    one("30", "Last 30 days", back(now, 29), now),
    one("month", "This month", new Date(y, m, 1), now),
    one("last", "Last month", new Date(y, m - 1, 1), new Date(y, m, 0)),
    one("year", "This financial year", new Date(fy, 3, 1), now),
  ];
}

export const isNumber = (k: Kind) => k === "money" || k === "int" || k === "percent" || k === "rating";

export function show(v: Cell, kind: Kind): string {
  if (v === null || v === "") return "";
  if (kind === "money") return inr2(v);
  if (kind === "percent") return `${v}%`;
  if (kind === "rating") return Number(v).toFixed(1);
  if (kind === "int") return Number(v).toLocaleString("en-IN");
  if (kind === "date") return new Date(`${v}T00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "2-digit" });
  return String(v);
}
