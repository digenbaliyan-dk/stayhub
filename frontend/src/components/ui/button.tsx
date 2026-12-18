import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

const button = cva(
  "inline-flex items-center justify-center gap-2 rounded-xl text-sm font-semibold transition disabled:opacity-50 disabled:pointer-events-none focus-visible:outline-3 focus-visible:outline-acc/40",
  {
    variants: {
      variant: {
        primary: "bg-acc text-white hover:bg-acc/90 shadow-sm",
        outline: "border border-line bg-card text-ink hover:bg-bg",
        ghost: "text-mute hover:bg-bg hover:text-ink",
      },
      size: { md: "h-10 px-4", lg: "h-11 px-5", sm: "h-8 px-3 text-xs", icon: "h-9 w-9" },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export function Button({
  className,
  variant,
  size,
  ...p
}: React.ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof button>) {
  return <button className={cn(button({ variant, size }), className)} {...p} />;
}
