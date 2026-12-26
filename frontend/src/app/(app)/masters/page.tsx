"use client";

import { ArrowRight, ChevronRight, Database, Lock, Pencil, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { MasterForm, type FormInfo } from "@/components/masters/form";
import { PageTitle } from "@/components/shell";
import { Notice, type Note } from "@/components/tabs";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { type Page } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

type Master = { app: string; category: string; model: string; name: string; endpoint: string; module: string; edit_level: number; scope: string };
type Row = Record<string, unknown> & { id: number; label: string };

/** These have a screen of their own, which also checks bookings, limits and history. */
const SCREENS: Record<string, { href: string; name: string }> = {
  Property: { href: "/properties", name: "Properties" },
  Room: { href: "/properties", name: "Properties" },
  PropertyRoomCategory: { href: "/properties", name: "Properties" },
  GovtQuotaRule: { href: "/properties", name: "Properties" },
  Account: { href: "/corporate?tab=accounts", name: "Corporate & govt" },
  AccountContact: { href: "/corporate?tab=accounts", name: "Corporate & govt" },
  Tariff: { href: "/rates?tab=card", name: "Rate card" },
  Season: { href: "/rates?tab=card", name: "Rate card" },
  MealPlanOverride: { href: "/rates?tab=meals", name: "Meal prices" },
  ChannelMarkup: { href: "/rates?tab=sites", name: "Booking sites" },
  ChannelMapping: { href: "/channels?tab=mapping", name: "Room mapping" },
};
const PAGE_SIZE = 50;

const HIDE = new Set(["id", "label", "created_at", "updated_at", "created_by", "updated_by", "valid_from", "valid_to", "name_hi"]);

function show(v: unknown) {
  if (v === null || v === undefined || v === "") return <span className="text-line">–</span>;
  if (typeof v === "boolean") return v ? <Badge tone="green">Yes</Badge> : <Badge>No</Badge>;
  if (Array.isArray(v)) return v.length ? `${v.length} linked` : <span className="text-line">–</span>;
  if (typeof v === "object") return JSON.stringify(v).slice(0, 60);
  return String(v);
}

export default function MastersPage() {
  const { data: catalogue } = useApi<Master[]>("/api/masters/");
  const [sel, setSel] = useState<Master | null>(null);
  const [q, setQ] = useState("");
  const [find, setFind] = useState("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Row | "new" | null>(null);
  const [note, setNote] = useState<Note>(null);
  const rows = useApi<Page<Row>>(sel ? `${sel.endpoint}?page_size=${PAGE_SIZE}&page=${page}${find ? `&search=${encodeURIComponent(find)}` : ""}` : null);
  const form = useApi<FormInfo>(sel ? `${sel.endpoint}form/` : null);
  const pick = (m: Master) => {
    setSel(m);
    setFind("");
    setPage(1);
    setNote(null);
  };

  const groups = useMemo(() => {
    const g: Record<string, Master[]> = {};
    for (const m of catalogue ?? []) if (!q || m.name.toLowerCase().includes(q.toLowerCase())) (g[m.category] ??= []).push(m);
    return Object.entries(g);
  }, [catalogue, q]);

  const first = rows.data?.results[0];
  const cols = first ? Object.keys(first).filter((k) => !HIDE.has(k) && !(k.endsWith("_name") && k.slice(0, -5) in first) && k !== "path").slice(0, 8) : [];
  const screen = sel ? SCREENS[sel.model] : undefined;
  // While another master loads, the hook still holds the one before it.
  const info = form.loading ? null : form.data;
  const canAdd = !!info?.can_add && !screen;
  const canEdit = !!info?.can_edit && !screen;
  const pages = Math.max(1, Math.ceil((rows.data?.count ?? 0) / PAGE_SIZE));

  return (
    <div>
      <PageTitle title="Masters" subtitle={`${catalogue?.length ?? "…"} reference lists the other screens use. Choose one to see, add or change its rows.`} />
      <div className="grid gap-6 lg:grid-cols-[320px_minmax(0,1fr)]">
        <Card className="max-h-[calc(100vh-200px)] overflow-y-auto p-3">
          <div className="relative mb-3">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
            <Input className="pl-9" placeholder="Find a master" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          {groups.map(([cat, list]) => (
            <div key={cat} className="mb-3">
              <p className="px-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-mute">{cat}</p>
              {list.map((m) => (
                <button
                  key={m.endpoint}
                  onClick={() => pick(m)}
                  className={cn(
                    "flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm transition",
                    sel?.endpoint === m.endpoint ? "bg-acc-soft font-semibold text-acc" : "text-ink hover:bg-bg",
                  )}
                >
                  <span className="truncate">{m.name}</span>
                  {m.scope !== "global" && <span className="ml-auto text-[10px] text-mute">per unit</span>}
                  <ChevronRight className={cn("h-3.5 w-3.5 shrink-0 text-mute", m.scope === "global" && "ml-auto")} />
                </button>
              ))}
            </div>
          ))}
        </Card>

        <Card className="min-h-[400px] overflow-hidden">
          {!sel ? (
            <div className="grid h-full min-h-[400px] place-items-center p-8 text-center">
              <div>
                <Database className="mx-auto h-10 w-10 text-line" />
                <p className="mt-3 font-semibold text-ink">Choose a master on the left</p>
                <p className="mt-1 text-sm text-mute">You see only the rows inside your part of the organisation.</p>
              </div>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-4">
                <h2 className="font-semibold text-ink">{sel.name}</h2>
                <Badge tone="blue">{rows.data?.count ?? "…"} rows</Badge>
                <Badge>{sel.scope === "global" ? "Global" : "Per unit"}</Badge>
                {info && !info.can_edit && (
                  <Badge tone="amber"><Lock className="h-3 w-3" /> View only for your level</Badge>
                )}
                <div className="ml-auto flex flex-wrap items-center gap-2">
                  {info?.searchable && <Input className="w-48" placeholder="Find a row" aria-label="Find a row" value={find} onChange={(e) => { setFind(e.target.value); setPage(1); }} />}
                  {info?.can_edit && screen && <Link href={screen.href}><Button variant="outline">Change in {screen.name} <ArrowRight className="h-4 w-4" /></Button></Link>}
                  {canAdd && <Button onClick={() => { setNote(null); setEditing("new"); }}><Plus className="h-4 w-4" /> Add</Button>}
                </div>
              </div>
              {(note || form.error) && <div className="px-5 pt-4"><Notice note={note ?? { text: form.error!, bad: true }} onClose={() => setNote(null)} /></div>}
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                      <th className="px-5 py-2.5 font-semibold">Record</th>
                      {cols.map((c) => (
                        <th key={c} className="whitespace-nowrap px-4 py-2.5 font-semibold">{c.replaceAll("_", " ")}</th>
                      ))}
                      {canEdit && <th className="w-12" />}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.data?.results.map((r) => (
                      <tr key={r.id} className="border-b border-line last:border-0 hover:bg-bg/50">
                        <td className="whitespace-nowrap px-5 py-2.5 font-semibold text-ink">{r.label}</td>
                        {cols.map((c) => (
                          <td key={c} className="whitespace-nowrap px-4 py-2.5 text-mute">{show(r[`${c}_name`] ?? r[c])}</td>
                        ))}
                        {canEdit && (
                          <td className="sticky right-0 bg-card pr-3 text-right">
                            <Button variant="ghost" size="icon" aria-label={`Change ${r.label}`} onClick={() => { setNote(null); setEditing(r); }}><Pencil className="h-4 w-4" /></Button>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
                {rows.error && <p className="p-5 text-sm text-bad">{rows.error}</p>}
                {rows.data && !rows.data.results.length && <p className="px-5 py-8 text-center text-sm text-mute">{find ? "No row matches." : "No rows yet."}</p>}
              </div>
              {pages > 1 && (
                <div className="flex items-center justify-between border-t border-line px-5 py-3 text-sm text-mute">
                  <span>Page {page} of {pages}</span>
                  <span className="flex gap-2">
                    <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
                    <Button size="sm" variant="outline" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
                  </span>
                </div>
              )}
            </>
          )}
        </Card>
      </div>
      {sel && info && editing && (
        <MasterForm info={info} endpoint={sel.endpoint} row={editing === "new" ? null : editing} onClose={() => setEditing(null)}
          onSaved={(label) => { setEditing(null); setNote({ text: `${label} saved.`, bad: false }); rows.reload(); form.reload(); }} />
      )}
    </div>
  );
}
