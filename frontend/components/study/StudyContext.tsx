"use client";

import { createContext, useContext } from "react";

/** The course whose workspace is open, and whether its AI tasks are usable. */
export interface StudyContextValue {
  courseId: string;
  /** Why summaries cannot run right now (from `GET /api/ai/status`), or null. */
  summaryNotice: string | null;
}

export const StudyContext = createContext<StudyContextValue | null>(null);

export function useStudyContext() {
  return useContext(StudyContext);
}
