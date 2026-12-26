/** Shapes returned by the billing API (/api/folios/, /api/invoices/, /api/credit/, /api/cash-report/). */

import type { Status } from "./bookings";

type Money = number | string;

export type FolioRow = {
  id: number;
  booking_no: string;
  status: Status;
  status_name: string;
  property: number;
  property_name: string;
  guest_name: string;
  guest_mobile: string;
  account_name: string;
  check_in: string;
  check_out: string;
  nights: number;
  rooms: string;
  bill_total: Money;
  paid: Money;
  balance: Money;
  deposit_held: Money;
  invoice_no: string;
  invoice: number | null;
};

export type Charge = {
  id: number;
  date: string;
  charge_head: number;
  charge_head_name: string;
  description: string;
  sac: string;
  quantity: Money;
  rate: Money;
  amount: Money;
  cgst_percent: Money;
  sgst_percent: Money;
  tax_amount: Money;
  total: Money;
  source: "STAY" | "DESK" | "REST";
  is_void: boolean;
  void_reason: string;
  invoice: number | null;
  posted_by_name: string;
};

export type PaymentKind = "PAYMENT" | "REFUND" | "DEPOSIT" | "DEP_RET";

export type PaymentRow = {
  id: number;
  kind: PaymentKind;
  kind_name: string;
  amount: Money;
  signed_amount: Money;
  mode_name: string;
  reference: string;
  receipt_no: string;
  business_date: string;
  adjustment: boolean;
  note: string;
  bank_account_name: string;
  received_by_name: string;
  created_at: string;
};

export type InvoiceRow = {
  id: number;
  number: string;
  doc_type: "INV" | "CRN";
  doc_type_name: string;
  date: string;
  status: "ISSUED" | "CANCELLED";
  status_name: string;
  booking: number;
  booking_no: string;
  property_name: string;
  bill_to: "guest" | "account";
  account: number | null;
  buyer_name: string;
  buyer_gstin: string;
  guest_name: string;
  taxable_amount: Money;
  cgst_amount: Money;
  sgst_amount: Money;
  total_amount: Money;
  due_date: string | null;
  cancels_number: string;
  cancel_reason: string;
  created_by_name: string;
  paid?: Money;
  due?: Money;
  age?: number;
  bucket?: string;
  overdue?: boolean;
};

export type FolioAction =
  | "add_charge" | "pay" | "gateway" | "deposit" | "return_deposit" | "refund" | "invoice" | "check_out" | "cancel_invoice";

export type Folio = FolioRow & {
  guest: { full_name: string; mobile: string; email: string; address: string; city: string; designation: string };
  account: number | null;
  pay_at_desk: boolean;
  guest_category_name: string;
  rate_type: "public" | "govt" | "free";
  adults: number;
  children: number;
  booking_total: Money;
  credit_limit: Money | null;
  account_outstanding: Money | null;
  charges: Charge[];
  totals: { taxable: Money; cgst: Money; sgst: Money; charges: Money; bill_total: Money; paid: Money; balance: Money; deposit_held: Money };
  payments: PaymentRow[];
  invoices: InvoiceRow[];
  gateway_orders: { id: number; order_ref: string; amount: Money; kind: string; status: string; status_name: string; gateway_name: string; provider: string; gateway_txn: string; created_at: string }[];
  gateway: { name: string; mode: string; provider: string } | null;
  refund_pending: boolean;
  actions: FolioAction[];
  charge_heads: { id: number; code: string; name: string }[];
  payment_modes: { id: number; code: string; name: string; needs_reference: boolean }[];
  started_order?: { id: number; order_ref: string; amount: Money; gateway_name: string; provider: string; merchant_id: string; note: string };
};

export type CreditAccount = {
  account: number;
  account_name: string;
  gstin: string;
  credit_limit: Money;
  payment_terms_days: number;
  invoices: number;
  due: Money;
  overdue: Money;
  "0-30": Money;
  "31-60": Money;
  "61-90": Money;
  "90+": Money;
  oldest: string;
  over_limit: boolean;
};

export type CashReport = {
  date: string;
  property_name: string;
  properties: { id: number; name: string; short_name: string }[];
  modes: { mode: string; code: string; received: Money; deposits: Money; refunds: Money; deposits_returned: Money; net: Money; count: number }[];
  totals: { received: Money; deposits: Money; refunds: Money; deposits_returned: Money; net: Money };
  cash_in_hand: Money;
  cashiers: { name: string; cash: Money; other: Money }[];
  entries: { id: number | string; time: string; receipt_no: string; kind: PaymentKind; kind_name: string; mode: string; amount: Money; signed_amount: Money; reference: string; adjustment: boolean; booking: number | null; booking_no: string; guest_name: string; property_name: string; received_by_name: string }[];
  invoices: { count: number; taxable: Money; cgst: Money; sgst: Money; total: Money; billed_to_accounts: Money; credit_notes: number; credit_notes_total: Money };
  restaurant: { count: number; taxable: Money; cgst: Money; sgst: Money; total: Money; credit_notes: number; credit_notes_total: Money };
};

export const KIND_TONE: Record<PaymentKind, "green" | "red" | "blue" | "amber"> = {
  PAYMENT: "green",
  REFUND: "red",
  DEPOSIT: "blue",
  DEP_RET: "amber",
};
