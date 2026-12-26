"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { ACCESS, type Access, type Limits, type Rights, type Say } from "@/lib/super-admin";
import { send, useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

const TONE: Record<Access, string> = { FULL: "bg-acc-soft text-acc font-semibold", VIEW: "bg-card text-ink", NONE: "bg-bg text-mute" };

export function Roles({ say }: { say: Say }) {
  const rights = useApi<Rights>("/api/super-admin/rights/");
  const limits = useApi<Limits>("/api/super-admin/limits/");
  const error = rights.error ?? limits.error;
  if (!rights.data || !limits.data) return <p className={error ? "text-sm text-bad" : "text-sm text-mute"}>{error ?? "Loading…"}</p>;
  return (
    <div className="space-y-5">
      <RightsTable d={rights.data} onSaved={() => { say("Rights saved. They apply from each user's next click."); rights.reload(); limits.reload(); }} />
      <LimitsTable key={JSON.stringify(limits.data)} d={limits.data} onSaved={() => { say("Limits saved."); limits.reload(); }} />
    </div>
  );
}

const Head = ({ children }: { children: React.ReactNode }) => <th className="min-w-32 px-2 py-3 text-left align-bottom text-xs font-semibold text-mute">{children}</th>;
const SIDE = "sticky left-0 z-10 bg-card px-5 py-1.5 text-left font-medium text-ink";

function SaveBar({ n, busy, error, onSave, onUndo, children }: { n: number; busy: boolean; error: string | null; onSave: () => void; onUndo: () => void; children: React.ReactNode }) {
  return (
    <div className="border-t border-line px-5 py-4">
      <div className="mb-3 empty:hidden"><ErrorNote error={error} /></div>
      <div className="flex flex-wrap items-center gap-3">
        <Button disabled={!n || busy} onClick={onSave}>{busy ? "Saving…" : n ? `Save ${n} change${n > 1 ? "s" : ""}` : "Save"}</Button>
        {n > 0 && <Button variant="ghost" onClick={onUndo}>Undo</Button>}
        <p className="text-xs text-mute">{children}</p>
      </div>
    </div>
  );
}

function RightsTable({ d, onSaved }: { d: Rights; onSaved: () => void }) {
  const [edit, setEdit] = useState<Record<string, Access>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const saved = Object.fromEntries(d.rights.map((r) => [`${r.role}-${r.module}`, r.access]));
  const roles = d.roles.filter((r) => r.code !== "SA");
  const changed = Object.entries(edit).filter(([k, v]) => v !== (saved[k] ?? "NONE"));
  async function save() {
    setBusy(true);
    const err = await send("/api/super-admin/rights/", "PUT", {
      rights: changed.map(([k, access]) => ({ role: Number(k.split("-")[0]), module: Number(k.split("-")[1]), access })),
    });
    setBusy(false);
    setError(err);
    if (!err) onSaved();
  }
  return (
    <Card className="overflow-hidden">
      <CardHeader title="Pages each role can open" subtitle="Full = use and change. View only = look. No access = the page is hidden." />
      <div className="mt-3 overflow-x-auto">
        <table className="text-sm">
          <thead><tr className="border-b border-line"><th className={SIDE}>Page</th>{roles.map((r) => <Head key={r.id}>{r.name}<span className="block font-normal">{r.n} user{r.n === 1 ? "" : "s"}</span></Head>)}</tr></thead>
          <tbody>
            {d.modules.filter((m) => m.code !== "SUPERADMIN").map((m) => (
              <tr key={m.id} className="border-b border-line last:border-0">
                <th className={cn(SIDE, "whitespace-nowrap")}>{m.name}</th>
                {roles.map((r) => {
                  const k = `${r.id}-${m.id}`;
                  const v = edit[k] ?? saved[k] ?? "NONE";
                  return (
                    <td key={r.id} className="px-2 py-1.5">
                      <select value={v} aria-label={`${r.name}: ${m.name}`} onChange={(e) => setEdit({ ...edit, [k]: e.target.value as Access })}
                        className={cn("h-8 w-full rounded-lg border px-1.5 text-[13px] outline-none focus:border-acc", TONE[v], v !== (saved[k] ?? "NONE") ? "border-warn ring-2 ring-warn/25" : "border-line")}>
                        {(Object.keys(ACCESS) as Access[]).filter((a) => m.code !== "USERS" || a !== "FULL").map((a) => <option key={a} value={a}>{ACCESS[a]}</option>)}
                      </select>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <SaveBar n={changed.length} busy={busy} error={error} onSave={save} onUndo={() => setEdit({})}>
        The Super admin always has full access. For one person only, open that person under Users & rights.
      </SaveBar>
    </Card>
  );
}

type Cell = { on: boolean; limit: string };

function LimitsTable({ d, onSaved }: { d: Limits; onSaved: () => void }) {
  const start = () => Object.fromEntries(d.roles.flatMap((r) => d.types.map((t) => {
    const x = d.limits.find((l) => l.role === r.id && l.type === t.id);
    return [`${r.id}-${t.id}`, { on: !!x, limit: x?.limit ? String(Number(x.limit)) : x?.limit === null || !x ? "" : "0" }];
  }))) as Record<string, Cell>;
  const [saved] = useState(start);
  const [f, setF] = useState(saved);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const changed = Object.keys(f).filter((k) => f[k].on !== saved[k].on || (f[k].on && f[k].limit !== saved[k].limit));
  async function save() {
    setBusy(true);
    const err = await send("/api/super-admin/limits/", "PUT", {
      limits: changed.map((k) => ({ role: Number(k.split("-")[0]), type: Number(k.split("-")[1]), allowed: f[k].on, limit: f[k].limit === "" ? null : f[k].limit })),
    });
    setBusy(false);
    setError(err);
    if (!err) onSaved();
  }
  return (
    <Card className="overflow-hidden">
      <CardHeader title="What each role may give or approve" subtitle="Tick to allow. For discounts, refunds and prices, enter the most they may give without asking; anything above waits for approval. An empty box means no limit." />
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="border-b border-line"><th className={SIDE}>Role</th>{d.types.map((t) => <Head key={t.id}>{t.name}{t.by && <span className="font-normal"> ({t.by === "percent" ? "%" : "₹"})</span>}</Head>)}</tr></thead>
          <tbody>
            {d.roles.map((r) => (
              <tr key={r.id} className="border-b border-line last:border-0">
                <th className={cn(SIDE, "whitespace-nowrap")}>{r.name}</th>
                {d.types.map((t) => {
                  const k = `${r.id}-${t.id}`;
                  const v = f[k];
                  return (
                    <td key={t.id} className="px-2 py-1.5">
                      <span className={cn("flex items-center gap-2 rounded-lg px-1", changed.includes(k) && "ring-2 ring-warn/40")}>
                        <input type="checkbox" className="h-4 w-4 accent-[var(--acc)]" aria-label={`${r.name} may approve: ${t.name}`} checked={v.on} onChange={(e) => setF({ ...f, [k]: { ...v, on: e.target.checked } })} />
                        {t.by && v.on && <Input type="number" min={0} max={t.by === "percent" ? 100 : undefined} className="h-8 w-24 px-2" placeholder="No limit" aria-label={`${r.name}, ${t.name}: limit`} value={v.limit} onChange={(e) => setF({ ...f, [k]: { ...v, limit: e.target.value } })} />}
                      </span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <SaveBar n={changed.length} busy={busy} error={error} onSave={save} onUndo={() => setF(saved)}>
        Only roles with full access to Approvals can decide other people&apos;s requests. Head office changes prices without a limit.
      </SaveBar>
    </Card>
  );
}
