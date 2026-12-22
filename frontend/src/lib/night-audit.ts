/** Shapes returned by the night audit API (/api/night-audit/). */

import type { CashReport } from "./billing";

type Money = number | string;

export type Figures = {
  rooms: { total: number; sold: number; out_of_order: number; free: number; occupancy: number; complimentary: number; govt: number; guests: number };
  movement: { arrived: number; left: number; no_shows: number; cancelled: number };
  revenue: { code: string; name: string; taxable: Money; gst: Money; total: Money }[];
  revenue_total: { taxable: Money; gst: Money; total: Money };
  adr: Money;
  revpar: Money;
  month: { days: number; room_revenue: Money; revenue: Money; rooms_sold: number };
  money: Pick<CashReport, "modes" | "totals" | "cashiers" | "invoices" | "restaurant">;
  cash_net: Money;
  guests: { booking: number; booking_no: string; guest_name: string; rooms: string; check_out: string; owed: Money }[];
  guests_owe: Money;
  voids: { booking_no: string; description: string; total: Money; reason: string; by: string }[];
};

export type StayRow = {
  booking: number;
  booking_no: string;
  guest_name: string;
  guest_mobile: string;
  rooms: string;
  check_in: string;
  check_out: string;
  paid?: Money;
  may_keep?: boolean;
  balance?: Money;
};

export type CloseRow = {
  id: number;
  number: string;
  property: number;
  property_name: string;
  date: string;
  status: "CLOSED" | "REOPENED";
  status_name: string;
  occupancy: number;
  rooms_sold: number;
  rooms_total: number;
  revenue: Money;
  collected: Money;
  expected_cash: Money;
  counted_cash: Money;
  difference: Money;
  closed_at: string;
  closed_by_name: string;
};

export type CloseDetail = CloseRow & {
  opening_cash: Money;
  cash_net: Money;
  deposited: Money;
  deposit_reference: string;
  closing_cash: Money;
  difference_reason: string;
  notes_count: Record<string, number>;
  note: string;
  reopened_by_name: string;
  reopened_at: string | null;
  reopen_reason: string;
  figures: Figures;
  may_reopen: boolean;
};

export type Checks = {
  arrivals: StayRow[];
  overstays: StayRow[];
  orders: { id: number; order_no: string; place: string; date: string; customer_name: string }[];
  warnings: { text: string; link: string }[];
};

export type Today = {
  property: number;
  property_name: string;
  date: string;
  business_date: string;
  may_close_now: boolean;
  opens_at: string;
  started: boolean;
  rights: { close: boolean };
  last: CloseRow | null;
  notes: number[];
  checks: Checks | null;
  figures: Figures | null;
  opening_cash?: Money;
  opening_fixed?: boolean;
  cash_after?: Money;
};

export type AuditState = "CLOSED" | "TONIGHT" | "LATE" | "NEW";

export type Overview = {
  properties: {
    property: number;
    property_name: string;
    cluster: string;
    state: AuditState;
    last_closed: string | null;
    days_late: number;
    occupancy: number | null;
    revenue: Money | null;
    collected: Money | null;
    difference: Money | null;
    close: number | null;
  }[];
  count: Record<AuditState, number>;
  may_close: boolean;
};

/** Whole paise, so that cash sums compare without rounding noise. */
export const paise = (v: Money) => Math.round(Number(v || 0) * 100);
