import { Badge } from "@/components/ui/badge";

/** Blocked, VIP, big spender, regular, in house. */
export function GuestTags({ g }: { g: { is_blocked: boolean; is_vip: boolean; top_spender: boolean; stays: number; in_house: boolean } }) {
  return (
    <span className="inline-flex flex-wrap gap-1">
      {g.is_blocked && <Badge tone="red">Blocked</Badge>}
      {g.is_vip && <Badge tone="amber">VIP</Badge>}
      {!g.is_vip && g.top_spender && <Badge tone="amber">High spender</Badge>}
      {g.stays > 1 && <Badge tone="blue">Repeat</Badge>}
      {g.in_house && <Badge tone="green">In house</Badge>}
    </span>
  );
}
