import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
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
import AdminEventsCitySelect from '../../../components/Admin/AdminEventsCitySelect';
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
  readAdminEventsPage,
  readAdminEventsSummary,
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
import { FilterItemProps, Option } from '../../../interface/filterInterface';
import { Event } from '../../../interface/objects/simpleObject';
import { columnNameToValue } from '../../../utils/utils';
import { FaTimes } from 'react-icons/fa';
import { updateSearchResults } from '../../../store/actions/search';
import EventCreate from '../../../components/Admin/EventCreate';
import {
  ADMIN_EVENTS_ALL_CITIES,
  ADMIN_EVENTS_PAGE_SIZE,
  AdminEventsCityOption,
  adminFilterRulesToQuery,
  buildAdminEventsCityOptions,
  buildAdminEventsListParams,
  readRememberedAdminEventsCity,
  writeRememberedAdminEventsCity,
} from '../../../utils/adminEventsCity';
import {
  adminEventIdsToDelete,
  adminInboxAfterSwipeDelete,
} from '../../../utils/adminEventSwipeDelete';

const formatFilterDate = (dateToFormat: Date) => {
  const month = (dateToFormat.getMonth() + 1).toString().padStart(2, '0');
  const day = dateToFormat.getDate().toString().padStart(2, '0');
  const year = dateToFormat.getFullYear();
  return `${month}/${day}/${year}`;
};

