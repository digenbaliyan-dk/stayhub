"use client";

import { Minus, Plus } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ErrorNote, Field, Toggle } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { api } from "@/lib/api";
import { addDays } from "@/lib/bookings";
import type { HKOptions, TaskRow, TicketRow } from "@/lib/housekeeping";

async function call<T>(path: string, method: "POST" | "PATCH", body: unknown): Promise<[T | null, string | null]> {
  try {
    return [await api<T>(path, { method, body: JSON.stringify(body) }), null];
  } catch (e) {
    return [null, e instanceof Error ? e.message : String(e)];
  }
}
export { call };

type Base = { o: HKOptions; onClose: () => void; onDone: (msg?: string) => void };

/** Report a fault or a guest complaint; optionally take the room out of order. */
export function TicketDialog({ o, property, room, guest, onClose, onDone }: Base & { property: number; room?: number; guest?: boolean }) {
  const [roomId, setRoomId] = useState(room ? String(room) : "");
  const [location, setLocation] = useState("");
  const [reason, setReason] = useState("");
  const [description, setDescription] = useState("");
  const [source, setSource] = useState(guest ? "GUEST" : "STAFF");
  const [priority, setPriority] = useState("NORMAL");
  const [blocks, setBlocks] = useState(false);
  const [from, setFrom] = useState(o.today);
  const [to, setTo] = useState(addDays(o.today, 1));
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const [t, err] = await call<TicketRow>("/api/housekeeping/tickets/", "POST", {
      property, room: roomId ? Number(roomId) : null, location, reason: Number(reason), description, source, priority,
      blocks_room: blocks, block_from: blocks ? from : null, block_to: blocks ? to : null,
    });
    if (err) setError(err);
    else onDone(`Ticket ${t?.ticket_no} raised.${t?.warnings?.length ? " " + t.warnings.join(" ") : ""}`);
  }
  return (
    <Modal title="Report a problem" subtitle="A maintenance ticket. Put the room out of order if guests should not use it." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!reason || !description || (!roomId && !location)} onClick={save}>Raise ticket</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Room">
          <Select className="w-full" value={roomId} onChange={(e) => { setRoomId(e.target.value); if (!e.target.value) setBlocks(false); }}>
            <option value="">Not a room</option>
            {o.rooms.map((r) => <option key={r.id} value={r.id}>{r.room_no} · {r.category}</option>)}
          </Select>
        </Field>
        {!roomId ? (
          <Field label="Where"><Input value={location} onChange={(e) => setLocation(e.target.value)} placeholder="e.g. Kitchen, lobby" /></Field>
        ) : (
          <Field label="Found by">
            <Select className="w-full" value={source} onChange={(e) => setSource(e.target.value)}>
              <option value="STAFF">Staff</option>
              <option value="GUEST">Guest complaint</option>
            </Select>
          </Field>
        )}
        <Field label="Problem">
          <Select className="w-full" value={reason} onChange={(e) => setReason(e.target.value)}>
            <option value="">Choose</option>
            {o.reasons.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </Select>
        </Field>
        <Field label="Priority">
          <Select className="w-full" value={priority} onChange={(e) => setPriority(e.target.value)}>
            {["LOW", "NORMAL", "HIGH", "URGENT"].map((p) => <option key={p} value={p}>{p[0] + p.slice(1).toLowerCase()}</option>)}
          </Select>
        </Field>
        <Field label="What is wrong" className="sm:col-span-2"><Textarea value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
        {roomId && (
          <div className="sm:col-span-2">
            <Toggle label="Room out of order" hint="Not sold and no check-in on these nights, and until the ticket is fixed." checked={blocks} onChange={setBlocks} />
          </div>
        )}
        {blocks && (
          <>
            <Field label="From"><Input type="date" min={o.today} value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
            <Field label="Back in service from"><Input type="date" min={addDays(from, 1)} value={to} onChange={(e) => setTo(e.target.value)} /></Field>
          </>
        )}
        <div className="sm:col-span-2"><ErrorNote error={error} /></div>
      </div>
    </Modal>
  );
}

/** Log something a guest left behind. */
export function LostDialog({ o, property, room, onClose, onDone }: Base & { property: number; room?: number }) {
  const [roomId, setRoomId] = useState(room ? String(room) : "");
  const [location, setLocation] = useState("");
  const [category, setCategory] = useState("OTHER");
  const [description, setDescription] = useState("");
  const [stored, setStored] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const [x, err] = await call<{ ref_no: string; guest_name: string }>("/api/housekeeping/lost-found/", "POST", {
      property, room: roomId ? Number(roomId) : null, location, category, description, stored_at: stored,
    });
    if (err) setError(err);
    else onDone(`Logged as ${x?.ref_no}${x?.guest_name ? `, probably ${x.guest_name}'s` : ""}.`);
  }
  return (
    <Modal title="Found item" subtitle="The last guest of the room is linked as the likely owner." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!description} onClick={save}>Save</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Room">
          <Select className="w-full" value={roomId} onChange={(e) => setRoomId(e.target.value)}>
            <option value="">Not a room</option>
            {o.rooms.map((r) => <option key={r.id} value={r.id}>{r.room_no}</option>)}
          </Select>
        </Field>
        {!roomId && <Field label="Where found"><Input value={location} onChange={(e) => setLocation(e.target.value)} /></Field>}
        <Field label="Kind of item">
          <Select className="w-full" value={category} onChange={(e) => setCategory(e.target.value)}>
            {o.lost_categories.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
          </Select>
        </Field>
        <Field label="Kept at"><Input value={stored} onChange={(e) => setStored(e.target.value)} placeholder="e.g. Manager's locker" /></Field>
        <Field label="Description" className="sm:col-span-2"><Input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Colour, make, anything to tell it apart" /></Field>
        <div className="sm:col-span-2"><ErrorNote error={error} /></div>
      </div>
    </Modal>
  );
}

