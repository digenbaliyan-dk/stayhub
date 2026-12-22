"use client";

import { ArrowLeft } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field, Toggle } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { type ChannelOverview, type House, type Mapping, pushToSites, type Say } from "@/lib/rates";
import { send, useApi } from "@/lib/useApi";

type Pick = { house: House; site: ChannelOverview["sites"][number] };

/** Which code each guest house and room has on each booking site. */
export function RoomMapping({ d, say }: { d: ChannelOverview; say: Say }) {
  const list = useApi<{ houses: House[] }>("/api/channels/houses/");
  const [find, setFind] = useState("");
  const [pick, setPick] = useState<Pick | null>(null);
  const rows = (list.data?.houses ?? []).filter((h) => h.name.toLowerCase().includes(find.toLowerCase()));

  if (pick) return <Editor key={`${pick.house.id}-${pick.site.id}`} {...pick} back={() => setPick(null)} onSaved={(t) => { setPick(null); say(t); list.reload(); }} />;
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-3 p-4">
        <Input className="w-56" placeholder="Find a guest house" value={find} onChange={(e) => setFind(e.target.value)} />
        <p className="text-sm text-mute">Room types mapped on each site. Click a number to see or change the codes.</p>
      </div>
      {list.error && <p className="px-5 pb-4 text-sm text-bad">{list.error}</p>}
      <div className="overflow-x-auto border-t border-line">
        <table className="w-full text-sm">
          <thead><tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute"><th className="px-5 py-2.5 font-semibold">Guest house</th>{d.sites.map((s) => <th key={s.id} className="px-3 py-2.5 text-center font-semibold">{s.name}</th>)}<th className="px-5 py-2.5 font-semibold">Updates</th></tr></thead>
          <tbody>
            {rows.map((h) => (
              <tr key={h.id} className="border-b border-line last:border-0">
                <td className="px-5 py-2 font-medium text-ink">{h.name}<span className="block text-xs font-normal text-mute">{h.cluster}</span></td>
                {d.sites.map((s) => {
                  const m = h.sites[s.id], full = !!m && m.rooms >= h.room_types;
                  return (
                    <td key={s.id} className="px-3 py-2 text-center">
                      <button onClick={() => setPick({ house: h, site: s })} aria-label={`${h.name} on ${s.name}`} className={`tabular rounded-lg border border-line px-2.5 py-1 font-semibold hover:border-acc ${!m ? "text-mute" : !m.is_on ? "text-mute line-through" : full ? "text-ok" : "text-[#b45309]"}`}>{m?.rooms ?? 0}/{h.room_types}</button>
                    </td>
                  );
                })}
                <td className="px-5 py-2">{h.error ? <span title={h.error}><Badge tone="red">Failed</Badge></span> : h.waiting ? <Badge tone="amber">Waiting</Badge> : h.last_ok ? <Badge tone="green">Up to date</Badge> : <Badge>Not sent</Badge>}</td>
              </tr>
            ))}
            {list.data && !rows.length && <tr><td colSpan={9} className="px-5 py-8 text-center text-mute">None.</td></tr>}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function Editor({ house, site, back, onSaved }: Pick & { back: () => void; onSaved: (text: string) => void }) {
  const q = useApi<Mapping>(`/api/channels/mapping/?property=${house.id}&channel=${site.id}`);
  const [draft, setDraft] = useState<Mapping | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const m = draft ?? q.data;
  if (!m) return <p className="text-sm text-mute">{q.error ?? "Loading…"}</p>;
  const row = (i: number, v: Partial<Mapping["rows"][number]>) => setDraft({ ...m, rows: m.rows.map((r, j) => (j === i ? { ...r, ...v } : r)) });

  async function save() {
    setBusy(true);
    const err = await send("/api/channels/mapping/", "PUT", m);
    if (!err) await pushToSites();
    setBusy(false);
    setError(err);
    if (!err) onSaved(`${house.name} on ${site.name} saved.`);
  }

  return (
    <Card>
      <CardHeader title={`${house.name} on ${site.name}`} subtitle={`Copy the codes from your ${site.name} hotel account. A room without codes is not sold there.`} action={<Button size="sm" variant="ghost" onClick={back}><ArrowLeft className="h-4 w-4" /> All guest houses</Button>} />
      <CardBody>
        <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:max-w-2xl">
          <Field label="Hotel code"><Input value={m.hotel_code} disabled={!m.may_edit} onChange={(e) => setDraft({ ...m, hotel_code: e.target.value })} /></Field>
          <Toggle label={`Sell on ${site.name}`} hint="Off = shown as sold out there" checked={m.is_on} disabled={!m.may_edit} onChange={(is_on) => setDraft({ ...m, is_on })} />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="border-b border-line text-left text-xs uppercase tracking-wide text-mute"><th className="py-2 font-semibold">Room type</th><th className="px-3 py-2 font-semibold">Meals</th><th className="px-3 py-2 font-semibold">Room code</th><th className="px-3 py-2 font-semibold">Rate code</th><th className="px-3 py-2 font-semibold">Selling</th></tr></thead>
            <tbody>
              {m.rows.map((r, i) => (
                <tr key={`${r.room_category}-${r.meal_plan}`} className="border-b border-line last:border-0">
                  <td className="py-2 font-medium text-ink">{r.room_name} <span className="font-normal text-mute">({r.count})</span></td>
                  <td className="px-3 py-2">{r.meal_name}</td>
                  <td className="px-3 py-2"><Input className="min-w-32" aria-label={`${r.room_name} ${r.meal_name} room code`} value={r.ota_room_id} disabled={!m.may_edit} onChange={(e) => row(i, { ota_room_id: e.target.value })} /></td>
                  <td className="px-3 py-2"><Input className="min-w-24" aria-label={`${r.room_name} ${r.meal_name} rate code`} value={r.ota_rate_id} disabled={!m.may_edit} onChange={(e) => row(i, { ota_rate_id: e.target.value })} /></td>
                  <td className="px-3 py-2"><input type="checkbox" className="h-4 w-4 accent-[var(--acc)]" aria-label={`Sell ${r.room_name} ${r.meal_name}`} checked={r.sync_on} disabled={!m.may_edit || !r.ota_room_id} onChange={(e) => row(i, { sync_on: e.target.checked })} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {m.may_edit && <Button className="mt-4" disabled={busy || !draft} onClick={save}>{busy ? "Saving…" : "Save"}</Button>}
        <div className="mt-3"><ErrorNote error={error} /></div>
      </CardBody>
    </Card>
  );
}
