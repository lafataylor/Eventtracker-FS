import React, { useEffect, useMemo, useRef, useState } from 'react';
import AdminSideBar from '../../../components/Admin/AdminSideBar';
import { adminPageTitleClass } from '../../../utils/adminMobileLayout';
import {
  adminEventsDenseContentPadClass,
  adminEventsDenseIconBtnClass,
  adminEventsDenseMainPaneClass,
  adminEventsDenseScrollSpacerClass,
  adminEventsDenseToolbarClass,
  adminEventsListWrapClass,
  shouldHideAdminChrome,
} from '../../../utils/adminEventsDense';
import { useStore } from '../../../store/store';
import { Constants } from '../../../utils/constants';
import Filter from '../../../components/Filter/Filter';
import DeleteRowsOverlay from '../../../components/Admin/DeleteRowsOverlay';
import EventColumnsHideOverlay from '../../../components/Admin/EventColumnsHideOverlay';
import EventsSection from '../../../components/Admin/EventsSection';
import EventDetails from '../../../components/Dashboard/EventDetails';
import LoadingDialog from '../../../components/overlay/LoadingDialog';
import {
  hideLoadingDialog,
  hideSpinner,
  showLoadingDialog,
  showSpinner,
} from '../../../store/actions/loadingState';
import {
  deleteEvents,
  readAdminEvents,
  requestMiddleware,
  getAllUsers,
} from '../../../services/lib/admin';
import SearchBar from '../../../components/SearchBar';
import { closePopup } from '../../../store/actions/popup';
import SortOverlay from '../../../components/SortOverlay';
import ActionDialog from '../../../components/overlay/ActionDialog';
import {
  addToDeletedStack,
  resetSelections,
} from '../../../store/actions/selections';
import { FiFilter, FiEyeOff, FiMoreHorizontal } from 'react-icons/fi';
import { BiSortAlt2 } from 'react-icons/bi';
import DeletionConfirmationOverlay from '../../../components/Admin/DeletionConfirmationOverlay';
import InfoOverlay from '../../../components/Admin/InfoOverlay';
import {
  HIDE_INFO_OVERLAY,
  SHOW_INFO_OVERLAY,
} from '../../../store/actions/type';
import Spinner from '../../../components/Spinner';
import { Option } from '../../../interface/filterInterface';
import { Event } from '../../../interface/objects/simpleObject';
import { columnNameToValue, convertTo24Hr } from '../../../utils/utils';
import { FaTimes } from 'react-icons/fa';
import { updateSearchResults } from '../../../store/actions/search';
import EventCreate from '../../../components/Admin/EventCreate';
import {
  ADMIN_EVENTS_ALL_CITIES,
  ADMIN_EVENTS_CITY_SECTIONS,
  adminEventsForExpandedCity,
  filterAdminEventsByCity,
  readRememberedAdminEventsCity,
  writeRememberedAdminEventsCity,
} from '../../../utils/adminEventsCity';

