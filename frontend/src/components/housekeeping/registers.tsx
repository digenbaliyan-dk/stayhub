"use client";

import { Plus, Search } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import type { Page } from "@/lib/api";
import { addDays, fmtDate, fmtDateTime } from "@/lib/bookings";
import type { HKOptions, LinenRow, LinenSummary, LostRow, TicketRow } from "@/lib/housekeeping";
import { PRIORITY_TONE, TICKET_TONE } from "@/lib/housekeeping";
import { useApi } from "@/lib/useApi";
import { cn, inr2 } from "@/lib/utils";

import { LostDialog, NoteDialog, TicketDialog, call } from "./dialogs";

type Say = (msg: string | null, bad?: boolean) => void;

function Pills({ value, set, items }: { value: string; set: (v: string) => void; items: [string, string][] }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map(([k, label]) => (
        <button key={k} onClick={() => set(k)} className={cn("rounded-full border px-3.5 py-1.5 text-sm font-medium transition",
          value === k ? "border-acc bg-acc text-white" : "border-line bg-card text-mute hover:text-ink")}>{label}</button>
      ))}
    </div>
  );
}

// Maintenance -------------------------------------------------------------------------------

export function Tickets({ o, property, say }: { o: HKOptions; property: number; say: Say }) {
  const [st, setSt] = useState("open");
  const [adding, setAdding] = useState(false);
  const [act, setAct] = useState<{ t: TicketRow; what: "resolve" | "cancel" | "progress" | "extend" } | null>(null);
  const list = useApi<Page<TicketRow>>(`/api/housekeeping/tickets/?property=${property}&status=${st}&page_size=200`);
  const rows = list.data?.results ?? [];
  const done = (msg?: string) => { setAct(null); setAdding(false); list.reload(); if (msg) say(msg); };
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Pills value={st} set={setSt} items={[["open", "Open"], ["closed", "Closed"], ["all", "All"]]} />
        {o.rights.report && <Button className="ml-auto" onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Report a problem</Button>}
      </div>
      {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
      <div className="space-y-2.5">
        {rows.map((t) => (
          <Card key={t.id} className="p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="flex flex-wrap items-center gap-2 font-semibold text-ink">
                  {t.room_no ? `Room ${t.room_no}` : t.location} · {t.reason_name}
                  <Badge tone={TICKET_TONE[t.status]}>{t.status_name}</Badge>
                  <Badge tone={PRIORITY_TONE[t.priority]}>{t.priority_name}</Badge>
                  {t.source === "GUEST" && <Badge tone="amber">Guest complaint</Badge>}
                </p>
                <p className="mt-0.5 text-sm text-ink">{t.description}</p>
                <p className="mt-1 text-xs text-mute">
                  {t.ticket_no} · reported {fmtDateTime(t.created_at)} by {t.reported_by_name || "–"}
                  {t.guest_name && <> · guest <Link className="text-acc" href={`/bookings/${t.booking}`}>{t.guest_name}</Link></>}
                  {t.assigned_to_name && ` · with ${t.assigned_to_name}`}
                </p>
                {t.blocks_room && (
                  <p className="mt-1 text-xs font-semibold text-bad">Out of order from {fmtDate(t.block_from)}, back in service {fmtDate(t.block_to)}{t.status === "OPEN" || t.status === "IN_PROGRESS" ? " (or when fixed, if later)" : ""}</p>
                )}
                {t.resolution_note && <p className="mt-1 text-xs text-ok">{t.status_name} by {t.resolved_by_name}: {t.resolution_note}{Number(t.cost) > 0 && ` · cost ${inr2(t.cost)}`}</p>}
              </div>
              {t.actions.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {t.status === "OPEN" && <Button size="sm" variant="outline" onClick={() => setAct({ t, what: "progress" })}>Being fixed</Button>}
                  {t.blocks_room && <Button size="sm" variant="outline" onClick={() => setAct({ t, what: "extend" })}>Change date</Button>}
                  <Button size="sm" onClick={() => setAct({ t, what: "resolve" })}>Fixed</Button>
                  <Button size="sm" variant="ghost" onClick={() => setAct({ t, what: "cancel" })}>Cancel</Button>
                </div>
              )}
            </div>
          </Card>
        ))}
        {!rows.length && !list.loading && <Card className="p-10 text-center text-mute">No tickets here.</Card>}
      </div>
      {adding && <TicketDialog o={o} property={property} onClose={() => setAdding(false)} onDone={done} />}
      {act?.what === "resolve" && (
        <NoteDialog title={`Fixed: ${act.t.ticket_no}`} subtitle={act.t.blocks_room ? "The room becomes dirty and gets a clean-after-repair task." : undefined}
          label="What was done" button="Mark fixed" path={`/api/housekeeping/tickets/${act.t.id}/resolve/`}
          fields={[{ key: "cost", label: "Cost (₹)", type: "number", placeholder: "0" }]} onClose={() => setAct(null)} onDone={() => done("Ticket closed.")} />
      )}
      {act?.what === "cancel" && (
        <NoteDialog title={`Cancel ${act.t.ticket_no}`} label="Why" button="Cancel ticket" path={`/api/housekeeping/tickets/${act.t.id}/cancel/`}
          onClose={() => setAct(null)} onDone={() => done("Ticket cancelled.")} />
      )}
      {(act?.what === "progress" || act?.what === "extend") && <TicketEdit t={act.t} what={act.what} onClose={() => setAct(null)} onDone={done} />}
    </div>
  );
}

