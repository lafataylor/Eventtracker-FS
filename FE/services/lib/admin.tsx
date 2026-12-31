import axiosClient from '../apiClient';
import {
  CreateUserRequest,
  DeleteUserRequest,
  UpdatePreferenceRequest,
  ReadSystemLogsRequest,
  DeleteAccountsRequest,
  UpdateAdminAccountRequest,
  DeleteEventsRequest,
  UpdateEventRequest,
  UpdateKeywordsRequest,
  ResolveErrorRequest,
  UpdateLastSeenErrorRequest,
  RunScraperRequest,
  CreateAccountDetailRequest,
  UpdateAccountDetailRequest,
  DeleteAccountDetailRequest,
} from '../../interface/adminInterface';
import { Dispatch } from 'react';
import { checkTokenExpiredStatus } from '../../utils/utils';
import { logout } from '../../store/actions/auth';
import AuthService from './auth';
import Cookies from 'js-cookie';
import { SHOW_INFO_OVERLAY } from '../../store/actions/type';
import {
  USER_ACCESS_COOKIE_DAYS,
  USER_REFRESH_COOKIE_DAYS,
} from '../../utils/favoritesSession';
import { ADMIN_REFRESH_COOKIE_DAYS } from '../../utils/cityLoginAdminSession';
import { CreateEventFromDashboardRequest, CreateEventFromInstagramRequest } from '../../interface/eventInterface';
import base64 from 'base-64';
import { AuthRequest } from '../../interface/authInterface';
import { SUGGEST_CITY_PLACES_TIMEOUT_MS } from '../../utils/citySuggest';

export { SUGGEST_CITY_PLACES_TIMEOUT_MS };

const getHeader = () => {
  if (typeof window !== 'undefined') {
    const token = Cookies.get('adminToken');
    return token ? { Authorization: 'Token ' + token } : {};
  }

  return {};
};

export async function requestMiddleware(
  dispatch: Dispatch<any>
): Promise<boolean> {
  const isExpired = checkTokenExpiredStatus(true);

  if (isExpired) {
    try {
      await refetchToken(dispatch);
      const refreshedToken = Cookies.get('adminToken');
      if (!refreshedToken) {
        throw new Error('Token refresh failed');
      }
      return true;
    } catch (error) {
      console.error('Token refetch failed:', error);
      logout(true)(dispatch);
      return false;
    }
  }

  return true;
}

export function addUser(data: CreateUserRequest) {
  return axiosClient.post('admin/user/', data, {
    headers: getHeader(),
  });
}

export function readAdminAccounts() {
  return axiosClient.get('admin/accounts/', {
    headers: getHeader(),
  });
}

export function deleteAdminAccounts(data: DeleteAccountsRequest) {
  return axiosClient.delete('admin/accounts/', {
    headers: getHeader(),
    data: data,
  });
}

export function updateAdminAccount(data: UpdateAdminAccountRequest) {
  return axiosClient.put('admin/accounts/', data, {
    headers: getHeader(),
  });
}

export function deleteUser(data: DeleteUserRequest) {
  return axiosClient.delete(`admin/user/${data.id}/`, {
    headers: getHeader(),
  });
}

export function deleteEvents(data: DeleteEventsRequest) {
  return axiosClient.delete('admin/event/', {
    headers: getHeader(),
    data: data,
  });
}

export function readAdminEvents() {
  return axiosClient.get('admin/event/', {
    headers: getHeader(),
  });
}

/** City names + collapsed event counts only (Manage Events dropdown). */
export function readAdminEventsSummary() {
  return axiosClient.get('admin/event/', {
    params: { summary: 'cities' },
    headers: getHeader(),
  });
}

/** Paginated inbox for one city (or all), with optional search/filter/sort. */
export function readAdminEventsPage(params: Record<string, string | number>) {
  return axiosClient.get('admin/event/', {
    params,
    headers: getHeader(),
  });
}

export function readLogs() {
  return axiosClient.get('admin/system/logs', {
    headers: getHeader(),
  });
}

export function updateEvent(data: UpdateEventRequest) {
  return axiosClient.put('admin/event/', data, {
    headers: getHeader(),
  });
}

export function readPreferences() {
  return axiosClient.get(`admin/preferences/`, {
    headers: getHeader(),
  });
}

