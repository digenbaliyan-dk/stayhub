"use client";

import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/input";
import type { RateOptions } from "@/lib/rates";

/** Choose where something applies: everywhere, one cluster or one guest house. */
export function PlaceField({ o, value, onChange }: { o: RateOptions; value: string; onChange: (unit: string) => void }) {
  const of = (test: (level: number) => boolean) => o.units.filter((u) => test(u.level));
  const top = of((l) => l <= 2), clusters = of((l) => l === 3), houses = o.properties;
  return (
    <Field label="Where">
      <Select className="w-full" value={value} disabled={o.units.length < 2} onChange={(e) => onChange(e.target.value)}>
        {top.map((u) => <option key={u.id} value={u.id}>All {houses.length} guest houses</option>)}
        {clusters.length > 0 && <optgroup label="One cluster">{clusters.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</optgroup>}
        <optgroup label="One guest house">{houses.map((p) => <option key={p.unit} value={p.unit}>{p.name}</option>)}</optgroup>
      </Select>
    </Field>
  );
}

export function RoomField({ o, value, onChange, all = "All room types" }: { o: RateOptions; value: string; onChange: (id: string) => void; all?: string }) {
  return (
    <Field label="Room type">
      <Select className="w-full" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{all}</option>
        {o.room_categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
      </Select>
    </Field>
  );
}
