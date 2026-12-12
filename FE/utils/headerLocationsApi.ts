// /event/locations/ returns a bare JSON array, not { data: [...] }.
// 2026-12-11: reading only json.data left the city header with today's
// event cities, so a local Mexico City page hid the switcher chevron.

export function locationsFromApiPayload(json: unknown): string[] {
  const rows = Array.isArray(json)
    ? json
    : json && typeof json === 'object' && Array.isArray((json as { data?: unknown }).data)
      ? ((json as { data: unknown[] }).data)
      : [];
  return rows.filter((row): row is string => typeof row === 'string' && row.trim() !== '');
}
