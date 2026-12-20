// 2026-12-19: city-list hearts used leftover localStorage email, while a
// heart tap used the login cookie. Load favorites only for a signed-in
// visitor so the list and the tap agree. The short login cookie stays
// one day; the refresh cookie is what keeps the session for about 30 days.

export const USER_ACCESS_COOKIE_DAYS = 1;
export const USER_REFRESH_COOKIE_DAYS = 30;

export function shouldLoadCityFavorites(isUserLoggedIn: boolean): boolean {
  return isUserLoggedIn === true;
}
