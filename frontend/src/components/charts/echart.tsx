"use client";

import type { EChartsOption } from "echarts";
import dynamic from "next/dynamic";

// ECharts touches `window`, so it is loaded in the browser only.
const ReactECharts = dynamic(() => import("echarts-for-react"), {
  ssr: false,
  loading: () => <div className="h-full w-full animate-pulse rounded-xl bg-bg" />,
});

export function EChart({ option, height = 280 }: { option: EChartsOption; height?: number }) {
  return (
    <div style={{ height }}>
      <ReactECharts option={option} style={{ height: "100%", width: "100%" }} notMerge lazyUpdate />
    </div>
  );
}
