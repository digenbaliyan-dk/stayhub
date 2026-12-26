"use client";

import { AlertTriangle, CheckCircle2, Download, OctagonX } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { DataTable } from "@/components/reports/data-table";
import { PeriodBar } from "@/components/reports/period";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/field";
import { download } from "@/lib/api";
import { fmtDate } from "@/lib/bookings";
import { type ExportRow, type Period, type Places, type Preview, type TableData, presets, query, search } from "@/lib/reports";
import { useApi } from "@/lib/useApi";
import { cn, inr2 } from "@/lib/utils";

type Options = Places & { may_export: boolean };
type What = "tally" | "ledgers" | "state" | "state-csv";

const lastMonth = (): Period => {
  const p = presets().find((x) => x.key === "last")!;
  return { from: p.from, to: p.to, place: "" };
};

/** Files for Tally and the state accounts system: what is in them, what to check, and what was made before. */
export function Exports() {
  const options = useApi<Options>("/api/accounting/options/");
  const [period, setPeriod] = useState<Period>(lastMonth);
  const { data: d, error, loading, reload } = useApi<Preview>(`/api/accounting/preview/?${search(period)}`);
  const history = useApi<ExportRow[]>("/api/accounting/history/");
  const [again, setAgain] = useState<string | null>(null);
  const [busy, setBusy] = useState<What | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const key = search(period);
  const sure = again === key; // a tick is for the chosen days only
  const may = options.data?.may_export ?? false;
  const ready = !!d && !loading && d.vouchers > 0;
  const stop = d?.checks.some((c) => c.stop) ?? false;
  const done = (system: "TALLY" | "STATE") => d?.earlier.some((e) => e.system === system) ?? false;

  const make = async (what: What) => {
    setBusy(what);
    const bad = await download("/api/accounting/export/", { what, ...query(period), again: sure });
    setFailed(bad);
    setBusy(null);
    if (!bad && what !== "ledgers") {
      setAgain(null);
      reload();
      history.reload();
    }
  };
  const button = (what: What, label: string, system?: "TALLY" | "STATE") => (
    <Button size="sm" variant={what === "ledgers" ? "outline" : "primary"} disabled={!may || !ready || !!busy || (!!system && (stop || (done(system) && !sure)))} onClick={() => make(what)}>
      <Download className="h-4 w-4" /> {busy === what ? "Making…" : label}
    </Button>
  );

  return (
    <>
      <PeriodBar value={period} onChange={(p) => { setFailed(null); setPeriod(p); }} places={options.data} />
      <ErrorNote error={failed ?? error} />
      {!d && !error && <p className="text-sm text-mute">Loading…</p>}
      {d && (
        <div className={cn("mt-2 space-y-5 transition-opacity", loading && "opacity-60")}>
          <div className="grid gap-5 lg:grid-cols-2">
            <Card className="min-w-0 p-5">
              <h2 className="font-semibold text-ink">1. Check first</h2>
              <ul className="mt-3 space-y-2.5 text-sm">
                {d.checks.map((c) => (
                  <li key={c.text} className="flex gap-2.5">
                    {c.stop ? <OctagonX className="mt-0.5 h-4 w-4 shrink-0 text-bad" /> : <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warn" />}
                    <span>{c.text} {c.link && <Link href={c.link} className="font-semibold text-acc">Open</Link>}</span>
                  </li>
                ))}
                {!d.checks.length && <li className="flex gap-2.5"><CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-ok" /> Nothing to sort out.</li>}
              </ul>
            </Card>
            <Card className="min-w-0 p-5">
              <h2 className="font-semibold text-ink">2. Make the files</h2>
              <p className="mt-1 text-sm text-mute">
                {d.vouchers.toLocaleString("en-IN")} entries{d.vouchers > 0 && `: ${Object.entries(d.types).map(([t, n]) => `${n.toLocaleString("en-IN")} ${t.toLowerCase()}`).join(", ")}`}. Debit and credit {inr2(d.debit)}.
              </p>
              {d.earlier.length > 0 && (
                <div className="mt-3 rounded-xl bg-amber-50 px-3 py-2.5 text-sm text-amber-800">
                  {d.earlier.slice(0, 3).map((e) => (
                    <p key={e.id}>
                      {e.system_name}: {e.scope}, {fmtDate(e.date_from)} to {fmtDate(e.date_to)} was already made on {fmtDate(e.created_at)} by {e.created_by_name || "someone"}.
                      {e.changed === true && <b> Entries have changed since.</b>}
                      {e.changed === false && " Nothing has changed since."}
                    </p>
                  ))}
                  {may && (
                    <label className="mt-2 flex items-start gap-2 font-semibold">
                      <input type="checkbox" className="mt-0.5 h-4 w-4 accent-[var(--acc)]" checked={sure} onChange={(e) => setAgain(e.target.checked ? key : null)} />
                      Make it again. I will remove the earlier entries first, so they are not counted twice.
                    </label>
                  )}
                </div>
              )}
              <div className="mt-4 space-y-4">
                <div>
                  <p className="mb-2 text-sm font-semibold text-ink">Tally <span className="font-normal text-mute">(import the ledgers first, then the entries)</span></p>
                  <div className="flex flex-wrap gap-2">{button("ledgers", "Ledgers (XML)")}{button("tally", "Entries (XML)", "TALLY")}</div>
                </div>
                <div>
                  <p className="mb-2 text-sm font-semibold text-ink">State accounts system{d.no_code > 0 && <span className="font-normal text-mute"> ({d.no_code} ledgers have no head code yet)</span>}</p>
                  <div className="flex flex-wrap gap-2">{button("state", "Excel", "STATE")}{button("state-csv", "CSV", "STATE")}</div>
                </div>
              </div>
              {options.data && !may && <p className="mt-4 text-xs text-mute">You can look. Head office Accounts makes the files.</p>}
            </Card>
          </div>
          <Card className="overflow-hidden">
            <CardHeader title="Totals by ledger" subtitle={`${d.scope}, ${d.period}. What the files add to each ledger.`} />
            <div className="mt-3 max-h-[28rem] overflow-y-auto"><DataTable t={ledgerTable(d)} /></div>
          </Card>
        </div>
      )}
      <Card className="mt-5 overflow-hidden">
        <CardHeader title="Files made" />
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <tbody>
              {history.data?.map((e) => (
                <tr key={e.id} className="border-t border-line">
                  <td className="px-5 py-2.5 font-semibold text-ink">{e.system_name}<span className="block text-xs font-normal text-mute">{e.scope}</span></td>
                  <td className="whitespace-nowrap px-3 py-2.5">{fmtDate(e.date_from)} to {fmtDate(e.date_to)}</td>
                  <td className="tabular px-3 py-2.5 text-right">{e.vouchers.toLocaleString("en-IN")} entries</td>
                  <td className="tabular px-3 py-2.5 text-right">{inr2(e.total)}</td>
                  <td className="px-5 py-2.5 text-mute">{new Date(e.created_at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} · {e.created_by_name}</td>
                </tr>
              ))}
              {history.data && !history.data.length && <tr><td className="px-5 pb-6 pt-2 text-mute">None yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}

function ledgerTable(d: Preview): TableData {
  return {
    title: "", note: "", count: d.ledgers.length,
    columns: [{ name: "Ledger", kind: "text" }, { name: "Tally group", kind: "text" }, { name: "State head code", kind: "text" }, { name: "Entries", kind: "int" }, { name: "Debit", kind: "money" }, { name: "Credit", kind: "money" }],
    rows: d.ledgers.map((x) => [x.name, x.group, x.code, x.entries, x.debit, x.credit]),
    totals: ["Total", "", "", "", d.debit, d.credit],
  };
}

type Gst = { scope: string; period: string; notes: string[]; tables: (TableData & { key: string })[] };

/** Working for the monthly GSTR-1 return, table by table. */
export function GstReturn() {
  const options = useApi<Options>("/api/accounting/options/");
  const [period, setPeriod] = useState<Period>(lastMonth);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const { data: d, error, loading } = useApi<Gst>(`/api/accounting/gst/?${search(period)}`);
  const get = async () => {
    setBusy(true);
    setFailed(await download(`/api/accounting/gst/file/?${search(period)}`));
    setBusy(false);
  };
  return (
    <>
      <PeriodBar value={period} onChange={setPeriod} places={options.data}>
        <Button disabled={!d || busy} onClick={get}><Download className="h-4 w-4" /> {busy ? "Making…" : "Excel"}</Button>
      </PeriodBar>
      <ErrorNote error={failed ?? error} />
      {!d && !error && <p className="text-sm text-mute">Loading…</p>}
      {d && (
        <div className={cn("mt-2 space-y-5 transition-opacity", loading && "opacity-60")}>
          {d.notes.map((n) => <p key={n} className="flex gap-2.5 rounded-xl bg-amber-50 px-4 py-2.5 text-sm text-amber-800"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /> {n}</p>)}
          {d.tables.map((t) => (
            <Card key={t.key} className="overflow-hidden">
              <CardHeader title={t.title} subtitle={t.note || undefined} />
              <div className="mt-3 max-h-96 overflow-y-auto"><DataTable t={t} /></div>
              {t.count > t.rows.length && <p className="border-t border-line px-5 py-3 text-xs text-mute">The first {t.rows.length} of {t.count.toLocaleString("en-IN")} lines. The Excel file has every line.</p>}
            </Card>
          ))}
        </div>
      )}
    </>
  );
}
