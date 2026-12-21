import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** ₹12,34,567 (Indian grouping) */
export const inr = (n: number) => "₹" + Math.round(n).toLocaleString("en-IN");

/** ₹12.3 L / ₹1.2 Cr for big numbers */
export function inrShort(n: number) {
  if (n >= 1e7) return `₹${(n / 1e7).toFixed(2)} Cr`;
  if (n >= 1e5) return `₹${(n / 1e5).toFixed(1)} L`;
  return inr(n);
}

export const num = (n: number) => Math.round(n).toLocaleString("en-IN");

/** ₹12,34,567.50 (Indian grouping, with paise) for bills */
export const inr2 = (n: number | string) =>
  (Number(n) < 0 ? "-₹" : "₹") + Math.abs(Number(n)).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
