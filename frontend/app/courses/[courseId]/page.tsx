import { CourseWorkspace } from "@/components/courses/CourseWorkspace";

// No course detail endpoint exists on main yet. Do not treat a URL ID as a
// verified course or fabricate its identity.
export default function CoursePage() {
  return <CourseWorkspace />;
}
