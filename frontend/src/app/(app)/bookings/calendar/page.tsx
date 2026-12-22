"use client";

import { ArrowLeft, CalendarDays, ChevronLeft, ChevronRight, Landmark, List, Wrench } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Fragment, Suspense, useState } from "react";

import { PageTitle } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { type Options, RATE_LABEL, addDays, toISO } from "@/lib/bookings";
import { useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

type State = "hold" | "booked" | "occupied" | "departed";
type Bar = {
  booking: number; booking_no: string; guest_name: string; status: string; state: State; rate_type: "public" | "govt" | "free";
  check_in: string; check_out: string; adults: number; start: number; span: number; starts_before: boolean; ends_after: boolean; count: number;
};
type Block = {
  ticket: number; ticket_no: string; reason: string; description: string; state: "blocked"; start: number; span: number;
  starts_before: boolean; ends_after: boolean; block_from: string; block_to: string | null;
};
type Row = { kind: "room" | "unassigned"; room: number | null; label: string; beds: number | null; status_code: string; status_name: string; status_colour: string; out_of_order: boolean; dirty: boolean; lanes: (Bar | Block)[][] };
type Category = { room_category: number; code: string; short_name: string; sold_per_bed: boolean; total: number; govt_quota: number; free: number[]; free_govt: number[]; quota: number[]; rows: Row[] };
type Day = { date: string; weekday: string; is_today: boolean; is_past: boolean; is_weekend: boolean };
type Calendar = { property: number; property_name: string; start: string; today: string; days: Day[]; categories: Category[]; can_book: boolean };

const BAR: Record<State, string> = {
  hold: "bg-amber-100 text-amber-900 border-amber-300 border-dashed",
  booked: "bg-acc-soft text-acc border-acc/40",
  occupied: "bg-ok text-white border-ok",
  departed: "bg-bg text-mute border-line",
};
const STATE_LABEL: Record<State, string> = { hold: "Waiting for approval (holds the room)", booked: "Booked", occupied: "Checked in", departed: "Checked out" };
const SPANS = [7, 14, 30];

export default function CalendarPage() {
  return (
    <Suspense fallback={<p className="text-sm text-mute">Loading…</p>}>
      <RoomCalendar />
    </Suspense>
  );
}

function RoomCalendar() {
  const router = useRouter();
  const params = useSearchParams();
  const opts = useApi<Options>("/api/bookings/options/");
  const today = toISO(new Date());
  const [prop, setProp] = useState(params.get("property") ?? "");
  const [start, setStart] = useState(params.get("start") ?? addDays(today, -1));
  const [days, setDays] = useState(14);
  const property = prop || String(opts.data?.properties[0]?.id ?? "");
  const cal = useApi<Calendar>(property ? `/api/bookings/calendar/?property=${property}&start=${start}&days=${days}` : null);
  const c = cal.data;

  const newBooking = (cat: number, i: number) => {
    if (!c) return;
    const d = c.days[i].date;
    router.push(`/bookings/new?property=${c.property}&check_in=${d}&check_out=${addDays(d, 1)}&room_category=${cat}`);
  };

  return (
    <div>
      <Link href="/bookings" className="mb-3 inline-flex items-center gap-1 text-sm font-semibold text-mute hover:text-ink">
        <ArrowLeft className="h-4 w-4" /> Bookings
      </Link>
      <PageTitle
        title="Room calendar"
        subtitle="Every room, night by night. Click a booking to open it, or an empty night to book that room type."
      >
        <div className="flex flex-wrap items-center gap-2">
          {(opts.data?.properties.length ?? 0) > 1 && (
            <Select value={property} onChange={(e) => setProp(e.target.value)} aria-label="Guest house">
              {opts.data?.properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          )}
          <Link href="/bookings"><Button variant="outline"><List className="h-4 w-4" /> List</Button></Link>
        </div>
      </PageTitle>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Button size="icon" variant="outline" aria-label="Earlier" onClick={() => setStart(addDays(start, -Math.max(7, Math.floor(days / 2))))}><ChevronLeft className="h-4 w-4" /></Button>
        <Button variant="outline" onClick={() => setStart(addDays(today, -1))}><CalendarDays className="h-4 w-4" /> Today</Button>
        <Button size="icon" variant="outline" aria-label="Later" onClick={() => setStart(addDays(start, Math.max(7, Math.floor(days / 2))))}><ChevronRight className="h-4 w-4" /></Button>
        <Input type="date" className="w-40" value={start} onChange={(e) => e.target.value && setStart(e.target.value)} aria-label="Start date" />
        <div className="flex rounded-xl border border-line bg-card p-0.5">
          {SPANS.map((n) => (
            <button key={n} onClick={() => setDays(n)} className={cn("rounded-lg px-3 py-1.5 text-sm font-medium", days === n ? "bg-acc text-white" : "text-mute hover:text-ink")}>
              {n} days
            </button>
          ))}
        </div>
        <Legend />
      </div>

      {cal.error && <p className="mb-3 text-sm text-bad">{cal.error}</p>}
      {!c && !cal.error && <p className="text-sm text-mute">Loading…</p>}
      {c && (
        <Card className={cn("overflow-hidden", cal.loading && "opacity-60")}>
          <div className="overflow-x-auto">
            <table className="w-full table-fixed border-separate border-spacing-0 text-xs" style={{ minWidth: 150 + c.days.length * 46 }}>
              <colgroup>
                <col style={{ width: 150 }} />
                {c.days.map((d) => <col key={d.date} />)}
              </colgroup>
              <thead>
                <tr>
                  <th className="sticky left-0 z-20 border-b border-line bg-card px-3 py-2 text-left font-semibold text-mute">{c.property_name}</th>
                  {c.days.map((d) => (
                    <th key={d.date} className={cn("border-b border-l border-line px-0.5 py-1.5 text-center font-medium", d.is_today ? "bg-acc text-white" : d.is_weekend ? "bg-bg text-ink" : "text-ink")}>
                      <span className={cn("block text-[10px] uppercase", d.is_today ? "text-white/80" : "text-mute")}>{d.weekday}</span>
                      <span className="tabular text-[13px]">{Number(d.date.slice(8))}</span>
                      {(d.date.slice(8) === "01" || d.date === c.days[0].date) && (
                        <span className={cn("block text-[10px]", d.is_today ? "text-white/80" : "text-mute")}>{new Date(d.date + "T00:00").toLocaleString("en-IN", { month: "short" })}</span>
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {c.categories.map((cat) => (
                  <Fragment key={cat.room_category}>
                    <tr>
                      <td className="sticky left-0 z-10 border-b border-t border-line bg-bg px-3 py-2">
                        <b className="block text-[13px] text-ink">{cat.short_name}</b>
                        <span className="text-mute">
                          {cat.total} {cat.sold_per_bed ? "beds" : "rooms"}
                          {cat.govt_quota > 0 && <span className="ml-1 font-semibold text-[#7c3aed]">· {cat.govt_quota} govt quota</span>}
                        </span>
                      </td>
                      {c.days.map((d, i) => (
                        <td key={d.date} className="border-b border-l border-t border-line bg-bg px-0.5 py-1 text-center" title={`${cat.free[i]} free for public bookings${cat.quota[i] ? `, ${cat.quota[i]} more kept for govt` : ""}`}>
                          <span className={cn("tabular block text-[13px] font-semibold", cat.free[i] === 0 ? "text-bad" : "text-ink")}>{cat.free[i]}</span>
                          {cat.quota[i] > 0 && <span className="tabular block text-[10px] font-semibold text-[#7c3aed]">+{cat.quota[i]}G</span>}
                        </td>
                      ))}
                    </tr>
                    {cat.rows.map((row) =>
                      row.lanes.map((lane, li) => (
                        <tr key={`${row.room ?? "u"}-${li}`}>
                          {li === 0 && (
                            <td rowSpan={row.lanes.length} className="sticky left-0 z-10 border-b border-line bg-card px-3 py-1.5 align-top">
                              <span className={cn("font-semibold", row.kind === "unassigned" ? "italic text-mute" : "text-ink")}>{row.label}</span>
                              {row.kind === "room" && row.status_name && (
                                <span className={cn("ml-1.5 inline-flex items-center gap-1 text-[10px]", row.out_of_order ? "font-semibold text-bad" : row.dirty ? "font-semibold text-warn" : "text-mute")}>
                                  <span className="h-1.5 w-1.5 rounded-full" style={{ background: row.status_colour || "#999" }} />
                                  {row.status_name}
                                </span>
                              )}
                              {row.kind === "room" && cat.sold_per_bed && row.beds && <span className="block text-[10px] text-mute">{row.beds} beds</span>}
                            </td>
                          )}
                          <LaneCells lane={lane} days={c.days} canBook={c.can_book && row.kind === "room" && !row.out_of_order} onEmpty={(i) => newBooking(cat.room_category, i)} />
                        </tr>
                      )),
                    )}
                  </Fragment>
                ))}
                {!c.categories.length && (
                  <tr><td colSpan={c.days.length + 1} className="px-5 py-10 text-center text-mute">This guest house has no rooms yet.</td></tr>
                )}
              </tbody>
            </table>
          </div>
          <p className="border-t border-line px-5 py-3 text-xs text-mute">
            The number under each room type is how many a public booking can still get that night. <span className="font-semibold text-[#7c3aed]">+2G</span> means 2 more are kept for govt bookings (govt room quota, set by the Super admin); they go on general sale shortly before the night. Rooms are usually given numbers at check-in, so new bookings show under “No room yet”. Next to each room is its housekeeping status: a dirty room needs cleaning before check-in, and an out of order room (maintenance ticket) is not sold on those nights.
          </p>
        </Card>
      )}
    </div>
  );
}

function LaneCells({ lane, days, canBook, onEmpty }: { lane: (Bar | Block)[]; days: Day[]; canBook: boolean; onEmpty: (i: number) => void }) {
  const cells: React.ReactNode[] = [];
  const byStart = new Map(lane.map((b) => [b.start, b]));
  for (let i = 0; i < days.length; ) {
    const bar = byStart.get(i);
    if (bar && bar.state === "blocked") {
      cells.push(
        <td key={i} colSpan={bar.span} className="border-b border-l border-line p-0.5">
          <Link
            href="/housekeeping?tab=tickets"
            title={`${bar.ticket_no} · out of order: ${bar.reason}\n${bar.description}\nBack in service ${bar.block_to ?? "when fixed"}`}
            className={cn(
              "flex h-7 items-center gap-1 overflow-hidden whitespace-nowrap border border-red-300 bg-[repeating-linear-gradient(45deg,#fee2e2,#fee2e2_6px,#fecaca_6px,#fecaca_12px)] px-1.5 text-[11px] font-semibold text-red-800 hover:brightness-95",
              bar.starts_before ? "rounded-l-none border-l-0" : "rounded-l-lg",
              bar.ends_after ? "rounded-r-none border-r-0" : "rounded-r-lg",
            )}
          >
            <Wrench className="h-3 w-3 shrink-0" />
            <span className="truncate">Out of order · {bar.reason}</span>
          </Link>
        </td>,
      );
      i += bar.span;
    } else if (bar) {
      cells.push(
        <td key={i} colSpan={bar.span} className="border-b border-l border-line p-0.5">
          <Link
            href={`/bookings/${bar.booking}`}
            title={`${bar.booking_no} · ${bar.guest_name}\n${STATE_LABEL[bar.state]} · ${RATE_LABEL[bar.rate_type]}\n${bar.check_in} → ${bar.check_out}${bar.count > 1 ? `\n${bar.count} rooms/beds` : ""}`}
            className={cn(
              "flex h-7 items-center gap-1 overflow-hidden whitespace-nowrap border px-1.5 text-[11px] font-semibold hover:brightness-95",
              BAR[bar.state],
              bar.starts_before ? "rounded-l-none border-l-0" : "rounded-l-lg",
              bar.ends_after ? "rounded-r-none border-r-0" : "rounded-r-lg",
            )}
          >
            {bar.rate_type !== "public" && <Landmark className="h-3 w-3 shrink-0" aria-label={RATE_LABEL[bar.rate_type]} />}
            <span className="truncate">{bar.guest_name}</span>
            {bar.count > 1 && <span className="shrink-0 opacity-80">×{bar.count}</span>}
          </Link>
        </td>,
      );
      i += bar.span;
    } else {
      const d = days[i];
      const day = i;
      cells.push(
        <td key={i} className={cn("h-8 border-b border-l border-line", d.is_weekend && "bg-bg/60", d.is_today && "bg-acc-soft/50")}>
          {canBook && !d.is_past && (
            <button onClick={() => onEmpty(day)} aria-label={`Book from ${d.date}`} className="h-full w-full rounded text-transparent hover:bg-acc-soft hover:text-acc">+</button>
          )}
        </td>,
      );
      i += 1;
    }
  }
  return <>{cells}</>;
}

function Legend() {
  return (
    <div className="ml-auto flex flex-wrap items-center gap-3 text-xs text-mute">
      {(["hold", "booked", "occupied", "departed"] as State[]).map((s) => (
        <span key={s} className="inline-flex items-center gap-1.5">
          <span className={cn("h-3 w-5 rounded border", BAR[s])} />
          {s === "hold" ? "On hold" : STATE_LABEL[s]}
        </span>
      ))}
      <span className="inline-flex items-center gap-1.5"><Landmark className="h-3.5 w-3.5" /> Govt rate</span>
      <span className="inline-flex items-center gap-1.5"><Wrench className="h-3.5 w-3.5 text-bad" /> Out of order</span>
    </div>
  );
}
