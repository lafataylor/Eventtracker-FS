// Account-detail modes for the Edit details editor.
// 2026-12-13: list fields (genres, offerings) split Enforce into Add and
// Overwrite. Saved `enforce` rows stay overwrite so existing rules do not
// change meaning. Single-value fields keep Fallback or Overwrite; a second
// value does not fit there.

export type DetailMode = 'enforce' | 'fallback' | 'add';

export const LIST_DETAIL_FIELDS = ['genres', 'offering'] as const;

export function isListDetailField(fieldName: string): boolean {
  return (LIST_DETAIL_FIELDS as readonly string[]).includes(fieldName);
}

export function modesForField(fieldName: string): DetailMode[] {
  if (isListDetailField(fieldName)) {
    return ['fallback', 'add', 'enforce'];
  }
  return ['fallback', 'enforce'];
}

export function modeLabel(mode: string, fieldName?: string): string {
  if (mode === 'fallback') return 'Fallback';
  if (mode === 'add') return 'Add';
  // Stored `enforce` is today's overwrite behavior. List fields show it as
  // Overwrite; single-value fields also show Overwrite so the editor never
  // offers a mode that always overwrites under the old Enforce name.
  if (mode === 'enforce') return 'Overwrite';
  return mode;
}

export function coerceModeForField(mode: string, fieldName: string): DetailMode {
  if (mode === 'add' && !isListDetailField(fieldName)) {
    return 'enforce';
  }
  if (mode === 'fallback' || mode === 'add' || mode === 'enforce') {
    return mode;
  }
  return 'fallback';
}
