import { useStore } from '../../store/store';
import React, { useState, useEffect, useMemo, useRef } from 'react';
import EventsSection from '../../components/Dashboard/EventsSection';
import TodayEventsSections from '../../components/Dashboard/TodayEventsSections';
import EventDetails from '../../components/Dashboard/EventDetails';
import { closePopup } from '../../store/actions/popup';
import { BiSortAlt2 } from 'react-icons/bi';
import EventService from '../../services/lib/event';
import {
  formatDate,
  displayLocationName,
  isSanFrancisco,
  locationSlugMatches,
  isStateCode,
  rememberLastCity,
} from '../../utils/utils';
import { eventIdFromQuery } from '../../utils/eventDetailDeepLink';
import { showEvent } from '../../store/actions/eventDetailsDialog';
import {
  fetchAllLocations,
  resolveHeaderLocations,
} from '../../utils/locations';
import {
  eventSpanOverlapsWindow,
  eventStillVisibleAfterEnd,
} from '../../utils/eventDateSpan';
import { Option } from '../../interface/filterInterface';
import { Constants } from '../../utils/constants';
import { Event } from '../../interface/objects/simpleObject';
import SearchBar from '../../components/SearchBar';
import SortOverlay from '../../components/SortOverlay';
import ActionDialog from '../../components/overlay/ActionDialog';
import LoadingDialog from '../../components/overlay/LoadingDialog';
import DashboardFilter from '../../components/Filter/DashboardFilter';
import { FaChevronDown, FaTimes } from 'react-icons/fa';
import { useRouter } from 'next/router';
import { logout } from '../../store/actions/auth';
import Image from 'next/image';
import UserDropdown from '../../components/Dashboard/UserDropdown';
import LocationDropdown from '../../components/Dashboard/LocationDropdown';
import ViewModeToggle from '../../components/Dashboard/ViewModeToggle';
import { useViewMode } from '../../utils/viewMode';
import {
  SITE_TIME_ZONE,
  SITE_WEEKDAY_NAMES,
  getSiteCalendarParts,
  siteCalendarDate,
  siteWeekdaySubtitle,
} from '../../utils/siteTime';
import {
  fetchServedCities,
  timezoneForServedCity,
} from '../../utils/servedCities';
import Head from 'next/head';
import { GetServerSideProps, NextPage } from 'next';
import { resetSearch } from '../../store/actions/search';
import {
  emptyCityEventsState,
  shouldApplyCityFetch,
  shouldResetCityEvents,
} from '../../utils/cityEventsReset';

interface LocationPageProps {
  locationName: string;
  locations: string[];
}

