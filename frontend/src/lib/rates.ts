/** Shapes returned by /api/rates/ and /api/channels/, and small helpers. */

import { api } from "./api";

type Money = number | string;

export type Season = { id: number; name: string; kind: "peak" | "normal" | "off"; start_date: string; end_date: string; is_active: boolean };

export type RateOptions = {
  units: { id: number; name: string; level: number }[];
  properties: { id: number; unit: number; name: string }[];
  room_categories: { id: number; code: string; name: string }[];
  sites: { id: number; name: string }[];
  seasons: Season[];
  rights: { change: boolean; head_office: boolean; limit: Money | null };
};

export type RateChange = {
  id: number; text: string; unit: number; unit_name: string; applies_to: "public" | "govt"; mode: "pct" | "set"; value: Money;
  start_date: string; end_date: string; head_office: boolean; status: "PENDING" | "ACTIVE" | "REJECTED" | "STOPPED" | "WITHDRAWN";
  status_name: string; over: boolean; reason: string; limit_percent: Money | null; created_by_name: string; created_at: string;
  decided_by_name: string; decided_at: string | null; note: string; can_decide: boolean; why_not: string; can_stop: boolean;
};

export type NightCell = { date: string; card: Money | null; head_office: Money | null; rate: Money | null; govt: Money | null; free: number; kept: number };

export type RateCalendar = {
  property: number; property_name: string; start: string; days: number;
  rows: { room_category: number; name: string; sold_per_bed: boolean; total: number; nights: NightCell[] }[];
  seasons: Season[]; changes: RateChange[];
};

export type CardRow = { room_category: number; season: number | null; public: Money | null; govt: Money | null; extra_adult: Money };
export type RateCard = { properties: { property: number; property_name: string; cluster: string; rows: CardRow[] }[]; may_edit: boolean };

export type Preview = {
  rows: { property: number; property_name: string; room_category: number; room_name: string; now_min: Money; now_max: Money; new_min: Money; new_max: Money; higher_gst: boolean }[];
  higher_gst: number; needs_approval: boolean; limit: Money | null;
};

export type Meals = {
  plans: { id: number; code: string; name: string; inclusions: string; price: Money; offered: boolean }[];
  own: { property: number; property_name: string; room_category: number; room_name: string; prices: Record<string, { price: Money; offered: boolean }> }[];
  may_edit: boolean;
};

export type SiteMarkups = {
  sites: { id: number; name: string; colour: string; is_ota: boolean; commission_percent: Money; markup_percent: Money; min_percent: Money; max_percent: Money }[];
  may_edit: boolean;
};

export type Rule = { id: number; text: string; kind: string; unit_name: string; note: string; created_by_name: string; can_remove: boolean };

export type ChannelOverview = {
  provider: { code: string; name: string } | null;
  sites: { id: number; name: string; colour: string; selling: boolean; commission_percent: Money; markup_percent: Money; houses: number; rooms: number; last_sent: string | null; problems: number; bookings: number; value: Money; commission: Money }[];
  properties: number; problems: number; waiting: number; may_edit: boolean;
};

export type House = { id: number; name: string; cluster: string; room_types: number; sites: Record<string, { rooms: number; is_on: boolean }>; waiting: boolean; last_ok: string | null; error: string };

export type Mapping = {
  property: number; channel: number; hotel_code: string; is_on: boolean; may_edit: boolean;
  rows: { room_category: number; room_name: string; count: number; meal_plan: number; meal_name: string; ota_room_id: string; ota_rate_id: string; sync_on: boolean }[];
};

export type ChannelMessage = {
  id: number; at: string; incoming: boolean; kind: string; kind_name: string; channel_name: string; colour: string; property_name: string; ref: string;
  status: "OK" | "ATTENTION" | "FAILED" | "HANDLED"; status_name: string; text: string; booking: number | null; booking_no: string; guest_name: string;
  updates: { room_id: string; rate_id: string; from: string; to: string; rooms: number; price: string; min_nights: number; closed: boolean }[]; handled_by_name: string;
};

export type TestInfo = {
  rooms: { id: number; channel: number; name: string }[];
  bookings: { id: number; booking_no: string; channel_name: string; property_name: string; check_in: string; check_out: string; status: string; status_name: string; total_amount: Money }[];
};

/** Tells `say` what happened; `bad` shows it in red. */
export type Say = (text: string | null, bad?: boolean) => void;

export const pct = (v: Money) => `${Number(v) > 0 ? "+" : ""}${Number(v)}%`;

/**
 * Send waiting updates to the booking sites, a few guest houses per call, until none are left.
 * Returns how many are still waiting, or null when no channel manager is connected.
 */
export async function pushToSites(all = false, onStep?: (waiting: number) => void): Promise<number | null> {
  let first = true;
  for (;;) {
    let r: { done: number; failed: number; waiting: number };
    try {
      r = await api("/api/channels/sync/", { method: "POST", body: JSON.stringify({ all: all && first }) });
    } catch {
      return null;
    }
    first = false;
    onStep?.(r.waiting);
    if (!r.waiting || !r.done) return r.waiting;
  }
}