/** Attendant finished a room: note and linen put in, with big +/- buttons for a phone. */
export function DoneDialog({ o, task, onClose, onDone }: Base & { task: TaskRow }) {
  const [qty, setQty] = useState<Record<number, number>>({});
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const standard = () => setQty(Object.fromEntries(o.linen_items.filter((i) => i.per_room).map((i) => [i.id, i.per_room])));
  async function save() {
    const linen = Object.entries(qty).filter(([, n]) => n > 0).map(([item, quantity]) => ({ item: Number(item), quantity }));
    const [, err] = await call(`/api/housekeeping/tasks/${task.id}/done/`, "POST", { note, linen });
    if (err) setError(err);
    else onDone(`Room ${task.room_no} marked clean.`);
  }
  return (
    <Modal title={`Room ${task.room_no} done`} subtitle={task.task_type_name} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button size="lg" onClick={save}>Mark clean</Button></>}>
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <p className="text-sm font-semibold text-ink">Linen and amenities put in</p>
          <Button size="sm" variant="outline" onClick={standard}>Standard set</Button>
        </div>
        <div className="divide-y divide-line rounded-xl border border-line">
          {o.linen_items.map((i) => (
            <div key={i.id} className="flex items-center justify-between gap-3 px-3 py-2">
              <span className="text-sm text-ink">{i.name}</span>
              <span className="flex items-center gap-2">
                <button className="grid h-9 w-9 place-items-center rounded-lg border border-line" aria-label={`Less ${i.name}`}
                  onClick={() => setQty({ ...qty, [i.id]: Math.max(0, (qty[i.id] ?? 0) - 1) })}><Minus className="h-4 w-4" /></button>
                <span className="tabular w-6 text-center font-semibold">{qty[i.id] ?? 0}</span>
                <button className="grid h-9 w-9 place-items-center rounded-lg border border-line" aria-label={`More ${i.name}`}
                  onClick={() => setQty({ ...qty, [i.id]: (qty[i.id] ?? 0) + 1 })}><Plus className="h-4 w-4" /></button>
              </span>
            </div>
          ))}
        </div>
        <Field label="Note"><Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional" /></Field>
        <ErrorNote error={error} />
      </div>
    </Modal>
  );
}

/** Supervisor checks a cleaned room. */
export function InspectDialog({ task, onClose, onDone }: Omit<Base, "o"> & { task: TaskRow }) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function save(result: "pass" | "fail") {
    const [, err] = await call(`/api/housekeeping/tasks/${task.id}/inspect/`, "POST", { result, note });
    if (err) setError(err);
    else onDone(result === "pass" ? `Room ${task.room_no} is ready to sell.` : `Room ${task.room_no} sent back for cleaning.`);
  }
  return (
    <Modal title={`Inspect room ${task.room_no}`} subtitle={`Cleaned by ${task.done_by_name || task.assigned_to_name || "–"}`} onClose={onClose}
      footer={<><Button variant="outline" onClick={() => save("fail")}>Fail, clean again</Button><Button onClick={() => save("pass")}>Pass, ready</Button></>}>
      <div className="space-y-3">
        <Field label="Note" hint="Needed when the room fails: say what to fix."><Input value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <ErrorNote error={error} />
      </div>
    </Modal>
  );
}

/** Ask for a short text and post it (skip a task, resolve or cancel a ticket, dispose of lost property...). */
export function NoteDialog({ title, subtitle, label, path, extra, button, fields, onClose, onDone }: {
  title: string; subtitle?: string; label: string; path: string; extra?: Record<string, unknown>; button: string;
  fields?: { key: string; label: string; type?: string; placeholder?: string; required?: boolean }[];
  onClose: () => void; onDone: (msg?: string) => void;
}) {
  const [note, setNote] = useState("");
  const [vals, setVals] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const missing = (fields ?? []).some((f) => f.required && !vals[f.key]);
  async function save() {
    const [, err] = await call(path, "POST", { note, ...extra, ...vals });
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal title={title} subtitle={subtitle} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={missing} onClick={save}>{button}</Button></>}>
      <div className="space-y-3">
        {(fields ?? []).map((f) => (
          <Field key={f.key} label={f.label}>
            <Input type={f.type ?? "text"} value={vals[f.key] ?? ""} placeholder={f.placeholder} onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })} />
          </Field>
        ))}
        <Field label={label}><Input value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <ErrorNote error={error} />
      </div>
    </Modal>
  );
}
