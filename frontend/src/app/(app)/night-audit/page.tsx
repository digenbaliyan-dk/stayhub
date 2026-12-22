"use client";

import { X } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useState } from "react";

import { CloseDay } from "@/components/night-audit/close-day";
import { Overview } from "@/components/night-audit/overview";
import { History, Report } from "@/components/night-audit/report";
import { PageTitle } from "@/components/shell";
import { Select } from "@/components/ui/input";
import { fmtDate } from "@/lib/bookings";
import type { Overview as OverviewData } from "@/lib/night-audit";
import { useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

export default function NightAuditPage() {
  return (
    <Suspense fallback={<p className="text-sm text-mute">Loading…</p>}>
      <NightAudit />
    </Suspense>
  );
}

/** Night audit: close the business day of a guest house; head office sees who is late. */
function NightAudit() {
  const router = useRouter();
  const params = useSearchParams();
  const all = useApi<OverviewData>("/api/night-audit/overview/");
  const [msg, setMsg] = useState<{ text: string; bad: boolean } | null>(null);
  const say = useCallback((text: string | null, bad = false) => setMsg(text ? { text, bad } : null), []);

  const props = (all.data?.properties ?? []).map((p) => ({ id: p.property, name: p.property_name })).sort((a, b) => a.name.localeCompare(b.name));
  const many = props.length > 1;
  const tabs = [...(many ? [{ key: "all", label: "All guest houses" }] : []), { key: "close", label: "Close the day" }, { key: "days", label: "Closed days" }];
  const wanted = params.get("tab");
  const tab = tabs.some((t) => t.key === wanted) ? wanted! : tabs[0].key;
  const property = props.find((p) => String(p.id) === params.get("property"))?.id ?? (many ? null : (props[0]?.id ?? null));
  const report = Number(params.get("report")) || null;

  const go = (to: { tab: string; property?: number | null; report?: number }) => {
    const q = new URLSearchParams({ tab: to.tab });
    const p = to.property === undefined ? property : to.property;
    if (p) q.set("property", String(p));
    if (to.report) q.set("report", String(to.report));
    router.push(`/night-audit?${q}`);
  };

  return (
    <div>
      <PageTitle title="Night audit" subtitle="Close the day: sort out arrivals and departures, check the figures, count the cash.">
        {many && tab === "close" && (
          <Select aria-label="Guest house" value={property ?? ""} onChange={(e) => { setMsg(null); go({ tab, property: Number(e.target.value) || null }); }}>
            <option value="">Choose a guest house</option>
            {props.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        )}
      </PageTitle>

      <div className="-mx-4 mb-4 overflow-x-auto px-4 md:mx-0 md:px-0">
        <div className="flex w-max gap-1.5">
          {all.data && tabs.map((t) => (
            <button key={t.key} onClick={() => { setMsg(null); go({ tab: t.key }); }}
              className={cn("whitespace-nowrap rounded-full border px-3.5 py-1.5 text-sm font-medium transition",
                tab === t.key ? "border-acc bg-acc text-white" : "border-line bg-card text-mute hover:text-ink")}>
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {msg && (
        <div role="status" className={cn("mb-4 flex items-start justify-between gap-3 rounded-xl px-4 py-2.5 text-sm", msg.bad ? "bg-red-50 text-red-700" : "bg-ok-soft text-ok")}>
          <span>{msg.text}</span>
          <button onClick={() => setMsg(null)} aria-label="Close message"><X className="h-4 w-4" /></button>
        </div>
      )}
      {all.error && <p className="text-sm text-bad">{all.error}</p>}
      {!all.data && !all.error && <p className="text-sm text-mute">Loading…</p>}
      {all.data && !props.length && <p className="text-sm text-mute">No guest house in your part of the organisation.</p>}
      {all.data && props.length > 0 && (
        <>
          {tab === "all" && <Overview d={all.data} open={(p) => go({ tab: "close", property: p })} report={(id) => go({ tab: "days", report: id })} />}
          {tab === "close" && (property
            ? <CloseDay key={property} property={property} say={say} onClosed={(c) => { say(`${fmtDate(c.date)} is closed. Print the day-end report and sign it.`); all.reload(); go({ tab: "days", report: c.id }); }} />
            : <p className="text-sm text-mute">Choose a guest house to close its day.</p>)}
          {tab === "days" && (report
            ? <Report key={report} id={report} back={() => { setMsg(null); go({ tab: "days" }); }} say={(t, bad) => { say(t, bad); all.reload(); }} />
            : <History key={property ?? 0} property={property} properties={props} pick={(id) => go({ tab: "days", report: id })} />)}
        </>
      )}
    </div>
  );
}
