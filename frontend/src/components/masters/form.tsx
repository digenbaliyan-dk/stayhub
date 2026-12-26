"use client";

import { Plus, X } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ErrorNote, Field, Toggle } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

type Option = { id: number | string; label: string; used?: boolean };
type FormField = {
  name: string; label: string; help: string; required: boolean; nullable: boolean; locked: boolean; fixed: boolean;
  type: "text" | "textarea" | "email" | "integer" | "decimal" | "date" | "time" | "bool" | "choice" | "link" | "links" | "json" | "file";
  default: unknown; max_length: number | null; decimals?: number; min?: number | null; options?: Option[];
};
export type FormInfo = { name: string; can_add: boolean; can_edit: boolean; searchable: boolean; fields: FormField[] };
type Row = Record<string, unknown> & { id: number; label: string };
type Slab = { days_before: number | string; refund_percent: number | string };

const LABELS: Record<string, string> = { is_active: "In use", valid_from: "Valid from", valid_to: "Valid to", slabs: "Refund when cancelled" };
const HINTS: Record<string, string> = {
  is_active: "Switch off instead of deleting. Old records keep it.",
  valid_from: "Leave empty for always.",
  valid_to: "Leave empty for no end.",
};

function start(f: FormField, row: Row | null): unknown {
  const v = row ? row[f.name] : f.default;
  if (f.type === "bool") return !!v;
  if (f.type === "links" || f.type === "json") return v ?? [];
  if (f.type === "file") return null;
  if (f.type === "time") return String(v ?? "").slice(0, 5);
  return v === null || v === undefined ? "" : String(v);
}

function toSend(f: FormField, v: unknown): unknown {
  if (f.type === "json") return (v as Slab[]).map((s) => ({ days_before: Number(s.days_before), refund_percent: Number(s.refund_percent) }));
  if (f.type === "bool" || f.type === "links") return v;
  if (v !== "") return v;
  // An empty box means "nothing" for a number, date or link, and "" for text.
  if (f.nullable) return null;
  if (["integer", "decimal", "time"].includes(f.type)) return f.default ?? null;
  return "";
}

