"use client";

import { ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useCallback, useState } from "react";

import { PageTitle } from "@/components/shell";
import { ActivityLog } from "@/components/super-admin/activity";
import { BillingSettings } from "@/components/super-admin/billing";
import { ClusterCards } from "@/components/super-admin/clusters";
import { ConnectionCards } from "@/components/super-admin/connections";
import { Houses } from "@/components/super-admin/houses";
import { SuperOverview } from "@/components/super-admin/overview";
import { Roles } from "@/components/super-admin/roles";
import { RuleSettings } from "@/components/super-admin/rules";
import { Notice, Tabs, type Note } from "@/components/tabs";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useAuth } from "@/lib/auth";

const TABS = [
  { key: "overview", label: "Overview" }, { key: "clusters", label: "Clusters" }, { key: "houses", label: "Guest houses" },
  { key: "roles", label: "Roles & limits" }, { key: "billing", label: "Tax & bills" }, { key: "settings", label: "Settings" },
  { key: "connections", label: "Connections" }, { key: "activity", label: "Activity log" },
];

/** Everything that shapes StayHub itself. Only the Super admin sees it. */
export default function SuperAdminPage() {
  const { me } = useAuth();
  const [tab, setTab] = useState(() => {
    const t = new URLSearchParams(window.location.search).get("tab");
    return TABS.some((x) => x.key === t) ? t! : "overview";
  });
  const [note, setNote] = useState<Note>(null);
  const say = useCallback((text: string, bad = false) => setNote({ text, bad }), []);
  const go = (key: string) => {
    setNote(null);
    setTab(key);
    window.history.replaceState(null, "", key === "overview" ? "/super-admin" : `/super-admin?tab=${key}`);
  };

  if (!me?.is_super_admin)
    return (
      <Card className="p-8 text-center">
        <ShieldCheck className="mx-auto h-10 w-10 text-line" />
        <p className="mt-3 font-semibold text-ink">Only the Super admin can open this page</p>
      </Card>
    );
  return (
    <div>
      <PageTitle title="Super admin" subtitle="Clusters, what each role may do, tax, settings, and who changed what.">
        <Link href="/users"><Button variant="outline">Users & rights</Button></Link>
      </PageTitle>
      <Tabs tabs={TABS} value={tab} onChange={go} />
      <Notice note={note} onClose={() => setNote(null)} />
      {tab === "overview" && <SuperOverview go={go} />}
      {tab === "clusters" && <ClusterCards say={say} />}
      {tab === "houses" && <Houses say={say} />}
      {tab === "roles" && <Roles say={say} />}
      {tab === "billing" && <BillingSettings say={say} />}
      {tab === "settings" && <RuleSettings say={say} />}
      {tab === "connections" && <ConnectionCards say={say} />}
      {tab === "activity" && <ActivityLog />}
    </div>
  );
}
