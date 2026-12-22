"use client";

import { Pencil, Plus } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field, Toggle } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { fmtDate } from "@/lib/bookings";
import { type CardRow, pushToSites, type RateCard as Data, type RateOptions, type Say, type Season } from "@/lib/rates";
import { send, useApi } from "@/lib/useApi";
import { inr } from "@/lib/utils";

/** The lasting prices of every guest house, and the seasons. Head office changes them. */
export function RateCardTab({ o, say, reloadOptions }: { o: RateOptions; say: Say; reloadOptions: () => void }) {
  const card = useApi<Data>("/api/rates/card/");
  const [govt, setGovt] = useState(false);
  const [find, setFind] = useState("");
  const [edit, setEdit] = useState<Data["properties"][number] | null>(null);
  const [season, setSeason] = useState<Season | "new" | null>(null);
  const rows = (card.data?.properties ?? []).filter((p) => p.property_name.toLowerCase().includes(find.toLowerCase()));
  const may = !!card.data?.may_edit;

  return (
    <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_20rem]">
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-2 p-4">
          {o.properties.length > 5 && <Input className="w-56" placeholder="Find a guest house" value={find} onChange={(e) => setFind(e.target.value)} />}
          <Select aria-label="Which rates" value={govt ? "govt" : "public"} onChange={(e) => setGovt(e.target.value === "govt")}><option value="public">Public rates</option><option value="govt">Govt rates</option></Select>
          <span className="text-sm text-mute">Per night, all year, before GST</span>
        </div>
        {card.error && <p className="px-5 pb-4 text-sm text-bad">{card.error}</p>}
        <div className="overflow-x-auto border-t border-line">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-2.5 font-semibold">Guest house</th>
                {o.room_categories.map((c) => <th key={c.id} className="px-3 py-2.5 text-right font-semibold">{c.name}</th>)}
                <th className="px-3 py-2.5" />
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => {
                const seasons = new Set(p.rows.filter((r) => r.season && r.public !== null).map((r) => r.season));
                return (
                  <tr key={p.property} className="border-b border-line last:border-0">
                    <td className="px-5 py-2.5 font-medium text-ink">{p.property_name}<span className="block text-xs font-normal text-mute">{p.cluster}{seasons.size > 0 && ` · ${seasons.size} season price${seasons.size > 1 ? "s" : ""}`}</span></td>
                    {o.room_categories.map((c) => {
                      const r = p.rows.find((x) => x.room_category === c.id && x.season === null);
                      const v = r && (govt ? r.govt : r.public);
                      return <td key={c.id} className="tabular px-3 py-2.5 text-right">{!r ? <span className="text-mute">–</span> : v === null ? <span className="text-bad">not set</span> : inr(Number(v))}</td>;
                    })}
                    <td className="px-3 py-2.5 text-right"><Button size="sm" variant="outline" onClick={() => setEdit(p)}>{may ? "Change" : "Open"}</Button></td>
                  </tr>
                );
              })}
              {card.data && !rows.length && <tr><td colSpan={9} className="px-5 py-8 text-center text-mute">None.</td></tr>}
            </tbody>
          </table>
        </div>
      </Card>

      <Card>
        <CardHeader title="Seasons" subtitle="A guest house may have its own price in a season." action={may ? <Button size="sm" variant="outline" onClick={() => setSeason("new")}><Plus className="h-4 w-4" /> Add</Button> : undefined} />
        <CardBody className="divide-y divide-line pt-2">
          {o.seasons.map((s) => (
            <div key={s.id} className="flex items-start justify-between gap-2 py-2.5 text-sm">
              <div>
                <p className="font-semibold text-ink">{s.name} {!s.is_active ? <Badge>Off</Badge> : s.kind === "peak" ? <Badge tone="amber">Peak</Badge> : s.kind === "off" ? <Badge tone="blue">Off-season</Badge> : null}</p>
                <p className="text-xs text-mute">{fmtDate(s.start_date)} to {fmtDate(s.end_date)}</p>
              </div>
              {may && <Button variant="ghost" size="icon" aria-label={`Change ${s.name}`} onClick={() => setSeason(s)}><Pencil className="h-4 w-4" /></Button>}
            </div>
          ))}
          {!o.seasons.length && <p className="py-2 text-sm text-mute">None yet.</p>}
          {!may && <p className="pt-3 text-xs text-mute">Only head office changes the rate card and seasons. For some nights, use Change prices.</p>}
        </CardBody>
      </Card>

      {edit && <EditCard key={edit.property} p={edit} o={o} may={may} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); card.reload(); say(`Rate card of ${edit.property_name} saved.`); void pushToSites(); }} />}
      {season && <SeasonDialog s={season === "new" ? null : season} onClose={() => setSeason(null)} onSaved={() => { setSeason(null); reloadOptions(); say("Season saved. Set its prices under Change, for each guest house."); void pushToSites(); }} />}
    </div>
  );
}

