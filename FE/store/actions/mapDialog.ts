import { Dispatch } from 'react';
import { SHOW_MAP, HIDE_MAP, HIDE_SPINNER } from './type';
import { geocodeLocation } from '../../utils/geocode';

type LatLng = { lat: number; lng: number };

/** Open the map dialog for an address. Pass knownCoords (e.g. venue
 *  latitude/longitude from the feed) to skip a network geocode when we
 *  already have a pin.
 */
export const showMap =
  (location: string, knownCoords?: LatLng | null) =>
  async (dispatch: Dispatch<any>) => {
    const coordinates =
      knownCoords &&
      typeof knownCoords.lat === 'number' &&
      typeof knownCoords.lng === 'number'
        ? knownCoords
        : await geocodeLocation(location);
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
