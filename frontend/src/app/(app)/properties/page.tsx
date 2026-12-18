"use client";

import { Search } from "lucide-react";
import { useMemo, useState } from "react";

import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import type { Page } from "@/lib/api";
import { useApi } from "@/lib/useApi";

type Property = { id: number; name: string; short_name: string; cluster: number; phone: string; open_for_booking: boolean; is_active: boolean };
type Cluster = { id: number; label: string };
type PRC = { property: number; room_category: number; count: number };
type Cat = { id: number; code: string; short_name: string; display_order: number };

export default function PropertiesPage() {
  const props = useApi<Page<Property>>("/api/masters/org/property/?page_size=200");
  const clusters = useApi<Page<Cluster>>("/api/masters/org/cluster/");
  const prc = useApi<Page<PRC>>("/api/masters/rooms/propertyroomcategory/?page_size=500");
  const cats = useApi<Page<Cat>>("/api/masters/rooms/roomcategory/");
  const [q, setQ] = useState("");
  const [cl, setCl] = useState("");

  const clusterName = useMemo(() => Object.fromEntries((clusters.data?.results ?? []).map((c) => [c.id, c.label])), [clusters.data]);
  const counts = useMemo(() => {
    const m: Record<number, Record<number, number>> = {};
    for (const r of prc.data?.results ?? []) (m[r.property] ??= {})[r.room_category] = r.count;
    return m;
  }, [prc.data]);
  const catList = cats.data?.results ?? [];
  const rows = (props.data?.results ?? []).filter(
    (p) => (!q || p.name.toLowerCase().includes(q.toLowerCase())) && (!cl || String(p.cluster) === cl),
  );

  return (
    <div>
      <PageTitle title="Properties" subtitle={`${props.data?.count ?? "…"} guest houses in your scope`}>
        <div className="flex flex-wrap gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
            <Input className="w-60 pl-9" placeholder="Search guest house" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          {(clusters.data?.count ?? 0) > 1 && (
            <Select value={cl} onChange={(e) => setCl(e.target.value)} aria-label="Cluster">
              <option value="">All clusters</option>
              {clusters.data?.results.map((c) => (
                <option key={c.id} value={c.id}>{c.label}</option>
              ))}
            </Select>
          )}
        </div>
      </PageTitle>
      {props.error && <p className="text-sm text-bad">{props.error}</p>}
      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-3 font-semibold">Guest house</th>
                <th className="px-5 py-3 font-semibold">Cluster</th>
                {catList.map((c) => (
                  <th key={c.id} className="px-3 py-3 text-right font-semibold">{c.short_name}</th>
                ))}
                <th className="px-5 py-3 text-right font-semibold">Total</th>
                <th className="px-5 py-3 font-semibold">Booking</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => {
                const c = counts[p.id] ?? {};
                const total = Object.values(c).reduce((a, b) => a + b, 0);
                return (
                  <tr key={p.id} className="border-b border-line last:border-0 hover:bg-bg/50">
                    <td className="px-5 py-3 font-semibold text-ink">{p.name}</td>
                    <td className="px-5 py-3 text-mute">{clusterName[p.cluster]?.replace(" cluster", "")}</td>
                    {catList.map((k) => (
                      <td key={k.id} className="tabular px-3 py-3 text-right text-ink">{c[k.id] ?? <span className="text-line">–</span>}</td>
                    ))}
                    <td className="tabular px-5 py-3 text-right font-semibold text-ink">{total}</td>
                    <td className="px-5 py-3">
                      {p.open_for_booking ? <Badge tone="green">Open</Badge> : <Badge>Closed</Badge>}
                    </td>
                  </tr>
                );
              })}
              {!rows.length && !props.loading && (
                <tr><td colSpan={10} className="px-5 py-8 text-center text-mute">No guest houses match.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
