"use client";

import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ErrorNote, Field, Toggle } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { api } from "@/lib/api";
import type { AccountRow, Contact, Summary } from "@/lib/corporate";

const EMPTY: Contact = { name: "", designation: "", mobile: "", email: "", can_authorise_bookings: true };

/** Add or change a department, company or travel agent account. */
export function AccountForm({ a, s, onClose, onDone }: { a: AccountRow | null; s: Summary; onClose: () => void; onDone: (id: number) => void }) {
  const [f, setF] = useState({
    name: a?.name ?? "", type: String(a?.type ?? s.types.find((t) => t.code === "GOVT")?.id ?? ""), gstin: a?.gstin ?? "", pan: a?.pan ?? "",
    billing_address: a?.billing_address ?? "", credit_limit: a ? String(Number(a.credit_limit)) : "100000", payment_terms_days: String(a?.payment_terms_days ?? 30),
    discount_percent: String(Number(a?.discount_percent ?? 0)), govt_grade: String(a?.govt_grade ?? ""), is_active: a?.is_active ?? true,
  });
  const [contacts, setContacts] = useState<Contact[]>(a ? a.contacts : [EMPTY]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  const setC = (i: number, v: Partial<Contact>) => setContacts(contacts.map((c, n) => (n === i ? { ...c, ...v } : c)));

  async function save() {
    setBusy(true);
    const { govt_grade, ...rest } = f;
    const body = {
      ...rest, type: Number(f.type), credit_limit: f.credit_limit || "0", discount_percent: f.discount_percent || "0", payment_terms_days: f.payment_terms_days || "0",
      contacts: contacts.filter((c) => c.name.trim()), ...(s.can_set_grade ? { govt_grade: Number(govt_grade) || null } : {}),
    };
    try {
      const r = await api<{ id: number }>(a ? `/api/corporate/accounts/${a.id}/` : "/api/corporate/accounts/", { method: a ? "PATCH" : "POST", body: JSON.stringify(body) });
      onDone(r.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <Modal wide title={a ? "Change account" : "New account"} subtitle="A department, company or travel agent whose stays can be billed to its office." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={busy || !f.name.trim() || !f.type} onClick={save}>{a ? "Save" : "Create account"}</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Name of department or company" className="sm:col-span-2"><Input value={f.name} onChange={set("name")} /></Field>
        <Field label="Type"><Select className="w-full" value={f.type} onChange={set("type")}>{s.types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</Select></Field>
        <Field label="Govt grade" locked={false} hint={s.can_set_grade ? "Room types, nights and rooms its officers may have." : "Only the Super admin can change this."}>
          <Select className="w-full" disabled={!s.can_set_grade} value={f.govt_grade} onChange={set("govt_grade")}>
            <option value="">None</option>
            {s.grades.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
          </Select>
        </Field>
        <Field label="GSTIN" hint="Leave empty if it has none."><Input maxLength={15} value={f.gstin} onChange={set("gstin")} /></Field>
        <Field label="PAN"><Input maxLength={10} value={f.pan} onChange={set("pan")} /></Field>
        <Field label="Billing address" className="sm:col-span-2"><Textarea value={f.billing_address} onChange={set("billing_address")} /></Field>
        <Field label="Credit limit (₹)" hint="0 = no limit. Bookings above it wait for head office."><Input type="number" min={0} step={1000} value={f.credit_limit} onChange={set("credit_limit")} /></Field>
        <Field label="Pays within (days)"><Input type="number" min={0} value={f.payment_terms_days} onChange={set("payment_terms_days")} /></Field>
        <Field label="Agreed discount %" hint="Comes off the public rate by itself. Not used with govt rates."><Input type="number" min={0} max={100} value={f.discount_percent} onChange={set("discount_percent")} /></Field>
        {a && <Toggle label="In use" hint="Switch off to stop new bookings for it." checked={f.is_active} onChange={(v) => setF({ ...f, is_active: v })} />}
      </div>
      <div className="mt-6 flex items-center justify-between">
        <h3 className="font-semibold text-ink">Contacts</h3>
        <Button size="sm" variant="outline" onClick={() => setContacts([...contacts, EMPTY])}><Plus className="h-4 w-4" /> Add contact</Button>
      </div>
      <div className="mt-3 space-y-3">
        {contacts.map((c, i) => (
          <div key={i} className="grid gap-2 rounded-xl border border-line p-3 sm:grid-cols-[1fr_1fr_1fr_1fr_auto]">
            <Input aria-label="Name" placeholder="Name" value={c.name} onChange={(e) => setC(i, { name: e.target.value })} />
            <Input aria-label="Designation" placeholder="Designation" value={c.designation} onChange={(e) => setC(i, { designation: e.target.value })} />
            <Input aria-label="Mobile" placeholder="Mobile" inputMode="tel" value={c.mobile} onChange={(e) => setC(i, { mobile: e.target.value })} />
            <Input aria-label="Email" placeholder="Email" type="email" value={c.email} onChange={(e) => setC(i, { email: e.target.value })} />
            <Button size="icon" variant="ghost" aria-label="Remove contact" onClick={() => setContacts(contacts.filter((_, n) => n !== i))}><Trash2 className="h-4 w-4" /></Button>
          </div>
        ))}
        {!contacts.length && <p className="text-sm text-mute">No contacts yet.</p>}
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}
