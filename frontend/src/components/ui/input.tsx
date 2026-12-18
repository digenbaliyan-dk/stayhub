import { cn } from "@/lib/utils";

export function Input({ className, ...p }: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "h-10 w-full rounded-xl border border-line bg-card px-3 text-sm text-ink placeholder:text-mute/70 outline-none transition focus:border-acc focus:ring-4 focus:ring-acc/15 disabled:cursor-not-allowed disabled:bg-bg disabled:text-mute",
        className,
      )}
      {...p}
    />
  );
}

export function Select({ className, ...p }: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn(
        "h-10 rounded-xl border border-line bg-card px-3 text-sm text-ink outline-none focus:border-acc focus:ring-4 focus:ring-acc/15 disabled:cursor-not-allowed disabled:bg-bg disabled:text-mute",
        className,
      )}
      {...p}
    />
  );
}

export function Textarea({ className, ...p }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      className={cn(
        "min-h-20 w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink placeholder:text-mute/70 outline-none transition focus:border-acc focus:ring-4 focus:ring-acc/15 disabled:cursor-not-allowed disabled:bg-bg disabled:text-mute",
        className,
      )}
      {...p}
    />
  );
}
