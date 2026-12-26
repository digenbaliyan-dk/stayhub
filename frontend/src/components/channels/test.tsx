"use client";

import Link from "next/link";
import { useState } from "react";

import { readable } from "@/components/rates/sites";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { api } from "@/lib/api";
import { addDays, fmtDate, toISO } from "@/lib/bookings";
import type { ChannelMessage, ChannelOverview, House, Say, TestInfo } from "@/lib/rates";
import { useApi } from "@/lib/useApi";
import { inr } from "@/lib/utils";

/** Act as a guest on a booking site, to see the booking arrive. Works only in test mode. */
export function TestBooking({ d, say, reload }: { d: ChannelOverview; say: Say; reload: () => void }) {
  const houses = useApi<{ houses: House[] }>("/api/channels/houses/");
  const today = toISO(new Date());
  const [chosen, setChosen] = useState<number | null>(null);
  const [site, setSite] = useState(d.sites[0]?.id ?? 0);
  const [mapping, setMapping] = useState("");
  const [start, setStart] = useState(addDays(today, 3));
  const [nights, setNights] = useState("2");
  const [busy, setBusy] = useState(false);
  const all = houses.data?.houses ?? [];
  const house = chosen ?? (all.find((h) => h.name === "Sukhatal") ?? all[0])?.id ?? null;
  const info = useApi<TestInfo>(house ? `/api/channels/test/?property=${house}` : null);
  const rooms = info.data?.rooms.filter((r) => r.channel === site) ?? [];
  const room = rooms.find((r) => String(r.id) === mapping) ?? rooms[0];

  async function act(path: string, body: unknown, ok: (m: ChannelMessage) => string) {
    setBusy(true);
    try {
      const m = await api<ChannelMessage>(`/api/channels/${path}/`, { method: "POST", body: JSON.stringify(body) });
      say(m.status === "FAILED" ? m.text : `${ok(m)}${m.text && ` ${m.text}`}`, m.status !== "OK");
    } catch (e) {
      say(readable(e instanceof Error ? e.message : String(e)), true);
    }
    setBusy(false);
    info.reload();
    reload();
  }

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader title="Make a test booking" subtitle="StayHub acts as the booking site and uses the rooms and prices that site was last sent. The booking is saved in this StayHub, so cancel it afterwards." />
        <CardBody>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <Field label="Booking site"><Select className="w-full" value={site} onChange={(e) => setSite(Number(e.target.value))}>{d.sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></Field>
            <Field label="Guest house"><Select className="w-full" value={house ?? ""} onChange={(e) => setChosen(Number(e.target.value))}>{all.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}</Select></Field>
            <Field label="Room"><Select className="w-full" value={room?.id ?? ""} onChange={(e) => setMapping(e.target.value)}>{rooms.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}{!rooms.length && <option value="">No room is mapped</option>}</Select></Field>
            <Field label="Check-in"><Input type="date" min={today} value={start} onChange={(e) => setStart(e.target.value)} /></Field>
            <Field label="Nights"><Input type="number" min={1} max={7} value={nights} onChange={(e) => setNights(e.target.value)} /></Field>
          </div>
          <Button className="mt-4" disabled={busy || !room} onClick={() => room && act("test", { mapping: room.id, check_in: start, nights: Number(nights) }, (m) => `${m.booking_no} from ${m.channel_name} arrived at ${m.property_name}. The room is taken off every site.`)}>{busy ? "Working…" : "Book as a guest"}</Button>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Test bookings" />
        <CardBody className="divide-y divide-line pt-2">
          {info.data?.bookings.map((b) => (
            <div key={b.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5 text-sm">
              <div>
                <p className="font-semibold text-ink"><Link className="text-acc hover:underline" href={`/bookings/${b.id}`}>{b.booking_no}</Link> · {b.channel_name} · {b.property_name}</p>
                <p className="text-mute">{fmtDate(b.check_in)} to {fmtDate(b.check_out)} · {inr(Number(b.total_amount))} with GST</p>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone={b.status === "CONFIRMED" ? "blue" : b.status === "CANCELLED" ? "red" : "neutral"}>{b.status_name}</Badge>
                {b.status === "CONFIRMED" && (
                  <>
                    <Button size="sm" variant="outline" disabled={busy} onClick={() => act("test/follow_up", { booking: b.id, kind: "MODIFY" }, (m) => `${m.booking_no} is one night longer.`)}>Guest adds a night</Button>
                    <Button size="sm" variant="outline" disabled={busy} onClick={() => act("test/follow_up", { booking: b.id, kind: "CANCEL" }, (m) => `${m.booking_no} is cancelled. The room is back on every site.`)}>Guest cancels</Button>
                  </>
                )}
              </div>
            </div>
          ))}
          {info.data && !info.data.bookings.length && <p className="py-2 text-sm text-mute">None yet.</p>}
        </CardBody>
      </Card>
    </div>
  );
}
