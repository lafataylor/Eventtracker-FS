// List-card muted line under the title (mobile + desktop list view).
// Owner 2026-11-30 / LAF-109: Artist → Host → Promoter only. Style tags stay
// on chips (mobile buildMobileListChips); never repeat as the subtitle.
// Delimiter matches Constants.delimiter ('|==|'); inlined so node:test can
// load this module without resolving the Constants class file.

const FIELD_DELIMITER = '|==|';

function firstToken(value: string | null | undefined): string {
  if (!value || value.trim() === '') return '';
  return value.split(FIELD_DELIMITER)[0].trim();
}

export type ListSubtitleInput = {
  title?: string | null;
  artist?: string | null;
  host?: string | null;
  promoter?: string | null;
};

/** Artist → host → promoter; skip a candidate that merely repeats the title. */
export function listSubtitle({
  title,
  artist,
  host,
  promoter,
}: ListSubtitleInput): string {
  const titleLower = (title || '').trim().toLowerCase();
  // Host and promoter are separate so a title-matching host still falls
  // through to promoter (same skip rule as artist).
  const candidates = [
    firstToken(artist),
    firstToken(host),
    firstToken(promoter),
  ];
  return candidates.find((c) => c && c.toLowerCase() !== titleLower) || '';
}
