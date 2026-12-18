"use client";

import { ExternalLink, ShieldCheck } from "lucide-react";

import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { API_URL, type Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/useApi";

type U = { id: number; username: string; first_name: string; last_name: string; role_name: string; org_unit_name: string; govt_rate_eligible: boolean; approval_rights: number[]; is_active: boolean; last_login: string | null };

export default function UsersPage() {
  const { me } = useAuth();
  const { data, error } = useApi<Page<U>>(me?.is_super_admin ? "/api/users/" : null);

  return (
    <div>
      <PageTitle title="Users & rights" subtitle="Only the Super admin creates users and decides govt-rate eligibility and approval rights.">
        {me?.is_super_admin && (
          <a href={`${API_URL}/admin/users/user/add/`} target="_blank" className="inline-flex h-10 items-center gap-2 rounded-xl bg-acc px-4 text-sm font-semibold text-white hover:bg-acc/90">
            Add user <ExternalLink className="h-4 w-4" />
          </a>
        )}
      </PageTitle>
      {!me?.is_super_admin ? (
        <Card className="p-8 text-center">
          <ShieldCheck className="mx-auto h-10 w-10 text-line" />
          <p className="mt-3 font-semibold text-ink">Users are managed by the Super admin</p>
          <p className="mt-1 text-sm text-mute">Ask the Super admin to add a user or change someone&apos;s rights.</p>
        </Card>
      ) : (
        <Card className="overflow-hidden">
          {error && <p className="p-5 text-sm text-bad">{error}</p>}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                  <th className="px-5 py-3 font-semibold">Name</th>
                  <th className="px-5 py-3 font-semibold">Role</th>
                  <th className="px-5 py-3 font-semibold">Works in</th>
                  <th className="px-5 py-3 font-semibold">Govt rates</th>
                  <th className="px-5 py-3 font-semibold">Can approve</th>
                  <th className="px-5 py-3 font-semibold">Status</th>
                </tr>
              </thead>
              <tbody>
                {data?.results.map((u) => (
                  <tr key={u.id} className="border-b border-line last:border-0 hover:bg-bg/50">
                    <td className="px-5 py-3">
                      <b className="text-ink">{`${u.first_name} ${u.last_name}`.trim() || u.username}</b>
                      <span className="block text-xs text-mute">{u.username}</span>
                    </td>
                    <td className="px-5 py-3 text-ink">{u.role_name ?? "–"}</td>
                    <td className="px-5 py-3 text-mute">{u.org_unit_name ?? "–"}</td>
                    <td className="px-5 py-3">{u.govt_rate_eligible ? <Badge tone="green">Eligible</Badge> : <span className="text-mute">–</span>}</td>
                    <td className="px-5 py-3 text-mute">{u.approval_rights.length ? `${u.approval_rights.length} request types` : "–"}</td>
                    <td className="px-5 py-3">{u.is_active ? <Badge tone="blue">Active</Badge> : <Badge>Inactive</Badge>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
