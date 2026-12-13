/**
 * Chart colours and shared styling.
 * SERIES is a colour-blind-checked categorical order: use slots in order, never cycle.
 * One measure per chart (no dual axes); text uses the ink colours, never the series colour.
 */
export const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
export const SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"];
export const INK = "#142033";
export const MUTE = "#5d6b80";
export const GRID = "#eef1f6";

export const axisBase = {
  axisLine: { show: false },
  axisTick: { show: false },
  axisLabel: { color: MUTE, fontSize: 11, fontFamily: "inherit" },
  splitLine: { lineStyle: { color: GRID } },
};

export const tooltipBase = {
  backgroundColor: "#ffffff",
  borderColor: "#e3e8f0",
  borderWidth: 1,
  padding: [8, 12],
  textStyle: { color: INK, fontSize: 12, fontFamily: "inherit" },
  extraCssText: "border-radius:10px;box-shadow:0 8px 24px -8px rgba(16,24,40,.18);",
};
