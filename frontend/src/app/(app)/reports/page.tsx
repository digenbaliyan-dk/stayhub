"use client";

import { FileText } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Library } from "@/components/reports/library";
import { MisView } from "@/components/reports/mis";
import { PeriodBar } from "@/components/reports/period";
import { PageTitle } from "@/components/shell";
import { type Note, Notice, Tabs } from "@/components/tabs";
import { Button } from "@/components/ui/button";
import { download } from "@/lib/api";
import { type Period, type ReportOptions, presets, search } from "@/lib/reports";
import { useApi } from "@/lib/useApi";

const TABS = [{ key: "mis", label: "Overview" }, { key: "all", label: "All reports" }];

export default function ReportsPage() {
  return (
    <Suspense fallback={<p className="text-sm text-mute">Loading…</p>}>
      <Reports />
    </Suspense>
  );
}

/** Reports & MIS: the management overview, and every report on screen, in Excel or as a PDF. */
function Reports() {
  const router = useRouter();
  const params = useSearchParams();
  const options = useApi<ReportOptions>("/api/reports/options/");
  const [period, setPeriod] = useState<Period>(() => {
    const p = presets().find((x) => x.key === "30")!;
    return { from: p.from, to: p.to, place: "" };
  });
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);
  const tab = params.get("tab") === "all" ? "all" : "mis";

  const pdf = async () => {
    setBusy(true);
    const bad = await download(`/api/reports/mis/file/?${search(period)}`);
    setNote(bad ? { text: bad, bad: true } : null);
    setBusy(false);
  };

  return (
    <div>
      <PageTitle title="Reports & MIS" subtitle="Occupancy, revenue, bookings, bills and dues of the guest houses in your area." />
      <Tabs tabs={TABS} value={tab} onChange={(k) => router.push(`/reports?tab=${k}`)} />
      <Notice note={note} onClose={() => setNote(null)} />
      {options.error && <p className="text-sm text-bad">{options.error}</p>}
      <PeriodBar value={period} onChange={setPeriod} places={options.data}>
        {tab === "mis" && <Button variant="outline" disabled={busy} onClick={pdf}><FileText className="h-4 w-4" /> {busy ? "Making…" : "MIS report (PDF)"}</Button>}
      </PeriodBar>
      {tab === "mis" ? <MisView period={period} />
        : options.data && <Library options={options.data} period={period} picked={params.get("report")} pick={(k) => router.push(`/reports?tab=all&report=${k}`)} />}
    </div>
  );
}
