/** Shapes returned by /api/bookings/ and /api/approvals/, and small display helpers. */

import type { FormCSummary } from "./guests";

export type Status = "PENDING" | "CONFIRMED" | "CHECKED_IN" | "CHECKED_OUT" | "CANCELLED" | "REJECTED" | "NO_SHOW";

export type BookingRow = {
  id: number;
  booking_no: string;
  status: Status;
  status_name: string;
  property: number;
  property_name: string;
  guest_name: string;
  guest_mobile: string;
  guest_category_name: string;
  rate_type: "public" | "govt" | "free";
  source_name: string;
  source_colour: string;
  check_in: string;
  check_out: string;
  nights: number;
  adults: number;
  children: number;
  rooms_count: number;
  total_amount: number | string;
  account: number | null;
  account_name: string;
  pay_at_desk: boolean;
  requisition_ref: string;
  purpose: string;
};

export type Member = { name: string; designation?: string };

export type Approval = {
  id: number;
  type: string;
  type_name: string;
  status: string;
  status_name: string;
  amount: number | null;
  percent: number | null;
  reason: string;
  requested_by_name: string;
  requested_at: string;
  decided_by_name: string;
  decided_at: string | null;
  note: string;
  can_decide: boolean;
  why_not: string;
  booking: number;
  booking_no: string;
  property_name: string;
  guest_name: string;
  check_in: string;
  check_out: string;
  booking_total: number;
};

export type Line = {
  id: number;
  room_category: number;
  room_category_name: string;
  sold_per_bed: boolean;
  room: number | null;
  room_no: string | null;
  rate: number;
  net_rate: number;
};

export type BookingDetail = BookingRow & {
  form_c: FormCSummary;
  guest: { id: number; full_name: string; mobile: string; email: string; id_proof_type: number | null; id_proof_type_name: string; id_proof_no: string; address: string; city: string; designation: string; is_vip: boolean; staff_note: string; blocked: string };
  members: Member[];
  has_letter: boolean;
  govt_grade_name: string;
  ota_ref: string;
  from_channel: boolean;
  commission_amount: number | string | null;
  channel_notes: string[];
  special_requests: string;
  meal_plan: number | null;
  meal_plan_name: string;
  discount_type_name: string;
  discount_percent: number;
  room_amount: number;
  discount_amount: number;
  extra_amount: number;
  meal_amount: number;
  tax_amount: number;
  paid_amount: number;
  balance: number;
  refund_amount: number;
  refund_status: string;
  cancel_reason_name: string;
  cancel_note: string;
  checked_in_at: string | null;
  checked_out_at: string | null;
  created_by_name: string;
  lines: Line[];
  approvals: Approval[];
  payments: { id: number; kind: string; kind_name: string; receipt_no: string; amount: number; mode_name: string; reference: string; created_at: string; received_by_name: string }[];
  actions: ("modify" | "cancel" | "check_in" | "check_out" | "no_show" | "pay" | "members")[];
};

type Opt = { id: number; code: string; name: string };
export type Options = {
  properties: { id: number; name: string; short_name: string }[];
  guest_categories: (Opt & { tariff_basis: string; needs_id: boolean; needs_requisition: boolean })[];
  sources: (Opt & { channel_type: string })[];
  meal_plans: (Opt & { price_per_person: number })[];
  discount_types: (Opt & { is_percent: boolean; value: number; max_percent: number; needs_approval: boolean })[];
  accounts: (Opt & { type_code: string; govt_grade_id: number | null; discount_percent: number | string })[];
  govt_grades: (Opt & { max_nights: number; max_rooms: number; rate_type: string })[];
  id_proof_types: Opt[];
  payment_modes: (Opt & { needs_reference: boolean })[];
  cancellation_reasons: (Opt & { full_refund: boolean })[];
  my_limits: { govt_rate_eligible: boolean; discount_percent: number };
};

export const STATUS_TONE: Record<Status, "neutral" | "blue" | "green" | "amber" | "red"> = {
  PENDING: "amber",
  CONFIRMED: "blue",
  CHECKED_IN: "green",
  CHECKED_OUT: "neutral",
  CANCELLED: "red",
  REJECTED: "red",
  NO_SHOW: "red",
};

export const RATE_LABEL = { public: "Public rate", govt: "Govt rate", free: "Complimentary" } as const;

/** YYYY-MM-DD, or "" for an invalid date: a date box is empty while someone clears or retypes it. */
export const toISO = (d: Date) => {
  if (Number.isNaN(d.getTime())) return "";
  const z = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
  return z.toISOString().slice(0, 10);
};

export const addDays = (iso: string, n: number) => {
  const d = new Date(iso + "T00:00:00");
  d.setDate(d.getDate() + n);
  return toISO(d);
};

export const fmtDate = (iso: string | null | undefined) =>
  iso ? new Date(iso.length === 10 ? iso + "T00:00:00" : iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "–";

export const fmtDateTime = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–";
