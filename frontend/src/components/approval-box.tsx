"use client";

import { BadgeCheck, Ban } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ErrorNote } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { type Approval, fmtDateTime } from "@/lib/bookings";

/** One approval request with Approve / Reject buttons when the user may decide it. */
export function ApprovalBox({ a, onDone }: { a: Approval; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function decide(decision: "approve" | "reject") {
    setBusy(true);
    try {
      await api(`/api/approvals/${a.id}/decide/`, { method: "POST", body: JSON.stringify({ decision, note }) });
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
    setBusy(false);
  }
  return (
    <div className="rounded-xl border border-amber-200 bg-card p-3 text-sm">
      <p className="font-semibold text-ink">{a.type_name}</p>
      <p className="text-mute">{a.reason}</p>
      <p className="text-xs text-mute">Asked by {a.requested_by_name || "–"} on {fmtDateTime(a.requested_at)}</p>
      {a.can_decide ? (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <Input className="h-9 max-w-xs flex-1" placeholder="Note (needed to reject)" value={note} onChange={(e) => setNote(e.target.value)} />
          <Button size="sm" disabled={busy} onClick={() => decide("approve")}><BadgeCheck className="h-4 w-4" /> Approve</Button>
          <Button size="sm" variant="outline" disabled={busy || !note} onClick={() => decide("reject")}><Ban className="h-4 w-4" /> Reject</Button>
        </div>
      ) : (
        <p className="mt-1 text-xs text-amber-700">{a.why_not}</p>
      )}
      <div className="mt-2"><ErrorNote error={error} /></div>
    </div>
  );
}

