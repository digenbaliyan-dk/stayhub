"use client";

import { Copy, MessageCircle } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Stars } from "@/components/feedback/stars";
import { type Note, Notice } from "@/components/tabs";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import type { Page } from "@/lib/api";
import { fmtDate, fmtDateTime } from "@/lib/bookings";
import { type FeedbackOptions, type Stay, askGuest, isLocal } from "@/lib/feedback";
import { useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

type Stays = Page<Stay> & { counts: { to_ask: number; asked: number; answered: number } };
const SHOW = [["to_ask", "Still to ask"], ["asked", "Asked, no answer yet"], ["answered", "Answered"]] as const;
const SIZE = 50;

/** Guests who left in the last days, with buttons that open WhatsApp or copy the message. */
export function AskGuests({ o }: { o: FeedbackOptions }) {
  const [show, setShow] = useState<(typeof SHOW)[number][0]>("to_ask");
  const [property, setProperty] = useState("");
  const [page, setPage] = useState(1);
  const [note, setNote] = useState<Note>(null);
  const list = useApi<Stays>(`/api/feedback/stays/?${new URLSearchParams({ show, property, page: String(page), page_size: String(SIZE) })}`);
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / SIZE));
  const many = o.properties.length > 1;

  async function ask(s: Stay, how: "whatsapp" | "copy") {
    const err = await askGuest(s.id, how);
    setNote(err ? { text: err, bad: true } : { text: how === "copy" ? `Message for ${s.guest_name} copied. Paste it in an SMS or email.` : `WhatsApp is open with the message for ${s.guest_name}. Press send there.`, bad: false });
    if (show === "to_ask" && list.data?.results.length === 1 && page > 1) setPage(page - 1);
    list.reload();
  }

  return (
    <>
      <Notice note={note} onClose={() => setNote(null)} />
      {!o.web_address && isLocal() && <p className="mb-4 rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-800">StayHub runs on this computer only, so guests cannot open the link yet. It works once StayHub is on a server.</p>}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Select aria-label="Which guests" value={show} onChange={(e) => { setShow(e.target.value as typeof show); setPage(1); }}>
          {SHOW.map(([k, label]) => <option key={k} value={k}>{label}{list.data && ` (${list.data.counts[k]})`}</option>)}
        </Select>
        {many && (
          <Select aria-label="Guest house" className="max-w-60" value={property} onChange={(e) => { setProperty(e.target.value); setPage(1); }}>
            <option value="">All {o.properties.length} guest houses</option>
            {o.properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        )}
        <span className="text-sm text-mute">Guests who left in the last {o.ask_days} days. Ask every guest, not only the happy ones: Google does not allow choosing.</span>
      </div>
      {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
      <Card className="overflow-hidden">
        <div className={cn("relative overflow-x-auto", list.loading && "opacity-60")}>
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-3 font-semibold">Guest</th>
                {many && <th className="px-3 py-3 font-semibold">Guest house</th>}
                <th className="px-3 py-3 font-semibold">Left on</th>
                <th className="px-3 py-3 font-semibold">Booked through</th>
                <th className="px-5 py-3 font-semibold">{show === "answered" ? "Rating" : "Ask"}</th>
              </tr>
            </thead>
            <tbody>
              {list.data?.results.map((s) => (
                <tr key={s.id} className="border-b border-line last:border-0">
                  <td className="px-5 py-3"><Link href={`/bookings/${s.id}`} className="whitespace-nowrap font-semibold text-ink hover:text-acc">{s.guest_name}</Link><span className="tabular block whitespace-nowrap text-xs text-mute">{s.mobile || "no mobile number"}</span></td>
                  {many && <td className="px-3 py-3 text-mute">{s.property_name}</td>}
                  <td className="whitespace-nowrap px-3 py-3 text-mute">{fmtDate(s.left_on)}</td>
                  <td className="px-3 py-3 text-mute">{s.source_name}</td>
                  <td className="px-5 py-3">
                    {s.rating !== null ? <Stars n={s.rating} /> : (
                      <div className="flex items-center gap-2">
                        <Button size="sm" className="whitespace-nowrap" variant={s.asked_at ? "outline" : "primary"} disabled={!s.can_whatsapp} title={s.can_whatsapp ? undefined : "This mobile number cannot be used on WhatsApp"} onClick={() => ask(s, "whatsapp")}><MessageCircle className="h-3.5 w-3.5" /> {s.asked_at ? "Ask again" : "WhatsApp"}</Button>
                        <Button size="sm" className="whitespace-nowrap" variant="outline" onClick={() => ask(s, "copy")}><Copy className="h-3.5 w-3.5" /> Copy message</Button>
                        {s.asked_at && <span className="whitespace-nowrap text-xs text-mute">{fmtDateTime(s.asked_at)}{s.asked_by && `, ${s.asked_by}`}</span>}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
              {list.data && !list.data.results.length && <tr><td colSpan={5} className="px-5 py-10 text-center text-mute">{show === "to_ask" ? "Everybody who left has been asked." : "Nobody here yet."}</td></tr>}
            </tbody>
          </table>
        </div>
        {pages > 1 && (
          <div className="flex items-center justify-between border-t border-line px-5 py-3 text-sm text-mute">
            <span>Page {page} of {pages}</span>
            <div className="flex gap-2">
              <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
              <Button size="sm" variant="outline" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
            </div>
          </div>
        )}
      </Card>
    </>
  );
}
