"use client";

import { X } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useState } from "react";

import { RoomBoard } from "@/components/housekeeping/board";
import { Linen, LostFound, Tickets } from "@/components/housekeeping/registers";
import { MyRooms, TaskList } from "@/components/housekeeping/tasks";
import { PageTitle } from "@/components/shell";
import { Select } from "@/components/ui/input";
import type { HKOptions } from "@/lib/housekeeping";
import { useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

const TABS = [
  { key: "my", label: "My rooms", show: (o: HKOptions) => o.rights.work },
  { key: "board", label: "Room board", show: () => true },
  { key: "tasks", label: "Cleaning tasks", show: () => true },
  { key: "tickets", label: "Maintenance", show: () => true },
  { key: "linen", label: "Linen & amenities", show: () => true },
  { key: "lost", label: "Lost & found", show: () => true },
];

export default function HousekeepingPage() {
  return (
    <Suspense fallback={<p className="text-sm text-mute">Loading…</p>}>
      <Housekeeping />
    </Suspense>
  );
}

/**
 * Housekeeping: room status board, cleaning tasks and inspection, maintenance tickets,
 * linen and lost & found. Attendants start on "My rooms", made for a phone.
 */
function Housekeeping() {
  const router = useRouter();
  const params = useSearchParams();
  const [prop, setProp] = useState(params.get("property") ?? "");
  const opts = useApi<HKOptions>(`/api/housekeeping/rooms/options/${prop ? `?property=${prop}` : ""}`);
  const [msg, setMsg] = useState<{ text: string; bad: boolean } | null>(null);
  const say = useCallback((text: string | null, bad = false) => setMsg(text ? { text, bad } : null), []);
  const o = opts.data;
  const property = prop ? Number(prop) : o?.property ?? o?.properties[0]?.id ?? null;
  const tabs = o ? TABS.filter((t) => t.show(o)) : [];
  const fallback = o && o.rights.work && !o.rights.supervise ? "my" : "board";
  const wanted = params.get("tab");
  const tab = tabs.some((t) => t.key === wanted) ? wanted! : fallback;
  const go = (key: string) => {
    const q = new URLSearchParams(params.toString());
    q.set("tab", key);
    setMsg(null);
    router.replace(`/housekeeping?${q}`);
  };

  return (
    <div>
      <PageTitle title="Housekeeping" subtitle={tab === "my" ? "Your rooms for today. Tap Start, then Done when the room is ready." : "Room status, cleaning, inspection, repairs, linen and lost property."}>
        {(o?.properties.length ?? 0) > 1 && (
          <Select value={property ?? ""} onChange={(e) => setProp(e.target.value)} aria-label="Guest house">
            {o?.properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        )}
      </PageTitle>

      <div className="-mx-4 mb-4 overflow-x-auto px-4 md:mx-0 md:px-0">
        <div className="flex w-max gap-1.5">
          {tabs.map((t) => (
            <button key={t.key} onClick={() => go(t.key)}
              className={cn("whitespace-nowrap rounded-full border px-3.5 py-1.5 text-sm font-medium transition",
                tab === t.key ? "border-acc bg-acc text-white" : "border-line bg-card text-mute hover:text-ink")}>
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {msg && (
        <div className={cn("mb-4 flex items-start justify-between gap-3 rounded-xl px-4 py-2.5 text-sm", msg.bad ? "bg-red-50 text-red-700" : "bg-ok-soft text-ok")}>
          <span>{msg.text}</span>
          <button onClick={() => setMsg(null)} aria-label="Close message"><X className="h-4 w-4" /></button>
        </div>
      )}
      {opts.error && <p className="text-sm text-bad">{opts.error}</p>}
      {o && !property && <p className="text-sm text-mute">No guest house in your part of the organisation.</p>}
      {o && property && (
        <div key={property}>
          {tab === "my" && <MyRooms o={o} property={property} say={say} />}
          {tab === "board" && <RoomBoard o={o} property={property} say={say} />}
          {tab === "tasks" && <TaskList o={o} property={property} say={say} />}
          {tab === "tickets" && <Tickets o={o} property={property} say={say} />}
          {tab === "linen" && <Linen o={o} property={property} say={say} />}
          {tab === "lost" && <LostFound o={o} property={property} say={say} />}
        </div>
      )}
    </div>
  );
}
