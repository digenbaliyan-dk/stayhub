import { Lock } from "lucide-react";

import { cn } from "@/lib/utils";

/** A labelled form field. `locked` shows a padlock and a note that a higher level must change it. */
export function Field({
  label,
  hint,
  locked,
  className,
  children,
}: {
  label: string;
  hint?: string;
  locked?: boolean;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <label className={cn("block", className)}>
      <span className="mb-1.5 flex items-center gap-1.5 text-[13px] font-semibold text-ink">
        {label}
        {locked && (
          <span className="inline-flex items-center gap-1 text-[11px] font-medium text-mute">
            <Lock className="h-3 w-3" /> head office only
          </span>
        )}
      </span>
      {children}
      {hint && <span className="mt-1 block text-xs text-mute">{hint}</span>}
    </label>
  );
}

export function Toggle({
  label,
  hint,
  checked,
  disabled,
  onChange,
}: {
  label: string;
  hint?: string;
  checked: boolean;
  disabled?: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <label className={cn("flex cursor-pointer items-start gap-3 rounded-xl border border-line p-3", disabled && "cursor-not-allowed opacity-60")}>
      <input
        type="checkbox"
        className="mt-0.5 h-4 w-4 accent-[var(--acc)]"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>
        <span className="block text-sm font-semibold text-ink">{label}</span>
        {hint && <span className="block text-xs text-mute">{hint}</span>}
      </span>
    </label>
  );
}

/** One line from an API error, however deep it is: {"guest": {"mobile": ["Enter a number."]}} becomes "guest, mobile: Enter a number." */
function lines(v: unknown, path: string[] = []): string[] {
  if (v === null || v === undefined) return [];
  if (Array.isArray(v) && v.every((x) => typeof x !== "object")) return lines(v.join(" "), path);
  if (typeof v === "object")
    return Object.entries(v).flatMap(([k, x]) => lines(x, k === "non_field_errors" || k === "detail" || /^\d+$/.test(k) ? path : [...path, k.replaceAll("_", " ")]));
  return v === "" ? [] : [(path.length ? `${path.join(", ")}: ` : "") + String(v)];
}

/** Turns an API error like {"name":["This field is required."]} into a readable line. */
export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  let text = error;
  try {
    text = lines(JSON.parse(error)).join(" · ") || error;
  } catch {}
  return <p role="alert" className="rounded-xl bg-red-50 px-3 py-2 text-sm text-red-700">{text}</p>;
}
