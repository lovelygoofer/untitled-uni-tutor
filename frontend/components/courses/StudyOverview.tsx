import { EmptyState } from "@/components/ui/EmptyState";
import { Panel } from "@/components/ui/Panel";

export function StudyOverview() {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Upcoming deadlines" icon="calendar">
        <EmptyState
          title="Schedule not available yet"
          description="Personal deadlines will appear when scheduling records can be loaded. Official dates remain separate."
        />
      </Panel>
      <Panel title="Study progress" icon="progress">
        <EmptyState
          title="Progress not available yet"
          description="Completion records are not connected. No progress percentage can be calculated yet."
        />
      </Panel>
    </div>
  );
}
