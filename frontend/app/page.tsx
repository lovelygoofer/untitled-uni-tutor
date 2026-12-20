import { DashboardPanels } from "@/components/courses/DashboardPanels";
import { SystemStatus } from "@/components/system/SystemStatus";
import { PageHeader } from "@/components/ui/PageHeader";

export default function DashboardPage() {
  return (
    <>
      <PageHeader
        title="Dashboard"
        description="An overview of your courses, upcoming work and progress. It fills in as you import courses and set deadlines."
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="space-y-6">
          <DashboardPanels />
        </div>
        <aside>
          <SystemStatus />
        </aside>
      </div>
    </>
  );
}
