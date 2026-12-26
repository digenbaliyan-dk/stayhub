"use client";

import { Search } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import type { House, Say } from "@/lib/super-admin";
import { send, useApi } from "@/lib/useApi";

/** Every guest house with its manager, and the switch that closes it for new bookings. */
export function Houses({ say }: { say: Say }) {
  const list = useApi<{ houses: House[] }>("/api/super-admin/houses/");
  const [q, setQ] = useState("");
  const [closing, setClosing] = useState<House | null>(null);
  const [busy, setBusy] = useState(false);
  const all = list.data?.houses ?? [];
  const rows = all.filter((h) => `${h.name} ${h.cluster} ${h.managers.join(" ")}`.toLowerCase().includes(q.toLowerCase()));

  async function set(h: House, open: boolean) {
    setBusy(true);
    const err = await send(`/api/properties/${h.id}/`, "PATCH", { open_for_booking: open });
    setBusy(false);
    setClosing(null);
    say(err ?? (open ? `${h.name} is open for booking.` : `${h.name} is closed: no new bookings.`), !!err);
    list.reload();
  }
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
          <Input className="w-72 pl-9" placeholder="Search house, cluster, manager" aria-label="Search guest house, cluster or manager" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <Link href="/properties"><Button variant="outline">Add or edit guest houses</Button></Link>
      </div>
      {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-3 font-semibold">Guest house</th><th className="px-5 py-3 font-semibold">Cluster</th>
                <th className="px-5 py-3 text-right font-semibold">Rooms</th><th className="px-5 py-3 font-semibold">Property manager</th>
                <th className="px-5 py-3 font-semibold">Booking</th><th />
              </tr>
            </thead>
            <tbody>
              {rows.map((h) => (
                <tr key={h.id} className="border-b border-line last:border-0">
                  <td className="px-5 py-2.5"><Link href={`/properties/${h.id}`} className="font-semibold text-ink hover:text-acc">{h.name}</Link></td>
                  <td className="px-5 py-2.5 text-mute">{h.cluster.replace(/ cluster$/, "")}</td>
                  <td className="tabular px-5 py-2.5 text-right text-ink">{h.rooms}</td>
                  <td className="px-5 py-2.5">{h.managers.length ? <span className="text-ink">{h.managers.join(", ")}</span> : <span className="text-mute">Not assigned</span>}</td>
                  <td className="px-5 py-2.5">{h.open ? <Badge tone="green">Open</Badge> : <Badge tone="amber">Closed</Badge>}</td>
                  <td className="px-5 py-2.5 text-right">
                    <Button size="sm" variant="outline" disabled={busy} aria-label={`${h.open ? "Close" : "Open"} ${h.name}`} onClick={() => (h.open ? setClosing(h) : set(h, true))}>{h.open ? "Close" : "Open"}</Button>
                  </td>
                </tr>
              ))}
              {list.data && !rows.length && <tr><td colSpan={6} className="px-5 py-8 text-center text-mute">No guest house matches.</td></tr>}
            </tbody>
          </table>
        </div>
      </Card>
      {closing && (
        <Modal title={`Close ${closing.name}?`} onClose={() => setClosing(null)}
          footer={<><Button variant="outline" onClick={() => setClosing(null)}>Keep open</Button><Button disabled={busy} onClick={() => set(closing, false)}>Close for booking</Button></>}>
          <p className="text-sm text-ink">Nobody can make a new booking there, and booking sites show it as full.</p>
          <p className="mt-2 text-sm text-ink">{closing.coming ? <><b>{closing.coming} booking{closing.coming > 1 ? "s" : ""}</b> from today on stay{closing.coming > 1 ? "" : "s"} as {closing.coming > 1 ? "they are" : "it is"}. Cancel or move {closing.coming > 1 ? "them" : "it"} under Bookings if needed.</> : "There are no bookings from today on."}</p>
        </Modal>
      )}
    </div>
  );
}