export function updatePreferences(data: UpdatePreferenceRequest) {
  return axiosClient.put(`admin/preferences/`, data, {
    headers: getHeader(),
  });
}

export function readSystemLogs(params: ReadSystemLogsRequest) {
  return axiosClient.get('admin/system/logs/', {
    params: params,
    headers: getHeader(),
  });
}

export function readKeywords() {
  return axiosClient.get('admin/keywords/', {
    headers: getHeader(),
  });
}

export function updateKeywords(data: UpdateKeywordsRequest) {
  return axiosClient.put('admin/keywords/', data, {
    headers: getHeader(),
  });
}

export function checkNewErrors() {
  return axiosClient.get('admin/errors/notifs/', {
    headers: getHeader(),
  });
}

export function updateLastSeenError(data: UpdateLastSeenErrorRequest) {
  return axiosClient.put('admin/errors/notifs/', data, {
    headers: getHeader(),
  });
}

export function readErrors() {
  return axiosClient.get('admin/errors/', {
    headers: getHeader(),
  });
}

export function readFeedback() {
  return axiosClient.get('admin/feedback/', {
    headers: getHeader(),
  });
}

export function resolveError(data: ResolveErrorRequest) {
  return axiosClient.delete('admin/errors/', {
    headers: getHeader(),
    data: data,
  });
}

export function runScraper(data: RunScraperRequest) {
  return axiosClient.post('admin/runScraper/', data, {
    headers: getHeader(),
  });
}

export function createEventFromDashboard(data: CreateEventFromDashboardRequest) {
  const formData = new FormData();
  formData.append('single_image', data.single_image);
  if (data.for_location) {
    formData.append('for_location', data.for_location);
  }

  return axiosClient.post('admin/createEventFromDashboard/', formData, {
    headers: {
      ...getHeader(),
      'Content-Type': 'multipart/form-data',
    },
    timeout: 1000000,
  });
}

const TOKEN_EXPIRY_MINUTES = 58;

export async function refetchToken(dispatch: Dispatch<any>, quiet = false) {
  try {
    const refreshToken =
      Cookies.get('adminRefreshToken') || Cookies.get('userRefreshToken');
    if (!refreshToken) {
      throw new Error('No refresh token stored');
    }

    const response = await axiosClient.post('auth/refreshToken/', {
      refreshToken,
    });

    const newToken = response.data.jwtToken;
    const newRefreshToken = response.data.refreshToken;
    const now = new Date();
    const expiryTime = now.getTime() + TOKEN_EXPIRY_MINUTES * 60 * 1000;

    // 2026-12-20: keep admin refresh for the same 30 days as city login,
    // and write the visitor cookies too so either door stays signed in.
    Cookies.set('adminToken', newToken, { expires: USER_ACCESS_COOKIE_DAYS });
    Cookies.set('adminRefreshToken', newRefreshToken, {
      expires: ADMIN_REFRESH_COOKIE_DAYS,
    });
    Cookies.set('adminTokenExpiry', expiryTime.toString(), {
      expires: USER_ACCESS_COOKIE_DAYS,
    });
    Cookies.set('userToken', newToken, { expires: USER_ACCESS_COOKIE_DAYS });
    Cookies.set('userRefreshToken', newRefreshToken, {
      expires: USER_REFRESH_COOKIE_DAYS,
    });
    Cookies.set('userTokenExpiry', expiryTime.toString(), {
      expires: USER_ACCESS_COOKIE_DAYS,
    });
    // 2026-11-28: success used to SHOW_INFO_OVERLAY ("Session refreshed
    // successfully") which blocked the Accounts table mid-row. Quiet success
    // is enough; failure still surfaces below.
  } catch (error) {
    console.error('Error refreshing token:', error);
    if (!quiet) {
      dispatch({
        type: SHOW_INFO_OVERLAY,
        payload: {
          message: 'Session expired. Please log in again.',
          isError: true,
        },
      });
    }
    throw new Error('Failed to refresh token');
  }
}


// scope: 'flagged' (default) = hidden without a surviving twin, i.e. the old
// scraper's flags — the rows worth restoring. 'merged' = collapsed duplicates,
// each reporting what it was kept instead of. 'all' = both.
export function readAdminDuplicates(offset: number = 0, scope: string = 'flagged') {
  return axiosClient.get(
    `event/getDuplicateEvents/?offset=${offset}&scope=${scope}`, {
    headers: getHeader()
  });
}

