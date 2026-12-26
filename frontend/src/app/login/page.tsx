"use client";

import { ArrowRight, Building2, Lock, ShieldCheck, User } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, useSyncExternalStore } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { login } from "@/lib/api";

// Accounts created by `python manage.py seed_demo`. For trying the system only.
const DEMO = [
  ["superadmin", "Super admin", "L1 State HQ"],
  ["ho.admin", "Head office admin", "L2 KMVN Head Office"],
  ["accounts", "Accounts", "L2 KMVN Head Office"],
  ["clm.nainital", "Cluster manager", "L3 Nainital cluster"],
  ["pm.sukhatal", "Property manager", "L4 TRH Sukhatal"],
  ["fd.sukhatal", "Front desk", "L5 TRH Sukhatal"],
  ["hk.sukhatal", "Housekeeping", "L5 TRH Sukhatal"],
  ["hks.sukhatal", "Housekeeping supervisor", "L5 TRH Sukhatal"],
  ["rs.sukhatal", "Restaurant staff", "L5 TRH Sukhatal"],
];

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // The server draws this page too and does not know the address, so it is read in the browser only.
  const idle = useSyncExternalStore(() => () => {}, () => new URLSearchParams(window.location.search).has("idle"), () => false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username, password);
      const next = new URLSearchParams(window.location.search).get("next");
      router.replace(next && next.startsWith("/") && next !== "/login" ? next : "/dashboard");
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setError(msg.includes("No active account") ? "Wrong username or password." : msg);
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      {/* Brand panel */}
      <div className="relative hidden overflow-hidden bg-side p-12 text-white lg:flex lg:flex-col">
        <div
          className="pointer-events-none absolute inset-0 opacity-60"
          style={{
            background:
              "radial-gradient(800px 400px at 10% 110%, rgba(21,101,245,.55), transparent 60%), radial-gradient(600px 300px at 90% -10%, rgba(14,159,142,.45), transparent 60%)",
          }}
        />
        <svg className="pointer-events-none absolute bottom-0 left-0 w-full opacity-25" viewBox="0 0 800 220" aria-hidden>
          <path d="M0 220 L120 90 L200 160 L320 40 L430 150 L520 80 L640 170 L720 110 L800 150 L800 220Z" fill="#8fb3f7" />
          <path d="M0 220 L90 150 L210 200 L330 120 L470 200 L590 140 L700 200 L800 170 L800 220Z" fill="#c9d6ea" />
        </svg>
        <div className="relative flex items-center gap-3">
          <svg width="40" height="40" viewBox="0 0 32 32" aria-hidden>
            <rect width="32" height="32" rx="9" fill="#1565f5" />
            <path d="M6 22 13 12l4 5 3-3 6 8z" fill="#fff" />
            <circle cx="22" cy="10" r="2.4" fill="#8fe3d6" />
          </svg>
          <div>
            <b className="block text-xl">StayHub</b>
            <span className="text-sm text-[#8fb3f7]">State guest house management</span>
          </div>
        </div>
        <div className="relative mt-auto max-w-lg pb-16">
          <h1 className="text-4xl font-bold leading-tight tracking-tight">
            Every guest house in the state, on one screen.
          </h1>
          <p className="mt-4 text-[15px] leading-relaxed text-side-ink">
            Bookings from govt departments and OTAs, rates, front desk, housekeeping and reports for 49 rest
            houses, with each officer seeing exactly their part of the organisation.
          </p>
          <div className="mt-8 grid grid-cols-3 gap-3 text-sm">
            {[
              [Building2, "49", "guest houses"],
              [ShieldCheck, "5", "access levels"],
              [User, "1", "Super admin creates users"],
            ].map(([I, n, t], i) => {
              const C = I as typeof Building2;
              return (
                <div key={i} className="rounded-xl bg-white/[.07] p-3 ring-1 ring-white/10">
                  <C className="h-4 w-4 text-[#8fe3d6]" />
                  <b className="mt-2 block text-2xl">{n as string}</b>
                  <span className="text-xs text-side-ink">{t as string}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Form */}
      <div className="flex items-center justify-center p-6 md:p-12">
        <div className="w-full max-w-sm">
          <h2 className="text-2xl font-bold tracking-tight text-ink">Sign in</h2>
          <p className="mt-1 text-sm text-mute">Use the username and password given by your Super admin.</p>
          <form onSubmit={submit} className="mt-8 space-y-4">
            <label className="block">
              <span className="mb-1.5 block text-sm font-medium text-ink">Username</span>
              <div className="relative">
                <User className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
                <Input className="pl-9" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
              </div>
            </label>
            <label className="block">
              <span className="mb-1.5 block text-sm font-medium text-ink">Password</span>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
                <Input
                  className="pl-9"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete="current-password"
                  required
                />
              </div>
            </label>
            {idle && !error && <p className="rounded-lg bg-acc-soft px-3 py-2 text-sm text-acc">You were signed out because StayHub was not used for a while.</p>}
            {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
            <Button type="submit" size="lg" className="w-full" disabled={busy}>
              {busy ? "Signing in…" : "Sign in"} <ArrowRight className="h-4 w-4" />
            </Button>
          </form>

          <div className="mt-10">
            <p className="text-xs font-semibold uppercase tracking-wider text-mute">Demo accounts</p>
            <p className="mt-1 text-xs text-mute">
              Password for all: <code className="rounded bg-bg px-1.5 py-0.5 text-ink">StayHub@2026</code>. Click one to fill it in.
            </p>
            <div className="mt-3 grid gap-1.5">
              {DEMO.map(([u, role, scope]) => (
                <button
                  key={u}
                  type="button"
                  onClick={() => {
                    setUsername(u);
                    setPassword("StayHub@2026");
                  }}
                  className="flex items-center justify-between rounded-lg border border-line bg-card px-3 py-2 text-left text-sm transition hover:border-acc hover:bg-acc-soft/40"
                >
                  <span>
                    <b className="font-semibold text-ink">{role}</b>
                    <span className="block text-xs text-mute">{scope}</span>
                  </span>
                  <code className="text-xs text-mute">{u}</code>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
