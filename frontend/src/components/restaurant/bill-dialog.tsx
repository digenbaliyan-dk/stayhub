"use client";

import { Plus, X } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { type OrderDetail, type ROptions, call } from "@/lib/restaurant";
import { cn, inr2 } from "@/lib/utils";

type How = "pay" | "to_room" | "on_plan";
type Pay = { mode: string; amount: string; reference: string };

/** Close an order: take payment and make a GST bill, add it to a room bill, or cover it by a meal plan. */
export function BillDialog({ o, d, onClose, onDone }: { o: ROptions; d: OrderDetail; onClose: () => void; onDone: (r: OrderDetail) => void }) {
  const fixed = d.kind === "ROOM";
  const [how, setHow] = useState<How>(fixed ? (d.meal_plan ? "on_plan" : "to_room") : "pay");
  const [guest, setGuest] = useState(fixed ? `${d.booking}:${d.room}` : "");
  const cash = String(o.payment_modes.find((m) => m.code === "CASH")?.id ?? o.payment_modes[0]?.id ?? "");
  const [pays, setPays] = useState<Pay[]>([{ mode: cash, amount: String(d.amounts.total), reference: "" }]);
  const [business, setBusiness] = useState(false);
  const [buyer, setBuyer] = useState(d.customer_name);
  const [gstin, setGstin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const g = o.in_house.find((x) => `${x.booking}:${x.room}` === guest);
  const plan = fixed ? d.meal_plan : g?.meal_plan;
  const total = Number(d.amounts.total);
  const left = total - pays.reduce((s, p) => s + Number(p.amount || 0), 0);
  const set = (i: number, v: Partial<Pay>) => setPays(pays.map((p, n) => (n === i ? { ...p, ...v } : p)));
  const needsRef = (p: Pay) => o.payment_modes.find((m) => String(m.id) === p.mode)?.needs_reference;
  const ready = how === "pay" ? Math.abs(left) <= 0.99 && pays.every((p) => Number(p.amount) > 0 && (!needsRef(p) || p.reference.trim())) : how === "to_room" ? !!guest : !!guest && !!plan;

  async function save() {
    setBusy(true);
    const [booking, room] = guest.split(":").map(Number);
    const body = how === "pay"
      ? { payments: pays.map((p) => ({ ...p, mode: Number(p.mode) })), buyer_name: business ? buyer : "", buyer_gstin: business ? gstin : "" }
      : { booking, room };
    const [r, err] = await call<OrderDetail>(`/api/restaurant/orders/${d.id}/${how}/`, "POST", body);
    setBusy(false);
    if (err || !r) setError(err);
    else onDone(r);
  }

  const options: [How, string][] = [["pay", "Take payment"], ["to_room", "Add to room bill"], ["on_plan", "On meal plan"]];
  return (
    <Modal title={`${d.place}: ${inr2(total)}`} subtitle={`${d.order_no} · GST included`} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!ready || busy} onClick={save}>{how === "pay" ? "Make bill" : how === "to_room" ? "Add to room bill" : "Close, nothing to pay"}</Button></>}>
      <div className="space-y-4">
        <div className="grid grid-cols-3 gap-1 rounded-xl bg-bg p-1" role="group" aria-label="How to close the order">
          {options.map(([k, label]) => (
            <button key={k} onClick={() => { setHow(k); setError(null); }} aria-pressed={how === k}
              className={cn("rounded-lg px-2 py-2 text-sm font-semibold transition", how === k ? "bg-card text-acc shadow-sm" : "text-mute hover:text-ink")}>{label}</button>
          ))}
        </div>

        {how === "pay" && (
          <>
            {pays.map((p, i) => (
              <div key={i} className="flex flex-wrap items-end gap-2">
                <Field label="Paid by" className="min-w-32 flex-1">
                  <Select className="w-full" value={p.mode} onChange={(e) => set(i, { mode: e.target.value })}>
                    {o.payment_modes.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                  </Select>
                </Field>
                <Field label="Amount (₹)" className="w-28"><Input type="number" min={0} step="0.01" value={p.amount} onChange={(e) => set(i, { amount: e.target.value })} /></Field>
                {needsRef(p) && <Field label="Reference no." className="min-w-32 flex-1"><Input value={p.reference} onChange={(e) => set(i, { reference: e.target.value })} /></Field>}
                {pays.length > 1 && <Button variant="ghost" size="icon" aria-label="Remove this payment" onClick={() => setPays(pays.filter((_, n) => n !== i))}><X className="h-4 w-4" /></Button>}
              </div>
            ))}
            <div className="flex items-center justify-between text-sm">
              <button className="inline-flex items-center gap-1 font-semibold text-acc" onClick={() => setPays([...pays, { mode: cash, amount: left > 0 ? left.toFixed(2) : "", reference: "" }])}><Plus className="h-4 w-4" /> Split payment</button>
              {Math.abs(left) > 0.99 && <span className="font-semibold text-bad">{left > 0 ? `${inr2(left)} still to pay` : `${inr2(-left)} too much`}</span>}
            </div>
            <label className="flex items-center gap-2 text-sm text-ink"><input type="checkbox" className="h-4 w-4 accent-[var(--acc)]" checked={business} onChange={(e) => setBusiness(e.target.checked)} /> Business bill with GSTIN</label>
            {business && (
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Business name"><Input value={buyer} onChange={(e) => setBuyer(e.target.value)} /></Field>
                <Field label="GSTIN"><Input value={gstin} maxLength={15} onChange={(e) => setGstin(e.target.value.toUpperCase())} /></Field>
              </div>
            )}
          </>
        )}

        {how !== "pay" && (
          fixed ? <p className="text-sm text-ink">Room {d.room_no} · {d.guest_name}</p> : (
            <Field label="Guest's room">
              <Select className="w-full" value={guest} onChange={(e) => setGuest(e.target.value)}>
                <option value="">{o.in_house.length ? "Choose the room" : "No guests in house"}</option>
                {o.in_house.map((x) => <option key={`${x.booking}:${x.room}`} value={`${x.booking}:${x.room}`}>{x.room_no} · {x.guest_name}</option>)}
              </Select>
            </Field>
          )
        )}
        {how === "to_room" && guest && plan && <p className="rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-700">This guest has a meal plan: {plan}. Meals in the plan are already on their bill.</p>}
        {how === "to_room" && <p className="text-sm text-mute">The guest pays at check-out. It goes on their GST invoice.</p>}
        {how === "on_plan" && guest && (plan
          ? <p className="text-sm text-mute">Meal plan: {plan}{g?.meals_included && ` (${g.meals_included})`}. Use this only for meals in the plan; charge extras to the room.</p>
          : <p className="text-sm text-bad">This guest has no meal plan.</p>)}
        <ErrorNote error={error} />
      </div>
    </Modal>
  );
}
