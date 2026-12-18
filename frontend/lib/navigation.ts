export interface NavItem {
  label: string;
  href: string;
}

export const NAV_ITEMS: readonly NavItem[] = [
  { label: "Dashboard", href: "/" },
  { label: "My Courses", href: "/courses" },
  { label: "Assignments", href: "/assignments" },
  { label: "Resources", href: "/resources" },
  { label: "Academic Progress", href: "/progress" },
  { label: "Settings", href: "/settings" },
];

/** True when `pathname` is the nav item's page or one of its sub-pages. */
export function isNavItemActive(item: NavItem, pathname: string): boolean {
  if (item.href === "/") {
    return pathname === "/";
  }
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}
