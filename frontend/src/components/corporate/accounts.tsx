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
import type { AccountRow, Summary } from "@/lib/corporate";
import { useApi } from "@/lib/useApi";
import { cn, inr } from "@/lib/utils";

import { AccountForm } from "./account-form";

/** How much of the credit limit is used: unpaid bills and stays that are booked, at every guest house. */
export function CreditBar({ a }: { a: AccountRow }) {
  const limit = Number(a.credit_limit);
  if (!limit) return <span className="text-mute">No limit</span>;
  const pct = Math.min(100, Math.round((100 * Number(a.used)) / limit));
  return (
    <div className="min-w-40">
      <div className="h-1.5 overflow-hidden rounded-full bg-line"><div className={cn("h-full rounded-full", a.over_limit ? "bg-bad" : pct >= 80 ? "bg-warn" : "bg-ok")} style={{ width: `${pct}%` }} /></div>
      <p className={cn("tabular mt-1 whitespace-nowrap text-xs", a.over_limit ? "font-semibold text-bad" : "text-mute")}>{inr(Number(a.used))} of {inr(limit)}</p>
    </div>
  );
}

export function Accounts({ s, onChange }: { s: Summary; onChange: () => void }) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [type, setType] = useState("");
  const [inactive, setInactive] = useState(false);
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  const p = new URLSearchParams({ page: String(page), page_size: "50" });
  if (search) p.set("search", search);
  if (type) p.set("type", type);
  if (inactive) p.set("inactive", "1");
  const list = useApi<Page<AccountRow>>(`/api/corporate/accounts/?${p}`);
  const rows = list.data?.results ?? [];
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / 50));
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <form className="relative" onSubmit={(e) => { e.preventDefault(); setPage(1); setSearch(q); }}>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
          <Input className="w-64 pl-9" placeholder="Name, GSTIN or contact" value={q} onChange={(e) => setQ(e.target.value)} />
        </form>
        <Select value={type} onChange={(e) => { setType(e.target.value); setPage(1); }} aria-label="Type">
          <option value="">All types</option>
          {s.types.map((t) => <option key={t.id} value={t.code}>{t.name}</option>)}
        </Select>
        <label className="flex items-center gap-2 text-sm text-mute"><input type="checkbox" className="h-4 w-4 accent-[var(--acc)]" checked={inactive} onChange={(e) => { setInactive(e.target.checked); setPage(1); }} /> Show those not in use</label>
        {s.can_edit_accounts && <Button className="ml-auto" onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> New account</Button>}
      </div>
      {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-3 font-semibold">Account</th>
                <th className="px-3 py-3 font-semibold">Type</th>
                <th className="px-3 py-3 text-right font-semibold">Unpaid bills</th>
                <th className="px-3 py-3 text-right font-semibold">Overdue</th>
                <th className="px-3 py-3 text-right font-semibold">Booked, not billed</th>
                <th className="px-5 py-3 font-semibold">Credit used</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((a) => (
                <tr key={a.id} className="group cursor-pointer border-b border-line last:border-0 hover:bg-bg/50" onClick={() => router.push(`/corporate/accounts/${a.id}`)}>
                  <td className="px-5 py-3">
                    <Link href={`/corporate/accounts/${a.id}`} className="font-semibold text-ink group-hover:text-acc">{a.name}</Link>
                    {!a.is_active && <Badge className="ml-2">Not in use</Badge>}
                    <span className="block text-xs text-mute">{[a.contacts[0]?.designation || a.contacts[0]?.name, a.contacts[0]?.mobile, a.gstin && `GSTIN ${a.gstin}`].filter(Boolean).join(" · ") || "No contact yet"}</span>
                  </td>
                  <td className="whitespace-nowrap px-3 py-3 text-mute">{a.type_name}</td>
                  <td className="tabular px-3 py-3 text-right font-semibold">{inr(Number(a.due))}{a.bills > 0 && <span className="block text-xs font-normal text-mute">{a.bills} bill{a.bills > 1 ? "s" : ""}</span>}</td>
                  <td className={cn("tabular px-3 py-3 text-right", Number(a.overdue) ? "font-semibold text-bad" : "text-mute")}>{inr(Number(a.overdue))}<span className="block text-xs font-normal text-mute">pays in {a.payment_terms_days} days</span></td>
                  <td className="tabular px-3 py-3 text-right text-mute">{inr(Number(a.unbilled))}</td>
                  <td className="px-5 py-3"><CreditBar a={a} /></td>
                </tr>
              ))}
              {!rows.length && !list.loading && <tr><td colSpan={6} className="px-5 py-10 text-center text-mute">No accounts found.</td></tr>}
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
      {adding && <AccountForm a={null} s={s} onClose={() => setAdding(false)} onDone={(id) => { onChange(); router.push(`/corporate/accounts/${id}`); }} />}
    </>
  );
}
