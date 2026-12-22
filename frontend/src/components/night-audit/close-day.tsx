"use client";

import { CheckCircle2, CircleAlert, Info, Moon, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { FigureCards, Line, Tiles } from "@/components/night-audit/figures";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { api } from "@/lib/api";
import { fmtDate } from "@/lib/bookings";
import { type CloseDetail, paise, type StayRow, type Today } from "@/lib/night-audit";
import { send, useApi } from "@/lib/useApi";
import { cn, inr2 } from "@/lib/utils";

type Say = (text: string | null, bad?: boolean) => void;

/** The day to close at one guest house: sort out what is open, look at the figures, count the cash, close. */
export function CloseDay({ property, say, onClosed }: { property: number; say: Say; onClosed: (c: CloseDetail) => void }) {
  const r = useApi<Today>(`/api/night-audit/today/?property=${property}`);
  const [keep, setKeep] = useState<number[]>([]);
  const d = r.data;
  if (r.error && !d) return <p className="text-sm text-bad">{r.error}</p>;
  if (!d) return <p className="text-sm text-mute">Loading…</p>;

  if (!d.checks || !d.figures)
    return (
      <Card className="flex items-start gap-4 p-6">
        <CheckCircle2 className="h-7 w-7 shrink-0 text-ok" />
        <div>
          <p className="font-semibold text-ink">{d.last ? `${fmtDate(d.last.date)} is closed.` : "Nothing to close yet."}</p>
          <p className="mt-1 text-sm text-mute">Money and bills now count on {fmtDate(d.business_date)}. That day can be closed from {d.opens_at.slice(0, 5)} tomorrow.</p>
        </div>
      </Card>
    );

  const act = async (what: "no_show" | "extend", bookings: number[], done: string) => {
    const err = await send(`/api/night-audit/${what}/`, "POST", { property, bookings });
    say(err ?? done, !!err);
    r.reload();
  };
  const c = d.checks;
  const kept = c.arrivals.filter((a) => a.may_keep && keep.includes(a.booking)).map((a) => a.booking);
  const left = c.arrivals.length - kept.length + c.overstays.length + c.orders.length;
  // Before the evening the day is still running: guests may yet arrive or leave, so nothing is marked early.
  const canAct = d.rights.close && d.may_close_now;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-lg font-bold text-ink">Closing {fmtDate(d.date)}</p>
          <p className="text-sm text-mute">
            {d.last ? `Last closed: ${fmtDate(d.last.date)}.` : "First night audit of this guest house."}{" "}
            {d.may_close_now ? "New entries now count on " + fmtDate(d.business_date) + "." : `This day is still running. It can be closed from ${d.opens_at.slice(0, 5)}.`}
          </p>
        </div>
        <Button variant="outline" onClick={r.reload} disabled={r.loading}><RefreshCw className={cn("h-4 w-4", r.loading && "animate-spin")} /> Refresh</Button>
      </div>

      <Card>
        <CardHeader title="1. Before you close" subtitle={left ? `${left} thing${left > 1 ? "s" : ""} to sort out first` : "Everything is sorted out"} />
        <CardBody className="space-y-4">
          <Step ok={c.arrivals.length === kept.length} title={c.arrivals.length ? "Guests still to arrive" : "All arrivals are handled"}
            help="Check them in, mark them no-show, or keep the booking if they are coming late.">
            {c.arrivals.map((a) => (
              <Stay key={a.booking} s={a} note={Number(a.paid) > 0 ? `${inr2(a.paid!)} paid` : "Nothing paid"}>
                <Link className="text-sm font-semibold text-acc" href={`/bookings/${a.booking}`}>Open booking</Link>
                {canAct && a.may_keep && (
                  <label className="flex items-center gap-1.5 text-sm text-ink">
                    <input type="checkbox" className="h-4 w-4 accent-[var(--acc)]" checked={keep.includes(a.booking)}
                      onChange={(e) => setKeep((k) => (e.target.checked ? [...k, a.booking] : k.filter((x) => x !== a.booking)))} />
                    Coming late, keep
                  </label>
                )}
                {canAct && !kept.includes(a.booking) && <Button size="sm" variant="outline" onClick={() => act("no_show", [a.booking], `${a.guest_name} is marked no-show. The room is free again.`)}>No-show</Button>}
              </Stay>
            ))}
            {canAct && c.arrivals.length - kept.length > 1 && (
              <Button size="sm" variant="outline" onClick={() => act("no_show", c.arrivals.filter((a) => !kept.includes(a.booking)).map((a) => a.booking), "Marked no-show. The rooms are free again.")}>
                Mark all {c.arrivals.length - kept.length} no-show
              </Button>
            )}
          </Step>
          <Step ok={!c.overstays.length} title={c.overstays.length ? "Due to leave but still checked in" : "Everyone due to leave has checked out"}
            help="Check them out at the front desk, or add the night if they stayed on.">
            {c.overstays.map((s) => (
              <Stay key={s.booking} s={s} note={Number(s.balance) > 0 ? `${inr2(s.balance!)} to pay` : "Paid"}>
                <Link className="text-sm font-semibold text-acc" href={`/front-desk/${s.booking}`}>Open folio</Link>
                {canAct && <Button size="sm" variant="outline" onClick={() => act("extend", [s.booking], `${s.guest_name}'s stay is extended and the room charge is on the folio.`)}>Stayed on, add the night</Button>}
              </Stay>
            ))}
            {canAct && c.overstays.length > 1 && (
              <Button size="sm" variant="outline" onClick={() => act("extend", c.overstays.map((s) => s.booking), "The stays are extended and the room charges are on the folios.")}>
                Extend all {c.overstays.length}
              </Button>
            )}
          </Step>
          <Step ok={!c.orders.length} title={c.orders.length ? "Restaurant orders still open" : "No open restaurant orders"} help="Bill or cancel them in the restaurant.">
            {c.orders.map((o) => (
              <div key={o.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line px-3 py-2 text-sm">
                <span className="text-ink">{o.order_no} · {o.place}{o.customer_name && ` · ${o.customer_name}`}</span>
                <Link className="font-semibold text-acc" href={`/restaurant?property=${property}`}>Open restaurant</Link>
              </div>
            ))}
          </Step>
          {c.warnings.length > 0 && (
            <div className="rounded-xl bg-amber-50 p-3 text-sm text-amber-800">
              <p className="flex items-center gap-1.5 font-semibold"><Info className="h-4 w-4" /> Worth a look. These do not stop you from closing.</p>
              <ul className="mt-1.5 list-disc space-y-1 pl-6">
                {c.warnings.map((w) => <li key={w.text}><Link className="hover:underline" href={w.link}>{w.text}</Link></li>)}
              </ul>
            </div>
          )}
        </CardBody>
      </Card>

      <div>
        <p className="mb-3 text-[15px] font-semibold text-ink">2. The day&apos;s figures</p>
        <Tiles f={d.figures} />
      </div>
      <FigureCards f={d.figures} />

      <CashCount key={d.date} d={d} open={left} keep={kept} reload={r.reload} onClosed={onClosed} />
    </div>
  );
}

function Step({ ok, title, help, children }: { ok: boolean; title: string; help: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-3">
      {ok ? <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-ok" /> : <CircleAlert className="mt-0.5 h-5 w-5 shrink-0 text-bad" />}
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold text-ink">{title}</p>
        {!ok && <p className="text-xs text-mute">{help}</p>}
        <div className="mt-2 space-y-2 empty:hidden">{children}</div>
      </div>
    </div>
  );
}

function Stay({ s, note, children }: { s: StayRow; note: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-xl border border-line px-3 py-2">
      <div className="text-sm">
        <span className="font-medium text-ink">{s.guest_name}</span> <span className="text-mute">{s.guest_mobile}</span>
        <span className="block text-xs text-mute">{s.booking_no} · {s.rooms} · {fmtDate(s.check_in)} to {fmtDate(s.check_out)} · {note}</span>
      </div>
      <div className="flex flex-wrap items-center gap-3">{children}</div>
    </div>
  );
}

function CashCount({ d, open, keep, reload, onClosed }: { d: Today; open: number; keep: number[]; reload: () => void; onClosed: (c: CloseDetail) => void }) {
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [coins, setCoins] = useState("");
  const [typed, setTyped] = useState("");
  const [opening, setOpening] = useState("");
  const [deposited, setDeposited] = useState("");
  const [ref, setRef] = useState("");
  const [why, setWhy] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const byNotes = useMemo(
    () => d.notes.reduce((a, n) => a + n * (Number(notes[n]) || 0), 0) + (Number(coins) || 0),
    [d.notes, notes, coins],
  );
  const used = coins !== "" || Object.values(notes).some((v) => v !== "");
  const counted = used ? String(Math.round(byNotes * 100) / 100) : typed;
  const start = d.opening_fixed ? Number(d.opening_cash) : Number(opening) || 0;
  const expected = paise(start) + paise(d.figures!.cash_net);
  const diff = counted === "" ? null : paise(counted) - expected;
  const later = Number(d.cash_after ?? 0);
  const ready = d.rights.close && d.may_close_now && !open && diff !== null && (diff === 0 || why.trim() !== "");

  const close = async () => {
    setBusy(true);
    setError(null);
    try {
      const c = await api<CloseDetail>("/api/night-audit/close/", {
        method: "POST",
        body: JSON.stringify({
          property: d.property, date: d.date, expected_cash: (expected / 100).toFixed(2), counted_cash: Number(counted).toFixed(2),
          ...(d.opening_fixed ? {} : { opening_cash: start.toFixed(2) }),
          ...(used ? { notes_count: Object.fromEntries(d.notes.map((n) => [n, Math.trunc(Number(notes[n]) || 0)])) } : {}),
          deposited: (Number(deposited) || 0).toFixed(2), deposit_reference: ref, difference_reason: why.trim(), note, keep,
        }),
      });
      onClosed(c);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
      reload();
    }
  };

  return (
    <Card>
      <CardHeader title="3. Count the cash and close" subtitle="Count the drawer by notes, or type the total." />
      <CardBody className="grid gap-6 lg:grid-cols-2">
        <div className="space-y-4">
          <div className="grid grid-cols-3 gap-3">
            {d.notes.map((n) => (
              <Field key={n} label={`₹${n} notes`}>
                <Input type="number" min={0} step={1} inputMode="numeric" value={notes[n] ?? ""} onChange={(e) => setNotes((x) => ({ ...x, [n]: e.target.value }))} />
              </Field>
            ))}
            <Field label="Coins and other (₹)" className="col-span-3">
              <Input type="number" min={0} step="0.01" inputMode="decimal" value={coins} onChange={(e) => setCoins(e.target.value)} />
            </Field>
          </div>
          <Field label="Cash counted (₹)" hint={used ? "Added up from the notes above." : undefined}>
            <Input type="number" min={0} step="0.01" inputMode="decimal" disabled={used} value={counted} onChange={(e) => setTyped(e.target.value)} />
          </Field>
          {later !== 0 && (
            <p className="rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-800">
              The drawer also holds {inr2(later)} taken after this day. Leave it out of this count.
            </p>
          )}
        </div>
        <div className="space-y-4">
          {!d.opening_fixed && (
            <Field label="Cash in the drawer when the day began (₹)" hint="Asked only at the first night audit. After that StayHub carries it over.">
              <Input type="number" min={0} step="0.01" inputMode="decimal" value={opening} onChange={(e) => setOpening(e.target.value)} />
            </Field>
          )}
          <div className="space-y-1.5 rounded-xl bg-bg p-4 text-sm">
            <Line k="In the drawer at the start" v={inr2(start)} />
            <Line k="Cash received less paid out" v={inr2(d.figures!.cash_net)} />
            <Line k="Expected" v={inr2(expected / 100)} strong />
            <Line k="Counted" v={counted === "" ? "–" : inr2(counted)} strong />
            {diff !== null && (
              <p className={cn("pt-1 font-semibold", diff === 0 ? "text-ok" : "text-bad")}>
                {diff === 0 ? "Cash matches." : `${diff < 0 ? "Short" : "Extra"} by ${inr2(Math.abs(diff) / 100)}.`}
              </p>
            )}
          </div>
          {diff !== null && diff !== 0 && (
            <Field label="Why does the cash not match?"><Input maxLength={200} value={why} onChange={(e) => setWhy(e.target.value)} /></Field>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Taken to bank or handed over (₹)" hint={counted === "" ? undefined : `${inr2(Number(counted) - (Number(deposited) || 0))} stays in the drawer.`}>
              <Input type="number" min={0} step="0.01" inputMode="decimal" value={deposited} onChange={(e) => setDeposited(e.target.value)} />
            </Field>
            <Field label="Slip number or person"><Input maxLength={80} value={ref} onChange={(e) => setRef(e.target.value)} /></Field>
          </div>
          <Field label="Note for the report"><Textarea maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <ErrorNote error={error} />
          {d.rights.close ? (
            <div>
              <Button size="lg" className="w-full" disabled={!ready || busy} onClick={close}><Moon className="h-4 w-4" /> {busy ? "Closing…" : `Close ${fmtDate(d.date)}`}</Button>
              <p className="mt-2 text-xs text-mute">
                {!d.may_close_now ? `This day can be closed from ${d.opens_at.slice(0, 5)}.` : open ? "Sort out the points marked red in step 1 first." : "The figures are frozen when you close. Later entries count on the next day."}
              </p>
            </div>
          ) : (
            <p className="text-sm text-mute">Your role can look at the night audit but not close the day.</p>
          )}
        </div>
      </CardBody>
    </Card>
  );
}
