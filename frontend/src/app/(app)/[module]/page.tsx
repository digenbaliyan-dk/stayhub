"use client";

import { Construction } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";

import { Icon } from "@/components/icon";
import { PageTitle } from "@/components/shell";
import { Card } from "@/components/ui/card";
import { useAuth } from "@/lib/auth";

// What each screen will do, from the build plan. Shown until the screen is built.
const PLANNED: Record<string, string[]> = {
  "/approvals": ["Refunds, discounts, rate changes and govt allotments waiting for you", "Limits per role from the Approval limit master"],
  "/bookings": ["Booking register across your scope", "OTA, website, walk-in and govt bookings in one list", "Room availability calendar"],
  "/corporate": ["Govt requisitions and allotment letters", "Department and company accounts with credit limits"],
  "/front-desk": ["Arrivals, check-in with ID proof, room grid", "Folio, GST invoice and payments"],
  "/housekeeping": ["Room status board", "Cleaning tasks by type and attendant"],
  "/restaurant": ["Orders and room-service bills posted to the guest folio"],
  "/night-audit": ["Day close, cash count and business date roll-over"],
  "/rates": ["Rate card by property, room category, guest category and season", "Meal plans and OTA markups"],
  "/channels": ["OTA connections, room and rate mapping, sync status"],
  "/guests": ["Guest profiles, stay history, block list"],
  "/feedback": ["WhatsApp survey after checkout, review scores by property"],
  "/reports": ["MIS: occupancy, revenue, ADR, RevPAR by property and cluster", "Excel downloads"],
  "/accounts": ["GST reports, Tally export, state accounts system export", "Bank reconciliation"],
  "/super-admin": ["Organisation profile, integrations, payment gateways (central or per guest house)", "Activity log"],
};

export default function ModulePage() {
  const { module } = useParams<{ module: string }>();
  const { me } = useAuth();
  const route = `/${module}`;
  const item = me?.menu.find((m) => m.route === route);

  if (!item)
    return (
      <Card className="p-10 text-center">
        <p className="font-semibold text-ink">This screen is not available for your role.</p>
        <Link href="/dashboard" className="mt-3 inline-block text-sm font-semibold text-acc">Back to dashboard</Link>
      </Card>
    );

  return (
    <div>
      <PageTitle title={item.name} subtitle={item.access === "VIEW" ? "You have view-only access here." : "You have full access here."} />
      <Card className="p-8">
        <div className="flex items-start gap-5">
          <span className="grid h-14 w-14 shrink-0 place-items-center rounded-2xl bg-acc-soft text-acc">
            <Icon name={item.icon} className="h-7 w-7" />
          </span>
          <div>
            <p className="flex items-center gap-2 font-semibold text-ink">
              <Construction className="h-4 w-4 text-warn" /> Coming in the next build phase
            </p>
            <p className="mt-1 text-sm text-mute">The menu, permission and data scope for this screen are already in place. Planned:</p>
            <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-ink">
              {(PLANNED[route] ?? ["Screen to be designed"]).map((t) => <li key={t}>{t}</li>)}
            </ul>
          </div>
        </div>
      </Card>
    </div>
  );
}
