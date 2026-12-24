"use client";

import { ArrowLeft, CalendarRange, FileText, IndianRupee, Pencil, ReceiptText, LogIn, LogOut, UserX, XCircle } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { ApprovalBox } from "@/components/approval-box";
import { BookingFeedbackCard } from "@/components/feedback/booking-card";
import { FormCCard } from "@/components/guests/form-c";
import { PHOTO_TYPES, sendPhoto } from "@/components/guests/photos";
import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { api, openPdf } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { type BookingDetail, type Options, RATE_LABEL, STATUS_TONE, fmtDate, fmtDateTime } from "@/lib/bookings";
import { membersFrom, membersText } from "@/lib/corporate";
import { useApi } from "@/lib/useApi";
import { inr } from "@/lib/utils";

type Dialog = null | "modify" | "cancel" | "check_in" | "check_out" | "pay" | "no_show" | "members";

async function post<T>(path: string, body: unknown, method = "POST"): Promise<[T | null, string | null]> {
  try {
    return [await api<T>(path, { method, body: JSON.stringify(body) }), null];
  } catch (e) {
    return [null, e instanceof Error ? e.message : String(e)];
  }
}

export default function BookingPage() {
  const { id } = useParams<{ id: string }>();
  const b = useApi<BookingDetail>(`/api/bookings/${id}/`);
  const opts = useApi<Options>("/api/bookings/options/");
  const [dialog, setDialog] = useState<Dialog>(null);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const { me } = useAuth();
  const d = b.data;
  const close = () => setDialog(null);
  const done = () => {
    setDialog(null);
    b.reload();
  };

  if (b.error && !d) return <p className="text-sm text-bad">{b.error}</p>;
  if (!d) return <p className="text-sm text-mute">Loading…</p>;
  const can = (a: BookingDetail["actions"][number]) => d.actions.includes(a);

  return (
    <div>
      <Link href="/bookings" className="mb-3 inline-flex items-center gap-1 text-sm font-semibold text-mute hover:text-ink">
        <ArrowLeft className="h-4 w-4" /> Bookings
      </Link>
      <PageTitle title={`${d.booking_no} · ${d.guest.full_name}`} subtitle={`${d.property_name} · ${fmtDate(d.check_in)} to ${fmtDate(d.check_out)} · ${d.nights} night${d.nights > 1 ? "s" : ""}`}>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={STATUS_TONE[d.status]} className="px-3 py-1 text-sm">{d.status_name}</Badge>
          {(d.status === "CHECKED_IN" || d.status === "CHECKED_OUT" || d.status === "CONFIRMED") && me?.menu.some((m) => m.code === "FRONTDESK") && (
            <Link href={`/front-desk/${d.id}`}><Button variant="outline"><ReceiptText className="h-4 w-4" /> Folio & bill</Button></Link>
          )}
          {d.has_letter && <Button variant="outline" onClick={async () => setPdfError(await openPdf(`/api/bookings/${d.id}/letter/`))}><FileText className="h-4 w-4" /> Allotment letter</Button>}
          {can("check_in") && <Button onClick={() => setDialog("check_in")}><LogIn className="h-4 w-4" /> Check in</Button>}
          {can("check_out") && <Button onClick={() => setDialog("check_out")}><LogOut className="h-4 w-4" /> Check out</Button>}
          {can("pay") && <Button variant="outline" onClick={() => setDialog("pay")}><IndianRupee className="h-4 w-4" /> Payment</Button>}
          {can("modify") && <Button variant="outline" onClick={() => setDialog("modify")}><CalendarRange className="h-4 w-4" /> Change</Button>}
          {can("no_show") && <Button variant="outline" onClick={() => setDialog("no_show")}><UserX className="h-4 w-4" /> No-show</Button>}
          {can("cancel") && <Button variant="outline" onClick={() => setDialog("cancel")}><XCircle className="h-4 w-4" /> Cancel</Button>}
        </div>
      </PageTitle>

      {pdfError && <div className="mb-4"><ErrorNote error={pdfError} /></div>}
      {d.channel_notes.map((n) => <p key={n} className="mb-5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-700"><b>{d.source_name}:</b> {n}</p>)}

      {d.approvals.some((a) => a.status === "PENDING") && (
        <Card className="mb-5 border-amber-200 bg-amber-50/60">
          <CardHeader title="Waiting for approval" subtitle="The rooms are held until this is decided." />
          <CardBody className="space-y-3">
            {d.approvals.filter((a) => a.status === "PENDING").map((a) => <ApprovalBox key={a.id} a={a} onDone={b.reload} />)}
          </CardBody>
        </Card>
      )}

      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Stay" />
          <CardBody className="space-y-4">
            <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-3">
              <Item k="Guest category" v={d.guest_category_name} />
              <Item k="Rate" v={RATE_LABEL[d.rate_type]} />
              <Item k="Guests" v={`${d.adults} adult${d.adults > 1 ? "s" : ""}${d.children ? `, ${d.children} children` : ""}`} />
              <Item k="Booked through" v={d.source_name + (d.ota_ref ? ` (${d.ota_ref})` : "")} />
              <Item k="Meals" v={d.meal_plan_name} />
              <Item k="Bill to" v={d.account_name ? d.account_name + (d.pay_at_desk ? " (paid at the guest house)" : "") : "Guest pays"} />
              {d.govt_grade_name && <Item k="Govt grade" v={d.govt_grade_name} />}
              {d.requisition_ref && <Item k="Requisition no." v={d.requisition_ref} />}
              {d.purpose && <Item k="Purpose" v={d.purpose} />}
              <Item k="Booked by" v={d.created_by_name || "–"} />
              {d.checked_in_at && <Item k="Checked in" v={fmtDateTime(d.checked_in_at)} />}
              {d.checked_out_at && <Item k="Checked out" v={fmtDateTime(d.checked_out_at)} />}
              {d.cancel_reason_name && <Item k="Reason" v={d.cancel_reason_name + (d.cancel_note ? `: ${d.cancel_note}` : "")} />}
            </dl>
            {d.special_requests && <p className="rounded-xl bg-bg px-3 py-2 text-sm text-ink">{d.special_requests}</p>}
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line text-left text-xs uppercase tracking-wide text-mute">
                  <th className="py-2 font-semibold">Room type</th>
                  <th className="py-2 font-semibold">Room</th>
                  <th className="py-2 text-right font-semibold">Rate / night</th>
                  <th className="py-2 text-right font-semibold">After discount</th>
                </tr>
              </thead>
              <tbody>
                {d.lines.map((l) => (
                  <tr key={l.id} className="border-b border-line last:border-0">
                    <td className="py-2">{l.room_category_name}{l.sold_per_bed && <span className="text-mute"> (bed)</span>}</td>
                    <td className="py-2">{l.room_no ?? <span className="text-mute">given at check-in</span>}</td>
                    <td className="tabular py-2 text-right">{inr(Number(l.rate))}</td>
                    <td className="tabular py-2 text-right">{inr(Number(l.net_rate))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardBody>
        </Card>

        <div className="space-y-5">
          <Card>
            <CardHeader title="Bill" />
            <CardBody className="space-y-1.5 text-sm">
              <Money k="Rooms" v={d.room_amount} />
              {Number(d.discount_amount) > 0 && <Money k={`Discount ${Number(d.discount_percent)}% (${d.discount_type_name})`} v={-d.discount_amount} />}
              {Number(d.extra_amount) > 0 && <Money k="Extra adults" v={d.extra_amount} />}
              {Number(d.meal_amount) > 0 && <Money k="Meals" v={d.meal_amount} />}
              <Money k="GST" v={d.tax_amount} />
              <div className="flex justify-between border-t border-line pt-2 font-bold text-ink"><span>Total</span><span className="tabular">{inr(Number(d.total_amount))}</span></div>
              <Money k="Paid" v={d.paid_amount} />
              <div className="flex justify-between font-semibold"><span>Balance</span><span className={Number(d.balance) > 0 ? "tabular text-bad" : "tabular text-ok"}>{inr(Number(d.balance))}</span></div>
              {Number(d.commission_amount) > 0 && <p className="pt-1 text-xs text-mute">{d.source_name} keeps {inr(Number(d.commission_amount))} of this as commission.</p>}
              {Number(d.refund_amount) > 0 && (
                <p className="pt-1 text-xs text-mute">Refund {inr(Number(d.refund_amount))}: {d.refund_status === "PENDING" ? "waiting for approval" : d.refund_status.toLowerCase()}</p>
              )}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Guest" action={me?.menu.some((m) => m.code === "GUESTS") && <Link href={`/guests/${d.guest.id}`} className="text-sm font-semibold text-acc">Profile</Link>} />
            <CardBody className="space-y-1 text-sm">
              <p className="font-semibold text-ink">{d.guest.full_name}{d.guest.is_vip && <Badge tone="amber" className="ml-2">VIP</Badge>}{d.guest.blocked && <Badge tone="red" className="ml-2">Blocked</Badge>}</p>
              {d.guest.blocked && <p className="text-bad">{d.guest.blocked}</p>}
              {d.guest.staff_note && <p className="whitespace-pre-line rounded-xl bg-bg px-3 py-2 text-ink">{d.guest.staff_note}</p>}
              <p className="text-mute">{d.guest.mobile}{d.guest.email && ` · ${d.guest.email}`}</p>
              {d.guest.designation && <p className="text-mute">{d.guest.designation}</p>}
              {d.guest.city && <p className="text-mute">{d.guest.city}</p>}
              <p className="text-mute">ID: {d.guest.id_proof_no ? `${d.guest.id_proof_type_name} ${d.guest.id_proof_no}` : "not given yet"}</p>
            </CardBody>
          </Card>
          {d.status === "CHECKED_OUT" && me?.menu.some((m) => m.code === "FEEDBACK" || m.code === "FRONTDESK") && <BookingFeedbackCard booking={d.id} />}
          {d.form_c && <FormCCard key={d.id} d={d} onDone={b.reload} />}
          {(d.members.length > 0 || can("members")) && (
            <Card>
              <CardHeader title="Others in the group" subtitle={d.members.length ? `${d.members.length + 1} people with the leader` : "No names yet"} />
              <CardBody className="text-sm">
                <ol className="space-y-1">
                  {d.members.map((m, i) => <li key={i}>{m.name}{m.designation && <span className="text-mute">, {m.designation}</span>}</li>)}
                </ol>
                {can("members") && <Button size="sm" variant="outline" className={d.members.length ? "mt-3" : ""} onClick={() => setDialog("members")}><Pencil className="h-3.5 w-3.5" /> {d.members.length ? "Change names" : "Add names"}</Button>}
              </CardBody>
            </Card>
          )}
          {(d.payments.length > 0 || d.approvals.some((a) => a.status !== "PENDING")) && (
            <Card>
              <CardHeader title="History" />
              <CardBody className="space-y-2 text-sm">
                {d.payments.map((p) => (
                  <div key={p.id} className="flex justify-between gap-2">
                    <span className="text-mute">{fmtDateTime(p.created_at)} · {p.kind === "PAYMENT" ? p.mode_name : `${p.kind_name} (${p.mode_name})`}{p.reference && ` (${p.reference})`}{p.receipt_no && ` · ${p.receipt_no}`}</span>
                    <span className="tabular">{p.kind === "REFUND" || p.kind === "DEP_RET" ? "-" : ""}{inr(Number(p.amount))}</span>
                  </div>
                ))}
                {d.approvals.filter((a) => a.status !== "PENDING").map((a) => (
                  <p key={a.id} className="text-mute">
                    {a.type_name}: <span className="font-semibold text-ink">{a.status_name.toLowerCase()}</span>
                    {a.decided_by_name && ` by ${a.decided_by_name}`}{a.note && ` (${a.note})`}
                  </p>
                ))}
              </CardBody>
            </Card>
          )}
        </div>
      </div>

      {dialog && opts.data && (
        <>
          {dialog === "modify" && <ModifyDialog d={d} o={opts.data} onClose={close} onDone={done} />}
          {dialog === "cancel" && <CancelDialog d={d} o={opts.data} onClose={close} onDone={done} />}
          {dialog === "check_in" && <CheckInDialog d={d} o={opts.data} onClose={close} onDone={done} />}
          {(dialog === "check_out" || dialog === "pay") && <PayDialog d={d} o={opts.data} checkout={dialog === "check_out"} onClose={close} onDone={done} />}
          {dialog === "members" && <MembersDialog d={d} onClose={close} onDone={done} />}
          {dialog === "no_show" && <NoShowDialog d={d} onClose={close} onDone={done} />}
        </>
      )}
    </div>
  );
}

function Item({ k, v }: { k: string; v: string }) {
  return (
    <div>
      <dt className="text-xs text-mute">{k}</dt>
      <dd className="font-medium text-ink">{v}</dd>
    </div>
  );
}

function Money({ k, v }: { k: string; v: number }) {
  const n = Number(v);
  return <div className="flex justify-between text-mute"><span>{k}</span><span className="tabular text-ink">{n < 0 ? `-${inr(-n)}` : inr(n)}</span></div>;
}

type DialogProps = { d: BookingDetail; o: Options; onClose: () => void; onDone: () => void };

function ModifyDialog({ d, onClose, onDone }: DialogProps) {
  const [f, setF] = useState({ check_in: d.check_in, check_out: d.check_out, adults: d.adults, children: d.children, special_requests: d.special_requests, mobile: d.guest.mobile, email: d.guest.email });
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const [, err] = await post(`/api/bookings/${d.id}/`, {
      check_in: f.check_in, check_out: f.check_out, adults: f.adults, children: f.children,
      special_requests: f.special_requests, guest: { email: f.email, ...(f.mobile !== d.guest.mobile && { mobile: f.mobile }) }, // a booking site may send no mobile
    }, "PATCH");
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal title="Change booking" subtitle="Availability and price are worked out again. Rate type and discount stay as booked." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button onClick={save}>Save changes</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Check-in"><Input type="date" value={f.check_in} onChange={(e) => setF({ ...f, check_in: e.target.value })} /></Field>
        <Field label="Check-out"><Input type="date" value={f.check_out} onChange={(e) => setF({ ...f, check_out: e.target.value })} /></Field>
        <Field label="Adults"><Input type="number" min={1} value={f.adults} onChange={(e) => setF({ ...f, adults: Number(e.target.value) })} /></Field>
        <Field label="Children"><Input type="number" min={0} value={f.children} onChange={(e) => setF({ ...f, children: Number(e.target.value) })} /></Field>
        <Field label="Guest mobile"><Input value={f.mobile} onChange={(e) => setF({ ...f, mobile: e.target.value })} /></Field>
        <Field label="Guest email"><Input value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        <Field label="Special requests" className="sm:col-span-2"><Input value={f.special_requests} onChange={(e) => setF({ ...f, special_requests: e.target.value })} /></Field>
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}

function CancelDialog({ d, o, onClose, onDone }: DialogProps) {
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [preview, setPreview] = useState<{ refund_amount: number; refund_percent: number; paid_amount: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!reason) return;
    post<{ refund_amount: number; refund_percent: number; paid_amount: number }>(`/api/bookings/${d.id}/cancel/`, { reason, preview: true })
      .then(([r]) => setPreview(r));
  }, [reason, d.id]);
  async function save() {
    const [, err] = await post(`/api/bookings/${d.id}/cancel/`, { reason, note });
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal title="Cancel booking" subtitle="The rooms go back on sale. A refund follows the cancellation policy." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Keep booking</Button><Button disabled={!reason} onClick={save}>Cancel booking</Button></>}>
      <div className="space-y-4">
        <Field label="Reason">
          <Select className="w-full" value={reason} onChange={(e) => setReason(e.target.value)}>
            <option value="">Choose</option>
            {o.cancellation_reasons.filter((r) => r.code !== "NOSHOW").map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </Select>
        </Field>
        <Field label="Note"><Input value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        {preview && (
          <p className="rounded-xl bg-bg px-3 py-2 text-sm">
            Paid {inr(Number(preview.paid_amount))}. Refund {inr(Number(preview.refund_amount))} ({preview.refund_percent}%).
            {Number(preview.refund_amount) > 0 && " If this is above your refund limit, it waits for approval."}
          </p>
        )}
        <ErrorNote error={error} />
      </div>
    </Modal>
  );
}

function CheckInDialog({ d, o, onClose, onDone }: DialogProps) {
  const rooms = useApi<{ id: number; room_no: string; category: number; status_name: string | null; is_active: boolean }[]>(`/api/properties/${d.property}/rooms/`);
  const [idType, setIdType] = useState(d.guest.id_proof_type ? String(d.guest.id_proof_type) : "");
  const [idNo, setIdNo] = useState(d.guest.id_proof_no);
  const [pick, setPick] = useState<Record<number, string>>({});
  const [photo, setPhoto] = useState<File | null>(null);
  const [photoError, setPhotoError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function save() {
    setBusy(true);
    const [, err] = await post(`/api/bookings/${d.id}/check_in/`, { id_proof_type: Number(idType) || null, id_proof_no: idNo, assignments: pick });
    // The guest is in before the photo is sent, so a bad photo or a slow line never holds up a check-in.
    const bad = !err && photo ? await sendPhoto(d.guest.id, photo) : null;
    setBusy(false);
    if (err) setError(err);
    else if (bad) setPhotoError(bad);
    else onDone();
  }
  if (photoError) {
    return (
      <Modal title="Checked in, but the photo was not saved" subtitle="You can add it later on the guest's profile." onClose={onDone} footer={<Button onClick={onDone}>Close</Button>}>
        <ErrorNote error={photoError} />
      </Modal>
    );
  }
  // Housekeeping must have cleaned the room: dirty, occupied, out of order and blocked rooms are not offered.
  const usable = (rooms.data ?? []).filter((r) => r.is_active && !["Occupied", "Out of order", "Blocked", "Vacant dirty"].includes(r.status_name ?? ""));
  return (
    <Modal title="Check in" subtitle="Leave a room on Auto and the first inspected (or else clean) room of that type is given. Dirty rooms are not offered." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={busy} onClick={save}><LogIn className="h-4 w-4" /> Check in</Button></>}>
      <div className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="ID proof">
            <Select className="w-full" value={idType} onChange={(e) => setIdType(e.target.value)}>
              <option value="">–</option>
              {o.id_proof_types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </Select>
          </Field>
          <Field label="ID number"><Input value={idNo} onChange={(e) => setIdNo(e.target.value)} /></Field>
          {d.form_c && (
            <Field label="Photo of the ID (optional)" className="sm:col-span-2" hint="For Aadhaar, use a copy with the first 8 digits hidden.">
              <Input type="file" accept={PHOTO_TYPES} className="py-1.5" onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} />
            </Field>
          )}
        </div>
        {(d.guest.blocked || d.guest.is_vip || d.guest.staff_note) && (
          <p className="whitespace-pre-line rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-800">{[d.guest.is_vip && "VIP guest.", d.guest.blocked && `On the block list: ${d.guest.blocked}.`, d.guest.staff_note].filter(Boolean).join(" ")}</p>
        )}
        {d.form_c?.foreign && !d.form_c.forms.length && <p className="rounded-xl bg-blue-50 px-3 py-2 text-sm text-blue-800">Foreign guest: you can fill Form C on this booking after check-in. It does not hold up the check-in.</p>}
        {d.lines.map((l, i) => (
          <Field key={l.id} label={`Room ${i + 1}: ${l.room_category_name}`}>
            <Select className="w-full" value={pick[l.id] ?? ""} onChange={(e) => setPick({ ...pick, [l.id]: e.target.value })}>
              <option value="">Auto</option>
              {usable.filter((r) => r.category === l.room_category).map((r) => <option key={r.id} value={r.id}>{r.room_no} ({r.status_name ?? "–"})</option>)}
            </Select>
          </Field>
        ))}
        <ErrorNote error={error} />
      </div>
    </Modal>
  );
}

function PayDialog({ d, o, checkout, onClose, onDone }: DialogProps & { checkout: boolean }) {
  const due = Math.max(0, Number(d.balance));
  const [amount, setAmount] = useState(due && !(checkout && d.account_name && !d.pay_at_desk) ? String(due) : "");
  const [mode, setMode] = useState("");
  const [reference, setReference] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const payment = Number(amount) > 0 ? { amount, mode: Number(mode), reference } : null;
    const [, err] = checkout
      ? await post(`/api/bookings/${d.id}/check_out/`, { payment })
      : await post(`/api/bookings/${d.id}/payments/`, payment);
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal title={checkout ? "Check out" : "Record payment"} onClose={onClose}
      subtitle={`Balance ${inr(due)}${checkout && d.account_name && !d.pay_at_desk ? `. Anything unpaid is billed to ${d.account_name}.` : ""}`}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={Number(amount) > 0 ? !mode : !checkout} onClick={save}>{checkout ? "Check out" : "Save payment"}</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Amount (₹)"><Input type="number" min={0} value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
        <Field label="Paid by">
          <Select className="w-full" value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="">Choose</option>
            {o.payment_modes.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </Select>
        </Field>
        <Field label="Reference" className="sm:col-span-2"><Input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="UPI / card / cheque no." /></Field>
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}

function MembersDialog({ d, onClose, onDone }: Omit<DialogProps, "o">) {
  const [text, setText] = useState(membersText(d.members));
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const [, err] = await post(`/api/bookings/${d.id}/members/`, { members: membersFrom(text) });
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal title="Others in the group" subtitle={`${d.guest.full_name} is the leader. The booking is for ${d.adults + d.children} people.`} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button onClick={save}>Save names</Button></>}>
      <Field label="One person per line" hint="Name, then a comma and the designation if there is one."><Textarea className="min-h-40" value={text} onChange={(e) => setText(e.target.value)} /></Field>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}

function NoShowDialog({ d, onClose, onDone }: Omit<DialogProps, "o">) {
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const [, err] = await post(`/api/bookings/${d.id}/no_show/`, {});
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal title="Mark as no-show" subtitle={`The guest did not arrive on ${fmtDate(d.check_in)}. The rooms go back on sale; no refund is made.`} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button onClick={save}>Mark no-show</Button></>}>
      <ErrorNote error={error} />
    </Modal>
  );
}
