"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { Icon } from "@/components/ui/Icon";
import { isNavItemActive, NAV_ITEMS, type NavItem } from "@/lib/navigation";

const baseLinkClass =
  "group flex shrink-0 items-center gap-2.5 whitespace-nowrap rounded-lg px-3 py-2 text-sm transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-900";
const activeLinkClass = "bg-stone-900 font-medium text-white shadow-sm";
const inactiveLinkClass = "text-stone-600 hover:bg-stone-100 hover:text-stone-900";

function NavLink({ item, active }: { item: NavItem; active: boolean }) {
  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      className={`${baseLinkClass} ${active ? activeLinkClass : inactiveLinkClass}`}
    >
      <Icon
        name={item.icon}
        className={`size-4 shrink-0 ${active ? "text-white" : "text-stone-400 group-hover:text-stone-600"}`}
      />
      {item.label}
    </Link>
  );
}

/** Navigation links with the current page highlighted. */
export function SidebarNav() {
  const pathname = usePathname();
  return <NavList isActive={(item) => isNavItemActive(item, pathname)} />;
}

/** Same links without highlighting; shown while the current path is unknown. */
export function SidebarNavFallback() {
  return <NavList isActive={() => false} />;
}

function NavList({ isActive }: { isActive: (item: NavItem) => boolean }) {
  return (
    <nav aria-label="Main">
      <ul className="-mx-1 flex gap-1 overflow-x-auto px-1 pb-1 md:mx-0 md:flex-col md:overflow-visible md:px-0 md:pb-0">
        {NAV_ITEMS.map((item) => (
          <li key={item.href}>
            <NavLink item={item} active={isActive(item)} />
          </li>
        ))}
      </ul>
    </nav>
  );
}
