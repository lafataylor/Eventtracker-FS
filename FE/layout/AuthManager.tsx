import { useRouter } from 'next/router';
import React, { ReactNode, useEffect, useCallback } from 'react';
import Cookies from 'js-cookie';
import { logout } from '../store/actions/auth';
import { useStore } from '../store/store';
import { checkTokenExpiredStatus } from '../utils/utils';
import { refetchToken } from '../services/lib/admin';
import { getCurrentUser, refetchUserToken } from '../services/lib/user';
import {
  USER_LOGIN_SUCCESS,
  USER_LOGIN_SUCCESS_ES,
} from '../store/actions/type';
import {
  readUserDefaultCity,
  rememberUserDefaultCity,
  signedInLandingPath,
} from '../utils/defaultCity';
import {
  AUTH_RETURN_STORAGE_KEY,
  rememberAuthReturnPath,
} from '../utils/authScreens';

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
    // We allow access if the URL contains query parameters (email and name)
    if (path.startsWith('/favorites')) {
      // Use asPath so that we can check the raw URL query string
      const hasEmailParam = asPath.includes('email=');
      const hasNameParam = asPath.includes('name=');
      if (hasEmailParam && hasNameParam) {
        // Allow access regardless of login
        return;
      } else if (!isUserLoggedIn) {
        // If on a favorites route without query params and not logged in, redirect to login.
        // You can adjust the language-specific redirect if needed.
        router.push(auth.chosenLanguage === 'es' ? '/login/es' : '/login');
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
          router.push(signedInLandingPath(language, defaultCity));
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
