/** Shapes returned by /api/restaurant/..., and small display helpers. */
import { api } from "./api";

type Money = number | string;

export type RRights = { work: boolean; manage: boolean; standard_menu: boolean };
export type Table = { id: number; name: string; seats: number; display_order: number; is_active: boolean };
export type InHouse = { room: number; room_no: string; booking: number; booking_no: string; guest_name: string; check_out: string; meal_plan: string; meals_included: string };
export type PayMode = { id: number; code: string; name: string; needs_reference: boolean };

export type ROptions = {
  properties: { id: number; name: string; short_name: string }[];
  property: number | null;
  tables: Table[];
  categories: { id: number; code: string; name: string }[];
  in_house: InHouse[];
  payment_modes: PayMode[];
  rights: RRights;
  today: string;
};

export type MenuRow = {
  id: number;
  category: number;
  category_name: string;
  name: string;
  name_hi: string;
  is_veg: boolean;
  standard: boolean;
  base_price: Money;
  price: Money;
  own_price: boolean;
  offered: boolean;
  sold_out: boolean;
};

export type OrderKind = "TABLE" | "ROOM" | "TAKEAWAY";
export type KotStatus = "NEW" | "COOKING" | "READY" | "SERVED" | "CANCELLED";

export type OrderRow = {
  id: number;
  order_no: string;
  property: number;
  date: string;
  kind: OrderKind;
  kind_name: string;
  place: string;
  table: number | null;
  booking: number | null;
  booking_no: string;
  room: number | null;
  room_no: string;
  guest_name: string;
  meal_plan: string;
  customer_name: string;
  note: string;
  status: "OPEN" | "CLOSED" | "CANCELLED";
  status_name: string;
  settled_as: "" | "PAID" | "ROOM" | "PLAN";
  settled_name: string;
  cancel_reason: string;
  total: Money;
  item_count: number;
  summary: string;
  bill: number | null;
  bill_no: string;
  credit_note_no: string;
  kitchen: "" | "NEW" | "COOKING" | "READY";
  created_at: string;
  closed_at: string | null;
  taken_by_name: string;
  actions: ("add" | "void_item" | "cancel" | "bill" | "undo")[];
};

export type OrderDetail = OrderRow & {
  amounts: { taxable: Money; cgst_percent: Money; sgst_percent: Money; cgst: Money; sgst: Money; total: Money };
  items: { id: number; item: number; name: string; price: Money; quantity: number; amount: Money; note: string; is_void: boolean; void_reason: string; kot: number; kot_number: number; kot_status: KotStatus }[];
  kots: { id: number; number: number; status: KotStatus; status_name: string; created_at: string }[];
};

export type Kot = {
  id: number;
  number: number;
  date: string;
  status: KotStatus;
  status_name: string;
  order: number;
  order_no: string;
  place: string;
  customer_name: string;
  order_note: string;
  sent_by_name: string;
  created_at: string;
  items: { id: number; name: string; quantity: number; note: string; is_void: boolean }[];
};

export type RBill = {
  id: number;
  number: string;
  date: string;
  property_name: string;
  order: number;
  order_no: string;
  place: string;
  buyer_name: string;
  buyer_gstin: string;
  taxable_amount: Money;
  cgst_amount: Money;
  sgst_amount: Money;
  total_amount: Money;
  status: "ISSUED" | "CANCELLED";
  status_name: string;
  credit_note_no: string;
  cancel_reason: string;
  modes: string;
  created_by_name: string;
  created_at: string;
};

export type Summary = {
  date: string;
  paid: { count: number; total: Money };
  room: { count: number; total: Money };
  plan: { count: number; value: Money };
  sales: Money;
  gst: Money;
  open: number;
  cancelled: number;
  modes: { mode: string; amount: Money }[];
  top_items: { name: string; quantity: number; amount: Money }[];
};

export const KOT_TONE: Record<KotStatus, "neutral" | "blue" | "green" | "amber" | "red"> = {
  NEW: "blue",
  COOKING: "amber",
  READY: "green",
  SERVED: "neutral",
  CANCELLED: "red",
};

export const KITCHEN_LABEL: Record<OrderRow["kitchen"], string> = { "": "Served", NEW: "Sent to kitchen", COOKING: "Cooking", READY: "Ready to serve" };

/** Send a change and get the answer back: [data, null] or [null, error message]. */
export async function call<T>(path: string, method: "POST" | "PATCH", body: unknown): Promise<[T | null, string | null]> {
  try {
    return [await api<T>(path, { method, body: JSON.stringify(body) }), null];
  } catch (e) {
    return [null, e instanceof Error ? e.message : String(e)];
  }
}
