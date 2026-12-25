import Link from "next/link";
import { Suspense } from "react";

import { UpdateBanner } from "@/components/desktop/UpdateBanner";
import { ConnectivityIndicator } from "@/components/layout/Connectivity";
import { SidebarNav, SidebarNavFallback } from "@/components/layout/SidebarNav";
import { APP_NAME } from "@/lib/config";

/**
 * Page frame: the "board" with the navigation beside the page on wide screens and
 * above it on narrow ones, and the main content area.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col lg:flex-row">
      <aside className="bg-board text-chalk [--focus:var(--color-mark)] lg:sticky lg:top-0 lg:h-screen lg:w-60 lg:shrink-0 lg:overflow-y-auto">
        <div className="flex min-h-full flex-wrap items-center gap-x-4 gap-y-3 px-4 py-3 lg:flex-col lg:flex-nowrap lg:items-stretch lg:gap-7 lg:px-3 lg:py-6">
          <Link
            href="/"
            className="flex min-w-0 flex-1 items-center gap-2.5 rounded-lg lg:flex-none lg:px-2"
          >
            <span
              aria-hidden="true"
              className="grid size-8 shrink-0 place-items-center border-b-[3px] border-mark font-serif text-2xl leading-none"
            >
              U
            </span>
            <span className="font-serif text-lg leading-tight">{APP_NAME}</span>
          </Link>
          <div className="order-last w-full lg:order-none">
            {/* usePathname may suspend on pages with dynamic segments (Cache Components). */}
            <Suspense fallback={<SidebarNavFallback />}>
              <SidebarNav />
            </Suspense>
          </div>
          <div className="space-y-2 lg:mt-auto lg:px-2">
            <ConnectivityIndicator />
            <p className="hidden text-2xs text-chalk-muted lg:block">
              Runs locally. Your courses and records stay on this computer.
            </p>
          </div>
        </div>
      </aside>
      <main className="min-w-0 flex-1">
        <div className="mx-auto w-full max-w-6xl px-4 py-7 sm:px-8 lg:py-10">
          <UpdateBanner />
          {children}
        </div>
      </main>
    </div>
  );
}
