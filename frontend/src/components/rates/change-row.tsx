"use client";

import { BadgeCheck, Ban } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorNote } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { fmtDateTime } from "@/lib/bookings";
import { pushToSites, type RateChange, type Say } from "@/lib/rates";
import { send } from "@/lib/useApi";

const TONE = { PENDING: "amber", ACTIVE: "green", REJECTED: "red", STOPPED: "neutral", WITHDRAWN: "neutral" } as const;

/** One rate change, with Approve / Reject or Stop when this user may do that. */
export function ChangeRow({ c, say, onDone }: { c: RateChange; say?: Say; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function act(path: string, body: unknown, done: string) {
    setBusy(true);
    const err = await send(`/api/rates/changes/${c.id}/${path}/`, "POST", body);
    if (!err) await pushToSites();
    setBusy(false);
    setError(err);
    if (!err) { say?.(done); onDone(); }
  }

  return (
    <div className="py-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0">
          <p className="font-semibold text-ink">{c.text}{c.applies_to === "govt" && " (govt rates)"}</p>
          <p className="text-mute">{c.unit_name} · {c.head_office ? "head office change" : "on top of the head office price"} · {c.created_by_name || "–"}, {fmtDateTime(c.created_at)}</p>
          {c.reason && <p className="text-mute">Reason: {c.reason}</p>}
          {c.decided_by_name && <p className="text-mute">Decided by {c.decided_by_name}{c.note && ` (${c.note})`}</p>}
        </div>
        <div className="flex items-center gap-2">
          <Badge tone={c.status === "ACTIVE" && c.over ? "neutral" : TONE[c.status]}>{c.status === "ACTIVE" && c.over ? "Over" : c.status_name}</Badge>
          {c.can_stop && (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => act("stop", {}, c.status === "PENDING" ? "Request withdrawn." : "Change stopped. New bookings get the earlier price.")}>
              {c.status === "PENDING" ? "Withdraw" : "Stop"}
            </Button>
          )}
        </div>
      </div>
      {c.can_decide && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <Input className="h-9 max-w-xs flex-1" placeholder="Note (needed to reject)" value={note} onChange={(e) => setNote(e.target.value)} />
          <Button size="sm" disabled={busy} onClick={() => act("decide", { decision: "approve", note }, "Approved. The new price is live.")}><BadgeCheck className="h-4 w-4" /> Approve</Button>
          <Button size="sm" variant="outline" disabled={busy || !note} onClick={() => act("decide", { decision: "reject", note }, "Rejected.")}><Ban className="h-4 w-4" /> Reject</Button>
        </div>
      )}
      {c.status === "PENDING" && !c.can_decide && <p className="mt-1 text-xs text-amber-700">Waiting for approval: above the {Number(c.limit_percent)}% limit.</p>}
      {error && <div className="mt-2"><ErrorNote error={error} /></div>}
    </div>
  );
}
