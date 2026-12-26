"use client";

import { useState } from "react";

import { FILL, fillOf } from "@/components/charts/theme";
import { longDay, shortDay, weekdayNo, type Night } from "@/lib/dashboard";
import { cn } from "@/lib/utils";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** Every night as a square on a calendar: the darker, the fuller. Long periods run sideways, a week per column. */
export function Nights({ trend }: { trend: Night[] }) {
  const [at, setAt] = useState<Night | null>(null);
  if (!trend.length) return null;
  const sideways = trend.length > 31;
  const blank = weekdayNo(trend[0].date);
  const weeks = Math.ceil((blank + trend.length) / 7);
  const shown = at ?? trend[trend.length - 1];
  const average = Math.round(trend.reduce((a, t) => a + t.occupancy, 0) / trend.length);
  return (
    <div className="flex h-full flex-col">
      <p className="mb-4 text-sm text-mute" aria-hidden>
        {longDay(shown.date)} <b className="ml-1 text-base text-ink">{Math.round(shown.occupancy)}%</b>
      </p>
      <div
        role="img"
        aria-label={`Average ${average}% full, from ${shortDay(trend[0].date)} to ${shortDay(trend[trend.length - 1].date)}`}
        className={cn("grid", sideways ? "gap-[3px]" : "gap-1.5")}
        style={sideways
          ? { gridTemplateRows: "repeat(7, 24px)", gridTemplateColumns: `28px repeat(${weeks}, minmax(0, 1fr))`, gridAutoFlow: "column" }
          : { gridTemplateColumns: "repeat(7, minmax(0, 1fr))" }}
        onPointerLeave={() => setAt(null)}
      >
        {DAYS.map((d, i) => (
          <span key={d} className={cn("text-[11px] text-mute", sideways ? "self-center" : "text-center")}>{sideways && i % 2 ? "" : d}</span>
        ))}
        {Array.from({ length: blank }, (_, i) => <span key={i} />)}
        {trend.map((t) => {
          const f = fillOf(t.occupancy);
          return (
            <span
              key={t.date}
              onPointerEnter={() => setAt(t)}
              onPointerDown={() => setAt(t)}
              className={cn("tabular grid place-items-center rounded-md text-xs", !sideways && "h-9", shown === t && "ring-2 ring-ink ring-offset-1")}
              style={{ background: f.color, color: f.ink }}
            >
              {!sideways && Number(t.date.slice(-2))}
            </span>
          );
        })}
      </div>
      <FillKey className="mt-auto pt-4" />
    </div>
  );
}

export function FillKey({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-1.5 text-xs text-mute", className)}>
      Empty
      {FILL.map((f, i) => (
        <i key={f.from} className="h-2.5 w-5 rounded-sm" style={{ background: f.color }} title={`${f.from}% to ${FILL[i + 1] ? FILL[i + 1].from - 1 : 100}%`} />
      ))}
      Full
    </div>
  );
}