/** The code that is offered while the name is typed: "Hill View" gives HILL-VIEW. */
const codeFrom = (name: string, max: number) => name.toUpperCase().replace(/[^A-Z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, max);

/** Add or change one row of any master. The server says which fields there are. */
export function MasterForm({ info, endpoint, row, onClose, onSaved }: { info: FormInfo; endpoint: string; row: Row | null; onClose: () => void; onSaved: (label: string) => void }) {
  const [f, setF] = useState<Record<string, unknown>>(() => Object.fromEntries(info.fields.map((x) => [x.name, start(x, row)])));
  const [ownCode, setOwnCode] = useState(false);
  const [saved, setSaved] = useState<Row | null>(row);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const off = (x: FormField) => x.locked || (x.fixed && !!row);
  const set = (x: FormField, v: unknown) => {
    const next = { ...f, [x.name]: v };
    const code = info.fields.find((y) => y.name === "code");
    if (x.name === "code") setOwnCode(true);
    if (x.name === "name" && code && !row && !ownCode) next.code = codeFrom(String(v), Math.min(code.max_length ?? 20, 20));
    setF(next);
  };
  const missing = info.fields.filter((x) => x.required && !off(x) && x.type !== "links" && x.type !== "file" && f[x.name] === "").map((x) => LABELS[x.name] ?? x.label);

  async function save() {
    setBusy(true);
    setError(null);
    const body = Object.fromEntries(info.fields.filter((x) => x.type !== "file" && !off(x)).map((x) => [x.name, toSend(x, f[x.name])]));
    try {
      const r = await api<Row>(saved ? `${endpoint}${saved.id}/` : endpoint, { method: saved ? "PATCH" : "POST", body: JSON.stringify(body) });
      setSaved(r); // if the picture below fails, saving again must not add a second row
      const files = info.fields.filter((x) => x.type === "file" && f[x.name]);
      if (files.length) {
        const data = new FormData();
        for (const x of files) data.append(x.name, f[x.name] as File);
        await api(`${endpoint}${r.id}/`, { method: "PATCH", body: data });
      }
      onSaved(r.label);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <Modal wide title={row ? `Change ${row.label}` : `Add: ${info.name}`} onClose={onClose}
      subtitle={missing.length ? `Needed: ${missing.join(", ")}` : undefined}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={busy || missing.length > 0} onClick={save}>{busy ? "Saving…" : "Save"}</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        {info.fields.map((x) => (
          <Entry key={x.name} x={x} value={f[x.name]} saved={row ? String(row[x.name]) : undefined} disabled={off(x)} onChange={(v) => set(x, v)}
            now={row ? (row[`${x.name}_name`] as string | undefined) : undefined}
            hint={x.fixed ? (row ? "Cannot change after it is saved." : x.name === "code" ? "A short code of its own." : x.help) : (HINTS[x.name] ?? x.help)} />
        ))}
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}

function Entry({ x, value, saved, disabled, now, hint, onChange }: { x: FormField; value: unknown; saved?: string; disabled: boolean; now?: string; hint: string; onChange: (v: unknown) => void }) {
  const label = LABELS[x.name] ?? x.label;
  const text = String(value ?? "");
  const change = (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => onChange(e.target.value);
  if (x.type === "bool") return <Toggle label={label} hint={hint} checked={!!value} disabled={disabled} onChange={onChange} />;
  if (x.type === "links") return <Links label={label} hint={hint} options={x.options ?? []} value={value as number[]} disabled={disabled} onChange={onChange} />;
  if (x.type === "json") return <Slabs label={label} value={value as Slab[]} onChange={onChange} />;

  // `saved` is the value this row came with: it counts as used, but only by this row.
  const options = (x.options ?? []).filter((o) => !o.used || String(o.id) === saved);
  const wide = x.type === "textarea";
  return (
    <Field label={x.required ? `${label} *` : label} hint={x.type === "link" && x.required && !options.length ? "Nothing to choose yet. Add it in its own list first." : hint || undefined} locked={x.locked} className={wide ? "sm:col-span-2" : undefined}>
      {x.type === "choice" || x.type === "link" ? (
        <Select className="w-full" value={text} disabled={disabled} onChange={change}>
          {(!x.required || !text) && <option value="">{x.required ? "Choose" : "–"}</option>}
          {text && !options.some((o) => String(o.id) === text) && <option value={text}>{now ?? text}</option>}
          {options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
        </Select>
      ) : wide ? (
        <Textarea value={text} disabled={disabled} onChange={change} />
      ) : x.type === "file" ? (
        <Input type="file" accept="image/*" className="py-1.5" disabled={disabled} onChange={(e) => onChange(e.target.files?.[0] ?? null)} />
      ) : (
        <Input
          type={x.type === "integer" || x.type === "decimal" ? "number" : x.type}
          step={x.type === "decimal" ? 1 / 10 ** (x.decimals ?? 2) : undefined}
          min={x.min ?? undefined} maxLength={x.max_length ?? undefined} value={text} disabled={disabled} onChange={change}
        />
      )}
    </Field>
  );
}

/** Tick any number of rows of another master. */
function Links({ label, hint, options, value, disabled, onChange }: { label: string; hint: string; options: Option[]; value: number[]; disabled: boolean; onChange: (v: number[]) => void }) {
  return (
    <div className="sm:col-span-2" role="group" aria-label={label}>
      <p className="mb-1.5 text-[13px] font-semibold text-ink">{label}</p>
      <div className="flex max-h-40 flex-wrap gap-2 overflow-y-auto">
        {options.map((o) => {
          const on = value.includes(Number(o.id));
          return (
            <button key={o.id} type="button" aria-pressed={on} disabled={disabled}
              onClick={() => onChange(on ? value.filter((v) => v !== Number(o.id)) : [...value, Number(o.id)])}
              className={cn("rounded-full border px-3 py-1.5 text-sm transition disabled:opacity-60", on ? "border-acc bg-acc-soft font-semibold text-acc" : "border-line text-mute hover:bg-bg")}>
              {o.label}
            </button>
          );
        })}
        {!options.length && <p className="text-sm text-mute">Nothing to choose yet.</p>}
      </div>
      {hint && <p className="mt-1 text-xs text-mute">{hint}</p>}
    </div>
  );
}

/** The steps of a cancellation policy: how much goes back, by days before arrival. */
function Slabs({ label, value, onChange }: { label: string; value: Slab[]; onChange: (v: Slab[]) => void }) {
  const set = (i: number, v: Partial<Slab>) => onChange(value.map((s, n) => (n === i ? { ...s, ...v } : s)));
  return (
    <div className="sm:col-span-2" role="group" aria-label={label}>
      <p className="mb-1.5 text-[13px] font-semibold text-ink">{label}</p>
      <div className="space-y-2">
        {value.map((s, i) => (
          <div key={i} className="flex flex-wrap items-center gap-2 text-sm text-ink">
            <Input type="number" min={0} className="w-20" aria-label="Days before arrival" value={s.days_before} onChange={(e) => set(i, { days_before: e.target.value })} />
            days or more before arrival: give back
            <Input type="number" min={0} max={100} className="w-20" aria-label="Refund percent" value={s.refund_percent} onChange={(e) => set(i, { refund_percent: e.target.value })} /> %
            <Button type="button" variant="ghost" size="icon" aria-label="Remove this line" onClick={() => onChange(value.filter((_, n) => n !== i))}><X className="h-4 w-4" /></Button>
          </div>
        ))}
        <Button type="button" size="sm" variant="outline" onClick={() => onChange([...value, { days_before: 0, refund_percent: 0 }])}><Plus className="h-4 w-4" /> Add a line</Button>
      </div>
      <p className="mt-1 text-xs text-mute">With no line, nothing is given back.</p>
    </div>
  );
}
