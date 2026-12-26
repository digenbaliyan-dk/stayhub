"use client";

import { Accessibility, ArrowLeft, BedDouble, CalendarDays, Pencil, Plus, Save } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";

import { GovtQuotaCard } from "@/components/govt-quota";
import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field, Toggle } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import type { Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { send, useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

type RoomType = { id: number; room_category: number; code: string; name: string; short_name: string; count: number; sold_per_bed: boolean; sell_online: boolean };
type StatusCount = { status__code: string | null; status__name: string | null; status__colour: string | null; rooms: number };
type Detail = {
  id: number; code: string; name: string; short_name: string; cluster: number; cluster_name: string; district: number | null; district_name: string | null;
  address: string; phone: string; email: string; gstin: string; check_in_time: string; check_out_time: string; open_for_booking: boolean;
  seasonal_closure: string; description: string; is_active: boolean; rooms_total: number; beds_total: number | null;
  room_types: RoomType[]; rooms_by_status: StatusCount[]; locked_fields: string[]; can_add_rooms: boolean;
};
type Room = { id: number; room_no: string; category: number; category_name: string; beds: number; block: number | null; block_name: string | null; status: number | null; status_name: string | null; status_colour: string | null; is_accessible: boolean; is_smoking: boolean; is_active: boolean };
type Cat = { id: number; code: string; name: string; short_name: string; max_occupancy: number; sold_per_bed: boolean };
type Opt = { id: number; label: string; name?: string; colour?: string };

const EDITABLE = ["name", "short_name", "cluster", "district", "address", "phone", "email", "gstin", "check_in_time", "check_out_time", "open_for_booking", "seasonal_closure", "description", "is_active"] as const;
type Form = Pick<Detail, (typeof EDITABLE)[number]>;

export default function PropertyPage() {
  const { id } = useParams<{ id: string }>();
  const { me } = useAuth();
  const detail = useApi<Detail>(`/api/properties/${id}/`);
  const rooms = useApi<Room[]>(`/api/properties/${id}/rooms/`);
  const cats = useApi<Page<Cat>>("/api/masters/rooms/roomcategory/?is_active=true");
  const statuses = useApi<Page<Opt>>("/api/masters/rooms/roomstatus/");
  const blocks = useApi<Page<Opt>>(`/api/masters/rooms/blockfloor/?property=${id}`);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Room | null>(null);
  const [typeFilter, setTypeFilter] = useState("");
  const [showOff, setShowOff] = useState(false);

  const d = detail.data;
  const canEdit = !!me && me.menu.some((m) => m.code === "PROPERTIES" && m.access === "FULL") && (me.is_super_admin || me.level <= 4);
  const seesBookings = !!me && (me.is_super_admin || me.menu.some((m) => m.code === "BOOKINGS"));
  const refresh = () => {
    detail.reload();
    rooms.reload();
  };
  const list = (rooms.data ?? []).filter((r) => (showOff || r.is_active) && (!typeFilter || String(r.category) === typeFilter));
  const offCount = (rooms.data ?? []).filter((r) => !r.is_active).length;

  if (detail.error && !d) return <p className="text-sm text-bad">{detail.error}</p>;
  if (!d) return <p className="text-sm text-mute">Loading…</p>;

  return (
    <div>
      <Link href="/properties" className="mb-3 inline-flex items-center gap-1.5 text-sm font-medium text-mute hover:text-acc">
        <ArrowLeft className="h-4 w-4" /> All guest houses
      </Link>
      <PageTitle title={d.name} subtitle={`${d.code} · ${d.cluster_name}${d.district_name ? ` · ${d.district_name} district` : ""}`}>
        <div className="flex flex-wrap items-center gap-2">
          {!d.is_active ? <Badge tone="red">Switched off</Badge> : d.open_for_booking ? <Badge tone="green">Open for booking</Badge> : <Badge>Closed for booking</Badge>}
          <Badge tone="blue">{d.rooms_total} rooms</Badge>
          {seesBookings && (
            <Link href={`/bookings/calendar?property=${d.id}`}>
              <Button variant="outline" size="sm"><CalendarDays className="h-4 w-4" /> Room calendar</Button>
            </Link>
          )}
        </div>
      </PageTitle>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <DetailsCard key={JSON.stringify(pick(d))} detail={d} canEdit={canEdit} onSaved={detail.reload} />

        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader title="Room types" subtitle="Counted from the rooms below. Add or switch off rooms to change them." />
            <CardBody className="pt-3">
              {d.room_types.length === 0 && <p className="text-sm text-mute">No rooms yet. Add the first rooms below.</p>}
              <ul className="divide-y divide-line">
                {d.room_types.map((t) => (
                  <li key={t.id} className="flex items-center justify-between py-2.5 text-sm">
                    <span>
                      <b className="text-ink">{t.name}</b>
                      <span className="ml-2 text-xs text-mute">{t.code}</span>
                    </span>
                    <span className="tabular font-semibold text-ink">
                      {t.count} <span className="font-normal text-mute">{t.sold_per_bed ? "beds" : "rooms"}</span>
                    </span>
                  </li>
                ))}
              </ul>
            </CardBody>
          </Card>
          {seesBookings && <GovtQuotaCard propertyId={d.id} roomTypes={d.room_types} canEdit={!!me?.is_super_admin} />}
          <Card>
            <CardHeader title="Rooms right now" subtitle="Status of active rooms" />
            <CardBody className="flex flex-wrap gap-2 pt-3">
              {d.rooms_by_status.map((s) => (
                <span key={s.status__code ?? "none"} className="inline-flex items-center gap-2 rounded-full border border-line px-3 py-1 text-sm">
                  <span className="h-2.5 w-2.5 rounded-full" style={{ background: s.status__colour ?? "#999" }} />
                  {s.status__name ?? "No status"} <b className="tabular text-ink">{s.rooms}</b>
                </span>
              ))}
            </CardBody>
          </Card>
        </div>
      </div>

      <Card className="mt-6 overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-4">
          <h2 className="text-[15px] font-semibold text-ink">Rooms</h2>
          <Badge tone="blue">{list.length} shown</Badge>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <Select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)} aria-label="Room type">
              <option value="">All room types</option>
              {d.room_types.map((t) => <option key={t.room_category} value={t.room_category}>{t.name}</option>)}
            </Select>
            {offCount > 0 && (
              <label className="flex items-center gap-2 text-sm text-mute">
                <input type="checkbox" checked={showOff} onChange={(e) => setShowOff(e.target.checked)} /> Show {offCount} switched off
              </label>
            )}
            {d.can_add_rooms && (
              <Button onClick={() => setAdding(true)}>
                <Plus className="h-4 w-4" /> Add rooms
              </Button>
            )}
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-2.5 font-semibold">Room</th>
                <th className="px-4 py-2.5 font-semibold">Type</th>
                <th className="px-4 py-2.5 text-right font-semibold">Beds</th>
                <th className="px-4 py-2.5 font-semibold">Block</th>
                <th className="px-4 py-2.5 font-semibold">Status</th>
                <th className="px-4 py-2.5 font-semibold">Features</th>
                <th className="w-12" />
              </tr>
            </thead>
            <tbody>
              {list.map((r) => (
                <tr key={r.id} className={cn("border-b border-line last:border-0 hover:bg-bg/50", !r.is_active && "opacity-50")}>
                  <td className="px-5 py-2.5 font-semibold text-ink">{r.room_no}</td>
                  <td className="px-4 py-2.5 text-ink">{r.category_name}</td>
                  <td className="tabular px-4 py-2.5 text-right text-ink">{r.beds}</td>
                  <td className="px-4 py-2.5 text-mute">{r.block_name?.split(" / ").slice(1).join(" / ") ?? "–"}</td>
                  <td className="px-4 py-2.5">
                    {r.is_active ? (
                      <span className="inline-flex items-center gap-2 text-ink">
                        <span className="h-2.5 w-2.5 rounded-full" style={{ background: r.status_colour ?? "#999" }} />
                        {r.status_name ?? "–"}
                      </span>
                    ) : (
                      <Badge>Switched off</Badge>
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-mute">
                    {r.is_accessible && <span title="Wheelchair accessible"><Accessibility className="inline h-4 w-4" /></span>}
                    {r.is_smoking && <span className="ml-1 text-xs">Smoking</span>}
                  </td>
                  <td className="pr-3">
                    {d.can_add_rooms && (
                      <Button variant="ghost" size="icon" aria-label={`Edit room ${r.room_no}`} onClick={() => setEditing(r)}>
                        <Pencil className="h-4 w-4" />
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
              {!list.length && !rooms.loading && (
                <tr><td colSpan={7} className="px-5 py-8 text-center text-mute">No rooms to show.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>

      {adding && (
        <AddRoomsModal propertyId={d.id} cats={cats.data?.results ?? []} blocks={blocks.data?.results ?? []} rooms={rooms.data ?? []} onClose={() => setAdding(false)} onSaved={() => { setAdding(false); refresh(); }} />
      )}
      {editing && (
        <EditRoomModal room={editing} cats={cats.data?.results ?? []} statuses={statuses.data?.results ?? []} blocks={blocks.data?.results ?? []} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); refresh(); }} />
      )}
    </div>
  );
}

/** The user may not see the cluster itself (a property manager sits below it), so always offer the current one. */
function withCurrent(list: Opt[] | undefined, current: Opt): Opt[] {
  const l = list ?? [];
  return l.some((c) => c.id === current.id) ? l : [current, ...l];
}

function pick(d: Detail): Form {
  return Object.fromEntries(EDITABLE.map((k) => [k, d[k] ?? ""])) as Form;
}

function DetailsCard({ detail, canEdit, onSaved }: { detail: Detail; canEdit: boolean; onSaved: () => void }) {
  const clusters = useApi<Page<Opt>>("/api/masters/org/cluster/?is_active=true");
  const districts = useApi<Page<Opt>>("/api/masters/geography/district/?page_size=100");
  const [f, setF] = useState<Form>(() => pick(detail));
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);

  const locked = useMemo(() => new Set(detail.locked_fields), [detail.locked_fields]);
  const off = (k: keyof Form) => !canEdit || locked.has(k);
  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => {
    setSaved(false);
    setF({ ...f, [k]: e.target.value });
  };
  const changed = EDITABLE.filter((k) => String(f[k] ?? "") !== String(detail[k] ?? ""));

  async function save() {
    setSaving(true);
    const body = Object.fromEntries(changed.map((k) => [k, k === "district" || k === "cluster" ? Number(f[k]) || null : f[k]]));
    const err = await send(`/api/properties/${detail.id}/`, "PATCH", body);
    setSaving(false);
    setError(err);
    if (!err) {
      setSaved(true);
      onSaved();
    }
  }

  return (
    <Card>
      <CardHeader
        title="Guest house details"
        subtitle={canEdit ? (locked.size ? "You can edit contact and timings. Fields with a padlock are changed by head office." : "You can edit every field.") : "View only for your role."}
        action={
          canEdit && (
            <Button onClick={save} disabled={!changed.length || saving}>
              <Save className="h-4 w-4" /> {saving ? "Saving…" : saved && !changed.length ? "Saved" : "Save changes"}
            </Button>
          )
        }
      />
      <CardBody className="grid gap-4 sm:grid-cols-2">
        <Field label="Full name" locked={canEdit && locked.has("name")}><Input value={f.name} onChange={set("name")} disabled={off("name")} /></Field>
        <Field label="Short name" locked={canEdit && locked.has("short_name")}><Input value={f.short_name} onChange={set("short_name")} disabled={off("short_name")} /></Field>
        <Field label="Cluster" locked={canEdit && locked.has("cluster")} hint="Moving it changes which cluster manager sees it.">
          <Select className="w-full" value={String(f.cluster)} onChange={set("cluster")} disabled={off("cluster")}>
            {withCurrent(clusters.data?.results, { id: detail.cluster, label: detail.cluster_name }).map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </Select>
        </Field>
        <Field label="District" locked={canEdit && locked.has("district")}>
          <Select className="w-full" value={String(f.district ?? "")} onChange={set("district")} disabled={off("district")}>
            <option value="">–</option>
            {(districts.data?.results ?? []).map((c) => <option key={c.id} value={c.id}>{c.name ?? c.label}</option>)}
          </Select>
        </Field>
        <Field label="Phone"><Input value={f.phone} onChange={set("phone")} disabled={off("phone")} /></Field>
        <Field label="Email"><Input type="email" value={f.email} onChange={set("email")} disabled={off("email")} /></Field>
        <Field label="Address" className="sm:col-span-2"><Textarea value={f.address} onChange={set("address")} disabled={off("address")} /></Field>
        <Field label="Check-in time"><Input type="time" value={f.check_in_time.slice(0, 5)} onChange={set("check_in_time")} disabled={off("check_in_time")} /></Field>
        <Field label="Check-out time"><Input type="time" value={f.check_out_time.slice(0, 5)} onChange={set("check_out_time")} disabled={off("check_out_time")} /></Field>
        <Field label="GSTIN" locked={canEdit && locked.has("gstin")}><Input value={f.gstin} onChange={set("gstin")} disabled={off("gstin")} maxLength={15} /></Field>
        <Field label="Seasonal closure" hint="e.g. 15 Dec to 15 Feb"><Input value={f.seasonal_closure} onChange={set("seasonal_closure")} disabled={off("seasonal_closure")} /></Field>
        <Field label="Description for guests" className="sm:col-span-2"><Textarea value={f.description} onChange={set("description")} disabled={off("description")} /></Field>
        <div className="grid gap-3 sm:col-span-2 sm:grid-cols-2">
          <Toggle label="Open for booking" hint={locked.has("open_for_booking") ? "Head office decides" : "Untick to stop new bookings"} checked={!!f.open_for_booking} disabled={off("open_for_booking")} onChange={(v) => { setSaved(false); setF({ ...f, open_for_booking: v }); }} />
          <Toggle label="Active" hint="Switch off a guest house that has closed for good" checked={!!f.is_active} disabled={off("is_active")} onChange={(v) => { setSaved(false); setF({ ...f, is_active: v }); }} />
        </div>
        <div className="sm:col-span-2"><ErrorNote error={error} /></div>
      </CardBody>
    </Card>
  );
}

function AddRoomsModal({ propertyId, cats, blocks, rooms, onClose, onSaved }: { propertyId: number; cats: Cat[]; blocks: Opt[]; rooms: Room[]; onClose: () => void; onSaved: () => void }) {
  const nextNo = useMemo(() => {
    const nums = rooms.map((r) => Number(r.room_no)).filter((n) => Number.isFinite(n));
    return nums.length ? Math.max(...nums) + 1 : 101;
  }, [rooms]);
  const [f, setF] = useState({ room_category: cats.find((c) => c.code === "STD")?.id ?? cats[0]?.id ?? 0, first_room_no: nextNo, how_many: 1, beds: 0, block: "" });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const cat = cats.find((c) => c.id === Number(f.room_category));
  const last = Number(f.first_room_no) + Number(f.how_many) - 1;

  async function save() {
    setSaving(true);
    const err = await send(`/api/properties/${propertyId}/add_rooms/`, "POST", {
      room_category: Number(f.room_category), first_room_no: Number(f.first_room_no), how_many: Number(f.how_many),
      beds: Number(f.beds) || undefined, block: Number(f.block) || null,
    });
    setSaving(false);
    if (err) setError(err);
    else onSaved();
  }

  return (
    <Modal
      title="Add rooms"
      subtitle="Add a run of rooms with numbers in a row, for example 201 to 210."
      onClose={onClose}
      footer={
        <>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={save} disabled={saving || !f.room_category || f.how_many < 1}>
            <BedDouble className="h-4 w-4" /> {saving ? "Adding…" : f.how_many > 1 ? `Add rooms ${f.first_room_no} to ${last}` : `Add room ${f.first_room_no}`}
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Room type" className="sm:col-span-2">
          <Select className="w-full" value={f.room_category} onChange={(e) => setF({ ...f, room_category: Number(e.target.value) })}>
            {cats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </Select>
        </Field>
        <Field label="First room number"><Input type="number" min={1} value={f.first_room_no} onChange={(e) => setF({ ...f, first_room_no: Number(e.target.value) })} /></Field>
        <Field label="How many rooms"><Input type="number" min={1} max={100} value={f.how_many} onChange={(e) => setF({ ...f, how_many: Number(e.target.value) })} /></Field>
        <Field label={cat?.sold_per_bed ? "Beds in each dormitory" : "Beds per room"} hint={`Leave empty for ${cat?.max_occupancy ?? 2}`}>
          <Input type="number" min={1} value={f.beds || ""} onChange={(e) => setF({ ...f, beds: Number(e.target.value) })} />
        </Field>
        <Field label="Block / floor" hint={blocks.length ? undefined : "No blocks set up for this guest house"}>
          <Select className="w-full" value={f.block} onChange={(e) => setF({ ...f, block: e.target.value })} disabled={!blocks.length}>
            <option value="">–</option>
            {blocks.map((b) => <option key={b.id} value={b.id}>{b.label}</option>)}
          </Select>
        </Field>
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}

function EditRoomModal({ room, cats, statuses, blocks, onClose, onSaved }: { room: Room; cats: Cat[]; statuses: Opt[]; blocks: Opt[]; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ room_no: room.room_no, category: room.category, beds: room.beds, block: room.block ? String(room.block) : "", status: room.status ? String(room.status) : "", is_accessible: room.is_accessible, is_smoking: room.is_smoking, is_active: room.is_active });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function save() {
    setSaving(true);
    const err = await send(`/api/masters/rooms/room/${room.id}/`, "PATCH", { ...f, block: Number(f.block) || null, status: Number(f.status) || null });
    setSaving(false);
    if (err) setError(err);
    else onSaved();
  }

  return (
    <Modal
      title={`Room ${room.room_no}`}
      onClose={onClose}
      footer={
        <>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={save} disabled={saving}>{saving ? "Saving…" : "Save room"}</Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Room number"><Input value={f.room_no} onChange={(e) => setF({ ...f, room_no: e.target.value })} /></Field>
        <Field label="Room type">
          <Select className="w-full" value={f.category} onChange={(e) => setF({ ...f, category: Number(e.target.value) })}>
            {cats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </Select>
        </Field>
        <Field label="Beds"><Input type="number" min={1} value={f.beds} onChange={(e) => setF({ ...f, beds: Number(e.target.value) })} /></Field>
        <Field label="Status">
          <Select className="w-full" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
            <option value="">–</option>
            {statuses.map((s) => <option key={s.id} value={s.id}>{s.name ?? s.label}</option>)}
          </Select>
        </Field>
        <Field label="Block / floor" className="sm:col-span-2">
          <Select className="w-full" value={f.block} onChange={(e) => setF({ ...f, block: e.target.value })} disabled={!blocks.length}>
            <option value="">–</option>
            {blocks.map((b) => <option key={b.id} value={b.id}>{b.label}</option>)}
          </Select>
        </Field>
        <Toggle label="Wheelchair accessible" checked={f.is_accessible} onChange={(v) => setF({ ...f, is_accessible: v })} />
        <Toggle label="Smoking allowed" checked={f.is_smoking} onChange={(v) => setF({ ...f, is_smoking: v })} />
        <div className="sm:col-span-2">
          <Toggle label="Room in use" hint="Untick to switch the room off. It then drops out of the room counts." checked={f.is_active} onChange={(v) => setF({ ...f, is_active: v })} />
        </div>
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}
