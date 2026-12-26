"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import type { GuestDetail } from "@/lib/guests";
import { send } from "@/lib/useApi";

type Props = { g: GuestDetail; onClose: () => void; onDone: () => void };

export function EditGuest({ g, onClose, onDone }: Props) {
  const [f, setF] = useState({ full_name: g.full_name, mobile: g.mobile, email: g.email, city: g.city, address: g.address, designation: g.designation, nationality: String(g.nationality ?? ""), id_proof_type: String(g.id_proof_type ?? ""), id_proof_no: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  const fixed = g.is_blocked && !g.actions.includes("unblock");
  async function save() {
    setBusy(true);
    const { full_name, mobile, id_proof_no, ...rest } = f;
    const err = await send(`/api/guests/${g.id}/`, "PATCH", {
      ...rest, nationality: Number(f.nationality) || null, id_proof_type: Number(f.id_proof_type) || null,
      // Only what was changed: a booking site may send no mobile, and the ID number on the page is masked.
      ...(full_name !== g.full_name && { full_name }), ...(mobile !== g.mobile && { mobile }), ...(id_proof_no.trim() && { id_proof_no: id_proof_no.trim() }),
    });
    setBusy(false);
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal title="Change details" subtitle="One profile for every guest house." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={busy || !f.full_name.trim()} onClick={save}>Save</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Full name" hint={fixed ? "Fixed while the guest is blocked." : undefined}><Input disabled={fixed} value={f.full_name} onChange={set("full_name")} /></Field>
        <Field label="Mobile" hint={fixed ? "Fixed while the guest is blocked." : undefined}><Input disabled={fixed} inputMode="tel" value={f.mobile} onChange={set("mobile")} /></Field>
        <Field label="Email"><Input type="email" value={f.email} onChange={set("email")} /></Field>
        <Field label="City"><Input value={f.city} onChange={set("city")} /></Field>
        <Field label="Address" className="sm:col-span-2"><Textarea value={f.address} onChange={set("address")} /></Field>
        <Field label="Designation" hint="For govt guests."><Input value={f.designation} onChange={set("designation")} /></Field>
        <Field label="Nationality">
          <Select className="w-full" value={f.nationality} onChange={set("nationality")}>
            <option value="">–</option>
            {g.nationalities.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </Select>
        </Field>
        <Field label="ID proof">
          <Select className="w-full" value={f.id_proof_type} onChange={set("id_proof_type")}>
            <option value="">–</option>
            {g.id_proof_types.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </Select>
        </Field>
        <Field label="ID number" hint={g.id_proof_no ? `Now ${g.id_proof_no}. Leave empty to keep it.` : undefined}><Input value={f.id_proof_no} onChange={set("id_proof_no")} /></Field>
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}

export function BlockGuest({ g, onClose, onDone }: Props) {
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const ahead = g.bookings.filter((b) => b.status === "CONFIRMED" || b.status === "PENDING").length;
  async function save() {
    const err = await send(`/api/guests/${g.id}/block/`, "POST", { reason: Number(reason), note });
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal title={`Block ${g.full_name}`} subtitle="Counts at every guest house. New bookings with this mobile number wait for head office." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!reason || !note.trim()} onClick={save}>Add to block list</Button></>}>
      <div className="space-y-4">
        <Field label="Reason">
          <Select className="w-full" value={reason} onChange={(e) => setReason(e.target.value)}>
            <option value="">Choose</option>
            {g.block_reasons.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </Select>
        </Field>
        <Field label="What happened"><Input maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. bill of ₹4,500 unpaid" /></Field>
        {ahead > 0 && <p className="rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-800">{ahead} booking{ahead > 1 ? "s" : ""} already made will stay. Cancel {ahead > 1 ? "them" : "it"} from Bookings if needed.</p>}
        <ErrorNote error={error} />
      </div>
    </Modal>
  );
}

export function UnblockGuest({ g, onClose, onDone }: Props) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const err = await send(`/api/guests/${g.id}/unblock/`, "POST", { note });
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal title={`Take ${g.full_name} off the block list`} subtitle="The guest can book again without approval. The history keeps both entries." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!note.trim()} onClick={save}>Unblock</Button></>}>
      <Field label="Why"><Input maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. bill paid on 3 January" /></Field>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}
