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

export function initializeWriting(storage, assignmentId) {
  try {
    return { text: readWriting(storage(), assignmentId), initialized: true, error: null };
  } catch (error) {
    return { text: "", initialized: false, error: String(error) };
  }
}

export function writeEditor(storage, assignmentId, previous, text) {
  try {
    saveWriting(storage(), assignmentId, text);
    return { text, initialized: true, error: null };
  } catch (error) {
    return { ...previous, text, error: String(error) };
  }
}

export function pollDelay(pending, busy, failed) {
  return pending && !busy ? (failed ? 5000 : 1500) : null;
}

export async function discardAndReload(id, discard, reload) {
  await discard(id);
  return reload();
}
