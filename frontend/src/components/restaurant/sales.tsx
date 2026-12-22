"use client";

import { ChevronRight } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { type Page, openPdf } from "@/lib/api";
import { addDays, fmtDate } from "@/lib/bookings";
import { fmtTime } from "@/lib/housekeeping";
import type { OrderRow, RBill, ROptions, Summary } from "@/lib/restaurant";
import { useApi } from "@/lib/useApi";
import { cn, inr2 } from "@/lib/utils";

import type { Target } from "./floor";

/** One day's sales: totals, what sold, and every order that day. */
export function Sales({ o, property, open }: { o: ROptions; property: number; open: (t: Target) => void }) {
  const [day, setDay] = useState(o.today);
  const sum = useApi<Summary>(`/api/restaurant/orders/summary/?property=${property}&date=${day}`);
  const list = useApi<Page<OrderRow>>(`/api/restaurant/orders/?property=${property}&date=${day}&page_size=200`);
  const s = sum.data;
  const rows = list.data?.results ?? [];
  return (
    <div className="space-y-5">
      <Input type="date" aria-label="Day" className="w-44" max={o.today} value={day} onChange={(e) => setDay(e.target.value || o.today)} />
      <ErrorNote error={sum.error ?? list.error} />
      {s && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Tile k="Sales with GST" v={inr2(s.sales)} note={`of which GST ${inr2(s.gst)}`} strong />
            <Tile k="Paid bills" v={inr2(s.paid.total)} note={`${s.paid.count} bills`} />
            <Tile k="On room bills" v={inr2(s.room.total)} note={`${s.room.count} orders`} />
            <Tile k="On meal plans" v={`${s.plan.count}`} note={`menu value ${inr2(s.plan.value)}, not in sales`} />
          </div>
          {(s.modes.length > 0 || s.top_items.length > 0) && (
            <div className="grid gap-5 lg:grid-cols-2">
              <Card>
                <CardHeader title="Paid by" />
                <CardBody className="space-y-1.5 text-sm">
                  {s.modes.map((m) => <p key={m.mode} className="flex justify-between"><span className="text-ink">{m.mode}</span><span className="tabular">{inr2(m.amount)}</span></p>)}
                  {!s.modes.length && <p className="text-mute">No bills paid.</p>}
                </CardBody>
              </Card>
              <Card>
                <CardHeader title="Sold most" />
                <CardBody className="space-y-1.5 text-sm">
                  {s.top_items.map((m) => <p key={m.name} className="flex justify-between gap-3"><span className="text-ink">{m.name}</span><span className="tabular text-mute">{m.quantity} · {inr2(m.amount)}</span></p>)}
                </CardBody>
              </Card>
            </div>
          )}
        </>
      )}
      <Card className="overflow-hidden">
        <CardHeader title={`Orders on ${fmtDate(day)}`} subtitle="Open an order to print its bill or cancel it." />
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-y border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-2.5 font-semibold">Order</th>
                <th className="px-3 py-2.5 font-semibold">For</th>
                <th className="px-3 py-2.5 font-semibold">Items</th>
                <th className="px-3 py-2.5 font-semibold">Closed as</th>
                <th className="px-3 py-2.5 text-right font-semibold">Total</th>
                <th className="w-8" />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className={cn("cursor-pointer border-b border-line last:border-0 hover:bg-bg/50", r.status === "CANCELLED" && "text-mute")} onClick={() => open({ order: r.id })}>
                  <td className="whitespace-nowrap px-5 py-2.5"><button className="font-semibold text-ink">{r.bill_no || r.order_no}</button><span className="block text-xs text-mute">{fmtTime(r.created_at)}{r.bill_no && ` · ${r.order_no}`}</span></td>
                  <td className="whitespace-nowrap px-3 py-2.5">{r.place}{(r.guest_name || r.customer_name) && <span className="block text-xs text-mute">{r.guest_name || r.customer_name}</span>}</td>
                  <td className="min-w-52 px-3 py-2.5">{r.summary || "–"}</td>
                  <td className="whitespace-nowrap px-3 py-2.5"><Badge tone={r.status === "OPEN" ? "blue" : r.status === "CANCELLED" ? "red" : "green"}>{r.status === "CLOSED" ? r.settled_name : r.status_name}</Badge>{r.credit_note_no && <span className="block pt-1 text-xs text-mute">{r.credit_note_no}</span>}</td>
                  <td className={cn("tabular px-3 py-2.5 text-right font-semibold", r.status === "CANCELLED" && "line-through")}>{r.settled_as === "PLAN" ? "–" : inr2(r.total)}</td>
                  <td className="pr-3 text-mute"><ChevronRight className="h-4 w-4" /></td>
                </tr>
              ))}
              {!rows.length && !list.loading && <tr><td colSpan={6} className="px-5 py-10 text-center text-mute">No orders on this day.</td></tr>}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

