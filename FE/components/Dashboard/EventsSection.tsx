import React, { useState, useEffect, useRef, useCallback } from 'react';
import { Event } from '../../interface/objects/simpleObject';
import EventCard from './EventCard';
import EventService from '../../services/lib/event';
import getFilterString from '../../utils/color_convertor';
import Spinner from '../Spinner';
import { FaChevronDown, FaShare, FaMap, FaLocationArrow } from 'react-icons/fa';
import { useStore } from '../../store/store';
import NextImage from 'next/image';
import {
  APIProvider,
  Map,
  AdvancedMarker,
  useMap,
  RenderingType,
} from '@vis.gl/react-google-maps';
import { fallbackGeocode, geocodeLocation } from '../../utils/geocode';
import { mapIdForEventsMap } from '../../utils/googleMapsMapId';
import { ViewMode } from '../../utils/viewMode';
import {
  cityCenterForLocation,
  coordsFromVenue,
  eventIsOutsideRegion,
  isOutsideRegion,
  outOfRegionMilesForLocation,
  sortInRegionFirst,
} from '../../utils/cityRegion';
import { sortDayListEvents } from '../../utils/eventDateSpan';
import {
  MAP_FIT_DEBOUNCE_MS,
  coordsSetSignature,
  planMapFit,
  resolveMapFitCoords,
  shouldRefitMap,
} from '../../utils/mapFit';
import {
  mapLocationFooterMessage,
  venueForGeocode,
  venuePinGeocodeQueries,
} from '../../utils/venueGeocodeQuery';
import { isFinishedVenuePin } from '../../utils/geocodeConstants';
import { persistVenueCoords } from '../../utils/persistVenueCoords';
import { shouldLoadCityFavorites } from '../../utils/favoritesSession';
import {
  eventsNeedingGeocode,
  seedCoordsFromEvents,
  shouldBlockMapForGeocode,
} from '../../utils/progressiveVenueGeocode';
import RadarOverlay from './RadarOverlay';
import HtmlMapMarker from './HtmlMapMarker';
import type { RadarLayout } from '../../utils/radarSweep';
import {
  RADAR_MAP_BACKGROUND,
  RADAR_MAP_STYLES,
} from '../../utils/radarMapStyles';
import {
  radarMapSeedCenter,
  resolveRadarOrigin,
} from '../../utils/radarOrigin';
import {
  FlyerViewKind,
  isFlyerImagePriority,
  isMapMarkerFlyerPriority,
} from '../../utils/flyerThumb';
import FlyerThumb from './FlyerThumb';
import {
  nextBrowseOrder,
  registerBrowseSection,
  unregisterBrowseSection,
} from '../../utils/eventDetailsSwipe';

interface EventsSectionProps {
  title: string;
  subTitle: string;
  events: null | Event[];
  isAlt: boolean;
  defaultIsExpanded?: boolean;
  onClick: Function;
  isLoading?: boolean;
  highlightedFields?: {
    isNameActive: boolean;
    isDateActive: boolean;
    isPriceActive: boolean;
    isLocationActive: boolean;
  };
  searchQuery?: string;
  spaceAfter?: boolean;
  language?: string;
  isShareable?: boolean;
  readOnlyFavorites?: boolean;
  isInListView?: boolean;
  viewMode?: ViewMode;
  locationName?: string;
  sectionDayStartMs?: number;
}

interface EventCoordinates {
  [key: number]: google.maps.LatLngLiteral | null;
}

// Fit camera to in-region pins. Do not permanently lock after the first
// partial set — seeded/geocoded coords arrive over time (2026-12-04).
const MapController = ({
  eventCoordinates,
  preferCoords,
}: {
  eventCoordinates: EventCoordinates;
  preferCoords?: google.maps.LatLngLiteral[];
}) => {
  const map = useMap();
  const lastFitSignature = useRef('');
  const debounceTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (!map || Object.keys(eventCoordinates).length === 0) return;

    const allCoords = Object.values(eventCoordinates).filter(
      Boolean
    ) as google.maps.LatLngLiteral[];
    const preferred = resolveMapFitCoords(preferCoords, allCoords);
    if (!shouldRefitMap(lastFitSignature.current, preferred)) return;

    const plan = planMapFit(preferred);
    if (!plan) return;

    if (debounceTimer.current) clearTimeout(debounceTimer.current);
    debounceTimer.current = setTimeout(() => {
      // Re-check in case a newer effect already applied a later set.
      if (!shouldRefitMap(lastFitSignature.current, preferred)) return;
      if (plan.mode === 'bounds') {
        const bounds = new google.maps.LatLngBounds();
        plan.coords.forEach((coords) => bounds.extend(coords));
        map.fitBounds(bounds, plan.padding);
      } else {
        map.setCenter(plan.center);
        map.setZoom(plan.zoom);
      }
      lastFitSignature.current = coordsSetSignature(preferred);
    }, MAP_FIT_DEBOUNCE_MS);

    return () => {
      if (debounceTimer.current) clearTimeout(debounceTimer.current);
    };
  }, [map, eventCoordinates, preferCoords]);

  return null;
};

