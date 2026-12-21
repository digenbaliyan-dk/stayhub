"use client";

import { AlertTriangle, LogIn, LogOut, Search, Sparkles, UserCheck, User, Wand2, Wrench } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { fmtDate, fmtDateTime } from "@/lib/bookings";
import type { Board, HKOptions, RoomDetail, Tile } from "@/lib/housekeeping";
import { STATUS_SHORT, TASK_TONE, TICKET_TONE } from "@/lib/housekeeping";
import { useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

import { LostDialog, TicketDialog, call } from "./dialogs";
import { AddTaskDialog, TaskButtons } from "./tasks";

type Say = (msg: string | null, bad?: boolean) => void;
const ORDER = ["VD", "VC", "VI", "OCC", "OOO", "BLK", "RES"];

/** Every room as a coloured tile: dirty, clean, inspected, occupied, out of order. */
export function RoomBoard({ o, property, say }: { o: HKOptions; property: number; say: Say }) {
  const board = useApi<Board>(`/api/housekeeping/rooms/board/?property=${property}`);
  const [only, setOnly] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const b = board.data;
  const sup = o.rights.supervise;
  async function bulk(what: "generate" | "auto_assign") {
    const [r, err] = await call<{ made?: { checkout: number; stayover: number }; assigned?: number }>(`/api/housekeeping/tasks/${what}/`, "POST", { property });
    if (err) return say(err, true);
    say(what === "generate" ? `Added ${r?.made?.checkout} checkout and ${r?.made?.stayover} stayover cleans.` : `Gave out ${r?.assigned} tasks.`);
    board.reload();
  }
  const rooms = (b?.rooms ?? []).filter((r) => !only || r.status_code === only);
  const colour = Object.fromEntries(o.statuses.map((s) => [s.code, s.colour]));
  return (
    <div>
      {b && (
        <div className="mb-4 grid gap-3 sm:grid-cols-4">
          <Stat label="Cleaning tasks today" value={`${b.tasks.total - b.tasks.open} / ${b.tasks.total}`} hint="done" />
          <Stat label="Still to clean" value={String(b.tasks.open)} hint={b.tasks.unassigned ? `${b.tasks.unassigned} not given to anyone` : "all given out"} tone={b.tasks.unassigned ? "warn" : undefined} />
          <Stat label="Waiting for inspection" value={String(b.tasks.to_inspect)} />
          <Stat label="Arrivals without a room" value={String(b.arrivals_waiting.reduce((a, x) => a + x.rooms, 0))}
            hint={b.arrivals_waiting.map((x) => `${x.rooms} ${x.category}`).join(", ") || "none"} />
        </div>
      )}
      <div className="mb-4 flex flex-wrap items-center gap-1.5">
        <Chip active={!only} onClick={() => setOnly("")} label={`All ${b?.rooms.length ?? ""}`} />
        {ORDER.filter((c) => b?.counts[c]).map((c) => (
          <Chip key={c} active={only === c} onClick={() => setOnly(only === c ? "" : c)} colour={colour[c]} label={`${STATUS_SHORT[c] ?? c} ${b?.counts[c]}`} />
        ))}
        {sup && (
          <div className="ml-auto flex gap-2">
            <Button variant="outline" onClick={() => bulk("generate")}><Wand2 className="h-4 w-4" /> Make today&apos;s list</Button>
            <Button variant="outline" onClick={() => bulk("auto_assign")}><UserCheck className="h-4 w-4" /> Share out</Button>
          </div>
        )}
      </div>
      {board.error && <p className="mb-3 text-sm text-bad">{board.error}</p>}
      <div className={cn("grid grid-cols-2 gap-2.5 sm:grid-cols-4 lg:grid-cols-6 xl:grid-cols-8", board.loading && "opacity-60")}>
        {rooms.map((r) => <RoomTile key={r.id} r={r} onClick={() => setOpen(r.id)} />)}
      </div>
      {b && !rooms.length && <Card className="p-10 text-center text-mute">No rooms with this status.</Card>}
      <p className="mt-4 text-xs text-mute">
        After check-out a room is <b>dirty</b> and gets a checkout clean. When the attendant finishes it is <b>clean</b>; after the supervisor&apos;s inspection it is <b>ready</b>.
        Check-in can use clean or ready rooms only. A maintenance ticket can put a room <b>out of order</b>: it is not sold or given to guests until the ticket is fixed.
      </p>
      {open && <RoomDialog id={open} o={o} onClose={() => setOpen(null)} onChanged={board.reload} say={say} />}
    </div>
  );
}

function Stat({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "warn" }) {
  return (
    <Card className="px-4 py-3">
      <p className="text-xs font-semibold uppercase tracking-wide text-mute">{label}</p>
      <p className={cn("tabular text-2xl font-bold", tone === "warn" ? "text-warn" : "text-ink")}>{value}</p>
      {hint && <p className="truncate text-xs text-mute" title={hint}>{hint}</p>}
    </Card>
  );
}

function Chip({ label, active, colour, onClick }: { label: string; active: boolean; colour?: string; onClick: () => void }) {
  return (
    <button onClick={onClick} className={cn("inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm font-medium transition",
      active ? "border-acc bg-acc text-white" : "border-line bg-card text-mute hover:text-ink")}>
      {colour && <span className="h-2.5 w-2.5 rounded-full" style={{ background: colour }} />}
      {label}
    </button>
  );
}

function RoomTile({ r, onClick }: { r: Tile; onClick: () => void }) {
  const task = r.tasks.find((t) => t.status !== "PASSED") ?? r.tasks[0];
  return (
    <button onClick={onClick} className="group rounded-xl border border-line bg-card p-2.5 text-left shadow-sm transition hover:border-acc"
      style={{ borderLeft: `5px solid ${r.status_colour || "#999"}` }}>
      <div className="flex items-start justify-between gap-1">
        <span className="text-lg font-bold leading-tight text-ink">{r.room_no}</span>
        <span className="flex gap-0.5 text-mute">
          {r.tickets.length > 0 && <Wrench className={cn("h-3.5 w-3.5", r.tickets.some((t) => t.blocks_room) && "text-bad")} aria-label="Open ticket" />}
          {r.arriving.length > 0 && <LogIn className="h-3.5 w-3.5 text-acc" aria-label="Arriving today" />}
          {r.departing && <LogOut className="h-3.5 w-3.5 text-warn" aria-label="Leaving today" />}
          {task?.rush && <AlertTriangle className="h-3.5 w-3.5 text-bad" aria-label="Guest waiting" />}
        </span>
      </div>
      <p className="truncate text-[11px] text-mute">{r.category}{r.sold_per_bed && ` · ${r.beds} beds`}</p>
      <p className="mt-1 truncate text-xs font-semibold" style={{ color: r.status_colour }}>{STATUS_SHORT[r.status_code] ?? r.status_name}</p>
      {r.guest && <p className="flex items-center gap-1 truncate text-[11px] text-ink"><User className="h-3 w-3 shrink-0" />{r.guest.guest_name}{r.guest.guests > 1 && ` +${r.guest.guests - 1}`}</p>}
      {task && <p className="truncate text-[11px] text-mute">{task.type}: {task.status_name}{task.assigned_to_name && ` · ${task.assigned_to_name.split(" ")[0]}`}</p>}
    </button>
  );
}

function RoomDialog({ id, o, onClose, onChanged, say }: { id: number; o: HKOptions; onClose: () => void; onChanged: () => void; say: Say }) {
  const room = useApi<RoomDetail>(`/api/housekeeping/rooms/${id}/`);
  const [dlg, setDlg] = useState<null | "ticket" | "lost" | "task">(null);
  const [status, setStatus] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const r = room.data;
  const changed = (msg?: string | null) => { setDlg(null); room.reload(); onChanged(); if (msg) say(msg); };
  async function setRoomStatus() {
    const [, err] = await call(`/api/housekeeping/rooms/${id}/status/`, "POST", { status, reason });
    if (err) return setError(err);
    setError(null); setStatus(""); setReason("");
    changed("Room status changed.");
  }
  const canHand = r && o.rights.supervise && !["OCC", "OOO"].includes(r.status_code);
  return (
    <Modal wide title={r ? `Room ${r.room_no}` : "Room"} subtitle={r ? `${r.category} · ${r.status_name}` : undefined} onClose={onClose}
      footer={<Button variant="outline" onClick={onClose}>Close</Button>}>
      {!r ? <p className="text-sm text-mute">Loading…</p> : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-line px-3 py-1 text-sm font-semibold" style={{ color: r.status_colour }}>
              <span className="h-2.5 w-2.5 rounded-full" style={{ background: r.status_colour }} />{r.status_name}
            </span>
            {r.guest && <span className="text-sm text-ink">Guest: <Link className="font-semibold text-acc" href={`/bookings/${r.guest.booking}`}>{r.guest.guest_name}</Link>, leaves {fmtDate(r.guest.check_out)}</span>}
            <div className="ml-auto flex flex-wrap gap-2">
              {o.rights.report && <Button size="sm" variant="outline" onClick={() => setDlg("ticket")}><Wrench className="h-4 w-4" /> Report problem</Button>}
              {o.rights.report && <Button size="sm" variant="outline" onClick={() => setDlg("lost")}><Search className="h-4 w-4" /> Found item</Button>}
              {o.rights.supervise && <Button size="sm" variant="outline" onClick={() => setDlg("task")}><Sparkles className="h-4 w-4" /> Add task</Button>}
            </div>
          </div>
          {canHand && (
            <div className="grid gap-3 rounded-xl bg-bg p-3 sm:grid-cols-[160px_1fr_auto] sm:items-end">
              <Field label="Set status by hand">
                <Select className="w-full" value={status} onChange={(e) => setStatus(e.target.value)}>
                  <option value="">Choose</option>
                  <option value="VD">Dirty</option>
                  <option value="VC">Clean</option>
                  <option value="VI">Inspected, ready</option>
                </Select>
              </Field>
              <Field label="Why"><Input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
              <Button disabled={!status || !reason} onClick={setRoomStatus}>Save</Button>
              <div className="sm:col-span-3"><ErrorNote error={error} /></div>
            </div>
          )}
          <Section title="Tasks">
            {r.tasks.map((t) => (
              <div key={t.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span className="text-sm">{fmtDate(t.date)} · {t.task_type_name} <Badge tone={TASK_TONE[t.status]}>{t.status_name}</Badge>
                  <span className="block text-xs text-mute">{t.assigned_to_name || "Nobody yet"}{t.inspection_note && ` · ${t.inspection_note}`}</span></span>
                <TaskButtons t={t} o={o} onChanged={() => changed()} say={say} />
              </div>
            ))}
          </Section>
          <Section title="Maintenance tickets">
            {r.tickets.map((t) => (
              <div key={t.id} className="py-2 text-sm">
                <b>{t.ticket_no}</b> {t.reason_name} <Badge tone={TICKET_TONE[t.status]}>{t.status_name}</Badge>
                {t.blocks_room && <Badge tone="red" className="ml-1">Out of order {fmtDate(t.block_from)} → {fmtDate(t.block_to)}</Badge>}
                <span className="block text-xs text-mute">{t.description}</span>
              </div>
            ))}
          </Section>
          <Section title="Status history">
            {r.log.map((l, i) => (
              <p key={i} className="py-1.5 text-xs text-mute"><span className="text-ink">{fmtDateTime(l.at)}</span> · {l.from || "–"} → <b className="text-ink">{l.to}</b> · {l.reason}{l.by && ` · ${l.by}`}</p>
            ))}
          </Section>
        </div>
      )}
      {dlg === "ticket" && r && <TicketDialog o={o} property={r.property} room={r.id} guest={!!r.guest} onClose={() => setDlg(null)} onDone={changed} />}
      {dlg === "lost" && r && <LostDialog o={o} property={r.property} room={r.id} onClose={() => setDlg(null)} onDone={changed} />}
      {dlg === "task" && r && <AddTaskDialog o={o} day={o.today} room={r.id} onClose={() => setDlg(null)} onDone={() => changed("Task added.")} />}
    </Modal>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode[] }) {
  return (
    <div>
      <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-mute">{title}</p>
      <div className="divide-y divide-line rounded-xl border border-line px-3">
        {children.length ? children : <p className="py-2 text-sm text-mute">None.</p>}
      </div>
    </div>
  );
}
