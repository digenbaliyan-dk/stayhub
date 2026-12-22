import Link from "next/link";

import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { fmtDate } from "@/lib/bookings";
import type { Figures } from "@/lib/night-audit";
import { cn, inr, inr2 } from "@/lib/utils";

const TH = "px-3 py-2.5 font-semibold first:pl-5 last:pr-5";
const TD = "px-3 py-2.5 first:pl-5 last:pr-5";

export function Tile({ k, v, hint }: { k: string; v: string; hint?: string }) {
  return (
    <Card className="p-5">
      <p className="text-xs font-semibold uppercase tracking-wide text-mute">{k}</p>
      <p className="tabular mt-1 text-2xl font-bold text-ink">{v}</p>
      {hint && <p className="mt-0.5 text-xs text-mute">{hint}</p>}
    </Card>
  );
}

export function Line({ k, v, strong }: { k: string; v: string | number; strong?: boolean }) {
  return (
    <div className={cn("flex justify-between gap-3", strong && "font-semibold")}>
      <span className={strong ? "text-ink" : "text-mute"}>{k}</span>
      <span className="tabular text-right text-ink">{v}</span>
    </div>
  );
}

export function Tiles({ f }: { f: Figures }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <Tile k="Rooms sold" v={`${f.rooms.sold} of ${f.rooms.total}`} hint={`${f.rooms.occupancy}% occupied, ${f.rooms.guests} guests`} />
      <Tile k="Revenue before GST" v={inr(Number(f.revenue_total.taxable))} hint={`${inr(Number(f.revenue_total.total))} with GST`} />
      <Tile k="Average room rate" v={inr(Number(f.adr))} hint={`${inr(Number(f.revpar))} per available room`} />
      <Tile k="Collected" v={inr(Number(f.money.totals.net))} hint={`${inr(Number(f.cash_net))} of it in cash`} />
    </div>
  );
}

/** The day's figures below the tiles: revenue, money by mode, rooms, guests, removed charges. */
export function FigureCards({ f }: { f: Figures }) {
  const modes = f.money.modes.filter((m) => m.count > 0);
  return (
    <div className="space-y-5">
      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="overflow-hidden">
          <CardHeader title="Revenue of the day" subtitle="Room nights, folio charges and restaurant bills" />
          <Table head={["Charge", "Before GST", "GST", "Total"]} empty="No revenue on this day."
            rows={f.revenue.map((h) => [h.name, inr2(h.taxable), inr2(h.gst), inr2(h.total)])}
            total={["Total", inr2(f.revenue_total.taxable), inr2(f.revenue_total.gst), inr2(f.revenue_total.total)]} />
        </Card>
        <Card className="overflow-hidden">
          <CardHeader title="Money by payment mode" subtitle="Match card and UPI with the machine's day total" />
          <Table head={["Mode", "Received", "Paid out", "Net"]} empty="No money taken on this day."
            rows={modes.map((m) => [`${m.mode} (${m.count})`, inr2(Number(m.received) + Number(m.deposits)), inr2(Number(m.refunds) + Number(m.deposits_returned)), inr2(m.net)])}
            total={["Total", inr2(Number(f.money.totals.received) + Number(f.money.totals.deposits)), inr2(Number(f.money.totals.refunds) + Number(f.money.totals.deposits_returned)), inr2(f.money.totals.net)]} />
        </Card>
      </div>
      <div className="grid gap-5 lg:grid-cols-3">
        <Card>
          <CardHeader title="Rooms and guests" />
          <CardBody className="space-y-1 text-sm">
            <Line k="Free" v={f.rooms.free} />
            <Line k="Out of order" v={f.rooms.out_of_order} />
            <Line k="Sold at govt rate" v={f.rooms.govt} />
            <Line k="Complimentary" v={f.rooms.complimentary} />
            <Line k="Bookings arrived" v={f.movement.arrived} />
            <Line k="Bookings left" v={f.movement.left} />
            <Line k="No-shows" v={f.movement.no_shows} />
            <Line k="Cancelled" v={f.movement.cancelled} />
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Bills" />
          <CardBody className="space-y-1 text-sm">
            <Line k={`Tax invoices (${f.money.invoices.count})`} v={inr2(f.money.invoices.total)} />
            <Line k="On department credit" v={inr2(f.money.invoices.billed_to_accounts)} />
            <Line k={`Credit notes (${f.money.invoices.credit_notes})`} v={inr2(f.money.invoices.credit_notes_total)} />
            <Line k={`Restaurant bills (${f.money.restaurant.count})`} v={inr2(f.money.restaurant.total)} />
            <Line k="Owed by guests in house" v={inr2(f.guests_owe)} />
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Month so far" subtitle={`${f.month.days} day${f.month.days === 1 ? "" : "s"} audited, this one included`} />
          <CardBody className="space-y-1 text-sm">
            <Line k="Revenue before GST" v={inr2(f.month.revenue)} />
            <Line k="Room revenue" v={inr2(f.month.room_revenue)} />
            <Line k="Room nights sold" v={f.month.rooms_sold} />
          </CardBody>
        </Card>
      </div>
      {f.voids.length > 0 && (
        <Card className="overflow-hidden">
          <CardHeader title="Charges removed from folios" />
          <Table head={["Charge", "Reason", "Amount"]} empty=""
            rows={f.voids.map((v) => [`${v.booking_no}: ${v.description}`, `${v.reason}${v.by ? ` (${v.by})` : ""}`, inr2(v.total)])} />
        </Card>
      )}
      <Card className="overflow-hidden">
        <CardHeader title={`Guests in house (${f.guests.length})`} subtitle="Owed so far: charges up to this night less what they have paid" />
        <div className="mt-3 max-h-96 overflow-auto print:max-h-none">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-y border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className={TH}>Room</th><th className={TH}>Guest</th><th className={TH}>Leaves</th><th className={cn(TH, "text-right")}>Owed so far</th>
              </tr>
            </thead>
            <tbody>
              {f.guests.map((g) => (
                <tr key={g.booking} className="border-b border-line last:border-0">
                  <td className={TD}>{g.rooms}</td>
                  <td className={TD}><Link className="hover:text-acc" href={`/front-desk/${g.booking}`}>{g.guest_name}</Link><span className="block text-xs text-mute">{g.booking_no}</span></td>
                  <td className={TD}>{fmtDate(g.check_out)}</td>
                  <td className={cn(TD, "tabular text-right")}>{Number(g.owed) < 0 ? <span className="text-mute">{inr2(-Number(g.owed))} in advance</span> : inr2(g.owed)}</td>
                </tr>
              ))}
              {!f.guests.length && <tr><td colSpan={4} className="px-5 py-8 text-center text-mute">No guests this night.</td></tr>}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

function Table({ head, rows, total, empty }: { head: string[]; rows: string[][]; total?: string[]; empty: string }) {
  const align = (i: number) => (i ? "tabular text-right" : "");
  return (
    <div className="mt-3 overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-y border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
            {head.map((h, i) => <th key={h} className={cn(TH, align(i))}>{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, n) => (
            <tr key={n} className="border-b border-line">{r.map((c, i) => <td key={i} className={cn(TD, align(i))}>{c}</td>)}</tr>
          ))}
          {!rows.length && <tr><td colSpan={head.length} className="px-5 py-6 text-center text-mute">{empty}</td></tr>}
          {total && rows.length > 0 && <tr className="bg-bg/60 font-bold">{total.map((c, i) => <td key={i} className={cn(TD, align(i))}>{c}</td>)}</tr>}
        </tbody>
      </table>
    </div>
  );
}
