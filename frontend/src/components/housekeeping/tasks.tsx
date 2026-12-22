"use client";

import { AlertTriangle, CheckCircle2, ClipboardCheck, Play, Search, Sparkles, UserCheck, Wand2, Wrench } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote, Field, Toggle } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import type { Page } from "@/lib/api";
import type { HKOptions, TaskRow } from "@/lib/housekeeping";
import { TASK_TONE, fmtTime } from "@/lib/housekeeping";
import { useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

import { DoneDialog, InspectDialog, LostDialog, NoteDialog, TicketDialog, call } from "./dialogs";

type Say = (msg: string | null, bad?: boolean) => void;

/** Start / Done / Inspect / Skip for one task. `big` gives full-width buttons for a phone. */
export function TaskButtons({ t, o, big, onChanged, say }: { t: TaskRow; o: HKOptions; big?: boolean; onChanged: () => void; say: Say }) {
  const [dlg, setDlg] = useState<null | "done" | "inspect" | "skip">(null);
  const done = (msg?: string) => { setDlg(null); onChanged(); if (msg) say(msg); };
  async function start() {
    const [, err] = await call(`/api/housekeeping/tasks/${t.id}/start/`, "POST", {});
    if (err) say(err, true);
    else onChanged();
  }
  const size = big ? "lg" : "sm";
  const cls = big ? "flex-1" : "";
  return (
    <>
      <div className={cn("flex gap-2", big && "w-full")}>
        {t.actions.includes("start") && <Button size={size} variant="outline" className={cls} onClick={start}><Play className="h-4 w-4" /> Start</Button>}
        {t.actions.includes("done") && <Button size={size} className={cls} onClick={() => setDlg("done")}><CheckCircle2 className="h-4 w-4" /> Done</Button>}
        {t.actions.includes("inspect") && <Button size={size} className={cls} onClick={() => setDlg("inspect")}><ClipboardCheck className="h-4 w-4" /> Inspect</Button>}
        {t.actions.includes("skip") && !big && <Button size={size} variant="ghost" onClick={() => setDlg("skip")}>Skip</Button>}
      </div>
      {dlg === "done" && <DoneDialog o={o} task={t} onClose={() => setDlg(null)} onDone={done} />}
      {dlg === "inspect" && <InspectDialog task={t} onClose={() => setDlg(null)} onDone={done} />}
      {dlg === "skip" && (
        <NoteDialog title={`Skip room ${t.room_no}`} subtitle={t.task_type_name} label="Why" button="Skip task"
          path={`/api/housekeeping/tasks/${t.id}/skip/`} onClose={() => setDlg(null)} onDone={() => done(`Room ${t.room_no} skipped.`)} />
      )}
    </>
  );
}

/** The attendant's phone screen: my rooms today, big buttons. */
export function MyRooms({ o, property, say }: { o: HKOptions; property: number; say: Say }) {
  const list = useApi<Page<TaskRow>>(`/api/housekeeping/tasks/?property=${property}&mine=1&page_size=200`);
  const [report, setReport] = useState<number | null>(null);
  const [found, setFound] = useState<number | null>(null);
  const rows = list.data?.results ?? [];
  const open = rows.filter((t) => ["PENDING", "IN_PROGRESS", "FAILED"].includes(t.status));
  const finished = rows.filter((t) => !open.includes(t));
  return (
    <div className="mx-auto max-w-xl">
      <p className="mb-3 text-sm text-mute">
        <b className="text-ink">{open.length}</b> to do · {finished.length} done today. Rooms nobody has taken yet show here too; starting one makes it yours.
      </p>
      {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
      <div className="space-y-3">
        {[...open, ...finished].map((t) => (
          <Card key={t.id} className={cn("p-4", t.status === "FAILED" && "border-red-300", !open.includes(t) && "opacity-70")}>
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="flex items-center gap-2 text-2xl font-bold text-ink">
                  {t.room_no}
                  {t.rush && <Badge tone="red"><AlertTriangle className="h-3 w-3" /> Guest waiting</Badge>}
                </p>
                <p className="text-sm text-mute">{t.task_type_name} · {t.category}{t.block && ` · ${t.block}`} · ~{t.minutes} min</p>
                {t.guest_name && <p className="text-sm text-ink">Guest: {t.guest_name}</p>}
                {t.note && <p className="mt-1 text-sm text-ink">{t.note}</p>}
                {t.status === "FAILED" && t.inspection_note && <p className="mt-1 text-sm font-semibold text-bad">Fix: {t.inspection_note}</p>}
              </div>
              <Badge tone={TASK_TONE[t.status]}>{t.status_name}</Badge>
            </div>
            {open.includes(t) && (
              <div className="mt-4 space-y-2">
                <TaskButtons t={t} o={o} big onChanged={list.reload} say={say} />
                <div className="flex gap-2">
                  <Button variant="ghost" size="sm" className="flex-1" onClick={() => setReport(t.room)}><Wrench className="h-4 w-4" /> Report problem</Button>
                  <Button variant="ghost" size="sm" className="flex-1" onClick={() => setFound(t.room)}><Search className="h-4 w-4" /> Found item</Button>
                </div>
              </div>
            )}
            {t.done_at && <p className="mt-2 text-xs text-mute">Done {fmtTime(t.done_at)}{t.inspected_by_name && ` · inspected by ${t.inspected_by_name}`}</p>}
          </Card>
        ))}
        {!rows.length && !list.loading && (
          <Card className="p-10 text-center text-mute">
            <Sparkles className="mx-auto mb-2 h-6 w-6 text-ok" /> No rooms for you today.
          </Card>
        )}
      </div>
      {report && <TicketDialog o={o} property={property} room={report} onClose={() => setReport(null)} onDone={(m) => { setReport(null); say(m ?? null); }} />}
      {found && <LostDialog o={o} property={property} room={found} onClose={() => setFound(null)} onDone={(m) => { setFound(null); say(m ?? null); }} />}
    </div>
  );
}

/** Supervisor's task list for a day: make the list, share it out, assign, inspect. */
export function TaskList({ o, property, say }: { o: HKOptions; property: number; say: Say }) {
  const [day, setDay] = useState(o.today);
  const [st, setSt] = useState("all");
  const [who, setWho] = useState("");
  const [adding, setAdding] = useState(false);
  const qs = new URLSearchParams({ property: String(property), date: day, status: st, page_size: "300" });
  if (who) qs.set("assigned_to", who);
  const list = useApi<Page<TaskRow>>(`/api/housekeeping/tasks/?${qs}`);
  const rows = list.data?.results ?? [];
  const sup = o.rights.supervise;
  async function bulk(what: "generate" | "auto_assign") {
    const [r, err] = await call<{ made?: { checkout: number; stayover: number }; assigned?: number }>(`/api/housekeeping/tasks/${what}/`, "POST", { property, date: day });
    if (err) return say(err, true);
    say(what === "generate" ? `Added ${r?.made?.checkout} checkout and ${r?.made?.stayover} stayover cleans.` : `Gave out ${r?.assigned} tasks.`);
    list.reload();
  }
  async function assign(t: TaskRow, to: string) {
    const [, err] = await call(`/api/housekeeping/tasks/${t.id}/`, "PATCH", { assigned_to: to ? Number(to) : null });
    if (err) say(err, true);
    else list.reload();
  }
  const load = o.staff.map((s) => ({ ...s, mins: rows.filter((t) => t.assigned_to === s.id && t.status !== "SKIPPED").reduce((a, t) => a + t.minutes, 0) }));
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Input type="date" className="w-40" value={day} onChange={(e) => e.target.value && setDay(e.target.value)} aria-label="Day" />
        <Select value={st} onChange={(e) => setSt(e.target.value)} aria-label="Show">
          <option value="all">All tasks</option>
          <option value="open">Still to do</option>
          <option value="inspect">To inspect</option>
          <option value="done">Done</option>
          <option value="skipped">Skipped</option>
        </Select>
        <Select value={who} onChange={(e) => setWho(e.target.value)} aria-label="Attendant">
          <option value="">Everyone</option>
          {o.staff.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </Select>
        {sup && (
          <div className="ml-auto flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => bulk("generate")}><Wand2 className="h-4 w-4" /> Make day&apos;s list</Button>
            <Button variant="outline" onClick={() => bulk("auto_assign")}><UserCheck className="h-4 w-4" /> Share out</Button>
            <Button onClick={() => setAdding(true)}>Add task</Button>
          </div>
        )}
      </div>
      {sup && load.length > 0 && (
        <div className="mb-3 flex flex-wrap gap-2 text-xs text-mute">
          {load.map((s) => <span key={s.id} className="rounded-full border border-line bg-card px-3 py-1">{s.name}: <b className="text-ink">{s.mins} min</b></span>)}
        </div>
      )}
      {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-4 py-3 font-semibold">Room</th>
                <th className="px-4 py-3 font-semibold">Task</th>
                <th className="px-4 py-3 font-semibold">Given to</th>
                <th className="px-4 py-3 font-semibold">Status</th>
                <th className="px-4 py-3 font-semibold" />
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => (
                <tr key={t.id} className="border-b border-line last:border-0">
                  <td className="px-4 py-3">
                    <b className="text-ink">{t.room_no}</b> <span className="text-xs text-mute">{t.category}</span>
                    <span className="mt-0.5 flex items-center gap-1 text-xs text-mute"><span className="h-2 w-2 rounded-full" style={{ background: t.room_status_colour }} />{t.room_status_name}</span>
                  </td>
                  <td className="px-4 py-3">
                    {t.task_type_name} {t.rush && <Badge tone="red">Guest waiting</Badge>}
                    <span className="block text-xs text-mute">{t.minutes} min{t.guest_name && ` · ${t.guest_name}`}{t.booking_no && ` · after ${t.booking_no}`}</span>
                    {t.note && <span className="block text-xs text-ink">{t.note}</span>}
                  </td>
                  <td className="px-4 py-3">
                    {sup && t.actions.includes("assign") ? (
                      <Select className="h-8 text-xs" value={t.assigned_to ?? ""} onChange={(e) => assign(t, e.target.value)} aria-label={`Give room ${t.room_no} to`}>
                        <option value="">Nobody yet</option>
                        {o.staff.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                      </Select>
                    ) : (t.assigned_to_name || <span className="text-mute">–</span>)}
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone={TASK_TONE[t.status]}>{t.status_name}</Badge>
                    {t.done_at && <span className="block pt-1 text-xs text-mute">{fmtTime(t.done_at)} {t.done_by_name}</span>}
                    {t.inspection_note && <span className="block text-xs text-bad">{t.inspection_note}</span>}
                  </td>
                  <td className="px-4 py-3 text-right"><TaskButtons t={t} o={o} onChanged={list.reload} say={say} /></td>
                </tr>
              ))}
              {!rows.length && !list.loading && (
                <tr><td colSpan={5} className="px-5 py-10 text-center text-mute">No tasks for this day.{sup && " Use “Make day’s list” to add cleans for dirty and occupied rooms."}</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
      {adding && <AddTaskDialog o={o} day={day} onClose={() => setAdding(false)} onDone={() => { setAdding(false); list.reload(); }} />}
    </div>
  );
}

export function AddTaskDialog({ o, day, room, onClose, onDone }: { o: HKOptions; day: string; room?: number; onClose: () => void; onDone: () => void }) {
  const [roomId, setRoomId] = useState(room ? String(room) : "");
  const [type, setType] = useState(String(o.task_types.find((t) => t.code === "DEEP")?.id ?? ""));
  const [to, setTo] = useState("");
  const [rush, setRush] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const [, err] = await call("/api/housekeeping/tasks/", "POST", { room: Number(roomId), task_type: Number(type), date: day, assigned_to: to ? Number(to) : null, rush, note });
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal title="Add task" subtitle={`For ${day}`} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!roomId || !type} onClick={save}>Add</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Room">
          <Select className="w-full" value={roomId} onChange={(e) => setRoomId(e.target.value)}>
            <option value="">Choose</option>
            {o.rooms.map((r) => <option key={r.id} value={r.id}>{r.room_no} · {r.category}</option>)}
          </Select>
        </Field>
        <Field label="Task">
          <Select className="w-full" value={type} onChange={(e) => setType(e.target.value)}>
            {o.task_types.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.minutes} min)</option>)}
          </Select>
        </Field>
        <Field label="Give to">
          <Select className="w-full" value={to} onChange={(e) => setTo(e.target.value)}>
            <option value="">Nobody yet</option>
            {o.staff.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
        </Field>
        <Field label="Note"><Input value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <div className="sm:col-span-2"><Toggle label="Guest waiting" hint="Shown at the top of the attendant's list." checked={rush} onChange={setRush} /></div>
        <div className="sm:col-span-2"><ErrorNote error={error} /></div>
      </div>
    </Modal>
  );
}
