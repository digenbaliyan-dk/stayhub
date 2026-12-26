"use client";

import type { EChartsOption } from "echarts";
import dynamic from "next/dynamic";

// ECharts touches `window`, so it is loaded in the browser only.
const ReactECharts = dynamic(() => import("echarts-for-react"), {
  ssr: false,
  loading: () => <div className="h-full w-full animate-pulse rounded-xl bg-bg" />,
});

type Props = { option: EChartsOption; height?: number; label?: string; onClick?: (p: { data?: unknown }) => void };

export function EChart({ option, height = 280, label, onClick }: Props) {
  // A canvas cannot inherit the page font, so pass its name on.
  const fontFamily = typeof document === "undefined" ? undefined : getComputedStyle(document.body).fontFamily;
  return (
    <div style={{ height }} role={label ? "img" : undefined} aria-label={label}>
      <ReactECharts
        option={{ ...option, textStyle: { fontFamily } }}
        style={{ height: "100%", width: "100%" }}
        onEvents={onClick ? { click: onClick } : undefined}
        notMerge
        lazyUpdate
      />
    </div>
  );
}
