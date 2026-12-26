import Link from "next/link";

import { Card, CardHeader } from "@/components/ui/card";
import { plural, type Arrival } from "@/lib/dashboard";

const SHOWN = 6;

/** Today's guests by name, those still to come first. */
export function Arriving({ guests }: { guests: Arrival[] }) {
  return (
    <Card className="flex h-full flex-col">
      <CardHeader title="Arriving today" />
      {guests.length ? (
        <ul className="mt-3 flex-1 divide-y divide-line px-5">
          {guests.slice(0, SHOWN).map((g) => (
            <li key={g.id}>
              <Link href={`/bookings/${g.id}`} className="group flex items-center justify-between gap-4 py-3">
                <span className="min-w-0">
                  <b className="block truncate text-[15px] font-semibold text-ink group-hover:text-acc">
                    {g.guest}{g.vip && <span className="ml-2 text-xs font-semibold text-amber-700">VIP</span>}
                  </b>
                  <span className="text-[13px] text-mute">
                    {g.city && `From ${g.city}, `}{plural(g.people, "guest")}, {plural(g.nights, "night")}
                  </span>
                </span>
                <span className={g.arrived ? "shrink-0 text-[13px] text-mute" : "shrink-0 text-[13px] font-semibold text-ink"}>
                  {g.arrived ? "Checked in" : "Expected"}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-5 py-8 text-sm text-mute">Nobody is due today.</p>
      )}
      {guests.length > SHOWN && (
        <Link href="/bookings" className="border-t border-line px-5 py-3 text-sm font-semibold text-acc">{plural(guests.length - SHOWN, "more guest", "more guests")}</Link>
      )}
    </Card>
  );
}
