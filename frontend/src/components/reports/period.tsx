"use client";

import { Input, Select } from "@/components/ui/input";
import { type Period, type Places, presets } from "@/lib/reports";

/** Period and place, shared by every tab of Reports and of the accounting exports. */
export function PeriodBar({ value, onChange, places, children }: { value: Period; onChange: (p: Period) => void; places: Places | null; children?: React.ReactNode }) {
  const list = presets();
  const preset = list.find((p) => p.from === value.from && p.to === value.to)?.key ?? "own";
  const many = (places?.properties.length ?? 0) > 1;
  return (
    <div className="mb-5 flex flex-wrap items-center gap-2">
      <Select aria-label="Period" value={preset} onChange={(e) => {
        const p = list.find((x) => x.key === e.target.value);
        if (p) onChange({ ...value, from: p.from, to: p.to });
      }}>
        {list.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
        <option value="own" disabled>Own dates</option>
      </Select>
      <Input type="date" className="w-40" aria-label="From" value={value.from} max={value.to} onChange={(e) => e.target.value && onChange({ ...value, from: e.target.value })} />
      <Input type="date" className="w-40" aria-label="To" value={value.to} min={value.from} onChange={(e) => e.target.value && onChange({ ...value, to: e.target.value })} />
      {many && places && (
        <Select aria-label="Cluster or guest house" className="max-w-60" value={value.place} onChange={(e) => onChange({ ...value, place: e.target.value })}>
          <option value="">All {places.properties.length} guest houses</option>
          {places.clusters.length > 1 && (
            <optgroup label="Clusters">
              {places.clusters.map((c) => <option key={c.id} value={`c${c.id}`}>{c.name}</option>)}
            </optgroup>
          )}
          <optgroup label="Guest houses">
            {places.properties.map((p) => <option key={p.id} value={`p${p.id}`}>{p.name}</option>)}
          </optgroup>
        </Select>
      )}
      {children && <div className="ml-auto flex flex-wrap gap-2">{children}</div>}
    </div>
  );
}
