"use client";

import { X } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useState } from "react";

import type { Target } from "@/components/restaurant/floor";
import { Floor } from "@/components/restaurant/floor";
import { Kitchen } from "@/components/restaurant/kitchen";
import { MenuAdmin } from "@/components/restaurant/menu";
import { OrderScreen } from "@/components/restaurant/order";
import { Sales } from "@/components/restaurant/sales";
import { PageTitle } from "@/components/shell";
import { Select } from "@/components/ui/input";
import type { ROptions } from "@/lib/restaurant";
import { useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

const TABS = [
  { key: "orders", label: "Tables & orders" },
  { key: "kitchen", label: "Kitchen" },
  { key: "sales", label: "Sales & bills" },
  { key: "menu", label: "Menu & tables" },
];

export default function RestaurantPage() {
  return (
    <Suspense fallback={<p className="text-sm text-mute">Loading…</p>}>
      <Restaurant />
    </Suspense>
  );
}

/** Restaurant: take orders, the kitchen's list, bills and room posting, the day's sales, and the menu. */
function Restaurant() {
  const router = useRouter();
  const params = useSearchParams();
  const [prop, setProp] = useState(params.get("property") ?? "");
  const opts = useApi<ROptions>(`/api/restaurant/orders/options/${prop ? `?property=${prop}` : ""}`);
  const [msg, setMsg] = useState<{ text: string; bad: boolean } | null>(null);
  const [target, setTarget] = useState<Target | null>(null);
  const say = useCallback((text: string | null, bad = false) => setMsg(text ? { text, bad } : null), []);
  const o = opts.data;
  const property = o?.property ?? null;
  const wanted = params.get("tab");
  const tab = TABS.some((t) => t.key === wanted) ? wanted! : "orders";
  const go = (key: string) => {
    const q = new URLSearchParams(params.toString());
    q.set("tab", key);
    setMsg(null);
    setTarget(null);
    router.replace(`/restaurant?${q}`);
  };
  const open = (t: Target) => {
    if (!("order" in t)) opts.reload(); // guests may have checked in or out since the page opened
    setTarget(t);
  };

  return (
    <div>
      <PageTitle title="Restaurant" subtitle="Food orders for tables, rooms and takeaway, the kitchen list, bills and the menu.">
        {(o?.properties.length ?? 0) > 1 && (
          <Select value={property ?? ""} onChange={(e) => { setProp(e.target.value); setTarget(null); setMsg(null); }} aria-label="Guest house">
            {o?.properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        )}
      </PageTitle>

      <div className="-mx-4 mb-4 overflow-x-auto px-4 md:mx-0 md:px-0">
        <div className="flex w-max gap-1.5">
          {TABS.map((t) => (
            <button key={t.key} onClick={() => go(t.key)}
              className={cn("whitespace-nowrap rounded-full border px-3.5 py-1.5 text-sm font-medium transition",
                tab === t.key ? "border-acc bg-acc text-white" : "border-line bg-card text-mute hover:text-ink")}>
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {msg && (
        <div role="status" className={cn("mb-4 flex items-start justify-between gap-3 rounded-xl px-4 py-2.5 text-sm", msg.bad ? "bg-red-50 text-red-700" : "bg-ok-soft text-ok")}>
          <span>{msg.text}</span>
          <button onClick={() => setMsg(null)} aria-label="Close message"><X className="h-4 w-4" /></button>
        </div>
      )}
      {opts.error && <p className="text-sm text-bad">{opts.error}</p>}
      {o && !property && <p className="text-sm text-mute">No guest house in your part of the organisation.</p>}
      {o && property && (
        <div key={property}>
          {target && (tab === "orders" || tab === "sales") ? (
            <OrderScreen key={JSON.stringify(target)} o={o} property={property} target={target} open={open} back={() => { setTarget(null); setMsg(null); }} say={say} />
          ) : (
            <>
              {tab === "orders" && <Floor o={o} property={property} open={open} />}
              {tab === "kitchen" && <Kitchen property={property} say={say} />}
              {tab === "sales" && <Sales o={o} property={property} open={open} />}
              {tab === "menu" && <MenuAdmin o={o} property={property} say={say} onTables={opts.reload} />}
            </>
          )}
        </div>
      )}
    </div>
  );
}
