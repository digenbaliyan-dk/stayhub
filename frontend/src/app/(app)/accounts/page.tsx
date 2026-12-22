"use client";

import { Landmark, Search } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Exports, GstReturn } from "@/components/accounting/exports";
import { LedgerNames } from "@/components/accounting/ledgers";
import { RestaurantBills } from "@/components/restaurant/sales";
import { PageTitle } from "@/components/shell";
import { Tabs } from "@/components/tabs";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { type Page, api, openPdf } from "@/lib/api";
import type { CreditAccount, InvoiceRow } from "@/lib/billing";
import { type Options, fmtDate, toISO } from "@/lib/bookings";
import { useApi } from "@/lib/useApi";
import { cn, inr2 } from "@/lib/utils";

type Credit = { accounts: CreditAccount[]; totals: Record<string, number | string>; can_settle: boolean };

const TABS = [
  { key: "invoices", label: "Invoices" }, { key: "restaurant", label: "Restaurant bills" }, { key: "credit", label: "Department credit" },
  { key: "gst", label: "GST return" }, { key: "exports", label: "Tally & state accounts" }, { key: "ledgers", label: "Ledger names" },
];

export default function AccountsPage() {
  return (
    <Suspense fallback={<p className="text-sm text-mute">Loading…</p>}>
      <Accounts />
    </Suspense>
  );
}

/** Accounts & tax: bills, department credit, the GST return and the files for Tally and the state system. */
function Accounts() {
  const router = useRouter();
  const wanted = useSearchParams().get("tab");
  const tab = TABS.some((t) => t.key === wanted) ? wanted! : "invoices";
  return (
    <div>
      <PageTitle title="Accounts & tax" subtitle="Bills, department credit, GST return and accounting files of every guest house in your area." />
      <Tabs tabs={TABS} value={tab} onChange={(k) => router.push(`/accounts?tab=${k}`)} />
      {tab === "invoices" && <Invoices />}
      {tab === "restaurant" && <FoodBills />}
      {tab === "credit" && <CreditTab />}
      {tab === "gst" && <GstReturn />}
      {tab === "exports" && <Exports />}
      {tab === "ledgers" && <LedgerNames />}
    </div>
  );
}

function FoodBills() {
  const opts = useApi<Options>("/api/bookings/options/");
  return <RestaurantBills properties={opts.data?.properties ?? []} today={toISO(new Date())} />;
}

