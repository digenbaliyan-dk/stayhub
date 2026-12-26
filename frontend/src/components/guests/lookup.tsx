"use client";

import { AlertTriangle, UserCheck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { Lookup } from "@/lib/guests";
import { useApi } from "@/lib/useApi";

/** Who a mobile number belongs to, once the whole number is typed. */
export function useGuestLookup(mobile: string): Lookup | null {
  const ready = mobile.replace(/\D/g, "").length >= 10;
  const found = useApi<Lookup>(ready ? `/api/bookings/guest_lookup/?mobile=${encodeURIComponent(mobile)}` : null);
  return ready && !found.loading && !found.error ? found.data : null;
}

/** Under the mobile number of a new booking: earlier stays, notes for staff, and the block list. */
export function GuestHint({ found, name, onUse }: { found: Lookup | null; name: string; onUse: (g: Lookup["guests"][number]) => void }) {
  if (!found) return null;
  const { guests, blocked, may_allow } = found;
  if (!guests.length) return <p className="text-sm text-mute sm:col-span-2">New guest: this number has not booked before.</p>;
  return (
    <div className="space-y-2 sm:col-span-2">
      {blocked && (
        <p className="flex gap-2 rounded-xl bg-red-50 px-3 py-2 text-sm text-red-700">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span><b>On the block list.</b> {blocked}. {may_allow ? "You may still book; it is kept on record." : "The booking will wait for head office. The rooms are held meanwhile."}</span>
        </p>
      )}
      {guests.map((g) => (
        <div key={g.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border border-line px-3 py-2 text-sm">
          <UserCheck className="h-4 w-4 shrink-0 text-ok" />
          <span className="font-semibold text-ink">{g.full_name}</span>
          {g.is_vip && <Badge tone="amber">VIP</Badge>}
          <span className="text-mute">{[g.stays ? `${g.stays} earlier stay${g.stays > 1 ? "s" : ""}` : "booked before, no stay yet", g.city].filter(Boolean).join(" · ")}</span>
          {g.full_name.toLowerCase() !== name.trim().toLowerCase() && <Button size="sm" variant="outline" className="ml-auto" onClick={() => onUse(g)}>Use this guest</Button>}
          {g.staff_note && <p className="w-full whitespace-pre-line text-ink"><span className="text-mute">Note:</span> {g.staff_note}</p>}
        </div>
      ))}
    </div>
  );
}
