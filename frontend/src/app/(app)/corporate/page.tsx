"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { Accounts } from "@/components/corporate/accounts";
import { OfficialBookings } from "@/components/corporate/official-bookings";
import { Requests } from "@/components/corporate/requests";
import { PageTitle } from "@/components/shell";
import { Tabs } from "@/components/tabs";
import { Card } from "@/components/ui/card";
import type { Summary } from "@/lib/corporate";
import { useApi } from "@/lib/useApi";
import { cn, inr } from "@/lib/utils";

export default function CorporatePage() {
  return (
    <Suspense fallback={<p className="text-sm text-mute">Loading…</p>}>
      <Corporate />
    </Suspense>
  );
}

/** Corporate & govt: letters asking for rooms, official bookings, and the accounts they are billed to. */
function Corporate() {
  const router = useRouter();
  const wanted = useSearchParams().get("tab");
  const sum = useApi<Summary>("/api/corporate/accounts/summary/");
  const s = sum.data;
  const tabs = [
    { key: "requests", label: "Room requests", count: s?.requests_waiting },
    ...(s?.can_see_bookings ? [{ key: "bookings", label: "Official bookings" }] : []),
    { key: "accounts", label: "Accounts" },
  ];
  const tab = tabs.some((t) => t.key === wanted) ? wanted! : "requests";
  return (
    <div>
      <PageTitle title="Corporate & govt" subtitle="Rooms asked for by departments and companies, their bookings, and what they owe." />
      {sum.error && <p className="mb-3 text-sm text-bad">{sum.error}</p>}
      {s && (
        <>
          <div className="mb-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Tile label="Requests waiting" value={String(s.requests_waiting)} sub="letters to answer" />
            <Tile label="Stays ahead" value={s.bookings_ahead.toLocaleString("en-IN")} sub={`${s.rooms_ahead.toLocaleString("en-IN")} rooms, now or later`} />
            <Tile label="Unpaid bills" value={inr(Number(s.due))} sub={`${s.accounts} accounts, ${s.govt_accounts} govt`} />
            <Tile label="Overdue" value={inr(Number(s.overdue))} sub="past the agreed days" bad={Number(s.overdue) > 0} />
          </div>
          <Tabs tabs={tabs} value={tab} onChange={(k) => router.push(`/corporate?tab=${k}`)} />
          {tab === "requests" && <Requests canEnter={s.can_enter_requests} onChange={sum.reload} />}
          {tab === "bookings" && <OfficialBookings canBook={s.can_book} />}
          {tab === "accounts" && <Accounts s={s} onChange={sum.reload} />}
        </>
      )}
    </div>
  );
}

function Tile({ label, value, sub, bad }: { label: string; value: string; sub: string; bad?: boolean }) {
  return (
    <Card className="p-4">
      <p className="text-xs font-semibold uppercase tracking-wide text-mute">{label}</p>
      <p className={cn("tabular mt-1 text-xl font-bold sm:text-2xl", bad ? "text-bad" : "text-ink")}>{value}</p>
      <p className="text-xs text-mute">{sub}</p>
    </Card>
  );
}