// Wait for the map instance before attaching markers. Attaching AdvancedMarker
// while the Maps DOM node is still undefined throws getRootNode (2026-11-17).
// Radar uses HtmlMapMarker (OverlayView) so the Map can omit mapId and keep
// client JSON styles on cold open (2026-12-06).
const EventMapMarkers = ({
  events,
  eventCoordinates,
  favoritedEvents,
  language,
  locationName,
  dispatch,
  radarMode = false,
  hitIds,
  pinWidthPx,
  pinHeightPx,
}: {
  events: Event[];
  eventCoordinates: EventCoordinates;
  favoritedEvents: number[];
  language?: string;
  locationName?: string;
  dispatch: any;
  radarMode?: boolean;
  hitIds?: Set<number>;
  pinWidthPx?: number;
  pinHeightPx?: number;
}) => {
  const map = useMap();
  if (!map) return null;

  return (
    <>
      {events.map((event, index) => {
        const coordinates = eventCoordinates[event.id];
        if (!coordinates) return null;
        const outside = eventIsOutsideRegion(
          event,
          locationName,
          coordinates
        );
        const hit = radarMode && hitIds?.has(event.id);
        const markerTitle = outside
          ? language === 'es'
            ? 'Fuera de la zona'
            : 'Outside area'
          : undefined;
        const openEvent = () => {
          import('../../store/actions/eventDetailsDialog').then(({ showEvent }) => {
            showEvent({
              ...event,
              is_favorite: favoritedEvents.includes(event.id) ?? false,
              viewing_language: language,
            })(dispatch);
          });

          const body = document.querySelector('body');
          if (body != null) {
            body.style.overflow = 'hidden';
          }
        };
        const zIndex = outside ? 1 : hit ? 20 : 10;

        if (radarMode) {
          return (
            <HtmlMapMarker
              key={`event_marker_${event.id}_${index}`}
              position={coordinates}
              zIndex={zIndex}
              title={markerTitle}
              onClick={openEvent}
            >
              <div className="radar-pin-anchor">
                <div
                  className={`relative pin${hit ? ' hit' : ''}${outside ? ' opacity-55' : ''}`}
                  style={{
                    width: pinWidthPx ? `${pinWidthPx}px` : '40px',
                    height: pinHeightPx ? `${pinHeightPx}px` : '50px',
                  }}
                >
                  <FlyerThumb
                    src={event.orig_thumb}
                    alt=""
                    className="w-full h-full object-cover"
                    // Overlay / marker pins break native lazy-load; always eager.
                    priority={isMapMarkerFlyerPriority(index)}
                  />
                </div>
              </div>
            </HtmlMapMarker>
          );
        }

        return (
          <AdvancedMarker
            key={`event_marker_${event.id}_${index}`}
            position={coordinates}
            zIndex={zIndex}
            title={markerTitle}
            onClick={openEvent}
          >
            <div
              className={
                'relative w-12 h-12 rounded-full overflow-hidden bg-midnight ' +
                (outside
                  ? 'border-2 border-mist-white/40 opacity-55'
                  : 'border-2 border-beaming-orange')
              }
            >
              <FlyerThumb
                src={event.orig_thumb}
                alt="Event Thumbnail"
                className="w-full h-full object-cover"
                priority={isMapMarkerFlyerPriority(index)}
              />
            </div>
          </AdvancedMarker>
        );
      })}
    </>
  );
};

/**
 * When in-metro Radar geolocation lands after mount, pan to it. Out-of-
 * metro GPS is never passed here; city-center fallback does not pan —
 * MapController already frames event pins / downtown.
 */
const RadarOriginRecenter = ({
  userLocation,
}: {
  userLocation?: google.maps.LatLngLiteral | null;
}) => {
  const map = useMap();
  const lastKey = useRef('');

  useEffect(() => {
    if (!map || !userLocation) return;
    const key = `${userLocation.lat.toFixed(5)},${userLocation.lng.toFixed(5)}`;
    if (key === lastKey.current) return;
    lastKey.current = key;
    map.panTo(userLocation);
  }, [map, userLocation]);

  return null;
};

