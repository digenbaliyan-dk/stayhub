"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { api, tokens } from "@/lib/api";
import { useAuth } from "@/lib/auth";

function useChange(onDone: () => void) {
  const [f, setF] = useState({ old: "", new: "", again: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (f.new !== f.again) return setError("The two new passwords are not the same.");
    setBusy(true);
    try {
      const t = await api<{ access: string; refresh: string }>("/api/auth/change-password/", { method: "POST", body: JSON.stringify({ old: f.old, new: f.new }) });
      tokens.set(t.access, t.refresh);
      onDone();
    } catch (x) {
      setError(x instanceof Error ? x.message : String(x));
      setBusy(false);
    }
  }
  return { f, setF, error, busy, save };
}

function Fields({ c, min }: { c: ReturnType<typeof useChange>; min: number }) {
  const box = (k: "old" | "new" | "again", auto: string) => <Input type="password" required autoComplete={auto} value={c.f[k]} onChange={(e) => c.setF({ ...c.f, [k]: e.target.value })} />;
  return (
    <div className="space-y-4">
      <Field label="Present password">{box("old", "current-password")}</Field>
      <Field label="New password" hint={`At least ${min} characters, not a common word and not like your name.`}>{box("new", "new-password")}</Field>
      <Field label="New password again">{box("again", "new-password")}</Field>
      <ErrorNote error={c.error} />
    </div>
  );
}

/** From the menu at the top right. */
export function ChangePasswordDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { me } = useAuth();
  const c = useChange(onDone);
  return (
    <Modal title="Change password" subtitle="Other places where you are signed in will be signed out." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button form="change-password" disabled={c.busy}>{c.busy ? "Saving…" : "Change password"}</Button></>}>
      <form id="change-password" onSubmit={c.save}><Fields c={c} min={me?.min_length ?? 8} /></form>
    </Modal>
  );
}

/** Instead of StayHub, until a password given by the Super admin (or one that is too old) is replaced. */
export function MustChangePassword() {
  const { me, reload, logout } = useAuth();
  const c = useChange(reload);
  if (!me) return null;
  return (
    <div className="grid min-h-screen place-items-center p-4">
      <Card className="w-full max-w-md p-6">
        <h1 className="text-xl font-bold text-ink">Choose your own password</h1>
        <p className="mb-5 mt-1 text-sm text-mute">{me.password_due === "first" ? "Your password was given to you by the Super admin. Choose one that only you know." : "Your password is too old. Choose a new one to go on."}</p>
        <form onSubmit={c.save}>
          <Fields c={c} min={me.min_length} />
          <div className="mt-5 flex justify-between gap-2">
            <Button type="button" variant="ghost" onClick={logout}>Sign out</Button>
            <Button disabled={c.busy}>{c.busy ? "Saving…" : "Save and go on"}</Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
