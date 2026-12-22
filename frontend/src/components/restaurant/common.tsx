"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { call } from "@/lib/restaurant";
import { cn } from "@/lib/utils";

export type Say = (msg: string | null, bad?: boolean) => void;

/** The green or brown-red square that marks vegetarian and non-vegetarian food on Indian menus. */
export function VegMark({ veg }: { veg: boolean }) {
  return (
    <span role="img" aria-label={veg ? "Vegetarian" : "Non-vegetarian"} title={veg ? "Vegetarian" : "Non-vegetarian"}
      className={cn("inline-grid h-3.5 w-3.5 shrink-0 place-items-center rounded-[3px] border-[1.5px]", veg ? "border-green-700" : "border-red-800")}>
      <span className={cn("h-1.5 w-1.5 rounded-full", veg ? "bg-green-700" : "bg-red-800")} />
    </span>
  );
}

/** Ask why, then post it (cancel an item, an order or a bill). */
export function ReasonDialog<T>({ title, subtitle, button, path, extra, onClose, onDone }: {
  title: string; subtitle?: string; button: string; path: string; extra?: Record<string, unknown>;
  onClose: () => void; onDone: (data: T) => void;
}) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function save() {
    setBusy(true);
    const [data, err] = await call<T>(path, "POST", { ...extra, reason });
    setBusy(false);
    if (err) setError(err);
    else onDone(data as T);
  }
  return (
    <Modal title={title} subtitle={subtitle} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!reason.trim() || busy} onClick={save}>{button}</Button></>}>
      <div className="space-y-3">
        <Field label="Reason"><Input autoFocus value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        <ErrorNote error={error} />
      </div>
    </Modal>
  );
}
