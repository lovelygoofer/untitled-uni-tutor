// Keep unadded writing separate from server attempts; never submit it implicitly.
export function canSubmitAttempt(draft, typed) {
  return Boolean(draft?.files.length && !typed.trim());
}

export function writingKey(assignmentId) {
  return "uni-tutor:unadded-answer:" + assignmentId;
}

export function readWriting(storage, assignmentId) {
  return storage.getItem(writingKey(assignmentId)) ?? "";
}

export function saveWriting(storage, assignmentId, text) {
  if (text) storage.setItem(writingKey(assignmentId), text);
  else storage.removeItem(writingKey(assignmentId));
}

export async function submitLoadedAttempt(draft, typed, submit, refresh) {
  if (!canSubmitAttempt(draft, typed)) throw new Error("Add or discard your unadded answer first.");
  const saved = await submit(draft.id);
  await refresh();
  return saved;
}