function TicketEdit({ t, what, onClose, onDone }: { t: TicketRow; what: "progress" | "extend"; onClose: () => void; onDone: (m?: string) => void }) {
  const [name, setName] = useState(t.assigned_to_name);
  const [to, setTo] = useState(t.block_to ?? "");
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const body = what === "progress" ? { status: "IN_PROGRESS", assigned_to_name: name } : { block_to: to };
    const [r, err] = await call<TicketRow>(`/api/housekeeping/tickets/${t.id}/`, "PATCH", body);
    if (err) setError(err);
    else onDone(r?.warnings?.join(" ") || "Ticket updated.");
  }
  return (
    <Modal title={t.ticket_no} subtitle={what === "progress" ? "Who is fixing it?" : "When will the room be back in service?"} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button onClick={save}>Save</Button></>}>
      <div className="space-y-3">
        {what === "progress"
          ? <Field label="Technician or vendor"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          : <Field label="Back in service from"><Input type="date" min={t.block_from ? addDays(t.block_from, 1) : undefined} value={to} onChange={(e) => setTo(e.target.value)} /></Field>}
        <ErrorNote error={error} />
      </div>
    </Modal>
  );
}

// Linen -------------------------------------------------------------------------------------

export function Linen({ o, property, say }: { o: HKOptions; property: number; say: Say }) {
  const [from, setFrom] = useState(addDays(o.today, -6));
  const [to, setTo] = useState(o.today);
  const sum = useApi<LinenSummary>(`/api/housekeeping/linen/summary/?property=${property}&date_from=${from}&date_to=${to}`);
  const log = useApi<Page<LinenRow>>(`/api/housekeeping/linen/?property=${property}&date_from=${from}&date_to=${to}&page_size=100`);
  const [item, setItem] = useState("");
  const [kind, setKind] = useState("SOILED");
  const [qty, setQty] = useState("");
  const [room, setRoom] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const [, err] = await call("/api/housekeeping/linen/", "POST", { property, item: Number(item), kind, quantity: Number(qty), room: room ? Number(room) : null });
    if (err) return setError(err);
    setError(null); setQty("");
    sum.reload(); log.reload();
    say("Saved.");
  }
  return (
    <div className="space-y-4">
      {o.rights.work && (
        <Card className="p-4">
          <p className="mb-3 text-sm font-semibold text-ink">Record linen or amenities</p>
          <div className="grid gap-3 sm:grid-cols-[1fr_1fr_100px_140px_auto] sm:items-end">
            <Field label="Item">
              <Select className="w-full" value={item} onChange={(e) => setItem(e.target.value)}>
                <option value="">Choose</option>
                {o.linen_items.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
              </Select>
            </Field>
            <Field label="What happened">
              <Select className="w-full" value={kind} onChange={(e) => setKind(e.target.value)}>
                {o.linen_kinds.map((k) => <option key={k.code} value={k.code}>{k.name}</option>)}
              </Select>
            </Field>
            <Field label="How many"><Input type="number" min={1} value={qty} onChange={(e) => setQty(e.target.value)} /></Field>
            <Field label="Room (optional)">
              <Select className="w-full" value={room} onChange={(e) => setRoom(e.target.value)}>
                <option value="">–</option>
                {o.rooms.map((r) => <option key={r.id} value={r.id}>{r.room_no}</option>)}
              </Select>
            </Field>
            <Button disabled={!item || !(Number(qty) > 0)} onClick={save}>Save</Button>
          </div>
          <div className="mt-2"><ErrorNote error={error} /></div>
        </Card>
      )}
      <div className="flex flex-wrap items-center gap-2 text-sm text-mute">
        From <Input type="date" className="w-40" value={from} onChange={(e) => e.target.value && setFrom(e.target.value)} />
        to <Input type="date" className="w-40" value={to} onChange={(e) => e.target.value && setTo(e.target.value)} />
      </div>
      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-4 py-3 font-semibold">Item</th>
                <th className="px-4 py-3 text-right font-semibold">Used in rooms</th>
                <th className="px-4 py-3 text-right font-semibold">To laundry</th>
                <th className="px-4 py-3 text-right font-semibold">Back</th>
                <th className="px-4 py-3 text-right font-semibold">Damaged / lost</th>
                <th className="px-4 py-3 text-right font-semibold">New stock</th>
                <th className="px-4 py-3 text-right font-semibold">At laundry now</th>
              </tr>
            </thead>
            <tbody>
              {(sum.data?.items ?? []).map((i) => (
                <tr key={i.item} className="border-b border-line last:border-0">
                  <td className="px-4 py-2.5"><b className="text-ink">{i.name}</b> <span className="text-xs text-mute">{i.unit}</span></td>
                  {[i.issued, i.soiled, i.returned, i.discarded, i.received].map((n, k) => <td key={k} className="tabular px-4 py-2.5 text-right">{n || <span className="text-mute">–</span>}</td>)}
                  <td className={cn("tabular px-4 py-2.5 text-right font-semibold", (i.at_laundry ?? 0) > 0 && "text-warn")}>{i.at_laundry ?? "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card className="overflow-hidden">
        <p className="border-b border-line px-4 py-3 text-sm font-semibold text-ink">Entries</p>
        <div className="max-h-96 divide-y divide-line overflow-y-auto">
          {(log.data?.results ?? []).map((x) => (
            <p key={x.id} className="px-4 py-2 text-sm">
              <span className="text-mute">{fmtDate(x.date)}</span> · {x.kind_name}: <b>{x.quantity}</b> {x.item_name}
              {x.room_no && ` · room ${x.room_no}`}<span className="text-xs text-mute"> · {x.recorded_by_name}{x.note && ` · ${x.note}`}</span>
            </p>
          ))}
          {!log.data?.results.length && <p className="px-4 py-6 text-center text-sm text-mute">Nothing recorded in these dates.</p>}
        </div>
      </Card>
    </div>
  );
}

// Lost and found ----------------------------------------------------------------------------

export function LostFound({ o, property, say }: { o: HKOptions; property: number; say: Say }) {
  const [st, setSt] = useState("HELD");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [adding, setAdding] = useState(false);
  const [act, setAct] = useState<{ x: LostRow; what: "return" | "dispose" } | null>(null);
  const qs = new URLSearchParams({ property: String(property), status: st, page_size: "200" });
  if (search) qs.set("search", search);
  const list = useApi<Page<LostRow>>(`/api/housekeeping/lost-found/?${qs}`);
  const rows = list.data?.results ?? [];
  const done = (msg?: string) => { setAct(null); setAdding(false); list.reload(); if (msg) say(msg); };
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Pills value={st} set={setSt} items={[["HELD", "In safe keeping"], ["RETURNED", "Returned"], ["HANDED_OVER", "Handed over"], ["DISPOSED", "Disposed"], ["all", "All"]]} />
        <form className="relative" onSubmit={(e) => { e.preventDefault(); setSearch(q); }}>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
          <Input className="w-56 pl-9" placeholder="Item, guest, mobile" value={q} onChange={(e) => setQ(e.target.value)} />
        </form>
        {o.rights.report && <Button className="ml-auto" onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Log found item</Button>}
      </div>
      {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-4 py-3 font-semibold">Item</th>
                <th className="px-4 py-3 font-semibold">Found</th>
                <th className="px-4 py-3 font-semibold">Likely owner</th>
                <th className="px-4 py-3 font-semibold">Status</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((x) => (
                <tr key={x.id} className="border-b border-line last:border-0">
                  <td className="px-4 py-3">
                    <b className="text-ink">{x.description}</b> {x.is_valuable && <Badge tone="amber">Valuable</Badge>}
                    <span className="block text-xs text-mute">{x.ref_no} · {x.category_name}{x.stored_at && ` · kept at ${x.stored_at}`}</span>
                  </td>
                  <td className="px-4 py-3">{fmtDate(x.found_on)}<span className="block text-xs text-mute">{x.room_no ? `Room ${x.room_no}` : x.location} · {x.found_by_name}</span></td>
                  <td className="px-4 py-3">
                    {x.guest_name ? <><Link className="font-semibold text-acc" href={`/bookings/${x.booking}`}>{x.guest_name}</Link><span className="block text-xs text-mute">{x.guest_mobile} · {x.booking_no}</span></> : <span className="text-mute">–</span>}
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone={x.status === "HELD" ? (x.overdue ? "red" : "blue") : "green"}>{x.status_name}</Badge>
                    {x.status === "HELD" && x.keep_until && <span className={cn("block pt-1 text-xs", x.overdue ? "text-bad" : "text-mute")}>Keep until {fmtDate(x.keep_until)}</span>}
                    {x.closed_at && <span className="block pt-1 text-xs text-mute">{x.returned_to && `To ${x.returned_to} · `}{fmtDate(x.closed_at)} · {x.closed_by_name}{x.closed_note && ` · ${x.closed_note}`}</span>}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <div className="flex justify-end gap-2">
                      {x.actions.includes("return") && <Button size="sm" onClick={() => setAct({ x, what: "return" })}>Return</Button>}
                      {x.actions.includes("dispose") && <Button size="sm" variant="ghost" onClick={() => setAct({ x, what: "dispose" })}>Hand over / dispose</Button>}
                    </div>
                  </td>
                </tr>
              ))}
              {!rows.length && !list.loading && <tr><td colSpan={5} className="px-5 py-10 text-center text-mute">Nothing here.</td></tr>}
            </tbody>
          </table>
        </div>
      </Card>
      {adding && <LostDialog o={o} property={property} onClose={() => setAdding(false)} onDone={done} />}
      {act?.what === "return" && (
        <NoteDialog title={`Return ${act.x.ref_no}`} subtitle={act.x.is_valuable ? "Valuable: see an ID proof and write its number." : act.x.description}
          label="Note" button="Hand back" path={`/api/housekeeping/lost-found/${act.x.id}/return_item/`}
          fields={[
            { key: "returned_to", label: "Collected by", required: true, placeholder: act.x.guest_name },
            { key: "returned_mobile", label: "Mobile" },
            { key: "returned_id_proof", label: "ID proof seen", required: act.x.is_valuable, placeholder: "e.g. Aadhaar XXXX1234" },
          ]}
          onClose={() => setAct(null)} onDone={() => done("Item returned.")} />
      )}
      {act?.what === "dispose" && <DisposeDialog x={act.x} onClose={() => setAct(null)} onDone={done} />}
    </div>
  );
}

function DisposeDialog({ x, onClose, onDone }: { x: LostRow; onClose: () => void; onDone: (m?: string) => void }) {
  const [how, setHow] = useState(x.is_valuable ? "HANDED_OVER" : "DISPOSED");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const [, err] = await call(`/api/housekeeping/lost-found/${x.id}/dispose/`, "POST", { how, note });
    if (err) setError(err);
    else onDone("Done.");
  }
  return (
    <Modal title={x.ref_no} subtitle={`${x.description}. Keep until ${fmtDate(x.keep_until)}.`} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!note} onClick={save}>Save</Button></>}>
      <div className="space-y-3">
        <Field label="What happens to it">
          <Select className="w-full" value={how} onChange={(e) => setHow(e.target.value)}>
            <option value="HANDED_OVER">Handed to police / authority</option>
            {!x.is_valuable && <option value="DISPOSED">Disposed of</option>}
          </Select>
        </Field>
        <Field label="Details" hint="e.g. police station and receipt number"><Input value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <ErrorNote error={error} />
      </div>
    </Modal>
  );
}
