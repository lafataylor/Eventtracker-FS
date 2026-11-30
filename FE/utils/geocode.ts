import { getApiBase } from './locations';
import {
  coordsFromGeocodePayload,
  isGeocodeableAddress,
} from './geocodeConstants';

export {
  PLACEHOLDER_CALIFORNIA_CENTER,
  isPlaceholderCaliforniaCenter,
} from './geocodeConstants';

const cleanAddress = (location: string) =>
  location
    .replace(/\|==\|/g, ', ')
    .replace(/,\s*,/g, ',')
    .replace(/^,\s*|,\s*$/g, '')
    .trim();

/** Browser Geocoder when Maps JS is already loaded. Returns null on miss. */
export const fallbackGeocode = async (
  location: string
): Promise<google.maps.LatLngLiteral | null> => {
  try {
    if (typeof window !== 'undefined' && window.google?.maps?.Geocoder) {
      const geocoder = new window.google.maps.Geocoder();

      return new Promise((resolve) => {
        geocoder.geocode({ address: location }, (results, status) => {
          if (status === 'OK' && results && results[0]) {
            const { lat, lng } = results[0].geometry.location;
            resolve({ lat: lat(), lng: lng() });
          } else {
            console.warn('Fallback geocoding failed:', status);
            resolve(null);
          }
        });
      });
    }
    console.warn('Google Maps Geocoder not available for fallback');
    return null;
  } catch (error) {
    console.error('Error in fallback geocoding:', error);
    return null;
  }
};

export const geocodeLocation = async (
  location: string
): Promise<google.maps.LatLngLiteral | null> => {
  const cleaned = cleanAddress(location);

  if (!isGeocodeableAddress(location)) {
    console.warn('Invalid location provided for geocoding:', location);
    return null;
  }

  try {
    const apiBase = getApiBase();
    const response = await fetch(
      `${apiBase}/admin/geocode/?address=${encodeURIComponent(cleaned)}`
    );

    if (!response.ok) {
      // Production key is referrer-restricted → server Geocoding API 403s.
      // Client Geocoder (same key, browser referrer) works once Maps JS loads.
      console.warn(
        `Backend geocode HTTP ${response.status}, trying client fallback...`
      );
      return await fallbackGeocode(cleaned);
    }

    const data = await response.json();
    const coords = coordsFromGeocodePayload(data);
    if (coords) return coords;

    console.warn('No usable coordinates in geocode response for:', cleaned);
    return await fallbackGeocode(cleaned);
  } catch (error) {
    console.error('Error during geocoding for location:', cleaned, error);
    return await fallbackGeocode(cleaned);
  }
};
