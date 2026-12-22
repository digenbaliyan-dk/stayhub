"use client";

import { TriangleAlert } from "lucide-react";
import { useState } from "react";

import { ChangeRow } from "@/components/rates/change-row";
import { PlaceField, RoomField } from "@/components/rates/place";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { api } from "@/lib/api";
import { addDays, toISO } from "@/lib/bookings";
import { type Preview, pushToSites, type RateChange, type RateOptions, type Say } from "@/lib/rates";
import { useApi } from "@/lib/useApi";
import { inr } from "@/lib/utils";

const range = (a: number | string, b: number | string) => (Number(a) === Number(b) ? inr(Number(a)) : `${inr(Number(a))} to ${inr(Number(b))}`);

/** Raise or lower prices for some nights: fill in, see the new prices, apply. */
export function ChangeRates({ o, property, say }: { o: RateOptions; property: number; say: Say }) {
  const today = toISO(new Date());
  const list = useApi<{ results: RateChange[] }>("/api/rates/changes/?status=PENDING,ACTIVE&current=1");
  const [f, setF] = useState({
    unit: String(o.properties.find((p) => p.id === property)?.unit ?? o.units[0]?.id ?? ""), room_category: "", applies_to: "public", mode: "pct", value: "10",
    start_date: today, end_date: addDays(today, 6), reason: "",
  });
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const limit = o.rights.limit === null ? null : Number(o.rights.limit);
  const set = (k: keyof typeof f, v: string) => { setF({ ...f, [k]: v }); if (k !== "reason") setPreview(null); };

  async function go(save: boolean) {
    setBusy(true);
    setError(null);
    say(null);
    const body = JSON.stringify({ ...f, unit: Number(f.unit), room_category: f.room_category ? Number(f.room_category) : null });
    try {
      if (!save) setPreview(await api<Preview>("/api/rates/changes/preview/", { method: "POST", body }));
      else {
        const c = await api<RateChange>("/api/rates/changes/", { method: "POST", body });
        const waiting = c.status === "ACTIVE" ? await pushToSites() : null;
        say(c.status === "PENDING" ? "Sent for approval. The price changes as soon as it is approved."
          : `Done: ${c.text}, ${c.unit_name}.${waiting === 0 ? " Booking sites are updated." : waiting ? ` ${waiting} guest houses are still waiting for the booking sites.` : ""}`);
        setPreview(null);
        list.reload();
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
    setBusy(false);
  }

  return (
    <div className="space-y-5">
      {o.rights.change && (
        <Card>
          <CardHeader title="Change prices for some nights"
            subtitle={limit === null ? "A percent is worked out on the rate card. A new head office change replaces the earlier one for the same nights; they do not add up."
              : `A percent on top of the head office price. Up to ${limit}% up or down applies at once; more than that waits for approval.`} />
          <CardBody>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <PlaceField o={o} value={f.unit} onChange={(v) => set("unit", v)} />
              <RoomField o={o} value={f.room_category} onChange={(v) => set("room_category", v)} all={f.mode === "set" ? "Choose a room type" : undefined} />
              <Field label="First night"><Input type="date" min={today} value={f.start_date} onChange={(e) => set("start_date", e.target.value)} /></Field>
              <Field label="Last night"><Input type="date" min={f.start_date} value={f.end_date} onChange={(e) => set("end_date", e.target.value)} /></Field>
              {o.rights.head_office && (
                <>
                  <Field label="Which rates">
                    <Select className="w-full" value={f.applies_to} onChange={(e) => set("applies_to", e.target.value)}><option value="public">Public rates</option><option value="govt">Govt rates</option></Select>
                  </Field>
                  <Field label="Change by">
                    <Select className="w-full" value={f.mode} onChange={(e) => set("mode", e.target.value)}><option value="pct">Percent (%)</option><option value="set">Fixed price (₹)</option></Select>
                  </Field>
                </>
              )}
              <Field label={f.mode === "pct" ? "Percent" : "Price per night (₹)"} hint={f.mode === "pct" ? "Minus to lower, for example -10" : "Before GST"}>
                <Input type="number" value={f.value} onChange={(e) => set("value", e.target.value)} />
              </Field>
              <Field label="Reason" className={o.rights.head_office ? "" : "sm:col-span-2 lg:col-span-3"}><Input value={f.reason} maxLength={200} onChange={(e) => set("reason", e.target.value)} placeholder="e.g. Nanda Devi fair" /></Field>
            </div>
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <Button variant={preview ? "outline" : "primary"} disabled={busy || !f.value} onClick={() => go(false)}>Show new prices</Button>
              {preview && <Button disabled={busy} onClick={() => go(true)}>{busy ? "Saving…" : preview.needs_approval ? "Send for approval" : "Apply"}</Button>}
              {preview?.needs_approval && <span className="text-sm text-amber-700">Above your {Number(preview.limit)}% limit: give a reason, and head office decides.</span>}
            </div>
            {error && <div className="mt-3"><ErrorNote error={error} /></div>}
            {preview && <PreviewTable p={preview} />}
          </CardBody>
        </Card>
      )}
      <Card>
        <CardHeader title="Current and coming changes" />
        <CardBody className="divide-y divide-line py-2">
          {list.error && <p className="py-2 text-sm text-bad">{list.error}</p>}
          {list.data?.results.map((c) => <ChangeRow key={c.id} c={c} say={say} onDone={list.reload} />)}
          {list.data && !list.data.results.length && <p className="py-3 text-sm text-mute">None. Every night uses the rate card.</p>}
        </CardBody>
      </Card>
    </div>
  );
}

function PreviewTable({ p }: { p: Preview }) {
  return (
    <div className="mt-4">
      {p.higher_gst > 0 && (
        <p className="mb-3 flex items-start gap-2 rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-700">
          <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" /> {p.higher_gst} room type{p.higher_gst > 1 ? "s" : ""} would move into a higher GST slab on some nights, so guests pay more tax too. Marked below.
        </p>
      )}
      <div className="max-h-80 overflow-auto rounded-xl border border-line">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-bg text-left text-xs uppercase tracking-wide text-mute">
            <tr><th className="px-4 py-2 font-semibold">Guest house</th><th className="px-3 py-2 font-semibold">Room type</th><th className="px-3 py-2 text-right font-semibold">Now</th><th className="px-4 py-2 text-right font-semibold">New</th></tr>
          </thead>
          <tbody>
            {p.rows.map((r) => (
              <tr key={`${r.property}-${r.room_category}`} className="border-t border-line">
                <td className="px-4 py-2 font-medium text-ink">{r.property_name}</td>
                <td className="px-3 py-2">{r.room_name}</td>
                <td className="tabular px-3 py-2 text-right text-mute">{range(r.now_min, r.now_max)}</td>
                <td className="tabular px-4 py-2 text-right font-semibold text-ink">{range(r.new_min, r.new_max)}{r.higher_gst && <span className="block text-xs font-medium text-amber-700">higher GST</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
