/**
 * Alias textarea + Places suggestion chip helpers for New city / Edit aliases
 * (city expansion Phase 2). Pure functions so bulk Accept can be unit-tested
 * without mounting the dialog.
 */

/** Split aliases from newlines / commas / semicolons; drop empties; first wins. */
export function parseAliasLines(raw: string): string[] {
  const parts = raw
    .split(/[\n,;]+/)
    .map((p) => p.trim())
    .filter(Boolean);
  const seen = new Set<string>();
  const out: string[] = [];
  for (const part of parts) {
    const key = part.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(part);
  }
  return out;
}

/** Join aliases one-per-line for the textarea. */
export function formatAliasLines(aliases: readonly string[]): string {
  return parseAliasLines(aliases.join('\n')).join('\n');
}

/** Case-insensitive keys already present in the aliases textarea. */
export function aliasKeySet(raw: string): Set<string> {
  return new Set(parseAliasLines(raw).map((a) => a.toLowerCase()));
}

/** Append one alias if not already present (case-insensitive). */
export function mergeAliasLine(current: string, addition: string): string {
  return mergeAliasLines(current, [addition]);
}

/** Append many aliases; skip empties and case-insensitive dupes. */
export function mergeAliasLines(
  current: string,
  additions: readonly string[]
): string {
  const existing = parseAliasLines(current);
  const seen = new Set(existing.map((a) => a.toLowerCase()));
  const next = existing.slice();
  for (const raw of additions) {
    const addition = String(raw || '').trim();
    if (!addition) continue;
    const key = addition.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    next.push(addition);
  }
  return next.join('\n');
}

/** Toggle a suggestion in the multi-select set (by lowercased key). */
export function toggleSuggestionSelection(
  selectedKeys: ReadonlySet<string>,
  suggestion: string
): Set<string> {
  const key = suggestion.trim().toLowerCase();
  const next = new Set(selectedKeys);
  if (!key) return next;
  if (next.has(key)) next.delete(key);
  else next.add(key);
  return next;
}

/**
 * Accept all Places suggestions into the aliases textarea.
 * Skips names already accepted. Returns the new textarea value.
 */
export function acceptAllSuggestions(
  aliasesText: string,
  suggestions: readonly string[]
): string {
  return mergeAliasLines(aliasesText, suggestions);
}

/**
 * Accept only the currently selected suggestions (match by lowercased key).
 * Skips names already in the textarea.
 */
export function acceptSelectedSuggestions(
  aliasesText: string,
  suggestions: readonly string[],
  selectedKeys: ReadonlySet<string>
): string {
  if (!selectedKeys.size) return aliasesText;
  const chosen = suggestions.filter((s) =>
    selectedKeys.has(s.trim().toLowerCase())
  );
  return mergeAliasLines(aliasesText, chosen);
}

/**
 * Suggestions still available to Accept (not already in the aliases text).
 */
export function pendingSuggestions(
  aliasesText: string,
  suggestions: readonly string[]
): string[] {
  const used = aliasKeySet(aliasesText);
  return suggestions.filter((s) => {
    const key = s.trim().toLowerCase();
    return Boolean(key) && !used.has(key);
  });
}
