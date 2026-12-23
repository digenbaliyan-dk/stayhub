/** Shapes returned by /api/guests/ and /api/bookings/guest_lookup/. */

import type { BookingRow } from "./bookings";

export type GuestRow = {
  id: number;
  full_name: string;
  mobile: string;
  city: string;
  designation: string;
  is_vip: boolean;
  top_spender: boolean;
  is_blocked: boolean;
  stays: number;
  nights: number;
  spend: number | string;
  last_stay: string | null;
  in_house: boolean;
  places: string[];
};

export type GuestSummary = { guests: number; stayed: number; repeat: number; vip: number; blocked: number; vip_spend: number | string };

type Opt = { id: number; name: string };

export type GuestDetail = Omit<GuestRow, "places"> & {
  email: string;
  address: string;
  nationality: number | null;
  nationality_name: string;
  id_proof_type: number | null;
  id_proof_type_name: string;
  id_proof_no: string;
  staff_note: string;
  block: { reason: string; note: string; at: string | null; by: string; other_name: string } | null;
  bookings_count: number;
  bookings: BookingRow[];
  same_number: { id: number; full_name: string; is_blocked: boolean }[];
  log: { id: number; action: string; text: string; at: string; by: string }[];
  id_proof_types: Opt[];
  nationalities: Opt[];
  block_reasons: Opt[];
  actions: ("edit" | "vip" | "block" | "unblock" | "book")[];
};

export type Lookup = {
  guests: { id: number; full_name: string; email: string; city: string; designation: string; stays: number; is_vip: boolean; staff_note: string; is_blocked: boolean }[];
  blocked: string;
  may_allow: boolean;
};
