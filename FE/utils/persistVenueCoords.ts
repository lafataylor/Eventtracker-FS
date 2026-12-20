/**
 * Write on-demand geocode results back onto a Venue (fill-empty).
 * First map/detail viewer pays Maps; later feeds reuse Venue.latitude /
 * longitude without another Google call. 2026-12-04 / LAF-171.
 *
 * Keep free of sibling imports so node --test can load it.
 */

import { getApiBase } from './locations';

export type PersistVenueCoordsInput = {
  venueId: number;
  lat: number;
  lng: number;
  address?: string | null;
};

export type PersistVenueCoordsResult = {
  ok: boolean;
  wroteVenue?: boolean;
  wroteCache?: boolean;
};

/** POST /admin/geocode/persist/ — never throws; map paint must not depend on it. */
export async function persistVenueCoords(
  input: PersistVenueCoordsInput
): Promise<PersistVenueCoordsResult> {
  const venueId = input.venueId;
  const lat = input.lat;
  const lng = input.lng;
  if (
    typeof venueId !== 'number' ||
    !Number.isFinite(venueId) ||
    typeof lat !== 'number' ||
    typeof lng !== 'number' ||
    Number.isNaN(lat) ||
    Number.isNaN(lng)
  ) {
    return { ok: false };
  }

  // Do not persist the LA city geocode as a venue pin. Inlined so this
  // file stays free of sibling imports. 2026-12-20.
  if (
    Math.round(lat * 1e6) === 34054908 &&
    Math.round(lng * 1e6) === -118242643
  ) {
    return { ok: false };
  }

  try {
    const apiBase = getApiBase();
    const response = await fetch(`${apiBase}/admin/geocode/persist/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        venue_id: venueId,
        latitude: lat,
        longitude: lng,
        address: (input.address || '').trim() || undefined,
      }),
    });
    if (!response.ok) {
      console.warn('persistVenueCoords HTTP', response.status);
      return { ok: false };
    }
    const json = await response.json().catch(() => null);
    const data = json?.data ?? json;
    return {
      ok: true,
      wroteVenue: Boolean(data?.wrote_venue),
      wroteCache: Boolean(data?.wrote_cache),
    };
  } catch (error) {
    console.warn('persistVenueCoords failed', error);
    return { ok: false };
  }
}
