import { useRouter } from 'next/router';
import React, { ReactNode, useEffect, useCallback } from 'react';
import Cookies from 'js-cookie';
import { logout } from '../store/actions/auth';
import { useStore } from '../store/store';
import { checkTokenExpiredStatus } from '../utils/utils';
import { refetchToken } from '../services/lib/admin';
import { getCurrentUser, refetchUserToken } from '../services/lib/user';
import {
  LOGIN_SUCCESS,
  LOGOUT,
  USER_LOGIN_SUCCESS,
  USER_LOGIN_SUCCESS_ES,
} from '../store/actions/type';
import { cityPageRenewsAdminSession } from '../utils/cityLoginAdminSession';
import {
  readUserDefaultCity,
  rememberUserDefaultCity,
  signedInLandingPath,
} from '../utils/defaultCity';
import {
  AUTH_RETURN_STORAGE_KEY,
  rememberAuthReturnPath,
} from '../utils/authScreens';
import {
  favoritesShareLoginPath,
  isFavoritesSharePath,
  postLoginFavoritesPath,
} from '../utils/favoritesShare';

interface AuthManagerProps {
  children?: ReactNode;
}

const AuthManager = ({ children }: AuthManagerProps) => {
  const router = useRouter();
  const [state, dispatch] = useStore();
  const { auth } = state;

  const checkAuthStatus = useCallback(async () => {
    // Wait until the router is ready so that query parameters are available
    if (!router.isReady) return;

    const path = router.pathname;
    const asPath = router.asPath; // includes query parameters
    const isAdminRoute = path.includes('/admin');
    const isUserLoggedIn = auth.isUserLoggedIn;
    const isAdminLoggedIn = auth.isAdminLoggedIn;

    // Allow access to register and login pages without authentication
    if (
      (path === '/register' ||
        path === '/register/es' ||
        path === '/login' ||
        path === '/login/es') &&
      !isUserLoggedIn
    ) {
      return;
    }

    // Account and Settings is signed-in only, same gate as Favorites
    // without a share link (2026-12-11).
    if (path === '/account' || path === '/account/es') {
      if (!isUserLoggedIn) {
        router.push(path === '/account/es' ? '/login/es' : '/login');
        return;
      }
    }

    // *** Favorites routes check ***
    // 2026-12-19: a share link used to open while signed out, then the
    // page showed the name and an empty list. Favorites, including a
    // share URL, now require login. After sign-in the visitor returns
    // to that share link.
    if (path.startsWith('/favorites')) {
      if (!isUserLoggedIn) {
        router.push(
          isFavoritesSharePath(asPath)
            ? favoritesShareLoginPath(asPath)
            : auth.chosenLanguage === 'es' || path.includes('/favorites/es')
            ? '/login/es'
            : '/login'
        );
        return;
      }
    }

    // Admin route logic (unchanged)
    if (isAdminRoute) {
      if (!isAdminLoggedIn) {
        if (path !== '/admin/register') {
          router.push('/admin/login');
        }
      } else {
        const isAdminTokenExpired = checkTokenExpiredStatus(true);
        if (isAdminTokenExpired) {
          try {
            await refetchToken(dispatch);
          } catch (error) {
            logout(true)(dispatch);
            router.push('/admin/login');
          }
        }
        if (path === '/admin/login') {
          router.push('/admin');
        }
      }
    } else {
      // For other (non-admin) pages
      // 2026-12-19: the short login cookie lasts one day. If it is gone
      // but the refresh cookie is still there, renew quietly so the
      // visitor stays signed in for about 30 days. Leftover email alone
      // must not count as signed in.
      const refreshCookie =
        typeof window !== 'undefined'
          ? Cookies.get('userRefreshToken')
          : undefined;
      const adminRefreshCookie =
        typeof window !== 'undefined'
          ? Cookies.get('adminRefreshToken')
          : undefined;
      if (!isUserLoggedIn && refreshCookie) {
        try {
          await refetchUserToken(dispatch, true);
          dispatch({
            type:
              auth.chosenLanguage === 'es'
                ? USER_LOGIN_SUCCESS_ES
                : USER_LOGIN_SUCCESS,
          });
        } catch {
          // Refresh failed; stay signed out.
        }
        return;
      }
      // 2026-12-20: an older Admin-only login may still have the admin
      // refresh cookie after the visitor access cookie expired. Restore
      // both sessions so the city hamburger and Radar stay in step.
      if (!isUserLoggedIn && adminRefreshCookie) {
        try {
          await refetchToken(dispatch, true);
          dispatch({ type: LOGIN_SUCCESS });
          dispatch({
            type:
              auth.chosenLanguage === 'es'
                ? USER_LOGIN_SUCCESS_ES
                : USER_LOGIN_SUCCESS,
          });
        } catch {
          // Refresh failed; stay signed out.
        }
        return;
      }

      // Allow access without login if not on login or register pages
      if (
        !isUserLoggedIn &&
        !path.includes('/login') &&
        !path.includes('/register')
      ) {
        return;
      }

      if (isUserLoggedIn) {
        const isUserTokenExpired = checkTokenExpiredStatus(false);
        if (isUserTokenExpired) {
          try {
            await refetchUserToken(dispatch);
          } catch (error) {
            logout(false)(dispatch);
            router.push('/login');
          }
        }
        // 2026-12-20: city pages used to renew only the visitor cookies.
        // Radar follows the admin session, so renew that too while the
        // city login lasts. Regular accounts stay without Radar.
        try {
          const me = await getCurrentUser();
          const usertype = me.data?.user?.usertype;
          if (cityPageRenewsAdminSession(true, usertype)) {
            const adminRefresh =
              typeof window !== 'undefined'
                ? Cookies.get('adminRefreshToken')
                : undefined;
            const adminMissing =
              typeof window !== 'undefined' && !Cookies.get('adminToken');
            if (
              adminMissing ||
              !isAdminLoggedIn ||
              checkTokenExpiredStatus(true)
            ) {
              if (adminRefresh || Cookies.get('userRefreshToken')) {
                await refetchToken(dispatch, true);
              }
            }
            if (
              !isAdminLoggedIn &&
              typeof window !== 'undefined' &&
              Cookies.get('adminToken')
            ) {
              dispatch({ type: LOGIN_SUCCESS });
            }
          } else if (
            isAdminLoggedIn ||
            (typeof window !== 'undefined' && Cookies.get('adminToken'))
          ) {
            Cookies.remove('adminToken');
            Cookies.remove('adminRefreshToken');
            Cookies.remove('adminTokenExpiry');
            dispatch({ type: LOGOUT });
          }
        } catch {
          // Keep the visitor session if the profile check fails.
        }
        if (path === '/login/es' || path.includes('login')) {
          // Deep links and explicit city URLs never hit this branch: only
          // the login pages bounce a signed-in visitor onward (LAF-232).
          const language = path === '/login/es' ? 'es' : 'en';
          let defaultCity = readUserDefaultCity();
          if (!defaultCity) {
            try {
              const res = await getCurrentUser();
              defaultCity = res.data?.user?.defaultCity || null;
              rememberUserDefaultCity(defaultCity);
            } catch {
              defaultCity = null;
            }
          }
          let storedReturn: string | null = null;
          try {
            storedReturn = sessionStorage.getItem(AUTH_RETURN_STORAGE_KEY);
          } catch {
            storedReturn = null;
          }
          const landing = signedInLandingPath(language, defaultCity);
          const nextPath = postLoginFavoritesPath(storedReturn, landing);
          if (nextPath !== landing) {
            try {
              sessionStorage.removeItem(AUTH_RETURN_STORAGE_KEY);
            } catch {
              // The share URL is already in hand if storage is blocked.
            }
          }
          router.push(nextPath);
        }
      }
    }
  }, [
    auth.isAdminLoggedIn,
    auth.isUserLoggedIn,
    router.pathname,
    dispatch,
    router.isReady,
  ]);

  useEffect(() => {
    const onStart = (url: string) => {
      const next = rememberAuthReturnPath(router.asPath, url);
      if (!next) return;
      try {
        sessionStorage.setItem(AUTH_RETURN_STORAGE_KEY, next);
      } catch {
        // Back still has a city fallback if storage is blocked.
      }
    };
    router.events.on('routeChangeStart', onStart);
    return () => {
      router.events.off('routeChangeStart', onStart);
    };
  }, [router.asPath, router.events]);

  useEffect(() => {
    checkAuthStatus();
  }, [checkAuthStatus]);

  return <>{children}</>;
};

export default AuthManager;
