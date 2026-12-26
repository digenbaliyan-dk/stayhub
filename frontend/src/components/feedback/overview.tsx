"use client";

import type { EChartsOption } from "echarts";

import { EChart } from "@/components/charts/echart";
import { INK, MUTE, SERIES, axisBase, tooltipBase } from "@/components/charts/theme";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import type { FeedbackSummary, Rated } from "@/lib/feedback";
import { cn, num } from "@/lib/utils";

/** Figures of the chosen period: tiles, spread of stars, trend, and the guest houses that need care. */
export function Overview({ s, onNeed, onPlace }: { s: FeedbackSummary; onNeed: () => void; onPlace: (id: number) => void }) {
  const share = (n: number, of: number) => (of ? `${Math.round((100 * n) / of)}%` : "–");
  const top = Math.max(1, ...s.spread.map((x) => x.count));
  const day = (d: string) => new Date(`${d}T00:00`).toLocaleDateString("en-IN", s.trend_step === "month" ? { month: "short", year: "2-digit" } : { day: "numeric", month: "short" });
  const trend: EChartsOption = {
    grid: { left: 8, right: 16, top: 24, bottom: 4, containLabel: true },
    tooltip: {
      ...tooltipBase, trigger: "axis", axisPointer: { type: "line", lineStyle: { color: "#c3ccda" } },
      formatter: (p: unknown) => {
        const t = s.trend[(p as { dataIndex: number }[])[0].dataIndex];
        return `${s.trend_step === "week" ? "Week from " : ""}${day(t.from)}<br/><b>${t.average} stars</b><br/><span style="color:${MUTE}">${t.reviews} review${t.reviews === 1 ? "" : "s"}</span>`;
      },
    },
    xAxis: { type: "category", data: s.trend.map((t) => day(t.from)), ...axisBase, splitLine: { show: false } },
    yAxis: { type: "value", min: 1, max: 5, interval: 1, ...axisBase },
    series: [{
      name: "Average", type: "line", symbol: "circle", symbolSize: 8, lineStyle: { width: 2, color: SERIES[0] }, itemStyle: { color: SERIES[0], borderColor: "#fff", borderWidth: 2 },
      label: { show: s.trend.length <= 13, position: "top", color: INK, fontSize: 11 }, data: s.trend.map((t) => t.average),
    }],
  };
  return (
    <>
      <div className="mb-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Tile label="Average rating" value={s.average === null ? "–" : `${s.average.toFixed(1)} ★`} sub={`${num(s.reviews)} review${s.reviews === 1 ? "" : "s"}, all sources`} />
        <Tile label="Happy guests" value={share(s.happy, s.reviews)} sub="gave 4 or 5 stars" />
        <Tile label="Need a reply" value={num(s.need_reply)} sub="1 or 2 stars, no reply yet" bad={s.need_reply > 0} onClick={onNeed} />
        <Tile label="Answered our survey" value={share(s.answered, s.asked)} sub={`${num(s.answered)} of ${num(s.asked)} guests asked`} />
      </div>
      {s.reviews > 0 && (
        <div className="mb-5 grid gap-5 lg:grid-cols-3">
          <Card>
            <CardHeader title="Ratings" />
            <CardBody className="space-y-2">
              {s.spread.map((x) => <Bar key={x.stars} label={`${x.stars} ★`} share={x.count / top} value={num(x.count)} low={x.stars <= 2} />)}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="What guests rated" subtitle="Average stars in our own survey" />
            <CardBody className="space-y-2">
              {s.areas.map((a) => <Bar key={a.key} wide label={a.name} share={(a.average ?? 0) / 5} value={a.average?.toFixed(1) ?? "–"} low={a.average !== null && a.average < 3} />)}
              <p className="pt-2 text-[13px] text-mute">{s.sources.map((x) => `${x.name} ${x.average.toFixed(1)} (${x.reviews})`).join(" · ")}</p>
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Average rating" subtitle={s.trend_step === "week" ? "Week by week" : "Month by month"} />
            <CardBody><EChart option={trend} height={180} /></CardBody>
          </Card>
        </div>
      )}
      {s.lowest.length > 0 && (
        <div className="mb-5 grid gap-5 lg:grid-cols-2">
          <Places title="Lowest rated" min={s.min_reviews} rows={s.lowest} onPlace={onPlace} />
          {s.best.length > 0 && <Places title="Best rated" min={s.min_reviews} rows={s.best} onPlace={onPlace} />}
        </div>
      )}
    </>
  );
}

function Places({ title, rows, min, onPlace }: { title: string; rows: Rated[]; min: number; onPlace: (id: number) => void }) {
  return (
    <Card>
      <CardHeader title={title} subtitle={`Guest houses with ${min} or more reviews`} />
      <CardBody className="space-y-2">
        {rows.map((r) => (
          <button key={r.id} onClick={() => onPlace(r.id)} className="block w-full rounded-lg text-left hover:bg-bg">
            <Bar wide label={r.name} share={r.average / 5} value={r.average.toFixed(1)} note={`${r.reviews}`} low={r.average < 3} />
          </button>
        ))}
      </CardBody>
    </Card>
  );
}

function Bar({ label, share, value, note, low, wide }: { label: string; share: number; value: string; note?: string; low?: boolean; wide?: boolean }) {
  return (
    <span className="flex items-center gap-3 text-sm">
      <span className={cn("shrink-0 truncate text-ink", wide ? "w-28" : "w-9")}>{label}</span>
      <span className="h-2.5 min-w-0 flex-1 overflow-hidden rounded-full bg-bg"><span className={cn("block h-full rounded-full", low ? "bg-bad" : "bg-acc")} style={{ width: `${100 * share}%` }} /></span>
      <span className="tabular w-8 shrink-0 text-right font-semibold text-ink">{value}</span>
      {note && <span className="tabular w-20 shrink-0 text-right text-xs text-mute">{note} reviews</span>}
    </span>
  );
}

function Tile({ label, value, sub, bad, onClick }: { label: string; value: string; sub: string; bad?: boolean; onClick?: () => void }) {
  const body = (
    <>
      <span className="block text-xs font-semibold uppercase tracking-wide text-mute">{label}</span>
      <span className={cn("tabular mt-1 block text-xl font-bold sm:text-2xl", bad ? "text-bad" : "text-ink")}>{value}</span>
      <span className="block text-xs text-mute">{sub}</span>
    </>
  );
  return <Card className="p-4">{onClick ? <button className="w-full text-left" onClick={onClick}>{body}</button> : body}</Card>;
}