export function recoverDuplicate(event_id: string) {
  return axiosClient.post('event/recoverDuplicate/', { event_id }, {
    headers: getHeader()
  });
}

// Ticket 1: candidate duplicate PAIRS for side-by-side review.
export function readEventMatches(status: string = 'pending', limit: number = 50) {
  return axiosClient.get(`event/matches/?status=${status}&limit=${limit}`, {
    headers: getHeader()
  });
}

// The review page as GROUPS: every pending pair on one day connected through
// shared events, plus events on that day with the identical flyer. Soonest
// first; offset/limit page through the groups ("load more at the bottom").
export function readEventMatchGroups(limit: number = 20, offset: number = 0) {
  return axiosClient.get(`event/matches/groups/?limit=${limit}&offset=${offset}`, {
    headers: getHeader()
  });
}

// One verdict for a whole group.
// action: 'keep' (keep_id or keep_ids) | 'keep_all' | 'delete_all'
export function resolveEventMatchGroup(
  match_ids: number[],
  action: string,
  keep_id?: number,
  keep_ids?: number[],
) {
  const body: { match_ids: number[]; action: string; keep_id?: number; keep_ids?: number[] } = {
    match_ids,
    action,
  };
  if (keep_id !== undefined) body.keep_id = keep_id;
  if (keep_ids !== undefined) body.keep_ids = keep_ids;
  return axiosClient.post('event/matches/groups/resolve/', body, {
    headers: getHeader(),
  });
}

// Ticket 1: record the owner's verdict on a pair.
// action: 'keep_a' | 'keep_b' | 'not_duplicate' | 'delete_both'
// (delete_both hard-deletes both events; the match row cascades away, so it
// is the one verdict that cannot be re-resolved.)
export function resolveEventMatch(match_id: number, action: string) {
  return axiosClient.post('event/matches/resolve/', { match_id, action }, {
    headers: getHeader()
  });
}

export function addDuplicate(event_id: string) {
  return axiosClient.post('event/addDuplicate/', { event_id }, {
    headers: getHeader()
  });
}

export async function getFollowingList(account: string) {
  // Apify runs on Django with a server-only key (never NEXT_PUBLIC_*).
  try {
    const response = await axiosClient.post(
      'admin/followingList/',
      { account },
      {
        headers: getHeader(),
        // Following scrape can take several minutes, same class of wait as
        // createEventFromInstagram.
        timeout: 1000000,
      }
    );
    return response.data.following as string[];
  } catch (error) {
    console.error('Error fetching followers:', error);
  }
}

export async function experimentalScrape(username: string) {
  const response = await axiosClient.post(
    'admin/experimentalScrape/',
    { username },
    {
      headers: getHeader(),
      timeout: 1000000,
    }
  );
  return response.data as {
    biography: string;
    externalUrl: string;
    posts: Array<{
      type?: string;
      displayUrl?: string;
      caption?: string;
      images?: string[];
    }>;
  };
}

export async function uploadImage(image: File) {
  // Convert the File object to a base64 string
  const reader = new FileReader();
  reader.readAsDataURL(image);
  
  return new Promise((resolve, reject) => {
    reader.onloadend = async () => {
      try {
        const formData = new FormData();
        formData.append('image', image);

        const imageReq = await axiosClient.post('admin/uploadImage/', formData, {
          headers: {
            ...getHeader(),
            'Content-Type': 'multipart/form-data',
          },
        });
        resolve(imageReq);
      } catch (error) {
        reject(error);
      }
    };

    reader.onerror = (error) => {
      reject(error);
    };
  });
}

export async function createEventFromInstagram(data: CreateEventFromInstagramRequest) {
  const formData = new FormData();
  formData.append('instagram_url', data.instagram_url);
  if (data.for_location) {
    formData.append('for_location', data.for_location);
  }

  return axiosClient.post('admin/createEventFromInstagram/', formData, {
    headers: {
      ...getHeader(),
      'Content-Type': 'multipart/form-data',
    },
    // A many-slide carousel takes real time server-side (mirror every slide,
    // one vision call over all of them). The client default of 30s would abort
    // requests that are still succeeding, so the owner would see an error for
    // an add that actually worked - then retry and make duplicates. This
    // generous override already existed; do not add a second `timeout` key
    // (duplicate object keys fail the production type check).
    timeout: 1000000,
  });
}


