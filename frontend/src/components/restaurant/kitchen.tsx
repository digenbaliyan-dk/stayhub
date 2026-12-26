"use client";

import { Printer } from "lucide-react";
import { useEffect } from "react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { openPdf } from "@/lib/api";
import { fmtTime } from "@/lib/housekeeping";
import { inUse } from "@/lib/idle";
import { type Kot, type KotStatus, type RRights, call } from "@/lib/restaurant";
import { useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

import type { Say } from "./common";

const COLUMNS: { status: KotStatus; title: string; next: KotStatus; button: string; tone: string }[] = [
  { status: "NEW", title: "New", next: "COOKING", button: "Start cooking", tone: "border-t-acc" },
  { status: "COOKING", title: "Cooking", next: "READY", button: "Ready", tone: "border-t-warn" },
  { status: "READY", title: "Ready to serve", next: "SERVED", button: "Served", tone: "border-t-ok" },
];

/** The kitchen's list, made for a tablet or phone by the stove. Refreshes by itself every 10 seconds. */
export function Kitchen({ property, say }: { property: number; say: Say }) {
  const list = useApi<{ tickets: Kot[]; now: string; rights: RRights }>(`/api/restaurant/kitchen/?property=${property}`);
  const { reload } = list;
  useEffect(() => {
    const t = setInterval(() => {
      inUse(); // the screen hangs on the wall: it must not sign out while it is open
      reload();
    }, 10000);
    return () => clearInterval(t);
  }, [reload]);
  const now = list.data ? new Date(list.data.now).getTime() : 0;
  async function move(k: Kot, status: KotStatus) {
    const [, err] = await call(`/api/restaurant/kitchen/${k.id}/status/`, "POST", { status });
    say(err, true);
    reload();
  }
  return (
    <div>
      {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
      <div className="grid gap-5 md:grid-cols-3">
        {COLUMNS.map((c) => {
          const rows = (list.data?.tickets ?? []).filter((k) => k.status === c.status);
          return (
            <section key={c.status}>
              <h2 className="mb-2.5 text-[15px] font-semibold text-ink">{c.title} <span className="tabular text-mute">{rows.length}</span></h2>
              <div className="space-y-3">
                {rows.map((k) => {
                  const mins = Math.max(0, Math.round((now - new Date(k.created_at).getTime()) / 60000));
                  return (
                    <Card key={k.id} className={cn("border-t-4 p-4", c.tone)}>
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <p className="text-lg font-bold leading-tight text-ink">{k.place}</p>
                          <p className="text-xs text-mute">KOT {k.number} · {fmtTime(k.created_at)}{k.customer_name && ` · ${k.customer_name}`}</p>
                        </div>
                        <span className={cn("tabular whitespace-nowrap text-sm font-semibold", mins >= 30 && c.status !== "READY" ? "text-bad" : "text-mute")}>{mins} min</span>
                      </div>
                      <ul className="my-3 space-y-1.5">
                        {k.items.map((i) => (
                          <li key={i.id} className={cn("flex gap-2 text-ink", i.is_void && "text-mute line-through")}>
                            <b className="tabular w-7 shrink-0">{i.quantity} ×</b>
                            <span>{i.name}{i.note && <span className="block text-sm font-semibold text-warn">{i.note}</span>}</span>
                          </li>
                        ))}
                      </ul>
                      {k.order_note && <p className="mb-3 text-sm font-semibold text-warn">{k.order_note}</p>}
                      <div className="flex gap-2">
                        {list.data?.rights.work && <Button size="lg" className="flex-1" onClick={() => move(k, c.next)}>{c.button}</Button>}
                        <Button size="lg" variant="outline" aria-label={`Print KOT ${k.number}`} onClick={async () => say(await openPdf(`/api/restaurant/kitchen/${k.id}/pdf/`), true)}><Printer className="h-4 w-4" /></Button>
                      </div>
                    </Card>
                  );
                })}
                {!rows.length && list.data && <p className="rounded-2xl border border-dashed border-line p-6 text-center text-sm text-mute">Nothing here</p>}
              </div>
            </section>
          );
        })}
      </div>
    </div>
  );
}
