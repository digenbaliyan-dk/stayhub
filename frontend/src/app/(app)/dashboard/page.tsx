"use client";

import type { EChartsOption } from "echarts";
import {
  ArrowDownRight, ArrowUpRight, BadgeCheck, BedDouble, CalendarClock, Hotel, IndianRupee, LogIn, LogOut, Percent,
  Star, TrendingUp,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { EChart } from "@/components/charts/echart";
import { axisBase, INK, MUTE, SEQ, SERIES, tooltipBase } from "@/components/charts/theme";
import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/useApi";
import { cn, inr, inrShort, num } from "@/lib/utils";

type Summary = {
  sample: boolean;
  scope: string;
  kpis: Record<string, number>;
  trend: { date: string; revenue: number; occupancy: number }[];
  occupancy_by_cluster: { cluster: string; occupancy: number; properties: number }[];
  top_properties: { name: string; cluster: string; occupancy: number; revenue: number }[];
  room_mix: { name: string; value: number }[];
  channel_mix: { name: string; type: string; value: number; commission: number }[];
};

// Fields ECharts passes to tooltip and label formatters.
type P = { dataIndex: number; value: number; name: string; percent: number };

const day = (d: string) => new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

function Kpi({
  icon: I, label, value, hint, delta, tone = "blue", i = 0,
}: {
  icon: typeof Hotel; label: string; value: string; hint?: string; delta?: number; tone?: "blue" | "teal" | "amber" | "violet"; i?: number;
}) {
  const tones = {
    blue: "bg-acc-soft text-acc",
    teal: "bg-ok-soft text-ok",
    amber: "bg-amber-50 text-amber-600",
    violet: "bg-violet-50 text-violet-600",
  };
  return (
    <Card className="rise p-5" style={{ animationDelay: `${i * 50}ms` }}>
      <div className="flex items-center justify-between">
        <span className="text-[13px] font-medium text-mute">{label}</span>
        <span className={cn("grid h-9 w-9 place-items-center rounded-xl", tones[tone])}>
          <I className="h-[18px] w-[18px]" strokeWidth={2} />
        </span>
      </div>
      <b className="tabular mt-2 block text-[28px] font-bold leading-none tracking-tight text-ink">{value}</b>
      <div className="mt-2 flex items-center gap-2 text-xs text-mute">
        {delta !== undefined && (
          <span className={cn("inline-flex items-center gap-0.5 font-semibold", delta >= 0 ? "text-ok" : "text-bad")}>
            {delta >= 0 ? <ArrowUpRight className="h-3.5 w-3.5" /> : <ArrowDownRight className="h-3.5 w-3.5" />}
            {Math.abs(delta)} pts
          </span>
        )}
        {hint}
      </div>
    </Card>
  );
}

function MiniStat({ icon: I, label, value }: { icon: typeof Hotel; label: string; value: string }) {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-line bg-card px-4 py-3">
      <I className="h-4 w-4 text-mute" />
      <span className="text-[13px] text-mute">{label}</span>
      <b className="tabular ml-auto text-sm text-ink">{value}</b>
    </div>
  );
}

