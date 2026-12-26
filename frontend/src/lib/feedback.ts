/** Shapes returned by /api/feedback/ and /api/survey/, and sending a message through WhatsApp. */

import { api } from "./api";
import type { Places } from "./reports";

export type Review = {
  id: number;
  property: number;
  property_name: string;
  source: string;
  source_name: string;
  guest_name: string;
  date: string;
  rating: number;
  areas: { name: string; rating: number }[];
  comment: string;
  reply: string;
  replied_at: string | null;
  replied_by: string;
  delivered_at: string | null;
  booking: number | null;
  booking_no: string;
  whatsapp: string;
  needs_reply: boolean;
  typed_in: boolean;
};

export type Rated = { id: number; name: string; average: number; reviews: number };

export type FeedbackSummary = {
  scope: string;
  period: string;
  average: number | null;
  reviews: number;
  happy: number;
  need_reply: number;
  areas: { key: string; name: string; average: number | null }[];
  spread: { stars: number; count: number }[];
  sources: { key: string; name: string; reviews: number; average: number }[];
  trend: { from: string; average: number; reviews: number }[];
  trend_step: "week" | "month";
  min_reviews: number;
  lowest: Rated[];
  best: Rated[];
  asked: number;
  answered: number;
};

export type FeedbackOptions = Places & {
  sources: { key: string; name: string }[];
  ask_days: number;
  web_address: string;
  actions: ("reply" | "ask")[];
};

export type Stay = {
  id: number;
  booking_no: string;
  guest_name: string;
  mobile: string;
  can_whatsapp: boolean;
  property_name: string;
  source_name: string;
  left_on: string;
  asked_at: string | null;
  asked_by: string;
  rating: number | null;
};

export type GoogleLink = { property: number; name: string; google_url: string };

export type BookingFeedback = { review: Review | null; asked_at: string | null; can_ask: boolean };

export type Survey = {
  guest: string;
  place: string;
  check_in: string;
  check_out: string;
  done: boolean;
  over: boolean;
  areas: { key: string; name: string }[];
  google_url: string;
};

type Asked = { token: string; message: string; whatsapp: string; web_address: string };

export const wa = (number: string, text: string) => `https://wa.me/${number}?text=${encodeURIComponent(text)}`;

/** On the staff computer only: guests cannot open a link to localhost. */
export const isLocal = () => ["localhost", "127.0.0.1"].includes(window.location.hostname);

/**
 * Make the survey link of a stay, then open WhatsApp with the message ready, or copy the message.
 * Returns the error (or null when it worked).
 */
export async function askGuest(booking: number, how: "whatsapp" | "copy"): Promise<string | null> {
  // Opened before the request: browsers block a window that opens later than the click.
  const win = how === "whatsapp" ? window.open("", "_blank") : null;
  try {
    const q = await api<Asked>("/api/feedback/ask/", { method: "POST", body: JSON.stringify({ booking }) });
    const link = `${(q.web_address || window.location.origin).replace(/\/+$/, "")}/survey/${q.token}`;
    const text = q.message.replace("{link}", link);
    if (how === "whatsapp") {
      if (!win) return "The browser blocked the WhatsApp window. Allow pop-ups for StayHub, or copy the message.";
      win.opener = null;
      win.location.href = wa(q.whatsapp, text);
    } else await navigator.clipboard.writeText(text);
    return null;
  } catch (e) {
    win?.close();
    return e instanceof Error ? e.message : String(e);
  }
}
