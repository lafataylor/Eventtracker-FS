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

/** Open the map dialog for an address. Pass knownCoords (e.g. venue
 *  latitude/longitude from the feed) to skip a network geocode when we
 *  already have a finished pin. The LA city geocode is not finished:
 *  show the dialog promptly, look up the venue, then replace the pin
 *  and persist a real result (2026-12-20). On a fresh geocode, persist
 *  so later viewers share the pin (LAF-171).
 */
export const showMap =
  (location: string, knownCoords?: LatLng | null, options?: ShowMapOptions) =>
  async (dispatch: Dispatch<any>) => {
    const venueId =
      typeof options?.venueId === 'number' && Number.isFinite(options.venueId)
        ? options.venueId
        : null;
    const known = finishedPin(knownCoords);
    dispatch({
      type: SHOW_MAP,
      payload: {
        location,
        coordinates: known,
        venueId,
        lookupPending: !known,
      },
    });
    dispatch({ type: HIDE_SPINNER });
    if (known) return;

    const lookedUp = finishedPin(await geocodeLocation(location));
    if (lookedUp && venueId != null) {
      void persistVenueCoords({
        venueId,
        lat: lookedUp.lat,
        lng: lookedUp.lng,
        address: location,
      });
    }
    dispatch({
      type: SHOW_MAP,
      payload: {
        location,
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
