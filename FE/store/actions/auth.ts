import { Dispatch } from 'react';
import {
  LOGIN_SUCCESS,
  LOGIN_FAIL,
  REGISTER_SUCCESS,
  REGISTER_FAIL,
  LOGOUT,
  SET_MESSAGE,
  SHOW_LOADING_DIALOAG,
  HIDE_LOADING_DIALOAG,
  SHOW_INFO_OVERLAY,
  HIDE_INFO_OVERLAY,
  USER_LOGIN_SUCCESS,
  USER_LOGIN_FAIL,
  USER_REGISTER_SUCCESS,
  USER_REGISTER_FAIL,
  USER_LOGOUT,
  USER_LOGIN_SUCCESS_ES,
  GET_ALL_USERS,
  EDIT_USER
} from './type';

import { AxiosResponse } from 'axios';
import AuthService from '../../services/lib/auth';
import { AuthRequest, AuthRequestRegsiter, AuthSuccessResponse, AuthUserSuccessResponse } from '../../interface/authInterface';
import Cookies from 'js-cookie';
import axiosClient from '../../services/apiClient';
import { useRouter } from 'next/router';
import { editUser, getAllUsers } from '../../services/lib/admin';
import {
  rememberUserDefaultCity,
  clearUserDefaultCity,
} from '../../utils/defaultCity';
import {
  ADMIN_REFRESH_COOKIE_DAYS,
  CITY_LOGIN_ADMIN_SESSION_KEY,
  adminLoginStartsVisitorSession,
  logoutClearsBothSessions,
  usertypeStartsAdminSessionOnCityLogin,
} from '../../utils/cityLoginAdminSession';
import {
  USER_ACCESS_COOKIE_DAYS,
  USER_REFRESH_COOKIE_DAYS,
} from '../../utils/favoritesSession';
import { getCurrentUser } from '../../services/lib/user';
// Constants for token expiry time
const TOKEN_EXPIRY_MINUTES = 58;

// Function to set cookies for admin or user
const setTokenCookies = (tokenRes: AuthSuccessResponse, isAdmin: boolean) => {
  const now = new Date();
  const expiryTime = now.getTime() + TOKEN_EXPIRY_MINUTES * 60 * 1000;

  // Set cookies with different names for admin and regular user
  const tokenName = isAdmin ? 'adminToken' : 'userToken';
  const refreshTokenName = isAdmin ? 'adminRefreshToken' : 'userRefreshToken';
  const expiryName = isAdmin ? 'adminTokenExpiry' : 'userTokenExpiry';

  // 2026-12-19: keep the short login cookie. Stretch the refresh cookie
  // to about 30 days so a returning visitor can renew quietly.
  // 2026-12-20: admin refresh uses that same 30-day window so Radar stays
  // available while the city login lasts.
  Cookies.set(tokenName, tokenRes.jwtToken, { expires: USER_ACCESS_COOKIE_DAYS });
  Cookies.set(refreshTokenName, tokenRes.refreshToken, {
    expires: isAdmin ? ADMIN_REFRESH_COOKIE_DAYS : USER_REFRESH_COOKIE_DAYS,
  });
  Cookies.set(expiryName, expiryTime.toString(), { expires: USER_ACCESS_COOKIE_DAYS });

};

const rememberVisitorProfile = (user: {
  firstName?: string | null;
  lastName?: string | null;
  username?: string | null;
  email?: string | null;
  defaultCity?: string | null;
} | null | undefined, fallbackEmail?: string) => {
  if (typeof localStorage === 'undefined') return;
  localStorage.setItem('userFirstName', user?.firstName || '');
  localStorage.setItem('userLastName', user?.lastName || '');
  localStorage.setItem('userUsername', user?.username || '');
  localStorage.setItem('userEmail', user?.email || fallbackEmail || '');
  rememberUserDefaultCity(user?.defaultCity);
};

const clearAdminSessionCookies = () => {
  Cookies.remove('adminToken');
  Cookies.remove('adminRefreshToken');
  Cookies.remove('adminTokenExpiry');
  if (typeof localStorage !== 'undefined') {
    localStorage.removeItem('adminEmail');
    localStorage.removeItem(CITY_LOGIN_ADMIN_SESSION_KEY);
  }
};

const clearVisitorSessionCookies = () => {
  Cookies.remove('userToken');
  Cookies.remove('userRefreshToken');
  Cookies.remove('userTokenExpiry');
  if (typeof localStorage !== 'undefined') {
    localStorage.removeItem('userEmail');
    localStorage.removeItem('userUsername');
    localStorage.removeItem('userFirstName');
    localStorage.removeItem('userLastName');
  }
  clearUserDefaultCity();
};


