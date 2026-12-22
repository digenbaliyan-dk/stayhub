"use client";

import { useState } from "react";

import { Difference } from "@/components/night-audit/report";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { fmtDate } from "@/lib/bookings";
import type { AuditState, Overview as Data } from "@/lib/night-audit";
import { cn, inr } from "@/lib/utils";

const STATES: { key: AuditState; label: string; tone: "red" | "blue" | "neutral" | "green" }[] = [
  { key: "LATE", label: "Late", tone: "red" },
  { key: "TONIGHT", label: "To close tonight", tone: "blue" },
  { key: "CLOSED", label: "Up to date", tone: "green" },
  { key: "NEW", label: "Not started", tone: "neutral" },
];

/** Every guest house in the user's area: who has closed the day and who is late. */
export function Overview({ d, open, report }: { d: Data; open: (property: number) => void; report: (close: number) => void }) {
  const [only, setOnly] = useState<AuditState | null>(null);
  const rows = only ? d.properties.filter((p) => p.state === only) : d.properties;
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {STATES.map((s) => (
          <button key={s.key} aria-pressed={only === s.key} onClick={() => setOnly(only === s.key ? null : s.key)}
            className={cn("rounded-2xl border bg-card p-5 text-left transition hover:border-acc/50", only === s.key ? "border-acc ring-4 ring-acc/15" : "border-line")}>
            <Badge tone={s.tone}>{s.label}</Badge>
            <span className="tabular mt-2 block text-2xl font-bold text-ink">{d.count[s.key]}</span>
          </button>
        ))}
      </div>
      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-2.5 font-semibold">Guest house</th>
                <th className="px-3 py-2.5 font-semibold">Night audit</th>
                <th className="px-3 py-2.5 font-semibold">Last closed</th>
                <th className="px-3 py-2.5 text-right font-semibold">Occupancy</th>
                <th className="px-3 py-2.5 text-right font-semibold">Revenue</th>
                <th className="px-3 py-2.5 text-right font-semibold">Collected</th>
                <th className="px-3 py-2.5 text-right font-semibold">Cash count</th>
                <th className="px-5 py-2.5" />
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => {
                const s = STATES.find((x) => x.key === p.state)!;
                return (
                  <tr key={p.property} className="border-b border-line last:border-0">
                    <td className="px-5 py-2.5 font-medium text-ink">{p.property_name}<span className="block text-xs font-normal text-mute">{p.cluster}</span></td>
                    <td className="px-3 py-2.5"><Badge tone={s.tone}>{p.state === "LATE" ? `${p.days_late} day${p.days_late > 1 ? "s" : ""} late` : s.label}</Badge></td>
                    <td className="px-3 py-2.5">{p.close ? <button className="font-semibold text-acc hover:underline" onClick={() => report(p.close!)}>{fmtDate(p.last_closed!)}</button> : "–"}</td>
                    <td className="tabular px-3 py-2.5 text-right">{p.occupancy === null ? "–" : `${p.occupancy}%`}</td>
                    <td className="tabular px-3 py-2.5 text-right">{p.revenue === null ? "–" : inr(Number(p.revenue))}</td>
                    <td className="tabular px-3 py-2.5 text-right">{p.collected === null ? "–" : inr(Number(p.collected))}</td>
                    <td className="tabular px-3 py-2.5 text-right">{p.difference === null ? "–" : <Difference v={p.difference} />}</td>
                    <td className="px-5 py-2.5 text-right"><Button size="sm" variant="outline" onClick={() => open(p.property)}>Open</Button></td>
                  </tr>
                );
              })}
              {!rows.length && <tr><td colSpan={8} className="px-5 py-8 text-center text-mute">None.</td></tr>}
            </tbody>
          </table>
        </div>
      </Card>
      <p className="text-xs text-mute">The figures are those of the last closed day. A guest house is late when last night is still open after the morning cut-off time.</p>
    </div>
  );
}
