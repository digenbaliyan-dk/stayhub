"use client";

import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import type { Billing, Say } from "@/lib/super-admin";
import { send, useApi } from "@/lib/useApi";
import { inr } from "@/lib/utils";

export function BillingSettings({ say }: { say: Say }) {
  const b = useApi<Billing>("/api/super-admin/billing/");
  if (!b.data) return <p className={b.error ? "text-sm text-bad" : "text-sm text-mute"}>{b.error ?? "Loading…"}</p>;
  return (
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <Tax key={JSON.stringify(b.data.tax)} rows={b.data.tax} onSaved={() => { say("GST rates saved. New bookings and charges use them from now on."); b.reload(); }} />
      <Profile key={JSON.stringify(b.data.profile)} d={b.data} onSaved={() => { say("Organisation details saved."); b.reload(); }} />
      <Card className="lg:col-span-2">
        <CardHeader title="Kept on other pages" />
        <CardBody className="grid gap-3 pt-3 text-sm text-mute sm:grid-cols-3">
          <p><Link href="/masters" className="font-semibold text-acc">Masters</Link>: cancellation and refund policies, payment modes, charge heads and SAC codes.</p>
          <p><Link href="/properties" className="font-semibold text-acc">Properties</Link>: check-in and check-out times, and a GSTIN for one guest house.</p>
          <p><Link href="/accounts" className="font-semibold text-acc">Accounts & tax</Link>: ledger names for Tally and the state system.</p>
        </CardBody>
      </Card>
    </div>
  );
}

const LABEL = { food: "Food", other: "Other services" };

function Tax({ rows, onSaved }: { rows: Billing["tax"]; onSaved: () => void }) {
  const [f, setF] = useState(() => rows.map((r) => ({ percent: String(Number(r.percent)), up_to: r.up_to ? String(Math.floor(Number(r.up_to))) : "" })));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (i: number, v: Partial<(typeof f)[number]>) => setF(f.map((x, n) => (n === i ? { ...x, ...v } : x)));
  const rooms = rows.filter((r) => r.type === "room").length;
  const bad = f.some((x, i) => x.percent === "" || (rows[i].type === "room" && i < rooms - 1 && !x.up_to));
  async function save() {
    setBusy(true);
    const err = await send("/api/super-admin/billing/", "PUT", { tax: rows.map((r, i) => ({ id: r.id, percent: f[i].percent, up_to: r.type === "room" && f[i].up_to ? f[i].up_to : null })) });
    setBusy(false);
    setError(err);
    if (!err) onSaved();
  }
  return (
    <Card>
      <CardHeader title="GST rates" subtitle="The total percent. Bills show half as CGST and half as SGST." />
      <CardBody>
        <div className="space-y-3">
          {rows.map((r, i) => {
            const last = i === rooms - 1;
            const below = i > 0 ? f[i - 1].up_to : "";
            return (
              <div key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm text-ink">
                {r.type !== "room" ? <span className="flex-1">{rows.filter((x) => x.type === r.type).length > 1 ? r.name : LABEL[r.type]}</span>
                  : last ? <span className="flex-1">{rooms > 1 ? <>Room above {below ? inr(Number(below)) : "that"} a night</> : "Room"}</span>
                    : <span className="flex flex-1 items-center gap-2">Room up to ₹ <Input type="number" min={1} className="w-28" aria-label="Room price limit per night" value={f[i].up_to} onChange={(e) => set(i, { up_to: e.target.value })} /> a night</span>}
                <span className="flex items-center gap-2"><Input type="number" min={0} max={40} step={0.1} className="w-20" aria-label={`GST percent: ${r.name}`} value={f[i].percent} onChange={(e) => set(i, { percent: e.target.value })} /> %</span>
              </div>
            );
          })}
        </div>
        <p className="mt-4 text-xs text-mute">Charges already on a guest&apos;s bill keep their GST. A stay booked earlier gets the new rate at check-in, so its total can change. Ask your tax adviser before you change a rate.</p>
        <div className="mt-4 empty:hidden"><ErrorNote error={error} /></div>
        <Button className="mt-4" disabled={busy || bad} onClick={save}>{busy ? "Saving…" : "Save GST rates"}</Button>
      </CardBody>
    </Card>
  );
}

function Profile({ d, onSaved }: { d: Billing; onSaved: () => void }) {
  const [f, setF] = useState(d.profile);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  async function save() {
    setBusy(true);
    const err = await send("/api/super-admin/billing/", "PUT", { profile: f });
    setBusy(false);
    setError(err);
    if (!err) onSaved();
  }
  return (
    <Card>
      <CardHeader title="Organisation on bills and letters" />
      <CardBody className="grid gap-4 sm:grid-cols-2">
        <Field label="Legal name" className="sm:col-span-2"><Input value={f.legal_name} maxLength={200} onChange={set("legal_name")} /></Field>
        <Field label="Head office address" className="sm:col-span-2"><Textarea value={f.head_office_address} onChange={set("head_office_address")} /></Field>
        <Field label="GSTIN" hint={d.own_gstin ? `${d.own_gstin} guest house${d.own_gstin > 1 ? "s have" : " has"} its own, which is used there.` : "Printed on every bill."}><Input value={f.gstin} maxLength={15} onChange={set("gstin")} /></Field>
        <Field label="PAN"><Input value={f.pan} maxLength={10} onChange={set("pan")} /></Field>
        <Field label="Line at the bottom of every bill" className="sm:col-span-2"><Input value={f.invoice_footer} maxLength={200} onChange={set("invoice_footer")} /></Field>
        <div className="sm:col-span-2">
          <div className="mb-4 empty:hidden"><ErrorNote error={error} /></div>
          <Button disabled={busy || !f.legal_name.trim()} onClick={save}>{busy ? "Saving…" : "Save details"}</Button>
        </div>
      </CardBody>
    </Card>
  );
}
