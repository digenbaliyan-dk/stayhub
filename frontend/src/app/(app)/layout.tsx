"use client";

import { MustChangePassword } from "@/components/change-password";
import { Shell } from "@/components/shell";
import { AuthProvider, useAuth } from "@/lib/auth";
import { useIdle } from "@/lib/idle";

function Gate({ children }: { children: React.ReactNode }) {
  const { me, loading, error, reload, leaveIdle } = useAuth();
  useIdle(me?.idle_minutes ?? 0, leaveIdle);
  if (loading || (!me && !error))
    return (
      <div className="grid min-h-screen place-items-center text-sm text-mute">
        <div className="flex items-center gap-3">
          <span className="h-4 w-4 animate-spin rounded-full border-2 border-acc border-t-transparent" />
          Loading StayHub…
        </div>
      </div>
    );
  if (error)
    return (
      <div className="grid min-h-screen place-items-center p-6 text-center">
        <div className="max-w-md">
          <p className="text-lg font-semibold text-ink">Could not load your account</p>
          <p className="mt-2 text-sm text-mute">{error}</p>
          <button onClick={reload} className="mt-4 text-sm font-semibold text-acc">Try again</button>
        </div>
      </div>
    );
  if (me?.password_due) return <MustChangePassword />;
  return <Shell>{children}</Shell>;
}

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthProvider>
      <Gate>{children}</Gate>
    </AuthProvider>
  );
}
