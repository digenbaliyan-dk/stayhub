"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Arriving } from "@/components/dashboard/arriving";
import { Earnings, HouseMap, MoneyFlow, WeekAhead } from "@/components/dashboard/charts";
import { FillKey, Nights } from "@/components/dashboard/nights";
import { Tonight } from "@/components/dashboard/tonight";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { useAuth } from "@/lib/auth";
import { plural, type Summary } from "@/lib/dashboard";
import { useApi } from "@/lib/useApi";
import { cn, inrShort } from "@/lib/utils";

const PERIODS = [7, 30, 90];

const greeting = () => {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
};

/** What needs this user today, as a sentence. Only things their role can act on. */
function Waiting({ k, menu, many }: { k: Record<string, number>; menu: string[]; many: boolean }) {
  const items = [
    { n: k.pending_approvals, text: plural(k.pending_approvals, "approval"), href: "/approvals", code: "APPROVALS" },
    { n: k.low_reviews_waiting, text: plural(k.low_reviews_waiting, "unhappy review"), href: "/feedback?show=need", code: "FEEDBACK" },
    { n: many ? 0 : k.rooms_dirty, text: `${plural(k.rooms_dirty, "room")} to clean`, href: "/housekeeping", code: "HOUSEKEEPING" },
  ].filter((i) => i.n > 0 && menu.includes(i.code));
  return (
    <p className="mt-2 max-w-3xl text-base leading-7 text-mute">
      {k.arrivals_today || k.departures_today
        ? `${plural(k.arrivals_today, "check-in")} and ${plural(k.departures_today, "check-out")} today.`
        : "No check-ins or check-outs today."}
      {items.length > 0 && " Waiting for you: "}
      {items.map((i, at) => (
        <span key={i.code}>
          {at > 0 && (at === items.length - 1 ? " and " : ", ")}
          <Link href={i.href} className="font-semibold text-ink underline decoration-[#e08a1e] decoration-2 underline-offset-4 hover:text-acc">{i.text}</Link>
        </span>
      ))}
      {items.length > 0 && "."}
    </p>
  );
}

export default function DashboardPage() {
  const { me } = useAuth();
  const router = useRouter();
  const [days, setDays] = useState(30);
  // Roles without the dashboard (e.g. housekeeping staff) go to their first screen instead.
  const noDashboard = !!me && !me.menu.some((m) => m.code === "DASHBOARD");
  const home = noDashboard ? me.menu[0]?.route ?? null : null;
  useEffect(() => {
    if (home) router.replace(home);
  }, [home, router]);
  const { data, error } = useApi<Summary>(noDashboard ? null : `/api/dashboard/summary/?days=${days}`);

  if (noDashboard) return <p className="text-sm text-mute">{home ? "Opening your screen…" : "Your role has no screens yet. Ask the Super admin."}</p>;
  if (error) return <p className="text-sm text-bad">{error}</p>;

  const k = data?.kpis;
  const menu = me?.menu.map((m) => m.code) ?? [];
  const many = (data?.houses.length ?? 0) > 1;

  return (
    <div className="mx-auto max-w-[1400px]">
      <header className="mb-7">
        <p className="text-sm text-mute">{new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })}</p>
        <h1 className="mt-1 text-[28px] font-bold leading-tight tracking-tight text-ink">{greeting()}, {me?.name}</h1>
        {k ? <Waiting k={k} menu={me?.menu.filter((m) => m.access !== "VIEW").map((m) => m.code) ?? []} many={many} /> : <div className="mt-3 h-6 w-80 max-w-full animate-pulse rounded bg-card" />}
      </header>

      {!data || !k ? (
        <div className="grid gap-6 xl:grid-cols-12">
          <div className="h-[500px] animate-pulse rounded-2xl bg-card xl:col-span-5" />
          <div className="h-[500px] animate-pulse rounded-2xl bg-card xl:col-span-7" />
        </div>
      ) : (
        <>
          <div className="grid gap-6 xl:grid-cols-12">
            <div className={many || data.arriving ? "xl:col-span-5" : "xl:col-span-12"}>
              <Tonight rooms={data.rooms_tonight} occupancy={k.occupancy_tonight} change={k.occupancy_change} free={k.rooms_free_tonight} outOfOrder={k.rooms_out_of_order} />
            </div>
            {many ? (
              <Card className="xl:col-span-7">
                <CardHeader title="Every guest house tonight" action={<FillKey />} />
                <CardBody><HouseMap houses={data.houses} clusters={data.occupancy_by_cluster} canOpen={menu.includes("PROPERTIES")} /></CardBody>
              </Card>
            ) : data.arriving && (
              <div className="xl:col-span-7"><Arriving guests={data.arriving} /></div>
            )}
          </div>

          <div className="mb-4 mt-10 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-xl font-bold tracking-tight text-ink">Money and guests</h2>
            <div className="flex rounded-xl border border-line bg-card p-1 text-sm">
              {PERIODS.map((d) => (
                <button
                  key={d}
                  onClick={() => setDays(d)}
                  aria-pressed={days === d}
                  className={cn("rounded-lg px-3 py-1.5 font-medium transition", days === d ? "bg-side text-white" : "text-mute hover:text-ink")}
                >
                  {d} days
                </button>
              ))}
            </div>
          </div>
          <div className="grid gap-6 xl:grid-cols-12">
            <Card className="xl:col-span-8">
              <CardHeader title="Room earnings" action={<p className="text-sm text-mute">Today <b className="ml-1 text-ink">{inrShort(k.revenue_today)}</b></p>} />
              <CardBody className="pt-1">
                <p className="mb-2 text-[32px] font-bold leading-tight tracking-tight text-ink">{inrShort(k.revenue_period)}</p>
                <Earnings trend={data.trend} />
              </CardBody>
            </Card>
            <Card className="flex flex-col xl:col-span-4">
              <CardHeader title="How full each night" />
              <CardBody className="flex-1 pt-2"><Nights trend={data.trend} /></CardBody>
            </Card>
            <Card className="xl:col-span-8">
              <CardHeader title="Where the money comes from" />
              <CardBody><MoneyFlow sources={data.channel_mix} /></CardBody>
            </Card>
            <Card className="xl:col-span-4">
              <CardHeader title="The week ahead" />
              <CardBody><WeekAhead week={data.week} /></CardBody>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
