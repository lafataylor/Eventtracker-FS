import React, { useEffect, useRef, useState } from 'react';
import { Account, Event } from '../interface/objects/simpleObject';
import axios, { CancelTokenSource } from 'axios';
import EventService from '../services/lib/event';
import {
  resetSearch,
  setAccountsLoadedBySearch,
  setEventsLoadedBySearch,
  showSearchResults,
  setSearchLoading,
} from '../store/actions/search';
import { useStore } from '../store/store';
import { rgbToHex } from '../utils/color_convertor';
import { FiX } from 'react-icons/fi';
import { IoMdSearch } from 'react-icons/io';
import Spinner from './Spinner';
import { mobileSafeInputTextClass } from '../utils/mobileSafeInputText';

interface SearchBarProps {
  isAccounts?: boolean;
  allAccounts?: Account[];
  allEvents?: Event[];
  language?: string;
  forceShrink?: number;
  /** City page context. When set, server-search results are scoped to it —
   *  without this, a Berlin-page search whose local pass found nothing would
   *  render Mexico City events under the Berlin banner. */
  forLocation?: string;
  /** Override the default Search / Buscar placeholder. */
  placeholder?: string;
  /** Stretch to fill remaining row width (admin Accounts mobile). */
  grow?: boolean;
  /**
   * Manage Events (LAF-124): parent owns paginated admin/event/ search.
   * When set, skip local / public catalogue search and debounce to this.
   */
  onServerQuery?: (term: string) => void;
}

/** Casefold and strip accents so "Café" matches "cafe" and "MÉXICO" matches
 *  "mexico". The corpus is largely Spanish and German, and plain
 *  toLowerCase().includes() misses every accented spelling. */
const norm = (value?: string | null) =>
  (value ?? '')
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase();

/** Letters and digits only, on top of norm(): "hip-hop", "hiphop" and
 *  "hip hop" all squash to "hiphop" so every spelling finds the others
 *  (owner feedback 2026-08-30). Mirrors the server's squash(). */
const squash = (value?: string | null) => norm(value).replace(/[^a-z0-9]/g, '');

/** Fields a local search looks at. Previously only name + venue.address, so
 *  searching an artist, a genre, or a venue by NAME found nothing — the
 *  "search misses events" complaint. Mirrors the server's search_events. */
const eventMatchesTerm = (event: Event, term: string) => {
  const q = norm(term);
  if (!q) return true;
  const venue: any = (event as any).venue ?? {};
  const fields = [
    event.name,
    (event as any).artist,
    (event as any).opener,
    (event as any).host,
    (event as any).promoter,
    (event as any).offering,
    (event as any).genres,
    (event as any).forLocation,
    // The Instagram handle the event was retrieved from — the owner searches
    // by account to verify what a profile's posts turned into.
    (event as any).poster?.user,
    venue.name,
    venue.address,
    venue.city,
    venue.state,
    venue.country,
  ];
  if (fields.some((field) => norm(field as string).includes(q))) return true;
  // Squashed pass, per field (never joined — a term must not match across a
  // field boundary). Same ≥3 length guard as the server so "dj" or "a" does
  // not squash-match half the catalogue. Deliberately EXCLUDES the venue
  // fields, exactly like the server's scan, so local and server results
  // agree when the debounced server response replaces the local pass.
  const sq = squash(term);
  if (sq.length < 3) return false;
  const squashFields = [
    event.name,
    (event as any).artist,
    (event as any).opener,
    (event as any).host,
    (event as any).promoter,
    (event as any).offering,
    (event as any).genres,
    (event as any).forLocation,
    (event as any).poster?.user,
  ];
  return squashFields.some((field) => squash(field as string).includes(sq));
};

