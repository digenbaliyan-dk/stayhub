"use client";

import type { EChartsOption } from "echarts";

import { EChart } from "@/components/charts/echart";
import { axisBase, INK, SERIES, tooltipBase } from "@/components/charts/theme";
import { DataTable } from "@/components/reports/data-table";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { type Mis, type Period, type TableData, search, show } from "@/lib/reports";
import { useApi } from "@/lib/useApi";
import { cn, inr, inrShort } from "@/lib/utils";

const column = (t: TableData, name: string) => t.columns.findIndex((c) => c.name === name);
const axisLine = { type: "line" as const, lineStyle: { color: "#c3ccda" } };

/** Management figures of a period: main numbers against the period before, trends, and where revenue comes from. */
export function MisView({ period }: { period: Period }) {
  const { data: d, error, loading } = useApi<Mis>(`/api/reports/mis/?${search(period)}`);
  if (error && !d) return <p className="text-sm text-bad">{error}</p>;
  if (!d) return <p className="text-sm text-mute">Loading…</p>;
  const k = d.kpis;
  const kpis: { label: string; value: string; key: string; unit: string; less?: boolean }[] = [
    { label: "Occupancy", value: `${k.occupancy}%`, key: "occupancy", unit: " pts" },
    { label: "Average room rate (ADR)", value: inr(Number(k.adr)), key: "adr", unit: "%" },
    { label: "RevPAR", value: inr(Number(k.revpar)), key: "revpar", unit: "%" },
    { label: "Room revenue", value: inrShort(Number(k.room_revenue)), key: "room_revenue", unit: "%" },
    { label: "Food and other revenue", value: inrShort(Number(k.other_revenue)), key: "other_revenue", unit: "%" },
    { label: "OTA commission", value: inrShort(Number(k.commission)), key: "commission", unit: "%", less: true },
  ];
  const one = d.daily.rows.length === 1;
  return (
    <div className={cn("space-y-5 transition-opacity", loading && "opacity-60")}>
      {error && <p className="text-sm text-bad">{error}</p>}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-3 xl:grid-cols-6">
        {kpis.map((x) => <Kpi {...x} key={x.key} change={d.change[x.key]} />)}
      </div>
      <p className="text-xs text-mute">
        {d.scope}, {d.period}. {Number(k.nights).toLocaleString("en-IN")} of {Number(k.available).toLocaleString("en-IN")} room nights sold. {k.direct}% of room revenue came without commission.
        Changes are against {d.compared_with}. Revenue is before GST.
      </p>
      {!one && (
        <div className="grid gap-5 xl:grid-cols-2">
          <Trend t={d.daily} name="Occupancy %" title="Occupancy by day" colour={SERIES[2]} max={100} fmt={(v) => `${v}%`} />
          <Trend t={d.daily} name="Room revenue" title="Room revenue by day" colour={SERIES[0]} fmt={inrShort} />
        </div>
      )}
      <div className="grid gap-5 xl:grid-cols-2">
        {d.clusters && d.clusters.rows.length > 1
          ? <Bars t={d.clusters} title="Room revenue by cluster" />
          : d.guest_houses && <Bars t={d.guest_houses} title="Room revenue by guest house" />}
        <Bars t={d.sites} title="Room revenue by booking site" />
        <Card className="min-w-0">
          <CardHeader title="Room types" />
          <div className="mt-3 pb-2"><DataTable t={d.room_types} /></div>
        </Card>
        {d.guest_houses && d.guest_houses.rows.length > 5 && <Attention t={d.guest_houses} />}
      </div>
      {d.guest_houses && (
        <Card className="overflow-hidden">
          <CardHeader title={d.guest_houses.title} subtitle="Click a heading to sort." />
          <div className="mt-3"><DataTable t={d.guest_houses} sortable /></div>
        </Card>
      )}
    </div>
  );
}