// Location button component to center map on user's location
const LocationButton = () => {
  const map = useMap();
  const [isLoading, setIsLoading] = useState(false);
  
  const centerOnUserLocation = () => {
    if (!map) return;
    
    setIsLoading(true);
    
    if (navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(
        (position) => {
          const userLocation = {
            lat: position.coords.latitude,
            lng: position.coords.longitude
          };
          
          map.setCenter(userLocation);
          map.setZoom(15); // Zoom level that shows a few blocks
          
          setIsLoading(false);
        },
        (error) => {
          console.error('Error getting user location:', error);
          setIsLoading(false);
        },
        { enableHighAccuracy: true, timeout: 5000, maximumAge: 0 }
      );
    } else {
      console.error('Geolocation is not supported by this browser.');
      setIsLoading(false);
    }
  };
  
  return (
    <button
      onClick={centerOnUserLocation}
      className="absolute z-10 right-[1rem] bottom-20 bg-white p-2 rounded-full shadow-md hover:bg-gray-100 focus:outline-none"
      title="Center map on your location"
      disabled={isLoading}
    >
      {isLoading ? (
        <div className="w-6 h-6 animate-spin rounded-full border-2 border-gray-300 border-t-beaming-orange"></div>
      ) : (
        <FaLocationArrow className="text-beaming-orange" />
      )}
    </button>
  );
};

