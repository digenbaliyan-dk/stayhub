import {
  BadgeCheck, BarChart3, Building2, CalendarCheck, ConciergeBell, Database, Globe, Hotel, IndianRupee, Landmark,
  LayoutDashboard, MessageSquareHeart, Moon, ReceiptIndianRupee, Settings, ShieldCheck, SprayCan, UsersRound,
  Utensils, type LucideIcon,
} from "lucide-react";

/** Menu icons by the name stored in the Module master. */
const ICONS: Record<string, LucideIcon> = {
  "layout-dashboard": LayoutDashboard,
  "badge-check": BadgeCheck,
  "calendar-check": CalendarCheck,
  landmark: Landmark,
  "concierge-bell": ConciergeBell,
  "spray-can": SprayCan,
  utensils: Utensils,
  moon: Moon,
  "indian-rupee": IndianRupee,
  globe: Globe,
  "users-round": UsersRound,
  "message-square-heart": MessageSquareHeart,
  "bar-chart-3": BarChart3,
  "receipt-indian-rupee": ReceiptIndianRupee,
  hotel: Hotel,
  database: Database,
  "shield-check": ShieldCheck,
  settings: Settings,
};

export function Icon({ name, className }: { name: string; className?: string }) {
  const C = ICONS[name] ?? Building2;
  return <C className={className} strokeWidth={1.8} aria-hidden />;
}
