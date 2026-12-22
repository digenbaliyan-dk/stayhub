"use client";

import { useState } from "react";

import { PlaceField, RoomField } from "@/components/rates/place";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { type Meals, pushToSites, type RateOptions, type Say } from "@/lib/rates";
import { send, useApi } from "@/lib/useApi";
import { inr } from "@/lib/utils";

/** Meal plan prices per person: the standard, and guest houses with their own. */
export function MealPrices({ o, say }: { o: RateOptions; say: Say }) {
  const meals = useApi<Meals>("/api/rates/meals/");
  const [unit, setUnit] = useState(String(o.units[0]?.id ?? ""));
  const [room, setRoom] = useState("");
  const [draft, setDraft] = useState<Record<number, { price: string; offered: boolean }>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const m = meals.data;
  if (!m) return <p className="text-sm text-mute">{meals.error ?? "Loading…"}</p>;

  const all = (o.units.find((u) => String(u.id) === unit)?.level ?? 9) <= 2 && !room;
  const plans = m.plans.filter((p) => p.code !== "EP");
  // For one guest house, start from its own price when it has one.
  const prop = o.properties.find((p) => String(p.unit) === unit);
  const own = prop && m.own.find((x) => x.property === prop.id && (!room || String(x.room_category) === room));
  const value = (p: Meals["plans"][number]) => draft[p.id] ?? { price: String(Number(own?.prices[p.id]?.price ?? p.price)), offered: own?.prices[p.id]?.offered ?? p.offered };

  async function save() {
    setBusy(true);
    const err = await send("/api/rates/meals/", "POST", { unit: Number(unit), room_category: room ? Number(room) : null, prices: plans.map((p) => ({ plan: p.id, price: value(p).price || "0", offered: value(p).offered })) });
    if (!err) await pushToSites();
    setBusy(false);
    setError(err);
    if (!err) { say(all ? "Standard meal prices saved." : "Meal prices saved for this selection."); setDraft({}); meals.reload(); }
  }
  async function reset(property: number, room_category: number) {
    const err = await send("/api/rates/meals/reset/", "POST", { property, room_category });
    if (err) return say(err, true);
    say("Back to the standard meal prices.");
    meals.reload();
    void pushToSites();
  }

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader title="Meal prices" subtitle="Per person per night, added to the room price, before GST" />
        <CardBody>
          {m.may_edit && (
            <div className="mb-4 grid gap-4 sm:grid-cols-2 lg:max-w-2xl">
              <PlaceField o={o} value={unit} onChange={(v) => { setUnit(v); setDraft({}); }} />
              <RoomField o={o} value={room} onChange={(v) => { setRoom(v); setDraft({}); }} />
            </div>
          )}
          <p className="mb-3 text-sm text-mute">{all || !m.may_edit ? "Standard prices for every guest house. One with its own price (listed below) keeps it." : "Own prices for this selection. They replace the standard ones there."}</p>
          <div className="overflow-x-auto">
            <table className="w-full text-sm lg:max-w-3xl">
              <thead><tr className="border-b border-line text-left text-xs uppercase tracking-wide text-mute"><th className="py-2 font-semibold">Plan</th><th className="px-3 py-2 font-semibold">Includes</th><th className="px-3 py-2 font-semibold">Price (₹)</th><th className="px-3 py-2 font-semibold">Offered</th></tr></thead>
              <tbody>
                {plans.map((p) => {
                  const v = m.may_edit ? value(p) : { price: String(Number(p.price)), offered: p.offered };
                  return (
                    <tr key={p.id} className="border-b border-line last:border-0">
                      <td className="py-2 font-medium text-ink">{p.name}</td>
                      <td className="px-3 py-2 text-mute">{p.inclusions}</td>
                      <td className="px-3 py-2"><Input type="number" min={0} className="w-28" aria-label={`${p.name} price`} disabled={!m.may_edit} value={v.price} onChange={(e) => setDraft({ ...draft, [p.id]: { ...v, price: e.target.value } })} /></td>
                      <td className="px-3 py-2"><input type="checkbox" className="h-4 w-4 accent-[var(--acc)]" aria-label={`${p.name} offered`} disabled={!m.may_edit} checked={v.offered} onChange={(e) => setDraft({ ...draft, [p.id]: { ...v, offered: e.target.checked } })} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {m.may_edit ? <Button className="mt-4" disabled={busy} onClick={save}>{busy ? "Saving…" : all ? "Save standard prices" : "Save for this selection"}</Button> : <p className="mt-3 text-xs text-mute">Only head office changes meal prices.</p>}
          <div className="mt-3"><ErrorNote error={error} /></div>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Guest houses with their own meal prices" />
        <CardBody className="overflow-x-auto pt-2">
          {!m.own.length ? <p className="text-sm text-mute">None: all use the standard prices.</p> : (
            <table className="w-full text-sm">
              <thead><tr className="border-b border-line text-left text-xs uppercase tracking-wide text-mute"><th className="py-2 font-semibold">Guest house</th><th className="px-3 py-2 font-semibold">Room type</th>{plans.map((p) => <th key={p.id} className="px-3 py-2 text-right font-semibold">{p.name}</th>)}<th /></tr></thead>
              <tbody>
                {m.own.map((r) => (
                  <tr key={`${r.property}-${r.room_category}`} className="border-b border-line last:border-0">
                    <td className="py-2 font-medium text-ink">{r.property_name}</td><td className="px-3 py-2">{r.room_name}</td>
                    {plans.map((p) => {
                      const x = r.prices[p.id];
                      return <td key={p.id} className="tabular px-3 py-2 text-right">{(x ?? p).offered ? inr(Number((x ?? p).price)) : "Off"}{x && <Badge tone="blue" className="ml-1.5">own</Badge>}</td>;
                    })}
                    <td className="py-2 text-right">{m.may_edit && <Button size="sm" variant="outline" onClick={() => reset(r.property, r.room_category)}>Use standard</Button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
