import {
  Pill,
  BadgeCheck,
  Calculator,
  Wallet,
  Boxes,
  Building2,
  LayoutDashboard,
  Lightbulb,
  MessageCircleQuestion,
  ReceiptText,
  ScanBarcode,
  Tag,
  Truck,
  Users,
  type LucideIcon,
} from "lucide-react";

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
  { label: "Insights", path: "insights", icon: Lightbulb, anyOf: ["insights.view"] },
  {
    label: "Ask the analyst",
    path: "analyst",
    icon: MessageCircleQuestion,
    anyOf: ["analyst.ask"],
  },
  { label: "Till", path: "till", icon: ScanBarcode, anyOf: ["sales.create"] },
  { label: "Sales", path: "sales", icon: ReceiptText, anyOf: ["sales.create", "sales.view"] },
  { label: "Customers", path: "customers", icon: Users, anyOf: ["customers.view"] },
  { label: "Products", path: "products", icon: Tag, anyOf: ["products.view"] },
  { label: "Stock", path: "stock", icon: Boxes, anyOf: ["stock.view"] },
  { label: "Purchasing", path: "purchasing", icon: Truck, anyOf: ["purchasing.view"] },
  {
    label: "Pharmacy",
    path: "pharmacy",
    icon: Pill,
    anyOf: ["pharmacy.view", "pharmacy.manage"],
    pharmacyOnly: true,
  },
  { label: "Expenses", path: "expenses", icon: Wallet, anyOf: ["expenses.create"] },
  { label: "Accounts", path: "accounting", icon: Calculator, anyOf: ["accounting.view"] },
  { label: "Staff records", path: "staff", icon: BadgeCheck, anyOf: ["employees.view"] },
  { label: "Business and staff", path: "settings", icon: Building2, anyOf: [] },
];
