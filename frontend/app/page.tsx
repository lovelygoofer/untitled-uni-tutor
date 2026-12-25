import Link from "next/link";

import { CourseLibrary } from "@/components/courses/CourseLibrary";
import { StudyOverview } from "@/components/courses/StudyOverview";
import { SystemStatus } from "@/components/system/SystemStatus";
import { buttonClass } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { Panel } from "@/components/ui/Panel";

export default function DashboardPage() {
  return (
    <>
      <PageHeader
        title="Dashboard"
        description="What is due, what you are studying, and how far you have come."
        action={
          <Link href="/courses/import" className={buttonClass("secondary", "md")}>
            <Icon name="plus" />
            Import a course
          </Link>
        }
      />
      <StudyOverview
        view="dashboard"
        library={
          <Panel
            title="Courses"
            icon="courses"
            action={
              <Link href="/courses" className="link text-xs">
                Open the library
              </Link>
            }
          >
            <CourseLibrary showImports={false} />
          </Panel>
        }
        status={<SystemStatus />}
      />
    </>
  );
}
