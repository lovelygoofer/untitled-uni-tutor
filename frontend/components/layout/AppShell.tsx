import Link from "next/link";
import { Suspense } from "react";

import { UpdateBanner } from "@/components/desktop/UpdateBanner";
import { ConnectivityIndicator } from "@/components/layout/Connectivity";
import { SidebarNav, SidebarNavFallback } from "@/components/layout/SidebarNav";
import { APP_NAME } from "@/lib/config";

/**
 * Page frame: a persistent sidebar on wide screens, a top bar on narrow ones,
 * and the main content area.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside className="border-b border-stone-200 bg-white/80 backdrop-blur md:sticky md:top-0 md:h-screen md:w-64 md:shrink-0 md:border-r md:border-b-0">
        <div className="flex h-full flex-col gap-3 px-4 py-3 md:gap-8 md:px-4 md:py-6">
          <Link
            href="/"
            className="flex items-center gap-2.5 rounded-lg px-1 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-900"
          >
            <span
              aria-hidden="true"
              className="grid size-8 shrink-0 place-items-center rounded-lg bg-stone-900 font-serif text-lg text-stone-50 shadow-sm"
            >
              U
            </span>
            <span className="font-serif text-lg leading-tight text-stone-900">{APP_NAME}</span>
          </Link>
          {/* usePathname may suspend on pages with dynamic segments (Cache Components). */}
          <Suspense fallback={<SidebarNavFallback />}>
            <SidebarNav />
          </Suspense>
          <div className="space-y-2 md:mt-auto">
            <ConnectivityIndicator />
            <p className="hidden px-1 text-xs leading-relaxed text-stone-400 md:block">
              Runs locally. Your courses and records stay on this computer.
            </p>
          </div>
        </div>
      </aside>
      <main className="min-w-0 flex-1">
        <div className="w-full max-w-6xl px-4 py-8 md:px-10 md:py-12">
          <UpdateBanner />
          {children}
        </div>
      </main>
    </div>
  );
}
