/** Shapes returned by /api/housekeeping/..., and small display helpers. */

export type Rights = { work: boolean; supervise: boolean; report: boolean; desk: boolean };

export type HKOptions = {
  properties: { id: number; name: string; short_name: string }[];
  property: number | null;
  statuses: { code: string; name: string; colour: string }[];
  task_types: { id: number; code: string; name: string; minutes: number }[];
  reasons: { id: number; code: string; name: string }[];
  linen_items: { id: number; code: string; name: string; kind: "linen" | "amenity"; unit: string; per_room: number }[];
  linen_kinds: { code: string; name: string }[];
  lost_categories: { code: string; name: string }[];
  staff: { id: number; name: string; role: string; supervisor: boolean }[];
  rooms: { id: number; room_no: string; category: string }[];
  rights: Rights;
  me: number;
  today: string;
};

export type StatusFields = { status_code: string; status_name: string; status_colour: string };

export type Tile = StatusFields & {
  id: number;
  room_no: string;
  category: string;
  category_code: string;
  block: string;
  floor: number | null;
  beds: number;
  sold_per_bed: boolean;
  guest: { booking: number; booking_no: string; guest_name: string; check_out: string; guests: number } | null;
  departing: boolean;
  arriving: string[];
  tasks: { id: number; type: string; code: string; status: TaskStatus; status_name: string; rush: boolean; assigned_to_name: string }[];
  tickets: { id: number; ticket_no: string; reason: string; blocks_room: boolean; block_to: string | null; description: string }[];
};

export type Board = {
  property: number;
  property_name: string;
  date: string;
  today: string;
  counts: Record<string, number>;
  rooms: Tile[];
  arrivals_waiting: { category: string; rooms: number }[];
  tasks: { total: number; open: number; to_inspect: number; unassigned: number };
  rights: Rights;
};

export type TaskStatus = "PENDING" | "IN_PROGRESS" | "DONE" | "PASSED" | "FAILED" | "SKIPPED";

export type TaskRow = {
  room_status_code: string;
  room_status_name: string;
  room_status_colour: string;
  id: number;
  date: string;
  room: number;
  room_no: string;
  category: string;
  block: string;
  task_type: number;
  task_type_code: string;
  task_type_name: string;
  minutes: number;
  status: TaskStatus;
  status_name: string;
  rush: boolean;
  auto: boolean;
  note: string;
  assigned_to: number | null;
  assigned_to_name: string;
  booking_no: string;
  started_at: string | null;
  done_at: string | null;
  done_by_name: string;
  inspected_at: string | null;
  inspected_by_name: string;
  inspection_note: string;
  guest_name: string;
  actions: ("start" | "done" | "inspect" | "skip" | "assign")[];
};

export type TicketRow = {
  id: number;
  ticket_no: string;
  property: number;
  property_name: string;
  room: number | null;
  room_no: string;
  location: string;
  reason: number;
  reason_name: string;
  description: string;
  source: "STAFF" | "GUEST";
  source_name: string;
  booking: number | null;
  booking_no: string;
  guest_name: string;
  priority: "LOW" | "NORMAL" | "HIGH" | "URGENT";
  priority_name: string;
  blocks_room: boolean;
  block_from: string | null;
  block_to: string | null;
  status: "OPEN" | "IN_PROGRESS" | "RESOLVED" | "CANCELLED";
  status_name: string;
  assigned_to_name: string;
  reported_by_name: string;
  created_at: string;
  resolved_at: string | null;
  resolved_by_name: string;
  resolution_note: string;
  cost: string;
  actions: ("progress" | "resolve" | "cancel" | "extend")[];
  warnings?: string[];
};

export type LinenRow = {
  id: number;
  date: string;
  item: number;
  item_name: string;
  unit: string;
  kind: string;
  kind_name: string;
  quantity: number;
  room: number | null;
  room_no: string;
  note: string;
  recorded_by_name: string;
};

export type LinenSummary = {
  date_from: string;
  date_to: string;
  items: { item: number; name: string; kind: string; unit: string; issued: number; soiled: number; returned: number; discarded: number; received: number; at_laundry: number | null }[];
};

export type LostRow = {
  id: number;
  ref_no: string;
  property_name: string;
  found_on: string;
  found_by_name: string;
  room: number | null;
  room_no: string;
  location: string;
  booking: number | null;
  booking_no: string;
  guest_name: string;
  guest_mobile: string;
  category: string;
  category_name: string;
  description: string;
  is_valuable: boolean;
  stored_at: string;
  keep_until: string | null;
  overdue: boolean;
  status: "HELD" | "RETURNED" | "HANDED_OVER" | "DISPOSED";
  status_name: string;
  returned_to: string;
  closed_at: string | null;
  closed_by_name: string;
  closed_note: string;
  actions: ("return" | "dispose")[];
};

export type RoomDetail = StatusFields & {
  id: number;
  room_no: string;
  category: string;
  property: number;
  property_name: string;
  beds: number;
  guest: Tile["guest"];
  log: { at: string; from: string; to: string; reason: string; by: string }[];
  tasks: TaskRow[];
  tickets: TicketRow[];
  recent_guests: { booking: number; booking_no: string; guest_name: string; check_out: string }[];
  rights: Rights;
};

/** Short labels for the status chips on the board. */
export const STATUS_SHORT: Record<string, string> = {
  VI: "Ready",
  VC: "Clean",
  VD: "Dirty",
  OCC: "Occupied",
  OOO: "Out of order",
  BLK: "Blocked",
  RES: "Reserved",
};

export const TASK_TONE: Record<TaskStatus, "neutral" | "blue" | "green" | "amber" | "red"> = {
  PENDING: "neutral",
  IN_PROGRESS: "blue",
  DONE: "amber",
  PASSED: "green",
  FAILED: "red",
  SKIPPED: "neutral",
};

export const TICKET_TONE: Record<TicketRow["status"], "neutral" | "blue" | "green" | "amber" | "red"> = {
  OPEN: "red",
  IN_PROGRESS: "amber",
  RESOLVED: "green",
  CANCELLED: "neutral",
};

export const PRIORITY_TONE: Record<TicketRow["priority"], "neutral" | "blue" | "amber" | "red"> = {
  LOW: "neutral",
  NORMAL: "blue",
  HIGH: "amber",
  URGENT: "red",
};

export const fmtTime = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" }) : "";
