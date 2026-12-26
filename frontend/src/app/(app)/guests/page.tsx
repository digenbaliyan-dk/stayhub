"use client";

import { Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { GuestTags } from "@/components/guests/tags";
import { PageTitle } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import type { Page } from "@/lib/api";
import { fmtDate } from "@/lib/bookings";
import type { GuestRow, GuestSummary } from "@/lib/guests";
import { useApi } from "@/lib/useApi";
import { cn, inr } from "@/lib/utils";

const SEGMENTS = [["", "All guests"], ["repeat", "Repeat guests"], ["vip", "VIP"], ["in_house", "In house now"], ["blocked", "Blocked"]] as const;

/** Everyone who booked, from every source, with what they stayed and spent in the user's part of the organisation. */
export default function GuestsPage() {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [segment, setSegment] = useState("");
  const [sort, setSort] = useState("spend");
  const [page, setPage] = useState(1);
  const sum = useApi<GuestSummary>("/api/guests/summary/");
  const p = new URLSearchParams({ sort, page: String(page), page_size: "50" });
  if (search) p.set("search", search);
  if (segment) p.set("segment", segment);
  const list = useApi<Page<GuestRow>>(`/api/guests/?${p}`);
  const rows = list.data?.results ?? [];
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / 50));
  const s = sum.data;
  const num = (n: number) => n.toLocaleString("en-IN");
  return (
    <div>
      <PageTitle title="Guests" subtitle="Everyone who booked, from every source. Stays and spend count the guest houses you can see; bills paid by a department are left out." />
      {s && (
        <div className="mb-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
          <Tile label="Guests" value={num(s.guests)} sub={`${num(s.stayed)} have stayed`} />
          <Tile label="Repeat guests" value={`${s.stayed ? Math.round((100 * s.repeat) / s.stayed) : 0}%`} sub={`${num(s.repeat)} came back`} />
          <Tile label="VIP guests" value={num(s.vip)} sub={Number(s.vip_spend) ? `marked, or spent ${inr(Number(s.vip_spend))} or more` : "marked by a manager"} />
          <Tile label="Blocked" value={num(s.blocked)} sub="need head office to book" bad={s.blocked > 0} />
        </div>
      )}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <form className="relative" onSubmit={(e) => { e.preventDefault(); setPage(1); setSearch(q); }}>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
          <Input className="w-64 pl-9" placeholder="Name, mobile or city" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search guests" />
        </form>
        <Select value={segment} onChange={(e) => { setSegment(e.target.value); setPage(1); }} aria-label="Which guests">
          {SEGMENTS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </Select>
        <Select value={sort} onChange={(e) => { setSort(e.target.value); setPage(1); }} aria-label="Sort">
          <option value="spend">Highest spend</option>
          <option value="stays">Most stays</option>
          <option value="last">Most recent stay</option>
          <option value="name">Name</option>
        </Select>
        {list.data && <span className="ml-auto text-sm text-mute">{num(list.data.count)} guest{list.data.count === 1 ? "" : "s"}</span>}
      </div>
      {(list.error || sum.error) && <p className="mb-3 text-sm text-bad">{list.error ?? sum.error}</p>}
      <Card className="overflow-hidden">
        <div className="relative overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-3 font-semibold">Guest</th>
                <th className="px-3 py-3 font-semibold">Mobile</th>
                <th className="px-3 py-3 text-right font-semibold">Stays</th>
                <th className="px-3 py-3 text-right font-semibold">Nights</th>
                <th className="px-3 py-3 text-right font-semibold">Spend</th>
                <th className="px-3 py-3 font-semibold">Last stay</th>
                <th className="px-3 py-3 font-semibold">Stayed at</th>
                <th className="px-5 py-3"><span className="sr-only">Tags</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((g) => (
                <tr key={g.id} className="group cursor-pointer border-b border-line last:border-0 hover:bg-bg/50" onClick={() => router.push(`/guests/${g.id}`)}>
                  <td className="px-5 py-3"><Link href={`/guests/${g.id}`} className="whitespace-nowrap font-semibold text-ink group-hover:text-acc">{g.full_name}</Link><span className="block text-xs text-mute">{[g.designation, g.city].filter(Boolean).join(" · ")}</span></td>
                  <td className="tabular whitespace-nowrap px-3 py-3 text-mute">{g.mobile || "–"}</td>
                  <td className="tabular px-3 py-3 text-right">{g.stays}</td>
                  <td className="tabular px-3 py-3 text-right">{g.nights}</td>
                  <td className="tabular px-3 py-3 text-right font-semibold">{inr(Number(g.spend))}</td>
                  <td className="whitespace-nowrap px-3 py-3 text-mute">{g.last_stay ? fmtDate(g.last_stay) : "Not yet"}</td>
                  <td className="px-3 py-3 text-mute">{g.places.slice(0, 3).join(", ")}{g.places.length > 3 && ` +${g.places.length - 3}`}</td>
                  <td className="px-5 py-3"><GuestTags g={g} /></td>
                </tr>
              ))}
              {!rows.length && !list.loading && <tr><td colSpan={8} className="px-5 py-10 text-center text-mute">No guests match.</td></tr>}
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

function Tile({ label, value, sub, bad }: { label: string; value: string; sub: string; bad?: boolean }) {
  return (
    <Card className="p-4">
      <p className="text-xs font-semibold uppercase tracking-wide text-mute">{label}</p>
      <p className={cn("tabular mt-1 text-xl font-bold sm:text-2xl", bad ? "text-bad" : "text-ink")}>{value}</p>
      <p className="text-xs text-mute">{sub}</p>
    </Card>
  );
}
