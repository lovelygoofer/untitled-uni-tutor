"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { Icon } from "@/components/ui/Icon";
import { isNavItemActive, NAV_ITEMS, type NavItem } from "@/lib/navigation";

const baseLinkClass =
  "flex items-center justify-center gap-1.5 rounded-lg border-mark px-0.5 py-2 text-2xs whitespace-nowrap transition-colors sm:gap-2 sm:text-sm lg:justify-start lg:rounded-l-none lg:border-l-[3px] lg:px-3";
const activeLinkClass = "bg-board-raised font-semibold text-white max-lg:border-b-[3px]";
const inactiveLinkClass =
  "text-chalk-muted hover:bg-board-raised hover:text-chalk max-lg:border-b-[3px] max-lg:border-transparent lg:border-transparent";

function NavLink({ item, active }: { item: NavItem; active: boolean }) {
  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      className={`${baseLinkClass} ${active ? activeLinkClass : inactiveLinkClass}`}
    >
      <Icon name={item.icon} className={`size-4 shrink-0 ${active ? "text-mark" : ""}`} />
      {item.shortLabel ? (
        <>
          <span className="lg:hidden">{item.shortLabel}</span>
          <span className="hidden lg:inline">{item.label}</span>
        </>
      ) : (
        item.label
      )}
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
      <ul className="grid grid-cols-3 gap-1 md:grid-cols-6 lg:grid-cols-1">
        {NAV_ITEMS.map((item) => (
          <li key={item.href}>
            <NavLink item={item} active={isActive(item)} />
          </li>
        ))}
      </ul>
    </nav>
  );
}
