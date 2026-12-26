"use client";

import { FileSpreadsheet, FileText } from "lucide-react";
import { useState } from "react";

import { DataTable } from "@/components/reports/data-table";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/field";
import { download } from "@/lib/api";
import { type Period, type ReportOptions, type TableData, search } from "@/lib/reports";
import { useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

/** The list of reports; the chosen one is shown below with its Excel and PDF files. */
export function Library({ options, period, picked, pick }: { options: ReportOptions; period: Period; picked: string | null; pick: (key: string) => void }) {
  return (
    <div className="grid gap-5 lg:grid-cols-[18rem_minmax(0,1fr)]">
      <Card className="h-fit p-2">
        {options.reports.map((r) => (
          <button key={r.key} onClick={() => pick(r.key)} aria-current={picked === r.key}
            className={cn("block w-full rounded-xl px-3 py-2 text-left transition", picked === r.key ? "bg-acc-soft" : "hover:bg-bg")}>
            <span className={cn("block text-sm font-semibold", picked === r.key ? "text-acc" : "text-ink")}>{r.name}</span>
            <span className="block text-xs text-mute">{r.about}</span>
          </button>
        ))}
      </Card>
      {picked ? <Report key={picked} id={picked} period={period} /> : <Card className="p-10 text-center text-sm text-mute">Choose a report.</Card>}
    </div>
  );
}

function Report({ id, period }: { id: string; period: Period }) {
  const q = search(period);
  const { data: t, error, loading } = useApi<TableData & { scope: string; period: string }>(`/api/reports/${id}/?${q}`);
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const get = async (as: "xlsx" | "pdf") => {
    setBusy(as);
    setFailed(await download(`/api/reports/${id}/file/?${q}&as=${as}`));
    setBusy(null);
  };
  return (
    <Card className={cn("h-fit min-w-0 overflow-hidden transition-opacity", loading && t && "opacity-60")}>
      <div className="flex flex-wrap items-start justify-between gap-3 px-5 py-4">
        <div className="min-w-0">
          <h2 className="font-semibold text-ink">{t?.title ?? "Loading…"}</h2>
          {t && <p className="text-xs text-mute">{t.scope}, {t.period}. {t.note}</p>}
        </div>
        <div className="flex gap-2">
          <Button size="sm" variant="outline" disabled={!t || !!busy} onClick={() => get("xlsx")}><FileSpreadsheet className="h-4 w-4" /> {busy === "xlsx" ? "Making…" : "Excel"}</Button>
          <Button size="sm" variant="outline" disabled={!t || !!busy} onClick={() => get("pdf")}><FileText className="h-4 w-4" /> {busy === "pdf" ? "Making…" : "PDF"}</Button>
        </div>
      </div>
      {(failed || error) && <div className="px-5 pb-3"><ErrorNote error={failed ?? error} /></div>}
      {t && <DataTable t={t} sortable={t.count === t.rows.length} />}
      {t && t.count > t.rows.length && (
        <p className="border-t border-line px-5 py-3 text-xs text-mute">The first {t.rows.length} of {t.count.toLocaleString("en-IN")} lines; the totals are for all of them. The Excel file has every line.</p>
      )}
    </Card>
  );
}