const Index = () => {
  const [state, dispatch] = useStore();
  const {
    selections,
    loader,
    filter,
    search,
    actionDialog,
    hiddenColumns,
    auth,
  } = state;
  const { overlay } = auth;

  const [showFilter, setShowFilter] = useState(false);
  const [showHideDialog, setShowHideDialog] = useState(false);
  const [selectionMode, setSelectionMode] = useState(false);
  const [lastClickedSection, setLastClickedSection] = useState('');

  const [thisMonthEvents, setThisMonthEvents] = useState([] as Event[]);
  const [prevEvents, setPrevEvents] = useState([] as Event[]);

  // City accordion is the only city selector (LAF-121). Remember last open
  // section; only that body mounts its event list.
  const [expandedCity, setExpandedCity] = useState(ADMIN_EVENTS_ALL_CITIES);
  const [cityMemoryReady, setCityMemoryReady] = useState(false);

  // 2026-11-30: inbox default is soonest start first (not "None"/ingest order).
  const [sortBy, setSortBy] = useState(Constants.defaultAdminEventsSort);
  const [selectedColumn, setSelectedColumn] = useState('');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('asc');

  const [showSortOverlay, setShowSortOverlay] = useState(false);
  const [deletionResult, setDeletionResult] = useState({
    success: false,
    count: 0,
    error: null,
  });

  const [linkedAccounts, setLinkedAccounts] = useState<string[]>([]);

  const clearDeletionResult = () => {
    setDeletionResult({
      success: false,
      count: 0,
      error: null,
    });
  };

  const [createEvent, setCreateEvent] = useState(false);
  // Dense mobile chrome: hide header + search toolbar on scroll down,
  // reveal on scroll up (owner 2026-11-27). Desktop ignores this.
  const [chromeHidden, setChromeHidden] = useState(false);
  const scrollBodyRef = useRef<HTMLDivElement | null>(null);
  const lastScrollTopRef = useRef(0);

  const filterEventsByLinkedAccounts = (events: Event[]): Event[] => {
    // If linkedAccounts includes "all" or is empty, show all events
    // (the empty case previously fell through to the filter below, which
    // filtered out EVERYTHING for an admin with no linked accounts).
    if (linkedAccounts.length === 0 || linkedAccounts.includes('all')) {
      return events;
    }
    
    // Otherwise filter events to only show those from linked accounts
    return events.filter(event => {
      const posterUser = event.poster?.user?.toLowerCase();
      return posterUser && linkedAccounts.some(account => 
        account.toLowerCase() === posterUser
      );
    });
  };

  const fetchEvents = async () => {
    if (await requestMiddleware(dispatch)) {
      showLoadingDialog()(dispatch);
      readAdminEvents()
        .then((res) => {
          if (res.status == 200) {
            const events: Event[] = res.data.data;

            events
              .sort((a, b) => {
                const dateA = new Date(a.created_at);
                const dateB = new Date(b.created_at);
                return dateA < dateB ? -1 : dateA === dateB ? 0 : 1;
              })
              .reverse();

            const currentMonth = new Date().getMonth();
            const currentYear = new Date().getFullYear();

            const thisMonthEventsAll = events.filter((event) => {
              const eventDate = new Date(event.created_at);
              return (
                eventDate.getMonth() === currentMonth &&
                eventDate.getFullYear() === currentYear
              );
            });

            const prevEventsAll = events.filter((event) => {
              const eventDate = new Date(event.created_at);
              return (
                eventDate.getMonth() !== currentMonth ||
                eventDate.getFullYear() !== currentYear
              );
            });

            // Apply linked accounts filtering
            setThisMonthEvents(filterEventsByLinkedAccounts(thisMonthEventsAll));
            setPrevEvents(filterEventsByLinkedAccounts(prevEventsAll));
          }
          hideLoadingDialog()(dispatch);
        })
        .catch((error) => {
          const message = error || 'Error fetching events';
          dispatch({
            type: SHOW_INFO_OVERLAY,
            payload: { message, isError: true },
          });
          hideLoadingDialog()(dispatch);
        });
    }
  };

  const fetchLinkedAccounts = async () => {
    if (await requestMiddleware(dispatch)) {
      try {
        const adminEmail = localStorage.getItem('adminEmail');
        if (!adminEmail) {
          console.log('No admin email found in localStorage');
          return;
        }
        
        // Get all users
        const response = await getAllUsers();
        const users = response?.data?.users || [];
        
        // Find the current admin in the users list
        const currentUser = users.find((user: any) => user.email === adminEmail);
        
        if (currentUser && currentUser.linkedAccounts) {
          let parsedAccounts: string[] = [];
          
          try {
            // Try parsing as JSON first
            parsedAccounts = JSON.parse(currentUser.linkedAccounts);
          } catch (e) {
            // If not valid JSON, treat as comma-separated string
            parsedAccounts = currentUser.linkedAccounts.split(',').map((acc: string) => acc.trim());
          }
          
          console.log('Linked accounts for admin:', parsedAccounts);
          setLinkedAccounts(parsedAccounts);
        } else {
          console.log('No linked accounts found for admin:', adminEmail);
          setLinkedAccounts([]);
        }
      } catch (error) {
        console.error('Error fetching linked accounts:', error);
      }
    }
  };

  useEffect(() => {
    fetchEvents();
    //fetchLinkedAccounts();
  }, [linkedAccounts]);

  useEffect(() => {
    fetchLinkedAccounts();
  }, []);

  useEffect(() => {
    // localStorage only exists in the browser; hydrate after mount so SSR
    // and the first paint share the All-cities default, then open the
    // remembered city (owner: remember last; open that one expanded).
    const remembered = readRememberedAdminEventsCity(
      typeof window !== 'undefined' ? window.localStorage : null
    );
    setExpandedCity(remembered);
    setCityMemoryReady(true);
  }, []);

  const onCityExpandedChange = (city: string, open: boolean) => {
    if (open) {
      setExpandedCity(city);
      writeRememberedAdminEventsCity(
        city,
        typeof window !== 'undefined' ? window.localStorage : null
      );
      setLastClickedSection(city);
      return;
    }
    // Exclusive accordion: collapsing the open city leaves none expanded.
    if (expandedCity === city) {
      setExpandedCity('');
    }
  };

  useEffect(() => {
    const el = scrollBodyRef.current;
    if (!el) return;
    const onScroll = () => {
      const scrollTop = el.scrollTop;
      setChromeHidden((currentlyHidden) =>
        shouldHideAdminChrome({
          scrollTop,
          lastScrollTop: lastScrollTopRef.current,
          currentlyHidden,
        })
      );
      lastScrollTopRef.current = scrollTop;
    };
    el.addEventListener('scroll', onScroll, { passive: true });
    return () => el.removeEventListener('scroll', onScroll);
  }, []);

  const getNestedProperty = <T,>(object: T, path: string): any => {
    return path
      .split('.')
      .reduce((obj: any, key: string) => obj && obj[key], object as any);
  };

  const sortEvents = (events: Event[], sortOption: Option): Event[] => {
    if (!sortOption || sortOption.value === '') {
      return events;
    }

    const lastUnderscoreIndex = sortOption.value.lastIndexOf('_');
    const field = sortOption.value.substring(0, lastUnderscoreIndex);
    const order = sortOption.value.substring(lastUnderscoreIndex + 1);

    const parsePrice = (price: string): number => {
      if (price === 'NO COVER' || price === 'Free') {
        return 0;
      }
      if (price === 'SOLD OUT' || price === 'NaN') {
        return Number.POSITIVE_INFINITY;
      }
      const parsedPrice = parseFloat(price.replace(/[^0-9.-]+/g, ''));
      return isNaN(parsedPrice) ? 0 : parsedPrice;
    };

    return [...events].sort((a, b) => {
      let valA: any = getNestedProperty(a, field);
      let valB: any = getNestedProperty(b, field);

      switch (field) {
        case 'name':
        case 'artist':
        case 'host':
        case 'promoter':
        case 'ticket_link':
        case 'late':
        case 'link_in_bio':
        case 'rsvp_required':
        case 'num_events':
          valA = valA?.toString().toLowerCase() ?? '';
          valB = valB?.toString().toLowerCase() ?? '';
          break;
        case 'city':
          valA = getNestedProperty(a, 'venue.city')?.toLowerCase() ?? '';
          valB = getNestedProperty(b, 'venue.city')?.toLowerCase() ?? '';
          break;
        case 'state':
          valA = getNestedProperty(a, 'venue.state')?.toLowerCase() ?? '';
          valB = getNestedProperty(b, 'venue.state')?.toLowerCase() ?? '';
          break;
        case 'country':
          valA = getNestedProperty(a, 'venue.country')?.toLowerCase() ?? '';
          valB = getNestedProperty(b, 'venue.country')?.toLowerCase() ?? '';
          break;
        case 'account':
          valA = getNestedProperty(a, 'poster.user')?.toLowerCase() ?? '';
          valB = getNestedProperty(b, 'poster.user')?.toLowerCase() ?? '';
          break;
        case 'with_opener':
          valA = getNestedProperty(a, 'opener')?.toLowerCase() ?? '';
          valB = getNestedProperty(b, 'opener')?.toLowerCase() ?? '';
          break;
        case 'age':
          valA = getNestedProperty(a, 'age_barrier')?.toLowerCase() ?? '';
          valB = getNestedProperty(b, 'age_barrier')?.toLowerCase() ?? '';
          break;
        case 'offerings':
          valA = getNestedProperty(a, 'offering')?.toLowerCase() ?? '';
          valB = getNestedProperty(b, 'offering')?.toLowerCase() ?? '';
          break;
        case 'promoter':
          valA = getNestedProperty(a, 'promoter')?.toLowerCase() ?? '';
          valB = getNestedProperty(b, 'promoter')?.toLowerCase() ?? '';
          break;
        case 'timestamp':
        case 'created_at':
        case 'start_date':
        case 'end_date':
          valA = new Date(valA);
          valB = new Date(valB);
          break;
        case 'start_time':
        case 'end_time':
          valA = valA
            ? new Date(`1970-01-01T${convertTo24Hr(valA)}`)
            : new Date(0);
          valB = valB
            ? new Date(`1970-01-01T${convertTo24Hr(valB)}`)
            : new Date(0);
          break;
        case 'venue':
          valA = getNestedProperty(a, 'venue.name')?.toLowerCase() ?? '';
          valB = getNestedProperty(b, 'venue.name')?.toLowerCase() ?? '';
          break;
        case 'price':
          valA = parsePrice(valA ?? '');
          valB = parsePrice(valB ?? '');
          break;
        default:
          console.error(`Unrecognized sorting field: ${field}`);
          return 0; // No sorting applied if field is unrecognized
      }

      if (order === 'asc') {
        return valA < valB ? -1 : valA > valB ? 1 : 0;
      } else {
        return valA > valB ? -1 : valA < valB ? 1 : 0;
      }
    });
  };

  const sortedThisMonthEvents = useMemo(
    () => sortEvents(thisMonthEvents, sortBy),
    [thisMonthEvents, sortBy]
  );
  const sortedPrevEvents = useMemo(
    () => sortEvents(prevEvents, sortBy),
    [prevEvents, sortBy]
  );
  const sortedInboxEvents = useMemo(
    () => sortedThisMonthEvents.concat(sortedPrevEvents),
    [sortedThisMonthEvents, sortedPrevEvents]
  );
  const sortedFilteredEvents = useMemo(
    () => (filter.results ? sortEvents(filter.results, sortBy) : []),
    [filter.results, sortBy]
  );
  const sortedSearchEvents = useMemo(
    () => (search.eventResults ? sortEvents(search.eventResults, sortBy) : []),
    [search.eventResults, sortBy]
  );

  const deleteItemsInStack = async () => {
    if (selections.events) {
      const stackEventItems = { ...selections.events };
      // A row stands for its whole recurring series (the API lists one card
      // per series, carrying every occurrence in series_ids). Deleting the
      // row must delete the series, or the next occurrence simply takes its
      // place in the list tomorrow.
      const loaded: Event[] = [
        ...thisMonthEvents,
        ...prevEvents,
        ...(search.eventResults ?? []),
        ...(filter.results ?? []),
      ];
      const seriesOf = new Map<string, number[]>(
        loaded.map((e) => [e.id.toString(), e.series_ids ?? [e.id]])
      );
      const eventsToDelete = Array.from(
        new Set(
          Object.keys(stackEventItems).flatMap((id) =>
            (seriesOf.get(id) ?? [Number(id)]).map(String)
          )
        )
      );
      showSpinner()(dispatch);

      if (await requestMiddleware(dispatch)) {
        deleteEvents({ events: eventsToDelete })
          .then(() => {
            addToDeletedStack(stackEventItems)(dispatch);
            hideSpinner()(dispatch);
            resetSelections()(dispatch);
            setDeletionResult({
              success: true,
              count: eventsToDelete.length,
              error: null,
            });

            // Filter out the deleted events from the events list
            setThisMonthEvents((prev) =>
              prev.filter(
                (event) => !eventsToDelete.includes(event.id.toString())
              )
            );
            setPrevEvents((prev) =>
              prev.filter(
                (event) => !eventsToDelete.includes(event.id.toString())
              )
            );

            const updatedSearchResults =
              search.eventResults?.filter(
                (event: Event) => !eventsToDelete.includes(event.id.toString())
              ) || [];

            dispatch(
              updateSearchResults(updatedSearchResults, state.accountResults)
            );
          })
          .catch((error) => {
            hideSpinner()(dispatch);
            //console.log('Deletion error: ', error);
          });
      }
    }
  };

  const isFilterSet = () => {
    if (filter.filters.length > 1) {
      return true;
    } else {
      return filter.filters[0].values.length > 0;
    }
  };

  const onSortChange = (newValue: any) => {
    setSortBy(newValue as Option);
    if (newValue.value == '') {
      setSelectedColumn('');
    }
    const valueOfSelectedColumn = columnNameToValue(selectedColumn);
    if (!newValue.value.startsWith(valueOfSelectedColumn)) {
      setSelectedColumn('');
      setSortOrder('asc');
    } else if (newValue.value.startsWith(valueOfSelectedColumn)) {
      setSortOrder(sortOrder === 'desc' ? 'asc' : 'desc');
    }
  };

  const controlBtnClass =
    'flex group items-center gap-2 border-solid border-[1px] px-3 py-2 md:py-1 rounded-lg relative overflow-clip text-mist-white border-slate-black bg-slate-black md:bg-transparent-white shrink-0';

  const toggleSelectionMode = () => setSelectionMode((mode) => !mode);

  const eventsSectionSelectionProps = {
    selectionMode,
    onSelectionModeToggle: toggleSelectionMode,
  };

  return (
    <div className="w-full flex h-full font-montserrat overflow-hidden">
      <AdminSideBar
        currentPage="events"
        mobileTitle="Events"
        mobileBarHidden={chromeHidden}
        mobileTrailing={
          <button
            type="button"
            onClick={() => setCreateEvent(true)}
            className="bg-beaming-orange text-midnight font-semibold text-xs px-2.5 py-1.5 rounded-lg whitespace-nowrap"
          >
            + New
          </button>
        }
      />
      <div
        className={adminEventsDenseMainPaneClass()}
        onClick={() => {
          setShowFilter(false);
          setShowHideDialog(false);
          setShowSortOverlay(false);
          closePopup()(dispatch);
        }}
      >
        <nav className="hidden md:flex border-b-4 border-beaming-orange flex-wrap justify-start items-center pb-3 gap-3 md:gap-4">
          <div className={adminPageTitleClass()}>Manage Events</div>
          <button
            className="bg-slate-black px-4 md:px-6 p-2 text-white font-semibold rounded-lg hover:bg-stone-gray hover:font-semibold transition-all duration-300"
            onClick={() => {
              setCreateEvent(true);
            }}
          >
            + New Event
          </button>
        </nav>

        {/* Mobile toolbar — Search + icon-only Filter/Sort/More in one row.
            Fixed under the 56px header; slides away with it on scroll down. */}
        <div
          className={adminEventsDenseToolbarClass(chromeHidden)}
          onClick={(e) => e.stopPropagation()}
        >
          {loader.isSpinnerVisible && (
            <Spinner colorClass={'text-beaming-orange '} size={24} />
          )}
          <SearchBar
            allEvents={filterEventsByLinkedAccounts([
              ...thisMonthEvents,
              ...prevEvents,
            ])}
            placeholder="Search events"
            grow
          />
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              setShowFilter(!showFilter);
              setShowSortOverlay(false);
              setShowHideDialog(false);
            }}
            className={adminEventsDenseIconBtnClass(showFilter || isFilterSet())}
            aria-label="Filter"
            aria-pressed={showFilter || isFilterSet()}
          >
            <FiFilter className="w-4 h-4 z-[1]" />
          </button>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              setShowSortOverlay(!showSortOverlay);
              setShowFilter(false);
              setShowHideDialog(false);
            }}
            className={adminEventsDenseIconBtnClass(
              showSortOverlay || Boolean(sortBy?.value)
            )}
            aria-label="Sort"
            aria-pressed={showSortOverlay || Boolean(sortBy?.value)}
          >
            <BiSortAlt2 className="w-5 h-5 z-[1]" />
            {sortBy?.value ? (
              <FaTimes
                className="absolute top-0.5 right-0.5 w-2.5 h-2.5"
                onClick={(e) => {
                  e.stopPropagation();
                  setSortBy(Constants.defaultAdminEventsSort);
                  setSelectedColumn('');
                  setShowSortOverlay(false);
                }}
                aria-label="Clear sort"
              />
            ) : null}
          </button>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              setShowHideDialog(!showHideDialog);
              setShowFilter(false);
              setShowSortOverlay(false);
            }}
            className={adminEventsDenseIconBtnClass(showHideDialog)}
            aria-label="More"
            aria-pressed={showHideDialog}
          >
            <FiMoreHorizontal className="w-5 h-5 z-[1]" />
          </button>
          {showSortOverlay ? (
            <SortOverlay
              hide={() => setShowSortOverlay(false)}
              value={sortBy}
              onChange={onSortChange}
              options={Constants.eventsSortingOptions}
            />
          ) : null}
          {showFilter ? (
            <Filter
              hide={() => {
                setShowFilter(false);
                setShowHideDialog(false);
              }}
              isAdmin={true}
              existingEvents={[...thisMonthEvents, ...prevEvents]}
            />
          ) : null}
          {showHideDialog ? <EventColumnsHideOverlay /> : null}
        </div>

        {/* Desktop toolbar — unchanged controls */}
        <div className="hidden md:flex justify-between mt-5 mb-8 relative">
          <div></div>
          <div className="flex flex-wrap justify-evenly items-center gap-4 relative z-[3] min-w-0">
            {loader.isSpinnerVisible && (
              <Spinner colorClass={'text-beaming-orange mr-2 '} size={32} />
            )}
            <SearchBar allEvents={filterEventsByLinkedAccounts([...thisMonthEvents, ...prevEvents])} />
            <button
              onClick={(e) => {
                e.stopPropagation();
                setShowFilter(!showFilter);
                setShowSortOverlay(false);
                setShowHideDialog(false);
              }}
              className={controlBtnClass}
            >
              <div
                className={
                  'w-full h-full bg-pearl-white absolute top-0 left-0 z-0 opacity-0 group-hover:opacity-100 ' +
                  (isFilterSet() ? ' opacity-100 ' : '')
                }
              ></div>
              <FiFilter
                className={
                  'w-4 z-[1] text-mist-white filter group-hover:!brightness-0 ' +
                  (isFilterSet() ? ' !brightness-0 ' : '')
                }
              />
              <span
                className={
                  'z-[1] text-mist-white filter group-hover:!brightness-0 ' +
                  (isFilterSet() ? ' !brightness-0 ' : '')
                }
              >
                Filter
              </span>
            </button>
            <button
              onClick={(e) => {
                e.stopPropagation();
                setShowSortOverlay(!showSortOverlay);
                setShowFilter(false);
                setShowHideDialog(false);
              }}
              className={controlBtnClass}
            >
              <div
                className={
                  'w-full h-full bg-pearl-white absolute top-0 left-0 z-0 opacity-0 group-hover:opacity-100' +
                  (sortBy?.value == '' ? ' ' : ' opacity-100 ')
                }
              ></div>
              <BiSortAlt2
                className={
                  'w-5 h-5 z-[1] text-mist-white filter group-hover:!brightness-0 ' +
                  (sortBy?.value == '' ? ' ' : ' !brightness-0 ')
                }
              />
              <span
                className={
                  'z-[1] text-mist-white flex items-center gap-2 filter group-hover:!brightness-0 ' +
                  (sortBy?.value == '' ? ' ' : ' !brightness-0 ')
                }
              >
                Sort
                {sortBy?.value && (
                  <FaTimes
                    onClick={(e) => {
                      e.stopPropagation();
                      setSortBy(Constants.defaultAdminEventsSort);
                      setSelectedColumn('');
                      setShowSortOverlay(false);
                    }}
                  />
                )}
              </span>
            </button>
            {showSortOverlay ? (
              <SortOverlay
                hide={() => setShowSortOverlay(false)}
                value={sortBy}
                onChange={onSortChange}
                options={Constants.eventsSortingOptions}
              />
            ) : (
              <></>
            )}
            <button
              onClick={(e) => {
                e.stopPropagation();
                setShowHideDialog(!showHideDialog);
                setShowFilter(false);
                setShowSortOverlay(false);
              }}
              className={controlBtnClass}
            >
              <div
                className={
                  'w-full h-full bg-pearl-white absolute top-0 left-0 z-0 opacity-0 group-hover:opacity-100' +
                  (Object.keys(hiddenColumns.columns).length === 0
                    ? ' '
                    : ' opacity-100 ')
                }
              ></div>
              <FiEyeOff
                className={
                  'w-3 z-[1] text-mist-white filter group-hover:!brightness-0 ' +
                  (Object.keys(hiddenColumns.columns).length === 0
                    ? ' '
                    : ' !brightness-0 ')
                }
              />
              <span
                className={
                  'z-[1] text-mist-white filter group-hover:!brightness-0 ' +
                  (Object.keys(hiddenColumns.columns).length === 0
                    ? ' '
                    : ' !brightness-0 ')
                }
              >
                Hide
              </span>
            </button>
          </div>
          {showFilter ? (
            <Filter
              hide={() => {
                setShowFilter(false);
                setShowHideDialog(false);
              }}
              isAdmin={true}
              existingEvents={[...thisMonthEvents, ...prevEvents]}
            />
          ) : (
            <></>
          )}
          {showHideDialog ? <EventColumnsHideOverlay /> : <></>}
        </div>

        <div
          ref={scrollBodyRef}
          className={
            'flex-1 w-full overflow-x-auto overflow-y-auto pb-8 ' +
            adminEventsDenseContentPadClass()
          }
        >
          {/* In-flow spacer (not sticky pt-*) so fixed header+toolbar
              clear the first card; scrolls away when chrome hides via
              transform only — no layout jump / stuck scroll (LAF-81). */}
          <div
            className={adminEventsDenseScrollSpacerClass()}
            aria-hidden
          />
          <div className={adminEventsListWrapClass()}>
            {search.show ? (
              <EventsSection
                key="search"
                title="Search Results"
                subTitle={`Showing ${
                  search.eventResults?.length ?? 0
                } event(s)`}
                events={sortedSearchEvents}
                defaultIsExpanded={true}
                setSelectedColumn={setSelectedColumn}
                setSortBy={setSortBy}
                sortBy={sortBy}
                selectedColumn={selectedColumn}
                sortOrder={sortOrder}
                setSortOrder={setSortOrder}
                isAlt={false}
                onClick={() => {}}
                onEventUpdate={fetchEvents}
                {...eventsSectionSelectionProps}
              />
            ) : filter.show ? (
              <EventsSection
                key="filterEvents"
                title="Filtered Results"
                subTitle={`Showing ${filter.results?.length ?? 0} event(s)`}
                events={sortedFilteredEvents}
                defaultIsExpanded={true}
                setSelectedColumn={setSelectedColumn}
                setSortBy={setSortBy}
                selectedColumn={selectedColumn}
                sortOrder={sortOrder}
                setSortOrder={setSortOrder}
                sortBy={sortBy}
                isAlt={false}
                onClick={() => {}}
                onEventUpdate={fetchEvents}
                {...eventsSectionSelectionProps}
              />
            ) : (
              <>
                {/* City accordion = city selector (All + LA/CDMX/Berlin/Bali).
                    Remember last; only the expanded section mounts its list. */}
                <div className="flex-1 z-[1] flex flex-col gap-2 md:gap-4">
                  {cityMemoryReady
                    ? ADMIN_EVENTS_CITY_SECTIONS.map((section) => {
                        const count = filterAdminEventsByCity(
                          sortedInboxEvents,
                          section.value
                        ).length;
                        const isOpen = expandedCity === section.value;
                        const sectionEvents = isOpen
                          ? adminEventsForExpandedCity(
                              sortedInboxEvents,
                              section.value
                            )
                          : [];
                        return (
                          <EventsSection
                            key={section.value}
                            title={`${section.label} (${count})`}
                            subTitle={
                              isOpen
                                ? `Showing ${sectionEvents.length} event(s)`
                                : undefined
                            }
                            events={sectionEvents}
                            expanded={isOpen}
                            onExpandedChange={(open) =>
                              onCityExpandedChange(section.value, open)
                            }
                            isAlt={lastClickedSection !== section.value}
                            setSelectedColumn={setSelectedColumn}
                            setSortBy={setSortBy}
                            sortBy={sortBy}
                            sortOrder={sortOrder}
                            setSortOrder={setSortOrder}
                            selectedColumn={selectedColumn}
                            onClick={() => setLastClickedSection(section.value)}
                            onEventUpdate={fetchEvents}
                            {...eventsSectionSelectionProps}
                          />
                        );
                      })
                    : null}
                </div>
              </>
            )}
          </div>

          {Object.keys(selections.events).length > 0 ? (
            <DeleteRowsOverlay
              isAccounts={false}
              deleteItems={deleteItemsInStack}
            />
          ) : (
            <></>
          )}
          <EventDetails isEdit={true} denseAdminChrome />
        </div>
      </div>

      {loader.isVisible ? <LoadingDialog /> : <></>}
      {actionDialog.dialog != null ? <ActionDialog /> : <></>}
      {deletionResult.success || deletionResult.error ? (
        <DeletionConfirmationOverlay
          itemType={'Event'}
          result={deletionResult}
          onClose={clearDeletionResult}
        />
      ) : null}
      {overlay.isVisible && (
        <InfoOverlay
          message={overlay.message}
          onClose={() => dispatch({ type: HIDE_INFO_OVERLAY })}
        />
      )}
      {createEvent ? (
        <EventCreate
          isEdit={true}
          denseAdminChrome
          account={
            linkedAccounts.includes('all') || linkedAccounts.length === 0
              ? null
              : linkedAccounts[0]
          }
          onClose={() => setCreateEvent(false)}
        />
      ) : (
        <></>
      )}
    </div>
  );
};

export default Index;
