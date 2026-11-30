import { SHOW_MAP, HIDE_MAP } from '../actions/type';

export interface StateProps {
  location: string;
  // null until a real geocode result exists. Never invent Fresno/CA-center
  // coords — that made the preview pin look "stuck" while Open in Maps worked.
  coordinates: { lat: number; lng: number } | null;
}

export const initialState: StateProps = { location: '', coordinates: null };

function reducer(state = initialState, action: any) {
  const { type, payload } = action;

  switch (type) {
    case SHOW_MAP:
      return {
        ...state,
        location: payload.location,
        coordinates: payload.coordinates ?? null,
      };
    case HIDE_MAP:
      return {
        ...state,
        location: '',
        coordinates: null,
      };
    default:
      return state;
  }
}

export default {
  initialState,
  reducer,
};