export function getAllUsers() {
  return axiosClient.get('auth/getAllUsers/', {
    headers: getHeader()
  });
}

export function clearGeocode() {
  return axiosClient.delete('admin/geocode/clear/', {
    headers: getHeader()
  });
}

export type ServedCityPayload = {
  id?: number | null;
  name: string;
  slug?: string;
  center_lat?: number | null;
  center_lng?: number | null;
  coverage_radius_miles?: number | null;
  out_of_region_miles?: number | null;
  aliases?: string[];
  sort_order?: number | null;
  is_builtin?: boolean;
  timezone?: string | null;
  places_suggestions?: string[];
  suggestion_sources?: { places?: number; osm?: number };
};

export function readAdminCities() {
  return axiosClient.get('admin/cities/', {
    headers: getHeader(),
  });
}

export function createAdminCity(data: {
  name: string;
  center_lat?: number | null;
  center_lng?: number | null;
  coverage_radius_miles?: number | null;
  out_of_region_miles?: number | null;
  aliases?: string[] | string;
  timezone?: string | null;
}) {
  return axiosClient.post('admin/cities/', data, {
    headers: getHeader(),
  });
}

export function updateAdminCity(data: {
  id?: number | null;
  name?: string;
  /** Name when the editor opened — keeps rename on the same row if id is missing. */
  previous_name?: string | null;
  center_lat?: number | null;
  center_lng?: number | null;
  coverage_radius_miles?: number | null;
  out_of_region_miles?: number | null;
  aliases?: string[] | string;
  timezone?: string | null;
}) {
  return axiosClient.put('admin/cities/', data, {
    headers: getHeader(),
  });
}

/** IANA zone for a New city… pin. Setup-only. */
export function lookupAdminCityTimezone(params: {
  lat: number;
  lng: number;
}) {
  return axiosClient.get('admin/cities/timezone/', {
    params,
    headers: getHeader(),
  });
}

/**
 * Neighborhood suggestions for New city… (Places + OSM Overpass).
 * Setup-only; owner must click Suggest. Optional radius_miles biases both.
 * Uses SUGGEST_CITY_PLACES_TIMEOUT_MS (longer than default axios 30s).
 */
export function suggestAdminCityPlaces(params: {
  name: string;
  lat?: number | null;
  lng?: number | null;
  radius_miles?: number | null;
}) {
  const query: Record<string, string | number> = { name: params.name };
  if (typeof params.lat === 'number' && !Number.isNaN(params.lat)) {
    query.lat = params.lat;
  }
  if (typeof params.lng === 'number' && !Number.isNaN(params.lng)) {
    query.lng = params.lng;
  }
  if (
    typeof params.radius_miles === 'number' &&
    !Number.isNaN(params.radius_miles) &&
    params.radius_miles > 0
  ) {
    query.radius_miles = params.radius_miles;
  }
  return axiosClient.get('admin/cities/suggest/', {
    headers: getHeader(),
    params: query,
    timeout: SUGGEST_CITY_PLACES_TIMEOUT_MS,
  });
}

export function editUser(data: any) {
  return axiosClient.put('auth/editUser/', data, {
    headers: getHeader()
  });
}

// Account Details
export function readAccountDetails(account_id?: number) {
  return axiosClient.get('admin/details/', {
    headers: getHeader(),
    params: account_id !== undefined ? { account_id } : {},
  });
}

export function readDetailFields() {
  return axiosClient.get('admin/details/fields/', {
    headers: getHeader(),
  });
}

export function createAccountDetail(data: CreateAccountDetailRequest) {
  return axiosClient.post('admin/details/', data, {
    headers: getHeader(),
  });
}

export function updateAccountDetail(data: UpdateAccountDetailRequest) {
  return axiosClient.put('admin/details/', data, {
    headers: getHeader(),
  });
}

export function deleteAccountDetail(data: DeleteAccountDetailRequest) {
  return axiosClient.delete('admin/details/', {
    headers: getHeader(),
    data,
  });
}
