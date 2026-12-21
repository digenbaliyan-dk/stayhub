"use client";

import { CalendarDays, ChevronRight, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import type { Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { type BookingRow, type Options, RATE_LABEL, STATUS_TONE, fmtDate } from "@/lib/bookings";
import { useApi } from "@/lib/useApi";
import { cn, inr } from "@/lib/utils";

const VIEWS = [
  { key: "", label: "All bookings" },
  { key: "arrivals", label: "Arrivals today" },
  { key: "in_house", label: "In house" },
  { key: "departures", label: "Departures today" },
  { key: "upcoming", label: "Upcoming" },
  { key: "pending", label: "Waiting for approval" },
];

export default function BookingsPage() {
  const { me } = useAuth();
  const router = useRouter();
  const [view, setView] = useState("");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [prop, setProp] = useState("");
  const [page, setPage] = useState(1);
  const opts = useApi<Options>("/api/bookings/options/");
  const params = new URLSearchParams({ page: String(page), page_size: "50" });
  if (view) params.set("view", view);
  if (search) params.set("search", search);
  if (prop) params.set("property", prop);
  const list = useApi<Page<BookingRow>>(`/api/bookings/?${params}`);
  const canBook = !!me && (me.is_super_admin || me.menu.some((m) => m.code === "BOOKINGS" && m.access === "FULL"));
  const rows = list.data?.results ?? [];
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / 50));

  return (
    <div>
      <PageTitle title="Bookings" subtitle={`${list.data?.count?.toLocaleString("en-IN") ?? "…"} bookings in this view. Click one to see it, check in, check out or cancel.`}>
        <div className="flex flex-wrap gap-2">
          <form
            className="relative"
            onSubmit={(e) => {
              e.preventDefault();
              setPage(1);
              setSearch(q);
            }}
          >
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
            <Input className="w-64 pl-9" placeholder="Booking no., guest name or mobile" value={q} onChange={(e) => setQ(e.target.value)} />
          </form>
          {(opts.data?.properties.length ?? 0) > 1 && (
            <Select value={prop} onChange={(e) => { setProp(e.target.value); setPage(1); }} aria-label="Guest house">
              <option value="">All guest houses</option>
              {opts.data?.properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          )}
          <Link href={`/bookings/calendar${prop ? `?property=${prop}` : ""}`}>
            <Button variant="outline"><CalendarDays className="h-4 w-4" /> Room calendar</Button>
          </Link>
          {canBook && (
            <Link href="/bookings/new">
              <Button><Plus className="h-4 w-4" /> New booking</Button>
            </Link>
          )}
        </div>
      </PageTitle>

      <div className="mb-4 flex flex-wrap gap-1.5">
        {VIEWS.map((v) => (
          <button
            key={v.key}
            onClick={() => { setView(v.key); setPage(1); }}
            className={cn("rounded-full border px-3.5 py-1.5 text-sm font-medium transition",
              view === v.key ? "border-acc bg-acc text-white" : "border-line bg-card text-mute hover:text-ink")}
          >
            {v.label}
          </button>
        ))}
      </div>

      {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-3 font-semibold">Booking</th>
                <th className="px-5 py-3 font-semibold">Guest</th>
                <th className="px-5 py-3 font-semibold">Guest house</th>
                <th className="px-5 py-3 font-semibold">Stay</th>
                <th className="px-3 py-3 text-right font-semibold">Rooms</th>
                <th className="px-5 py-3 font-semibold">Channel</th>
                <th className="px-5 py-3 text-right font-semibold">Total</th>
                <th className="px-5 py-3 font-semibold">Status</th>
                <th className="w-8" />
              </tr>
            </thead>
            <tbody>
              {rows.map((b) => (
                <tr key={b.id} className="group cursor-pointer border-b border-line last:border-0 hover:bg-bg/50" onClick={() => router.push(`/bookings/${b.id}`)}>
                  <td className="px-5 py-3">
                    <Link href={`/bookings/${b.id}`} className="font-semibold text-ink group-hover:text-acc">{b.booking_no}</Link>
                    {b.rate_type !== "public" && <span className="block text-xs font-medium text-acc">{RATE_LABEL[b.rate_type]}</span>}
                  </td>
                  <td className="px-5 py-3">
                    <span className="text-ink">{b.guest_name}</span>
                    <span className="block text-xs text-mute">{b.guest_mobile}</span>
                  </td>
                  <td className="px-5 py-3 text-mute">{b.property_name}</td>
                  <td className="whitespace-nowrap px-5 py-3 text-ink">
                    {fmtDate(b.check_in)} <span className="text-mute">→</span> {fmtDate(b.check_out)}
                    <span className="block text-xs text-mute">{b.nights} night{b.nights > 1 ? "s" : ""} · {b.adults} adult{b.adults > 1 ? "s" : ""}{b.children ? ` · ${b.children} child` : ""}</span>
                  </td>
                  <td className="tabular px-3 py-3 text-right">{b.rooms_count}</td>
                  <td className="px-5 py-3">
                    <span className="inline-flex items-center gap-1.5 text-mute">
                      <span className="h-2 w-2 rounded-full" style={{ background: b.source_colour }} />
                      {b.source_name}
                    </span>
                  </td>
                  <td className="tabular px-5 py-3 text-right font-semibold">{inr(Number(b.total_amount))}</td>
                  <td className="px-5 py-3"><Badge tone={STATUS_TONE[b.status]}>{b.status_name}</Badge></td>
                  <td className="pr-4 text-mute"><ChevronRight className="h-4 w-4" /></td>
                </tr>
              ))}
              {!rows.length && !list.loading && (
                <tr><td colSpan={9} className="px-5 py-10 text-center text-mute">No bookings in this view.</td></tr>
              )}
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
    </div>
  );
}
