// 2026-12-11: the public city-page login (/login, hamburger Login or Sign Up)
// posts to auth/userLogin/. That endpoint accepts an admin password and
// returns usertype, but the site only stored userToken. Radar is gated on
// adminToken / isAdminLoggedIn, so an owner who signed in on the city page
// looked logged in and still could not find Radar.
//
// Regular visitor login stays unchanged. /admin/login is unchanged.
// After a city-page admin login the person stays on the city site.

export const CITY_LOGIN_ADMIN_SESSION_KEY = 'adminSessionFromCityLogin';

export function usertypeStartsAdminSessionOnCityLogin(
  usertype: string | null | undefined
): boolean {
  return usertype === 'admin';
}

export function cityPageLogoutClearsAdminSession(
  createdByCityLogin: string | null | undefined
): boolean {
  return createdByCityLogin === '1';
}
