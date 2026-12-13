"use client";

import { ChevronRight, Database, ExternalLink, Lock, Search } from "lucide-react";
import { useMemo, useState } from "react";

import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { API_URL, type Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

type Master = { app: string; category: string; model: string; name: string; endpoint: string; module: string; edit_level: number; scope: string };
type Row = Record<string, unknown> & { id: number; label: string };

const HIDE = new Set(["id", "label", "created_at", "updated_at", "created_by", "updated_by", "valid_from", "valid_to", "name_hi"]);

function show(v: unknown) {
  if (v === null || v === undefined || v === "") return <span className="text-line">–</span>;
  if (typeof v === "boolean") return v ? <Badge tone="green">Yes</Badge> : <Badge>No</Badge>;
  if (Array.isArray(v)) return v.length ? `${v.length} linked` : <span className="text-line">–</span>;
  if (typeof v === "object") return JSON.stringify(v).slice(0, 60);
  return String(v);
}

export default function MastersPage() {
  const { me } = useAuth();
  const { data: catalogue } = useApi<Master[]>("/api/masters/");
  const [sel, setSel] = useState<Master | null>(null);
  const [q, setQ] = useState("");
  const rows = useApi<Page<Row>>(sel ? `${sel.endpoint}?page_size=100` : null);

  const groups = useMemo(() => {
    const g: Record<string, Master[]> = {};
    for (const m of catalogue ?? []) if (!q || m.name.toLowerCase().includes(q.toLowerCase())) (g[m.category] ??= []).push(m);
    return Object.entries(g);
  }, [catalogue, q]);

  const first = rows.data?.results[0];
  const cols = first ? Object.keys(first).filter((k) => !HIDE.has(k) && !(k.endsWith("_name") && k.slice(0, -5) in first) && k !== "path").slice(0, 8) : [];
  const canEdit = sel && me && (me.is_super_admin || me.level <= sel.edit_level);

  return (
    <div>
      <PageTitle title="Masters" subtitle={`${catalogue?.length ?? "…"} reference tables set up before any booking. Add and edit them in Django admin for now.`}>
        <a href={`${API_URL}/admin/`} target="_blank" className="inline-flex h-10 items-center gap-2 rounded-xl border border-line bg-card px-4 text-sm font-semibold text-ink hover:bg-bg">
          Open Django admin <ExternalLink className="h-4 w-4" />
        </a>
      </PageTitle>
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
                  onClick={() => setSel(m)}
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
                {!canEdit && (
                  <Badge tone="amber"><Lock className="h-3 w-3" /> View only for your level</Badge>
                )}
                <code className="ml-auto text-xs text-mute">{sel.endpoint}</code>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                      <th className="px-5 py-2.5 font-semibold">Record</th>
                      {cols.map((c) => (
                        <th key={c} className="whitespace-nowrap px-4 py-2.5 font-semibold">{c.replaceAll("_", " ")}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.data?.results.map((r) => (
                      <tr key={r.id} className="border-b border-line last:border-0 hover:bg-bg/50">
                        <td className="whitespace-nowrap px-5 py-2.5 font-semibold text-ink">{r.label}</td>
                        {cols.map((c) => (
                          <td key={c} className="whitespace-nowrap px-4 py-2.5 text-mute">{show(r[`${c}_name`] ?? r[c])}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
                {rows.error && <p className="p-5 text-sm text-bad">{rows.error}</p>}
              </div>
            </>
          )}
        </Card>
      </div>
    </div>
  );
}
