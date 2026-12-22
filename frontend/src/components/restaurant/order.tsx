"use client";

import { ArrowLeft, ChefHat, Minus, Plus, Printer, Search, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { openPdf } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtTime } from "@/lib/housekeeping";
import { KOT_TONE, type MenuRow, type OrderDetail, type ROptions, call } from "@/lib/restaurant";
import { useApi } from "@/lib/useApi";
import { cn, inr, inr2 } from "@/lib/utils";

import { BillDialog } from "./bill-dialog";
import { ReasonDialog, type Say, VegMark } from "./common";
import type { Target } from "./floor";

type Cart = Record<number, { quantity: number; note: string }>;

/** One order: the menu on the left, what is already in the kitchen and what is about to go on the right. */
export function OrderScreen({ o, property, target, open, back, say }: {
  o: ROptions; property: number; target: Target; open: (t: Target) => void; back: () => void; say: Say;
}) {
  const { me } = useAuth();
  const seesFolio = !!me?.menu.some((m) => m.code === "FRONTDESK");
  const id = "order" in target ? target.order : null;
  const kind = "order" in target ? null : target.kind;
  const menu = useApi<{ items: MenuRow[] }>(`/api/restaurant/menu/?property=${property}`);
  const saved = useApi<OrderDetail>(id ? `/api/restaurant/orders/${id}/` : null);
  const d = id ? saved.data : null;
  const [cart, setCart] = useState<Cart>({});
  const [guest, setGuest] = useState("");
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const [cat, setCat] = useState(0);
  const [q, setQ] = useState("");
  const [vegOnly, setVegOnly] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [dialog, setDialog] = useState<null | "bill" | "cancel" | { line: number; name: string }>(null);

  const items = menu.data?.items ?? [];
  const byId = Object.fromEntries(items.map((m) => [m.id, m]));
  const cats = [...new Map(items.map((m) => [m.category, m.category_name])).entries()];
  const shown = items.filter((m) => (!cat || m.category === cat) && (!vegOnly || m.is_veg) && m.name.toLowerCase().includes(q.trim().toLowerCase()));
  const lines = Object.entries(cart).map(([k, v]) => ({ item: Number(k), ...v }));
  const count = lines.reduce((s, l) => s + l.quantity, 0);
  const fresh = lines.reduce((s, l) => s + l.quantity * Number(byId[l.item]?.price ?? 0), 0);
  const canAdd = o.rights.work && (id ? !!d?.actions.includes("add") : true);
  const room = o.in_house.find((g) => `${g.booking}:${g.room}` === guest);
  const table = kind === "TABLE" && "table" in target ? o.tables.find((t) => t.id === target.table) : null;
  const title = d ? d.place : table ? `Table ${table.name}` : kind === "ROOM" ? "Room service" : kind === "TAKEAWAY" ? "Takeaway" : "Order";

  const change = (item: number, by: number) => setCart((c) => {
    const quantity = (c[item]?.quantity ?? 0) + by;
    if (quantity <= 0) return Object.fromEntries(Object.entries(c).filter(([k]) => Number(k) !== item));
    return { ...c, [item]: { note: c[item]?.note ?? "", quantity } };
  });

  async function sendToKitchen() {
    setBusy(true);
    const body = id ? { items: lines } : {
      property, kind, items: lines, note, customer_name: name, table: table?.id ?? null, booking: room?.booking ?? null, room: room?.room ?? null,
    };
    const [r, err] = await call<OrderDetail>(id ? `/api/restaurant/orders/${id}/add/` : "/api/restaurant/orders/", "POST", body);
    setBusy(false);
    if (err || !r) return setError(err);
    setError(null);
    setCart({});
    say(`KOT ${r.kots.at(-1)?.number} sent to the kitchen.`);
    if (id) saved.reload();
    else open({ order: r.id });
  }

  if (id && !d) return <p className="text-sm text-mute">{saved.error ?? "Loading…"}</p>;
  return (
    <div>
      <button onClick={back} className="mb-3 inline-flex items-center gap-1 text-sm font-semibold text-mute hover:text-ink"><ArrowLeft className="h-4 w-4" /> All tables and orders</button>
      <div className={cn("grid items-start gap-5", canAdd ? "lg:grid-cols-[minmax(0,1fr)_380px]" : "max-w-xl")}>
        {canAdd && (
          <div className="min-w-0">
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
                <Input className="w-52 pl-9" placeholder="Find a dish" value={q} onChange={(e) => setQ(e.target.value)} />
              </div>
              <label className="flex items-center gap-2 text-sm text-ink"><input type="checkbox" className="h-4 w-4 accent-[var(--acc)]" checked={vegOnly} onChange={(e) => setVegOnly(e.target.checked)} /> Veg only</label>
            </div>
            <div className="mb-3 flex flex-wrap gap-1.5">
              {[[0, "All"] as [number, string], ...cats].map(([k, label]) => (
                <button key={k} onClick={() => setCat(k)} className={cn("rounded-full border px-3.5 py-1.5 text-sm font-medium transition",
                  cat === k ? "border-acc bg-acc text-white" : "border-line bg-card text-mute hover:text-ink")}>{label}</button>
              ))}
            </div>
            {menu.error && <p className="text-sm text-bad">{menu.error}</p>}
            <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
              {shown.map((m) => {
                const n = cart[m.id]?.quantity ?? 0;
                return (
                  <button key={m.id} disabled={m.sold_out} onClick={() => change(m.id, 1)}
                    className={cn("flex min-h-14 items-center gap-2.5 rounded-xl border bg-card px-3 py-2 text-left transition disabled:opacity-55", n ? "border-acc bg-acc-soft" : "border-line enabled:hover:border-acc")}>
                    <VegMark veg={m.is_veg} />
                    <span className="min-w-0 flex-1 text-sm font-medium text-ink">{m.name}{m.name_hi && <span className="block text-xs font-normal text-mute">{m.name_hi}</span>}</span>
                    <span className="tabular text-sm text-ink">{m.sold_out ? "Sold out" : inr(Number(m.price))}</span>
                    {n > 0 && <span className="tabular grid h-6 min-w-6 place-items-center rounded-full bg-acc px-1.5 text-xs font-bold text-white">{n}</span>}
                  </button>
                );
              })}
            </div>
            {!shown.length && !menu.loading && <p className="py-6 text-center text-sm text-mute">No dish matches.</p>}
          </div>
        )}

        <Card id="order" className="scroll-mt-20 lg:sticky lg:top-20">
          <div className="border-b border-line px-5 py-4">
            <div className="flex items-start justify-between gap-2">
              <h2 className="text-lg font-bold text-ink">{title}</h2>
              {d && <Badge tone={d.status === "OPEN" ? "blue" : d.status === "CANCELLED" ? "red" : "green"}>{d.settled_name && d.status === "CLOSED" ? d.settled_name : d.status_name}</Badge>}
            </div>
            {d && <p className="text-sm text-mute">{d.order_no} · {fmtTime(d.created_at)} · {d.taken_by_name}</p>}
            {d?.guest_name && <p className="text-sm text-ink">{d.guest_name}{d.booking && <> · {seesFolio ? <Link className="text-acc" href={`/front-desk/${d.booking}`}>{d.booking_no}</Link> : d.booking_no}</>}</p>}
            {d && !d.guest_name && d.customer_name && <p className="text-sm text-ink">{d.customer_name}</p>}
            {d?.meal_plan && <p className="mt-1 text-xs font-semibold text-ok">Meal plan: {d.meal_plan}</p>}
            {d?.note && <p className="mt-1 text-sm text-ink">Note: {d.note}</p>}
            {d?.cancel_reason && <p className="mt-1 text-sm text-bad">Cancelled: {d.cancel_reason}</p>}
            {!id && (
              <div className="mt-3 space-y-3">
                {kind === "ROOM" && (
                  <Field label="Guest" hint={room?.meal_plan ? `Meal plan: ${room.meal_plan} (${room.meals_included})` : undefined}>
                    <Select className="w-full" value={guest} onChange={(e) => setGuest(e.target.value)}>
                      <option value="">{o.in_house.length ? "Choose the room" : "No guests in house"}</option>
                      {o.in_house.map((g) => <option key={`${g.booking}:${g.room}`} value={`${g.booking}:${g.room}`}>{g.room_no} · {g.guest_name}</option>)}
                    </Select>
                  </Field>
                )}
                {kind === "TAKEAWAY" && <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Optional" /></Field>}
                <Field label="Note for the kitchen"><Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional" /></Field>
              </div>
            )}
          </div>

          {d && (
            <div className="px-5 py-3">
              {d.kots.map((k) => (
                <div key={k.id} className="mb-3 last:mb-0">
                  <div className="mb-1 flex items-center gap-2 text-xs text-mute">
                    <b className="text-ink">KOT {k.number}</b> {fmtTime(k.created_at)} <Badge tone={KOT_TONE[k.status]}>{k.status_name}</Badge>
                    <button className="ml-auto rounded p-1 hover:text-ink" aria-label={`Print KOT ${k.number}`} title="Print the kitchen slip" onClick={async () => setError(await openPdf(`/api/restaurant/kitchen/${k.id}/pdf/`))}><Printer className="h-3.5 w-3.5" /></button>
                  </div>
                  {d.items.filter((i) => i.kot === k.id).map((i) => (
                    <div key={i.id} className={cn("flex items-start gap-2 py-1 text-sm", i.is_void ? "text-mute line-through" : "text-ink")}>
                      <span className="tabular w-7 shrink-0">{i.quantity} ×</span>
                      <span className="min-w-0 flex-1">{i.name}{i.note && <span className="block text-xs text-mute">{i.note}</span>}</span>
                      <span className="tabular">{inr2(i.amount)}</span>
                      {!i.is_void && d.actions.includes("void_item") && (
                        <button className="rounded p-0.5 text-mute hover:text-bad" aria-label={`Cancel ${i.name}`} title="Cancel this item" onClick={() => setDialog({ line: i.id, name: i.name })}><X className="h-4 w-4" /></button>
                      )}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          )}

          {canAdd && (
            <div className={cn("px-5 py-3", d && "border-t border-line bg-bg/50")}>
              <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-mute">{d ? "Next round" : "Items"}</p>
              {lines.map((l) => (
                <div key={l.item} className="border-b border-line py-2 last:border-0">
                  <div className="flex items-center gap-2 text-sm text-ink">
                    <span className="min-w-0 flex-1">{byId[l.item]?.name}</span>
                    <button className="grid h-8 w-8 place-items-center rounded-lg border border-line bg-card" aria-label={`Less ${byId[l.item]?.name}`} onClick={() => change(l.item, -1)}><Minus className="h-4 w-4" /></button>
                    <span className="tabular w-6 text-center font-semibold">{l.quantity}</span>
                    <button className="grid h-8 w-8 place-items-center rounded-lg border border-line bg-card" aria-label={`More ${byId[l.item]?.name}`} onClick={() => change(l.item, 1)}><Plus className="h-4 w-4" /></button>
                    <span className="tabular w-16 text-right">{inr(l.quantity * Number(byId[l.item]?.price ?? 0))}</span>
                  </div>
                  <input className="mt-1 w-full bg-transparent text-xs text-ink outline-none placeholder:text-mute/70" maxLength={120} placeholder="Add a note, e.g. less spicy" value={l.note}
                    aria-label={`Note for ${byId[l.item]?.name}`} onChange={(e) => setCart({ ...cart, [l.item]: { quantity: l.quantity, note: e.target.value } })} />
                </div>
              ))}
              {!lines.length && <p className="py-1 text-sm text-mute">Tap a dish to add it.</p>}
            </div>
          )}

          <div className="space-y-3 border-t border-line px-5 py-4">
            {d && (
              <div className="space-y-0.5 text-sm">
                <Row k="Food" v={inr2(d.amounts.taxable)} />
                <Row k={`GST ${Number(d.amounts.cgst_percent) + Number(d.amounts.sgst_percent)}%`} v={inr2(Number(d.amounts.cgst) + Number(d.amounts.sgst))} />
                <div className="flex justify-between text-base font-bold text-ink"><span>Total</span><span className="tabular">{inr2(d.amounts.total)}</span></div>
              </div>
            )}
            <ErrorNote error={error} />
            {canAdd && lines.length > 0 && (
              <Button className="w-full" size="lg" disabled={busy || (kind === "ROOM" && !room)} onClick={sendToKitchen}>
                <ChefHat className="h-4 w-4" /> Send to kitchen · {inr(fresh)} + GST
              </Button>
            )}
            {d?.actions.includes("bill") && <Button className="w-full" size="lg" variant={lines.length ? "outline" : "primary"} disabled={lines.length > 0} onClick={() => setDialog("bill")}>Bill and close</Button>}
            {d?.actions.includes("bill") && lines.length > 0 && <p className="text-xs text-mute">Send or remove the new items before you make the bill.</p>}
            {d?.bill && <Button className="w-full" variant="outline" onClick={async () => setError(await openPdf(`/api/restaurant/bills/${d.bill}/pdf/`))}><Printer className="h-4 w-4" /> Print bill {d.bill_no}</Button>}
            {d?.credit_note_no && <Button className="w-full" variant="outline" onClick={async () => setError(await openPdf(`/api/restaurant/bills/${d.bill}/pdf/?doc=credit_note`))}><Printer className="h-4 w-4" /> Print credit note {d.credit_note_no}</Button>}
            {(d?.actions.includes("cancel") || d?.actions.includes("undo")) && (
              <Button className="w-full" variant="ghost" onClick={() => setDialog("cancel")}>{d.status === "OPEN" ? "Cancel order" : d.settled_as === "PAID" ? "Cancel bill and refund" : d.settled_as === "ROOM" ? "Take off the room bill" : "Cancel order"}</Button>
            )}
          </div>
        </Card>
      </div>

      {canAdd && count > 0 && (
        <a href="#order" className="fixed inset-x-4 bottom-4 z-10 flex items-center justify-between rounded-2xl bg-acc px-5 py-3.5 font-semibold text-white shadow-xl lg:hidden">
          <span>{count} item{count > 1 ? "s" : ""} · {inr(fresh)}</span><span>See order</span>
        </a>
      )}
      {d && dialog === "bill" && (
        <BillDialog o={o} d={d} onClose={() => setDialog(null)} onDone={(r) => { setDialog(null); say(DONE[r.settled_as](r)); saved.reload(); }} />
      )}
      {d && dialog === "cancel" && (
        <ReasonDialog title={d.status === "OPEN" ? `Cancel order ${d.order_no}` : d.settled_as === "PAID" ? `Cancel bill ${d.bill_no}` : `Cancel ${d.order_no}`}
          subtitle={d.status === "OPEN" ? "The kitchen is told to stop." : d.settled_as === "PAID" ? `A credit note is made and ${inr2(d.total)} is paid back the way it was paid.` : d.settled_as === "ROOM" ? "The charge is removed from the guest's bill." : undefined}
          button="Cancel it" path={`/api/restaurant/orders/${d.id}/cancel/`} onClose={() => setDialog(null)}
          onDone={() => { setDialog(null); setCart({}); say("Cancelled."); saved.reload(); }} />
      )}
      {d && dialog && typeof dialog === "object" && (
        <ReasonDialog title={`Cancel ${dialog.name}`} button="Cancel item" path={`/api/restaurant/orders/${d.id}/void_item/`} extra={{ line: dialog.line }}
          onClose={() => setDialog(null)} onDone={() => { setDialog(null); say(`${dialog.name} cancelled.`); saved.reload(); }} />
      )}
    </div>
  );
}

const DONE: Record<OrderDetail["settled_as"], (r: OrderDetail) => string> = {
  "": () => "Saved.",
  PAID: (r) => `Bill ${r.bill_no} made: ${inr2(r.total)}.`,
  ROOM: (r) => `${inr2(r.total)} added to the bill of room ${r.room_no}, ${r.guest_name}.`,
  PLAN: (r) => `Closed on ${r.guest_name}'s meal plan. Nothing to pay.`,
};

function Row({ k, v }: { k: string; v: string }) {
  return <div className="flex justify-between text-mute"><span>{k}</span><span className="tabular text-ink">{v}</span></div>;
}
