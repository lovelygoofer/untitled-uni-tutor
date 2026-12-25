/**
 * Why a selection of files cannot be uploaded, or null (#49). Checked before any file
 * is read or Base64-encoded. Without limits (not loaded) only the backend decides.
 */
export function uploadProblem(files, limits, attached = 0) {
  if (!limits) return null;
  const large = files.filter((file) => file.size > limits.max_file_bytes);
  if (large.length)
    return (
      `Too large to upload: ${large.map((file) => file.name).join(", ")}. ` +
      `The limit is ${limits.max_file_size_text} per file. Nothing was added.`
    );
  if (attached + files.length > limits.max_files_per_submission)
    return (
      `An attempt can hold ${limits.max_files_per_submission} files and has ${attached}. ` +
      "Nothing was added."
    );
  return null;
}

export function uploadLimitText(limits) {
  return limits
    ? `Up to ${limits.max_file_size_text} per file and ${limits.max_files_per_submission} files per attempt.`
    : "Upload limits could not be loaded; files that are too large are refused when uploaded.";
}