// Auth functions with user/admin distinction
export const login = (data: AuthRequest, isAdmin: boolean, language?: string) => (dispatch: Dispatch<any>) => {
  dispatch({ type: SHOW_LOADING_DIALOAG });

  const loginMethod = isAdmin ? AuthService.adminLogin : AuthService.userLogin;

  return loginMethod(data).then(
    (res: AxiosResponse) => {
      const tokenRes: AuthUserSuccessResponse = res.data;
      setTokenCookies(tokenRes, isAdmin);

      dispatch({ type: HIDE_LOADING_DIALOAG });
      dispatch({ type: isAdmin ? LOGIN_SUCCESS : language === 'es' ? USER_LOGIN_SUCCESS_ES : USER_LOGIN_SUCCESS });
      if(!isAdmin){

        // Missing names used to land in localStorage as the string "null",
        // and the menu printed "null null" (live account, 2026-12-11).
        rememberVisitorProfile(tokenRes.user, data.email);

        // 2026-12-11: an admin signing in on /login used to get only the
        // visitor cookies. Radar stays hidden without adminToken. Start the
        // same admin session /admin/login already writes. Do not redirect
        // into Admin.
        if (usertypeStartsAdminSessionOnCityLogin(tokenRes.user?.usertype)) {
          setTokenCookies(tokenRes, true);
          localStorage.setItem('adminEmail', data.email);
          localStorage.setItem(CITY_LOGIN_ADMIN_SESSION_KEY, '1');
          dispatch({ type: LOGIN_SUCCESS });
        } else {
          // A regular account must not keep a previous admin session, or
          // Radar would stay visible after that visitor signs in.
          clearAdminSessionCookies();
          dispatch({ type: LOGOUT });
        }
      } else {
        localStorage.setItem('adminEmail', data.email);
        // 2026-12-20: Admin login also starts the city-page visitor session
        // so the hamburger and Radar match after either door.
        if (adminLoginStartsVisitorSession()) {
          setTokenCookies(tokenRes, false);
          dispatch({ type: USER_LOGIN_SUCCESS });
          localStorage.setItem(CITY_LOGIN_ADMIN_SESSION_KEY, '1');
          return getCurrentUser().then(
            (me) => {
              rememberVisitorProfile(me.data?.user, data.email);
            },
            () => {
              rememberVisitorProfile(null, data.email);
            }
          );
        }
      }
    
      return Promise.resolve();
    },
    (error) => {
      const message = 'Login failed. Please check input credentials';

      dispatch({ type: HIDE_LOADING_DIALOAG });
      dispatch({ type: isAdmin ? LOGIN_FAIL : USER_LOGIN_FAIL });
      dispatch({ type: SHOW_INFO_OVERLAY, payload: { message, isError: true } });
      dispatch({ type: SET_MESSAGE, payload: message });


      return Promise.reject();
    }
  );
};

export const register = (data: AuthRequestRegsiter, isAdmin: boolean, onSuccess?: () => void ) => (dispatch: Dispatch<any>) => {
  const registerMethod = isAdmin ? AuthService.adminRegister : AuthService.userRegister;

  dispatch({ type: SHOW_LOADING_DIALOAG });

  return registerMethod(data).then(
    (res: AxiosResponse) => {
      const tokenRes: AuthSuccessResponse = res.data;

      if (!isAdmin){
        setTokenCookies(tokenRes, isAdmin);
      }

      dispatch({ type: HIDE_LOADING_DIALOAG });

      dispatch({ type: isAdmin ? REGISTER_SUCCESS : USER_REGISTER_SUCCESS });
      
      // Dispatch info overlay and message
      dispatch({
        type: SHOW_INFO_OVERLAY,
        payload: { message: 'User registered successfully!', isError: false }
      });

      // Redirect to login page
      if (onSuccess) onSuccess();

      return Promise.resolve();
    },
    (error) => {
      const message = error.response?.data?.message || error.message || error.toString();
      
      dispatch({ type: HIDE_LOADING_DIALOAG });

      dispatch({ type: isAdmin ? REGISTER_FAIL : USER_REGISTER_FAIL });
      dispatch({ type: SHOW_INFO_OVERLAY, payload: { message, isError: true } });
      dispatch({ type: SET_MESSAGE, payload: message });

      return Promise.reject();
    }
  );
};

export const adminGetAllUsers = () => (dispatch: Dispatch<any>) => {
  return getAllUsers().then(
    (res: AxiosResponse) => {
      dispatch({ type: GET_ALL_USERS, payload: res.data });
    }
  );
};

export const adminEditUser = (data: AuthRequest) => (dispatch: Dispatch<any>) => {
  return editUser(data).then(
    (res: AxiosResponse) => {
      dispatch({ type: EDIT_USER, payload: res.data });
    }
  );
};


// Logout function to clear relevant cookies based on user type
export const logout = (isAdmin: boolean) => (dispatch: Dispatch<any>) => {
  const message = 'Logging Out! Please login again.';

  // 2026-12-20: signing out of Admin or the city page signs out of both.
  // Leaving the other session in place kept Radar or the hamburger name
  // after the person thought they had logged out.
  if (logoutClearsBothSessions()) {
    clearVisitorSessionCookies();
    clearAdminSessionCookies();
    dispatch({ type: LOGOUT });
    dispatch({ type: USER_LOGOUT });
  }

  dispatch({ type: SHOW_INFO_OVERLAY, payload: { message, isError: true } });
};
