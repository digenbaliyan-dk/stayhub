"use client";

import { ArrowLeft, Printer } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { type CashReport, KIND_TONE } from "@/lib/billing";
import { fmtDate, toISO } from "@/lib/bookings";
import { useApi } from "@/lib/useApi";
import { cn, inr2 } from "@/lib/utils";

export default function CashReportPage() {
  return (
    <Suspense fallback={<p className="text-sm text-mute">Loading…</p>}>
      <Report />
    </Suspense>
  );
}

/** Daily cash report: money in and out of one guest house on one business day, by mode and cashier. */
function Report() {
  const params = useSearchParams();
  const [day, setDay] = useState(toISO(new Date()));
  const [prop, setProp] = useState(params.get("property") ?? "");
  const q = new URLSearchParams({ date: day });
  if (prop) q.set("property", prop);
  const r = useApi<CashReport>(`/api/cash-report/?${q}`);
  const d = r.data;

  return (
    <div>
      <Link href="/front-desk" className="mb-3 inline-flex items-center gap-1 text-sm font-semibold text-mute hover:text-ink print:hidden">
        <ArrowLeft className="h-4 w-4" /> Front desk
      </Link>
      <PageTitle title="Daily cash report" subtitle={d ? `${d.property_name} · ${fmtDate(d.date)}` : "…"}>
        <div className="flex flex-wrap gap-2 print:hidden">
          <Input type="date" className="w-44" value={day} onChange={(e) => setDay(e.target.value)} />
          {(d?.properties.length ?? 0) > 1 && (
            <Select value={prop} onChange={(e) => setProp(e.target.value)} aria-label="Guest house">
              <option value="">All guest houses in my area</option>
              {d?.properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          )}
          <Button variant="outline" onClick={() => window.print()}><Printer className="h-4 w-4" /> Print</Button>
        </div>
      </PageTitle>
      {r.error && <p className="mb-3 text-sm text-bad">{r.error}</p>}
      {d && (
        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Tile k="Cash in hand from today" v={d.cash_in_hand} strong />
            <Tile k="Received (payments + deposits)" v={Number(d.totals.received) + Number(d.totals.deposits)} />
            <Tile k="Paid out (refunds + deposits back)" v={-(Number(d.totals.refunds) + Number(d.totals.deposits_returned))} />
            <Tile k={`Invoices made (${d.invoices.count})`} v={d.invoices.total} />
          </div>

          <div className="grid gap-5 lg:grid-cols-3">
            <Card className="overflow-hidden lg:col-span-2">
              <CardHeader title="By payment mode" />
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-y border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                      <th className="px-5 py-2.5 font-semibold">Mode</th>
                      <th className="px-3 py-2.5 text-right font-semibold">Payments</th>
                      <th className="px-3 py-2.5 text-right font-semibold">Deposits</th>
                      <th className="px-3 py-2.5 text-right font-semibold">Refunds</th>
                      <th className="px-3 py-2.5 text-right font-semibold">Deposits back</th>
                      <th className="px-5 py-2.5 text-right font-semibold">Net</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.modes.filter((m) => m.count > 0).map((m) => (
                      <tr key={m.mode} className="border-b border-line">
                        <td className="px-5 py-2.5 font-medium text-ink">{m.mode} <span className="text-xs text-mute">({m.count})</span></td>
                        <td className="tabular px-3 py-2.5 text-right">{inr2(m.received)}</td>
                        <td className="tabular px-3 py-2.5 text-right">{inr2(m.deposits)}</td>
                        <td className="tabular px-3 py-2.5 text-right">{inr2(m.refunds)}</td>
                        <td className="tabular px-3 py-2.5 text-right">{inr2(m.deposits_returned)}</td>
                        <td className="tabular px-5 py-2.5 text-right font-semibold">{inr2(m.net)}</td>
                      </tr>
                    ))}
                    <tr className="bg-bg/60 font-bold">
                      <td className="px-5 py-2.5">Total</td>
                      <td className="tabular px-3 py-2.5 text-right">{inr2(d.totals.received)}</td>
                      <td className="tabular px-3 py-2.5 text-right">{inr2(d.totals.deposits)}</td>
                      <td className="tabular px-3 py-2.5 text-right">{inr2(d.totals.refunds)}</td>
                      <td className="tabular px-3 py-2.5 text-right">{inr2(d.totals.deposits_returned)}</td>
                      <td className="tabular px-5 py-2.5 text-right">{inr2(d.totals.net)}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </Card>
            <div className="space-y-5">
              <Card>
                <CardHeader title="By cashier" subtitle="Cash each person should hand over" />
                <CardBody className="space-y-1.5 text-sm">
                  {d.cashiers.map((c) => (
                    <div key={c.name} className="flex justify-between"><span className="text-ink">{c.name}</span><span className="tabular">{inr2(c.cash)} <span className="text-xs text-mute">cash · {inr2(c.other)} other</span></span></div>
                  ))}
                  {!d.cashiers.length && <p className="text-mute">No money taken.</p>}
                </CardBody>
              </Card>
              <Card>
                <CardHeader title="Invoices" />
                <CardBody className="space-y-1 text-sm">
                  <Line k="Tax invoices" v={`${d.invoices.count}`} />
                  <Line k="Taxable value" v={inr2(d.invoices.taxable)} />
                  <Line k="CGST" v={inr2(d.invoices.cgst)} />
                  <Line k="SGST" v={inr2(d.invoices.sgst)} />
                  <Line k="Total billed" v={inr2(d.invoices.total)} />
                  <Line k="Of which on department credit" v={inr2(d.invoices.billed_to_accounts)} />
                  <Line k={`Restaurant bills (${d.restaurant.count})`} v={inr2(d.restaurant.total)} />
                  {d.restaurant.credit_notes > 0 && <Line k={`Restaurant bills cancelled (${d.restaurant.credit_notes})`} v={inr2(d.restaurant.credit_notes_total)} />}
                  {d.invoices.credit_notes > 0 && <Line k={`Credit notes (${d.invoices.credit_notes})`} v={inr2(d.invoices.credit_notes_total)} />}
                </CardBody>
              </Card>
            </div>
          </div>

          <Card className="overflow-hidden">
            <CardHeader title="Every receipt and voucher" subtitle="Deposits moved onto a bill are shown but not counted: no money changed hands." />
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-y border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                    <th className="px-5 py-2.5 font-semibold">Time</th>
                    <th className="px-3 py-2.5 font-semibold">Number</th>
                    <th className="px-3 py-2.5 font-semibold">Type</th>
                    <th className="px-3 py-2.5 font-semibold">Guest</th>
                    <th className="px-3 py-2.5 font-semibold">Mode</th>
                    <th className="px-3 py-2.5 font-semibold">By</th>
                    <th className="px-5 py-2.5 text-right font-semibold">Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {d.entries.map((e) => (
                    <tr key={e.id} className={cn("border-b border-line last:border-0", e.adjustment && "text-mute")}>
                      <td className="px-5 py-2 text-mute">{e.time}</td>
                      <td className="px-3 py-2">{e.receipt_no || "–"}</td>
                      <td className="px-3 py-2"><Badge tone={KIND_TONE[e.kind]}>{e.kind_name}</Badge>{e.adjustment && <span className="ml-1 text-xs">(moved to bill)</span>}</td>
                      <td className="px-3 py-2">{e.booking ? <Link className="hover:text-acc" href={`/front-desk/${e.booking}`}>{e.guest_name}</Link> : e.guest_name}<span className="block text-xs text-mute">{e.booking_no || "Restaurant"}{!prop && ` · ${e.property_name}`}</span></td>
                      <td className="px-3 py-2">{e.mode}{e.reference && <span className="block text-xs text-mute">{e.reference}</span>}</td>
                      <td className="px-3 py-2 text-mute">{e.received_by_name}</td>
                      <td className={cn("tabular px-5 py-2 text-right", Number(e.signed_amount) < 0 && "text-bad")}>{inr2(e.signed_amount)}</td>
                    </tr>
                  ))}
                  {!d.entries.length && <tr><td colSpan={7} className="px-5 py-8 text-center text-mute">Nothing on this day.</td></tr>}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

function Tile({ k, v, strong }: { k: string; v: number | string; strong?: boolean }) {
  return (
    <Card className={cn("p-5", strong && "border-acc/40 bg-acc-soft")}>
      <p className="text-xs font-semibold uppercase tracking-wide text-mute">{k}</p>
      <p className={cn("tabular mt-1 text-2xl font-bold", strong ? "text-acc" : "text-ink")}>{inr2(v)}</p>
    </Card>
  );
}

function Line({ k, v }: { k: string; v: string }) {
  return <div className="flex justify-between"><span className="text-mute">{k}</span><span className="tabular text-ink">{v}</span></div>;
}
