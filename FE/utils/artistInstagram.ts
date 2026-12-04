// LAF-152 (2026-12-04): parse Event.artist_instagram and match handles to
// comma-separated artist display names for clickable IG profile links.

export type ArtistInstagramLink = {
  name: string;
  handle: string;
};

export function normalizeIgHandle(raw: string | null | undefined): string {
  if (!raw) return '';
  let text = String(raw).trim();
  if (!text) return '';
  text = text.split('?')[0].replace(/\/+$/, '');
  const ig = text.toLowerCase().indexOf('instagram.com/');
  if (ig >= 0) {
    text = text.slice(ig + 'instagram.com/'.length).split('/')[0];
  }
  if (text.startsWith('@')) text = text.slice(1);
  text = text.replace(/[^A-Za-z0-9._]/g, '').replace(/\.+$/, '');
  const lower = text.toLowerCase();
  if (!lower || ['p', 'reel', 'reels', 'stories', 'explore'].includes(lower)) {
    return '';
  }
  return lower;
}

export function parseArtistInstagram(
  raw: string | ArtistInstagramLink[] | null | undefined
): ArtistInstagramLink[] {
  if (raw == null || raw === '') return [];
  let data: unknown = raw;
  if (typeof raw === 'string') {
    try {
      data = JSON.parse(raw);
    } catch {
      return [];
    }
  }
  if (!Array.isArray(data)) return [];
  const out: ArtistInstagramLink[] = [];
  for (const item of data) {
    if (!item || typeof item !== 'object') continue;
    const handle = normalizeIgHandle((item as ArtistInstagramLink).handle);
    const name = String((item as ArtistInstagramLink).name || '').trim();
    if (handle) out.push({ name: name || handle, handle });
  }
  return out;
}

function normName(value: string): string {
  return value.toLowerCase().replace(/[^a-z0-9]+/g, '');
}

function namesMatch(a: string, b: string): boolean {
  const na = normName(a);
  const nb = normName(b);
  if (!na || !nb) return false;
  if (na === nb) return true;
  return na.length >= 3 && (na.includes(nb) || nb.includes(na));
}

export function instagramProfileUrl(handle: string): string | null {
  const h = normalizeIgHandle(handle);
  return h ? `https://www.instagram.com/${h}/` : null;
}

export type ArtistDisplayPart = {
  name: string;
  handle: string | null;
  url: string | null;
};

/** Split the artist CharField and attach handles when names match. */
export function artistDisplayParts(
  artistField: string | null | undefined,
  artistInstagram: string | ArtistInstagramLink[] | null | undefined
): ArtistDisplayPart[] {
  const links = parseArtistInstagram(artistInstagram);
  const names = String(artistField || '')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
  if (!names.length) return [];

  const used = new Set<number>();
  return names.map((name) => {
    let handle: string | null = null;
    for (let i = 0; i < links.length; i++) {
      if (used.has(i)) continue;
      const link = links[i];
      if (
        namesMatch(name, link.name) ||
        namesMatch(name, link.handle) ||
        normalizeIgHandle(name) === link.handle
      ) {
        handle = link.handle;
        used.add(i);
        break;
      }
    }
    return {
      name,
      handle,
      url: handle ? instagramProfileUrl(handle) : null,
    };
  });
}
