/** Shapes returned by /api/corporate/, and small helpers for group names. */

import type { Member, Status } from "./bookings";

type Money = number | string;

export type Contact = { name: string; designation: string; mobile: string; email: string; can_authorise_bookings: boolean };

export type AccountRow = {
  id: number;
  code: string;
  name: string;
  type: number;
  type_name: string;
  type_code: string;
  gstin: string;
  pan: string;
  billing_address: string;
  credit_limit: Money;
  payment_terms_days: number;
  discount_percent: Money;
  govt_grade: number | null;
  govt_grade_name: string;
  is_active: boolean;
  contacts: Contact[];
  due: Money;
  overdue: Money;
  bills: number;
  unbilled: Money;
  used: Money;
  over_limit: boolean;
};

export type AccountDetail = AccountRow & { ageing: Record<"0-30" | "31-60" | "61-90" | "90+", Money>; can_edit: boolean };

export type Summary = {
  accounts: number;
  govt_accounts: number;
  due: Money;
  overdue: Money;
  bookings_ahead: number;
  rooms_ahead: number;
  requests_waiting: number;
  types: { id: number; code: string; name: string }[];
  grades: { id: number; name: string }[];
  can_edit_accounts: boolean;
  can_set_grade: boolean;
  can_enter_requests: boolean;
  can_book: boolean;
  can_see_bookings: boolean;
};

export type Request = {
  id: number;
  req_no: string;
  status: "NEW" | "ALLOTTED" | "REFUSED" | "WITHDRAWN";
  status_name: string;
  waiting: boolean;
  late: boolean;
  account: number;
  account_name: string;
  letter_no: string;
  letter_date: string;
  received_on: string;
  property: number;
  property_name: string;
  check_in: string;
  check_out: string;
  guest_category: number;
  guest_category_name: string;
  meal_plan: number | null;
  adults: number;
  purpose: string;
  leader_name: string;
  leader_mobile: string;
  leader_designation: string;
  members: Member[];
  pay_at_desk: boolean;
  note: string;
  reply_note: string;
  decided_by_name: string;
  decided_at: string | null;
  rooms: { room_category: number; name: string; quantity: number }[];
  booking: number | null;
  booking_no: string;
  booking_status: Status | "";
  booking_status_name: string;
  booking_property_name: string;
  has_letter: boolean;
  actions: ("allot" | "edit" | "refuse" | "withdraw")[];
};

export type Statement = {
  columns: { name: string; kind: string }[];
  rows: (string | number | null)[][];
  opening: Money;
  billed: Money;
  received: Money;
  closing: Money;
  date_from: string;
  date_to: string;
};

/** "Renu Joshi, Range Officer" on each line -> members */
export const membersFrom = (text: string): Member[] =>
  text.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
    const i = l.indexOf(",");
    return i < 0 ? { name: l, designation: "" } : { name: l.slice(0, i).trim(), designation: l.slice(i + 1).trim() };
  });

export const membersText = (m: Member[]) => m.map((x) => (x.designation ? `${x.name}, ${x.designation}` : x.name)).join("\n");
