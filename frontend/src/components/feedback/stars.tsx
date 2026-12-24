import { Star } from "lucide-react";

import { cn } from "@/lib/utils";

/** Stars to look at. */
export function Stars({ n, className }: { n: number; className?: string }) {
  return (
    <span role="img" aria-label={`${n} of 5 stars`} className="inline-flex gap-0.5">
      {[1, 2, 3, 4, 5].map((i) => <Star key={i} className={cn("h-4 w-4", className, i <= n ? "fill-amber-400 text-amber-400" : "text-line")} />)}
    </span>
  );
}

/** Stars to press. */
export function StarInput({ label, value, onChange, big }: { label: string; value: number; onChange: (n: number) => void; big?: boolean }) {
  return (
    <span role="radiogroup" aria-label={label} className="inline-flex">
      {[1, 2, 3, 4, 5].map((i) => (
        <button key={i} type="button" role="radio" aria-checked={value === i} aria-label={`${i} star${i > 1 ? "s" : ""}`} onClick={() => onChange(i)}
          className={cn("rounded-lg focus-visible:outline-3 focus-visible:outline-acc/40", big ? "p-1.5" : "p-1")}>
          <Star className={cn(big ? "h-10 w-10" : "h-7 w-7", i <= value ? "fill-amber-400 text-amber-400" : "text-[#c3ccda]")} />
        </button>
      ))}
    </span>
  );
}
