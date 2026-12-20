import Link from "next/link";

import { CourseLibrary } from "@/components/courses/CourseLibrary";
import { StudyOverview } from "@/components/courses/StudyOverview";
import { SystemStatus } from "@/components/system/SystemStatus";
import { PageHeader } from "@/components/ui/PageHeader";
import { Panel } from "@/components/ui/Panel";

export default function DashboardPage() {
  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Your local study workspace, upcoming work and progress."
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="space-y-6">
          <Panel
            title="Courses"
            icon="courses"
            action={
              <span className="flex gap-3 text-sm">
                <Link href="/courses/import" className="text-stone-600 underline">
                  Import a course
                </Link>
                <Link href="/courses" className="text-stone-600 underline">
                  My Courses
                </Link>
              </span>
            }
          >
            <CourseLibrary showImports={false} />
          </Panel>
          <StudyOverview />
        </div>
        <aside>
          <SystemStatus />
        </aside>
      </div>
    </>
  );
}
