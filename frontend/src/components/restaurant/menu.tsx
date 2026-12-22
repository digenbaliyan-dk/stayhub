"use client";

import { Pencil, Plus } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field, Toggle } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { type MenuRow, type ROptions, type Table, call } from "@/lib/restaurant";
import { useApi } from "@/lib/useApi";
import { cn, inr2 } from "@/lib/utils";

import { type Say, VegMark } from "./common";

/** The menu of this guest house. Staff mark dishes sold out; managers set prices and add dishes and tables. */
export function MenuAdmin({ o, property, say, onTables }: { o: ROptions; property: number; say: Say; onTables: () => void }) {
  const menu = useApi<{ items: MenuRow[] }>(`/api/restaurant/menu/?property=${property}&all=1`);
  const tables = useApi<{ tables: Table[] }>(`/api/restaurant/tables/?property=${property}`);
  const [edit, setEdit] = useState<MenuRow | "new" | null>(null);
  const [table, setTable] = useState<Table | "new" | null>(null);
  const items = menu.data?.items ?? [];
  const cats = [...new Map(items.map((m) => [m.category, m.category_name])).entries()];
  const r = o.rights;
  async function soldOut(m: MenuRow) {
    const [, err] = await call(`/api/restaurant/menu/${m.id}/here/`, "POST", { property, sold_out: !m.sold_out });
    say(err ?? (m.sold_out ? `${m.name} is back on the menu.` : `${m.name} is sold out for today. It comes back tomorrow.`), !!err);
    menu.reload();
  }
  return (
    <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
      <Card className="overflow-hidden">
        <CardHeader title="Menu" subtitle="Prices before GST. The standard menu is the same at every guest house; each can set its own price or add dishes."
          action={r.manage && <Button size="sm" className="shrink-0 whitespace-nowrap" onClick={() => setEdit("new")}><Plus className="h-4 w-4" /> Add dish</Button>} />
        {menu.error && <p className="px-5 pt-3 text-sm text-bad">{menu.error}</p>}
        <CardBody className="space-y-5">
          {cats.map(([id, name]) => (
            <section key={id}>
              <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-mute">{name}</h3>
              {items.filter((m) => m.category === id).map((m) => (
                <div key={m.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line py-2 text-sm last:border-0">
                  <VegMark veg={m.is_veg} />
                  <span className={cn("min-w-40 flex-1 font-medium", m.offered ? "text-ink" : "text-mute")}>{m.name}{m.name_hi && ` · ${m.name_hi}`}
                    {!m.standard && <Badge className="ml-2" tone="blue">Only here</Badge>}
                    {!m.offered && <Badge className="ml-2">Not offered</Badge>}
                  </span>
                  <span className="tabular w-24 text-right text-ink">{inr2(m.price)}{m.own_price && <span className="block text-xs text-mute">standard {inr2(m.base_price)}</span>}</span>
                  {r.work && m.offered && <Button size="sm" variant={m.sold_out ? "primary" : "outline"} className="w-28" onClick={() => soldOut(m)}>{m.sold_out ? "Back on sale" : "Sold out"}</Button>}
                  {r.manage && <Button size="sm" variant="ghost" aria-label={`Change ${m.name}`} onClick={() => setEdit(m)}><Pencil className="h-4 w-4" /></Button>}
                </div>
              ))}
            </section>
          ))}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Tables" action={r.manage && <Button size="sm" onClick={() => setTable("new")}><Plus className="h-4 w-4" /> Add</Button>} />
        <CardBody className="grid grid-cols-3 gap-2">
          {tables.data?.tables.map((t) => (
            <button key={t.id} disabled={!r.manage} onClick={() => setTable(t)} className={cn("rounded-xl border border-line px-2 py-2 text-left enabled:hover:border-acc", !t.is_active && "opacity-50")}>
              <b className="block truncate text-ink">{t.name}</b><span className="text-xs text-mute">{t.is_active ? `${t.seats} seats` : "off"}</span>
            </button>
          ))}
        </CardBody>
      </Card>
      {edit && <DishDialog o={o} property={property} m={edit === "new" ? null : edit} onClose={() => setEdit(null)} onDone={(t) => { setEdit(null); say(t); menu.reload(); }} />}
      {table && <TableDialog property={property} t={table === "new" ? null : table} onClose={() => setTable(null)} onDone={() => { setTable(null); say("Tables updated."); tables.reload(); onTables(); }} />}
    </div>
  );
}

function DishDialog({ o, property, m, onClose, onDone }: { o: ROptions; property: number; m: MenuRow | null; onClose: () => void; onDone: (msg: string) => void }) {
  // The dish itself may be changed by its owner: head office for the standard menu, else this guest house.
  const owner = !m || !m.standard || o.rights.standard_menu;
  const [category, setCategory] = useState(String(m?.category ?? o.categories[0]?.id ?? ""));
  const [name, setName] = useState(m?.name ?? "");
  const [hindi, setHindi] = useState(m?.name_hi ?? "");
  const [veg, setVeg] = useState(m?.is_veg ?? true);
  const [price, setPrice] = useState(m ? String(m.base_price) : "");
  const [everywhere, setEverywhere] = useState(false);
  const [here, setHere] = useState(m?.own_price ? String(m.price) : "");
  const [offered, setOffered] = useState(m?.offered ?? true);
  const [error, setError] = useState<string | null>(null);
  async function save() {
    if (owner) {
      const body = { category: Number(category), name, name_hi: hindi, is_veg: veg, price };
      const [, err] = m
        ? await call(`/api/restaurant/menu/${m.id}/`, "PATCH", body)
        : await call("/api/restaurant/menu/", "POST", { ...body, property: everywhere ? null : property });
      if (err) return setError(err);
    }
    if (m) {
      const [, err] = await call(`/api/restaurant/menu/${m.id}/here/`, "POST", { property, offered, ...(m.standard ? { price: here || null } : {}) });
      if (err) return setError(err);
    }
    onDone(`${name} saved.`);
  }
  return (
    <Modal title={m ? m.name : "Add a dish"} subtitle={m?.standard ? "Standard menu" : m ? "Only at this guest house" : undefined} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!name.trim() || !(Number(price) > 0)} onClick={save}>Save</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Name" locked={!owner}><Input disabled={!owner} value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Name in Hindi" locked={!owner}><Input disabled={!owner} value={hindi} onChange={(e) => setHindi(e.target.value)} placeholder="Optional" /></Field>
        <Field label="Section" locked={!owner}>
          <Select className="w-full" disabled={!owner} value={category} onChange={(e) => setCategory(e.target.value)}>
            {o.categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </Select>
        </Field>
        <Field label={m?.standard ? "Standard price (₹)" : "Price (₹)"} locked={!owner} hint="Before GST"><Input disabled={!owner} type="number" min={0} step="0.01" value={price} onChange={(e) => setPrice(e.target.value)} /></Field>
        {m?.standard && <Field label="Price here (₹)" hint="Leave empty to use the standard price"><Input type="number" min={0} step="0.01" value={here} onChange={(e) => setHere(e.target.value)} /></Field>}
        <div className="space-y-3 sm:col-span-2">
          <Toggle label="Vegetarian" checked={veg} disabled={!owner} onChange={setVeg} />
          {m && <Toggle label="Offered at this guest house" checked={offered} onChange={setOffered} />}
          {!m && o.rights.standard_menu && <Toggle label="Add to the standard menu" hint="Every guest house will offer it." checked={everywhere} onChange={setEverywhere} />}
          <ErrorNote error={error} />
        </div>
      </div>
    </Modal>
  );
}

function TableDialog({ property, t, onClose, onDone }: { property: number; t: Table | null; onClose: () => void; onDone: () => void }) {
  const [name, setName] = useState(t?.name ?? "");
  const [seats, setSeats] = useState(String(t?.seats ?? 4));
  const [active, setActive] = useState(t?.is_active ?? true);
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const body = { name, seats: Number(seats), is_active: active };
    const [, err] = t ? await call(`/api/restaurant/tables/${t.id}/`, "PATCH", body) : await call("/api/restaurant/tables/", "POST", { ...body, property });
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal title={t ? `Table ${t.name}` : "Add a table"} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!name.trim() || !(Number(seats) > 0)} onClick={save}>Save</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Number or name"><Input maxLength={20} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. 13 or Garden 1" /></Field>
        <Field label="Seats"><Input type="number" min={1} value={seats} onChange={(e) => setSeats(e.target.value)} /></Field>
        <div className="space-y-3 sm:col-span-2">
          {t && <Toggle label="In use" checked={active} onChange={setActive} />}
          <ErrorNote error={error} />
        </div>
      </div>
    </Modal>
  );
}
