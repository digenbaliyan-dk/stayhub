import { Badge } from "@/components/ui/badge";

/** Blocked, VIP (marked, or by what they spent), regular, in house. */
export function GuestTags({ g }: { g: { is_blocked: boolean; is_vip: boolean; vip_by_spend: boolean; stays: number; in_house: boolean } }) {
  return (
    <span className="inline-flex flex-wrap gap-1">
      {g.is_blocked && <Badge tone="red">Blocked</Badge>}
      {(g.is_vip || g.vip_by_spend) && <Badge tone="amber">VIP</Badge>}
      {g.stays > 1 && <Badge tone="blue">Repeat</Badge>}
      {g.in_house && <Badge tone="green">In house</Badge>}
    </span>
  );
}
