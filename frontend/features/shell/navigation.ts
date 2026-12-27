import { Building2, LayoutDashboard, type LucideIcon } from "lucide-react";

export interface NavigationItem {
  label: string;
  path: string;
  icon: LucideIcon;
  /** Shown if the person has any of these. Empty means everyone. */
  anyOf: string[];
  pharmacyOnly?: boolean;
}

export const NAVIGATION: NavigationItem[] = [
  { label: "Overview", path: "dashboard", icon: LayoutDashboard, anyOf: [] },
  { label: "Business and staff", path: "settings", icon: Building2, anyOf: [] },
];
