import type { IconName } from "@/components/ui/Icon";

export interface NavItem {
  label: string;
  /** Shown where the navigation is a compact bar, so every item fits without scrolling. */
  shortLabel?: string;
  href: string;
  icon: IconName;
}

export const NAV_ITEMS: readonly NavItem[] = [
  { label: "Dashboard", href: "/", icon: "dashboard" },
  { label: "My Courses", shortLabel: "Courses", href: "/courses", icon: "courses" },
  { label: "Assignments", href: "/assignments", icon: "assignments" },
  { label: "Resources", href: "/resources", icon: "resources" },
  { label: "Academic Progress", shortLabel: "Progress", href: "/progress", icon: "progress" },
  { label: "Settings", href: "/settings", icon: "settings" },
];

/** True when `pathname` is the nav item's page or one of its sub-pages. */
export function isNavItemActive(item: NavItem, pathname: string): boolean {
  if (item.href === "/") {
    return pathname === "/";
  }
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}
