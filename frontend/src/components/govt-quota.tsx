"use client";

import { Landmark, Pencil, Plus } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field, Toggle } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import type { Page } from "@/lib/api";
import { fmtDate } from "@/lib/bookings";
import { send, useApi } from "@/lib/useApi";

type Quota = {
  id: number; property: number; room_category: number; room_category_name: string; rooms: number; rooms_total: number;
  release_days: number; valid_from: string | null; valid_to: string | null; note: string; is_active: boolean;
};
type RoomType = { room_category: number; name: string; count: number; sold_per_bed: boolean };

/**
 * Govt room quota of one guest house: rooms kept back for govt bookings.
 * Everyone with bookings access sees it; only the Super admin adds or changes it.
 */
export function GovtQuotaCard({ propertyId, roomTypes, canEdit }: { propertyId: number; roomTypes: RoomType[]; canEdit: boolean }) {
  const list = useApi<Page<Quota>>(`/api/govt-quotas/?property=${propertyId}`);
  const [editing, setEditing] = useState<Quota | "new" | null>(null);
  const rows = list.data?.results ?? [];

  return (
    <Card>
      <CardHeader
        title="Govt room quota"
        subtitle="Rooms kept for govt bookings. Public and OTA bookings cannot take them until they are released."
        action={canEdit && roomTypes.length > 0 ? <Button size="sm" variant="outline" onClick={() => setEditing("new")}><Plus className="h-4 w-4" /> Add</Button> : undefined}
      />
      <CardBody className="pt-3">
        {list.error && <p className="text-sm text-bad">{list.error}</p>}
        {!rows.length && !list.loading && <p className="text-sm text-mute">No rooms are kept for govt here.{canEdit ? "" : " The Super admin sets this."}</p>}
        <ul className="divide-y divide-line">
          {rows.map((q) => (
            <li key={q.id} className="flex items-start justify-between gap-3 py-2.5 text-sm">
              <div>
                <p className="font-semibold text-ink">
                  <Landmark className="mr-1.5 inline h-4 w-4 text-[#7c3aed]" />
                  {q.rooms} of {q.rooms_total} {q.room_category_name}
                  {!q.is_active && <Badge className="ml-2">Off</Badge>}
                </p>
                <p className="text-xs text-mute">
                  {q.release_days ? `Released ${q.release_days} day${q.release_days > 1 ? "s" : ""} before the night if unclaimed` : "Never released to public"}
                  {(q.valid_from || q.valid_to) && ` · ${q.valid_from ? fmtDate(q.valid_from) : "now"} to ${q.valid_to ? fmtDate(q.valid_to) : "no end"}`}
                </p>
                {q.note && <p className="text-xs text-mute">{q.note}</p>}
              </div>
              {canEdit && (
                <Button variant="ghost" size="icon" aria-label="Change quota" onClick={() => setEditing(q)}><Pencil className="h-4 w-4" /></Button>
              )}
            </li>
          ))}
        </ul>
      </CardBody>
      {editing && (
        <QuotaModal
          propertyId={propertyId}
          quota={editing === "new" ? null : editing}
          roomTypes={roomTypes}
          onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); list.reload(); }}
        />
      )}
    </Card>
  );
}

function QuotaModal({ propertyId, quota, roomTypes, onClose, onSaved }: {
  propertyId: number; quota: Quota | null; roomTypes: RoomType[]; onClose: () => void; onSaved: () => void;
}) {
  const [f, setF] = useState({
    room_category: String(quota?.room_category ?? roomTypes[0]?.room_category ?? ""),
    rooms: String(quota?.rooms ?? 1), release_days: String(quota?.release_days ?? 2),
    valid_from: quota?.valid_from ?? "", valid_to: quota?.valid_to ?? "", note: quota?.note ?? "", is_active: quota?.is_active ?? true,
  });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const type = roomTypes.find((t) => String(t.room_category) === f.room_category);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  async function save() {
    setSaving(true);
    const body = {
      property: propertyId, room_category: Number(f.room_category), rooms: Number(f.rooms), release_days: Number(f.release_days),
      valid_from: f.valid_from || null, valid_to: f.valid_to || null, note: f.note, is_active: f.is_active,
    };
    const err = quota ? await send(`/api/govt-quotas/${quota.id}/`, "PATCH", body) : await send("/api/govt-quotas/", "POST", body);
    setSaving(false);
    setError(err);
    if (!err) onSaved();
  }

  return (
    <Modal
      title={quota ? "Change govt quota" : "Keep rooms for govt"}
      subtitle="Govt and complimentary bookings use these rooms first. Everyone else sees them as taken."
      onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={saving}>{saving ? "Saving…" : "Save"}</Button></>}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Room type">
          <Select className="w-full" value={f.room_category} onChange={set("room_category")} disabled={!!quota}>
            {roomTypes.map((t) => <option key={t.room_category} value={t.room_category}>{t.name} ({t.count})</option>)}
          </Select>
        </Field>
        <Field label={type?.sold_per_bed ? "Beds kept" : "Rooms kept"} hint={type ? `Out of ${type.count}` : undefined}>
          <Input type="number" min={0} max={type?.count} value={f.rooms} onChange={set("rooms")} />
        </Field>
        <Field label="Release to public (days before)" hint="0 = never release" className="sm:col-span-2">
          <Input type="number" min={0} max={60} value={f.release_days} onChange={set("release_days")} />
        </Field>
        <Field label="From" hint="Leave empty for always"><Input type="date" value={f.valid_from} onChange={set("valid_from")} /></Field>
        <Field label="To"><Input type="date" value={f.valid_to} onChange={set("valid_to")} /></Field>
        <Field label="Note" className="sm:col-span-2"><Input value={f.note} onChange={set("note")} placeholder="e.g. order no. of the department" /></Field>
        <div className="sm:col-span-2"><Toggle label="Quota is on" checked={f.is_active} onChange={(v) => setF({ ...f, is_active: v })} /></div>
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}
