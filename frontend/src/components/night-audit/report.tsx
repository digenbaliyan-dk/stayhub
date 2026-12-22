"use client";

import { ArrowLeft, FileText, RotateCcw } from "lucide-react";
import { useState } from "react";

import { FigureCards, Line, Tiles } from "@/components/night-audit/figures";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { openPdf, type Page } from "@/lib/api";
import { fmtDate, fmtDateTime } from "@/lib/bookings";
import type { CloseDetail, CloseRow } from "@/lib/night-audit";
import { send, useApi } from "@/lib/useApi";
import { cn, inr2 } from "@/lib/utils";

type Say = (text: string | null, bad?: boolean) => void;

export function Difference({ v }: { v: number | string }) {
  const n = Number(v);
  return n === 0 ? <span className="text-ok">Matches</span> : <span className="text-bad">{n < 0 ? "Short" : "Extra"} {inr2(Math.abs(n))}</span>;
}

/** One closed day, as it was signed off. */
export function Report({ id, back, say }: { id: number; back: () => void; say: Say }) {
  const r = useApi<CloseDetail>(`/api/night-audit/${id}/`);
  const [asking, setAsking] = useState(false);
  const c = r.data;
  if (!c) return <p className={cn("text-sm", r.error ? "text-bad" : "text-mute")}>{r.error ?? "Loading…"}</p>;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <button onClick={back} className="mb-1 inline-flex items-center gap-1 text-sm font-semibold text-mute hover:text-ink"><ArrowLeft className="h-4 w-4" /> Closed days</button>
          <p className="flex flex-wrap items-center gap-2 text-lg font-bold text-ink">{c.property_name}, {fmtDate(c.date)} <Badge tone={c.status === "CLOSED" ? "green" : "amber"}>{c.status_name}</Badge></p>
          <p className="text-sm text-mute">{c.number} · closed {fmtDateTime(c.closed_at)}{c.closed_by_name && ` by ${c.closed_by_name}`}</p>
        </div>
        <div className="flex gap-2">
          {c.may_reopen && <Button variant="outline" onClick={() => setAsking(true)}><RotateCcw className="h-4 w-4" /> Reopen</Button>}
          <Button onClick={async () => { const e = await openPdf(`/api/night-audit/${id}/pdf/`); if (e) say(e, true); }}><FileText className="h-4 w-4" /> Day-end report (PDF)</Button>
        </div>
      </div>
      {c.status === "REOPENED" && (
        <p className="rounded-xl bg-amber-50 px-4 py-2.5 text-sm text-amber-800">
          Reopened{c.reopened_at && ` ${fmtDateTime(c.reopened_at)}`}{c.reopened_by_name && ` by ${c.reopened_by_name}`}: {c.reopen_reason}. These figures no longer count.
        </p>
      )}
      <Tiles f={c.figures} />
      <Card>
        <CardHeader title="Cash count" />
        <CardBody className="grid gap-x-10 gap-y-1 text-sm md:grid-cols-2">
          <div className="space-y-1">
            <Line k="In the drawer at the start" v={inr2(c.opening_cash)} />
            <Line k="Cash received less paid out" v={inr2(c.cash_net)} />
            <Line k="Expected" v={inr2(c.expected_cash)} strong />
            <Line k="Counted" v={inr2(c.counted_cash)} strong />
          </div>
          <div className="space-y-1">
            <div className="flex justify-between gap-3"><span className="text-mute">Difference</span><span className="tabular font-semibold"><Difference v={c.difference} /></span></div>
            {c.difference_reason && <Line k="Reason" v={c.difference_reason} />}
            <Line k={`To the bank or handed over${c.deposit_reference ? ` (${c.deposit_reference})` : ""}`} v={inr2(c.deposited)} />
            <Line k="Left in the drawer" v={inr2(c.closing_cash)} strong />
          </div>
          {c.note && <p className="pt-2 text-mute md:col-span-2">Note: {c.note}</p>}
        </CardBody>
      </Card>
      <FigureCards f={c.figures} />
      {asking && <Reopen c={c} onClose={() => setAsking(false)} done={() => { setAsking(false); say(`${fmtDate(c.date)} is open again. Count the cash and close it once more.`); r.reload(); }} />}
    </div>
  );
}

