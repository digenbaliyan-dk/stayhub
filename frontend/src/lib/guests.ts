/** Shapes returned by /api/guests/ and /api/bookings/guest_lookup/. */

import type { BookingRow } from "./bookings";

export type GuestRow = {
  id: number;
  full_name: string;
  mobile: string;
  city: string;
  designation: string;
  is_vip: boolean;
  /** VIP because of what they spent, without a mark. */
  vip_by_spend: boolean;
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
  photos: { id: number; at: string; by: string }[];
  photos_most: number;
  actions: ("edit" | "vip" | "block" | "unblock" | "book")[];
};

export type Lookup = {
  guests: { id: number; full_name: string; email: string; city: string; designation: string; stays: number; is_vip: boolean; staff_note: string; is_blocked: boolean }[];
  blocked: string;
  may_allow: boolean;
};

/** Particulars of one foreign guest, for the report to the FRRO. Dates are "" or YYYY-MM-DD in the dialog. */
export type FormC = {
  id: number;
  booking: number;
  full_name: string;
  sex: string;
  date_of_birth: string | null;
  nationality: string;
  home_address: string;
  phone_india: string;
  email: string;
  passport_no: string;
  passport_place: string;
  passport_issued: string | null;
  passport_expires: string | null;
  visa_no: string;
  visa_type: string;
  visa_place: string;
  visa_issued: string | null;
  visa_expires: string | null;
  arrived_india: string | null;
  arrived_from: string;
  previous_stay: string;
  purpose: string;
  next_destination: string;
  remarks: string;
  frro_ref: string;
  sent_at: string | null;
  departure_sent_at: string | null;
  due: string | null;
  late: boolean;
};

/** On a booking; null when the user may not see passport details. */
export type FormCSummary = { foreign: boolean; can_add: boolean; due: string | null; forms: FormC[] } | null;