const text = (v: CardRow["public"]) => (v === null ? "" : String(Number(v)));

function EditCard({ p, o, may, onClose, onSaved }: { p: Data["properties"][number]; o: RateOptions; may: boolean; onClose: () => void; onSaved: () => void }) {
  const [season, setSeason] = useState<number | null>(null);
  const [draft, setDraft] = useState<Record<string, { public: string; govt: string; extra_adult: string }>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const cats = p.rows.filter((r) => r.season === null).map((r) => r.room_category);
  const get = (cat: number) => {
    const r = p.rows.find((x) => x.room_category === cat && x.season === season);
    return draft[`${cat}/${season ?? ""}`] ?? { public: text(r?.public ?? null), govt: text(r?.govt ?? null), extra_adult: r ? text(r.extra_adult) : season ? text(p.rows.find((x) => x.room_category === cat && x.season === null)!.extra_adult) : "0" };
  };

  async function save() {
    setBusy(true);
    const rows = Object.entries(draft).map(([k, v]) => {
      const [cat, s] = k.split("/");
      return { room_category: Number(cat), season: s ? Number(s) : null, public: v.public === "" ? null : v.public, govt: v.govt === "" ? null : v.govt, extra_adult: v.extra_adult || "0" };
    });
    const err = rows.length ? await send(`/api/rates/card/${p.property}/`, "PUT", rows) : null;
    setBusy(false);
    setError(err);
    if (!err) onSaved();
  }

  return (
    <Modal wide title={`Rate card: ${p.property_name}`} subtitle="Price per room (or dorm bed) per night, before GST" onClose={onClose}
      footer={may ? <><Button variant="outline" onClick={onClose}>Cancel</Button><Button disabled={busy || !Object.keys(draft).length} onClick={save}>{busy ? "Saving…" : "Save"}</Button></> : <Button variant="outline" onClick={onClose}>Close</Button>}>
      <Field label="Prices for" hint={season ? "Leave a price empty to use the all-year price in this season." : undefined} className="mb-4 max-w-xs">
        <Select className="w-full" value={season ?? ""} onChange={(e) => setSeason(Number(e.target.value) || null)}>
          <option value="">All year</option>
          {o.seasons.filter((s) => s.is_active).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </Select>
      </Field>
      <table className="w-full text-sm">
        <thead><tr className="text-left text-xs uppercase tracking-wide text-mute"><th className="py-2 font-semibold">Room type</th><th className="px-2 py-2 font-semibold">Public (₹)</th><th className="px-2 py-2 font-semibold">Govt (₹)</th><th className="px-2 py-2 font-semibold">Extra adult (₹)</th></tr></thead>
        <tbody>
          {cats.map((cat) => {
            const v = get(cat), name = o.room_categories.find((c) => c.id === cat)?.name ?? "Room";
            return (
              <tr key={cat} className="border-t border-line">
                <td className="py-2 pr-2 font-medium text-ink">{name}</td>
                {(["public", "govt", "extra_adult"] as const).map((k) => (
                  <td key={k} className="px-2 py-2"><Input type="number" min={0} className="min-w-20" aria-label={`${name} ${k.replace("_", " ")}`} disabled={!may} value={v[k]} onChange={(e) => setDraft({ ...draft, [`${cat}/${season ?? ""}`]: { ...v, [k]: e.target.value } })} /></td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}

function SeasonDialog({ s, onClose, onSaved }: { s: Season | null; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ name: s?.name ?? "", kind: s?.kind ?? "peak", start_date: s?.start_date ?? "", end_date: s?.end_date ?? "", is_active: s?.is_active ?? true });
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const err = await send(s ? `/api/rates/seasons/${s.id}/` : "/api/rates/seasons/", s ? "PATCH" : "POST", f);
    setError(err);
    if (!err) onSaved();
  }
  return (
    <Modal title={s ? `Change ${s.name}` : "Add a season"} onClose={onClose} footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!f.name || !f.start_date || !f.end_date}>Save</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="e.g. Peak summer" /></Field>
        <Field label="Kind"><Select className="w-full" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as Season["kind"] })}><option value="peak">Peak</option><option value="normal">Normal</option><option value="off">Off-season</option></Select></Field>
        <Field label="First night"><Input type="date" value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} /></Field>
        <Field label="Last night"><Input type="date" value={f.end_date} onChange={(e) => setF({ ...f, end_date: e.target.value })} /></Field>
        {s && <div className="sm:col-span-2"><Toggle label="Season is on" hint="Off = the all-year price applies on these dates" checked={f.is_active} onChange={(v) => setF({ ...f, is_active: v })} /></div>}
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}
