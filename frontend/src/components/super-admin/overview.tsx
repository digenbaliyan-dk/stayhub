"use client";

import { ArrowRight, CheckCircle2 } from "lucide-react";
import Link from "next/link";

import { LogLines } from "@/components/super-admin/activity";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import type { Overview } from "@/lib/super-admin";
import { useApi } from "@/lib/useApi";

const WHERE: Record<string, string> = { users: "Users", clusters: "Clusters", houses: "Guest houses", billing: "Tax & bills", settings: "Settings" };

export function SuperOverview({ go }: { go: (tab: string) => void }) {
  const { data: d, error } = useApi<Overview>("/api/super-admin/overview/");
  if (!d) return <p className={error ? "text-sm text-bad" : "text-sm text-mute"}>{error ?? "Loading…"}</p>;
  const now = d.todo.filter((t) => !t.live);
  const live = d.todo.filter((t) => t.live);
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Tile name="Active users" value={d.users} more={`${d.signed_in_today} signed in today`} />
        <Tile name="Roles" value={d.roles.length} more={`${d.roles.filter((r) => r.users).length} in use`} />
        <Tile name="Clusters" value={d.clusters} />
        <Tile name="Guest houses" value={d.houses} more={`${d.houses_open} open for booking`} />
      </div>
      <div className="grid items-start gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader title="To set up" />
          <CardBody className="pt-3">
            {!d.todo.length && <p className="flex items-center gap-2 text-sm text-ok"><CheckCircle2 className="h-4 w-4" /> Nothing is missing.</p>}
            <Todo rows={now} go={go} />
            {live.length > 0 && <p className={now.length ? "mb-1 mt-5 text-[13px] font-semibold text-ink" : "mb-1 text-[13px] font-semibold text-ink"}>Before real use on a server</p>}
            <Todo rows={live} go={go} />
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Users by role" action={<Link href="/users" className="text-sm font-semibold text-acc">All users</Link>} />
          <CardBody className="pt-3">
            <ul className="divide-y divide-line text-sm">
              {d.roles.map((r) => (
                <li key={r.name} className="flex items-center gap-3 py-2">
                  <Badge>L{r.level}</Badge><span className="text-ink">{r.name}</span>
                  <span className={r.users ? "tabular ml-auto font-semibold text-ink" : "tabular ml-auto text-mute"}>{r.users}</span>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      </div>
      <Card>
        <CardHeader title="Latest activity" action={<button onClick={() => go("activity")} className="text-sm font-semibold text-acc">Whole log</button>} />
        <CardBody className="px-0 pb-1 pt-3"><LogLines rows={d.activity} /></CardBody>
      </Card>
    </div>
  );
}

function Tile({ name, value, more }: { name: string; value: number; more?: string }) {
  return (
    <Card className="p-5">
      <p className="text-[13px] text-mute">{name}</p>
      <p className="tabular mt-1 text-2xl font-bold text-ink">{value}</p>
      {more && <p className="mt-0.5 text-xs text-mute">{more}</p>}
    </Card>
  );
}

function Todo({ rows, go }: { rows: Overview["todo"]; go: (tab: string) => void }) {
  return (
    <ul className="divide-y divide-line text-sm">
      {rows.map((t) => (
        <li key={t.text} className="flex items-start justify-between gap-4 py-2.5">
          <span className="text-ink">{t.text}</span>
          {t.go === "users" ? <Link href="/users" className={LINK}>Users <ArrowRight className="h-3.5 w-3.5" /></Link>
            : t.go && <button className={LINK} onClick={() => go(t.go)}>{WHERE[t.go]} <ArrowRight className="h-3.5 w-3.5" /></button>}
        </li>
      ))}
    </ul>
  );
}
const LINK = "inline-flex shrink-0 items-center gap-1 font-semibold text-acc";
