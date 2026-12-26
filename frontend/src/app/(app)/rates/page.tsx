"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useState } from "react";

import { PriceCalendar } from "@/components/rates/calendar";
import { RateCardTab } from "@/components/rates/card";
import { ChangeRates } from "@/components/rates/change";
import { MealPrices } from "@/components/rates/meals";
import { SitePrices } from "@/components/rates/sites";
import { PageTitle } from "@/components/shell";
import { type Note, Notice, Tabs } from "@/components/tabs";
import { Card } from "@/components/ui/card";
import { fmtDateTime } from "@/lib/bookings";
import type { RateOptions, Say } from "@/lib/rates";
import { useApi } from "@/lib/useApi";

const TABS = [
  { key: "calendar", label: "Price calendar" }, { key: "change", label: "Change prices" }, { key: "card", label: "Rate card" },
  { key: "meals", label: "Meal prices" }, { key: "sites", label: "Booking sites" }, { key: "history", label: "History" },
];

export default function RatesPage() {
  return (
    <Suspense fallback={<p className="text-sm text-mute">Loading…</p>}>
      <Rates />
    </Suspense>
  );
}

function Rates() {
  const router = useRouter();
  const params = useSearchParams();
  const opts = useApi<RateOptions>("/api/rates/options/");
  const [note, setNote] = useState<Note>(null);
  const say: Say = useCallback((text, bad = false) => setNote(text ? { text, bad } : null), []);
  const o = opts.data;
  const tab = TABS.find((t) => t.key === params.get("tab"))?.key ?? "calendar";
  const property = o?.properties.find((p) => String(p.id) === params.get("property"))?.id ?? o?.properties[0]?.id;
  const go = (to: string, p = property) => router.push(`/rates?${new URLSearchParams({ tab: to, ...(p ? { property: String(p) } : {}) })}`);

  return (
    <div>
      <PageTitle title="Rates & inventory" subtitle="Room and meal prices for every night, and what the booking sites may sell." />
      <Tabs tabs={TABS} value={tab} onChange={(k) => { setNote(null); go(k); }} />
      <Notice note={note} onClose={() => setNote(null)} />
      {opts.error && <p className="text-sm text-bad">{opts.error}</p>}
      {!o && !opts.error && <p className="text-sm text-mute">Loading…</p>}
      {o && !property && <p className="text-sm text-mute">No guest house in your part of the organisation.</p>}
      {o && property && (
        <>
          {tab === "calendar" && <PriceCalendar o={o} property={property} setProperty={(p) => go("calendar", p)} say={say} />}
          {tab === "change" && <ChangeRates o={o} property={property} say={say} />}
          {tab === "card" && <RateCardTab o={o} say={say} reloadOptions={opts.reload} />}
          {tab === "meals" && <MealPrices o={o} say={say} />}
          {tab === "sites" && <SitePrices o={o} say={say} />}
          {tab === "history" && <History />}
        </>
      )}
    </div>
  );
}

function History() {
  const h = useApi<{ results: { id: number; at: string; who: string; text: string }[] }>("/api/rates/history/");
  return (
    <Card className="divide-y divide-line px-5 py-2">
      {h.error && <p className="py-3 text-sm text-bad">{h.error}</p>}
      {h.data?.results.map((x) => (
        <div key={x.id} className="py-2.5 text-sm"><p className="text-ink">{x.text}</p><p className="text-xs text-mute">{x.who || "–"} · {fmtDateTime(x.at)}</p></div>
      ))}
      {h.data && !h.data.results.length && <p className="py-6 text-center text-sm text-mute">No changes yet.</p>}
    </Card>
  );
}
