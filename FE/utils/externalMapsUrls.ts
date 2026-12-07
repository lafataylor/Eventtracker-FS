/**
 * External map deep links for MapDialog "Open in Maps".
 * Query is the same address string the preview geocodes — never invent
 * lat/lng here (empty query → empty Google search; callers must gate).
 */

export type ExternalMapsUrls = {
  googleWeb: string;
  androidGeo: string;
  appleMaps: string;
  googleIos: string;
};

export function buildExternalMapsUrls(location: string): ExternalMapsUrls {
  const mapQuery = encodeURIComponent(location || '');
  return {
    googleWeb: `https://www.google.com/maps/search/?api=1&query=${mapQuery}`,
    androidGeo: `geo:0,0?q=${mapQuery}`,
    appleMaps: `https://maps.apple.com/?q=${mapQuery}`,
    googleIos: `comgooglemaps://?q=${mapQuery}`,
  };
}
