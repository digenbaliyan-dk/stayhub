"use client";

import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { api, openPdf } from "@/lib/api";
import type { CreditAccount, InvoiceRow } from "@/lib/billing";
import { type Options, fmtDate } from "@/lib/bookings";
import { useApi } from "@/lib/useApi";
import { inr2 } from "@/lib/utils";

/** Unpaid bills of one department or company; Accounts can record its payment against them. */
export function SettleDialog({ a, canSettle, onClose, onDone }: { a: Pick<CreditAccount, "account" | "account_name" | "due">; canSettle: boolean; onClose: () => void; onDone: () => void }) {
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

