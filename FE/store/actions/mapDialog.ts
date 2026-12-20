import { Dispatch } from 'react';
import { SHOW_MAP, HIDE_MAP, HIDE_SPINNER } from './type';
import { geocodeLocation } from '../../utils/geocode';
import { persistVenueCoords } from '../../utils/persistVenueCoords';
import { isFinishedVenuePin } from '../../utils/geocodeConstants';

type LatLng = { lat: number; lng: number };

type ShowMapOptions = {
  /** When set and we had to live-geocode, fill-empty persist onto Venue. */
  venueId?: number | null;
};

function finishedPin(coords?: LatLng | null): LatLng | null {
  return isFinishedVenuePin(coords) ? (coords as LatLng) : null;
}

/** Open the map dialog for a street address. Stored lat/lng, including
 *  the LA city geocode, are not the pin source: always look up `location`
 *  (the venue address) and persist a successful street result so later
 *  viewers reuse the cache keyed by that address (LAF-287, 2026-12-20).
 */
export const showMap =
  (location: string, knownCoords?: LatLng | null, options?: ShowMapOptions) =>
  async (dispatch: Dispatch<any>) => {
    void knownCoords;
    const venueId =
      typeof options?.venueId === 'number' && Number.isFinite(options.venueId)
        ? options.venueId
        : null;
    const street = (location || '').trim();
    dispatch({
      type: SHOW_MAP,
      payload: {
        location: street,
        coordinates: null,
        venueId,
        lookupPending: Boolean(street),
      },
    });
    dispatch({ type: HIDE_SPINNER });
    if (!street) {
      dispatch({
        type: SHOW_MAP,
        payload: {
          location: '',
          coordinates: null,
          venueId,
          lookupPending: false,
        },
      });
      return;
    }

    const lookedUp = finishedPin(await geocodeLocation(street));
    if (lookedUp && venueId != null) {
      void persistVenueCoords({
        venueId,
        lat: lookedUp.lat,
        lng: lookedUp.lng,
        address: street,
      });
    }
    dispatch({
      type: SHOW_MAP,
      payload: {
        location: street,
        coordinates: lookedUp,
        venueId,
        lookupPending: false,
      },
    });
  };

export const hideMap = () => (dispatch: Dispatch<any>) => {
  dispatch({
    type: HIDE_MAP,
  });
};