const SearchBar = ({
  isAccounts,
  allAccounts,
  allEvents,
  language = 'en',
  forceShrink = 0,
  forLocation,
  placeholder,
  grow = false,
  onServerQuery,
}: SearchBarProps) => {
  const [state, dispatch] = useStore();
  const [searchTerm, setSearchTerm] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);
  const debounceTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  // Ref to hold the current CancelTokenSource.
  const cancelSourceRef = useRef<CancelTokenSource | null>(null);
  // Ref to track a request id that increments on each new search.
  const currentRequestIdRef = useRef(0);

  useEffect(() => {
    // Clear any pending debounce timer when searchTerm changes.
    if (debounceTimeoutRef.current) {
      clearTimeout(debounceTimeoutRef.current);
    }

    // If searchTerm is empty, reset search state.
    if (searchTerm.trim() === '') {
      // Cancel any pending request.
      if (cancelSourceRef.current) {
        cancelSourceRef.current.cancel('Search cleared');
      }
      resetSearch()(dispatch);
      setSearchLoading(false)(dispatch);
      if (onServerQuery) {
        onServerQuery('');
      }
      return;
    }

    debounceTimeoutRef.current = setTimeout(() => {
      // Increment our request id for each new search.
      currentRequestIdRef.current += 1;
      const requestId = currentRequestIdRef.current;

      // Manage Events: parent fetches admin/event/?q=… for the selected city.
      if (onServerQuery) {
        showSearchResults()(dispatch);
        onServerQuery(searchTerm.trim());
        setSearchLoading(false)(dispatch);
        return;
      }

      showSearchResults()(dispatch);
      setSearchLoading(true)(dispatch);

      // Cancel previous request if any.
      if (cancelSourceRef.current) {
        cancelSourceRef.current.cancel('New search initiated');
      }
      cancelSourceRef.current = axios.CancelToken.source();

      // Use local filtering if available.
      if (isAccounts && allAccounts) {
        const filteredAccounts = allAccounts.filter((account) =>
          norm(account.user).includes(norm(searchTerm))
        );
        setAccountsLoadedBySearch(filteredAccounts)(dispatch);
        setSearchLoading(false)(dispatch);
        return;   // accounts search never falls through to the events API
      } else if (allEvents) {
        const filteredEvents = allEvents
          .filter((event) => eventMatchesTerm(event, searchTerm))
          .sort((a: Event, b: Event) => new Date(a.start_date).getTime() - new Date(b.start_date).getTime());
        // Local matching only sees the events already loaded for this view. If
        // it finds nothing, fall through to the server so the user still gets
        // the full catalogue (the API also searches artist/genre/venue name and
        // reaches events outside the loaded window).
        if (filteredEvents.length > 0 || searchTerm.trim().length < 3) {
          // Short terms stay local: falling through to the server on every
          // debounced keystroke would fire the API's most expensive query
          // once per character typed.
          setEventsLoadedBySearch(filteredEvents, searchTerm)(dispatch);
          setSearchLoading(false)(dispatch);
          return;
        }
      }
      {
        // Server search: reached when local matching found nothing for a
        // settled term, or when this view has no local events at all.
        EventService.getEventsBySearchTerm(
          { query: searchTerm, city: forLocation || undefined },
          { cancelToken: cancelSourceRef.current.token }
        )
          .then((res) => {
            // Only update state if this response is from the latest request.
            if (requestId === currentRequestIdRef.current) {
              if (res.status === 200 && res.data.status === 'success') {
                const sortedEvents = res.data.data.sort((a: Event, b: Event) => new Date(a.start_date).getTime() - new Date(b.start_date).getTime());
                const cityScoped = forLocation
                  ? sortedEvents.filter((event: any) =>
                      !event.forLocation ||
                      norm(event.forLocation) === norm(forLocation))
                  : sortedEvents;
                const filteredEvents = cityScoped.filter((event: Event) => {
                  // Undated events must pass: the API deliberately returns
                  // recent events with no extracted date (2,534 in prod), and
                  // new Date(null) is epoch 0, which a >= yesterday check
                  // silently drops - re-hiding what the backend fix surfaced.
                  if (!event.start_date) return true;
                  const eventDate = new Date(event.start_date).getTime();
                  const yesterday = new Date();
                  yesterday.setDate(yesterday.getDate() - 1);
                  yesterday.setHours(0, 0, 0, 0);
                  return eventDate >= yesterday.getTime();
                });
                setEventsLoadedBySearch(filteredEvents, searchTerm)(dispatch);
              }
            }
          })
          .catch((err) => {
            if (axios.isCancel(err)) {
              ////console.log('Search request cancelled:', err.message);
            } else {
              console.error('Search request error:', err);
            }
          })
          .finally(() => {
            // Only clear loading if this is the latest request.
            if (requestId === currentRequestIdRef.current) {
              setSearchLoading(false)(dispatch);
            }
          });
      }
    }, 300);

    // Cleanup: Clear timer and cancel any in-flight request.
    return () => {
      if (debounceTimeoutRef.current) {
        clearTimeout(debounceTimeoutRef.current);
      }
      if (cancelSourceRef.current) {
        cancelSourceRef.current.cancel('Cleanup: searchTerm changed');
      }
    };
  }, [searchTerm]);

  const esExToExxMax ='ex:max-w-[9.75vw] exx:max-w-[45vw] min-w-0'
  const defaultPlaceholder = language === 'es' ? 'Buscar' : 'Search';

  return (
    <div
      className={`flex !h-12 min-h-12 max-h-12 box-border overflow-hidden min-w-0 items-center gap-2 px-3 rounded-lg bg-slate-black ${
        grow
          ? 'flex-1 w-auto max-w-none'
          : `w-[200px] max-w-[45vw] ${esExToExxMax} ${
              forceShrink > 4
                ? 'md:w-[100px]'
                : forceShrink > 2
                  ? 'md:w-[140px]'
                  : 'md:w-auto'
            }`
      }`}
    >
      <IoMdSearch className="w-5 h-5 shrink-0 text-mist-white" />
      <input
        ref={inputRef}
        className={`min-w-0 flex-1 h-full outline-none border-0 appearance-none bg-slate-black text-mist-white ${mobileSafeInputTextClass()} leading-none placeholder:text-mist-white/50 [&:-webkit-autofill]:shadow-[inset_0_0_0_1000px_#262523] [&:-webkit-autofill]:[-webkit-text-fill-color:#FFFCF0]`}
        placeholder={placeholder ?? defaultPlaceholder}
        type="text"
        value={searchTerm}
        onChange={(e) => setSearchTerm(e.target.value)}
      />
      {state.search.loading ? (
        <div className="flex items-center justify-center w-4 h-4">
          <Spinner colorClass="text-mist-white" />
        </div>
      ) : (
        <FiX
          className={
            'w-4 h-4 hover:cursor-pointer text-mist-white ' +
            (searchTerm.length > 0
              ? ''
              : 'opacity-0 select-none pointer-events-none')
          }
          onClick={() => setSearchTerm('')}
        />
      )}
    </div>
  );
};

export default SearchBar;
