"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import type { Policy, Rules, Say } from "@/lib/super-admin";
import { send, useApi } from "@/lib/useApi";

const URL = "/api/super-admin/settings/";

export function RuleSettings({ say }: { say: Say }) {
  const r = useApi<Rules>(URL);
  if (!r.data) return <p className={r.error ? "text-sm text-bad" : "text-sm text-mute"}>{r.error ?? "Loading…"}</p>;
  const saved = () => { say("Settings saved."); r.reload(); };
  return (
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <PolicyCard key={JSON.stringify(r.data.policy)} p={r.data.policy} onSaved={saved} />
      <Values key={JSON.stringify(r.data.values)} v={r.data.values} onSaved={saved} />
    </div>
  );
}

const RULES: { key: keyof Policy; label: string; hint: string; min: number }[] = [
  { key: "min_length", label: "Shortest password", hint: "Characters, 8 or more.", min: 8 },
  { key: "expiry_days", label: "New password after", hint: "Days. 0 = never.", min: 0 },
  { key: "lockout_tries", label: "Lock after wrong passwords", hint: "The login opens again after 15 minutes. 0 = never lock.", min: 0 },
  { key: "idle_timeout_minutes", label: "Sign out when not used for", hint: "Minutes. 0 = stay signed in. The kitchen screen stays on.", min: 0 },
];

function useSave(onSaved: () => void) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return {
    error, busy,
    async save(body: unknown) {
      setBusy(true);
      const err = await send(URL, "PUT", body);
      setBusy(false);
      setError(err);
      if (!err) onSaved();
    },
  };
}

function PolicyCard({ p, onSaved }: { p: Policy; onSaved: () => void }) {
  const [f, setF] = useState(() => Object.fromEntries(Object.entries(p).map(([k, v]) => [k, String(v)])) as Record<keyof Policy, string>);
  const s = useSave(onSaved);
  return (
    <Card>
      <CardHeader title="Passwords and sign-in" subtitle="A password you give someone must be changed at their first sign-in." />
      <CardBody>
        <div className="grid gap-4 sm:grid-cols-2">
          {RULES.map((r) => <Field key={r.key} label={r.label} hint={r.hint}><Input type="number" min={r.min} value={f[r.key]} onChange={(e) => setF({ ...f, [r.key]: e.target.value })} /></Field>)}
        </div>
        <div className="mt-4 empty:hidden"><ErrorNote error={s.error} /></div>
        <Button className="mt-4" disabled={s.busy || Object.values(f).some((v) => v === "")} onClick={() => s.save({ policy: f })}>{s.busy ? "Saving…" : "Save sign-in rules"}</Button>
      </CardBody>
    </Card>
  );
}

function Values({ v, onSaved }: { v: Rules["values"]; onSaved: () => void }) {
  const [f, setF] = useState(v);
  const s = useSave(onSaved);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <Card>
      <CardHeader title="Daily work and guests" />
      <CardBody>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Night audit from" hint="Earliest time to close the day on the day itself."><Input type="time" value={f.night_audit_from} onChange={set("night_audit_from")} /></Field>
          <Field label="New day starts at" hint="Until then, entries after midnight count on the day before."><Input type="time" value={f.night_audit_cutoff} onChange={set("night_audit_cutoff")} /></Field>
          <Field label="VIP after spending (₹)" hint="0 = only guests marked VIP by hand."><Input type="number" min={0} value={f.guest_vip_spend} onChange={set("guest_vip_spend")} /></Field>
          <Field label="Web address for guests" hint="For survey links. Empty = the address staff use."><Input value={f.public_web_address} placeholder="https://stayhub.example.gov.in" onChange={set("public_web_address")} /></Field>
          <Field label="Message that asks for feedback" hint="{guest}, {place} and {link} are filled in." className="sm:col-span-2"><Textarea value={f.feedback_message} maxLength={500} onChange={set("feedback_message")} /></Field>
        </div>
        <div className="mt-4 empty:hidden"><ErrorNote error={s.error} /></div>
        <Button className="mt-4" disabled={s.busy} onClick={() => s.save({ values: f })}>{s.busy ? "Saving…" : "Save settings"}</Button>
      </CardBody>
    </Card>
  );
}
