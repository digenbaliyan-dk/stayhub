import type { FormInfo } from "@/components/masters/form";

export type Say = (text: string, bad?: boolean) => void;
export type Access = "FULL" | "VIEW" | "NONE";
export const ACCESS: Record<Access, string> = { FULL: "Full", VIEW: "View only", NONE: "No access" };

export type LogRow = { id: number; at: string; who: string; area: string; text: string; changes: { field: string; old: string; new: string }[] };
export type Overview = {
  users: number; signed_in_today: number; clusters: number; houses: number; houses_open: number;
  roles: { name: string; level: number; users: number }[];
  todo: { text: string; go: string; live: boolean }[]; activity: LogRow[];
};
export type ClusterRow = {
  id: number; name: string; code: string; group_by: "location" | "manager"; rooms: number;
  properties: { id: number; name: string; rooms: number }[]; managers: { id: number; name: string; mobile: string }[];
};
export type Clusters = { clusters: ClusterRow[]; people: { id: number; name: string; now: string }[]; parents: { id: number; name: string }[] };
export type House = { id: number; name: string; cluster: string; rooms: number; managers: string[]; open: boolean; coming: number };
export type Rights = {
  roles: { id: number; code: string; name: string; level: number; n: number }[]; modules: { id: number; code: string; name: string }[];
  rights: { role: number; module: number; access: Access }[];
};
export type Limits = {
  types: { id: number; code: string; name: string; by: "percent" | "amount" | "" }[]; roles: { id: number; code: string; name: string }[];
  limits: { role: number; type: number; limit: string | null }[];
};
export type Billing = {
  tax: { id: number; type: "room" | "food" | "other"; name: string; from: string; up_to: string | null; percent: string }[];
  profile: { legal_name: string; head_office_address: string; gstin: string; pan: string; invoice_footer: string }; own_gstin: number;
};
export type Policy = { min_length: number; expiry_days: number; lockout_tries: number; idle_timeout_minutes: number };
export type Rules = { values: Record<"night_audit_from" | "night_audit_cutoff" | "guest_vip_spend" | "public_web_address" | "feedback_message", string>; policy: Policy };
export type KeyState = "none" | "missing" | "found";
export type Connections = {
  channel_manager: string;
  gateways: { id: number; name: string; provider: string; mode: "central" | "property"; houses: number; key: string; key_state: KeyState; is_active: boolean }[];
  messages: { id: number; kind: string; name: string; provider: string; sender: string; key: string; key_state: KeyState }[];
};
export type { FormInfo };
