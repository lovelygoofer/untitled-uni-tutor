import { SystemStatus } from "@/components/system/SystemStatus";
import { EmptyState } from "@/components/ui/EmptyState";
import { PageHeader } from "@/components/ui/PageHeader";
import { Panel } from "@/components/ui/Panel";

export default function DashboardPage() {
  return (
    <>
      <PageHeader
        title="Dashboard"
        description="An overview of your courses, upcoming work and progress. It fills in as you import courses."
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="space-y-6">
          <Panel title="Courses" icon="courses" headingId="courses-heading">
            <EmptyState
              icon="courses"
              title="No courses yet"
              description="Your workspace is ready. Importing a course from MIT OpenCourseWare is the next feature being built; imported courses will be listed here."
            />
          </Panel>
          <Panel title="Upcoming deadlines" icon="calendar" headingId="deadlines-heading">
            <EmptyState
              icon="calendar"
              title="Nothing scheduled"
              description="Deadlines from your courses and your personal schedule will appear here."
            />
          </Panel>
        </div>
        <aside>
          <SystemStatus />
        </aside>
      </div>
    </>
  );
}
