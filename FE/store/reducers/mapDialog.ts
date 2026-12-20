import { SHOW_MAP, HIDE_MAP } from '../actions/type';

export interface StateProps {
  location: string;
  // null until a real geocode result exists. Never invent Fresno/CA-center
  // coords — that made the preview pin look "stuck" while Open in Maps worked.
  coordinates: { lat: number; lng: number } | null;
  venueId: number | null;
  // True while a city-pin / missing-pin lookup is in flight so MapDialog
  // does not pay a second geocode. 2026-12-20.
  lookupPending: boolean;
}

export const initialState: StateProps = {
  location: '',
  coordinates: null,
  venueId: null,
  lookupPending: false,
};

function reducer(state = initialState, action: any) {
  const { type, payload } = action;

  switch (type) {
    case SHOW_MAP:
      return {
        ...state,
        location: payload.location,
        coordinates: payload.coordinates ?? null,
        venueId:
          typeof payload.venueId === 'number' ? payload.venueId : null,
        lookupPending: Boolean(payload.lookupPending),
      };
    case HIDE_MAP:
      return {
        ...state,
        location: '',
        coordinates: null,
        venueId: null,
        lookupPending: false,
      };
    default:
      return state;
  }
}

export default {
  initialState,
  reducer,
};
