// City-page event lists must not paint the previous city’s flyers while the
// next city’s fetch is in flight. 2026-12-05 / LAF-185: locationName updates
// one render before the fetch effect runs, so without a sync reset the old
// thumbs stay on screen (and a late response from the previous city can
// overwrite the new one).

export type CityEventsBucketState = {
  todayEvents: null;
  tomorrowEvents: null;
  weekendEvents: null;
  weekEvents: null;
  yearEvents: null;
  lastYearEvents: null;
  filteredEvents: null;
  isFetchingEvents: true;
  isTodayLoading: true;
  isTomorrowLoading: true;
  isWeekendLoading: true;
  isWeekLoading: true;
  isYearLoading: true;
  isLastYearLoading: true;
};

/** Empty + loading flags to apply when the city slug changes. */
export function emptyCityEventsState(): CityEventsBucketState {
  return {
    todayEvents: null,
    tomorrowEvents: null,
    weekendEvents: null,
    weekEvents: null,
    yearEvents: null,
    lastYearEvents: null,
    filteredEvents: null,
    isFetchingEvents: true,
    isTodayLoading: true,
    isTomorrowLoading: true,
    isWeekendLoading: true,
    isWeekLoading: true,
    isYearLoading: true,
    isLastYearLoading: true,
  };
}

export function shouldResetCityEvents(
  eventsForLocation: string | null | undefined,
  locationName: string | null | undefined
): boolean {
  if (!locationName) return false;
  if (!eventsForLocation) return false;
  return eventsForLocation !== locationName;
}

/**
 * Ignore a section response when the city changed (or the effect cleaned up)
 * before the await finished. Prevents LA thumbs landing on a Berlin page.
 */
export function shouldApplyCityFetch(
  cancelled: boolean,
  fetchLocation: string,
  currentLocation: string
): boolean {
  if (cancelled) return false;
  return fetchLocation === currentLocation;
}
