"use client";

import { Download, Search } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { download } from "@/lib/api";
import { fmtDateTime } from "@/lib/bookings";
import type { LogRow } from "@/lib/super-admin";
import { useApi } from "@/lib/useApi";

type Log = { count: number; page: number; pages: number; areas: string[]; rows: LogRow[] };

/** Who changed what, newest first. */
export function ActivityLog() {
  const [f, setF] = useState({ q: "", area: "", date_from: "", date_to: "" });
  const [page, setPage] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const query = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
  const log = useApi<Log>(`/api/super-admin/activity/?page=${page}&${query}`);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    setF({ ...f, [k]: e.target.value });
    setPage(1);
  };
  async function file() {
    setBusy(true);
    setError(await download(`/api/super-admin/activity/file/?${query}`));
    setBusy(false);
  }
  const d = log.data;
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
          <Input className="w-64 pl-9" placeholder="Search person or change" aria-label="Search person or change" value={f.q} onChange={set("q")} />
        </div>
        <Select value={f.area} onChange={set("area")} aria-label="Area">
          <option value="">Everything</option>
          {d?.areas.map((a) => <option key={a}>{a}</option>)}
        </Select>
        <label className="flex items-center gap-2 text-sm text-mute">From <Input type="date" className="w-40" value={f.date_from} onChange={set("date_from")} /></label>
        <label className="flex items-center gap-2 text-sm text-mute">to <Input type="date" className="w-40" value={f.date_to} onChange={set("date_to")} /></label>
        <Button variant="outline" className="ml-auto" disabled={busy || !d?.count} onClick={file}><Download className="h-4 w-4" /> {busy ? "Making the file…" : "Excel"}</Button>
      </div>
      <div className="mb-3 empty:hidden"><ErrorNote error={error ?? log.error} /></div>
      <Card className="overflow-hidden">
        {d ? <LogLines rows={d.rows} /> : <p className="p-5 text-sm text-mute">Loading…</p>}
        {d && !d.rows.length && <p className="px-5 py-8 text-center text-sm text-mute">Nothing matches.</p>}
        {d && d.pages > 1 && (
          <div className="flex items-center justify-between border-t border-line px-5 py-3 text-sm text-mute">
            <span>Page {d.page} of {d.pages} · {d.count.toLocaleString("en-IN")} lines</span>
            <span className="flex gap-2">
              <Button size="sm" variant="outline" disabled={d.page <= 1} onClick={() => setPage(d.page - 1)}>Newer</Button>
              <Button size="sm" variant="outline" disabled={d.page >= d.pages} onClick={() => setPage(d.page + 1)}>Older</Button>
            </span>
          </div>
        )}
      </Card>
      <p className="mt-3 text-xs text-mute">Nobody can change or delete a line. Bookings, bills, guests and room status have a history of their own on their pages.</p>
    </div>
  );
}

export function LogLines({ rows }: { rows: LogRow[] }) {
  return (
    <ul className="divide-y divide-line text-sm">
      {rows.map((r) => (
        <li key={r.id} className="grid gap-x-5 gap-y-1 px-5 py-3 md:grid-cols-[150px_210px_minmax(0,1fr)_auto]">
          <span className="tabular text-mute">{fmtDateTime(r.at)}</span>
          <span className="text-ink">{r.who}</span>
          <span className="min-w-0">
            <span className="text-ink">{r.text}</span>
            {r.changes.filter((c) => c.old || c.new !== "changed").map((c) => (
              <span key={c.field} className="block break-words text-xs text-mute">{c.field}: {c.old && <>{c.old} → </>}<b className="font-semibold text-ink">{c.new || "none"}</b></span>
            ))}
          </span>
          <span><Badge>{r.area}</Badge></span>
        </li>
      ))}
    </ul>
  );
}