function Invoices() {
  const opts = useApi<Options>("/api/bookings/options/");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [prop, setProp] = useState("");
  const [billTo, setBillTo] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const p = new URLSearchParams({ page: String(page), page_size: "50" });
  if (search) p.set("search", search);
  if (prop) p.set("property", prop);
  if (billTo) p.set("bill_to", billTo);
  if (from) p.set("date_from", from);
  if (to) p.set("date_to", to);
  const list = useApi<Page<InvoiceRow>>(`/api/invoices/?${p}`);
  const rows = list.data?.results ?? [];
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / 50));
  return (
    <>
      <div className="mb-4 flex flex-wrap gap-2">
        <form className="relative" onSubmit={(e) => { e.preventDefault(); setPage(1); setSearch(q); }}>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
          <Input className="w-64 pl-9" placeholder="Invoice no., buyer, guest, GSTIN" value={q} onChange={(e) => setQ(e.target.value)} />
        </form>
        {(opts.data?.properties.length ?? 0) > 1 && (
          <Select value={prop} onChange={(e) => { setProp(e.target.value); setPage(1); }} aria-label="Guest house">
            <option value="">All guest houses</option>
            {opts.data?.properties.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </Select>
        )}
        <Select value={billTo} onChange={(e) => { setBillTo(e.target.value); setPage(1); }} aria-label="Billed to">
          <option value="">Guests and departments</option>
          <option value="guest">Guests</option>
          <option value="account">Departments / companies</option>
        </Select>
        <Input type="date" className="w-40" value={from} onChange={(e) => { setFrom(e.target.value); setPage(1); }} aria-label="From" />
        <Input type="date" className="w-40" value={to} onChange={(e) => { setTo(e.target.value); setPage(1); }} aria-label="To" />
      </div>
      <ErrorNote error={error ?? list.error} />
      <Card className="mt-2 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-3 font-semibold">Number</th>
                <th className="px-3 py-3 font-semibold">Date</th>
                <th className="px-3 py-3 font-semibold">Billed to</th>
                <th className="px-3 py-3 font-semibold">Guest house</th>
                <th className="px-3 py-3 text-right font-semibold">Taxable</th>
                <th className="px-3 py-3 text-right font-semibold">GST</th>
                <th className="px-3 py-3 text-right font-semibold">Total</th>
                <th className="px-5 py-3 text-right font-semibold">Due</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((i) => (
                <tr key={i.id} className={cn("border-b border-line last:border-0", i.status === "CANCELLED" && "text-mute")}>
                  <td className="px-5 py-2.5">
                    <button className="font-semibold text-acc hover:underline" onClick={async () => setError(await openPdf(`/api/invoices/${i.id}/pdf/`))}>{i.number}</button>
                    <span className="block text-xs text-mute">
                      {i.doc_type === "CRN" ? `Credit note for ${i.cancels_number}` : <Link className="hover:text-acc" href={`/front-desk/${i.booking}`}>{i.booking_no}</Link>}
                      {i.status === "CANCELLED" && " · cancelled"}
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5">{fmtDate(i.date)}</td>
                  <td className="px-3 py-2.5">{i.buyer_name}{i.buyer_gstin && <span className="block text-xs text-mute">{i.buyer_gstin}</span>}{i.bill_to === "account" && i.guest_name && <span className="block text-xs text-mute">Guest: {i.guest_name}</span>}</td>
                  <td className="px-3 py-2.5 text-mute">{i.property_name}</td>
                  <td className="tabular px-3 py-2.5 text-right">{inr2(i.taxable_amount)}</td>
                  <td className="tabular px-3 py-2.5 text-right">{inr2(Number(i.cgst_amount) + Number(i.sgst_amount))}</td>
                  <td className={cn("tabular px-3 py-2.5 text-right font-semibold", i.status === "CANCELLED" && "line-through")}>{i.doc_type === "CRN" ? "-" : ""}{inr2(i.total_amount)}</td>
                  <td className={cn("tabular px-5 py-2.5 text-right", Number(i.due ?? 0) > 0.99 ? "font-semibold text-bad" : "text-mute")}>{i.doc_type === "INV" && i.status === "ISSUED" ? inr2(Math.max(0, Number(i.due ?? 0))) : "–"}</td>
                </tr>
              ))}
              {!rows.length && !list.loading && <tr><td colSpan={8} className="px-5 py-10 text-center text-mute">No invoices yet. They are made when guests check out.</td></tr>}
            </tbody>
          </table>
        </div>
        {pages > 1 && (
          <div className="flex items-center justify-between border-t border-line px-5 py-3 text-sm text-mute">
            <span>Page {page} of {pages} · {list.data?.count.toLocaleString("en-IN")} documents</span>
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

function CreditTab() {
  const c = useApi<Credit>("/api/credit/");
  const [open, setOpen] = useState<CreditAccount | null>(null);
  const d = c.data;
  const B = ["0-30", "31-60", "61-90", "90+"] as const;
  return (
    <>
      {c.error && <p className="mb-3 text-sm text-bad">{c.error}</p>}
      {d && (
        <div className="mb-4 grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
          <Card className="border-acc/40 bg-acc-soft p-4 lg:col-span-2">
            <p className="text-xs font-semibold uppercase tracking-wide text-mute">Departments owe</p>
            <p className="tabular mt-1 text-2xl font-bold text-acc">{inr2(d.totals.due)}</p>
            <p className="text-xs text-mute">Past due date: {inr2(d.totals.overdue)}</p>
          </Card>
          {B.map((b) => (
            <Card key={b} className="p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-mute">{b} days</p>
              <p className="tabular mt-1 text-lg font-bold text-ink">{inr2(d.totals[b])}</p>
            </Card>
          ))}
        </div>
      )}
      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-3 font-semibold">Department / company</th>
                <th className="px-3 py-3 text-right font-semibold">Bills</th>
                {B.map((b) => <th key={b} className="px-3 py-3 text-right font-semibold">{b} days</th>)}
                <th className="px-3 py-3 text-right font-semibold">Total due</th>
                <th className="px-5 py-3" />
              </tr>
            </thead>
            <tbody>
              {d?.accounts.map((a) => (
                <tr key={a.account} className="border-b border-line last:border-0">
                  <td className="px-5 py-2.5">
                    <span className="font-semibold text-ink">{a.account_name}</span>
                    <span className="block text-xs text-mute">
                      Pays in {a.payment_terms_days} days{Number(a.credit_limit) > 0 && ` · limit ${inr2(a.credit_limit)}`} · oldest bill {fmtDate(a.oldest)}
                    </span>
                    {a.over_limit && <Badge tone="red">Over credit limit</Badge>}
                  </td>
                  <td className="tabular px-3 py-2.5 text-right">{a.invoices}</td>
                  {B.map((b) => <td key={b} className={cn("tabular px-3 py-2.5 text-right", Number(a[b]) ? "text-ink" : "text-mute")}>{inr2(a[b])}</td>)}
                  <td className="tabular px-3 py-2.5 text-right font-semibold">{inr2(a.due)}{Number(a.overdue) > 0 && <span className="block text-xs text-bad">{inr2(a.overdue)} overdue</span>}</td>
                  <td className="px-5 py-2.5 text-right">
                    <Button size="sm" variant="outline" onClick={() => setOpen(a)}>{d.can_settle ? <><Landmark className="h-4 w-4" /> Bills & payment</> : "Bills"}</Button>
                  </td>
                </tr>
              ))}
              {d && !d.accounts.length && <tr><td colSpan={8} className="px-5 py-10 text-center text-mute">No department or company owes anything.</td></tr>}
            </tbody>
          </table>
        </div>
      </Card>
      {open && <SettleDialog a={open} canSettle={!!d?.can_settle} onClose={() => setOpen(null)} onDone={() => { setOpen(null); c.reload(); }} />}
    </>
  );
}

function SettleDialog({ a, canSettle, onClose, onDone }: { a: CreditAccount; canSettle: boolean; onClose: () => void; onDone: () => void }) {
  const bills = useApi<{ invoices: InvoiceRow[] }>(`/api/credit/?account=${a.account}`);
  const opts = useApi<Options>("/api/bookings/options/");
  const [picked, setPicked] = useState<number[] | null>(null);
  const [mode, setMode] = useState("");
  const [reference, setReference] = useState("");
  const [amount, setAmount] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const list = bills.data?.invoices ?? [];
  const chosen = picked ?? list.map((i) => i.id);
  const due = list.filter((i) => chosen.includes(i.id)).reduce((s, i) => s + Number(i.due ?? 0), 0);
  const amt = amount ?? due.toFixed(2);
  async function save() {
    try {
      await api("/api/credit/settle/", { method: "POST", body: JSON.stringify({ account: a.account, invoices: chosen, amount: amt, mode: Number(mode), reference }) });
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  return (
    <Modal wide title={a.account_name} subtitle={`${list.length} unpaid bill${list.length === 1 ? "" : "s"}, ${inr2(a.due)} due. A payment is shared over the ticked bills, oldest first.`} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button>{canSettle && <Button disabled={!Number(amt) || !mode || !chosen.length} onClick={save}>Record payment</Button>}</>}>
      <div className="max-h-72 overflow-y-auto rounded-xl border border-line">
        <table className="w-full text-sm">
          <tbody>
            {list.map((i) => (
              <tr key={i.id} className="border-b border-line last:border-0">
                {canSettle && (
                  <td className="w-8 pl-3">
                    <input type="checkbox" className="h-4 w-4 accent-[var(--acc)]" checked={chosen.includes(i.id)}
                      onChange={(e) => { setAmount(null); setPicked(e.target.checked ? [...chosen, i.id] : chosen.filter((x) => x !== i.id)); }} />
                  </td>
                )}
                <td className="px-3 py-2">
                  <button className="font-semibold text-acc hover:underline" onClick={async () => setError(await openPdf(`/api/invoices/${i.id}/pdf/`))}>{i.number}</button>
                  <span className="block text-xs text-mute">{fmtDate(i.date)} · {i.property_name} · {i.guest_name}</span>
                </td>
                <td className="px-3 py-2 text-xs text-mute">{i.age} days{i.overdue && <Badge tone="red" className="ml-1">overdue</Badge>}</td>
                <td className="tabular px-3 py-2 text-right font-semibold">{inr2(i.due ?? 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {canSettle && (
        <div className="mt-4 grid gap-4 sm:grid-cols-3">
          <Field label="Amount received (₹)"><Input type="number" min={0} step="any" value={amt} onChange={(e) => setAmount(e.target.value)} /></Field>
          <Field label="Paid by">
            <Select className="w-full" value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="">Choose</option>
              {opts.data?.payment_modes.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </Select>
          </Field>
          <Field label="Cheque / UTR no."><Input value={reference} onChange={(e) => setReference(e.target.value)} /></Field>
        </div>
      )}
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}

