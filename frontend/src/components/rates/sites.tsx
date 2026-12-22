"use client";

import { Plus } from "lucide-react";
import { useState } from "react";

import { PlaceField, RoomField } from "@/components/rates/place";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { api } from "@/lib/api";
import { addDays, toISO } from "@/lib/bookings";
import { pushToSites, type RateOptions, type Rule, type Say, type SiteMarkups } from "@/lib/rates";
import { send, useApi } from "@/lib/useApi";
import { inr } from "@/lib/utils";

const EXAMPLE = 3000;

/** The extra percent on each booking site, and limits on what the sites may sell. */
export function SitePrices({ o, say }: { o: RateOptions; say: Say }) {
  const sites = useApi<SiteMarkups>("/api/rates/sites/");
  const rules = useApi<{ results: Rule[] }>("/api/rates/rules/");
  const [draft, setDraft] = useState<Record<number, string>>({});
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const s = sites.data;

  async function save() {
    setBusy(true);
    for (const [id, v] of Object.entries(draft)) {
      const err = await send("/api/rates/sites/", "PATCH", { channel: Number(id), markup_percent: v || "0" });
      if (err) { setBusy(false); sites.reload(); return say(readable(err), true); }
    }
    await pushToSites();
    setBusy(false);
    setDraft({});
    sites.reload();
    say("Prices on the booking sites are changed at every guest house.");
  }
  async function remove(id: number) {
    const err = await send(`/api/rates/rules/${id}/remove/`, "POST", {});
    if (err) return say(readable(err), true);
    rules.reload();
    say("Rule removed.");
    void pushToSites();
  }

  return (
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <Card>
        <CardHeader title="Extra on each booking site" subtitle="Helps to cover the site's commission. Your own website should stay the cheapest." />
        <CardBody>
          {sites.error && <p className="text-sm text-bad">{sites.error}</p>}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="border-b border-line text-left text-xs uppercase tracking-wide text-mute"><th className="py-2 font-semibold">Site</th><th className="px-2 py-2 text-right font-semibold">Commission</th><th className="px-2 py-2 text-right font-semibold">Extra %</th><th className="px-2 py-2 text-right font-semibold">Guest sees</th><th className="py-2 text-right font-semibold">You keep</th></tr></thead>
              <tbody>
                {s?.sites.map((x) => {
                  const v = Number(draft[x.id] ?? x.markup_percent), price = Math.round((EXAMPLE * (1 + v / 100)) / 10) * 10, keep = price * (1 - Number(x.commission_percent) / 100);
                  return (
                    <tr key={x.id} className="border-b border-line last:border-0">
                      <td className="py-2 font-medium text-ink"><span className="mr-2 inline-block h-2.5 w-2.5 rounded-full" style={{ background: x.colour }} />{x.name}</td>
                      <td className="tabular px-2 py-2 text-right">{Number(x.commission_percent)}%</td>
                      <td className="px-2 py-2 text-right">{x.is_ota ? <Input type="number" className="ml-auto w-20 text-right" aria-label={`Extra percent on ${x.name}`} min={Number(x.min_percent)} max={Number(x.max_percent)} disabled={!s.may_edit} value={draft[x.id] ?? String(Number(x.markup_percent))} onChange={(e) => setDraft({ ...draft, [x.id]: e.target.value })} /> : "–"}</td>
                      <td className="tabular px-2 py-2 text-right">{inr(price)}</td>
                      <td className={`tabular py-2 text-right font-semibold ${keep < EXAMPLE ? "text-[#b45309]" : "text-ok"}`}>{inr(keep)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="mt-3 text-xs text-mute">Example for a {inr(EXAMPLE)} room, before GST. The site also charges GST on its commission. {!s?.may_edit && "Only head office changes this."}</p>
          {s?.may_edit && <Button className="mt-4" disabled={busy || !Object.keys(draft).length} onClick={save}>{busy ? "Saving…" : "Save"}</Button>}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Rules for booking sites" subtitle="Stop selling, ask for a minimum stay, or keep rooms back. The front desk is not affected."
          action={o.rights.change ? <Button size="sm" variant="outline" onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Add</Button> : undefined} />
        <CardBody className="divide-y divide-line pt-2">
          {rules.data?.results.map((r) => (
            <div key={r.id} className="flex items-start justify-between gap-3 py-2.5 text-sm">
              <div><p className="font-semibold text-ink">{r.text}</p><p className="text-mute">{r.unit_name}{r.note && ` · ${r.note}`}{r.created_by_name && ` · ${r.created_by_name}`}</p></div>
              {r.can_remove && <Button size="sm" variant="outline" onClick={() => remove(r.id)}>Remove</Button>}
            </div>
          ))}
          {rules.data && !rules.data.results.length && <p className="py-2 text-sm text-mute">None. Sites sell every free room, except those kept for govt.</p>}
        </CardBody>
      </Card>
      {adding && <RuleDialog o={o} onClose={() => setAdding(false)} onSaved={() => { setAdding(false); rules.reload(); say("Rule added."); void pushToSites(); }} />}
    </div>
  );
}

function RuleDialog({ o, onClose, onSaved }: { o: RateOptions; onClose: () => void; onSaved: () => void }) {
  const today = toISO(new Date());
  const [f, setF] = useState({ unit: String(o.properties.length === 1 ? o.properties[0].unit : (o.units[0]?.id ?? "")), room_category: "", channel: "", kind: "CLOSE", value: "2", start_date: today, end_date: addDays(today, 1), note: "" });
  const [error, setError] = useState<string | null>(null);
  async function save() {
    try {
      await api("/api/rates/rules/", { method: "POST", body: JSON.stringify({ ...f, unit: Number(f.unit), room_category: Number(f.room_category) || null, channel: Number(f.channel) || null, value: f.kind === "CLOSE" ? 0 : Number(f.value) }) });
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  return (
    <Modal title="Add a rule for booking sites" onClose={onClose} footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save}>Add rule</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Rule"><Select className="w-full" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="CLOSE">Stop selling</option><option value="MIN">Minimum nights</option><option value="KEEP">Keep rooms back</option></Select></Field>
        {f.kind !== "CLOSE" ? <Field label={f.kind === "MIN" ? "Nights" : "Rooms to keep"}><Input type="number" min={f.kind === "MIN" ? 2 : 1} value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} /></Field> : <span className="hidden sm:block" />}
        <PlaceField o={o} value={f.unit} onChange={(unit) => setF({ ...f, unit })} />
        <RoomField o={o} value={f.room_category} onChange={(room_category) => setF({ ...f, room_category })} />
        <Field label="Booking site" className="sm:col-span-2"><Select className="w-full" value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value })}><option value="">All booking sites</option>{o.sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></Field>
        <Field label="First night"><Input type="date" min={today} value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} /></Field>
        <Field label="Last night"><Input type="date" min={f.start_date} value={f.end_date} onChange={(e) => setF({ ...f, end_date: e.target.value })} /></Field>
        <Field label="Note" className="sm:col-span-2"><Input maxLength={200} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></Field>
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}

/** An API error such as {"markup_percent": ["..."]} as plain text. */
export function readable(err: string): string {
  try {
    return Object.values(JSON.parse(err) as Record<string, string | string[]>).flat().join(" ");
  } catch {
    return err;
  }
}
