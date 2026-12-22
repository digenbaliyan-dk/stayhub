"use client";

import { X } from "lucide-react";

import { cn } from "@/lib/utils";

/** The row of round buttons under a page title. */
export function Tabs({ tabs, value, onChange }: { tabs: { key: string; label: string; count?: number }[]; value: string; onChange: (key: string) => void }) {
  return (
    <div className="-mx-4 mb-4 overflow-x-auto px-4 md:mx-0 md:px-0">
      <div className="flex w-max gap-1.5">
        {tabs.map((t) => (
          <button key={t.key} onClick={() => onChange(t.key)}
            className={cn("whitespace-nowrap rounded-full border px-3.5 py-1.5 text-sm font-medium transition",
              value === t.key ? "border-acc bg-acc text-white" : "border-line bg-card text-mute hover:text-ink")}>
            {t.label}
            {!!t.count && <span className={cn("tabular ml-1.5 rounded-full px-1.5 text-xs", value === t.key ? "bg-white/25" : "bg-red-50 text-red-700")}>{t.count}</span>}
          </button>
        ))}
      </div>
    </div>
  );
}

export type Note = { text: string; bad: boolean } | null;

/** A message above the page content: green when it worked, red when it did not. */
export function Notice({ note, onClose }: { note: Note; onClose: () => void }) {
  if (!note) return null;
  return (
    <div role="status" className={cn("mb-4 flex items-start justify-between gap-3 rounded-xl px-4 py-2.5 text-sm", note.bad ? "bg-red-50 text-red-700" : "bg-ok-soft text-ok")}>
      <span>{note.text}</span>
      <button onClick={onClose} aria-label="Close message"><X className="h-4 w-4" /></button>
    </div>
  );
}
