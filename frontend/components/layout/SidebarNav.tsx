"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { isNavItemActive, NAV_ITEMS } from "@/lib/navigation";

const baseLinkClass =
  "block shrink-0 whitespace-nowrap rounded-md px-3 py-1.5 text-sm transition-colors";
const activeLinkClass = "bg-stone-200/70 font-medium text-stone-900";
const inactiveLinkClass = "text-stone-600 hover:bg-stone-100 hover:text-stone-900";

/** Navigation links with the current page highlighted. */
export function SidebarNav() {
  const pathname = usePathname();

  return (
    <NavList
      renderLink={(item) => {
        const active = isNavItemActive(item, pathname);
        return (
          <Link
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={`${baseLinkClass} ${active ? activeLinkClass : inactiveLinkClass}`}
          >
            {item.label}
          </Link>
        );
      }}
    />
  );
}

/** Same links without highlighting; shown while the current path is unknown. */
export function SidebarNavFallback() {
  return (
    <NavList
      renderLink={(item) => (
        <Link href={item.href} className={`${baseLinkClass} ${inactiveLinkClass}`}>
          {item.label}
        </Link>
      )}
    />
  );
}

function NavList({
  renderLink,
}: {
  renderLink: (item: (typeof NAV_ITEMS)[number]) => React.ReactNode;
}) {
  return (
    <nav aria-label="Main">
      <ul className="flex gap-1 overflow-x-auto md:flex-col md:overflow-visible">
        {NAV_ITEMS.map((item) => (
          <li key={item.href}>{renderLink(item)}</li>
        ))}
      </ul>
    </nav>
  );
}
