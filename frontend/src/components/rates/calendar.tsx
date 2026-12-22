"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";

import { ChangeRow } from "@/components/rates/change-row";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { addDays, fmtDate, toISO } from "@/lib/bookings";
import type { NightCell, RateCalendar, RateOptions, Say } from "@/lib/rates";
import { useApi } from "@/lib/useApi";
import { cn, inr } from "@/lib/utils";

const DAYS = 14;
const day = (iso: string) => new Date(iso + "T00:00:00");

/** One guest house, night by night: what a guest pays and how many rooms are left. */
export function PriceCalendar({ o, property, setProperty, say }: { o: RateOptions; property: number; setProperty: (id: number) => void; say: Say }) {
  const today = toISO(new Date());
  const [start, setStart] = useState(today);
  const [govt, setGovt] = useState(false);
  const cal = useApi<RateCalendar>(`/api/rates/calendar/?property=${property}&start=${start}&days=${DAYS}`);
  const c = cal.data;

  return (
    <div className="space-y-5">
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-2 p-4">
          {o.properties.length > 1 && (
            <Select aria-label="Guest house" value={property} onChange={(e) => setProperty(Number(e.target.value))}>
              {o.properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          )}
          <Select aria-label="Price for" value={govt ? "govt" : "public"} onChange={(e) => setGovt(e.target.value === "govt")}>
            <option value="public">Public price</option>
            <option value="govt">Govt price</option>
          </Select>
          <div className="ml-auto flex items-center gap-1.5">
            <Button variant="outline" size="icon" aria-label="Earlier" disabled={start <= today} onClick={() => setStart(addDays(start, -DAYS) < today ? today : addDays(start, -DAYS))}><ChevronLeft className="h-4 w-4" /></Button>
            <Input aria-label="First night" type="date" className="w-40" value={start} onChange={(e) => e.target.value && setStart(e.target.value)} />
            <Button variant="outline" size="icon" aria-label="Later" onClick={() => setStart(addDays(start, DAYS))}><ChevronRight className="h-4 w-4" /></Button>
          </div>
        </div>
        {cal.error && <p className="px-5 pb-4 text-sm text-bad">{cal.error}</p>}
        {!c && !cal.error && <p className="px-5 pb-5 text-sm text-mute">Loading…</p>}
        {c && (
          <div className={cn("overflow-x-auto border-t border-line", cal.loading && "opacity-60")}>
            <table className="w-full border-collapse text-sm">
              <thead>
                <tr>
                  <th className="sticky left-0 z-10 min-w-32 border-b border-line bg-card px-4 py-2 text-left font-semibold text-mute">Room type</th>
                  {c.rows[0]?.nights.map((n) => {
                    const d = day(n.date), s = c.seasons.find((x) => x.start_date <= n.date && n.date <= x.end_date);
                    return (
                      <th key={n.date} title={s?.name} className={cn("min-w-[4.6rem] border-b border-l border-line px-2 py-2 text-center text-xs font-medium text-mute", [0, 6].includes(d.getDay()) && "bg-bg", s?.kind === "peak" && "shadow-[inset_0_3px_0_#d9822b]", s?.kind === "off" && "shadow-[inset_0_3px_0_#8fb3f7]")}>
                        {d.toLocaleDateString("en-IN", { weekday: "short" })}
                        <span className="block text-sm font-bold text-ink">{d.toLocaleDateString("en-IN", { day: "numeric", month: "short" })}</span>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {c.rows.map((r) => (
                  <tr key={r.room_category}>
                    <th className="sticky left-0 z-10 border-b border-line bg-card px-4 py-2 text-left font-semibold text-ink">{r.name}<span className="block text-xs font-normal text-mute">{r.total} {r.sold_per_bed ? "beds" : "rooms"}</span></th>
                    {r.nights.map((n) => <Cell key={n.date} n={n} govt={govt} total={r.total} />)}
                  </tr>
                ))}
                {!c.rows.length && <tr><td className="px-4 py-8 text-center text-mute">This guest house has no rooms yet.</td></tr>}
              </tbody>
            </table>
          </div>
        )}
        <p className="px-4 py-3 text-xs text-mute">
          Price per night before GST, and rooms a public guest can still book. <span className="font-semibold text-[#b45309]">▲</span> above and <span className="font-semibold text-acc">▼</span> below the rate card. An orange line over a date marks a peak season. Guests who have already booked keep their price.
        </p>
      </Card>
      {c && c.changes.length > 0 && (
        <Card>
          <CardHeader title="Rate changes on these nights" subtitle="The latest change wins. A guest house or cluster percent is added on top of the head office price." />
          <CardBody className="divide-y divide-line py-2">
            {c.changes.map((x) => <ChangeRow key={x.id} c={x} say={say} onDone={cal.reload} />)}
          </CardBody>
        </Card>
      )}
      {c && <p className="text-xs text-mute">{c.property_name}, {fmtDate(start)} to {fmtDate(addDays(start, DAYS - 1))}</p>}
    </div>
  );
}

function Cell({ n, govt, total }: { n: NightCell; govt: boolean; total: number }) {
  const rate = govt ? n.govt : n.rate;
  const up = !govt && n.rate !== null && Number(n.rate) > Number(n.card), down = !govt && n.rate !== null && Number(n.rate) < Number(n.card);
  const tip = govt || n.rate === null ? undefined : `Rate card ${inr(Number(n.card))}, head office price ${inr(Number(n.head_office))}`;
  return (
    <td title={tip} className={cn("border-b border-l border-line px-2 py-2 text-center", up && "bg-amber-50", down && "bg-acc-soft")}>
      <span className="tabular font-semibold text-ink">{rate === null ? "–" : inr(Number(rate))}</span>
      {up && <span className="ml-0.5 text-[10px] text-[#b45309]">▲</span>}
      {down && <span className="ml-0.5 text-[10px] text-acc">▼</span>}
      <span className={cn("block text-xs", n.free === 0 ? "font-semibold text-bad" : n.free <= total * 0.2 ? "text-[#b45309]" : "text-mute")}>{n.free === 0 ? "full" : `${n.free} left`}</span>
    </td>
  );
}
