"use client";

import { Pencil, Plus, Search } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import type { ClusterRow, Clusters, Say } from "@/lib/super-admin";
import { send, useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

const short = (name: string) => name.replace(/ cluster$/i, "");

export function ClusterCards({ say }: { say: Say }) {
  const list = useApi<Clusters>("/api/super-admin/clusters/");
  const [editing, setEditing] = useState<ClusterRow | "new" | null>(null);
  const d = list.data;
  if (!d) return <p className={list.error ? "text-sm text-bad" : "text-sm text-mute"}>{list.error ?? "Loading…"}</p>;
  const done = (text: string) => {
    setEditing(null);
    say(text);
    list.reload();
  };
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-mute">A cluster manager sees and runs only the guest houses in their cluster.</p>
        <Button onClick={() => setEditing("new")}><Plus className="h-4 w-4" /> New cluster</Button>
      </div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {d.clusters.map((c) => (
          <Card key={c.id} className="flex flex-col p-5">
            <div className="flex items-start justify-between gap-2">
              <h2 className="font-semibold text-ink">{short(c.name)}</h2>
              <Badge tone="blue">{c.group_by === "manager" ? "By manager" : "By location"}</Badge>
            </div>
            <p className="mt-2 text-sm">
              {c.managers.length ? c.managers.map((m) => <span key={m.id} className="block text-ink"><b className="font-semibold">{m.name}</b>{m.mobile && <span className="text-mute"> · {m.mobile}</span>}</span>)
                : <span className="text-bad">No cluster manager</span>}
            </p>
            <p className="mt-1 text-sm text-mute">{c.properties.length} guest house{c.properties.length === 1 ? "" : "s"} · {c.rooms} rooms</p>
            <div className="mb-4 mt-3 flex flex-wrap gap-1.5">{c.properties.map((p) => <Badge key={p.id}>{p.name}</Badge>)}</div>
            <div className="mt-auto"><Button size="sm" variant="outline" aria-label={`Change ${c.name}`} onClick={() => setEditing(c)}><Pencil className="h-3.5 w-3.5" /> Change</Button></div>
          </Card>
        ))}
      </div>
      {editing && <ClusterForm d={d} row={editing === "new" ? null : d.clusters.find((c) => c.id === editing.id) ?? editing} onClose={() => setEditing(null)} onDone={done} />}
    </div>
  );
}

function ClusterForm({ d, row, onClose, onDone }: { d: Clusters; row: ClusterRow | null; onClose: () => void; onDone: (text: string) => void }) {
  const [name, setName] = useState(row ? short(row.name) : "");
  const [groupBy, setGroupBy] = useState<string>(row?.group_by ?? "location");
  const [parent, setParent] = useState(d.parents.length === 1 ? String(d.parents[0].id) : "");
  const [houses, setHouses] = useState<number[]>([]);
  const [people, setPeople] = useState<number[]>([]);
  const [q, setQ] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const flip = (list: number[], id: number) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  const all = d.clusters.flatMap((c) => c.properties.map((p) => ({ ...p, cluster: c.id, now: short(c.name) }))).sort((a, b) => a.name.localeCompare(b.name));
  const mine = new Set(row?.managers.map((m) => m.id));

  async function run(path: string, method: "POST" | "PUT", body: unknown, text: string) {
    setBusy(true);
    const err = await send(path, method, body);
    setBusy(false);
    setError(err);
    if (!err) onDone(text);
  }
  const save = () => run(row ? `/api/super-admin/clusters/${row.id}/` : "/api/super-admin/clusters/", row ? "PUT" : "POST",
    { name, group_by: groupBy, properties: houses, managers: people, ...(row ? {} : { parent: Number(parent) }) }, `${name.trim()} cluster saved.`);

  return (
    <Modal wide title={row ? `Change ${row.name}` : "New cluster"} onClose={onClose}
      footer={<>
        {row && !row.properties.length && !row.managers.length && <Button variant="ghost" className="mr-auto" disabled={busy} onClick={() => run(`/api/super-admin/clusters/${row.id}/close/`, "POST", undefined, `${row.name} removed.`)}>Remove this cluster</Button>}
        <Button variant="outline" onClick={onClose}>Close</Button>
        <Button disabled={busy || name.trim().length < 3 || (!row && !parent)} onClick={save}>{busy ? "Saving…" : "Save"}</Button>
      </>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Cluster name"><Input value={name} autoFocus onChange={(e) => setName(e.target.value)} placeholder="e.g. Nainital Lakes" /></Field>
        <Field label="Grouped by">
          <Select className="w-full" value={groupBy} onChange={(e) => setGroupBy(e.target.value)}>
            <option value="location">Location or area</option><option value="manager">Manager</option>
          </Select>
        </Field>
        {!row && d.parents.length > 1 && (
          <Field label="Under which head office">
            <Select className="w-full" value={parent} onChange={(e) => setParent(e.target.value)}>
              <option value="">Choose</option>{d.parents.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </Field>
        )}
      </div>
      <h3 className="mt-5 text-sm font-semibold text-ink">Cluster managers</h3>
      <p className="mb-2 text-xs text-mute">Tick a person to move them here. They no longer see the cluster they had. Add new cluster managers under Users & rights.</p>
      <div className="grid gap-1 sm:grid-cols-2">
        {d.people.map((p) => <Tick key={p.id} name={p.name} now={mine.has(p.id) ? "" : short(p.now) || "no cluster"} fixed={mine.has(p.id)} on={people.includes(p.id)} onClick={() => setPeople(flip(people, p.id))} />)}
        {!d.people.length && <p className="text-sm text-mute">There is no cluster manager yet.</p>}
      </div>
      <h3 className="mt-5 text-sm font-semibold text-ink">Guest houses</h3>
      <p className="mb-2 text-xs text-mute">Tick a guest house to move it here. To take one out, open the cluster it should go to and tick it there. Prices set for a whole cluster then follow its new cluster.</p>
      <div className="relative mb-2">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
        <Input className="pl-9" placeholder="Find a guest house" aria-label="Find a guest house" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <div className="grid max-h-64 gap-1 overflow-y-auto sm:grid-cols-2">
        {all.filter((p) => p.name.toLowerCase().includes(q.toLowerCase())).map((p) => (
          <Tick key={p.id} name={p.name} now={p.cluster === row?.id ? "" : p.now} fixed={p.cluster === row?.id} on={houses.includes(p.id)} onClick={() => setHouses(flip(houses, p.id))} />
        ))}
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}

function Tick({ name, now, fixed, on, onClick }: { name: string; now: string; fixed: boolean; on: boolean; onClick: () => void }) {
  return (
    <label className={cn("flex items-center gap-2.5 rounded-lg px-2 py-1.5 text-sm", fixed ? "text-mute" : "cursor-pointer text-ink hover:bg-bg", on && "bg-acc-soft")}>
      <input type="checkbox" className="h-4 w-4 accent-[var(--acc)]" checked={fixed || on} disabled={fixed} onChange={onClick} />
      <span className="truncate">{name}</span>
      <span className="ml-auto shrink-0 text-xs text-mute">{fixed ? "here" : now}</span>
    </label>
  );
}
