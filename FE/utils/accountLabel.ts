// Account labels shown in the signed-in menu (2026-12-11).
// localStorage.setItem turns a missing first/last name into the string
// "null", which the menu then printed as "null null". Ignore that.
// A saved username is the name the person just chose on Account and
// Settings, so the menu uses it when one exists.

export function cleanAccountLabel(value?: string | null): string {
  const text = (value || '').trim();
  if (!text || text === 'null' || text === 'undefined') return '';
  return text;
}

export function accountMenuName(
  username?: string | null,
  firstName?: string | null,
  lastName?: string | null
): string {
  const handle = cleanAccountLabel(username);
  if (handle) return handle;
  return [cleanAccountLabel(firstName), cleanAccountLabel(lastName)]
    .filter(Boolean)
    .join(' ');
}

export function accountMenuInitials(
  username?: string | null,
  firstName?: string | null,
  lastName?: string | null
): string {
  const handle = cleanAccountLabel(username);
  if (handle) return handle.slice(0, 2).toUpperCase();
  return (
    cleanAccountLabel(firstName).charAt(0) + cleanAccountLabel(lastName).charAt(0)
  ).toUpperCase();
}
