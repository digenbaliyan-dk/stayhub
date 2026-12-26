"use client";

import { ChevronDown, KeyRound, LogOut, Menu, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { ChangePasswordDialog } from "@/components/change-password";
import { Icon } from "@/components/icon";
import { Notice } from "@/components/tabs";
import { useAuth } from "@/lib/auth";
import type { MenuItem } from "@/lib/api";
import { cn } from "@/lib/utils";

const SECTIONS: [string, string[]][] = [
  ["Overview", ["DASHBOARD", "APPROVALS"]],
  ["Operations", ["BOOKINGS", "CORPORATE", "FRONTDESK", "HOUSEKEEPING", "RESTAURANT", "NIGHTAUDIT"]],
  ["Revenue", ["RATES", "CHANNELS", "GUESTS", "FEEDBACK", "REPORTS", "ACCOUNTS"]],
  ["Administration", ["PROPERTIES", "MASTERS", "USERS", "SUPERADMIN"]],
];

const LEVELS = ["", "State HQ", "Head office", "District / cluster", "Guest house", "Desk staff"];

function Logo() {
  return (
    <div className="flex items-center gap-2.5 px-2 pb-6 pt-1 text-white">
      <svg width="34" height="34" viewBox="0 0 32 32" aria-hidden>
        <rect width="32" height="32" rx="9" fill="#1565f5" />
        <path d="M6 22 13 12l4 5 3-3 6 8z" fill="#fff" />
        <circle cx="22" cy="10" r="2.4" fill="#8fe3d6" />
      </svg>
      <div className="leading-tight">
        <b className="block text-[17px] tracking-tight">StayHub</b>
        <small className="text-xs text-[#8fb3f7]">Govt guest houses</small>
      </div>
    </div>
  );
}

function Nav({ menu, onNavigate }: { menu: MenuItem[]; onNavigate?: () => void }) {
  const pathname = usePathname();
  const byCode = Object.fromEntries(menu.map((m) => [m.code, m]));
  return (
    <nav className="-mx-1 flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-1 pb-4">
      {SECTIONS.map(([title, codes]) => {
        const items = codes.map((c) => byCode[c]).filter(Boolean);
        if (!items.length) return null;
        return (
          <div key={title}>
            <p className="px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-[.08em] text-[#7f93b3]">{title}</p>
            {items.map((m) => {
              const on = pathname === m.route || pathname.startsWith(m.route + "/");
              return (
                <Link
                  key={m.code}
                  href={m.route}
                  onClick={onNavigate}
                  className={cn(
                    "group flex min-h-10 items-center gap-3 rounded-xl px-3 text-[14px] font-medium transition",
                    on ? "bg-acc text-white shadow-[0_6px_16px_-6px_rgba(21,101,245,.7)]" : "text-side-ink hover:bg-white/[.07] hover:text-white",
                  )}
                >
                  <Icon name={m.icon} className="h-[18px] w-[18px] shrink-0" />
                  <span className="truncate">{m.name}</span>
                  {m.access === "VIEW" && (
                    <span className={cn("ml-auto text-[10px] uppercase tracking-wide", on ? "text-white/70" : "text-[#7f93b3]")}>
                      view
                    </span>
                  )}
                </Link>
              );
            })}
          </div>
        );
      })}
    </nav>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const { me, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [userMenu, setUserMenu] = useState(false);
  const [password, setPassword] = useState(false);
  const [pwDone, setPwDone] = useState(false);
  if (!me) return null;
  const initials = me.name.split(" ").map((w) => w[0]).slice(0, 2).join("").toUpperCase();

  return (
    <div className="grid min-h-screen lg:grid-cols-[256px_minmax(0,1fr)]">
      {/* Sidebar */}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-side px-3.5 py-5 transition-transform lg:sticky lg:top-0 lg:h-screen lg:translate-x-0",
          open ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="flex items-start justify-between">
          <Logo />
          <button className="text-side-ink lg:hidden" onClick={() => setOpen(false)} aria-label="Close menu">
            <X className="h-5 w-5" />
          </button>
        </div>
        <Nav menu={me.menu} onNavigate={() => setOpen(false)} />
        <div className="mt-3 shrink-0 rounded-xl bg-white/[.06] p-3 text-xs text-side-ink">
          <p className="font-semibold text-white">{me.org_unit?.name ?? "All units"}</p>
          <p className="mt-0.5 text-[#8a9bb8]">Level {me.level} · {LEVELS[me.level]}</p>
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-black/40 lg:hidden" onClick={() => setOpen(false)} />}

      <div className="min-w-0">
        {/* Top bar */}
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-line bg-card/85 px-4 backdrop-blur md:px-8">
          <button className="text-ink lg:hidden" onClick={() => setOpen(true)} aria-label="Open menu">
            <Menu className="h-5 w-5" />
          </button>
          <div className="hidden items-center gap-2 text-sm text-mute md:flex">
            <span className="h-2 w-2 rounded-full bg-ok" />
            <span>
              Scope: <b className="font-semibold text-ink">{me.org_unit?.name ?? "All units"}</b>
            </span>
          </div>
          <div className="relative ml-auto">
            <button
              onClick={() => setUserMenu((v) => !v)}
              className="flex items-center gap-3 rounded-xl px-2 py-1.5 hover:bg-bg"
            >
              <span className="grid h-9 w-9 place-items-center rounded-full bg-gradient-to-br from-acc to-[#5b8cff] text-sm font-bold text-white">
                {initials}
              </span>
              <span className="hidden text-left leading-tight sm:block">
                <b className="block text-sm text-ink">{me.name}</b>
                <small className="text-xs text-mute">{me.role?.name}</small>
              </span>
              <ChevronDown className="h-4 w-4 text-mute" />
            </button>
            {userMenu && (
              <div className="absolute right-0 mt-2 w-64 rounded-xl border border-line bg-card p-2 shadow-xl">
                <div className="px-3 py-2 text-xs text-mute">
                  Signed in as <b className="text-ink">{me.username}</b>
                  {me.govt_rate_eligible && <p className="mt-1 text-ok">Eligible for govt rates</p>}
                </div>
                <button
                  onClick={() => { setUserMenu(false); setPwDone(false); setPassword(true); }}
                  className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm text-ink hover:bg-bg"
                >
                  <KeyRound className="h-4 w-4" /> Change password
                </button>
                <button
                  onClick={logout}
                  className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm text-ink hover:bg-bg"
                >
                  <LogOut className="h-4 w-4" /> Sign out
                </button>
              </div>
            )}
          </div>
        </header>
        <main className="px-4 py-6 md:px-8 md:py-8">
          <Notice note={pwDone ? { text: "Your password is changed.", bad: false } : null} onClose={() => setPwDone(false)} />
          {children}
        </main>
        {password && <ChangePasswordDialog onClose={() => setPassword(false)} onDone={() => { setPassword(false); setPwDone(true); }} />}
      </div>
    </div>
  );
}

export function PageTitle({ title, subtitle, children }: { title: string; subtitle?: string; children?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-mute">{subtitle}</p>}
      </div>
      {children}
    </div>
  );
}
