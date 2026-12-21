import { Dispatch } from 'react';
import Cookies from 'js-cookie';
import axiosClient from '../apiClient';
import { SHOW_INFO_OVERLAY } from '../../store/actions/type';
import {
  USER_ACCESS_COOKIE_DAYS,
  USER_REFRESH_COOKIE_DAYS,
} from '../../utils/favoritesSession';

const getHeader = () => {
  if (typeof window !== 'undefined') {
    const token = Cookies.get('userToken');
    return token ? { Authorization: 'Token ' + token } : {};
  }

  return {};
};

// Constants for token expiry time
const TOKEN_EXPIRY_MINUTES = 58;

// Function to refetch the user token
export async function refetchUserToken(dispatch: Dispatch<any>, quiet = false) {
  try {
    const refreshToken = Cookies.get('userRefreshToken');
    if (!refreshToken) {
      throw new Error('No refresh token stored');
    }

    // Call the API to refresh the token
    const response = await axiosClient.post('/auth/refreshToken/', {
      refreshToken,
    });

    // Extract the new tokens from the response
    const { jwtToken, refreshToken: newRefreshToken } = response.data;
    const now = new Date();
    const expiryTime = now.getTime() + TOKEN_EXPIRY_MINUTES * 60 * 1000;

    // Set the updated tokens in cookies. 2026-12-19: refresh lasts about
    // 30 days so a returning visitor can stay signed in.
    Cookies.set('userToken', jwtToken, { expires: USER_ACCESS_COOKIE_DAYS });
    Cookies.set('userRefreshToken', newRefreshToken, {
      expires: USER_REFRESH_COOKIE_DAYS,
    });
    Cookies.set('userTokenExpiry', expiryTime.toString(), {
      expires: USER_ACCESS_COOKIE_DAYS,
    });
    // 2026-12-20: if this browser already holds an admin session, keep it
    // on the same tokens so Radar stays available while city login lasts.
    if (Cookies.get('adminToken') || Cookies.get('adminRefreshToken')) {
      Cookies.set('adminToken', jwtToken, { expires: USER_ACCESS_COOKIE_DAYS });
      Cookies.set('adminRefreshToken', newRefreshToken, {
        expires: USER_REFRESH_COOKIE_DAYS,
      });
      Cookies.set('adminTokenExpiry', expiryTime.toString(), {
        expires: USER_ACCESS_COOKIE_DAYS,
      });
    }
    // 2026-11-28: same as admin refetchToken — drop success overlay; failure
    // still SHOW_INFO_OVERLAY below.
  } catch (error) {
    if (!quiet) {
      dispatch({
        type: SHOW_INFO_OVERLAY,
        payload: {
          message: 'Session expired. Please log in again.',
          isError: true,
        },
      });
    }
    throw new Error('Failed to refresh user token');
  }
}


export function getCurrentUser() {
  return axiosClient.get('auth/me/', {
    headers: getHeader(),
  });
}

export function setUserDefaultCity(city: string | null) {
  return axiosClient.put(
    'auth/defaultCity/',
    { city },
    { headers: getHeader() }
  );
}

export function setUserUsername(username: string | null) {
  return axiosClient.put(
    'auth/username/',
    { username },
    { headers: getHeader() }
  );
}

export function shareFeedback(text: string, email: string, first_name: string, last_name: string){
  const data = {
    text,
    email,
    first_name,
    last_name,
  }
  return axiosClient.post('admin/feedback/', data, {
    headers: getHeader(),
  });
}