"use client";

import { ChevronRight, ClipboardList, Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import type { Page } from "@/lib/api";
import type { FolioRow } from "@/lib/billing";
import { type Options, STATUS_TONE, fmtDate } from "@/lib/bookings";
import { useApi } from "@/lib/useApi";
import { cn, inr2 } from "@/lib/utils";

const VIEWS = [
  { key: "in_house", label: "In house" },
  { key: "arrivals", label: "Arrivals today" },
  { key: "departures", label: "Due to leave" },
  { key: "checked_out", label: "Left today" },
];

/** Front desk & billing: guests in house and their bills. Click a guest to open the folio. */
export default function FrontDeskPage() {
  const router = useRouter();
  const [view, setView] = useState("in_house");
  const [prop, setProp] = useState("");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const opts = useApi<Options>("/api/bookings/options/");
  const params = new URLSearchParams({ view, page: String(page), page_size: "50" });
  if (prop) params.set("property", prop);
  if (search) params.set("search", search);
  const list = useApi<Page<FolioRow>>(`/api/folios/?${params}`);
  const rows = list.data?.results ?? [];
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / 50));
  const due = rows.reduce((s, r) => s + Math.max(0, Number(r.balance)), 0);

  return (
    <div>
      <PageTitle title="Front desk & billing" subtitle="Guests and their bills. Open a guest to add charges, take payments or a deposit, and print the invoice.">
        <div className="flex flex-wrap gap-2">
          <form className="relative" onSubmit={(e) => { e.preventDefault(); setPage(1); setSearch(q); }}>
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
            <Input className="w-60 pl-9" placeholder="Booking no., guest or mobile" value={q} onChange={(e) => setQ(e.target.value)} />
          </form>
          {(opts.data?.properties.length ?? 0) > 1 && (
            <Select value={prop} onChange={(e) => { setProp(e.target.value); setPage(1); }} aria-label="Guest house">
              <option value="">All guest houses</option>
              {opts.data?.properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          )}
          <Link href={`/front-desk/cash-report${prop ? `?property=${prop}` : ""}`}>
            <Button variant="outline"><ClipboardList className="h-4 w-4" /> Daily cash report</Button>
          </Link>
        </div>
      </PageTitle>

      <div className="mb-4 flex flex-wrap items-center gap-1.5">
        {VIEWS.map((v) => (
          <button key={v.key} onClick={() => { setView(v.key); setPage(1); }}
            className={cn("rounded-full border px-3.5 py-1.5 text-sm font-medium transition",
              view === v.key ? "border-acc bg-acc text-white" : "border-line bg-card text-mute hover:text-ink")}>
            {v.label}
          </button>
        ))}
        {rows.length > 0 && <span className="ml-auto text-sm text-mute">Still to collect on this page: <b className="text-ink">{inr2(due)}</b></span>}
      </div>

      {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-3 font-semibold">Guest</th>
                <th className="px-5 py-3 font-semibold">Rooms</th>
                <th className="px-5 py-3 font-semibold">Stay</th>
                <th className="px-5 py-3 text-right font-semibold">Bill</th>
                <th className="px-5 py-3 text-right font-semibold">Paid</th>
                <th className="px-5 py-3 text-right font-semibold">Balance</th>
                <th className="px-5 py-3 font-semibold">Status</th>
                <th className="w-8" />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="group cursor-pointer border-b border-line last:border-0 hover:bg-bg/50" onClick={() => router.push(`/front-desk/${r.id}`)}>
                  <td className="px-5 py-3">
                    <Link href={`/front-desk/${r.id}`} className="font-semibold text-ink group-hover:text-acc">{r.guest_name}</Link>
                    <span className="block text-xs text-mute">{r.booking_no} · {r.property_name}{r.account_name && ` · bill to ${r.account_name}`}</span>
                  </td>
                  <td className="px-5 py-3 text-ink">{r.rooms || <span className="text-mute">–</span>}</td>
                  <td className="whitespace-nowrap px-5 py-3">{fmtDate(r.check_in)} <span className="text-mute">→</span> {fmtDate(r.check_out)}</td>
                  <td className="tabular px-5 py-3 text-right">{inr2(r.bill_total)}</td>
                  <td className="tabular px-5 py-3 text-right text-mute">{inr2(r.paid)}{Number(r.deposit_held) > 0 && <span className="block text-xs">+ deposit {inr2(r.deposit_held)}</span>}</td>
                  <td className={cn("tabular px-5 py-3 text-right font-semibold", Number(r.balance) > 0.99 ? "text-bad" : "text-ok")}>{inr2(r.balance)}</td>
                  <td className="px-5 py-3">
                    <Badge tone={STATUS_TONE[r.status]}>{r.status_name}</Badge>
                    {r.invoice_no && <span className="block pt-1 text-xs text-mute">{r.invoice_no}</span>}
                  </td>
                  <td className="pr-4 text-mute"><ChevronRight className="h-4 w-4" /></td>
                </tr>
              ))}
              {!rows.length && !list.loading && <tr><td colSpan={8} className="px-5 py-10 text-center text-mute">No guests in this view.</td></tr>}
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