export default function DashboardPage() {
  const { me } = useAuth();
  const router = useRouter();
  const [days, setDays] = useState(30);
  // Roles without the dashboard (e.g. housekeeping staff) go to their first screen instead.
  const noDashboard = !!me && !me.menu.some((m) => m.code === "DASHBOARD");
  const home = noDashboard ? me.menu[0]?.route ?? null : null;
  useEffect(() => {
    if (home) router.replace(home);
  }, [home, router]);
  const { data, error, loading } = useApi<Summary>(noDashboard ? null : `/api/dashboard/summary/?days=${days}`);

  if (noDashboard) return <p className="text-sm text-mute">{home ? "Opening your screen…" : "Your role has no screens yet. Ask the Super admin."}</p>;
  if (error) return <p className="text-sm text-bad">{error}</p>;
  const k = data?.kpis;

  const revenueOpt: EChartsOption | null = data && {
    grid: { left: 8, right: 16, top: 16, bottom: 4, containLabel: true },
    tooltip: {
      ...tooltipBase,
      trigger: "axis",
      axisPointer: { type: "line", lineStyle: { color: "#c3ccda" } },
      valueFormatter: (v) => inr(Number(v)),
    },
    xAxis: { type: "category", data: data.trend.map((t) => day(t.date)), boundaryGap: false, ...axisBase, splitLine: { show: false } },
    yAxis: { type: "value", ...axisBase, axisLabel: { ...axisBase.axisLabel, formatter: (v: number) => inrShort(v) } },
    series: [
      {
        name: "Revenue",
        type: "line",
        smooth: true,
        symbol: "circle",
        symbolSize: 8,
        showSymbol: false,
        lineStyle: { width: 2, color: SERIES[0] },
        itemStyle: { color: SERIES[0], borderColor: "#fff", borderWidth: 2 },
        areaStyle: {
          color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: "rgba(37,125,224,.22)" }, { offset: 1, color: "rgba(37,125,224,0)" }] },
        },
        data: data.trend.map((t) => t.revenue),
      },
    ],
  };

  const occOpt: EChartsOption | null = data && {
    grid: { left: 8, right: 16, top: 16, bottom: 4, containLabel: true },
    tooltip: { ...tooltipBase, trigger: "axis", axisPointer: { type: "line", lineStyle: { color: "#c3ccda" } }, valueFormatter: (v) => `${v}%` },
    xAxis: { type: "category", data: data.trend.map((t) => day(t.date)), boundaryGap: false, ...axisBase, splitLine: { show: false } },
    yAxis: { type: "value", min: 0, max: 100, ...axisBase, axisLabel: { ...axisBase.axisLabel, formatter: "{value}%" } },
    series: [
      {
        name: "Occupancy",
        type: "line",
        smooth: true,
        showSymbol: false,
        symbolSize: 8,
        lineStyle: { width: 2, color: SERIES[2] },
        itemStyle: { color: SERIES[2], borderColor: "#fff", borderWidth: 2 },
        data: data.trend.map((t) => t.occupancy),
        markLine: {
          silent: true,
          symbol: "none",
          lineStyle: { color: "#c3ccda", type: "dashed" },
          label: { color: MUTE, fontSize: 11, formatter: "Target 70%", position: "insideEndTop" },
          data: [{ yAxis: 70 }],
        },
      },
    ],
  };

  const clusterOpt: EChartsOption | null = data && {
    grid: { left: 8, right: 36, top: 4, bottom: 4, containLabel: true },
    tooltip: {
      ...tooltipBase,
      trigger: "item",
      formatter: (p: unknown) => {
        const c = data.occupancy_by_cluster[(p as P).dataIndex];
        return `<b>${c.cluster}</b><br/>${c.occupancy}% occupied tonight<br/><span style="color:${MUTE}">${c.properties} guest houses</span>`;
      },
    },
    xAxis: { type: "value", max: 100, show: false },
    yAxis: { type: "category", inverse: true, data: data.occupancy_by_cluster.map((c) => c.cluster.replace(" cluster", "")), ...axisBase, axisLabel: { color: INK, fontSize: 12 } },
    series: [
      {
        type: "bar",
        barWidth: 14,
        data: data.occupancy_by_cluster.map((c) => ({
          value: c.occupancy,
          itemStyle: { color: SEQ[Math.min(6, Math.max(2, Math.round(c.occupancy / 15)))], borderRadius: [0, 4, 4, 0] },
        })),
        label: { show: true, position: "right", color: INK, fontSize: 12, fontWeight: 600, formatter: "{c}%" },
        showBackground: true,
        backgroundStyle: { color: "#f1f4f9", borderRadius: [0, 4, 4, 0] },
      },
    ],
  };

  const channelOpt: EChartsOption | null = data && (() => {
    const rows = [...data.channel_mix].sort((a, b) => b.value - a.value);
    return {
      grid: { left: 8, right: 64, top: 4, bottom: 4, containLabel: true },
      tooltip: {
        ...tooltipBase,
        trigger: "item",
        formatter: (p: unknown) => {
          const c = rows[(p as P).dataIndex];
          return `<b>${c.name}</b><br/>${inr(c.value)}<br/><span style="color:${MUTE}">${c.type} · commission ${c.commission}%</span>`;
        },
      },
      xAxis: { type: "value", show: false },
      yAxis: { type: "category", inverse: true, data: rows.map((c) => c.name), ...axisBase, axisLabel: { color: INK, fontSize: 12 } },
      series: [
        {
          type: "bar",
          barWidth: 12,
          itemStyle: { color: SERIES[0], borderRadius: [0, 4, 4, 0] },
          data: rows.map((c) => c.value),
          label: { show: true, position: "right", color: MUTE, fontSize: 11, formatter: (p: unknown) => inrShort((p as P).value) },
        },
      ],
    } as EChartsOption;
  })();

  const roomOpt: EChartsOption | null = data && {
    tooltip: { ...tooltipBase, trigger: "item", formatter: (p: unknown) => `<b>${(p as P).name}</b><br/>${num((p as P).value)} (${(p as P).percent}%)` },
    legend: { bottom: 0, icon: "circle", itemWidth: 8, itemHeight: 8, textStyle: { color: MUTE, fontSize: 11 } },
    series: [
      {
        type: "pie",
        radius: ["52%", "76%"],
        center: ["50%", "42%"],
        padAngle: 1.5,
        itemStyle: { borderColor: "#fff", borderWidth: 2, borderRadius: 4 },
        label: { show: false },
        data: data.room_mix.map((r, i) => ({ ...r, itemStyle: { color: SERIES[i] } })),
      },
    ],
  };

  const multiCluster = (data?.occupancy_by_cluster.length ?? 0) > 1;

  return (
    <div>
      <PageTitle
        title={`Good ${new Date().getHours() < 12 ? "morning" : new Date().getHours() < 17 ? "afternoon" : "evening"}, ${me?.name}`}
        subtitle={data ? `${data.scope} · ${new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", year: "numeric" })}` : "Loading…"}
      >
        <div className="flex items-center gap-3">
          {data?.sample && (
            <Badge tone="amber" title="Bookings are not built yet; occupancy and revenue are sample numbers from the real room inventory.">
              Sample figures until Bookings go live
            </Badge>
          )}
          <div className="flex rounded-xl border border-line bg-card p-1 text-sm">
            {[7, 30, 90].map((d) => (
              <button
                key={d}
                onClick={() => setDays(d)}
                className={cn("rounded-lg px-3 py-1.5 font-medium transition", days === d ? "bg-acc text-white" : "text-mute hover:text-ink")}
              >
                {d} days
              </button>
            ))}
          </div>
        </div>
      </PageTitle>

      {loading && !data ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => (
            <div key={i} className="h-32 animate-pulse rounded-2xl bg-card" />
          ))}
        </div>
      ) : (
        k && data && (
          <div className="space-y-6">
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <Kpi i={0} icon={Percent} label="Occupancy tonight" value={`${k.occupancy_tonight}%`} delta={k.occupancy_change} hint="vs last week" />
              <Kpi i={1} icon={BedDouble} tone="teal" label="Rooms free tonight" value={num(k.rooms_free_tonight)} hint={`of ${num(k.rooms)} rooms + dorm beds${k.rooms_out_of_order ? ` · ${num(k.rooms_out_of_order)} out of order` : ""}${k.rooms_dirty ? ` · ${num(k.rooms_dirty)} to clean` : ""}`} />
              <Kpi i={2} icon={IndianRupee} tone="violet" label="Revenue today" value={inr(k.revenue_today)} hint={`ADR ${inr(k.adr)} · RevPAR ${inr(k.revpar)}`} />
              <Kpi i={3} icon={TrendingUp} tone="amber" label={`Revenue, last ${days} days`} value={inrShort(k.revenue_period)} hint="all channels" />
            </div>

            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
              <MiniStat icon={Hotel} label="Guest houses" value={num(k.properties)} />
              <MiniStat icon={CalendarClock} label="Clusters" value={num(k.clusters)} />
              <MiniStat icon={LogIn} label="Arrivals today" value={num(k.arrivals_today)} />
              <MiniStat icon={LogOut} label="Departures today" value={num(k.departures_today)} />
              <MiniStat icon={BadgeCheck} label="Pending approvals" value={num(k.pending_approvals)} />
            </div>

            {k.low_reviews_waiting > 0 && (
              <Link href="/feedback?show=need" className="flex items-center gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 hover:bg-red-100">
                <Star className="h-4 w-4 shrink-0" />
                <span><b>{num(k.low_reviews_waiting)} low rating{k.low_reviews_waiting === 1 ? "" : "s"}</b> from the last 30 days without a reply</span>
                <span className="ml-auto shrink-0 font-semibold">Open</span>
              </Link>
            )}

            <div className="grid gap-6 xl:grid-cols-3">
              <Card className="xl:col-span-2">
                <CardHeader title="Revenue" subtitle={`Daily room revenue, last ${days} days`} />
                <CardBody>{revenueOpt && <EChart option={revenueOpt} height={290} />}</CardBody>
              </Card>
              <Card>
                {multiCluster ? (
                  <>
                    <CardHeader title="Occupancy by cluster" subtitle="Tonight" />
                    <CardBody>{clusterOpt && <EChart option={clusterOpt} height={290} />}</CardBody>
                  </>
                ) : (
                  <>
                    <CardHeader title="Room inventory" subtitle="Rooms and dorm beds by category" />
                    <CardBody>{roomOpt && <EChart option={roomOpt} height={290} />}</CardBody>
                  </>
                )}
              </Card>
            </div>

            <div className="grid gap-6 xl:grid-cols-3">
              <Card className="xl:col-span-2">
                <CardHeader title="Occupancy" subtitle={`Share of rooms and beds sold each night, last ${days} days`} />
                <CardBody>{occOpt && <EChart option={occOpt} height={260} />}</CardBody>
              </Card>
              <Card>
                <CardHeader title="Booking channels" subtitle={`Revenue by source, last ${days} days`} />
                <CardBody>{channelOpt && <EChart option={channelOpt} height={260} />}</CardBody>
              </Card>
            </div>

            <div className="grid gap-6 xl:grid-cols-3">
              <Card className="overflow-hidden xl:col-span-2">
                <CardHeader title="Guest houses by occupancy" subtitle="Tonight, highest first" />
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-y border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                        <th className="px-5 py-2.5 font-semibold">Guest house</th>
                        <th className="px-5 py-2.5 font-semibold">Cluster</th>
                        <th className="px-5 py-2.5 font-semibold">Occupancy</th>
                        <th className="px-5 py-2.5 text-right font-semibold">Revenue today</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.top_properties.map((p) => (
                        <tr key={p.name} className="border-b border-line last:border-0 hover:bg-bg/50">
                          <td className="px-5 py-3 font-semibold text-ink">TRH {p.name}</td>
                          <td className="px-5 py-3 text-mute">{p.cluster.replace(" cluster", "")}</td>
                          <td className="px-5 py-3">
                            <div className="flex items-center gap-3">
                              <div className="h-1.5 w-28 overflow-hidden rounded-full bg-bg">
                                <div className="h-full rounded-full bg-ok" style={{ width: `${p.occupancy}%` }} />
                              </div>
                              <span className="tabular text-xs font-semibold text-ink">{p.occupancy}%</span>
                            </div>
                          </td>
                          <td className="tabular px-5 py-3 text-right text-ink">{inr(p.revenue)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
              {multiCluster && (
                <Card>
                  <CardHeader title="Room inventory" subtitle="Rooms and dorm beds by category" />
                  <CardBody>{roomOpt && <EChart option={roomOpt} height={300} />}</CardBody>
                </Card>
              )}
            </div>
          </div>
        )
      )}
    </div>
  );
}
