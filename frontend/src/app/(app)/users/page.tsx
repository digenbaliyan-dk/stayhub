"use client";

import { KeyRound, Plus, Search, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote, Field, Toggle } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import type { Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDateTime } from "@/lib/bookings";
import { ACCESS, type Access } from "@/lib/super-admin";
import { send, useApi } from "@/lib/useApi";
import { cn } from "@/lib/utils";

type U = {
  id: number; username: string; first_name: string; last_name: string; email: string; mobile: string; employee_id: string;
  role: number | null; role_name: string | null; org_unit: number | null; org_unit_name: string | null; department: number | null;
  govt_rate_eligible: boolean; approval_rights: number[]; is_staff: boolean; is_active: boolean; last_login: string | null;
  is_locked: boolean; must_change_password: boolean; own_rights: OwnRight[];
};
type OwnRight = { module: number; access: Access; valid_to: string | null; reason: string };
type Options = {
  roles: { id: number; code: string; name: string; level: number; description: string }[];
  org_units: { id: number; code: string; name: string; level: number; path: string }[];
  approval_types: { id: number; code: string; name: string }[];
  departments: { id: number; code: string; name: string }[];
  modules: { id: number; code: string; name: string }[];
  role_rights: { role: number; module: number; access: Access }[];
  min_length: number;
};

const LEVEL_NAME = ["", "State HQ", "Head office", "Cluster", "Guest house", "Desk staff"];

export default function UsersPage() {
  const { me } = useAuth();
  const [q, setQ] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const query = `/api/users/?page_size=200${q ? `&search=${encodeURIComponent(q)}` : ""}${roleFilter ? `&role=${roleFilter}` : ""}`;
  const users = useApi<Page<U>>(me?.is_super_admin ? query : null);
  const options = useApi<Options>(me?.is_super_admin ? "/api/users/options/" : null);
  const [editing, setEditing] = useState<U | "new" | null>(null);
  const rights = useMemo(() => Object.fromEntries((options.data?.approval_types ?? []).map((a) => [a.id, a.name])), [options.data]);

  if (!me?.is_super_admin)
    return (
      <div>
        <PageTitle title="Users & rights" subtitle="Only the Super admin creates users and decides govt-rate eligibility and approval rights." />
        <Card className="p-8 text-center">
          <ShieldCheck className="mx-auto h-10 w-10 text-line" />
          <p className="mt-3 font-semibold text-ink">Users are managed by the Super admin</p>
          <p className="mt-1 text-sm text-mute">Ask the Super admin to add a user or change someone&apos;s rights.</p>
        </Card>
      </div>
    );

  return (
    <div>
      <PageTitle title="Users & rights" subtitle="Only you, the Super admin, create logins and decide who gets govt rates and who may approve what.">
        <div className="flex flex-wrap gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
            <Input className="w-56 pl-9" placeholder="Search name, mobile…" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <Select value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)} aria-label="Role">
            <option value="">All roles</option>
            {options.data?.roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </Select>
          <Button onClick={() => setEditing("new")} disabled={!options.data}>
            <Plus className="h-4 w-4" /> Add user
          </Button>
        </div>
      </PageTitle>
      <Card className="overflow-hidden">
        {users.error && <p className="p-5 text-sm text-bad">{users.error}</p>}
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/60 text-left text-xs uppercase tracking-wide text-mute">
                <th className="px-5 py-3 font-semibold">Name</th>
                <th className="px-5 py-3 font-semibold">Role</th>
                <th className="px-5 py-3 font-semibold">Works in</th>
                <th className="px-5 py-3 font-semibold">Govt rates</th>
                <th className="px-5 py-3 font-semibold">Can approve</th>
                <th className="px-5 py-3 font-semibold">Last sign-in</th>
                <th className="px-5 py-3 font-semibold">Status</th>
              </tr>
            </thead>
            <tbody>
              {users.data?.results.map((u) => (
                <tr key={u.id} onClick={() => setEditing(u)} className={cn("cursor-pointer border-b border-line last:border-0 hover:bg-bg/50", !u.is_active && "opacity-60")}>
                  <td className="px-5 py-3">
                    <b className="text-ink">{`${u.first_name} ${u.last_name}`.trim() || u.username}</b>
                    <span className="block text-xs text-mute">{u.username}{u.mobile ? ` · ${u.mobile}` : ""}</span>
                  </td>
                  <td className="px-5 py-3 text-ink">{u.role_name ?? "–"}{u.own_rights.length > 0 && <span className="mt-1 block"><Badge tone="amber">Own rights</Badge></span>}</td>
                  <td className="px-5 py-3 text-mute">{u.org_unit_name ?? "–"}</td>
                  <td className="px-5 py-3">{u.govt_rate_eligible ? <Badge tone="green">Eligible</Badge> : <span className="text-mute">–</span>}</td>
                  <td className="max-w-64 px-5 py-3 text-mute">{u.approval_rights.length ? u.approval_rights.map((a) => rights[a]).filter(Boolean).join(", ") : "–"}</td>
                  <td className="whitespace-nowrap px-5 py-3 text-mute">{u.last_login ? fmtDateTime(u.last_login) : "Never"}</td>
                  <td className="px-5 py-3">{!u.is_active ? <Badge>Switched off</Badge> : u.is_locked ? <Badge tone="red">Locked</Badge> : <Badge tone="blue">Active</Badge>}</td>
                </tr>
              ))}
              {users.data && !users.data.results.length && (
                <tr><td colSpan={7} className="px-5 py-8 text-center text-mute">No users match.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
      {editing && options.data && (
        <UserModal
          user={editing === "new" ? null : editing}
          options={options.data}
          isSelf={editing !== "new" && editing.id === me.id}
          onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); users.reload(); }}
          onChanged={users.reload}
        />
      )}
    </div>
  );
}

