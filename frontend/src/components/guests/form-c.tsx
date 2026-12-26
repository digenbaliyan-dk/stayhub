"use client";

import { FileText, Pencil, Plus, Send } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { api, openPdf } from "@/lib/api";
import { type BookingDetail, fmtDateTime } from "@/lib/bookings";
import type { FormC } from "@/lib/guests";
import { send } from "@/lib/useApi";

const SITE = "https://indianfrro.gov.in";
type Draft = Partial<FormC>;

/** On a booking: Form C of foreign guests. Optional; nothing waits for it. */
export function FormCCard({ d, onDone }: { d: BookingDetail; onDone: () => void }) {
  const [edit, setEdit] = useState<Draft | null>(null);
  const [sending, setSending] = useState<FormC | null>(null);
  const [error, setError] = useState<string | null>(null);
  const c = d.form_c;
  if (!c || (!c.can_add && !c.forms.length)) return null;
  const run = async (what: Promise<string | null>) => { const e = await what; setError(e); if (!e) onDone(); };
  async function start() {
    try {
      setEdit(await api<Draft>(`/api/form-c/blank/?booking=${d.id}`));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  const add = c.can_add && <Button size="sm" variant="outline" className="shrink-0 whitespace-nowrap" onClick={start}><Plus className="h-3.5 w-3.5" /> {c.forms.length ? "Add guest" : "Fill Form C"}</Button>;
  return (
    <Card>
      <CardHeader title="Form C" subtitle={c.foreign || c.forms.length ? "Optional in StayHub. The FRRO asks for it within 24 hours of arrival." : "For foreign guests only."} action={add} />
      {(c.forms.length > 0 || c.foreign || error) ? (
        <CardBody className="space-y-4 text-sm">
          {!c.forms.length && c.foreign && <p className="text-mute">Not filled.{c.due && ` The FRRO's time ends ${fmtDateTime(c.due)}.`}</p>}
          {c.forms.map((f) => (
            <div key={f.id} className="space-y-2 border-b border-line pb-4 last:border-0 last:pb-0">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-ink">{f.full_name}</span>
                <Badge tone={f.late ? "red" : f.due ? "amber" : f.sent_at ? "green" : "neutral"}>{f.departure_sent_at ? "Arrival and departure sent" : f.sent_at ? "Arrival sent" : "Not sent"}</Badge>
              </div>
              <p className="text-mute">{[f.nationality, f.passport_no && `passport ${f.passport_no}`, f.frro_ref && `FRRO ref. ${f.frro_ref}`].filter(Boolean).join(" · ") || "Only the name so far"}</p>
              {f.due && <p className={f.late ? "text-bad" : "text-mute"}>{f.sent_at ? "Departure" : "Arrival"} {f.late ? "was due" : "is due"} on the FRRO website by {fmtDateTime(f.due)}.</p>}
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="outline" onClick={async () => setError(await openPdf(`/api/form-c/${f.id}/pdf/`))}><FileText className="h-3.5 w-3.5" /> Print</Button>
                {!f.sent_at && <Button size="sm" variant="outline" onClick={() => setEdit(f)}><Pencil className="h-3.5 w-3.5" /> Change</Button>}
                {!f.sent_at && d.checked_in_at && <Button size="sm" variant="outline" onClick={() => setSending(f)}><Send className="h-3.5 w-3.5" /> Mark as sent</Button>}
                {f.sent_at && !f.departure_sent_at && d.checked_out_at && <Button size="sm" variant="outline" onClick={() => run(send(`/api/form-c/${f.id}/sent/`, "POST", { what: "departure" }))}><Send className="h-3.5 w-3.5" /> Departure sent</Button>}
                {f.sent_at && <Button size="sm" variant="ghost" onClick={() => run(send(`/api/form-c/${f.id}/sent/`, "POST", { what: "undo" }))}>Undo sent</Button>}
              </div>
            </div>
          ))}
          <ErrorNote error={error} />
        </CardBody>
      ) : <div className="h-5" />}
      {edit && <FormCDialog booking={d.id} start={edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); onDone(); }} />}
      {sending && <SentDialog f={sending} onClose={() => setSending(null)} onDone={() => { setSending(null); onDone(); }} />}
    </Card>
  );
}

type Key = Exclude<keyof FormC, "id" | "booking" | "sent_at" | "departure_sent_at" | "due" | "late" | "frro_ref">;
type Row = [key: Key, label: string, type?: "date" | "email" | "tel" | "wide", max?: number];