const EventsSection = ({
  title,
  subTitle,
  events,
  isAlt,
  defaultIsExpanded,
  onClick,
  isLoading,
  highlightedFields,
  searchQuery,
  spaceAfter,
  language,
  isShareable,
  readOnlyFavorites,
  isInListView,
  viewMode,
  locationName,
  sectionDayStartMs,
}: EventsSectionProps) => {
  const [store, dispatch] = useStore();
  // 2026-12-04: map / Radar listing views are admin-only. Non-admins who
  // somehow still hold Radar fall back to list so the section never paints map.
  const allowAdminMapViews = !!store.auth?.isAdminLoggedIn;
  const requestedMode: ViewMode = viewMode ?? (isInListView ? 'list' : 'flyer');
  const mode: ViewMode =
    !allowAdminMapViews && requestedMode === 'radar' ? 'list' : requestedMode;
  const isList = mode === 'list';
  const isBoard = mode === 'board';
  const isMasonry = mode === 'masonry';
  const isRadar = mode === 'radar';
  const isImageTile = isBoard || isMasonry;
  const flyerViewKind: FlyerViewKind = isList
    ? 'list'
    : isBoard
    ? 'board'
    : isMasonry
    ? 'masonry'
    : 'cards';
  const [isExpanded, setIsExpanded] = useState(defaultIsExpanded ?? false);
  // Stable id/order so swipe navigation follows the painted section order
  // even when several sections share a city page (2026-12-13).
  const browseSectionIdRef = useRef<string | null>(null);
  const browseSectionOrderRef = useRef<number>(0);
  if (browseSectionIdRef.current == null) {
    browseSectionOrderRef.current = nextBrowseOrder();
    browseSectionIdRef.current = `${title}:${browseSectionOrderRef.current}`;
  }
  const [userEmail, setUserEmail] = useState('');
  const [userFirstName, setUserFirstName] = useState('');
  const [favoritedEvents, setFavoritedEvents] = useState<number[]>([]);
  const [linkCopied, setLinkCopied] = useState(false);
  const [fadeOut, setFadeOut] = useState(false);
  const [isMapView, setIsMapView] = useState(false);
  const [eventCoordinates, setEventCoordinates] = useState<EventCoordinates>({});
  const cityMapCenter = cityCenterForLocation(locationName);
  // Radar first paint seeds the city page pin synchronously — never lagged
  // mapCenter state or out-of-metro GPS (LA flash on /mexicocity).
  const radarSeedCenter = radarMapSeedCenter(cityMapCenter);
  // Geo is tagged with the city it was read for so a stale LA fix cannot
  // pan the CDMX Radar map on the first frame after a city switch.
  const [userGeo, setUserGeo] = useState<{
    locationKey: string;
    coords: google.maps.LatLngLiteral;
  } | null>(null);
  const locationKey = locationName ?? '';
  const activeUserGeo =
    userGeo && userGeo.locationKey === locationKey ? userGeo.coords : null;
  // Geo only when it sits in this city page's metro — never yank CDMX → LA.
  const radarOrigin = resolveRadarOrigin(
    activeUserGeo,
    cityMapCenter,
    outOfRegionMilesForLocation(locationName)
  );
  const [mapCenter, setMapCenter] = useState<google.maps.LatLngLiteral>(
    () => radarSeedCenter
  ); // Non-Radar map; Radar uses radarSeedCenter for defaultCenter
  const [isGeocoding, setIsGeocoding] = useState(false);
  const [geocodingProgress, setGeocodingProgress] = useState({ processed: 0, total: 0 });
  const [radarHitIds, setRadarHitIds] = useState<Set<number>>(() => new Set());
  const [radarPinLayout, setRadarPinLayout] = useState<Pick<RadarLayout, 'pinWidthPx' | 'pinHeightPx'> | null>(null);
  const hasGeocoded = useRef(false);
  const eventCoordinatesRef = useRef<EventCoordinates>({});
  const radarMapContainerRef = useRef<HTMLDivElement>(null);
  eventCoordinatesRef.current = eventCoordinates;

  // City switcher while Radar/map is open: drop the previous city's pins,
  // geo, and geocode latch so LA actually replaces CDMX (2026-12-04).
  useEffect(() => {
    const center = cityCenterForLocation(locationName);
    if (center) setMapCenter(center);
    setUserGeo(null);
    setEventCoordinates({});
    hasGeocoded.current = false;
    setRadarHitIds(new Set());
    setRadarPinLayout(null);
    setIsGeocoding(false);
    setGeocodingProgress({ processed: 0, total: 0 });
    radarMapContainerRef.current?.classList.remove('settled');
  }, [locationName]);

  // Radar: in-metro geolocation pans after mount; seed stays city downtown.
  useEffect(() => {
    if (!isRadar) return;
    if (typeof navigator === 'undefined' || !navigator.geolocation) return;
    let cancelled = false;
    const geoForLocation = locationName ?? '';
    navigator.geolocation.getCurrentPosition(
      (position) => {
        if (cancelled) return;
        const next = {
          lat: position.coords.latitude,
          lng: position.coords.longitude,
        };
        // 2026-12-04: GPS in another metro is not relevant to this city page.
        if (isOutsideRegion(next, locationName)) return;
        setUserGeo({ locationKey: geoForLocation, coords: next });
        // Do not setMapCenter — that raced ahead of city seed and flashed LA.
      },
      () => {
        // Permission denied / timeout / unavailable — keep city center.
      },
      { enableHighAccuracy: true, timeout: 8000, maximumAge: 60000 }
    );
    return () => {
      cancelled = true;
    };
  }, [isRadar, locationName]);

  // Radar is a first-class view mode; Shift+M still toggles the standard map
  // overlay inside list/grid/cards/masonry — both admin-only for now.
  const showMap = allowAdminMapViews && (isRadar || isMapView);
  // Radar: undefined (omit mapId). Shift+M map: DEMO_MAP_ID / env Cloud ID.
  const eventsMapId = mapIdForEventsMap(isRadar);

  useEffect(() => {
    if (!allowAdminMapViews && isMapView) {
      setIsMapView(false);
    }
  }, [allowAdminMapViews, isMapView]);

  // Add keyboard shortcut handler for Shift+M
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      // Check if shift key is pressed along with 'M' or 'm' key
      if (event.shiftKey && (event.key === 'M' || event.key === 'm')) {
        // Public / regular users: ignore. Admins keep Shift+M map overlay.
        if (!allowAdminMapViews) return;
        // Radar view already shows the map; don't fight the view switcher.
        if (isExpanded && !isRadar) {
          const newMapView = !isMapView;
          setIsMapView(newMapView);
          
          // Reset geocoding flag when toggling to map view
          if (newMapView) {
            hasGeocoded.current = false;
          }
        }
      }
    };

    // Add event listener
    window.addEventListener('keydown', handleKeyDown);

    // Clean up
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [allowAdminMapViews, isExpanded, isMapView, isRadar]);

  // Leaving Radar must clear .settled on the stable container so the next
  // entry gets a strong sweep (class survives Map remounts).
  useEffect(() => {
    if (!isRadar) {
      radarMapContainerRef.current?.classList.remove('settled');
    }
  }, [isRadar]);

  // Entering radar view should re-check missing venue coords.
  useEffect(() => {
    if (isRadar) {
      hasGeocoded.current = false;
      setRadarHitIds(new Set());
    }
  }, [isRadar]);

  useEffect(() => {
    const fetchFavoritedEvents = async () => {
      // 2026-12-19: leftover userEmail used to paint filled hearts after
      // the login cookie was gone. Load favorites only when signed in so
      // the list agrees with the heart tap, which already requires login.
      if (!shouldLoadCityFavorites(!!store.auth?.isUserLoggedIn)) {
        setFavoritedEvents([]);
        return;
      }
      try {
        const response = await EventService.getFavoritedEvents();
        setFavoritedEvents(
          response.data?.favorites.map((event: Event) => event.id) || []
        );
      } catch {
        setFavoritedEvents([]);
      }
    };

    fetchFavoritedEvents();
  }, [store.event.justFavorited, store.auth?.isUserLoggedIn]);

  useEffect(() => {
    const userEmailFromSession = localStorage.getItem('userEmail');
    const userFirstNameFromSession = localStorage.getItem('userFirstName');
    setUserEmail(userEmailFromSession || '');
    setUserFirstName(userFirstNameFromSession || '');
  }, []);

  // Seed map pins from coords already on the venue payload (persisted or
  // GeocodingCache enrichment) so Shift+M paints immediately.
  useEffect(() => {
    if (!events?.length) return;
    const seeded = seedCoordsFromEvents(events);
    if (!Object.keys(seeded).length) return;
    setEventCoordinates((prev) => {
      let changed = false;
      const next = { ...prev };
      for (const [idStr, coords] of Object.entries(seeded)) {
        const id = Number(idStr);
        if (next[id]) continue;
        next[id] = coords;
        changed = true;
      }
      return changed ? next : prev;
    });
  }, [events]);

  // Progressive fill: known pins already on the map; geocode missing
  // name/street venues in the background and persist each hit (LAF-171).
  useEffect(() => {
    if (!showMap || !events?.length || hasGeocoded.current) return;

    let cancelled = false;

    const geocodeMissing = async () => {
      const seeds = seedCoordsFromEvents(events);
      const baseline: Record<number, google.maps.LatLngLiteral | null> = {
        ...eventCoordinatesRef.current,
        ...seeds,
      };
      setEventCoordinates((prev) => {
        let changed = false;
        const next = { ...prev };
        for (const [idStr, coords] of Object.entries(seeds)) {
          const id = Number(idStr);
          if (!next[id]) {
            next[id] = coords;
            changed = true;
          }
        }
        return changed ? next : prev;
      });

      const missing = eventsNeedingGeocode(events, baseline);
      if (missing.length === 0) {
        hasGeocoded.current = true;
        return;
      }

      setIsGeocoding(true);
      setGeocodingProgress({ processed: 0, total: missing.length });
      console.log(
        `Progressive geocode: ${Object.keys(seeds).length} seeded, ${missing.length} to look up`
      );

      const batch = 5;
      let processedCount = 0;

      for (let i = 0; i < missing.length; i += batch) {
        if (cancelled) return;
        const batchEvents = missing.slice(i, i + batch);

        await Promise.all(
          batchEvents.map(async (event) => {
            if (cancelled) return;
            if (eventCoordinatesRef.current[event.id]) {
              processedCount++;
              return;
            }

            const queries = venuePinGeocodeQueries(
              venueForGeocode(event.venue, [
                event.forLocation,
                event.poster?.forLocation,
                locationName,
              ])
            );
            if (queries.length === 0) {
              processedCount++;
              return;
            }

            try {
              let placed = false;
              let placedQuery = queries[0];
              for (const query of queries) {
                if (cancelled) return;
                const coords = await geocodeLocation(query);
                if (!coords || !isFinishedVenuePin(coords)) continue;
                placed = true;
                placedQuery = query;
                setEventCoordinates((prev) => ({
                  ...prev,
                  [event.id]: coords,
                }));
                const venueId = event.venue?.id;
                if (typeof venueId === 'number') {
                  void persistVenueCoords({
                    venueId,
                    lat: coords.lat,
                    lng: coords.lng,
                    address: query,
                  });
                }
                break;
              }
              // Cached city-pin hits are unfinished. Ask the browser
              // Geocoder for the street or name+city before giving up.
              if (!placed && queries[0]) {
                const fallback = await fallbackGeocode(queries[0]);
                if (fallback && isFinishedVenuePin(fallback)) {
                  placedQuery = queries[0];
                  setEventCoordinates((prev) => ({
                    ...prev,
                    [event.id]: fallback,
                  }));
                  const venueId = event.venue?.id;
                  if (typeof venueId === 'number') {
                    void persistVenueCoords({
                      venueId,
                      lat: fallback.lat,
                      lng: fallback.lng,
                      address: placedQuery,
                    });
                  }
                }
              }
            } catch (error) {
              console.error(
                `Failed to geocode venue for event ${event.id}:`,
                error
              );
            }
            processedCount++;
          })
        );

        if (!cancelled) {
          setGeocodingProgress((prev) => ({
            ...prev,
            processed: processedCount,
          }));
        }

        if (i + batch < missing.length) {
          await new Promise((resolve) => setTimeout(resolve, 200));
        }
      }

      if (cancelled) return;
      setIsGeocoding(false);
      setGeocodingProgress({ processed: 0, total: 0 });
      hasGeocoded.current = true;
    };

    void geocodeMissing();
    return () => {
      cancelled = true;
    };
  }, [showMap, events, locationName]);

  const resolveOutside = (event: Event) =>
    eventIsOutsideRegion(
      event,
      locationName,
      eventCoordinates[event.id] ?? coordsFromVenue(event.venue)
    );

  const orderedEvents = (() => {
    if (!events) return [] as Event[];
    const isToday = title === 'Today' || title === 'Hoy';
    let list = events;
    if (isToday) {
      const todayMidnight = new Date().setHours(0, 0, 0, 0);
      const isAlmostOverFn = (e: Event) => {
        const endStr = e.end_date != null ? String(e.end_date).trim() : '';
        const parsedEnd = endStr ? new Date(endStr) : null;
        const effectiveEnd =
          parsedEnd && !isNaN(parsedEnd.getTime())
            ? parsedEnd
            : new Date(e.start_date);
        return effectiveEnd < new Date(todayMidnight);
      };
      // Keep existing today ordering, then push known out-of-region to bottom.
      list = [...events].sort((a, b) => {
        const aOver = isAlmostOverFn(a) ? 0 : 1;
        const bOver = isAlmostOverFn(b) ? 0 : 1;
        return aOver - bOver;
      });
    }
    // Day sections: same-day / overnight-as-one-night before multi-day spans;
    // midday clock end on a span can still rank above a later end (LAF-94).
    if (sectionDayStartMs != null) {
      list = sortDayListEvents(list, sectionDayStartMs);
    }
    return sortInRegionFirst(list, resolveOutside);
  })();

  useEffect(() => {
    const id = browseSectionIdRef.current;
    if (!id) return;
    if (!isExpanded) {
      unregisterBrowseSection(id);
      return;
    }
    registerBrowseSection(id, browseSectionOrderRef.current, orderedEvents);
  }, [isExpanded, orderedEvents, title]);

  useEffect(() => {
    const id = browseSectionIdRef.current;
    return () => {
      if (id) unregisterBrowseSection(id);
    };
  }, []);

  // Draw out-of-region markers first so in-region pins sit on top.
  const mapMarkerEvents = (() => {
    const outside: Event[] = [];
    const inside: Event[] = [];
    for (const event of orderedEvents) {
      if (resolveOutside(event)) outside.push(event);
      else inside.push(event);
    }
    return outside.concat(inside);
  })();

  return (
    <div className={`flex flex-col ${spaceAfter ? 'pb-10' : ''} ${isList || isImageTile ? showMap ? 'mb-0' : 'mb-4' : ''}`}>
      <div
        onClick={() => {
          setIsExpanded(!isExpanded);
          onClick();
        }}
        className={
          'rounded-xl shadow-[0px_0px_40px_rgba(0,0,0,0.05)] shadow-dim-shadow flex items-start gap-4 p-4 pr-6 z-[1] select-none ' +
          ' hover:filter hover:brightness-[90%] hover:cursor-pointer ' +
          ' bg-gradient-to-r from-beaming-orange-light to-sacral-red '
        }
      >
        <FaChevronDown
          className="w-4  pt-[2px] mt-2 h-3 text-black transition-transform duration-200"
          style={{
            transform: isExpanded ? 'rotate(180deg)' : '',
          }}
        />
        <div className="text-midnight flex items-center justify-between w-full gap-4">
          <div className="flex md:gap-2 md:items-end flex-col md:flex-row">
            <div className="font-bold select-none text-xl">{title}</div>
            <div className="text-sm font-medium select-none hidden md:flex pb-[3px]">
              -
            </div>
            <div className="text-sm font-medium select-none md:flex pb-[3px]">
              {subTitle}
            </div>
          </div>
          <div className="flex items-center gap-3">
            {/* Map toggle button removed - now using Shift+M shortcut */}
          {isShareable && (
            <a
              onClick={(e) => {
                e.stopPropagation(); // Prevent triggering the onClick for expanding
                navigator.clipboard.writeText(
                  `https://lafaslist.com/favorites/?email=${userEmail}&name=${userFirstName}`
                );
                setLinkCopied(true);
                setTimeout(() => {
                  setFadeOut(true);
                  setTimeout(() => {
                    setLinkCopied(false);
                    setFadeOut(false);
                  }, 500);
                }, 3000);
              }}
              className="text-midnight font-semibold md:hover:underline pl-1 flex items-center gap-1"
            >
              <NextImage
                src="/images/upload.svg"
                alt="Share Icon"
                width={28}
                height={28}
                className="text-midnight pb-1"
              />
              Share
            </a>
          )}
          </div>
        </div>
      </div>
      {isExpanded ? (
        <div className={`-mt-2 rounded-b-xl overflow-clip relative z-0 ${(isList || isImageTile) && events?.length && !showMap ? 'p-0 pt-5' : 'p-6 pt-8'} ${showMap ? 'p-0 pt-0 mb-8' : ''}`}>
          <div
            className={
              'w-full h-full absolute top-0 left-0 opacity-30 pointer-events-none ' +
              (isAlt ? 'bg-beaming-orange' : 'bg-beaming-orange') +
              (((isList || isImageTile) && events?.length) || showMap ? 'bg-none' : ' bg-stone-gray ')
            }
          ></div>
          {linkCopied && (
            <p
              className={`text-white text-right mb-2 mt-[-16px] ${
                fadeOut ? 'fade-out' : ''
              }`}
            >
              link copied!
            </p>
          )}
          {showMap ? (
            <div className="w-full relative z-[1]">
              <div
                ref={radarMapContainerRef}
                className={`w-full h-[500px] relative z-[1] rounded-md${isRadar ? ' radar-view' : ''}`}
              >
                <APIProvider apiKey={process.env.NEXT_PUBLIC_GOOGLE_MAPS_API_KEY as string}>
                  <Map
                    // Remount when Radar style/city seed changes so dark
                    // styles and defaultCenter apply cleanly (Radar only).
                    key={
                      isRadar
                        ? `radar-${locationName ?? 'x'}-${radarSeedCenter.lat.toFixed(4)},${radarSeedCenter.lng.toFixed(4)}`
                        : `map-${locationName ?? 'x'}`
                    }
                    defaultZoom={12}
                    defaultCenter={
                      isRadar
                        ? radarSeedCenter
                        : cityMapCenter ?? mapCenter
                    }
                    // Radar omits mapId so JSON styles stick on cold open;
                    // flyer pins use HtmlMapMarker (AdvancedMarker needs mapId).
                    {...(eventsMapId ? { mapId: eventsMapId } : {})}
                    className="w-full h-full rounded-xl"
                    streetViewControl={false}
                    mapTypeControl={false}
                    fullscreenControl={true}
                    backgroundColor={
                      isRadar ? RADAR_MAP_BACKGROUND : undefined
                    }
                    // RASTER + JSON styles = muted charcoal. No mapId on Radar
                    // (Google ignores styles when mapId is set; 2026-12-06).
                    renderingType={isRadar ? RenderingType.RASTER : undefined}
                    styles={isRadar ? RADAR_MAP_STYLES : undefined}
                  >
                    <MapController
                      eventCoordinates={eventCoordinates}
                      preferCoords={orderedEvents
                        .filter((event) => !resolveOutside(event))
                        .map((event) => eventCoordinates[event.id])
                        .filter(
                          (coords): coords is google.maps.LatLngLiteral =>
                            !!coords
                        )}
                    />
                    <RadarOriginRecenter
                      userLocation={isRadar ? activeUserGeo : null}
                    />
                    <LocationButton />
                    {isRadar ? (
                      <RadarOverlay
                        // Remount with the city seed so a leftover .settled
                        // sweep from the LA flash cannot mute CDMX Radar.
                        key={`radar-overlay-${locationName ?? 'x'}-${radarSeedCenter.lat.toFixed(4)},${radarSeedCenter.lng.toFixed(4)}`}
                        eventCoordinates={eventCoordinates}
                        origin={radarOrigin}
                        containerRef={radarMapContainerRef}
                        onHitIdsChange={setRadarHitIds}
                        onLayoutChange={(layout) =>
                          setRadarPinLayout({
                            pinWidthPx: layout.pinWidthPx,
                            pinHeightPx: layout.pinHeightPx,
                          })
                        }
                      />
                    ) : null}
                    {!isLoading && mapMarkerEvents.length ? (
                      <EventMapMarkers
                        events={mapMarkerEvents}
                        eventCoordinates={eventCoordinates}
                        favoritedEvents={favoritedEvents}
                        language={language}
                        locationName={locationName}
                        dispatch={dispatch}
                        radarMode={isRadar}
                        hitIds={radarHitIds}
                        pinWidthPx={radarPinLayout?.pinWidthPx}
                        pinHeightPx={radarPinLayout?.pinHeightPx}
                      />
                    ) : null}
                  </Map>
                </APIProvider>
                {isLoading && (
                  <div className="absolute top-0 left-0 w-full h-full flex items-center justify-center bg-slate-black bg-opacity-50 rounded-xl">
                    <Spinner colorClass={'text-beaming-orange'} size={48} />
                  </div>
                )}
                {/* Never block first paint — seeded pins show immediately;
                    missing name geocodes fill in the corner (LAF-171). */}
                {isGeocoding &&
                  !isLoading &&
                  !shouldBlockMapForGeocode(
                    Object.keys(eventCoordinates).length,
                    isGeocoding
                  ) && (
                  <div className="absolute top-4 right-4 bg-white rounded-lg px-3 py-2 shadow-md">
                    <div className="flex items-center gap-2">
                      <Spinner colorClass={'text-beaming-orange'} size={16} />
                      <span className="text-xs text-midnight">
                        {geocodingProgress.total > 0
                          ? `${geocodingProgress.processed}/${geocodingProgress.total} locations…`
                          : 'Finding locations…'}
                      </span>
                    </div>
                  </div>
                )}
              </div>
              
              {/* Keyboard shortcut hint */}
              <div className="hidden mt-2 text-right text-xs text-white opacity-50">
                Press Shift+M to toggle map view
              </div>
              
              {/* Event count info — warn only for true misses */}
              {events && events.length > 0 && (
                <div className="mt-2 text-center text-xs text-white opacity-70">
                  {mapLocationFooterMessage({
                    eventCount: events.length,
                    pinCount: Object.values(eventCoordinates).filter(Boolean)
                      .length,
                    isGeocoding,
                    processed: geocodingProgress.processed,
                    total: geocodingProgress.total,
                    language,
                  })}
                </div>
              )}
            </div>
          ) : isLoading ? (
            <div className="w-full h-full flex items-center justify-center">
              <Spinner colorClass={'text-beaming-orange'} size={48} />
            </div>
          ) : events?.length == 0 ? (
            <div className="w-full h-full flex items-center justify-center font-medium text-slate-gray z-[1]">
              No Events Found...
            </div>
          ) : (
            <div className={
              isMasonry
                ? 'w-full columns-2 sm:columns-3 md:columns-4 lg:columns-5 xl:columns-6 gap-2 z-[1]'
                : isBoard
                ? 'w-full grid grid-cols-3 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8 gap-2 z-[1]'
                : `w-full flex flex-wrap justify-center md:justify-start z-[1] ${isList ? 'gap-2' : 'gap-6'}`
            }>
                  {orderedEvents.map((event, index) => {
            const isAlmostOver = (() => {
              const endStr = event.end_date != null ? String(event.end_date).trim() : '';
              const parsedEnd = endStr ? new Date(endStr) : null;
              const effectiveEnd =
                parsedEnd && !isNaN(parsedEnd.getTime())
                  ? parsedEnd
                  : new Date(event.start_date);
              return effectiveEnd < new Date(new Date().setHours(0, 0, 0, 0));
            })();
            const outsideRegion = resolveOutside(event);
            return (
                <EventCard
                  highlightedFields={highlightedFields}
                  searchQuery={searchQuery}
                  almostOver={
                    title === 'Earlier tonight' ||
                    title === 'Antes esta noche' ||
                    ((title === 'Today' || title === 'Hoy') && isAlmostOver)
                  }
                  outsideRegion={outsideRegion}
                  key={`event_${event.id}_${index}`}
                  event={event}
                  isFavorite={favoritedEvents.includes(event.id)}
                  language={language}
                  locationName={locationName}
                  isInListView={isList}
                  isInBoardView={isBoard}
                  isInMasonryView={isMasonry}
                  sectionDayStartMs={sectionDayStartMs}
                  imagePriority={isFlyerImagePriority(index, flyerViewKind)}
                  hideFavorite={!!readOnlyFavorites}
                />
                  );
                  })}
                  {/* Keyboard shortcut hint */}
                  <div className="hidden w-full text-right text-xs text-white opacity-50 mt-4">
                    Press Shift+M to toggle map view
                  </div>
            </div>
          )}
        </div>
      ) : (
        ''
      )}
    </div>
  );
};

export default EventsSection;
