import React, { useState, useEffect, useRef, useCallback } from 'react';
import { Event } from '../../interface/objects/simpleObject';
import EventCard from './EventCard';
import EventService from '../../services/lib/event';
import getFilterString from '../../utils/color_convertor';
import Spinner from '../Spinner';
import { FaChevronDown, FaShare, FaMap, FaLocationArrow } from 'react-icons/fa';
import { useStore } from '../../store/store';
import NextImage from 'next/image';
import { APIProvider, Map, AdvancedMarker, useMap } from '@vis.gl/react-google-maps';
import { geocodeLocation } from '../../utils/geocode';
import { resolveGoogleMapsMapId } from '../../utils/googleMapsMapId';
import { ViewMode } from '../../utils/viewMode';
import {
  coordsFromVenue,
  eventIsOutsideRegion,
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
  venueGeocodeQueries,
} from '../../utils/venueGeocodeQuery';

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

// Wait for the map instance before attaching AdvancedMarkers. Attaching while
// the Maps DOM node is still undefined is what throws getRootNode (2026-11-17).
const EventMapMarkers = ({
  events,
  eventCoordinates,
  favoritedEvents,
  language,
  locationName,
  dispatch,
}: {
  events: Event[];
  eventCoordinates: EventCoordinates;
  favoritedEvents: number[];
  language?: string;
  locationName?: string;
  dispatch: any;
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

        return (
          <AdvancedMarker
            key={`event_marker_${event.id}_${index}`}
            position={coordinates}
            zIndex={outside ? 1 : 10}
            title={
              outside
                ? language === 'es'
                  ? 'Fuera de la zona'
                  : 'Outside area'
                : undefined
            }
            onClick={() => {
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
            }}
          >
            <div
              className={
                'w-12 h-12 rounded-full overflow-hidden bg-midnight ' +
                (outside
                  ? 'border-2 border-mist-white/40 opacity-55'
                  : 'border-2 border-beaming-orange')
              }
            >
              <img
                src={event.orig_thumb ? event.orig_thumb : ''}
                alt="Event Thumbnail"
                className="w-full h-full object-cover"
              />
            </div>
          </AdvancedMarker>
        );
      })}
    </>
  );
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
  isInListView,
  viewMode,
  locationName,
  sectionDayStartMs,
}: EventsSectionProps) => {
  const mode: ViewMode = viewMode ?? (isInListView ? 'list' : 'flyer');
  const isList = mode === 'list';
  const isBoard = mode === 'board';
  const isMasonry = mode === 'masonry';
  const isImageTile = isBoard || isMasonry;
  const [store, dispatch] = useStore();
  const [isExpanded, setIsExpanded] = useState(defaultIsExpanded ?? false);
  const [userEmail, setUserEmail] = useState('');
  const [userFirstName, setUserFirstName] = useState('');
  const [favoritedEvents, setFavoritedEvents] = useState<number[]>([]);
  const [linkCopied, setLinkCopied] = useState(false);
  const [fadeOut, setFadeOut] = useState(false);
  const [isMapView, setIsMapView] = useState(false);
  const [eventCoordinates, setEventCoordinates] = useState<EventCoordinates>({});
  const [mapCenter, setMapCenter] = useState<google.maps.LatLngLiteral>({ lat: 19.4326, lng: -99.1332 }); // Default to Mexico City
  const [isGeocoding, setIsGeocoding] = useState(false);
  const [geocodingProgress, setGeocodingProgress] = useState({ processed: 0, total: 0 });
  const hasGeocoded = useRef(false);

  // Add keyboard shortcut handler for Shift+M
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      // Check if shift key is pressed along with 'M' or 'm' key
      if (event.shiftKey && (event.key === 'M' || event.key === 'm')) {
        // Only toggle if the section is expanded
        if (isExpanded) {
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
  }, [isExpanded, isMapView]);

  useEffect(() => {
    const fetchFavoritedEvents = async () => {
      const userEmail = localStorage.getItem('userEmail');
      const response = await EventService.getFavoritedEvents({
        email: userEmail || '',
      });
      setFavoritedEvents(
        response.data?.favorites.map((event: Event) => event.id) || []
      );
    };

    fetchFavoritedEvents();
  }, [store.event.justFavorited]);

  useEffect(() => {
    const userEmailFromSession = localStorage.getItem('userEmail');
    const userFirstNameFromSession = localStorage.getItem('userFirstName');
    setUserEmail(userEmailFromSession || '');
    setUserFirstName(userFirstNameFromSession || '');
  }, []);

  // Seed map pins from GeocodingCache coords already on the venue payload
  // so out-of-region styling works before any live geocode round-trip.
  useEffect(() => {
    if (!events?.length) return;
    setEventCoordinates((prev) => {
      let changed = false;
      const next = { ...prev };
      for (const event of events) {
        if (next[event.id]) continue;
        const cached = coordsFromVenue(event.venue);
        if (cached) {
          next[event.id] = cached;
          changed = true;
        }
      }
      return changed ? next : prev;
    });
  }, [events]);

  // Geocode event addresses when map view is activated
  useEffect(() => {
    // Only geocode if map view is active, there are events, and we haven't geocoded yet
    if (isMapView && events && events.length > 0 && !hasGeocoded.current) {
      const geocodeEvents = async () => {
        setIsGeocoding(true);
        setGeocodingProgress({ processed: 0, total: events.length });
        let validCoordinates: google.maps.LatLngLiteral[] = [];
        let processedCount = 0;
        
        console.log(`Starting geocoding for ${events.length} events`);
        
        // Process events in batches to avoid rate limits
        const batch = 5;
        for (let i = 0; i < events.length; i += batch) {
          const batchEvents = events.slice(i, i + batch);
          
          await Promise.all(
            batchEvents.map(async (event) => {
              // Prefer coords already on the venue or from an earlier pass.
              // Functional update so seeds that landed after this effect
              // closed over an empty eventCoordinates are still honored.
              const seeded = coordsFromVenue(event.venue);
              let existing: google.maps.LatLngLiteral | null = null;
              setEventCoordinates((prev) => {
                existing = prev[event.id] || seeded;
                if (!existing) return prev;
                if (prev[event.id]) return prev;
                return { ...prev, [event.id]: existing };
              });
              if (existing) {
                console.log(
                  `Event ${event.id} already has coordinates:`,
                  existing
                );
                validCoordinates.push(existing);
                processedCount++;
                return;
              }

              // Cards show venue.name even when address is null (~60% of
              // rows). Try street, then name+region, then city-only.
              // Borrow forLocation when venue.city is empty (Tokyo Blue Note).
              const queries = venueGeocodeQueries(
                venueForGeocode(event.venue, [
                  event.forLocation,
                  event.poster?.forLocation,
                  locationName,
                ])
              );
              if (queries.length === 0) {
                console.log(
                  `Event ${event.id} has no geocodeable venue fields`
                );
                processedCount++;
                return;
              }

              try {
                let placed = false;
                for (const query of queries) {
                  console.log(
                    `Geocoding event ${event.id} with query: ${query}`
                  );
                  const coords = await geocodeLocation(query);
                  if (coords) {
                    console.log(
                      `Successfully geocoded event ${event.id}:`,
                      coords
                    );
                    setEventCoordinates((prev) => ({
                      ...prev,
                      [event.id]: coords,
                    }));
                    validCoordinates.push(coords);
                    placed = true;
                    break;
                  }
                }
                if (!placed) {
                  console.log(
                    `No coordinates returned for event ${event.id} after ${queries.length} queries`
                  );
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
          
          // Update progress after each batch
          setGeocodingProgress(prev => ({ ...prev, processed: processedCount }));
          
          // Small delay between batches to avoid rate limits
          if (i + batch < events.length) {
            await new Promise(resolve => setTimeout(resolve, 200));
          }
        }
        
        console.log(`Geocoding complete. Found coordinates for ${validCoordinates.length} events`);
        
        // Prefer in-region pins when fitting the map (out-of-region still drawn).
        const inRegionCoords = validCoordinates.filter(
          (coords) => !eventIsOutsideRegion({ venue: null }, locationName, coords)
        );
        const fitCoords =
          inRegionCoords.length > 0 ? inRegionCoords : validCoordinates;
        if (fitCoords.length > 0) {
          const centerLat = fitCoords.reduce((sum, coord) => sum + coord.lat, 0) / fitCoords.length;
          const centerLng = fitCoords.reduce((sum, coord) => sum + coord.lng, 0) / fitCoords.length;
          setMapCenter({ lat: centerLat, lng: centerLng });
        }
        
        setIsGeocoding(false);
        setGeocodingProgress({ processed: 0, total: 0 });
        hasGeocoded.current = true;
      };
      
      geocodeEvents();
    }
  }, [isMapView, events, locationName]);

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
    <div className={`flex flex-col ${spaceAfter ? 'pb-10' : ''} ${isList || isImageTile ? isMapView ? 'mb-0' : 'mb-4' : ''}`}>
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
        <div className={`-mt-2 rounded-b-xl overflow-clip relative z-0 ${(isList || isImageTile) && events?.length ? 'p-0 pt-5' : 'p-6 pt-8'} ${isMapView ? 'p-0 pt-0 mb-8' : ''}`}>
          <div
            className={
              'w-full h-full absolute top-0 left-0 opacity-30 pointer-events-none ' +
              (isAlt ? 'bg-beaming-orange' : 'bg-beaming-orange') +
              ((isList || isImageTile) && events?.length ? 'bg-none' : ' bg-stone-gray ')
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
          {isMapView ? (
            <div className="w-full relative z-[1]">
              <div className="w-full h-[500px] relative z-[1] rounded-md">
                <APIProvider apiKey={process.env.NEXT_PUBLIC_GOOGLE_MAPS_API_KEY as string}>
                  <Map
                    defaultZoom={12}
                    defaultCenter={mapCenter}
                    mapId={resolveGoogleMapsMapId()}
                    className="w-full h-full rounded-xl"
                    streetViewControl={false}
                    mapTypeControl={false}
                    fullscreenControl={true}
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
                    <LocationButton />
                    {!isLoading && mapMarkerEvents.length ? (
                      <EventMapMarkers
                        events={mapMarkerEvents}
                        eventCoordinates={eventCoordinates}
                        favoritedEvents={favoritedEvents}
                        language={language}
                        locationName={locationName}
                        dispatch={dispatch}
                      />
                    ) : null}
                  </Map>
                </APIProvider>
                {isLoading && (
                  <div className="absolute top-0 left-0 w-full h-full flex items-center justify-center bg-slate-black bg-opacity-50 rounded-xl">
                    <Spinner colorClass={'text-beaming-orange'} size={48} />
                  </div>
                )}
                {isGeocoding && !isLoading && Object.keys(eventCoordinates).length === 0 && (
                  <div className="absolute top-0 left-0 w-full h-full flex items-center justify-center bg-slate-black bg-opacity-30 rounded-xl">
                    <div className="bg-white rounded-lg p-4 flex flex-col items-center gap-3">
                      <Spinner colorClass={'text-beaming-orange'} size={24} />
                      <span className="text-midnight font-medium">Loading event locations...</span>
                      <div className="text-xs text-midnight opacity-70">
                        {geocodingProgress.processed} of {geocodingProgress.total} events processed
                      </div>
                    </div>
                  </div>
                )}
                
                {/* Show a subtle loading indicator when geocoding but we already have some markers */}
                {isGeocoding && !isLoading && Object.keys(eventCoordinates).length > 0 && (
                  <div className="absolute top-4 right-4 bg-white rounded-lg px-3 py-2 shadow-md">
                    <div className="flex items-center gap-2">
                      <Spinner colorClass={'text-beaming-orange'} size={16} />
                      <span className="text-xs text-midnight">
                        Processing events...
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
                  almostOver={(title === 'Today' || title === 'Hoy') && isAlmostOver}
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
