"use client";

import { ArrowLeft, Ban, FileText, Globe, IndianRupee, LogOut, Plus, Printer, Receipt, RotateCcw, ShieldCheck, Undo2, X } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { api, openPdf } from "@/lib/api";
import { type Charge, type Folio, KIND_TONE } from "@/lib/billing";
import { RATE_LABEL, STATUS_TONE, fmtDate, fmtDateTime } from "@/lib/bookings";
import { useApi } from "@/lib/useApi";
import { cn, inr2 } from "@/lib/utils";

type Dialog = null | "charge" | "pay" | "deposit" | "refund" | "return_deposit" | "gateway" | "check_out" | "cancel_invoice" | { void: Charge };

async function post<T>(path: string, body: unknown): Promise<[T | null, string | null]> {
  try {
    return [await api<T>(path, { method: "POST", body: JSON.stringify(body) }), null];
  } catch (e) {
    return [null, e instanceof Error ? e.message : String(e)];
  }
}

/** The guest folio: the running bill of one stay. */
export default function FolioPage() {
  const { id } = useParams<{ id: string }>();
  const f = useApi<Folio>(`/api/folios/${id}/`);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const d = f.data;
  const close = () => setDialog(null);
  const done = () => {
    setDialog(null);
    f.reload();
  };
  const pdf = async (path: string) => setPdfError(await openPdf(path));

  if (f.error && !d) return <p className="text-sm text-bad">{f.error}</p>;
  if (!d) return <p className="text-sm text-mute">Loading…</p>;
  const can = (a: Folio["actions"][number]) => d.actions.includes(a);
  const t = d.totals;
  const inv = d.invoices.find((i) => i.doc_type === "INV" && i.status === "ISSUED");
  const editable = can("add_charge");
  const days = [...new Set(d.charges.map((c) => c.date))];

  return (
    <div>
      <Link href="/front-desk" className="mb-3 inline-flex items-center gap-1 text-sm font-semibold text-mute hover:text-ink">
        <ArrowLeft className="h-4 w-4" /> Front desk
      </Link>
      <PageTitle title={`Folio · ${d.guest.full_name}`}
        subtitle={`${d.booking_no} · ${d.property_name} · ${d.rooms ? `Room ${d.rooms} · ` : ""}${fmtDate(d.check_in)} to ${fmtDate(d.check_out)}`}>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={STATUS_TONE[d.status]} className="px-3 py-1 text-sm">{d.status_name}</Badge>
          {can("add_charge") && <Button variant="outline" onClick={() => setDialog("charge")}><Plus className="h-4 w-4" /> Add charge</Button>}
          {can("pay") && <Button variant="outline" onClick={() => setDialog("pay")}><IndianRupee className="h-4 w-4" /> Take payment</Button>}
          {can("gateway") && <Button variant="outline" onClick={() => setDialog("gateway")}><Globe className="h-4 w-4" /> Online payment</Button>}
          {can("deposit") && <Button variant="outline" onClick={() => setDialog("deposit")}><ShieldCheck className="h-4 w-4" /> Deposit</Button>}
          {can("return_deposit") && <Button variant="outline" onClick={() => setDialog("return_deposit")}><Undo2 className="h-4 w-4" /> Return deposit</Button>}
          {can("refund") && <Button variant="outline" onClick={() => setDialog("refund")}><RotateCcw className="h-4 w-4" /> Refund</Button>}
          {can("invoice") && <Button onClick={async () => { const [, e] = await post(`/api/folios/${d.id}/invoice/`, {}); setPdfError(e); f.reload(); }}><FileText className="h-4 w-4" /> Make invoice</Button>}
          {inv && <Button onClick={() => pdf(`/api/invoices/${inv.id}/pdf/`)}><Printer className="h-4 w-4" /> Print invoice</Button>}
          {can("check_out") && <Button onClick={() => setDialog("check_out")}><LogOut className="h-4 w-4" /> Check out</Button>}
        </div>
      </PageTitle>
      <div className="mb-4 space-y-2">
        <ErrorNote error={pdfError} />
        {d.refund_pending && <p className="rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-800">A refund is waiting for approval (Approvals screen).</p>}
        {d.gateway_orders.filter((o) => o.status === "CREATED").map((o) => (
          <GatewayPending key={o.id} o={o} canFinish={d.actions.some((a) => a !== "cancel_invoice")} onDone={done} />
        ))}
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="overflow-hidden lg:col-span-2">
          <CardHeader title="Charges" subtitle={`${d.guest_category_name} · ${RATE_LABEL[d.rate_type]} · ${d.adults} adult${d.adults > 1 ? "s" : ""}${d.children ? `, ${d.children} children` : ""}. GST comes from the tax masters.`} />
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-y border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                  <th className="px-5 py-2.5 font-semibold">Date</th>
                  <th className="px-3 py-2.5 font-semibold">Description</th>
                  <th className="px-3 py-2.5 text-right font-semibold">Qty × rate</th>
                  <th className="px-3 py-2.5 text-right font-semibold">Taxable</th>
                  <th className="px-3 py-2.5 text-right font-semibold">GST</th>
                  <th className="px-5 py-2.5 text-right font-semibold">Total</th>
                  {editable && <th className="w-8" />}
                </tr>
              </thead>
              <tbody>
                {days.map((day) => d.charges.filter((c) => c.date === day).map((c, i) => (
                  <tr key={c.id} className={cn("border-b border-line last:border-0", c.is_void && "text-mute line-through")}>
                    <td className="whitespace-nowrap px-5 py-2.5 text-mute">{i === 0 ? fmtDate(day) : ""}</td>
                    <td className="px-3 py-2.5">
                      <span className={c.is_void ? "" : "text-ink"}>{c.description}</span>
                      <span className="block text-xs text-mute no-underline">
                        {c.charge_head_name}{c.sac && ` · SAC ${c.sac}`}{c.source === "DESK" && c.posted_by_name && ` · ${c.posted_by_name}`}
                        {c.is_void && ` · removed: ${c.void_reason}`}
                      </span>
                    </td>
                    <td className="tabular whitespace-nowrap px-3 py-2.5 text-right text-mute">{Number(c.quantity)} × {inr2(c.rate)}</td>
                    <td className="tabular px-3 py-2.5 text-right">{inr2(c.amount)}</td>
                    <td className="tabular whitespace-nowrap px-3 py-2.5 text-right">{inr2(c.tax_amount)}<span className="block text-xs text-mute">{Number(c.cgst_percent) + Number(c.sgst_percent)}%</span></td>
                    <td className="tabular px-5 py-2.5 text-right font-semibold">{inr2(c.total)}</td>
                    {editable && (
                      <td className="pr-3">
                        {!c.is_void && !c.invoice && c.source !== "REST" && (
                          <button title="Remove this charge" className="rounded-lg p-1 text-mute hover:bg-red-50 hover:text-bad" onClick={() => setDialog({ void: c })}>
                            <X className="h-4 w-4" />
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                )))}
                {!d.charges.length && <tr><td colSpan={7} className="px-5 py-8 text-center text-mute">Room nights go on the folio at check-in.</td></tr>}
              </tbody>
            </table>
          </div>
        </Card>

        <div className="space-y-5">
          <Card>
            <CardHeader title="Bill" subtitle={inv ? `Invoice ${inv.number}` : d.status === "CHECKED_IN" ? "Running total; the invoice is made at check-out." : undefined} />
            <CardBody className="space-y-1.5 text-sm">
              <Row k="Taxable value" v={t.taxable} />
              <Row k="CGST" v={t.cgst} />
              <Row k="SGST" v={t.sgst} />
              <div className="flex justify-between border-t border-line pt-2 font-bold text-ink"><span>Total</span><span className="tabular">{inr2(t.bill_total)}</span></div>
              <Row k="Paid" v={t.paid} />
              <div className="flex justify-between font-semibold">
                <span>{Number(t.balance) < 0 ? "Paid over the bill" : "Balance"}</span>
                <span className={cn("tabular", Number(t.balance) > 0.99 ? "text-bad" : "text-ok")}>{inr2(Math.abs(Number(t.balance)))}</span>
              </div>
              {Number(t.deposit_held) > 0 && (
                <p className="mt-2 rounded-xl bg-acc-soft px-3 py-2 text-xs text-acc">Security deposit held: <b>{inr2(t.deposit_held)}</b>. At check-out it pays the balance and the rest goes back.</p>
              )}
              {d.account_outstanding !== null && (
                <p className="mt-2 rounded-xl bg-bg px-3 py-2 text-xs text-mute">
                  Billed to <b className="text-ink">{d.account_name}</b>{d.pay_at_desk && ", to be paid here before check-out"}. It owes {inr2(d.account_outstanding)} on earlier bills
                  {Number(d.credit_limit) > 0 ? ` (credit limit ${inr2(d.credit_limit ?? 0)})` : ""}.
                </p>
              )}
            </CardBody>
          </Card>

          {d.invoices.length > 0 && (
            <Card>
              <CardHeader title="Invoices" />
              <CardBody className="space-y-2 text-sm">
                {d.invoices.map((i) => (
                  <div key={i.id} className="flex items-center justify-between gap-2">
                    <div>
                      <button className="font-semibold text-acc hover:underline" onClick={() => pdf(`/api/invoices/${i.id}/pdf/`)}>{i.number}</button>
                      <span className="block text-xs text-mute">
                        {i.doc_type_name} · {fmtDate(i.date)} · {i.bill_to === "account" ? i.buyer_name : "guest"}
                        {i.status === "CANCELLED" && ` · cancelled (${i.cancel_reason})`}
                      </span>
                    </div>
                    <span className={cn("tabular", i.status === "CANCELLED" && "text-mute line-through")}>{inr2(i.total_amount)}</span>
                  </div>
                ))}
                {can("cancel_invoice") && (
                  <Button size="sm" variant="outline" className="mt-1" onClick={() => setDialog("cancel_invoice")}><Ban className="h-4 w-4" /> Cancel invoice</Button>
                )}
              </CardBody>
            </Card>
          )}

          <Card>
            <CardHeader title="Payments and deposits" />
            <CardBody className="space-y-2.5 text-sm">
              {d.payments.map((p) => (
                <div key={p.id} className="flex items-start justify-between gap-2">
                  <div>
                    <span className="flex items-center gap-1.5">
                      <Badge tone={KIND_TONE[p.kind]}>{p.kind_name}</Badge>
                      <span className="text-ink">{p.mode_name}</span>
                    </span>
                    <span className="block pt-0.5 text-xs text-mute">
                      {fmtDateTime(p.created_at)}{p.reference && ` · ${p.reference}`}{p.received_by_name && ` · ${p.received_by_name}`}
                    </span>
                    {p.receipt_no && (
                      <button className="inline-flex items-center gap-1 text-xs font-semibold text-acc hover:underline" onClick={() => pdf(`/api/payments/${p.id}/receipt/`)}>
                        <Receipt className="h-3 w-3" /> {p.receipt_no}
                      </button>
                    )}
                  </div>
                  <span className={cn("tabular", Number(p.signed_amount) < 0 && "text-bad")}>{inr2(p.signed_amount)}</span>
                </div>
              ))}
              {!d.payments.length && <p className="text-mute">Nothing paid yet.</p>}
            </CardBody>
          </Card>
        </div>
      </div>

      {dialog === "charge" && <ChargeDialog d={d} onClose={close} onDone={done} />}
      {(dialog === "pay" || dialog === "deposit") && <PayDialog d={d} deposit={dialog === "deposit"} onClose={close} onDone={done} />}
      {dialog === "refund" && <RefundDialog d={d} onClose={close} onDone={done} />}
      {dialog === "return_deposit" && <ReturnDepositDialog d={d} onClose={close} onDone={done} />}
      {dialog === "gateway" && <GatewayDialog d={d} onClose={close} onDone={done} />}
      {dialog === "check_out" && <CheckOutDialog d={d} onClose={close} onDone={done} />}
      {dialog === "cancel_invoice" && inv && <CancelInvoiceDialog id={inv.id} number={inv.number} onClose={close} onDone={done} />}
      {dialog && typeof dialog === "object" && <VoidDialog d={d} c={dialog.void} onClose={close} onDone={done} />}
    </div>
  );
}

function Row({ k, v }: { k: string; v: number | string }) {
  return <div className="flex justify-between text-mute"><span>{k}</span><span className="tabular text-ink">{inr2(v)}</span></div>;
}

type DialogProps = { d: Folio; onClose: () => void; onDone: () => void };

function useSave(path: string, onDone: () => void) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function save(body: unknown) {
    setBusy(true);
    const [, err] = await post(path, body);
    setBusy(false);
    if (err) setError(err);
    else onDone();
  }
  return { error, busy, save };
}

function ModePicker({ d, mode, setMode, reference, setReference }: { d: Folio; mode: string; setMode: (v: string) => void; reference: string; setReference: (v: string) => void }) {
  const m = d.payment_modes.find((x) => String(x.id) === mode);
  return (
    <>
      <Field label="Paid by">
        <Select className="w-full" value={mode} onChange={(e) => setMode(e.target.value)}>
          <option value="">Choose</option>
          {d.payment_modes.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </Select>
      </Field>
      <Field label={m?.needs_reference ? "Reference (needed)" : "Reference"}>
        <Input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="UPI / card / cheque no." />
      </Field>
    </>
  );
}

function ChargeDialog({ d, onClose, onDone }: DialogProps) {
  const [head, setHead] = useState("");
  const [desc, setDesc] = useState("");
  const [qty, setQty] = useState("1");
  const [rate, setRate] = useState("");
  const s = useSave(`/api/folios/${d.id}/charges/`, onDone);
  return (
    <Modal title="Add a charge" subtitle="Food, laundry, taxi and so on. GST is added from the charge head's tax rule." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!head || !rate || s.busy} onClick={() => s.save({ charge_head: Number(head), description: desc, quantity: qty, rate })}>Add charge</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Charge head">
          <Select className="w-full" value={head} onChange={(e) => setHead(e.target.value)}>
            <option value="">Choose</option>
            {d.charge_heads.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
          </Select>
        </Field>
        <Field label="Description" hint="Shown on the invoice"><Input value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="e.g. Dinner, 2 thalis" /></Field>
        <Field label="Quantity"><Input type="number" min={0} step="any" value={qty} onChange={(e) => setQty(e.target.value)} /></Field>
        <Field label="Rate before GST (₹)"><Input type="number" min={0} step="any" value={rate} onChange={(e) => setRate(e.target.value)} /></Field>
      </div>
      <div className="mt-4"><ErrorNote error={s.error} /></div>
    </Modal>
  );
}

function VoidDialog({ d, c, onClose, onDone }: DialogProps & { c: Charge }) {
  const [reason, setReason] = useState("");
  const s = useSave(`/api/folios/${d.id}/void/`, onDone);
  return (
    <Modal title="Remove charge" subtitle={`${c.description}, ${inr2(c.total)}. It stays on the folio, struck through, with your reason.`} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Keep it</Button><Button disabled={!reason || s.busy} onClick={() => s.save({ charge: c.id, reason })}>Remove</Button></>}>
      <Field label="Why"><Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Posted twice" /></Field>
      <div className="mt-4"><ErrorNote error={s.error} /></div>
    </Modal>
  );
}

function PayDialog({ d, deposit, onClose, onDone }: DialogProps & { deposit: boolean }) {
  const due = Math.max(0, Number(d.totals.balance));
  const [amount, setAmount] = useState(deposit ? "" : due ? due.toFixed(2) : "");
  const [mode, setMode] = useState("");
  const [reference, setReference] = useState("");
  const s = useSave(`/api/folios/${d.id}/pay/`, onDone);
  return (
    <Modal title={deposit ? "Take a security deposit" : "Take payment"} onClose={onClose}
      subtitle={deposit ? "Refundable. It is not counted towards the bill until check-out." : `Balance ${inr2(due)}. A receipt number is given.`}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!Number(amount) || !mode || s.busy} onClick={() => s.save({ kind: deposit ? "DEPOSIT" : "PAYMENT", amount, mode: Number(mode), reference })}>Save</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Amount (₹)"><Input type="number" min={0} step="any" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
        <ModePicker d={d} mode={mode} setMode={setMode} reference={reference} setReference={setReference} />
      </div>
      <div className="mt-4"><ErrorNote error={s.error} /></div>
    </Modal>
  );
}

function RefundDialog({ d, onClose, onDone }: DialogProps) {
  const over = Math.max(0, -Number(d.totals.balance));
  const [amount, setAmount] = useState(over.toFixed(2));
  const [mode, setMode] = useState("");
  const [reason, setReason] = useState("");
  const s = useSave(`/api/folios/${d.id}/refund/`, onDone);
  return (
    <Modal title="Refund" subtitle={`${inr2(over)} has been paid over the bill. Above your refund limit it waits for approval.`} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!Number(amount) || !mode || !reason || s.busy} onClick={() => s.save({ amount, mode: Number(mode), reason })}>Refund</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Amount (₹)"><Input type="number" min={0} step="any" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
        <Field label="Paid back by">
          <Select className="w-full" value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="">Choose</option>
            {d.payment_modes.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </Select>
        </Field>
        <Field label="Why" className="sm:col-span-2"><Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Paid twice by UPI" /></Field>
      </div>
      <div className="mt-4"><ErrorNote error={s.error} /></div>
    </Modal>
  );
}

function ReturnDepositDialog({ d, onClose, onDone }: DialogProps) {
  const s = useSave(`/api/folios/${d.id}/return_deposit/`, onDone);
  const bal = Math.max(0, Number(d.totals.balance));
  return (
    <Modal title="Security deposit" subtitle={`${inr2(d.totals.deposit_held)} held. Balance on the bill ${inr2(bal)}.`} onClose={onClose}
      footer={<>
        <Button variant="outline" onClick={onClose}>Close</Button>
        <Button variant="outline" disabled={s.busy} onClick={() => s.save({ adjust: false })}>Give it all back</Button>
        {bal > 0 && <Button disabled={s.busy} onClick={() => s.save({ adjust: true })}>Use it for the bill</Button>}
      </>}>
      <p className="text-sm text-mute">&quot;Use it for the bill&quot; pays the balance from the deposit and gives back the rest. A voucher number is given for money returned.</p>
      <div className="mt-4"><ErrorNote error={s.error} /></div>
    </Modal>
  );
}

function GatewayDialog({ d, onClose, onDone }: DialogProps) {
  const [amount, setAmount] = useState(Math.max(0, Number(d.totals.balance)).toFixed(2));
  const [error, setError] = useState<string | null>(null);
  const [order, setOrder] = useState<Folio["started_order"] | null>(null);
  async function start() {
    const [r, err] = await post<Folio>(`/api/folios/${d.id}/gateway/`, { amount });
    if (err) setError(err);
    else setOrder(r?.started_order ?? null);
  }
  return (
    <Modal title="Online payment" subtitle={d.gateway ? `Through ${d.gateway.name} (${d.gateway.provider}, ${d.gateway.mode === "central" ? "central account" : "this guest house's account"}).` : ""} onClose={order ? onDone : onClose}
      footer={order ? <Button onClick={onDone}>Done</Button> : <><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!Number(amount)} onClick={start}>Start payment</Button></>}>
      {order ? (
        <div className="space-y-2 text-sm">
          <p>Order <b>{order.order_ref}</b> for <b>{inr2(order.amount)}</b> is waiting for payment.</p>
          <p className="rounded-xl bg-amber-50 px-3 py-2 text-amber-800">{order.note}</p>
        </div>
      ) : (
        <Field label="Amount (₹)"><Input type="number" min={0} step="any" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
      )}
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}

function GatewayPending({ o, canFinish, onDone }: { o: Folio["gateway_orders"][number]; canFinish: boolean; onDone: () => void }) {
  const [txn, setTxn] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function finish(paid: boolean) {
    const [, err] = await post(`/api/gateway-orders/${o.id}/finish/`, { paid, gateway_txn: txn });
    if (err) setError(err);
    else onDone();
  }
  return (
    <Card className="border-amber-200 bg-amber-50/60 p-4">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <Globe className="h-4 w-4 text-amber-700" />
        <span>Online order <b>{o.order_ref}</b> for <b>{inr2(o.amount)}</b> through {o.gateway_name} is waiting for payment.</span>
        {canFinish && (
          <span className="ml-auto flex flex-wrap items-center gap-2">
            <Input className="h-9 w-48" placeholder="Gateway transaction id" value={txn} onChange={(e) => setTxn(e.target.value)} />
            <Button size="sm" onClick={() => finish(true)}>Mark paid</Button>
            <Button size="sm" variant="outline" onClick={() => finish(false)}>Failed</Button>
          </span>
        )}
      </div>
      {error && <div className="mt-2"><ErrorNote error={error} /></div>}
    </Card>
  );
}

function CheckOutDialog({ d, onClose, onDone }: DialogProps) {
  const bal = Number(d.totals.balance);
  const held = Number(d.totals.deposit_held);
  const left = Math.max(0, bal - held);
  const [amount, setAmount] = useState(left && (!d.account || d.pay_at_desk) ? left.toFixed(2) : "");
  const [mode, setMode] = useState("");
  const [reference, setReference] = useState("");
  const [deposit, setDeposit] = useState("adjust");
  const s = useSave(`/api/bookings/${d.id}/check_out/`, onDone);
  const payment = Number(amount) > 0 ? { amount, mode: Number(mode), reference } : null;
  return (
    <Modal title="Check out" onClose={onClose}
      subtitle={`Bill ${inr2(d.totals.bill_total)}, paid ${inr2(d.totals.paid)}, balance ${inr2(Math.max(0, bal))}. The tax invoice is made now.`}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={s.busy || (!!payment && !mode)} onClick={() => s.save({ payment, deposit })}><LogOut className="h-4 w-4" /> Check out</Button></>}>
      <div className="space-y-4">
        {held > 0 && (
          <Field label={`Security deposit ${inr2(held)}`}>
            <Select className="w-full" value={deposit} onChange={(e) => setDeposit(e.target.value)}>
              <option value="adjust">Use it for the bill, give back the rest</option>
              <option value="return">Give it all back</option>
            </Select>
          </Field>
        )}
        {d.account && left > 0 && (
          <p className="rounded-xl bg-bg px-3 py-2 text-sm">
            {d.pay_at_desk ? <>The bill is in the name of <b>{d.account_name}</b> and must be paid now.</> : <>Anything not paid now is billed to <b>{d.account_name}</b>.</>}
          </p>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Collect now (₹)"><Input type="number" min={0} step="any" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
          <ModePicker d={d} mode={mode} setMode={setMode} reference={reference} setReference={setReference} />
        </div>
        <ErrorNote error={s.error} />
      </div>
    </Modal>
  );
}

function CancelInvoiceDialog({ id, number, onClose, onDone }: { id: number; number: string; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const s = useSave(`/api/invoices/${id}/cancel/`, onDone);
  return (
    <Modal title={`Cancel invoice ${number}`} subtitle="A credit note is made for it. The charges go back on the folio so a correct invoice can be made." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Keep it</Button><Button disabled={!reason || s.busy} onClick={() => s.save({ reason })}><Ban className="h-4 w-4" /> Cancel invoice</Button></>}>
      <Field label="Why"><Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Department GSTIN was wrong" /></Field>
      <div className="mt-4"><ErrorNote error={s.error} /></div>
    </Modal>
  );
}