function UserModal({ user, options, isSelf, onClose, onSaved, onChanged }: { user: U | null; options: Options; isSelf: boolean; onClose: () => void; onSaved: () => void; onChanged: () => void }) {
  const [f, setF] = useState({
    username: user?.username ?? "", password: "", first_name: user?.first_name ?? "", last_name: user?.last_name ?? "",
    email: user?.email ?? "", mobile: user?.mobile ?? "", employee_id: user?.employee_id ?? "",
    role: user?.role ? String(user.role) : "", org_unit: user?.org_unit ? String(user.org_unit) : "", department: user?.department ? String(user.department) : "",
    govt_rate_eligible: user?.govt_rate_eligible ?? false, approval_rights: user?.approval_rights ?? [],
    is_staff: user?.is_staff ?? false, is_active: user?.is_active ?? true,
  });
  const [newPw, setNewPw] = useState("");
  const [pwMsg, setPwMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [own, setOwn] = useState<OwnRight[]>(user?.own_rights ?? []);
  const [reason, setReason] = useState(user?.own_rights[0]?.reason ?? "");
  const [locked, setLocked] = useState(user?.is_locked ?? false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  const role = options.roles.find((r) => String(r.id) === f.role);
  const unitLevel = role ? Math.min(role.level, 4) : null;
  const units = options.org_units.filter((u) => unitLevel === null || u.level === unitLevel);
  const unitOk = !f.org_unit || units.some((u) => String(u.id) === f.org_unit);

  async function save() {
    setSaving(true);
    const body: Record<string, unknown> = {
      ...f, role: Number(f.role) || null, org_unit: Number(f.org_unit) || null, department: Number(f.department) || null,
    };
    if (user) {
      delete body.username;
      delete body.password;
    }
    let err = await send(user ? `/api/users/${user.id}/` : "/api/users/", user ? "PATCH" : "POST", body);
    if (!err && user && role?.code !== "SA" && (JSON.stringify(own) !== JSON.stringify(user.own_rights) || reason !== (user.own_rights[0]?.reason ?? "")))
      err = await send(`/api/users/${user.id}/own-rights/`, "PUT", { reason, rights: own });
    setSaving(false);
    if (err) setError(err);
    else onSaved();
  }

  async function setPassword() {
    if (!user) return;
    const err = await send(`/api/users/${user.id}/set_password/`, "POST", { password: newPw });
    setPwMsg(err ?? "ok");
    if (err) return;
    setNewPw("");
    setLocked(false);
    onChanged();
  }

  async function unlock() {
    if (!user) return;
    const err = await send(`/api/users/${user.id}/unlock/`, "POST");
    setError(err);
    if (err) return;
    setLocked(false);
    onChanged();
  }

  return (
    <Modal
      wide
      title={user ? `Edit ${`${user.first_name} ${user.last_name}`.trim() || user.username}` : "Add user"}
      subtitle={user ? `Login: ${user.username}` : "The role fixes what they can do; the unit fixes which guest houses they see."}
      onClose={onClose}
      footer={
        <>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={save} disabled={saving || !f.role || !f.org_unit || !unitOk || (!user && (!f.username || !f.password))}>
            {saving ? "Saving…" : user ? "Save changes" : "Create user"}
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        {!user && (
          <>
            <Field label="Login name" hint="e.g. pm.binsar. Cannot change later."><Input value={f.username} onChange={set("username")} autoFocus autoComplete="off" /></Field>
            <Field label="First password" hint={`At least ${options.min_length} characters. They choose their own at the first sign-in.`}><Input type="password" value={f.password} onChange={set("password")} autoComplete="new-password" /></Field>
          </>
        )}
        <Field label="First name"><Input value={f.first_name} onChange={set("first_name")} /></Field>
        <Field label="Last name"><Input value={f.last_name} onChange={set("last_name")} /></Field>
        <Field label="Mobile"><Input value={f.mobile} onChange={set("mobile")} /></Field>
        <Field label="Email"><Input type="email" value={f.email} onChange={set("email")} /></Field>
        <Field label="Employee ID"><Input value={f.employee_id} onChange={set("employee_id")} /></Field>
        <Field label="Department">
          <Select className="w-full" value={f.department} onChange={set("department")}>
            <option value="">–</option>
            {options.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </Select>
        </Field>

        <div className="sm:col-span-2 mt-2 border-t border-line pt-4">
          <p className="text-sm font-semibold text-ink">Role and where they work</p>
        </div>
        <Field label="Role" hint={role?.description}>
          <Select className="w-full" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} disabled={isSelf}>
            <option value="">Choose a role</option>
            {[1, 2, 3, 4, 5].map((lv) => (
              <optgroup key={lv} label={`L${lv} ${LEVEL_NAME[lv]}`}>
                {options.roles.filter((r) => r.level === lv).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
              </optgroup>
            ))}
          </Select>
        </Field>
        <Field label="Works in" hint={unitLevel ? `A ${LEVEL_NAME[unitLevel].toLowerCase()} unit. They see it and everything below it.` : "Choose the role first"}>
          <Select className={cn("w-full", !unitOk && "border-bad")} value={f.org_unit} onChange={set("org_unit")} disabled={!role}>
            <option value="">Choose</option>
            {units.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
          </Select>
        </Field>
        {!unitOk && <p className="sm:col-span-2 -mt-2 text-sm text-bad">The unit does not fit this role. Choose a {LEVEL_NAME[unitLevel ?? 4].toLowerCase()} unit.</p>}

        <div className="sm:col-span-2 mt-2 border-t border-line pt-4">
          <p className="text-sm font-semibold text-ink">Rights only you can give</p>
        </div>
        <Toggle label="May book at govt rates" hint="For officers who book govt duty stays" checked={f.govt_rate_eligible} onChange={(v) => setF({ ...f, govt_rate_eligible: v })} />
        <Toggle label="May open Django admin" hint="The back-office screens; still limited to their role and unit" checked={f.is_staff} onChange={(v) => setF({ ...f, is_staff: v })} />
        <div className="sm:col-span-2">
          <p className="mb-2 text-[13px] font-semibold text-ink">May approve</p>
          <div className="flex flex-wrap gap-2">
            {options.approval_types.map((a) => {
              const on = f.approval_rights.includes(a.id);
              return (
                <button
                  key={a.id}
                  type="button"
                  onClick={() => setF({ ...f, approval_rights: on ? f.approval_rights.filter((x) => x !== a.id) : [...f.approval_rights, a.id] })}
                  className={cn("rounded-full border px-3 py-1.5 text-sm transition", on ? "border-acc bg-acc-soft font-semibold text-acc" : "border-line text-mute hover:bg-bg")}
                  aria-pressed={on}
                >
                  {a.name}
                </button>
              );
            })}
          </div>
          <p className="mt-1.5 text-xs text-mute">The amount each role may approve is set under <Link href="/super-admin?tab=roles" className="font-semibold text-acc">Super admin, Roles & limits</Link>.</p>
        </div>
        <div className="sm:col-span-2">
          <Toggle label="Login active" hint={isSelf ? "You cannot switch off your own login" : "Untick when someone leaves or is transferred out"} checked={f.is_active} disabled={isSelf} onChange={(v) => setF({ ...f, is_active: v })} />
        </div>

        {user && role && role.code !== "SA" && <OwnRights options={options} role={role.id} own={own} setOwn={setOwn} reason={reason} setReason={setReason} />}

        {locked && (
          <div className="sm:col-span-2 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700">
            Locked after too many wrong passwords. It opens again by itself after 15 minutes.
            <Button size="sm" variant="outline" onClick={unlock}>Unlock now</Button>
          </div>
        )}

        {user && (
          <div className="sm:col-span-2 mt-2 rounded-xl border border-line bg-bg/50 p-4">
            <p className="flex items-center gap-2 text-sm font-semibold text-ink"><KeyRound className="h-4 w-4" /> Set a new password</p>
            <p className="mt-0.5 text-xs text-mute">{isSelf ? "This changes your own password and signs you out." : "For when they forget it. Tell them in person or by phone. They choose their own at the next sign-in."}</p>
            <div className="mt-3 flex gap-2">
              <Input type="password" value={newPw} onChange={(e) => { setNewPw(e.target.value); setPwMsg(null); }} placeholder="New password" autoComplete="new-password" />
              <Button variant="outline" onClick={setPassword} disabled={newPw.length < options.min_length}>Set password</Button>
            </div>
            {pwMsg === "ok" ? <p className="mt-2 text-sm text-ok">Password changed.</p> : <div className="mt-2"><ErrorNote error={pwMsg} /></div>}
          </div>
        )}
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}

/** Pages where this one person may do more or less than the role. */
function OwnRights({ options, role, own, setOwn, reason, setReason }: { options: Options; role: number; own: OwnRight[]; setOwn: (v: OwnRight[]) => void; reason: string; setReason: (v: string) => void }) {
  const [open, setOpen] = useState(own.length > 0);
  const of = Object.fromEntries(options.role_rights.filter((r) => r.role === role).map((r) => [r.module, r.access]));
  const set = (module: number, access: string) => {
    const now = own.find((o) => o.module === module);
    const rest = own.filter((o) => o.module !== module);
    setOwn(access ? [...rest, { module, access: access as Access, valid_to: now?.valid_to ?? null, reason }] : rest);
  };
  return (
    <div className="sm:col-span-2 rounded-xl border border-line p-4">
      <Toggle label="Own rights for this person" hint="Different from the role, page by page. For example while covering for someone." checked={open} onChange={(v) => { setOpen(v); if (!v) setOwn([]); }} />
      {open && (
        <>
          <div className="mt-3 divide-y divide-line">
            {options.modules.filter((m) => m.code !== "SUPERADMIN").map((m) => {
              const mine = own.find((o) => o.module === m.id);
              return (
                <div key={m.id} className="flex flex-wrap items-center gap-2 py-1.5 text-sm">
                  <span className={cn("min-w-40 flex-1", mine ? "font-semibold text-ink" : "text-mute")}>{m.name}</span>
                  <Select className="h-9 w-48" aria-label={`${m.name}: rights of this person`} value={mine?.access ?? ""} onChange={(e) => set(m.id, e.target.value)}>
                    <option value="">As the role ({ACCESS[of[m.id] ?? "NONE"].toLowerCase()})</option>
                    {(Object.keys(ACCESS) as Access[]).filter((a) => m.code !== "USERS" || a !== "FULL").map((a) => <option key={a} value={a}>{ACCESS[a]}</option>)}
                  </Select>
                  {mine && (
                    <label className="flex items-center gap-2 text-xs text-mute">until
                      <Input type="date" className="h-9 w-40" aria-label={`${m.name}: last day`} value={mine.valid_to ?? ""} onChange={(e) => setOwn(own.map((o) => (o.module === m.id ? { ...o, valid_to: e.target.value || null } : o)))} />
                    </label>
                  )}
                </div>
              );
            })}
          </div>
          {own.length > 0 && <Field className="mt-3" label="Why" hint="Needed. It is kept with the rights."><Input value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} /></Field>}
        </>
      )}
    </div>
  );
}
