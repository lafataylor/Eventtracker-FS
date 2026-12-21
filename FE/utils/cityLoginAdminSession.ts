// 2026-12-11: the public city-page login (/login, hamburger Login or Sign Up)
// posts to auth/userLogin/. That endpoint accepts an admin password and
// returns usertype. Admin usertype also starts the admin session so Radar
// can appear on the city page.
//
// 2026-12-20: the owner asked for one connected login. Admin login also
// starts the city-page visitor session. Signing out of either door signs
// out of both. City pages renew the admin session for the same 30 days as
// the city login. Regular accounts still do not get an admin session.

export const CITY_LOGIN_ADMIN_SESSION_KEY = 'adminSessionFromCityLogin';

// Same window as the city-page refresh cookie (USER_REFRESH_COOKIE_DAYS).
export const ADMIN_REFRESH_COOKIE_DAYS = 30;

export function usertypeStartsAdminSessionOnCityLogin(
  usertype: string | null | undefined
): boolean {
  return usertype === 'admin';
}

export function adminLoginStartsVisitorSession(): boolean {
  return true;
}

export function logoutClearsBothSessions(): boolean {
  return true;
}

export function cityPageRenewsAdminSession(
  isUserLoggedIn: boolean,
  usertype: string | null | undefined
): boolean {
  return isUserLoggedIn === true && usertype === 'admin';
}

// Kept so older notes still have a name for the marker. Logout no longer
// uses this: either door now clears both sessions.
export function cityPageLogoutClearsAdminSession(
  createdByCityLogin: string | null | undefined
): boolean {
  return createdByCityLogin === '1';
}
