/**
 * Alias chip / suggestion helpers for New city / Edit city (Phases 2 + LAF-150).
 * Pure functions so bulk Select / Clear / remove can be unit-tested without
 * mounting the dialog.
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

/** Deduped alias list (chip model for LAF-150). */
export function normalizeAliasList(aliases: readonly string[]): string[] {
  return parseAliasLines(aliases.join('\n'));
}

/** Remove one alias by case-insensitive key; keep first-spell order. */
export function removeAlias(
  aliases: readonly string[],
  target: string
): string[] {
  const key = target.trim().toLowerCase();
  if (!key) return normalizeAliasList(aliases);
  return normalizeAliasList(aliases).filter((a) => a.toLowerCase() !== key);
}

/** All lowercased keys for Select all. */
export function selectAllAliasKeys(aliases: readonly string[]): Set<string> {
  return new Set(normalizeAliasList(aliases).map((a) => a.toLowerCase()));
}

/** Empty selection for Clear all (chips stay until removed). */
export function clearAliasSelection(): Set<string> {
  return new Set();
}

/**
 * Append a manually typed alias. Returns null when blank/duplicate so the
 * caller can show a quiet status instead of mutating.
 */
export function addManualAlias(
  aliases: readonly string[],
  addition: string
): string[] | null {
  const trimmed = addition.trim();
  if (!trimmed) return null;
  const key = trimmed.toLowerCase();
  const current = normalizeAliasList(aliases);
  if (current.some((a) => a.toLowerCase() === key)) return null;
  return [...current, trimmed];
}

/**
 * Aliases to persist from the chip UI: every chip still in the list.
 *
 * 2026-12-04 LAF-162: selection used to gate the PUT body, so Clear all /
 * deselect left grey chips on screen but dropped them on Save — looked like
 * Edit city changes never stuck. Selection is for bulk remove only; × and
 * Clear all (empty the list) change membership. Optional pendingAlias is
 * flushed so typing in Add alias… then Save still persists.
 */
export function aliasesForSave(
  aliases: readonly string[],
  selectedKeys?: ReadonlySet<string> | null,
  pendingAlias?: string | null
): string[] {
  void selectedKeys;
  const base = normalizeAliasList(aliases);
  const pending = String(pendingAlias || '').trim();
  if (!pending) return base;
  const key = pending.toLowerCase();
  if (base.some((a) => a.toLowerCase() === key)) return base;
  return [...base, pending];
}

/** Remove every selected chip (bulk delete). Empty selection → no change. */
export function removeSelectedAliases(
  aliases: readonly string[],
  selectedKeys: ReadonlySet<string>
): string[] {
  if (!selectedKeys.size) return normalizeAliasList(aliases);
  return normalizeAliasList(aliases).filter(
    (a) => !selectedKeys.has(a.toLowerCase())
  );
}
