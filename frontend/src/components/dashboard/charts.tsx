"use client";

import type { EChartsOption } from "echarts";
import { useRouter } from "next/navigation";

import { EChart } from "@/components/charts/echart";
import { axisBase, fillOf, INK, LAKE, MARIGOLD, MUTE, PINE, tooltipBase } from "@/components/charts/theme";
import { longDay, plural, shortDay, weekday, type House, type Night, type Source, type WeekDay } from "@/lib/dashboard";
import { inr, inrShort } from "@/lib/utils";

const short = (cluster: string) => cluster.replace(" cluster", "");
const Nothing = ({ text = "No bookings in this period." }) => <p className="py-10 text-sm text-mute">{text}</p>;

/** Every guest house as a tile: its size is the number of rooms, its shade how full it is. */
export function HouseMap({ houses, clusters, canOpen }: {
  houses: House[]; clusters: { cluster: string; occupancy: number }[]; canOpen: boolean;
}) {
  const router = useRouter();
  const tile = (h: House) => {
    const f = fillOf(h.occupancy);
    return {
      name: h.name, value: h.rooms, house: h, itemStyle: { color: f.color },
      label: { color: f.ink, formatter: `{p|${h.occupancy}%}\n${h.name}`, rich: { p: { fontWeight: 700, fontSize: 12, color: f.ink, lineHeight: 16 } } },
    };
  };
  const grouped = clusters.length > 1;
  const option: EChartsOption = {
    tooltip: {
      ...tooltipBase,
      formatter: (p: unknown) => {
        const { house: h, name } = (p as { data: { house?: House; name: string } }).data;
        return h
          ? `<b>TRH ${h.name}</b><br/>${h.occupancy}% full, ${plural(h.rooms, "room")}<br/>${inr(h.revenue)} today`
          : `<b>${name}</b>`;
      },
    },
    series: [{
      type: "treemap", roam: false, nodeClick: false, breadcrumb: { show: false },
      left: 0, right: 0, top: 0, bottom: 0, visibleMin: 0, squareRatio: 0.8,
      // A tile too narrow for its label keeps it in the tooltip.
      labelLayout: (p: { rect: { width: number } }) => (p.rect.width < 34 ? { x: -999 } : {}),
      label: { fontSize: 11, lineHeight: 15, position: "insideTopLeft", padding: [2, 0, 0, 2], overflow: "truncate" },
      levels: grouped
        ? [
            { itemStyle: { gapWidth: 8, borderWidth: 0 } },
            { itemStyle: { gapWidth: 2, borderWidth: 0, borderColor: "#fff" }, upperLabel: { show: true, height: 24, color: INK, fontSize: 12, fontWeight: 600, padding: [0, 0, 0, 1] } },
            { itemStyle: { borderRadius: 4 } },
          ]
        : [{ itemStyle: { gapWidth: 3, borderWidth: 0 } }, { itemStyle: { borderRadius: 4 } }],
      data: grouped
        ? clusters.map((c) => ({
            name: `${c.occupancy}%  ${short(c.cluster)}`,
            children: houses.filter((h) => h.cluster === c.cluster && h.rooms > 0).map(tile),
          })).filter((c) => c.children.length)
        : houses.filter((h) => h.rooms > 0).map(tile),
    }],
  };
  return (
    <EChart
      option={option}
      height={452}
      label={`How full each guest house is tonight. ${clusters.map((c) => `${short(c.cluster)} ${c.occupancy}%`).join(", ")}`}
      onClick={canOpen ? (p) => {
        const h = (p.data as { house?: House } | undefined)?.house;
        if (h) router.push(`/properties/${h.id}`);
      } : undefined}
    />
  );
}

/** Earnings of each night as columns; only the best one carries its amount. */
export function Earnings({ trend }: { trend: Night[] }) {
  const best = trend.reduce((a, t, i) => (t.revenue > trend[a].revenue ? i : a), 0);
  if (!trend[best]?.revenue) return <Nothing />;
  const option: EChartsOption = {
    grid: { left: 10, right: 8, top: 24, bottom: 0, containLabel: true },
    tooltip: {
      ...tooltipBase, trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: "rgba(20,32,51,.05)" } },
      formatter: (p: unknown) => {
        const t = trend[(p as { dataIndex: number }[])[0].dataIndex];
        return `${longDay(t.date)}<br/><b>${inr(t.revenue)}</b>`;
      },
    },
    xAxis: { type: "category", data: trend.map((t) => shortDay(t.date)), ...axisBase, splitLine: { show: false } },
    yAxis: { type: "value", splitNumber: 3, ...axisBase, axisLabel: { ...axisBase.axisLabel, formatter: (v: number) => (v ? inrShort(v) : "0") } },
    series: [{
      type: "bar", barMaxWidth: 24, barCategoryGap: "28%", itemStyle: { color: LAKE, borderRadius: [4, 4, 0, 0] },
      data: trend.map((t, i) => (i === best
        ? { value: t.revenue, label: { show: true, position: "top", align: i > trend.length * 0.9 ? "right" : "center", offset: i > trend.length * 0.9 ? [12, 0] : [0, 0], color: INK, fontWeight: 600, fontSize: 12, formatter: inrShort(t.revenue) } }
        : t.revenue)),
    }],
  };
  return <EChart option={option} height={270} label={`Room earnings each night. Best: ${longDay(trend[best].date)}, ${inr(trend[best].revenue)}`} />;
}

