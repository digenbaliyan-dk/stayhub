"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import type { LedgerRow } from "@/lib/reports";
import { send, useApi } from "@/lib/useApi";

type Data = { may_edit: boolean; groups: string[]; rows: LedgerRow[] };

const PARTS: { kind: LedgerRow["kind"]; title: string; about: string }[] = [
  { kind: "income", title: "Income", about: "One ledger for each kind of charge on a guest bill." },
  { kind: "money", title: "Money received", about: "Where each payment mode is booked." },
  { kind: "fixed", title: "GST, guests and deposits", about: "Department ledgers use the department's name, or the Tally ledger name set on the account in Django admin." },
];

/** Which Tally ledger and state head code each amount goes to. */
export function LedgerNames() {
  const { data: d, error, reload } = useApi<Data>("/api/accounting/ledgers/");
  if (error) return <p className="text-sm text-bad">{error}</p>;
  if (!d) return <p className="text-sm text-mute">Loading…</p>;
  return (
    <div className="space-y-5">
      <p className="text-sm text-mute">Write each name exactly as it is in Tally. {d.may_edit ? "Changes apply to the next file you make." : "Head office Accounts can change these."}</p>
      {PARTS.map((p) => (
        <Card key={p.kind} className="overflow-hidden">
          <CardHeader title={p.title} subtitle={p.about} />
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[56rem] text-sm">
              <thead>
                <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                  <th className="w-56 px-5 py-2.5 font-semibold">For</th>
                  <th className="px-2 py-2.5 font-semibold">Tally ledger</th>
                  <th className="w-44 px-2 py-2.5 font-semibold">Tally group</th>
                  <th className="w-32 px-2 py-2.5 font-semibold">Per guest house</th>
                  <th className="w-44 px-2 py-2.5 font-semibold">State head code</th>
                  <th className="w-24 px-5 py-2.5" />
                </tr>
              </thead>
              <tbody>
                {d.rows.filter((r) => r.kind === p.kind).map((r) => <Row key={r.id} r={r} groups={d.groups} may={d.may_edit} onSaved={reload} />)}
              </tbody>
            </table>
          </div>
        </Card>
      ))}
    </div>
  );
}

function Row({ r, groups, may, onSaved }: { r: LedgerRow; groups: string[]; may: boolean; onSaved: () => void }) {
  const [f, setF] = useState(r);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const own = r.purpose === "DEPARTMENTS"; // each department has its own ledger name
  const changed = f.tally_ledger !== r.tally_ledger || f.tally_group !== r.tally_group || f.per_property !== r.per_property || f.state_head_code !== r.state_head_code;
  const save = async () => {
    setBusy(true);
    const bad = await send(`/api/accounting/ledgers/${r.id}/`, "POST", { tally_ledger: f.tally_ledger, tally_group: f.tally_group, per_property: f.per_property, state_head_code: f.state_head_code });
    setBusy(false);
    setError(bad);
    if (!bad) onSaved();
  };
  return (
    <tr className="border-b border-line last:border-0">
      <td className="px-5 py-2 font-medium text-ink">{r.what}</td>
      <td className="px-2 py-2">
        <Input aria-label={`Tally ledger for ${r.what}`} disabled={!may || own} value={f.tally_ledger} maxLength={120} onChange={(e) => setF({ ...f, tally_ledger: e.target.value })} />
        <ErrorNote error={error} />
      </td>
      <td className="px-2 py-2">
        <Select className="w-full" aria-label={`Tally group for ${r.what}`} disabled={!may} value={f.tally_group} onChange={(e) => setF({ ...f, tally_group: e.target.value })}>
          <option value="">Usual group</option>
          {groups.map((g) => <option key={g}>{g}</option>)}
        </Select>
      </td>
      <td className="px-2 py-2 text-center">
        {!own && <input type="checkbox" className="h-4 w-4 accent-[var(--acc)]" aria-label={`One ledger per guest house for ${r.what}`} disabled={!may} checked={f.per_property} onChange={(e) => setF({ ...f, per_property: e.target.checked })} />}
      </td>
      <td className="px-2 py-2"><Input aria-label={`State head code for ${r.what}`} disabled={!may} value={f.state_head_code} maxLength={40} onChange={(e) => setF({ ...f, state_head_code: e.target.value })} /></td>
      <td className="px-5 py-2 text-right">{may && changed && <Button size="sm" disabled={busy} onClick={save}>Save</Button>}</td>
    </tr>
  );
}