function Kpi({ label, value, change, unit, less }: { label: string; value: string; change: number | null; unit: string; less?: boolean }) {
  // A jump from almost nothing (the first weeks of use) is not worth showing as a percentage.
  const c = change === null || Math.abs(change) > 999 ? null : change;
  const good = c !== null && (less ? c <= 0 : c >= 0);
  return (
    <Card className="p-4">
      <p className="text-[13px] font-medium text-mute">{label}</p>
      <p className="tabular mt-1.5 text-2xl font-bold tracking-tight text-ink">{value}</p>
      <p className={cn("mt-1 text-xs font-semibold", c === null ? "font-normal text-mute" : good ? "text-ok" : "text-bad")}>
        {c === null ? "No earlier figures" : `${c >= 0 ? "▲" : "▼"} ${Math.abs(c)}${unit}`}
      </p>
    </Card>
  );
}

function Trend({ t, name, title, colour, fmt, max }: { t: TableData; name: string; title: string; colour: string; fmt: (v: number) => string; max?: number }) {
  const i = column(t, name);
  const option: EChartsOption = {
    grid: { left: 8, right: 16, top: 16, bottom: 4, containLabel: true },
    tooltip: { ...tooltipBase, trigger: "axis", axisPointer: axisLine, valueFormatter: (v) => fmt(Number(v)) },
    xAxis: { type: "category", data: t.rows.map((r) => show(r[0], "date").replace(/ \d+$/, "")), boundaryGap: false, ...axisBase, splitLine: { show: false } },
    yAxis: { type: "value", min: 0, max, ...axisBase, axisLabel: { ...axisBase.axisLabel, formatter: (v: number) => fmt(v) } },
    series: [{
      name: title, type: "line", showSymbol: false, symbol: "circle", symbolSize: 8, lineStyle: { width: 2, color: colour },
      itemStyle: { color: colour, borderColor: "#fff", borderWidth: 2 }, data: t.rows.map((r) => Number(r[i])),
    }],
  };
  return (
    <Card className="min-w-0">
      <CardHeader title={title} />
      <CardBody><EChart option={option} height={240} /></CardBody>
    </Card>
  );
}

/** Horizontal bars of room revenue, largest first (at most ten). */
function Bars({ t, title }: { t: TableData; title: string }) {
  const i = column(t, "Room revenue");
  const rows = t.rows.map((r) => ({ name: String(r[0]), value: Number(r[i]) })).sort((a, b) => b.value - a.value).slice(0, 10);
  const option: EChartsOption = {
    grid: { left: 8, right: 64, top: 4, bottom: 4, containLabel: true },
    tooltip: { ...tooltipBase, trigger: "axis", axisPointer: { type: "none" }, valueFormatter: (v) => inr(Number(v)) },
    xAxis: { type: "value", show: false },
    yAxis: { type: "category", inverse: true, data: rows.map((r) => r.name), ...axisBase, axisLabel: { ...axisBase.axisLabel, color: INK, width: 150, overflow: "truncate" } },
    series: [{
      name: "Room revenue", type: "bar", barMaxWidth: 18, itemStyle: { color: SERIES[0], borderRadius: [0, 4, 4, 0] }, data: rows.map((r) => r.value),
      label: { show: true, position: "right", color: INK, fontSize: 11, fontFamily: "inherit", formatter: (p) => inrShort(Number(p.value)) },
    }],
  };
  return (
    <Card className="min-w-0">
      <CardHeader title={title} subtitle={t.rows.length > 10 ? "The ten largest" : undefined} />
      <CardBody>{rows.length ? <EChart option={option} height={Math.max(120, rows.length * 32)} /> : <p className="text-sm text-mute">Nothing in this period.</p>}</CardBody>
    </Card>
  );
}

function Attention({ t }: { t: TableData }) {
  const occ = column(t, "Occupancy %");
  const sorted = [...t.rows].sort((a, b) => Number(b[occ]) - Number(a[occ]));
  const list = (title: string, rows: TableData["rows"]) => (
    <div>
      <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-mute">{title}</p>
      <ul className="space-y-2 text-sm">
        {rows.map((r) => <li key={String(r[0])} className="flex justify-between gap-3"><span className="text-ink">{r[0]}</span><b className="tabular">{r[occ]}%</b></li>)}
      </ul>
    </div>
  );
  return (
    <Card className="min-w-0">
      <CardHeader title="Highest and lowest occupancy" />
      <CardBody className="grid gap-6 sm:grid-cols-2">
        {list("Highest", sorted.slice(0, 5))}
        {list("Lowest", sorted.slice(-5).reverse())}
      </CardBody>
    </Card>
  );
}
