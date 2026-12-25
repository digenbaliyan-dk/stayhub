export type RoomsTonight = { name: string; total: number; sold: number; out_of_order: number };
export type House = { id: number; name: string; cluster: string; rooms: number; occupancy: number; revenue: number };
export type Night = { date: string; revenue: number; occupancy: number };
export type Source = { name: string; type: string; value: number; commission: number };
export type WeekDay = { date: string; arrivals: number; departures: number };
export type Arrival = { id: number; guest: string; city: string; vip: boolean; people: number; nights: number; arrived: boolean };

export type Summary = {
  scope: string;
  kpis: Record<string, number>;
  trend: Night[];
  occupancy_by_cluster: { cluster: string; occupancy: number; properties: number }[];
  houses: House[];
  rooms_tonight: RoomsTonight[];
  channel_mix: Source[];
  week: WeekDay[];
  arriving: Arrival[] | null;
};

const date = (d: string) => new Date(`${d}T00:00`);
export const shortDay = (d: string) => date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
export const longDay = (d: string) => date(d).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
export const weekday = (d: string) => date(d).toLocaleDateString("en-IN", { weekday: "short" });
/** 0 = Monday … 6 = Sunday */
export const weekdayNo = (d: string) => (date(d).getDay() + 6) % 7;
export const plural = (n: number, one: string, many = `${one}s`) => `${Math.round(n).toLocaleString("en-IN")} ${n === 1 ? one : many}`;
