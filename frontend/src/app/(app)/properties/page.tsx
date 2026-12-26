"use client";

import { ChevronRight, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { api, type Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/useApi";

type Property = { id: number; code: string; name: string; short_name: string; cluster: number; cluster_name: string; district_name: string | null; phone: string; open_for_booking: boolean; is_active: boolean; rooms_total: number; beds_total: number | null };
type Cluster = { id: number; label: string };
type District = { id: number; name: string };
type PRC = { property: number; room_category: number; count: number; is_active: boolean };
type Cat = { id: number; code: string; short_name: string; display_order: number };

export default function PropertiesPage() {
  const { me } = useAuth();
  const props = useApi<Page<Property>>("/api/properties/?page_size=200");
  const clusters = useApi<Page<Cluster>>("/api/masters/org/cluster/?is_active=true");
  const prc = useApi<Page<PRC>>("/api/masters/rooms/propertyroomcategory/?is_active=true&page_size=500");
  const cats = useApi<Page<Cat>>("/api/masters/rooms/roomcategory/");
  const [q, setQ] = useState("");
  const [cl, setCl] = useState("");
  const [adding, setAdding] = useState(false);
  const router = useRouter();
  const canAdd = !!me && (me.is_super_admin || me.level <= 2) && me.menu.some((m) => m.code === "PROPERTIES" && m.access === "FULL");

  const counts = useMemo(() => {
    const m: Record<number, Record<number, number>> = {};
    for (const r of prc.data?.results ?? []) (m[r.property] ??= {})[r.room_category] = r.count;
    return m;
  }, [prc.data]);
  const catList = cats.data?.results ?? [];
  const all = props.data?.results ?? [];
  const rows = all.filter(
    (p) => (!q || `${p.name} ${p.code}`.toLowerCase().includes(q.toLowerCase())) && (!cl || String(p.cluster) === cl),
  );
  const totalRooms = rows.reduce((a, p) => a + p.rooms_total, 0);

  return (
    <div>
      <PageTitle title="Properties" subtitle={`${props.data?.count ?? "…"} guest houses in your scope · ${totalRooms.toLocaleString("en-IN")} rooms shown. Click a guest house to see and edit its rooms.`}>
        <div className="flex flex-wrap gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
            <Input className="w-60 pl-9" placeholder="Search guest house" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          {(clusters.data?.count ?? 0) > 1 && (
            <Select value={cl} onChange={(e) => setCl(e.target.value)} aria-label="Cluster">
              <option value="">All clusters</option>
              {clusters.data?.results.map((c) => (
                <option key={c.id} value={c.id}>{c.label}</option>
              ))}
            </Select>
          )}
          {canAdd && (
            <Button onClick={() => setAdding(true)}>
              <Plus className="h-4 w-4" /> Add guest house
            </Button>
          )}
        </div>
      </PageTitle>
      {props.error && <p className="mb-3 text-sm text-bad">{props.error}</p>}
      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-3 font-semibold">Guest house</th>
                <th className="px-5 py-3 font-semibold">Cluster</th>
                {catList.map((c) => (
                  <th key={c.id} className="px-3 py-3 text-right font-semibold">{c.short_name}</th>
                ))}
                <th className="px-5 py-3 text-right font-semibold">Rooms</th>
                <th className="px-5 py-3 font-semibold">Booking</th>
                <th className="w-8" />
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => {
                const c = counts[p.id] ?? {};
                return (
                  <tr key={p.id} className="group cursor-pointer border-b border-line last:border-0 hover:bg-bg/50" onClick={() => router.push(`/properties/${p.id}`)}>
                    <td className="px-5 py-3">
                      <Link href={`/properties/${p.id}`} className="font-semibold text-ink group-hover:text-acc">{p.name}</Link>
                      <span className="block text-xs text-mute">{p.code}</span>
                    </td>
                    <td className="px-5 py-3 text-mute">{p.cluster_name?.replace(" cluster", "")}</td>
                    {catList.map((k) => (
                      <td key={k.id} className="tabular px-3 py-3 text-right text-ink">{c[k.id] ?? <span className="text-line">–</span>}</td>
                    ))}
                    <td className="tabular px-5 py-3 text-right font-semibold text-ink">{p.rooms_total}</td>
                    <td className="px-5 py-3">
                      {!p.is_active ? <Badge tone="red">Switched off</Badge> : p.open_for_booking ? <Badge tone="green">Open</Badge> : <Badge>Closed</Badge>}
                    </td>
                    <td className="pr-4 text-mute"><ChevronRight className="h-4 w-4" /></td>
                  </tr>
                );
              })}
              {!rows.length && !props.loading && (
                <tr><td colSpan={catList.length + 5} className="px-5 py-8 text-center text-mute">No guest houses match.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
      {adding && (
        <AddPropertyModal
          clusters={clusters.data?.results ?? []}
          onClose={() => setAdding(false)}
          onSaved={(id) => router.push(`/properties/${id}`)}
        />
      )}
    </div>
  );
}

function AddPropertyModal({ clusters, onClose, onSaved }: { clusters: Cluster[]; onClose: () => void; onSaved: (id: number) => void }) {
  const districts = useApi<Page<District>>("/api/masters/geography/district/?page_size=100");
  const [f, setF] = useState({ name: "", short_name: "", code: "", cluster: clusters[0]?.id ? String(clusters[0].id) : "", district: "", phone: "", email: "", address: "" });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });

  async function save() {
    setSaving(true);
    setError(null);
    const body = { ...f, cluster: Number(f.cluster) || null, district: Number(f.district) || null, code: f.code || undefined };
    try {
      const r = await api<{ id: number }>("/api/properties/", { method: "POST", body: JSON.stringify(body) });
      onSaved(r.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setSaving(false);
    }
  }

  return (
    <Modal
      title="Add guest house"
      subtitle="It goes under the cluster you choose. Add its rooms on the next screen."
      onClose={onClose}
      footer={
        <>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={save} disabled={saving || !f.name || !f.short_name || !f.cluster}>{saving ? "Saving…" : "Add guest house"}</Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Full name" className="sm:col-span-2"><Input value={f.name} onChange={set("name")} placeholder="TRH Binsar" autoFocus /></Field>
        <Field label="Short name"><Input value={f.short_name} onChange={set("short_name")} placeholder="Binsar" /></Field>
        <Field label="Code" hint="Leave empty to make one from the short name"><Input value={f.code} onChange={set("code")} placeholder={f.short_name ? `TRH-${f.short_name.toLowerCase().replaceAll(" ", "-")}` : "TRH-binsar"} /></Field>
        <Field label="Cluster">
          <Select className="w-full" value={f.cluster} onChange={set("cluster")}>
            {clusters.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </Select>
        </Field>
        <Field label="District">
          <Select className="w-full" value={f.district} onChange={set("district")}>
            <option value="">–</option>
            {districts.data?.results.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </Select>
        </Field>
        <Field label="Phone"><Input value={f.phone} onChange={set("phone")} /></Field>
        <Field label="Email"><Input type="email" value={f.email} onChange={set("email")} /></Field>
        <Field label="Address" className="sm:col-span-2"><Textarea value={f.address} onChange={set("address")} /></Field>
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}
