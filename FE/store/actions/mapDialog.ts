import { Dispatch } from 'react';
import { SHOW_MAP, HIDE_MAP, HIDE_SPINNER } from './type';
import { geocodeLocation } from '../../utils/geocode';
import { persistVenueCoords } from '../../utils/persistVenueCoords';

type LatLng = { lat: number; lng: number };

type ShowMapOptions = {
  /** When set and we had to live-geocode, fill-empty persist onto Venue. */
  venueId?: number | null;
};

/** Open the map dialog for an address. Pass knownCoords (e.g. venue
 *  latitude/longitude from the feed) to skip a network geocode when we
 *  already have a pin. On a fresh geocode, optionally persist so later
 *  viewers share the pin (LAF-171).
 */
export const showMap =
  (location: string, knownCoords?: LatLng | null, options?: ShowMapOptions) =>
  async (dispatch: Dispatch<any>) => {
    const hadKnown =
      !!knownCoords &&
      typeof knownCoords.lat === 'number' &&
      typeof knownCoords.lng === 'number';
    const coordinates = hadKnown
      ? knownCoords
      : await geocodeLocation(location);
    if (
      coordinates &&
      !hadKnown &&
      typeof options?.venueId === 'number' &&
      Number.isFinite(options.venueId)
    ) {
      void persistVenueCoords({
        venueId: options.venueId,
        lat: coordinates.lat,
        lng: coordinates.lng,
        address: location,
      });
    }
    dispatch({
      type: SHOW_MAP,
      payload: { location, coordinates },
    });
    dispatch({ type: HIDE_SPINNER });
  };

export const hideMap = () => (dispatch: Dispatch<any>) => {
  dispatch({
    type: HIDE_MAP,
  });
};
