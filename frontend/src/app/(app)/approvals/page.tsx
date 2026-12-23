"use client";

import Link from "next/link";
import { useState } from "react";

import { ApprovalBox } from "@/components/approval-box";
import { ChangeRow } from "@/components/rates/change-row";
import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import type { Page } from "@/lib/api";
import { type Approval, fmtDate, fmtDateTime } from "@/lib/bookings";
import type { RateChange } from "@/lib/rates";
import { useApi } from "@/lib/useApi";
import { cn, inr } from "@/lib/utils";

const TABS = [
  { key: "mine", label: "For me to decide", q: "status=PENDING&mine=1", rates: "status=PENDING&mine=1" },
  { key: "pending", label: "All waiting", q: "status=PENDING", rates: "status=PENDING" },
  { key: "done", label: "Decided", q: "status=APPROVED,REJECTED", rates: "status=ACTIVE,REJECTED,STOPPED" },
];

export default function ApprovalsPage() {
  const [tab, setTab] = useState("mine");
  const t = TABS.find((x) => x.key === tab)!;
  const list = useApi<Page<Approval>>(`/api/approvals/?${t.q}&page_size=100`);
  const rows = list.data?.results ?? [];
  const rates = useApi<{ results: RateChange[] }>(`/api/rates/changes/?${t.rates}`);
  // Changes within a manager's own limit never needed a decision.
  const changes = (rates.data?.results ?? []).filter((c) => c.status === "PENDING" || c.decided_at);

  return (
    <div>
      <PageTitle title="Approvals" subtitle="Govt rates for bookers who are not govt-rate eligible, discounts, refunds and rate changes above a role's limit, bookings above an account's credit limit, and bookings for a blocked guest. Limits are in the Approval limit master; rights are set by the Super admin." />
      <div className="mb-4 flex flex-wrap gap-1.5">
        {TABS.map((x) => (
          <button key={x.key} onClick={() => setTab(x.key)}
            className={cn("rounded-full border px-3.5 py-1.5 text-sm font-medium transition", tab === x.key ? "border-acc bg-acc text-white" : "border-line bg-card text-mute hover:text-ink")}>
            {x.label}
          </button>
        ))}
      </div>
      {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
      <div className="grid gap-4 lg:grid-cols-2">
        {rows.map((a) => (
          <Card key={a.id} className="p-4">
            <div className="mb-2 flex items-start justify-between gap-3">
              <div>
                <Link href={`/bookings/${a.booking}`} className="font-semibold text-ink hover:text-acc">{a.booking_no} · {a.guest_name}</Link>
                <p className="text-sm text-mute">{a.property_name} · {fmtDate(a.check_in)} to {fmtDate(a.check_out)} · {inr(Number(a.booking_total))}</p>
              </div>
              <Badge tone={a.status === "PENDING" ? "amber" : a.status === "APPROVED" ? "green" : "red"}>{a.status_name}</Badge>
            </div>
            {a.status === "PENDING" ? (
              <ApprovalBox a={a} onDone={list.reload} />
            ) : (
              <p className="text-sm text-mute">
                {a.type_name}: {a.reason} Decided by {a.decided_by_name || "–"} on {fmtDateTime(a.decided_at)}{a.note && ` (${a.note})`}.
              </p>
            )}
          </Card>
        ))}
        {changes.map((c) => <Card key={`rate-${c.id}`} className="px-4 py-1"><ChangeRow c={c} onDone={rates.reload} /></Card>)}
        {!rows.length && !changes.length && !list.loading && !rates.loading && <Card className="p-8 text-center text-mute lg:col-span-2">Nothing here.</Card>}
      </div>
    </div>
  );
}
