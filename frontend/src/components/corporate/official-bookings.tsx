"use client";

import { Plus, Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import type { Page } from "@/lib/api";
import { type BookingRow, RATE_LABEL, STATUS_TONE, fmtDate } from "@/lib/bookings";
import { useApi } from "@/lib/useApi";
import { inr } from "@/lib/utils";

/** Bookings in the name of a department, company or travel agent. */
export function OfficialBookings({ canBook, account }: { canBook: boolean; account?: number }) {
  const router = useRouter();
  const [view, setView] = useState("upcoming");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const p = new URLSearchParams({ official: "1", page: String(page), page_size: "25" });
  if (view) p.set("view", view);
  if (search) p.set("search", search);
  if (account) p.set("account", String(account));
  const list = useApi<Page<BookingRow>>(`/api/bookings/?${p}`);
  const rows = list.data?.results ?? [];
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / 25));
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Select value={view} onChange={(e) => { setView(e.target.value); setPage(1); }} aria-label="Which bookings">
          <option value="upcoming">Upcoming</option>
          <option value="in_house">In house</option>
          <option value="pending">Waiting for approval</option>
          <option value="">All</option>
        </Select>
        <form className="relative" onSubmit={(e) => { e.preventDefault(); setPage(1); setSearch(q); }}>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
          <Input className="w-64 pl-9" placeholder={account ? "Booking, leader or letter no." : "Department, leader or letter no."} value={q} onChange={(e) => setQ(e.target.value)} />
        </form>
        {canBook && <Link className="ml-auto" href={`/corporate/new${account ? `?account=${account}` : ""}`}><Button><Plus className="h-4 w-4" /> Official booking</Button></Link>}
      </div>
      {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-3 font-semibold">Booking</th>
                <th className="px-3 py-3 font-semibold">{account ? "Leader" : "Account and leader"}</th>
                <th className="px-3 py-3 font-semibold">Guest house</th>
                <th className="px-3 py-3 font-semibold">Stay</th>
                <th className="px-3 py-3 text-right font-semibold">Rooms</th>
                <th className="px-3 py-3 text-right font-semibold">Total</th>
                <th className="px-5 py-3 font-semibold">Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((b) => (
                <tr key={b.id} className="group cursor-pointer border-b border-line last:border-0 hover:bg-bg/50" onClick={() => router.push(`/bookings/${b.id}`)}>
                  <td className="px-5 py-3">
                    <Link href={`/bookings/${b.id}`} className="font-semibold text-ink group-hover:text-acc">{b.booking_no}</Link>
                    <span className="block text-xs text-mute">{b.requisition_ref || RATE_LABEL[b.rate_type]}</span>
                  </td>
                  <td className="px-3 py-3">{!account && <span className="block text-ink">{b.account_name}</span>}<span className={account ? "text-ink" : "text-xs text-mute"}>{b.guest_name}{b.purpose && ` · ${b.purpose}`}</span></td>
                  <td className="px-3 py-3 text-mute">{b.property_name}</td>
                  <td className="whitespace-nowrap px-3 py-3">{fmtDate(b.check_in)}<span className="block text-xs text-mute">{b.nights} night{b.nights > 1 ? "s" : ""} · {b.adults} guest{b.adults > 1 ? "s" : ""}</span></td>
                  <td className="tabular px-3 py-3 text-right">{b.rooms_count}</td>
                  <td className="tabular px-3 py-3 text-right font-semibold">{inr(Number(b.total_amount))}<span className="block text-xs font-normal text-mute">{b.pay_at_desk ? "pays there" : "billed later"}</span></td>
                  <td className="px-5 py-3"><Badge tone={STATUS_TONE[b.status]}>{b.status_name}</Badge></td>
                </tr>
              ))}
              {!rows.length && !list.loading && <tr><td colSpan={7} className="px-5 py-10 text-center text-mute">No official bookings in this view.</td></tr>}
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
