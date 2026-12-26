"use client";

import { useState } from "react";

import { type Cell, type TableData, isNumber, show } from "@/lib/reports";
import { cn } from "@/lib/utils";

/** Any report table. `sortable` lets a click on a heading sort the rows shown. */
export function DataTable({ t, sortable }: { t: TableData; sortable?: boolean }) {
  const [by, setBy] = useState<{ col: number; down: boolean } | null>(null);
  const rows = by ? [...t.rows].sort((a, b) => compare(a[by.col], b[by.col], isNumber(t.columns[by.col].kind)) * (by.down ? -1 : 1)) : t.rows;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
            {t.columns.map((c, i) => (
              <th key={c.name} aria-sort={by?.col === i ? (by.down ? "descending" : "ascending") : undefined}
                className={cn("px-3 py-2.5 font-semibold first:pl-5 last:pr-5", isNumber(c.kind) && "text-right")}>
                {sortable ? (
                  <button className={cn("uppercase tracking-wide hover:text-ink", isNumber(c.kind) ? "text-right" : "text-left")}
                    onClick={() => setBy({ col: i, down: by?.col === i ? !by.down : isNumber(c.kind) })}>
                    {c.name}{by?.col === i && (by.down ? " ↓" : " ↑")}
                  </button>
                ) : c.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, n) => (
            <tr key={n} className="border-b border-line last:border-0">
              {r.map((v, i) => (
                <td key={i} className={cn("px-3 py-2 first:pl-5 last:pr-5", isNumber(t.columns[i].kind) ? "tabular whitespace-nowrap text-right" : t.columns[i].kind === "date" && "whitespace-nowrap")}>
                  {show(v, t.columns[i].kind)}
                </td>
              ))}
            </tr>
          ))}
          {!rows.length && <tr><td colSpan={t.columns.length} className="px-5 py-8 text-center text-mute">Nothing in this period.</td></tr>}
        </tbody>
        {t.totals && (
          <tfoot>
            <tr className="border-t border-line bg-bg/60 font-semibold text-ink">
              {t.totals.map((v, i) => (
                <td key={i} className={cn("px-3 py-2.5 first:pl-5 last:pr-5", isNumber(t.columns[i].kind) && "tabular whitespace-nowrap text-right")}>{show(v, t.columns[i].kind)}</td>
              ))}
            </tr>
          </tfoot>
        )}
      </table>
    </div>
  );
}

function compare(a: Cell, b: Cell, number: boolean): number {
  return number ? Number(a ?? 0) - Number(b ?? 0) : String(a ?? "").localeCompare(String(b ?? ""));
}