function Tile({ k, v, note, strong }: { k: string; v: string; note: string; strong?: boolean }) {
  return (
    <Card className={cn("p-5", strong && "border-acc/40 bg-acc-soft")}>
      <p className="text-xs font-semibold uppercase tracking-wide text-mute">{k}</p>
      <p className={cn("tabular mt-1 text-2xl font-bold", strong ? "text-acc" : "text-ink")}>{v}</p>
      <p className="mt-0.5 text-xs text-mute">{note}</p>
    </Card>
  );
}

/** Register of restaurant GST bills and their credit notes (on Accounts & tax). */
export function RestaurantBills({ properties, today }: { properties: { id: number; name: string }[]; today: string }) {
  const [prop, setProp] = useState("");
  const [from, setFrom] = useState(addDays(today, -30));
  const [to, setTo] = useState(today);
  const [page, setPage] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const p = new URLSearchParams({ page: String(page), page_size: "50", date_from: from, date_to: to });
  if (prop) p.set("property", prop);
  const list = useApi<Page<RBill>>(`/api/restaurant/bills/?${p}`);
  const rows = list.data?.results ?? [];
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / 50));
  const pdf = async (path: string) => setError(await openPdf(path));
  return (
    <>
      <div className="mb-4 flex flex-wrap gap-2">
        {properties.length > 1 && (
          <select value={prop} onChange={(e) => { setProp(e.target.value); setPage(1); }} aria-label="Guest house" className="h-10 rounded-xl border border-line bg-card px-3 text-sm text-ink">
            <option value="">All guest houses</option>
            {properties.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        )}
        <Input type="date" className="w-40" aria-label="From" value={from} onChange={(e) => { setFrom(e.target.value); setPage(1); }} />
        <Input type="date" className="w-40" aria-label="To" value={to} onChange={(e) => { setTo(e.target.value); setPage(1); }} />
      </div>
      <ErrorNote error={error ?? list.error} />
      <Card className="mt-2 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-3 font-semibold">Number</th>
                <th className="px-3 py-3 font-semibold">Date</th>
                <th className="px-3 py-3 font-semibold">Guest house</th>
                <th className="px-3 py-3 font-semibold">Billed to</th>
                <th className="px-3 py-3 font-semibold">Paid by</th>
                <th className="px-3 py-3 text-right font-semibold">Taxable</th>
                <th className="px-3 py-3 text-right font-semibold">GST</th>
                <th className="px-5 py-3 text-right font-semibold">Total</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((b) => (
                <tr key={b.id} className={cn("border-b border-line last:border-0", b.status === "CANCELLED" && "text-mute")}>
                  <td className="whitespace-nowrap px-5 py-2.5">
                    <button className="font-semibold text-acc hover:underline" onClick={() => pdf(`/api/restaurant/bills/${b.id}/pdf/`)}>{b.number}</button>
                    {b.credit_note_no && <span className="block text-xs">cancelled · <button className="text-acc hover:underline" onClick={() => pdf(`/api/restaurant/bills/${b.id}/pdf/?doc=credit_note`)}>{b.credit_note_no}</button></span>}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5">{fmtDate(b.date)}</td>
                  <td className="px-3 py-2.5">{b.property_name}</td>
                  <td className="px-3 py-2.5">{b.buyer_name || b.place}{b.buyer_gstin && <span className="block text-xs text-mute">{b.buyer_gstin}</span>}</td>
                  <td className="px-3 py-2.5">{b.modes}</td>
                  <td className="tabular px-3 py-2.5 text-right">{inr2(b.taxable_amount)}</td>
                  <td className="tabular px-3 py-2.5 text-right">{inr2(Number(b.cgst_amount) + Number(b.sgst_amount))}</td>
                  <td className={cn("tabular px-5 py-2.5 text-right font-semibold", b.status === "CANCELLED" && "line-through")}>{inr2(b.total_amount)}</td>
                </tr>
              ))}
              {!rows.length && !list.loading && <tr><td colSpan={8} className="px-5 py-10 text-center text-mute">No restaurant bills in these dates.</td></tr>}
            </tbody>
          </table>
        </div>
        {pages > 1 && (
          <div className="flex items-center justify-between border-t border-line px-5 py-3 text-sm text-mute">
            <span>Page {page} of {pages} · {list.data?.count.toLocaleString("en-IN")} bills</span>
            <span className="flex gap-4">
              <button className="font-semibold text-acc disabled:text-mute" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
              <button className="font-semibold text-acc disabled:text-mute" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
            </span>
          </div>
        )}
      </Card>
    </>
  );
}
