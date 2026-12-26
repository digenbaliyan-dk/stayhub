"use client";

import { ArrowDownLeft, ArrowUpRight } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { readable } from "@/components/rates/sites";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { api } from "@/lib/api";
import { fmtDate, fmtDateTime } from "@/lib/bookings";
import type { ChannelMessage, Say } from "@/lib/rates";
import { useApi } from "@/lib/useApi";
import { inr } from "@/lib/utils";

const TONE = { OK: "green", ATTENTION: "amber", FAILED: "red", HANDLED: "neutral" } as const;
const SHOW = { todo: "status=FAILED,ATTENTION", in: "incoming=1", out: "incoming=0" } as const;

/** What the booking sites sent and were sent. Problems come first. */
export function Messages({ mayEdit, problems, say, reload }: { mayEdit: boolean; problems: number; say: Say; reload: () => void }) {
  const [show, setShow] = useState<keyof typeof SHOW>(problems ? "todo" : "in");
  const [open, setOpen] = useState<number | null>(null);
  const list = useApi<{ results: ChannelMessage[] }>(`/api/channels/messages/?${SHOW[show]}`);

  async function act(m: ChannelMessage, what: "retry" | "handled") {
    try {
      const r = await api<ChannelMessage>(`/api/channels/messages/${m.id}/${what}/`, { method: "POST", body: "{}" });
      say(what === "handled" ? "Marked as handled." : r.status === "FAILED" ? r.text : `Booking ${r.booking_no} is saved.${r.text && ` ${r.text}`}`, r.status === "FAILED");
    } catch (e) {
      say(readable(e instanceof Error ? e.message : String(e)), true);
    }
    list.reload();
    reload();
  }

  return (
    <Card className="overflow-hidden">
      <div className="border-b border-line p-4">
        <Select aria-label="Show" value={show} onChange={(e) => setShow(e.target.value as keyof typeof SHOW)}>
          <option value="todo">Needs attention</option><option value="in">Bookings from sites</option><option value="out">Rooms and prices sent</option>
        </Select>
      </div>
      {list.error && <p className="p-5 text-sm text-bad">{list.error}</p>}
      <div className="divide-y divide-line">
        {list.data?.results.map((m) => (
          <div key={m.id} className="px-5 py-3 text-sm">
            <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
              <div className="min-w-0 flex-1">
                <p className="font-semibold text-ink">
                  {m.incoming ? <ArrowDownLeft className="mr-1 inline h-4 w-4 text-ok" /> : <ArrowUpRight className="mr-1 inline h-4 w-4 text-acc" />}
                  {m.kind_name} · <span className="mr-1 inline-block h-2 w-2 rounded-full" style={{ background: m.colour }} />{m.channel_name}{m.property_name && ` · ${m.property_name}`}
                </p>
                <p className="text-mute">{fmtDateTime(m.at)}{m.guest_name && ` · ${m.guest_name}`}{m.ref && ` · ${m.ref}`}{m.booking && <> · <Link className="font-semibold text-acc hover:underline" href={`/bookings/${m.booking}`}>{m.booking_no}</Link></>}</p>
                {m.text && <p className={m.status === "FAILED" ? "text-bad" : m.status === "ATTENTION" ? "text-amber-700" : "text-mute"}>{m.text}</p>}
              </div>
              <div className="flex items-center gap-2">
                <Badge tone={TONE[m.status]}>{m.status_name}</Badge>
                {m.updates.length > 0 && <Button size="sm" variant="outline" onClick={() => setOpen(open === m.id ? null : m.id)}>{open === m.id ? "Hide" : "Details"}</Button>}
                {mayEdit && m.incoming && m.status === "FAILED" && <Button size="sm" onClick={() => act(m, "retry")}>Try again</Button>}
                {mayEdit && (m.status === "FAILED" || m.status === "ATTENTION") && <Button size="sm" variant="outline" onClick={() => act(m, "handled")}>Handled</Button>}
              </div>
            </div>
            {open === m.id && (
              <div className="mt-3 max-h-64 overflow-auto rounded-xl border border-line">
                <table className="w-full text-xs">
                  <thead className="sticky top-0 bg-bg text-left text-mute"><tr><th className="px-3 py-1.5">Room / rate</th><th className="px-3 py-1.5">Nights</th><th className="px-3 py-1.5 text-right">Rooms</th><th className="px-3 py-1.5 text-right">Price</th><th className="px-3 py-1.5 text-right">Min nights</th></tr></thead>
                  <tbody>
                    {m.updates.map((u, i) => (
                      <tr key={i} className="border-t border-line"><td className="px-3 py-1.5">{u.room_id} / {u.rate_id}</td><td className="px-3 py-1.5">{fmtDate(u.from)}{u.to !== u.from && ` to ${fmtDate(u.to)}`}</td><td className="tabular px-3 py-1.5 text-right">{u.closed ? "closed" : u.rooms}</td><td className="tabular px-3 py-1.5 text-right">{inr(Number(u.price))}</td><td className="tabular px-3 py-1.5 text-right">{u.min_nights}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ))}
        {list.data && !list.data.results.length && <p className="px-5 py-10 text-center text-sm text-mute">{show === "todo" ? "Nothing needs attention." : "None yet."}</p>}
      </div>
    </Card>
  );
}
