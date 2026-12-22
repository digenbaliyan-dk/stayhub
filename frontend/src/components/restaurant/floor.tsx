"use client";

import { BedDouble, ShoppingBag } from "lucide-react";
import { useEffect } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import type { Page } from "@/lib/api";
import { fmtTime } from "@/lib/housekeeping";
import { KITCHEN_LABEL, KOT_TONE, type OrderRow, type ROptions } from "@/lib/restaurant";
import { useApi } from "@/lib/useApi";
import { cn, inr2 } from "@/lib/utils";

export type Target = { order: number } | { kind: "TABLE"; table: number } | { kind: "ROOM" } | { kind: "TAKEAWAY" };

/** The dining room: every table with its open order, then room service and takeaway orders. */
export function Floor({ o, property, open }: { o: ROptions; property: number; open: (t: Target) => void }) {
  const list = useApi<Page<OrderRow>>(`/api/restaurant/orders/?property=${property}&status=OPEN&page_size=200`);
  const { reload } = list;
  useEffect(() => {
    const t = setInterval(reload, 20000);
    return () => clearInterval(t);
  }, [reload]);
  const rows = list.data?.results ?? [];
  const at = new Map(rows.filter((r) => r.table).map((r) => [r.table, r]));
  const others = rows.filter((r) => r.kind !== "TABLE");
  return (
    <div className="space-y-6">
      {o.rights.work && (
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => open({ kind: "ROOM" })}><BedDouble className="h-4 w-4" /> Room service order</Button>
          <Button variant="outline" onClick={() => open({ kind: "TAKEAWAY" })}><ShoppingBag className="h-4 w-4" /> Takeaway order</Button>
        </div>
      )}
      {list.error && <p className="text-sm text-bad">{list.error}</p>}
      <section>
        <h2 className="mb-2.5 text-[15px] font-semibold text-ink">Tables <span className="font-normal text-mute">{o.rights.work ? "· tap a free table to start an order" : ""}</span></h2>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
          {o.tables.map((t) => {
            const r = at.get(t.id);
            return (
              <button key={t.id} disabled={!list.data || (!r && !o.rights.work)} onClick={() => open(r ? { order: r.id } : { kind: "TABLE", table: t.id })}
                className={cn("flex min-h-28 flex-col items-start rounded-2xl border p-3.5 text-left transition",
                  r ? "border-acc/50 bg-acc-soft hover:border-acc" : "border-line bg-card enabled:hover:border-acc")}>
                <span className="text-lg font-bold text-ink">{t.name}</span>
                {r ? (
                  <>
                    <span className="tabular text-sm font-semibold text-ink">{inr2(r.total)}</span>
                    <span className="text-xs text-mute">since {fmtTime(r.created_at)}</span>
                    <Badge className="mt-auto" tone={r.kitchen ? KOT_TONE[r.kitchen] : "neutral"}>{KITCHEN_LABEL[r.kitchen]}</Badge>
                  </>
                ) : <span className="text-sm text-mute">{list.data ? `Free · ${t.seats} seats` : "…"}</span>}
              </button>
            );
          })}
          {!o.tables.length && <p className="col-span-full text-sm text-mute">No tables yet. The property manager adds them under Menu & tables.</p>}
        </div>
      </section>
      <section>
        <h2 className="mb-2.5 text-[15px] font-semibold text-ink">Room service and takeaway</h2>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {others.map((r) => (
            <button key={r.id} onClick={() => open({ order: r.id })} className="rounded-2xl border border-line bg-card p-4 text-left transition hover:border-acc">
              <span className="flex items-center justify-between gap-2">
                <b className="text-ink">{r.place}</b><b className="tabular text-ink">{inr2(r.total)}</b>
              </span>
              <span className="block text-sm text-mute">{r.customer_name || r.order_no} · since {fmtTime(r.created_at)}</span>
              <span className="mt-1 line-clamp-2 block text-sm text-ink">{r.summary}</span>
              <Badge className="mt-2" tone={r.kitchen ? KOT_TONE[r.kitchen] : "neutral"}>{KITCHEN_LABEL[r.kitchen]}</Badge>
            </button>
          ))}
        </div>
        {!others.length && !list.loading && <Card className="p-6 text-center text-sm text-mute">No open room service or takeaway orders.</Card>}
      </section>
    </div>
  );
}
