import Link from "next/link";
import { Suspense } from "react";

import { SidebarNav, SidebarNavFallback } from "@/components/layout/SidebarNav";
import { APP_NAME } from "@/lib/config";

/**
 * Page frame: a persistent sidebar on wide screens, a top bar on narrow ones,
 * and the main content area.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside className="border-b border-stone-200 bg-white md:sticky md:top-0 md:h-screen md:w-60 md:shrink-0 md:border-r md:border-b-0">
        <div className="flex flex-col gap-3 px-4 py-3 md:gap-6 md:py-6">
          <Link href="/" className="font-serif text-lg leading-tight text-stone-900">
            {APP_NAME}
          </Link>
          {/* usePathname may suspend on pages with dynamic segments (Cache Components). */}
          <Suspense fallback={<SidebarNavFallback />}>
            <SidebarNav />
          </Suspense>
        </div>
      </aside>
      <main className="flex-1">
        <div className="mx-auto w-full max-w-5xl px-4 py-8 md:px-10 md:py-10">{children}</div>
      </main>
    </div>
  );
}