function Reopen({ c, onClose, done }: { c: CloseDetail; onClose: () => void; done: () => void }) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const go = async () => {
    const e = await send(`/api/night-audit/${c.id}/reopen/`, "POST", { reason });
    if (e) setError(e);
    else done();
  };
  return (
    <Modal title={`Reopen ${fmtDate(c.date)}`} subtitle="For example after a wrong cash count. The first report is kept and marked reopened." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Back</Button><Button disabled={!reason.trim()} onClick={go}>Reopen the day</Button></>}>
      <div className="space-y-3">
        <Field label="Why?"><Input autoFocus maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        <ErrorNote error={error} />
      </div>
    </Modal>
  );
}

/** Closed days, newest first. */
export function History({ property, properties, pick }: { property: number | null; properties: { id: number; name: string }[]; pick: (id: number) => void }) {
  const [prop, setProp] = useState(property ? String(property) : "");
  const [page, setPage] = useState(1);
  const r = useApi<Page<CloseRow>>(`/api/night-audit/?page=${page}${prop ? `&property=${prop}` : ""}`);
  const rows = r.data?.results ?? [];
  return (
    <Card className="overflow-hidden">
      <CardHeader title="Closed days" subtitle={r.data ? `${r.data.count} in all` : undefined}
        action={properties.length > 1 ? (
          <Select aria-label="Guest house" value={prop} onChange={(e) => { setProp(e.target.value); setPage(1); }}>
            <option value="">All guest houses</option>
            {properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        ) : undefined} />
      {r.error && <p className="px-5 pt-3 text-sm text-bad">{r.error}</p>}
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-y border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
              <th className="px-5 py-2.5 font-semibold">Day</th>
              <th className="px-3 py-2.5 text-right font-semibold">Occupancy</th>
              <th className="px-3 py-2.5 text-right font-semibold">Revenue before GST</th>
              <th className="px-3 py-2.5 text-right font-semibold">Collected</th>
              <th className="px-3 py-2.5 text-right font-semibold">Cash count</th>
              <th className="px-5 py-2.5 font-semibold">Closed by</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.id} className={cn("border-b border-line last:border-0", c.status === "REOPENED" && "opacity-60")}>
                <td className="px-5 py-2.5">
                  <button className="font-semibold text-acc hover:underline" onClick={() => pick(c.id)}>{fmtDate(c.date)}</button>
                  {c.status === "REOPENED" && <Badge tone="amber" className="ml-2">Reopened</Badge>}
                  <span className="block text-xs text-mute">{c.property_name}</span>
                </td>
                <td className="tabular px-3 py-2.5 text-right">{c.occupancy}%<span className="block text-xs text-mute">{c.rooms_sold} of {c.rooms_total}</span></td>
                <td className="tabular px-3 py-2.5 text-right">{inr2(c.revenue)}</td>
                <td className="tabular px-3 py-2.5 text-right">{inr2(c.collected)}</td>
                <td className="tabular px-3 py-2.5 text-right"><Difference v={c.difference} /></td>
                <td className="px-5 py-2.5 text-mute">{c.closed_by_name}<span className="block text-xs">{fmtDateTime(c.closed_at)}</span></td>
              </tr>
            ))}
            {r.data && !rows.length && <tr><td colSpan={6} className="px-5 py-8 text-center text-mute">No day closed yet.</td></tr>}
          </tbody>
        </table>
      </div>
      {(r.data?.next || page > 1) && (
        <div className="flex justify-end gap-2 border-t border-line px-5 py-3">
          <Button size="sm" variant="outline" disabled={page === 1} onClick={() => setPage(page - 1)}>Newer</Button>
          <Button size="sm" variant="outline" disabled={!r.data?.next} onClick={() => setPage(page + 1)}>Older</Button>
        </div>
      )}
    </Card>
  );
}