/** Flatten store filter rows into the shape adminFilterRulesToQuery expects. */
const filtersToRules = (filters: FilterItemProps[]) => {
  const rules = [];
  for (let i = 0; i < filters.length; i++) {
    const type = filters[i].type?.value;
    const condition = filters[i].condition?.value;
    if (!type || type === '') continue;
    if (!condition || condition === '') continue;
    let values: any[] = filters[i].values || [];
    if (type === 'date') {
      if (condition === 'between' && values.length >= 2) {
        values = [formatFilterDate(values[0]), formatFilterDate(values[1])];
      } else if (values[0]) {
        values = [formatFilterDate(values[0])];
      } else {
        continue;
      }
    }
    if (!values.length) continue;
    rules.push({ type, condition, values });
  }
  return rules;
};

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

  const [inboxEvents, setInboxEvents] = useState([] as Event[]);
  const [listTotal, setListTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [cityOptions, setCityOptions] = useState<AdminEventsCityOption[]>(
    () => buildAdminEventsCityOptions([])
  );

  // Sticky city dropdown remembers last selection (same localStorage key as
  // the old accordion so owners keep their place).
  const [selectedCity, setSelectedCity] = useState(ADMIN_EVENTS_ALL_CITIES);
  const [cityMemoryReady, setCityMemoryReady] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');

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
  const fetchSeqRef = useRef(0);
  const hasMoreRef = useRef(false);
  const loadingMoreRef = useRef(false);
  const inboxLenRef = useRef(0);

  hasMoreRef.current = hasMore;
  loadingMoreRef.current = loadingMore;
  inboxLenRef.current = inboxEvents.length;

  const filterQuery = useMemo(() => {
    if (!filter.show) return {};
    return adminFilterRulesToQuery(filtersToRules(filter.filters));
  }, [filter.filters, filter.show]);

  const filterEventsByLinkedAccounts = (events: Event[]): Event[] => {
    if (linkedAccounts.length === 0 || linkedAccounts.includes('all')) {
      return events;
    }
    return events.filter((event) => {
      const posterUser = event.poster?.user?.toLowerCase();
      return (
        posterUser &&
        linkedAccounts.some(
          (account) => account.toLowerCase() === posterUser
        )
      );
    });
  };

  const refreshCitySummary = useCallback(async () => {
    if (!(await requestMiddleware(dispatch))) return;
    try {
      const res = await readAdminEventsSummary();
      if (res.status === 200) {
        const cities = res.data?.data?.cities || [];
        setCityOptions(buildAdminEventsCityOptions(cities));
      }
    } catch (error) {
      console.error('Error fetching admin city summary:', error);
    }
  }, [dispatch]);

  const fetchEventsPage = useCallback(
    async (opts: { offset: number; append: boolean; showLoader?: boolean }) => {
      if (!(await requestMiddleware(dispatch))) return;
      const seq = ++fetchSeqRef.current;
      if (opts.showLoader !== false && !opts.append) {
        showLoadingDialog()(dispatch);
      }
      if (opts.append) {
        setLoadingMore(true);
      }
      const params = buildAdminEventsListParams({
        city: selectedCity,
        offset: opts.offset,
        limit: ADMIN_EVENTS_PAGE_SIZE,
        sort: sortBy?.value || 'start_date_asc',
        q: searchQuery,
        ...filterQuery,
      });
      try {
        const res = await readAdminEventsPage(params);
        if (seq !== fetchSeqRef.current) return;
        if (res.status === 200) {
          const body = res.data?.data || {};
          const rows: Event[] = filterEventsByLinkedAccounts(
            body.events || []
          );
          setListTotal(Number(body.total) || rows.length);
          setHasMore(Boolean(body.has_more));
          setInboxEvents((prev) => (opts.append ? [...prev, ...rows] : rows));
        }
      } catch (error) {
        if (seq !== fetchSeqRef.current) return;
        const message = error || 'Error fetching events';
        dispatch({
          type: SHOW_INFO_OVERLAY,
          payload: { message, isError: true },
        });
      } finally {
        if (seq === fetchSeqRef.current) {
          hideLoadingDialog()(dispatch);
          setLoadingMore(false);
        }
      }
    },
    // linkedAccounts is read inside filter helper via closure state
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [dispatch, selectedCity, sortBy, searchQuery, filterQuery, linkedAccounts]
  );

  const reloadInbox = useCallback(async () => {
    await refreshCitySummary();
    await fetchEventsPage({ offset: 0, append: false });
  }, [refreshCitySummary, fetchEventsPage]);

  // 2026-12-12 LAF-251: swipe delete used reloadInbox, which refetched the
  // first 25 and covered the list with Please Wait. Splice like bulk Delete.
  const onSwipeDeleted = useCallback(
    (event: Event) => {
      setInboxEvents(
        (prev) => adminInboxAfterSwipeDelete(prev, event).events
      );
      setListTotal((n) =>
        Math.max(0, n - adminEventIdsToDelete(event).length)
      );
      refreshCitySummary();
    },
    [refreshCitySummary]
  );

  const fetchLinkedAccounts = async () => {
    if (await requestMiddleware(dispatch)) {
      try {
        const adminEmail = localStorage.getItem('adminEmail');
        if (!adminEmail) {
          return;
        }
        const response = await getAllUsers();
        const users = response?.data?.users || [];
        const currentUser = users.find((user: any) => user.email === adminEmail);
        if (currentUser && currentUser.linkedAccounts) {
          let parsedAccounts: string[] = [];
          try {
            parsedAccounts = JSON.parse(currentUser.linkedAccounts);
          } catch (e) {
            parsedAccounts = currentUser.linkedAccounts
              .split(',')
              .map((acc: string) => acc.trim());
          }
          setLinkedAccounts(parsedAccounts);
        } else {
          setLinkedAccounts([]);
        }
      } catch (error) {
        console.error('Error fetching linked accounts:', error);
      }
    }
  };

  useEffect(() => {
    fetchLinkedAccounts();
  }, []);

  useEffect(() => {
    const remembered = readRememberedAdminEventsCity(
      typeof window !== 'undefined' ? window.localStorage : null
    );
    setSelectedCity(remembered);
    setCityMemoryReady(true);
  }, []);

  // Load summary + first page once city memory is ready; reload when city /
  // sort / search / filters change. Linked accounts only re-filter client-side
  // on the next fetch (avoid the old double full-inbox GET).
  useEffect(() => {
    if (!cityMemoryReady) return;
    fetchEventsPage({ offset: 0, append: false });
    refreshCitySummary();
  }, [cityMemoryReady, selectedCity, sortBy, searchQuery, filterQuery]);

  const onCityChange = (city: string) => {
    setSelectedCity(city);
    writeRememberedAdminEventsCity(
      city,
      typeof window !== 'undefined' ? window.localStorage : null
    );
    resetSelections()(dispatch);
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

      // Infinite scroll: load the next batch near the bottom.
      if (
        hasMoreRef.current &&
        !loadingMoreRef.current &&
        el.scrollHeight - scrollTop - el.clientHeight < 400
      ) {
        fetchEventsPage({
          offset: inboxLenRef.current,
          append: true,
          showLoader: false,
        });
      }
    };
    el.addEventListener('scroll', onScroll, { passive: true });
    return () => el.removeEventListener('scroll', onScroll);
  }, [fetchEventsPage]);

  const deleteItemsInStack = async () => {
    if (selections.events) {
      const stackEventItems = { ...selections.events };
      // A row stands for its whole recurring series (the API lists one card
      // per series, carrying every occurrence in series_ids). Deleting the
      // row must delete the series, or the next occurrence simply takes its
      // place in the list tomorrow.
      const loaded: Event[] = [
        ...inboxEvents,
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

            setInboxEvents((prev) =>
              prev.filter(
                (event) => !eventsToDelete.includes(event.id.toString())
              )
            );
            setListTotal((n) => Math.max(0, n - eventsToDelete.length));
            refreshCitySummary();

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

  const selectControl = (
    <button
      type="button"
      className={
        'shrink-0 text-beaming-orange font-semibold text-sm ' +
        'px-2 py-1 min-h-[40px] flex items-center'
      }
      onClick={(e) => {
        e.stopPropagation();
        toggleSelectionMode();
      }}
    >
      {selectionMode ? 'Done' : 'Select'}
    </button>
  );

  const listSubtitle = `Showing ${inboxEvents.length} of ${listTotal} event(s)`;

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
            placeholder="Search events"
            grow
            onServerQuery={setSearchQuery}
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
              serverSideAdmin
              existingEvents={inboxEvents}
            />
          ) : null}
          {showHideDialog ? <EventColumnsHideOverlay /> : null}
        </div>

        {/* Desktop toolbar — unchanged controls */}
        <div className="hidden md:flex justify-between mt-5 mb-4 relative">
          <div></div>
          <div className="flex flex-wrap justify-evenly items-center gap-4 relative z-[3] min-w-0">
            {loader.isSpinnerVisible && (
              <Spinner colorClass={'text-beaming-orange mr-2 '} size={32} />
            )}
            <SearchBar onServerQuery={setSearchQuery} />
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
              serverSideAdmin
              existingEvents={inboxEvents}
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
          {/* In-flow spacer (not sticky pt-*) so fixed header+toolbar+city
              clear the first card; scrolls away when chrome hides via
              transform only — no layout jump / stuck scroll (LAF-81). */}
          <div
            className={adminEventsDenseScrollSpacerClass()}
            aria-hidden
          />
          <div className={adminEventsListWrapClass()}>
            {cityMemoryReady ? (
              <AdminEventsCitySelect
                options={cityOptions}
                value={selectedCity}
                onChange={onCityChange}
                selectControl={selectControl}
                chromeHidden={chromeHidden}
              />
            ) : null}
            <div className="text-sm text-stone-gray px-1 mb-2">
              {listSubtitle}
            </div>
            <EventsSection
              key={`city_${selectedCity}_${sortBy?.value || ''}_${searchQuery}`}
              title=""
              events={inboxEvents}
              flatList
              defaultIsExpanded={true}
              setSelectedColumn={setSelectedColumn}
              setSortBy={setSortBy}
              sortBy={sortBy}
              selectedColumn={selectedColumn}
              sortOrder={sortOrder}
              setSortOrder={setSortOrder}
              isAlt={false}
              onClick={() => {}}
              onEventUpdate={reloadInbox}
              onSwipeDeleted={onSwipeDeleted}
              selectionMode={selectionMode}
            />
            {loadingMore ? (
              <div className="flex justify-center py-4">
                <Spinner colorClass="text-beaming-orange" size={28} />
              </div>
            ) : null}
            {!loadingMore && !hasMore && inboxEvents.length > 0 ? (
              <div className="text-center text-stone-gray text-sm py-3">
                {listTotal} event{listTotal === 1 ? '' : 's'} in this view
              </div>
            ) : null}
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