const PARTS: [string, Row[]][] = [
  ["Guest", [["full_name", "Name as in the passport", undefined, 150], ["nationality", "Nationality", undefined, 80], ["sex", "Sex"], ["date_of_birth", "Date of birth", "date"], ["phone_india", "Phone in India", "tel", 20], ["email", "Email", "email"], ["home_address", "Address in home country", "wide", 300]]],
  ["Passport", [["passport_no", "Passport number", undefined, 30], ["passport_place", "Issued at", undefined, 80], ["passport_issued", "Issued on", "date"], ["passport_expires", "Valid until", "date"]]],
  ["Visa or OCI card", [["visa_no", "Visa or OCI number", undefined, 30], ["visa_type", "Type", undefined, 40], ["visa_place", "Issued at", undefined, 80], ["visa_issued", "Issued on", "date"], ["visa_expires", "Valid until", "date"]]],
  ["Journey", [["arrived_india", "Arrived in India on", "date"], ["arrived_from", "Arrived here from", undefined, 120], ["previous_stay", "Previous place of stay", undefined, 150], ["purpose", "Purpose of visit", undefined, 80], ["next_destination", "Going next to", undefined, 120], ["remarks", "Remarks", undefined, 300]]],
];

function FormCDialog({ booking, start, onClose, onDone }: { booking: number; start: Draft; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState<Draft>(start);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function save() {
    setBusy(true);
    const body: Record<string, unknown> = { booking };
    for (const [, rows] of PARTS) for (const [k, , type] of rows) body[k] = type === "date" ? f[k] || null : f[k] ?? "";
    const err = await send(start.id ? `/api/form-c/${start.id}/` : "/api/form-c/", start.id ? "PATCH" : "POST", body);
    setBusy(false);
    if (err) setError(err);
    else onDone();
  }
  async function remove() {
    const err = await send(`/api/form-c/${start.id}/`, "DELETE");
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal wide title="Form C" subtitle="Only the name is needed to save. Fill the rest now or later." onClose={onClose}
      footer={<>{start.id && <Button variant="ghost" className="mr-auto text-bad" onClick={remove}>Remove form</Button>}<Button variant="outline" onClick={onClose}>Close</Button><Button disabled={busy || !f.full_name?.trim()} onClick={save}>Save</Button></>}>
      <div className="space-y-6">
        {PARTS.map(([title, rows]) => (
          <section key={title}>
            <h3 className="mb-3 text-sm font-bold text-ink">{title}</h3>
            <div className="grid gap-4 sm:grid-cols-2">
              {rows.map(([k, label, type, max]) => (
                <Field key={k} label={label} className={type === "wide" ? "sm:col-span-2" : undefined}>
                  {k === "sex" ? (
                    <Select className="w-full" value={f.sex ?? ""} onChange={(e) => setF({ ...f, sex: e.target.value })}>
                      <option value="">–</option><option value="F">Female</option><option value="M">Male</option><option value="O">Other</option>
                    </Select>
                  ) : (
                    <Input type={type === "wide" || !type ? "text" : type} maxLength={max} list={k === "purpose" ? "form-c-purposes" : undefined} value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
                  )}
                </Field>
              ))}
            </div>
          </section>
        ))}
        <datalist id="form-c-purposes">{["Tourism", "Business", "Employment", "Medical", "Student", "Conference"].map((x) => <option key={x} value={x} />)}</datalist>
        <p className="text-xs text-mute">The guest house, room dates and times of arrival and departure come from the booking.</p>
        <ErrorNote error={error} />
      </div>
    </Modal>
  );
}

function SentDialog({ f, onClose, onDone }: { f: FormC; onClose: () => void; onDone: () => void }) {
  const [ref, setRef] = useState(f.frro_ref);
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const err = await send(`/api/form-c/${f.id}/sent/`, "POST", { what: "arrival", frro_ref: ref });
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal title="Mark Form C as sent" subtitle="StayHub does not send it. Enter it on the FRRO website first; the form is then locked here." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button onClick={save}>Mark as sent</Button></>}>
      <div className="space-y-4">
        <p className="text-sm"><a href={SITE} target="_blank" rel="noreferrer" className="font-semibold text-acc">Open indianfrro.gov.in</a></p>
        <Field label="Reference from the FRRO website" hint="Optional."><Input maxLength={60} value={ref} onChange={(e) => setRef(e.target.value)} /></Field>
        <ErrorNote error={error} />
      </div>
    </Modal>
  );
}
