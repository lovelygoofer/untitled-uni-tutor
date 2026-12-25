export interface UploadLimits {
  max_file_bytes: number;
  max_file_size_text: string;
  max_files_per_submission: number;
}
export function uploadProblem(
  files: readonly { name: string; size: number }[],
  limits: UploadLimits | null,
  attached?: number,
): string | null;
export function uploadLimitText(limits: UploadLimits | null): string;