const LocationPage: NextPage<LocationPageProps> = ({ locationName, locations: initialLocations }) => {
  const [state, dispatch] = useStore();
  const router = useRouter();
  // const { 'location-name': locationName } = router.query; // We get this from props now
  const { search, loader, actionDialog, auth } = state;

  const [sort, setSort] = useState<Option>({ value: '', label: 'None' });
  const [showSortOverlay, setShowSortOverlay] = useState(false);

  const [isFetchingEvents, setIsFetchingEvents] = useState(true);
  const [isTodayLoading, setIsTodayLoading] = useState(true);
  const [isTomorrowLoading, setIsTomorrowLoading] = useState(true);
  const [isWeekendLoading, setIsWeekendLoading] = useState(true);
  const [isWeekLoading, setIsWeekLoading] = useState(true);
  const [isYearLoading, setIsYearLoading] = useState(true);
  const [isLastYearLoading, setIsLastYearLoading] = useState(true);

  const [todayEvents, setTodayEvents] = useState<Event[] | null>(null);
  const [tomorrowEvents, setTomorrowEvents] = useState<Event[] | null>(null);
  const [weekendEvents, setWeekendEvents] = useState<Event[] | null>(null);
  const [weekEvents, setWeekEvents] = useState<Event[] | null>(null);
  const [yearEvents, setYearEvents] = useState<Event[] | null>(null);
  const [lastYearEvents, setLastYearEvents] = useState<Event[] | null>(null);
  const [lastClickedSection, setLastClickedSection] = useState<string>('');
  // Tracks which city the buckets above belong to. When locationName flips,
  // reset during render so the previous city's flyers never paint (LAF-185).
  const [eventsForLocation, setEventsForLocation] = useState(locationName);

  const [filteredEvents, setFilteredEvents] = useState<Event[] | null>(null);
  const [userFirstName, setUserFirstName] = useState<string | null>(null);
  const [userLastName, setUserLastName] = useState<string | null>(null);

  const [activeDropdown, setActiveDropdown] = useState<string>('');
  const [locations, setLocations] = useState<string[]>(initialLocations);

  const [viewMode, setViewMode] = useViewMode(!!auth.isAdminLoggedIn);
  const [showSignupToast, setShowSignupToast] = useState(false);
  const [showBackdropBlur, setShowBackdropBlur] = useState(false);

  // Add longPressRef and touchTimeoutRef
  const longPressRef = useRef(false);
  const touchTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  // Replace with lastTapTimestamp ref for double tap detection
  const lastTapTimestampRef = useRef(0);

  // Add configurable delay for signup toast (in milliseconds)
  const SIGNUP_TOAST_DELAY = 60000;

  useEffect(() => {
    setUserFirstName(localStorage.getItem('userFirstName'));
    setUserLastName(localStorage.getItem('userLastName'));
  }, []);

  const [appliedFilters, setAppliedFilters] = useState({
    date: null,
    price: null,
    location: '',
    offerings: '',
  });

  const [mounted, setMounted] = useState(false);
  // City clock: empty timezone keeps Pacific until the registry answers.
  const [cityTimeZone, setCityTimeZone] = useState(SITE_TIME_ZONE);

  useEffect(() => {
    let cancelled = false;
    const cached = timezoneForServedCity(String(locationName || ''));
    setCityTimeZone(cached || SITE_TIME_ZONE);
    fetchServedCities().then((rows) => {
      if (cancelled) return;
      const zone = timezoneForServedCity(String(locationName || ''), rows);
      setCityTimeZone(zone || SITE_TIME_ZONE);
    });
    return () => {
      cancelled = true;
    };
  }, [locationName]);

  useEffect(() => {
    // Same default view on mobile and desktop (big flyer cards).
    setMounted(true);
  }, []);

  useEffect(() => {
    setLocations(initialLocations);
  }, [initialLocations]);

  // Sync reset: one frame of old-city thumbs is enough to feel "stuck".
  if (shouldResetCityEvents(eventsForLocation, locationName)) {
    setEventsForLocation(locationName);
    const empty = emptyCityEventsState();
    setTodayEvents(empty.todayEvents);
    setTomorrowEvents(empty.tomorrowEvents);
    setWeekendEvents(empty.weekendEvents);
    setWeekEvents(empty.weekEvents);
    setYearEvents(empty.yearEvents);
    setLastYearEvents(empty.lastYearEvents);
    setFilteredEvents(empty.filteredEvents);
    setIsFetchingEvents(empty.isFetchingEvents);
    setIsTodayLoading(empty.isTodayLoading);
    setIsTomorrowLoading(empty.isTomorrowLoading);
    setIsWeekendLoading(empty.isWeekendLoading);
    setIsWeekLoading(empty.isWeekLoading);
    setIsYearLoading(empty.isYearLoading);
    setIsLastYearLoading(empty.isLastYearLoading);
  }

  // Always refetch on mount / when SSR props change. Stale cached props can
  // omit newly registered cities (e.g. tokyo) even though /event/locations/
  // already returns them — length>0 used to skip the client refresh.
  useEffect(() => {
    let cancelled = false;

    fetchAllLocations()
      .then((fetched) => {
        if (cancelled) return;
        setLocations((prev) => resolveHeaderLocations(prev, fetched));
      })
      .catch(() => {});

    return () => {
      cancelled = true;
    };
  }, [initialLocations]);

  // Debug effect to see when locationName changes
  useEffect(() => {
    console.log('Location Name changed:', locationName);
    console.log('Router Query:', router.query);
    console.log('Router Pathname:', router.pathname);
  }, [locationName, router.query, router.pathname]);

  // Keep lastCity in sync on every city page view so Favorites / share-close
  // restore Tokyo after an LA → Tokyo hop (LAF-183).
  useEffect(() => {
    rememberLastCity(locationName);
  }, [locationName]);

  // /event/share/:id redirects here with ?event=:id — open the in-app sheet
  // on this city page instead of nesting Home under the share route.
  useEffect(() => {
    if (!router.isReady) return;
    const id = eventIdFromQuery(router.query);
    if (!id) return;

    let cancelled = false;
    EventService.getEvent({ id })
      .then((res) => {
        if (cancelled || res.status !== 200 || !res.data) return;
        showEvent({
          ...(res.data as Event),
          viewing_language: 'en',
        })(dispatch);
        const body = document.querySelector('body');
        if (body != null) body.style.overflow = 'hidden';
      })
      .catch(() => {});

    return () => {
      cancelled = true;
    };
  }, [router.isReady, router.query.event, dispatch]);

  // Show signup toast for non-logged in users
  useEffect(() => {
    if (mounted && !auth.isUserLoggedIn) {
      // Check if toast has been shown in this session
      const hasShownToast = localStorage.getItem('signupToastShown');
      
      if (!hasShownToast) {
        // Set a timeout to show the toast after the configured delay
        const timer = setTimeout(() => {
          setShowSignupToast(true);
          setShowBackdropBlur(true);
          
          // Mark that the toast has been shown in this session
          localStorage.setItem('signupToastShown', 'true');
        }, SIGNUP_TOAST_DELAY);
        
        return () => clearTimeout(timer);
      }
    }
  }, [mounted, auth.isUserLoggedIn]);

  const allLocationEvents = useMemo(() => {
    const events = [
      ...(todayEvents ?? []),
      ...(weekEvents ?? []),
      ...(yearEvents ?? []),
      ...(lastYearEvents ?? []),
    ];
    const uniqueEvents: Event[] = Array.from(
      new Set(events.map((event) => event.id))
    ).map((id) => events.find((event) => event.id === id)) as Event[];
    return uniqueEvents;
  }, [todayEvents, weekEvents, yearEvents, lastYearEvents]);

  const filterEventsByLocation = (
    events: Event[],
    location: string
  ): Event[] => {
    if (!events || !location) return events || [];
    const decodedLocationName = decodeURIComponent(location);

    return events.filter((event) => {
      if (decodedLocationName === 'general') {
        return !event.poster.forLocation;
      }
      
      if (!event.poster.forLocation && !event.forLocation) return false;
      
      const eventLocations = event.forLocation
        ? event.forLocation
            .split(',')
            .map(loc => loc.trim())
        : (event.poster.forLocation
            ? event.poster.forLocation
                .split(',')
                .map(loc => loc.trim())
            : []);

      // Dashless URL /losangeles matches stored "Los Angeles" and old /los-angeles.
      return eventLocations.some(loc =>
        locationSlugMatches(loc, decodedLocationName)
      );
    });
  };

  useEffect(() => {
    let cancelled = false;
    const fetchLocation = locationName as string;
    const currentTimeHour = getSiteCalendarParts(new Date(), cityTimeZone).hour;

    // Drop search results from the previous city so they cannot sit on top.
    resetSearch()(dispatch);

    const applyIfCurrent = () =>
      shouldApplyCityFetch(cancelled, fetchLocation, locationName as string);

    const fetchEvents = async () => {
      if (!locationName) return;
      setIsFetchingEvents(true);
      setIsTodayLoading(true);
      setIsTomorrowLoading(true);
      setIsWeekendLoading(true);
      setIsWeekLoading(true);
      setIsYearLoading(true);
      setIsLastYearLoading(true);

      // City calendar day — today / weekday / 5 AM follow this city's zone.
      const today = siteCalendarDate(new Date(), cityTimeZone);
      const todayDayOfWeek = getSiteCalendarParts(new Date(), cityTimeZone).dayOfWeek;
      const feedCity = String(locationName || '');
      const yesterdaysDate = new Date(today);
      yesterdaysDate.setDate(today.getDate() - 1);
      const tomorrow = new Date(today);
      tomorrow.setDate(today.getDate() + 1);
      const weekStart = new Date(today);
      weekStart.setDate(today.getDate() + 1);
      const weekEnd = new Date(today);
      weekEnd.setDate(today.getDate() + 6);
      const weekendStart = new Date(today);
      weekendStart.setDate(
        todayDayOfWeek === 0
          ? today.getDate()
          : today.getDate() + (6 - todayDayOfWeek)
      );
      const weekendEnd = new Date(weekendStart);
      weekendEnd.setDate(
        todayDayOfWeek === 0 ? today.getDate() : weekendStart.getDate() + 1
      );
      const yearEnd = new Date(today);
      yearEnd.setDate(today.getDate() + 365);
      const lastYearStart = new Date(today);
      lastYearStart.setDate(today.getDate() - 365);
      const lastYearEnd = new Date(today);
      lastYearEnd.setDate(today.getDate() - 1);

      try {
        const location = fetchLocation;
        try {
          const todayData =
            currentTimeHour >= 5
              ? await EventService.getEventByDate({
                  date: formatDate(today),
                  city: feedCity,
                })
              : await EventService.getEventByDateRange({
                  start: formatDate(yesterdaysDate),
                  end: formatDate(today),
                  city: feedCity,
                });
          if (!applyIfCurrent()) return;
          setTodayEvents(filterEventsByLocation(todayData.data.data, location));
          setIsTodayLoading(false);
        } catch (error) {
          console.error('Fetching today events failed:', error);
          if (applyIfCurrent()) setIsTodayLoading(false);
        }

        try {
          // Overnight prior-day spillover is split in TodayEventsSections
          // ("Earlier tonight"); do not fold tomorrow's early-AM clocks into
          // Today (that path was sifted back out — LAF-177).
          const tomorrowData = await EventService.getEventByDate({
            date: formatDate(tomorrow),
            city: feedCity,
          });
          if (!applyIfCurrent()) return;
          setTomorrowEvents(
            filterEventsByLocation(tomorrowData.data.data, location)
          );
          setIsTomorrowLoading(false);
        } catch (error) {
          console.error('Fetching tomorrow events failed:', error);
          if (applyIfCurrent()) setIsTomorrowLoading(false);
        }

        try {
          const weekendData = await EventService.getEventByDateRange({
            start: formatDate(weekendStart),
            end: formatDate(weekendEnd),
            city: feedCity,
          });
          if (!applyIfCurrent()) return;
          setWeekendEvents(
            filterEventsByLocation(weekendData.data.data, location)
          );
          setIsWeekendLoading(false);
        } catch (error) {
          console.error('Fetching weekend events failed:', error);
          if (applyIfCurrent()) setIsWeekendLoading(false);
        }

        try {
          const weekData = await EventService.getEventByDateRange({
            start: formatDate(weekStart),
            end: formatDate(weekEnd),
            city: feedCity,
          });
          if (!applyIfCurrent()) return;
          setWeekEvents(filterEventsByLocation(weekData.data.data, location));
          setIsWeekLoading(false);
        } catch (error) {
          console.error('Fetching week events failed:', error);
          if (applyIfCurrent()) setIsWeekLoading(false);
        }

        try {
          const yearData = await EventService.getEventByDateRange({
            start: formatDate(today),
            end: formatDate(yearEnd),
            city: feedCity,
          });
          if (!applyIfCurrent()) return;
          setYearEvents(filterEventsByLocation(yearData.data.data, location));
          setIsYearLoading(false);
        } catch (error) {
          console.error('Fetching year events failed:', error);
          if (applyIfCurrent()) setIsYearLoading(false);
        }

        try {
          const lastYearData = await EventService.getEventByDateRange({
            start: formatDate(lastYearStart),
            end: formatDate(lastYearEnd),
            city: feedCity,
          });
          if (!applyIfCurrent()) return;
          setLastYearEvents(
            filterEventsByLocation(lastYearData.data.data, location)
          );
          setIsLastYearLoading(false);
        } catch (error) {
          console.error('Fetching last year events failed:', error);
          if (applyIfCurrent()) setIsLastYearLoading(false);
        }

        if (applyIfCurrent()) setIsFetchingEvents(false);
      } catch (error) {
        console.error('Fetching events failed:', error);
        if (!applyIfCurrent()) return;
        setIsFetchingEvents(false);
        setIsTodayLoading(false);
        setIsTomorrowLoading(false);
        setIsWeekendLoading(false);
        setIsWeekLoading(false);
        setIsYearLoading(false);
        setIsLastYearLoading(false);
      }
    };

    fetchEvents();
    return () => {
      cancelled = true;
    };
  }, [locationName, cityTimeZone]);

  const sortListByProperty = (
    sortValue: string,
    list: Event[] | null
  ): Event[] | null => {
    if (!list || sortValue === '') return list;

    const underscoreIndex = sortValue.lastIndexOf('_');
    if (underscoreIndex === -1) {
      console.error('Invalid sort value:', sortValue);
      return list;
    }

    const field = sortValue.substring(0, underscoreIndex);
    const direction = sortValue.substring(underscoreIndex + 1);

    const getResolvedName = (event: Event): string => {
      const Constants = { delimiter: ',' };
      const getValue = (
        value: string | null,
        fallback1: string | null = null,
        fallback2: string | null = null
      ) => {
        if (value && value.trim() !== '') {
          return value.split(Constants.delimiter)[0];
        }
        if (fallback1 && fallback1.trim() !== '') {
          return fallback1.split(Constants.delimiter)[0];
        }
        if (fallback2 && fallback2.trim() !== '') {
          return fallback2.split(Constants.delimiter)[0];
        }
        return '...';
      };
      return getValue(event.name, event.artist, event.promoter).toLowerCase();
    };

    return [...list].sort((a, b) => {
      let valA: any, valB: any;

      switch (field) {
        case 'timestamp':
        case 'start_date':
        case 'end_date':
        case 'created_at':
        case 'date':
          const dateA = new Date(a[field]);
          const timeA = a.start_time || '23:59:59';
          const dateB = new Date(b[field]);
          const timeB = b.start_time || '23:59:59';

          const combinedDateTimeA = new Date(
            dateA.toDateString() + ' ' + timeA
          );
          const combinedDateTimeB = new Date(
            dateB.toDateString() + ' ' + timeB
          );

          valA = combinedDateTimeA;
          valB = combinedDateTimeB;
          break;
        case 'name':
          valA = getResolvedName(a);
          valB = getResolvedName(b);
          return direction === 'asc'
            ? valA.localeCompare(valB)
            : valB.localeCompare(valA);
        case 'price':
          const parsePrice = (price: string | null): number => {
            if (!price) return 0;
            price = price.toLowerCase().trim();
            if (price === 'no cover' || price === 'free') return 0;
            const numericPriceStr = price.replace(/[^0-9.]/g, '');
            return isNaN(parseFloat(numericPriceStr))
              ? 0
              : parseFloat(numericPriceStr);
          };
          valA = parsePrice(a[field]);
          valB = parsePrice(b[field]);
          break;
        default:
          console.error('No valid sorting field provided:', field);
          return 0;
      }
      return direction === 'asc' ? valA - valB : valB - valA;
    });
  };

  const sortedEvents: Event[] | null = useMemo(() => {
    const eventsToSort = filteredEvents ?? [
      ...(todayEvents ?? []),
      ...(weekEvents ?? []),
      ...(yearEvents ?? []),
      ...(lastYearEvents ?? []),
    ];

    const uniqueEventsToSort: Event[] = Array.from(
      new Set(eventsToSort.map((event) => event.id))
    ).map((id) => eventsToSort.find((event) => event.id === id)) as Event[];

    // Apply default sorting by event date if no sort value is provided
    return sort?.value
      ? sortListByProperty(sort.value, uniqueEventsToSort)
      : sortListByProperty('start_date_asc', uniqueEventsToSort);
  }, [
    filteredEvents,
    todayEvents,
    weekEvents,
    yearEvents,
    lastYearEvents,
    sort?.value,
  ]);

  const applyFilters = (events: Event[], filters: any) => {
    let filteredEvents = events;

    if (filters.date) {
      const { from, to } = filters.date;
      filteredEvents = filteredEvents.filter((event) => {
        const eventStart = new Date(event.start_date).setHours(0, 0, 0, 0);
        const eventEnd = event.end_date
          ? new Date(event.end_date).setHours(23, 59, 59, 999)
          : eventStart;

        const filterFrom = new Date(from).setHours(0, 0, 0, 0);
        const filterTo = to
          ? new Date(to).setHours(23, 59, 59, 999)
          : filterFrom;

        //return eventStart >= filterFrom && eventEnd <= filterTo;
        return eventStart >= filterFrom && eventStart <= filterTo;
      });
    }

    if (filters.price) {
      const [min, max] = filters.price;

      filteredEvents = filteredEvents.filter((event) => {
        let eventPrice = 0; // Default to 0

        if (event.price !== null && event.price !== undefined) {
          const priceStr = event.price.toLowerCase().trim();
          if (priceStr === 'no cover' || priceStr === 'free') {
            eventPrice = 0;
          } else {
            // Remove dollar sign and other non-numeric characters
            const numericPriceStr = priceStr.replace(/[^0-9.]/g, '');
            if (!isNaN(parseFloat(numericPriceStr))) {
              eventPrice = parseFloat(numericPriceStr);
            } else {
              console.warn(
                `Unexpected price format: "${event.price}" for event ID: ${event.id}`
              );
            }
          }
        }

        return eventPrice >= min && eventPrice <= max;
      });
    }

    if (filters.location) {
      const location = filters.location.toLowerCase();
      filteredEvents = filteredEvents.filter((event) => {
        if (isStateCode(location)) {
          return event.venue?.state?.toLowerCase() === location; // Exact match for state code
        } else {
          return event.venue?.city?.toLowerCase().includes(location); // Partial match for city
        }
      });
    }

    if (filters.offerings) {
      filteredEvents = filteredEvents.filter((event) =>
        // offering is null for ~42% of events since the structured extractor
        // shipped. An unguarded .toLowerCase() here crashed the whole app on
        // the first keystroke in the offerings box (2026-09-01 outage class):
        // a null offering simply does not match the filter.
        (event.offering ?? '').toLowerCase().includes(filters.offerings.toLowerCase())
      );
    }

    if (filters.genres) {
      filteredEvents = filteredEvents.filter((event) =>
        (event.genres ?? '').toLowerCase().includes(filters.genres.toLowerCase())
      );
    }

    return filteredEvents;
  };

  const handleFilterChange = (filters: any) => {
    setAppliedFilters(filters);
    if (Object.keys(filters).length === 0 && filters.constructor === Object) {
      setFilteredEvents(null);
      return;
    }

    const allEvents = [
      ...(todayEvents ?? []),
      ...(weekEvents ?? []),
      ...(yearEvents ?? []),
      ...(lastYearEvents ?? []),
    ];

    const filtered = applyFilters(allEvents, filters);

    const uniqueFilteredEvents: Event[] = Array.from(
      new Set(filtered.map((event) => event.id))
    ).map((id) => filtered.find((event) => event.id === id)) as Event[];

    const sortedFilteredEvents = sortListByProperty(
      sort.value || 'start_date_asc',
      uniqueFilteredEvents
    );

    setFilteredEvents(sortedFilteredEvents);
    setShowSortOverlay(false); // Close the sort dropdown
  };

  const searchSortedFilteredEvents = useMemo(() => {
    return filteredEvents && search.eventResults
      ? sortListByProperty(
          sort.value,
          filteredEvents.filter((event) =>
            search.eventResults?.find(
              (searchEvent: Event) => searchEvent.id === event.id
            )
          )
        )
      : search.eventResults && sort.value
      ? sortListByProperty(sort.value, search.eventResults)
      : filteredEvents
      ? sortListByProperty(sort.value, filteredEvents)
      : sortListByProperty('start_date_asc', [
          ...(todayEvents ?? []),
          ...(weekEvents ?? []),
          ...(yearEvents ?? []),
          ...(lastYearEvents ?? []),
        ]);
  }, [filteredEvents, search.eventResults, sort.value]);

  const handleLogout = () => {
    logout(false)(dispatch);
    router.push('/login');
  };

  const highlightedFields = {
    isNameActive: search.show || sort.value.includes('name'),
    isDateActive: !!appliedFilters.date || sort.value.includes('timestamp'),
    isPriceActive: !!appliedFilters.price || sort.value.includes('price'),
    isLocationActive: !!appliedFilters.location,
  };

  const isDateFilter = appliedFilters.date;

  const getSiftedEvents = (
    events: Event[] | null,
    sectionType:
      | 'todayEvents'
      | 'tomorrowEvents'
      | 'weekendEvents'
      | 'weekEvents'
      | 'yearEvents'
      | 'pastEvents'
      | 'specificDayEvents'
      | 'nextWeekEvents'
      | 'afterNextWeekEvents',
    filters: typeof appliedFilters,
    specificDay?: number
  ): Event[] | null => {
    if (!events) return null;

    let filteredEvents = events;

    const siteNow = getSiteCalendarParts(new Date(), cityTimeZone);
    const today = siteCalendarDate(new Date(), cityTimeZone);
    const yesterday = new Date(today);
    yesterday.setDate(today.getDate() - 1);
    const yesterdayMidnight = new Date(
      yesterday.getFullYear(),
      yesterday.getMonth(),
      yesterday.getDate(),
      0,
      0,
      0,
      0
    ).getTime();

    const todayMidnight = today.getTime();

    const endOfToday = new Date(
      today.getFullYear(),
      today.getMonth(),
      today.getDate(),
      23,
      59,
      59,
      999
    ).getTime();

    const currentTimeHour = siteNow.hour;

    switch (sectionType) {
      case 'todayEvents': {
        const windowStart =
          currentTimeHour < 5 ? yesterdayMidnight : todayMidnight;
        const windowEnd = endOfToday;
        // Clock ends leave one hour after end_time; Late/date-only keep the
        // overnight window above (LAF-88 — matches API drop_past_clock_ends).
        filteredEvents = filteredEvents.filter(
          (event) =>
            eventSpanOverlapsWindow(event, windowStart, windowEnd) &&
            eventStillVisibleAfterEnd(event, new Date(), cityTimeZone)
        );
        break;
      }

      case 'tomorrowEvents': {
        const tomorrowStart = todayMidnight + 24 * 60 * 60 * 1000;
        const tomorrowEnd = endOfToday + 24 * 60 * 60 * 1000;
        filteredEvents = filteredEvents.filter((event) =>
          eventSpanOverlapsWindow(event, tomorrowStart, tomorrowEnd)
        );
        break;
      }

      case 'specificDayEvents':
        if (specificDay !== undefined) {
          const currentDayOfWeek = siteNow.dayOfWeek;
          let daysToAdd = specificDay - currentDayOfWeek;
          if (daysToAdd <= 0) daysToAdd += 7;

          const specificDayStart =
            todayMidnight + daysToAdd * 24 * 60 * 60 * 1000;
          const specificDayEnd = specificDayStart + 24 * 60 * 60 * 1000 - 1;

          filteredEvents = filteredEvents.filter((event) =>
            eventSpanOverlapsWindow(event, specificDayStart, specificDayEnd)
          );
        }
        break;

      case 'nextWeekEvents': {
        const currentDayOfWeek = siteNow.dayOfWeek;
        const daysUntilNextMonday =
          currentDayOfWeek === 0 ? 1 : 8 - currentDayOfWeek;
        const nextMondayStart =
          todayMidnight + daysUntilNextMonday * 24 * 60 * 60 * 1000;
        const nextSundayEnd =
          nextMondayStart + 6 * 24 * 60 * 60 * 1000 + 24 * 60 * 60 * 1000 - 1;

        filteredEvents = filteredEvents.filter((event) =>
          eventSpanOverlapsWindow(event, nextMondayStart, nextSundayEnd)
        );
        break;
      }

      case 'afterNextWeekEvents': {
        const currentDayOfWeek = siteNow.dayOfWeek;
        const daysUntilNextMonday =
          currentDayOfWeek === 0 ? 1 : 8 - currentDayOfWeek;
        const nextMondayStart =
          todayMidnight + daysUntilNextMonday * 24 * 60 * 60 * 1000;
        const afterNextMondayStart =
          nextMondayStart + 7 * 24 * 60 * 60 * 1000;

        filteredEvents = filteredEvents.filter((event) =>
          eventSpanOverlapsWindow(
            event,
            afterNextMondayStart,
            Number.MAX_SAFE_INTEGER
          )
        );
        break;
      }

      case 'weekendEvents': {
        const weekendStart = todayMidnight + 24 * 60 * 60 * 1000;
        const weekendEnd = endOfToday + 24 * 60 * 60 * 1000;
        filteredEvents = filteredEvents.filter((event) =>
          eventSpanOverlapsWindow(event, weekendStart, weekendEnd)
        );
        break;
      }

      case 'weekEvents': {
        const startOfTomorrow = todayMidnight + 24 * 60 * 60 * 1000;
        const endOfWeek = startOfTomorrow + 6 * 24 * 60 * 60 * 1000;
        filteredEvents = filteredEvents.filter((event) =>
          eventSpanOverlapsWindow(event, startOfTomorrow, endOfWeek - 1)
        );
        break;
      }

      case 'yearEvents':
        filteredEvents = filteredEvents.filter(
          (event) => new Date(event.start_date) > today
        );
        break;

      case 'pastEvents': {
        const y = new Date(yesterday);
        const yesterdayEnd = new Date(
          y.getFullYear(),
          y.getMonth(),
          y.getDate(),
          23,
          59,
          59,
          999
        ).getTime();
        filteredEvents = filteredEvents.filter((event) =>
          eventSpanOverlapsWindow(event, yesterdayMidnight, yesterdayEnd)
        );
        break;
      }

      default:
        return null;
    }

    // Apply any additional filters
    filteredEvents = applyFilters(filteredEvents, filters);

    return filteredEvents;
  };

  const [isNavbarVisible, setIsNavbarVisible] = useState(true);
  const [lastScrollY, setLastScrollY] = useState(0);
  const [isAtTop, setIsAtTop] = useState(true);

  const formattedLocationName = useMemo(() => {
    return displayLocationName(locationName, locations);
  }, [locationName, locations]);

  useEffect(() => {
    const handleScroll = () => {
      const currentScrollY = window.scrollY;
      setIsAtTop(currentScrollY <= 100);
      if (currentScrollY <= 100) {
        setIsNavbarVisible(true); // Show navbar at the top
      } else if (currentScrollY < lastScrollY) {
        setIsNavbarVisible(true); // Show navbar on scroll up
      } else {
        setIsNavbarVisible(false); // Hide navbar on scroll down
      }
      setLastScrollY(currentScrollY);
    };

    window.addEventListener('scroll', handleScroll);
    return () => {
      window.removeEventListener('scroll', handleScroll);
    };
  }, [lastScrollY]);

  return (
    <div
      className="py-5 font-montserrat h-full bg-midnight relative"
      onClick={() => {
        closePopup()(dispatch);
      }}
    >
      {/* Backdrop blur overlay */}
      {showBackdropBlur && (
        <div 
          className="fixed inset-0 bg-black bg-opacity-30 backdrop-blur-sm z-40"
          onClick={() => {
            setShowSignupToast(false);
            setShowBackdropBlur(false);
          }}
        />
      )}
      
      {/* Remove the invisible backdrop since we're keeping blur while modal is visible */}
      <Head key={Array.isArray(locationName) ? locationName[0] || 'default' : locationName || 'default'}>
        <title>
          {locationName
            ? `lafaslist | ${formattedLocationName}`
            : "lafaslist"}
        </title>
        <meta
          name="description"
          content="A curated list of events in a few of my favorite cities around the world."
        />
        <link rel="icon" href="/favicon.ico" />
        
        {/* Always render meta tags, but with conditional content */}
        <link rel="canonical" href={locationName ? `https://lafaslist.com/${locationName}` : 'https://lafaslist.com'} />
        
        {/* Open Graph Meta Tags */}
        <meta property="og:title" content={locationName ? `lafaslist | ${formattedLocationName}` : "lafaslist"} />
        <meta property="og:description" content="A curated list of events in a few of my favorite cities around the world." />
        <meta property="og:image" content={isSanFrancisco(locationName) ? '/sf_social_share_preview.jpg' : '/social_share_preview.jpg'} />
        <meta property="og:image:width" content="1200" />
        <meta property="og:image:height" content="630" />
        <meta property="og:image:alt" content={isSanFrancisco(locationName) ? 'San Francisco Events on Lafa\'s List' : 'Events on Lafa\'s List'} />
        <meta property="og:url" content={locationName ? `https://lafaslist.com/${locationName}` : 'https://lafaslist.com'} />
        <meta property="og:type" content="website" />
        <meta property="og:site_name" content="lafaslist" />
        
        {/* Twitter Meta Tags */}
        <meta name="twitter:title" content={locationName ? `lafaslist | ${formattedLocationName}` : "lafaslist"} />
        <meta name="twitter:description" content="A curated list of events in a few of my favorite cities around the world." />
        <meta name="twitter:image" content={isSanFrancisco(locationName) ? '/sf_social_share_preview.jpg' : '/social_share_preview.jpg'} />
        <meta name="twitter:card" content="summary_large_image" />
      </Head>
      <nav
        // z-50: Google Maps / Radar stacking must not cover the city switcher
        // (owner could not hop CDMX → LA while Radar was open, 2026-12-04).
        className={`fixed top-0 left-0 w-[100vw] flex md:flex-row flex-wrap flex-col gap-4 justify-between py-4 border-0 z-50 bg-midnight transition-transform duration-300 ex:gap-6 ex:mx-10 ex:ml-0 ex:pl-10 ex:py-6 ex:px-0 ex:pr-[56px] ${
          isNavbarVisible ? 'translate-y-0' : '-translate-y-full'
        } ${isAtTop ? 'border-0' : 'border-b-[2px] border-slate-black'}`}
      >
        {isAtTop && (
          <div className="px-6 ex:px-0 flex items-end text-mist-white justify-between md:hidden">
            <div className="flex items-end gap-4">
              <div className="w-[125px] overflow-hidden">
                <Image
                  className="max-w-none"
                  src="/images/wordMark.png"
                  alt="Lafa's List"
                  width={240}
                  height={80}
                />
              </div>
              <LocationDropdown
                currentLocation={locationName}
                formattedLocationName={formattedLocationName}
                locations={locations}
                setActiveDropdown={setActiveDropdown}
                resetDropdowns={activeDropdown !== 'location'}
              />
            </div>
            {/*<div className="hidden flex items-center">
              <FaChevronDown className="text-beaming-orange w-5 h-5" />
            </div>*/}
          </div>
        )}
        <div className="ex:px-0 px-6 font-normal text-mist-white items-end justify-between hidden md:flex mb-[-1px] gap-4 max-h-[40px]">
          <div className="flex items-end gap-4">
            <div className="w-[125px] overflow-hidden">
              <Image
                className="max-w-none"
                src="/images/wordMark.png"
                alt="Lafa's List"
                width={240}
                height={80}
              />
            </div>
            <LocationDropdown
              currentLocation={locationName}
              formattedLocationName={formattedLocationName}
              locations={locations}
              setActiveDropdown={setActiveDropdown}
              resetDropdowns={activeDropdown !== 'location'}
            />
          </div>
          {/*<div className="hidden flex items-center">
            <FaChevronDown className="text-beaming-orange w-3 h-3 -ml-2.5 mb-0.5" />
          </div>*/}
        </div>
        <div className="flex flex-1 justify-between md:justify-end gap-4 z-[2] pl-6 pr-0 max-w-[94vw] md:max-w-[calc(100vw-400px)] md:pr-6 ex:relative ex:px-0 ex:pr-0">
          <ViewModeToggle
            mode={viewMode}
            onChange={setViewMode}
            layout="desktop"
            className="hidden md:inline-flex"
          />
          <SearchBar
            forceShrink={
              Object.values(appliedFilters).filter(
                (value) => value !== null && value !== ''
              ).length
            }
            allEvents={allLocationEvents}
            forLocation={formattedLocationName}
          />
          <div className="flex items-center gap-2">
            <ViewModeToggle
              mode={viewMode}
              onChange={setViewMode}
              layout="mobile"
              className="md:hidden"
            />
            <DashboardFilter
              onFilterChange={handleFilterChange}
              appliedFilters={appliedFilters}
              hideSortOverlay={() => setShowSortOverlay(false)}
              setSort={setSort}
              sort={sort}
              events={[
                ...(todayEvents ?? []),
                ...(weekEvents ?? []),
                ...(yearEvents ?? []),
                ...(lastYearEvents ?? []),
              ]}
              locationName={locationName as string}
              setActiveDropdown={setActiveDropdown}
              resetDropdowns={activeDropdown != 'filter'}
              isHidden={!isNavbarVisible}
              isMobileShrunken={!isAtTop}
            />
            <button
              onClick={(e) => {
                e.stopPropagation();
                setShowSortOverlay((prev) => !prev);
                setActiveDropdown('sort');
              }}
              className={
                'ex:flex ml-2 hidden group items-center gap-2 hover:bg-mist-white border-solid border-[1px] px-3 py-1 rounded-lg relative overflow-clip text-mist-white border-slate-black bg-transparent-white' +
                (sort.value
                  ? ' opacity-100 bg-beaming-orange text-mist-white'
                  : '')
              }
            >
              <div
                className={
                  'w-full h-full absolute top-0 left-0 z-0 opacity-0 group-hover:opacity-100' +
                  (sort.value ? ' opacity-100 text-mist-white' : '')
                }
              ></div>
              <BiSortAlt2
                className={
                  'w-5 h-5 z-[1]  filter group-hover:!brightness-0' +
                  (sort?.value ? '  text-mist-white' : '')
                }
              />
              <span
                className={
                  'z-[1] flex items-center gap-2  filter group-hover:!brightness-0 ' +
                  (sort?.value ? '  text-mist-white' : '')
                }
              >
                Sort
                {sort.value && (
                  <FaTimes
                    onClick={(e) => {
                      e.stopPropagation();
                      setSort({ value: '', label: 'None' });
                    }}
                  />
                )}
              </span>
            </button>
            {activeDropdown === 'sort' ? (
              <SortOverlay
                hide={() => setShowSortOverlay(false)}
                value={sort}
                onChange={(newValue: any) => setSort(newValue as Option)}
                options={Constants.eventsSortingOptionsDashboard}
                isHidden={!isNavbarVisible}
              />
            ) : null}
            <div className="flex items-center">
              {mounted && auth.isUserLoggedIn && (
                <UserDropdown
                  isHomeSelected={true}
                  resetDropdowns={activeDropdown !== 'user'}
                  setActiveDropdown={setActiveDropdown}
                  language="en"
                  hideDropdown={!isNavbarVisible}
                />
              )}
            </div>
            {mounted && !auth.isUserLoggedIn && (
              <UserDropdown
                isHomeSelected={true}
                isLoggedOut={true}
                resetDropdowns={activeDropdown != 'user'}
                setActiveDropdown={setActiveDropdown}
                language="en"
                hideDropdown={!isNavbarVisible}
              />
            )}
          </div>
        </div>
      </nav>
      <div
        className={`h-0 ex:h-[${
          isAtTop ? '3' : '0'
        }px] mt-[100px] md:mt-[68px] mx-10 bg-gradient-to-r from-beaming-orange-light to-sacral-red`}
      />

      <main className="py-2 h-[91%] px-6 ex:p-10 ex:pt-6 ex:pb-0 flex flex-col gap-5 bg-midnight ">
        {search.show ? (
          <EventsSection
            key="searchEvents"
            title="Search Results"
            subTitle={`Showing ${
              filteredEvents
                ? searchSortedFilteredEvents?.length ?? 0
                : search.eventResults?.length ?? 0
            } event(s)`}
            events={
              filteredEvents ? searchSortedFilteredEvents : search.eventResults
            }
            searchQuery={search.query}
            isAlt={false}
            defaultIsExpanded={true}
            highlightedFields={highlightedFields}
            onClick={() => {}}
            isLoading={search.loading}
            viewMode={viewMode}
            locationName={locationName as string}
          />
        ) : isDateFilter && filteredEvents ? (
          <EventsSection
            key="filterEvents"
            title="Filtered Results"
            subTitle={`Showing ${filteredEvents.length} event(s)`}
            events={searchSortedFilteredEvents}
            isAlt={false}
            defaultIsExpanded={true}
            highlightedFields={highlightedFields}
            onClick={() => {}}
            isLoading={isFetchingEvents}
            viewMode={viewMode}
            locationName={locationName as string}
          />
        ) : (
          <>
            {(() => {
              // City zone so SSR and the browser agree on "(Monday)" vs
              // "(Tuesday)" and which day sections exist.
              const today = siteCalendarDate(new Date(), cityTimeZone);
              const todayMidnight = today.getTime();
              const dayOfWeek = getSiteCalendarParts(new Date(), cityTimeZone).dayOfWeek;
              const days = SITE_WEEKDAY_NAMES;
              const tomorrowDate = new Date(today);
              tomorrowDate.setDate(today.getDate() + 1);

              const sections = [];

              // Today (overnight: "Earlier tonight" + weekday day-name)
              sections.push(
                <TodayEventsSections
                  key="todayEvents"
                  todayTitle="Today"
                  events={getSiftedEvents(
                    sortedEvents,
                    'todayEvents',
                    appliedFilters
                  )}
                  isAlt={lastClickedSection !== 'today'}
                  highlightedFields={highlightedFields}
                  onClick={() => setLastClickedSection('today')}
                  isLoading={isTodayLoading}
                  viewMode={viewMode}
                  locationName={locationName as string}
                  language="en"
                  timeZone={cityTimeZone}
                />
              );

              // Tomorrow
              if (dayOfWeek !== 0) {
                // Not Sunday
                const tomorrowDay = dayOfWeek === 6 ? 0 : dayOfWeek + 1;
                sections.push(
                  <EventsSection
                    key="tomorrowEvents"
                    title="Tomorrow"
                    subTitle={siteWeekdaySubtitle(tomorrowDay)}
                    events={getSiftedEvents(
                      sortedEvents,
                      'tomorrowEvents',
                      appliedFilters
                    )}
                    sectionDayStartMs={new Date(
                      tomorrowDate.getFullYear(),
                      tomorrowDate.getMonth(),
                      tomorrowDate.getDate(),
                      0,
                      0,
                      0,
                      0
                    ).getTime()}
                    isAlt={lastClickedSection !== 'tomorrow'}
                    defaultIsExpanded={true}
                    highlightedFields={highlightedFields}
                    onClick={() => setLastClickedSection('tomorrow')}
                    isLoading={isTomorrowLoading}
                    viewMode={viewMode}
                    locationName={locationName as string}
                  />
                );
              }

              // Days of the week
              if (dayOfWeek === 1) {
                // Monday
                // Skip tomorrow (Tuesday, 2) and start from Wednesday (3)
                [3, 4, 5, 6, 0].forEach((day) => {
                  let daysToAdd = day - dayOfWeek;
                  if (daysToAdd <= 0) daysToAdd += 7;
                  const specificDayStart =
                    todayMidnight + daysToAdd * 24 * 60 * 60 * 1000;
                  sections.push(
                    <EventsSection
                      key={`day${day}Events`}
                      title={days[day]}
                      subTitle=""
                      events={getSiftedEvents(
                        sortedEvents,
                        'specificDayEvents',
                        appliedFilters,
                        day
                      )}
                      sectionDayStartMs={specificDayStart}
                      isAlt={lastClickedSection !== `day${day}`}
                      defaultIsExpanded={true}
                      highlightedFields={highlightedFields}
                      onClick={() => setLastClickedSection(`day${day}`)}
                      isLoading={isWeekLoading}
                      viewMode={viewMode}
                      locationName={locationName as string}
                    />
                  );
                });
              } else if (dayOfWeek === 2) {
                // Tuesday
                // Skip tomorrow (Wednesday, 3) and start from Thursday (4)
                [4, 5, 6, 0].forEach((day) => {
                  let daysToAdd = day - dayOfWeek;
                  if (daysToAdd <= 0) daysToAdd += 7;
                  const specificDayStart =
                    todayMidnight + daysToAdd * 24 * 60 * 60 * 1000;
                  sections.push(
                    <EventsSection
                      key={`day${day}Events`}
                      title={days[day]}
                      subTitle=""
                      events={getSiftedEvents(
                        sortedEvents,
                        'specificDayEvents',
                        appliedFilters,
                        day
                      )}
                      sectionDayStartMs={specificDayStart}
                      isAlt={lastClickedSection !== `day${day}`}
                      defaultIsExpanded={true}
                      highlightedFields={highlightedFields}
                      onClick={() => setLastClickedSection(`day${day}`)}
                      isLoading={isWeekLoading}
                      viewMode={viewMode}
                      locationName={locationName as string}
                    />
                  );
                });
              } else if (dayOfWeek === 3) {
                // Wednesday
                // Skip tomorrow (Thursday, 4) and start from Friday (5)
                [5, 6, 0].forEach((day) => {
                  let daysToAdd = day - dayOfWeek;
                  if (daysToAdd <= 0) daysToAdd += 7;
                  const specificDayStart =
                    todayMidnight + daysToAdd * 24 * 60 * 60 * 1000;
                  sections.push(
                    <EventsSection
                      key={`day${day}Events`}
                      title={days[day]}
                      subTitle=""
                      events={getSiftedEvents(
                        sortedEvents,
                        'specificDayEvents',
                        appliedFilters,
                        day
                      )}
                      sectionDayStartMs={specificDayStart}
                      isAlt={lastClickedSection !== `day${day}`}
                      defaultIsExpanded={true}
                      highlightedFields={highlightedFields}
                      onClick={() => setLastClickedSection(`day${day}`)}
                      isLoading={isWeekLoading}
                      viewMode={viewMode}
                      locationName={locationName as string}
                    />
                  );
                });
              } else if (dayOfWeek === 4) {
                // Thursday
                // Skip tomorrow (Friday, 5) and start from Saturday (6)
                [6, 0].forEach((day) => {
                  let daysToAdd = day - dayOfWeek;
                  if (daysToAdd <= 0) daysToAdd += 7;
                  const specificDayStart =
                    todayMidnight + daysToAdd * 24 * 60 * 60 * 1000;
                  sections.push(
                    <EventsSection
                      key={`day${day}Events`}
                      title={days[day]}
                      subTitle=""
                      events={getSiftedEvents(
                        sortedEvents,
                        'specificDayEvents',
                        appliedFilters,
                        day
                      )}
                      sectionDayStartMs={specificDayStart}
                      isAlt={lastClickedSection !== `day${day}`}
                      defaultIsExpanded={true}
                      highlightedFields={highlightedFields}
                      onClick={() => setLastClickedSection(`day${day}`)}
                      isLoading={isWeekLoading}
                      viewMode={viewMode}
                      locationName={locationName as string}
                    />
                  );
                });
              } else if (dayOfWeek === 5) {
                // Friday
                // Skip tomorrow (Saturday, 6) and only show Sunday (0)
                [0].forEach((day) => {
                  let daysToAdd = day - dayOfWeek;
                  if (daysToAdd <= 0) daysToAdd += 7;
                  const specificDayStart =
                    todayMidnight + daysToAdd * 24 * 60 * 60 * 1000;
                  sections.push(
                    <EventsSection
                      key={`day${day}Events`}
                      title={days[day]}
                      subTitle=""
                      events={getSiftedEvents(
                        sortedEvents,
                        'specificDayEvents',
                        appliedFilters,
                        day
                      )}
                      sectionDayStartMs={specificDayStart}
                      isAlt={lastClickedSection !== `day${day}`}
                      defaultIsExpanded={true}
                      highlightedFields={highlightedFields}
                      onClick={() => setLastClickedSection(`day${day}`)}
                      isLoading={isWeekLoading}
                      viewMode={viewMode}
                      locationName={locationName as string}
                    />
                  );
                });
              } else if (dayOfWeek === 6) {
                // Saturday
                // Don't show any specific days since tomorrow is Sunday
                // and it's handled by the "Tomorrow" section
                // No additional day sections needed
              }

              // Next Week
              sections.push(
                <EventsSection
                  key="nextWeekEvents"
                  title="Next Week"
                  subTitle=""
                  events={getSiftedEvents(
                    sortedEvents,
                    'nextWeekEvents',
                    appliedFilters
                  )}
                  isAlt={lastClickedSection !== 'nextWeek'}
                  defaultIsExpanded={true}
                  highlightedFields={highlightedFields}
                  onClick={() => setLastClickedSection('nextWeek')}
                  isLoading={isWeekLoading}
                  viewMode={viewMode}
                  locationName={locationName as string}
                />
              );

              // After Next Week
              sections.push(
                <EventsSection
                  key="afterNextWeekEvents"
                  title="After Next Week"
                  subTitle="Happening after next week"
                  events={getSiftedEvents(
                    sortedEvents,
                    'afterNextWeekEvents',
                    appliedFilters
                  )}
                  isAlt={lastClickedSection !== 'afterNextWeek'}
                  defaultIsExpanded={true}
                  highlightedFields={highlightedFields}
                  onClick={() => setLastClickedSection('afterNextWeek')}
                  isLoading={isYearLoading}
                  viewMode={viewMode}
                  locationName={locationName as string}
                  spaceAfter={true}
                />
              );

              return sections;
            })()}
            <div className=" w-full h-[100px]" />
          </>
        )}

        <EventDetails isEdit={false} locationName={locationName as string} />
      </main>

      {loader.isVisible ? <LoadingDialog /> : null}
      {actionDialog.dialog != null ? <ActionDialog /> : null}

      {/* Signup Toast */}
      {showSignupToast && (
        <div className="fixed inset-0 z-50 flex items-center justify-center">
          <div 
            className="bg-beaming-orange text-midnight px-6 py-4 rounded-lg shadow-lg border border-mist-white flex items-center gap-3 max-w-sm animate-fade-in mx-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div 
              className="flex-1 cursor-pointer hover:opacity-80 transition-opacity duration-200"
              onClick={() => router.push('/register')}
            >
              <p className="font-semibold text-lg">
                <span className="underline font-semibold">Sign up</span> to save your own list, it's free!
              </p>
            </div>
            <button 
              onClick={() => {
                setShowSignupToast(false);
                setShowBackdropBlur(false);
              }}
              className="text-midnight hover:text-slate-black transition-colors duration-200 ml-2"
            >
              <FaTimes className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

export const getServerSideProps: GetServerSideProps = async (context) => {
  const { params } = context;
  const locationName = params?.['location-name'] as string || '';
  const locations = await fetchAllLocations();

  return {
    props: {
      locationName,
      locations,
    },
  };
};

export default LocationPage; 