const GROUPS: { name: string; color: string; types: string[] }[] = [
  { name: "Booking sites", color: LAKE, types: ["OTA"] },
  { name: "Direct", color: MARIGOLD, types: ["Own website", "Walk-in or phone"] },
  { name: "Govt and companies", color: PINE, types: ["Corporate or govt"] },
];

/** Earnings flowing from each source into the three ways a guest reaches us. */
export function MoneyFlow({ sources }: { sources: Source[] }) {
  const rows = GROUPS.flatMap((g) => sources.filter((s) => g.types.includes(s.type) && s.value > 0)
    .sort((a, b) => b.value - a.value).map((s) => ({ ...s, group: g })));
  const total = rows.reduce((a, r) => a + r.value, 0);
  if (!total) return <Nothing />;
  const sum = (g: string) => rows.filter((r) => r.group.name === g).reduce((a, r) => a + r.value, 0);
  const share = (v: number) => `${Math.round((100 * v) / total)}%`;
  const used = GROUPS.filter((g) => sum(g.name) > 0);
  const option: EChartsOption = {
    tooltip: {
      ...tooltipBase, trigger: "item",
      formatter: (p: unknown) => {
        const { data: d } = p as { data: { name?: string; source?: string; value?: number; amount?: number } };
        const v = d.amount ?? d.value ?? 0;
        return `<b>${(d.source ?? d.name ?? "").trim()}</b><br/>${inr(v)} (${share(v)})`;
      },
    },
    series: [{
      type: "sankey", left: 4, right: 128, top: 8, bottom: 8, nodeWidth: 10, nodeGap: 16, draggable: false, layoutIterations: 0,
      emphasis: { focus: "adjacency" },
      label: { color: INK, fontSize: 12 },
      lineStyle: { color: "source", opacity: 0.28, curveness: 0.5 },
      // A trailing space keeps a source and a group with the same name apart.
      data: [
        ...rows.map((r) => ({ name: `${r.name} `, amount: r.value, itemStyle: { color: r.group.color, borderWidth: 0 }, label: { ...(r.value < total / 20 && { textBorderColor: "#fff", textBorderWidth: 3 }), formatter: `${r.name}  {m|${inrShort(r.value)}}`, rich: { m: { color: MUTE, fontSize: 12 } } } })),
        ...used.map((g) => ({ name: g.name, amount: sum(g.name), itemStyle: { color: g.color, borderWidth: 0 }, label: { formatter: `{b|${share(sum(g.name))}}\n${g.name}`, rich: { b: { fontSize: 18, fontWeight: 700, color: INK, lineHeight: 24 } } } })),
      ],
      links: rows.map((r) => ({ source: `${r.name} `, target: r.group.name, value: r.value })),
    } as never],
  };
  return <EChart option={option} height={320} label={`Earnings by source. ${used.map((g) => `${g.name} ${share(sum(g.name))}`).join(", ")}`} />;
}

/** Check-ins above the line, check-outs below it, for the next seven days. */
export function WeekAhead({ week }: { week: WeekDay[] }) {
  if (!week.some((d) => d.arrivals || d.departures)) return <Nothing text="No check-ins or check-outs yet." />;
  const bar = { type: "bar" as const, stack: "day", barMaxWidth: 24 };
  const label = { show: true, color: INK, fontSize: 11 };
  const room = 1.15 * Math.max(1, ...week.flatMap((d) => [d.arrivals, d.departures])); // leaves space for the numbers
  const option: EChartsOption = {
    grid: { left: 0, right: 0, top: 8, bottom: 28 },
    tooltip: {
      ...tooltipBase, trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: "rgba(20,32,51,.05)" } },
      formatter: (p: unknown) => {
        const d = week[(p as { dataIndex: number }[])[0].dataIndex];
        return `${longDay(d.date)}<br/>${plural(d.arrivals, "check-in")}<br/>${plural(d.departures, "check-out")}`;
      },
    },
    xAxis: { type: "category", data: week.map((d, i) => (i ? weekday(d.date) : "Today")), ...axisBase, position: "bottom", axisLabel: { ...axisBase.axisLabel, interval: 0 }, splitLine: { show: false } },
    yAxis: { type: "value", show: false, min: -room, max: room },
    series: [
      { ...bar, name: "Check-ins", itemStyle: { color: LAKE, borderRadius: [4, 4, 0, 0] }, label: { ...label, position: "top" }, data: week.map((d) => d.arrivals) },
      { ...bar, name: "Check-outs", itemStyle: { color: "#a9b8c9", borderRadius: [0, 0, 4, 4] }, label: { ...label, position: "bottom", formatter: (p: unknown) => String(-(p as { value: number }).value) }, data: week.map((d) => -d.departures) },
    ],
  };
  return (
    <>
      <div className="flex gap-5 text-xs text-mute">
        <span className="flex items-center gap-1.5"><i className="h-2.5 w-2.5 rounded-sm" style={{ background: LAKE }} />Check-ins</span>
        <span className="flex items-center gap-1.5"><i className="h-2.5 w-2.5 rounded-sm bg-[#a9b8c9]" />Check-outs</span>
      </div>
      <EChart option={option} height={302} label={`Next seven days. ${week.map((d) => `${longDay(d.date)}: ${d.arrivals} in, ${d.departures} out`).join("; ")}`} />
    </>
  );
}
