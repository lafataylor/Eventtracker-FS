import React, { useEffect, useRef, useState } from 'react';
import AdminSideBar from '../../../components/Admin/AdminSideBar';
import { adminPageTitleClass } from '../../../utils/adminMobileLayout';
import {
  adminDupesChromeClass,
  adminDupesDeleteAllLabel,
  adminDupesEventColClass,
  adminDupesEventRowClass,
  adminDupesEventWidthClass,
  adminDupesFlaggedHelpText,
  adminDupesGroupActionsClass,
  adminDupesGroupCardClass,
  adminDupesGroupHeaderClass,
  adminDupesHeaderNavClass,
  adminDupesKeepAllLabel,
  adminDupesKeepButtonClass,
  adminDupesListPadClass,
  adminDupesMainPaneClass,
  adminDupesPairsHelpText,
  adminDupesScrollSpacerClass,
  adminDupesSelectAllRowClass,
  adminDupesViewTabClass,
} from '../../../utils/adminDupesCompare';
import { shouldHideAdminChrome } from '../../../utils/adminEventsDense';
import { IoIosInformationCircle } from 'react-icons/io';
import { useStore } from '../../../store/store';
import LoadingDialog from '../../../components/overlay/LoadingDialog';
import ActionDialog from '../../../components/overlay/ActionDialog';
import EventCard from '../../../components/Dashboard/EventCard';
import Spinner from '../../../components/Spinner';
import InfoOverlay from '../../../components/Admin/InfoOverlay';
import EventDetails from '../../../components/Dashboard/EventDetails';
import {
  requestMiddleware,
  readEventMatchGroups,
  resolveEventMatchGroup,
  readAdminDuplicates,
  recoverDuplicate,
  deleteEvents,
} from '../../../services/lib/admin';
import { HIDE_INFO_OVERLAY, SHOW_INFO_OVERLAY } from '../../../store/actions/type';
import { Event } from '../../../interface/objects/simpleObject';
import { pageChunks } from '../../../utils/pageChunks';
import {
  arrowPicks,
  dupeReasonChipClass,
  dupeReasonChipStyle,
  groupHeaderLabels,
  groupReasonChips,
  idsToKeep,
  initialKeepId,
  matchIdsForSelectedGroups,
  reviewKeyAction,
  togglePinned,
} from '../../../utils/duplicateReview';

type ViewMode = 'pairs' | 'flagged';

// A hidden row carries why it is hidden and, for a collapse, the row it was
// kept instead of — so a restore decision needs no search on the main page.
type FlaggedEvent = Event & {
  hidden_reason?: 'duplicate' | 'flagged_by_scraper' | 'classified_non_event';
  kept_instead?: { id: number; name: string | null; start_date: string | null;
                   orig_link: string | null } | null;
};

// The review page as GROUPS (owner 2026-09-18). Strong edges (~90+ /
// same Instagram post) still transitive-union; weak wide-net pairs stay
// pairwise so unrelated same-day events do not glue into one card with
// a union of reason chips (owner 2026-12-02).
interface GroupPair {
  match_id: number;
  event_a_id: number;
  event_b_id: number;
  score: number;
  match_type: string;
  // Why this pair matched (LAF-128). Atomic chips; combo reasons expand to several.
  reason?: string;
  chips?: { id: string; label: string; color: string }[];
}
interface Group {
  key: number;
  strong?: boolean;
  soonest: string | null;
  later_dates?: number;
  suggested_keep_id?: number;
  suggested_keep_reason?: string;
  events: Event[];
  pairs: GroupPair[];
}
const PAGE_SIZE = 20;
// get_event_match_groups caps `limit` at this (event/views.py).
const MAX_GROUPS_PER_REQUEST = 100;


const Index = () => {
  const [state, dispatch] = useStore();
  const { loader, actionDialog, auth, eventDetailsDialog } = state;
  const { overlay } = auth;

  const [view, setView] = useState<ViewMode>('pairs');
  // Keyboard / restore help stays available but off by default — the tall
  // always-on paragraph ate the first screen of flyers (owner 2026-12-06).
  const [showHelp, setShowHelp] = useState(false);
  // Hide title/tabs/select-all chrome on scroll-down (Manage Events pattern).
  const [chromeHidden, setChromeHidden] = useState(false);
  const scrollBodyRef = useRef<HTMLDivElement | null>(null);
  const lastScrollTopRef = useRef(0);
  const [groups, setGroups] = useState<Group[]>([]);
  const [totalGroups, setTotalGroups] = useState(0);
  const [pendingTotal, setPendingTotal] = useState(0);
  // "Previously flagged": single events the OLD scraper hid via is_duplicate
  // before that auto-flagging was retired. Kept as a recovery path so an event
  // wrongly hidden by the old logic can be restored, and — behind the
  // 'merged' scope — so can rows collapsed by the duplicate pass, each shown
  // with what was kept instead (see the scope switch below).
  const [flagged, setFlagged] = useState<FlaggedEvent[]>([]);
  const [flaggedTotal, setFlaggedTotal] = useState(0);
  const [flaggedScope, setFlaggedScope] = useState<'flagged' | 'merged' | 'non_event'>('flagged');
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  // A set, not a scalar: resolving two cards at once must keep both disabled
  // independently (a scalar re-enabled the first card mid-flight).
  const [busyIds, setBusyIds] = useState<Set<number>>(new Set());
  // Keyboard review: one group is active, the fuller flyer starts selected,
  // Enter keeps and hops, arrows change the pick, Space pins an extra card.
  const [activeGroupKey, setActiveGroupKey] = useState<number | null>(null);
  const [focusId, setFocusId] = useState<number | null>(null);
  const [keepPicks, setKeepPicks] = useState<number[]>([]);
  const [pinningExtras, setPinningExtras] = useState(false);
  const groupsRef = useRef<Group[]>([]);
  const resolveRef = useRef<(
    g: Group,
    action: 'keep' | 'keep_all' | 'delete_all',
    keepId?: number,
    keepIds?: number[],
  ) => Promise<void>>(async () => {});
  const reviewRef = useRef({
    activeGroupKey: null as number | null,
    focusId: null as number | null,
    keepPicks: [] as number[],
    pinningExtras: false,
    busy: false,
    detailsOpen: false,
  });

  const notify = (message: unknown, isError = false) =>
    dispatch({
      type: SHOW_INFO_OVERLAY,
      // InfoOverlay renders the message as a React child; an Error object here
      // throws "Objects are not valid as a React child" and white-screens the
      // page. Coerce anything non-string (axios rejections are strings, but
      // requestMiddleware and runtime errors are Error objects).
      payload: {
        message:
          typeof message === 'string'
            ? message
            : (message as any)?.message || 'Something went wrong.',
        isError,
      },
    });

  const fetchFlagged = async (loadMoreOffset: number = 0,
                              scope: 'flagged' | 'merged' | 'non_event' = flaggedScope) => {
    if (!(await requestMiddleware(dispatch))) return;
    setIsLoading(true);
    setLoadError(false);
    try {
      const res = await readAdminDuplicates(loadMoreOffset, scope);
      if (res.status === 200) {
        const page = res.data?.duplicate_events || [];
        setFlagged((prev) => (loadMoreOffset > 0 ? [...prev, ...page] : page));
        setFlaggedTotal(res.data?.total ?? page.length);
      } else {
        setLoadError(true);
      }
    } catch (error) {
      setLoadError(true);
      notify((error as string) || 'Error loading flagged events', true);
    } finally {
      setIsLoading(false);
    }
  };

  const restore = async (eventId: number) => {
    if (!(await requestMiddleware(dispatch))) return;
    setBusyIds((prev) => new Set(prev).add(eventId));
    try {
      await recoverDuplicate(String(eventId));
      setFlagged((prev) => prev.filter((e) => e.id !== eventId));
      setSelectedFlagged((prev) => {
        const next = new Set(prev); next.delete(eventId); return next;
      });
      notify('Event restored to the site.', false);
    } catch (error) {
      notify('Could not restore the event. Please try again.', true);
    } finally {
      setBusyIds((prev) => {
        const next = new Set(prev);
        next.delete(eventId);
        return next;
      });
    }
  };

  // The old duplicates page let the owner permanently delete junk (spam or
  // broken rows that should never go live). Restore-only left those with no
  // exit: past-dated rows never appear on /admin/events either.
  const removeForever = async (eventId: number) => {
    if (!window.confirm('Delete this event permanently? This cannot be undone.')) {
      return;
    }
    if (!(await requestMiddleware(dispatch))) return;
    setBusyIds((prev) => new Set(prev).add(eventId));
    try {
      await deleteEvents({ events: [String(eventId)] });
      setFlagged((prev) => prev.filter((e) => e.id !== eventId));
      setSelectedFlagged((prev) => {
        const next = new Set(prev); next.delete(eventId); return next;
      });
      notify('Event deleted.', false);
    } catch (error) {
      notify('Could not delete the event. Please try again.', true);
    } finally {
      setBusyIds((prev) => {
        const next = new Set(prev);
        next.delete(eventId);
        return next;
      });
    }
  };

  // `quiet` reloads in place (after a verdict): no full-page spinner, and
  // `limit` covers everything already loaded, so resolving a group on the
  // fourth "Load more" does not throw the owner back to the first twenty.
  const fetchGroups = async (offset: number = 0, limit: number = PAGE_SIZE, quiet = false) => {
    if (!(await requestMiddleware(dispatch))) return;
    if (offset === 0 && !quiet) setIsLoading(true);
    setLoadError(false);
    try {
      const res = await readEventMatchGroups(limit, offset);
      if (res.status === 200) {
        const page: Group[] = res.data?.groups || [];
        setGroups((prev) => (offset === 0 ? page : [...prev, ...page]));
        setTotalGroups(res.data?.total_groups || 0);
        setPendingTotal(res.data?.pending_total || 0);
        if (offset === 0) setSelectedGroups(new Set());
      } else {
        setLoadError(true);
        notify('Could not load duplicates. Please refresh.', true);
      }
    } catch (error) {
      setLoadError(true);
      notify((error as string) || 'Error loading duplicates', true);
    } finally {
      setIsLoading(false);
    }
  };

  // Reload, in place, everything already on screen. The API answers at most
  // MAX_GROUPS_PER_REQUEST groups per request, so a long list is re-read in
  // chunks; a single capped request dropped everything past the hundredth
  // group after a verdict (review of PR #8).
  const reloadLoadedGroups = async () => {
    for (const { offset, limit } of pageChunks(groups.length, MAX_GROUPS_PER_REQUEST, PAGE_SIZE)) {
      await fetchGroups(offset, limit, true);
    }
  };

  useEffect(() => {
    setBusyIds(new Set());
    setChromeHidden(false);
    lastScrollTopRef.current = 0;
    if (view === 'pairs') fetchGroups(0);
    else fetchFlagged();
  }, [view]);

  // --- bulk selection (owner: "select multiple / select all and delete") ---
  const [selectedGroups, setSelectedGroups] = useState<Set<number>>(new Set());
  const [selectedFlagged, setSelectedFlagged] = useState<Set<number>>(new Set());
  const [bulkBusy, setBulkBusy] = useState(false);
  const toggleGroup = (key: number) =>
    setSelectedGroups((prev) => {
      const next = new Set(prev);
      next.has(key) ? next.delete(key) : next.add(key);
      return next;
    });
  const toggleFlagged = (id: number) =>
    setSelectedFlagged((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });

  // Bulk = one resolve with every selected group's match_ids, then refetch.
  // A per-group loop stopped after the first when later calls saw empty
  // pending (shared events across weak cards) or failed mid-flight
  // (owner 2026-12-06: Select all loaded → Delete all left the rest).
  const bulkGroups = async (action: 'keep_all' | 'delete_all') => {
    const picked = groups.filter((g) => selectedGroups.has(g.key));
    if (picked.length === 0) return;
    if (action === 'delete_all' &&
        !window.confirm(`Delete every event of ${picked.length} selected group${picked.length === 1 ? '' : 's'}? ` +
                        'Their Instagram posts will be blacklisted so the nightly scan cannot re-add them. ' +
                        'This cannot be undone.')) return;
    if (!(await requestMiddleware(dispatch))) return;
    setBulkBusy(true);
    const matchIds = matchIdsForSelectedGroups(groups, selectedGroups);
    let ok = 0, failed = 0;
    try {
      await resolveEventMatchGroup(matchIds, action);
      ok = picked.length;
    } catch (error) {
      // axiosClient rejects with a string, so status is not readable here;
      // treat a hard failure as "none of the selection finished".
      failed = picked.length;
    }
    setSelectedGroups(new Set());
    setBulkBusy(false);
    notify(failed === 0
      ? `${ok} group${ok === 1 ? '' : 's'} ${action === 'delete_all' ? 'deleted' : 'kept'}.`
      : `${ok} done, ${failed} failed — the rest are still in the list.`, failed > 0);
    reloadLoadedGroups();
  };

  // One verdict for a whole group. The server hides, rejects or deletes
  // every member and carries the verdict to the other dates of the same
  // posts, so the group (and its later-week twins) leave the list together.
  const resolveGroup = async (
    g: Group,
    action: 'keep' | 'keep_all' | 'delete_all',
    keepId?: number,
    keepIds?: number[],
  ) => {
    // Select-all then Delete all / Keep all on any checked card (or ]) must
    // clear every selected group, not only the active one (owner 2026-12-06).
    if (
      (action === 'keep_all' || action === 'delete_all') &&
      selectedGroups.size > 1 &&
      selectedGroups.has(g.key)
    ) {
      return bulkGroups(action);
    }
    if (action === 'delete_all' &&
        !window.confirm(`Delete all ${g.events.length} events of this group? Their posts will be blacklisted. This cannot be undone.`)) return;
    if (!(await requestMiddleware(dispatch))) return;
    setBusyIds((prev) => new Set(prev).add(g.key));
    try {
      await resolveEventMatchGroup(g.pairs.map((p) => p.match_id), action, keepId, keepIds);
      // Refetch rather than drop the group locally: a verdict also carries
      // to later weeks of the same posts, and a hidden member removes other
      // groups from the list, so only the server knows what is left.
      await reloadLoadedGroups();
      if (action === 'delete_all') notify('All deleted; their posts are blacklisted.', false);
      // Keep and keep-all: no toast. Enter / [ should hop to the next group
      // without a 2-second overlay in the way (owner 2026-11-14).
    } catch (error) {
      notify('Could not save your choice. Please try again.', true);
    } finally {
      setBusyIds((prev) => { const next = new Set(prev); next.delete(g.key); return next; });
    }
  };

  const bulkFlagged = async (kind: 'restore' | 'delete') => {
    const ids = flagged.filter((e) => selectedFlagged.has(e.id)).map((e) => e.id);
    if (ids.length === 0) return;
    if (kind === 'delete' &&
        !window.confirm(`Delete ${ids.length} event${ids.length === 1 ? '' : 's'} permanently? This cannot be undone.`)) return;
    if (!(await requestMiddleware(dispatch))) return;
    setBulkBusy(true);
    let failed = 0;
    if (kind === 'delete') {
      // deleteEvents already takes a list (and blacklists each link).
      try { await deleteEvents({ events: ids.map(String) }); }
      catch { failed = ids.length; }
    } else {
      for (const id of ids) {
        try { await recoverDuplicate(String(id)); } catch { failed++; }
      }
    }
    setSelectedFlagged(new Set());
    setBulkBusy(false);
    notify(failed === 0
      ? `${ids.length} event${ids.length === 1 ? '' : 's'} ${kind === 'delete' ? 'deleted' : 'restored'}.`
      : `${ids.length - failed} done, ${failed} failed.`, failed > 0);
    fetchFlagged(0);
  };

  const activateGroup = (g: Group | undefined) => {
    if (!g) {
      setActiveGroupKey(null);
      setFocusId(null);
      setKeepPicks([]);
      setPinningExtras(false);
      return;
    }
    const keep = initialKeepId(g.events.map((e) => e.id), g.suggested_keep_id ?? null);
    setActiveGroupKey(g.key);
    setFocusId(keep);
    setKeepPicks(keep != null ? [keep] : []);
    setPinningExtras(false);
  };

  groupsRef.current = groups;
  resolveRef.current = resolveGroup;
  reviewRef.current = {
    activeGroupKey,
    focusId,
    keepPicks,
    pinningExtras,
    busy: busyIds.size > 0 || bulkBusy,
    detailsOpen: eventDetailsDialog.event != null,
  };

  useEffect(() => {
    if (view !== 'pairs') return;
    if (groups.length === 0) {
      activateGroup(undefined);
      return;
    }
    if (!groups.some((g) => g.key === activeGroupKey)) {
      activateGroup(groups[0]);
    }
  }, [groups, view]);

  useEffect(() => {
    if (view !== 'pairs' || activeGroupKey == null) return;
    const el = document.querySelector(`[data-review-group="${activeGroupKey}"]`);
    // inline nearest + page overflow-x-hidden: do not pan the orange group
    // sideways when hopping between review clusters (LAF-200).
    if (el) {
      (el as HTMLElement).scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }
  }, [activeGroupKey, view]);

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
  }, [view, isLoading]);

  // An open help blurb should not float alone after the chrome slides away.
  useEffect(() => {
    if (chromeHidden) setShowHelp(false);
  }, [chromeHidden]);

  useEffect(() => {
    if (view !== 'pairs') return;
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target?.isContentEditable) {
        return;
      }
      const action = reviewKeyAction(e.key);
      if (!action) return;
      const live = reviewRef.current;
      const list = groupsRef.current;
      // An open public sheet owns the keyboard (Escape closes it).
      if (live.busy || live.detailsOpen || list.length === 0) return;
      const g = list.find((x) => x.key === live.activeGroupKey) || list[0];
      if (!g) return;
      e.preventDefault();
      const eventIds = g.events.map((ev) => ev.id);
      if (action.type === 'arrow') {
        const moved = arrowPicks(
          eventIds, live.keepPicks, live.focusId, action.direction, live.pinningExtras,
        );
        setActiveGroupKey(g.key);
        setFocusId(moved.focus);
        setKeepPicks(moved.picks);
        return;
      }
      if (action.type === 'pin') {
        if (live.focusId == null) return;
        setKeepPicks(togglePinned(live.keepPicks, live.focusId));
        setPinningExtras(true);
        return;
      }
      if (action.type === 'keep') {
        const ids = idsToKeep(live.keepPicks, live.focusId);
        if (ids.length === 0) return;
        resolveRef.current(g, 'keep', ids.length === 1 ? ids[0] : undefined, ids);
        return;
      }
      if (action.type === 'keep_all') {
        resolveRef.current(g, 'keep_all');
        return;
      }
      resolveRef.current(g, 'delete_all');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [view]);

  const showPairsSelectAll = view === 'pairs' && !isLoading && groups.length > 0;
  const showFlaggedSelectAll =
    view === 'flagged' && !isLoading && flagged.length > 0;

  return (
    <div className="w-full flex h-full font-montserrat overflow-hidden">
      <AdminSideBar
        currentPage="duplicates"
        mobileTitle="Duplicates"
        mobileBarHidden={chromeHidden}
      />
      <div className={adminDupesMainPaneClass()}>
        <nav className={adminDupesHeaderNavClass()}>
          <div className={adminPageTitleClass()}>Duplicates</div>
          {!isLoading && view === 'pairs' && (
            <div className="text-lg text-stone-gray self-end pb-0.5">
              {totalGroups} group{totalGroups === 1 ? '' : 's'} to review ({pendingTotal} pair{pendingTotal === 1 ? '' : 's'})
            </div>
          )}
        </nav>

        {/* Tabs + select-all live in header chrome (not a list row). Phone:
            fixed under the admin bar and hide on scroll-down with it. */}
        <div className={adminDupesChromeClass(chromeHidden)}>
          <div className="flex items-center gap-2 flex-wrap">
            {(['pairs', 'flagged'] as ViewMode[]).map((v) => (
              <button
                key={v}
                onClick={() => setView(v)}
                className={adminDupesViewTabClass(view === v)}
              >
                {v === 'pairs' ? 'Duplicate pairs' : 'Previously flagged'}
              </button>
            ))}
            <button
              type="button"
              className="p-1 text-beaming-orange hover:opacity-80"
              aria-label={showHelp ? 'Hide review tips' : 'Show review tips'}
              aria-expanded={showHelp}
              aria-controls="duplicates-help"
              onClick={() => setShowHelp((open) => !open)}
            >
              <IoIosInformationCircle className="w-5 h-5" />
            </button>
            {!isLoading && view === 'pairs' && (
              <span className="md:hidden text-sm text-stone-gray">
                {totalGroups} group{totalGroups === 1 ? '' : 's'}
              </span>
            )}
          </div>

          {(showPairsSelectAll || showFlaggedSelectAll) && (
            <div className={adminDupesSelectAllRowClass()}>
              {showPairsSelectAll && (
                <>
                  <label className="flex items-center gap-2 text-sm cursor-pointer">
                    <input
                      type="checkbox"
                      checked={
                        selectedGroups.size > 0 &&
                        selectedGroups.size === groups.length
                      }
                      onChange={(e) =>
                        setSelectedGroups(
                          e.target.checked
                            ? new Set(groups.map((g) => g.key))
                            : new Set()
                        )
                      }
                    />
                    Select all loaded
                  </label>
                  {selectedGroups.size > 0 && (
                    <>
                      <span className="text-stone-gray text-sm">
                        {selectedGroups.size} selected
                      </span>
                      <button
                        className="py-1 px-3 rounded-lg border border-stone-gray text-off-white hover:border-beaming-orange disabled:opacity-50 text-sm"
                        onClick={() => bulkGroups('keep_all')}
                        disabled={bulkBusy}
                      >
                        Keep all of each
                      </button>
                      <button
                        className="py-1 px-3 rounded-lg border border-stone-gray text-off-white hover:border-red-500 hover:text-red-400 disabled:opacity-50 text-sm"
                        onClick={() => bulkGroups('delete_all')}
                        disabled={bulkBusy}
                      >
                        Delete all of each
                      </button>
                      {bulkBusy && (
                        <Spinner colorClass="text-beaming-orange" size={18} />
                      )}
                    </>
                  )}
                </>
              )}
              {showFlaggedSelectAll && (
                <>
                  <label className="flex items-center gap-2 text-sm cursor-pointer">
                    <input
                      type="checkbox"
                      checked={
                        selectedFlagged.size > 0 &&
                        selectedFlagged.size === flagged.length
                      }
                      onChange={(e) =>
                        setSelectedFlagged(
                          e.target.checked
                            ? new Set(flagged.map((ev) => ev.id))
                            : new Set()
                        )
                      }
                    />
                    Select all loaded
                  </label>
                  {selectedFlagged.size > 0 && (
                    <>
                      <span className="text-stone-gray text-sm">
                        {selectedFlagged.size} selected
                      </span>
                      <button
                        className="py-1 px-3 rounded-lg border border-stone-gray text-off-white hover:border-beaming-orange disabled:opacity-50 text-sm"
                        onClick={() => bulkFlagged('restore')}
                        disabled={bulkBusy}
                      >
                        Restore selected
                      </button>
                      <button
                        className="py-1 px-3 rounded-lg border border-stone-gray text-off-white hover:border-red-500 hover:text-red-400 disabled:opacity-50 text-sm"
                        onClick={() => bulkFlagged('delete')}
                        disabled={bulkBusy}
                      >
                        Delete selected
                      </button>
                      {bulkBusy && (
                        <Spinner colorClass="text-beaming-orange" size={18} />
                      )}
                    </>
                  )}
                </>
              )}
            </div>
          )}

          {showHelp && (
            <p
              id="duplicates-help"
              className="text-sm text-stone-gray max-w-3xl md:px-3"
            >
              {view === 'pairs'
                ? adminDupesPairsHelpText()
                : adminDupesFlaggedHelpText()}
            </p>
          )}
        </div>

        <div ref={scrollBodyRef} className={adminDupesListPadClass()}>
          <div className={adminDupesScrollSpacerClass()} aria-hidden />
          {isLoading ? (
            <div className="w-full h-64 flex items-center justify-center">
              <Spinner colorClass="text-beaming-orange" size={48} />
            </div>
          ) : loadError ? (
            <div className="w-full h-64 flex flex-col items-center justify-center gap-3">
              <div className="text-xl">Couldn’t load duplicates.</div>
              <button
                className="py-2 px-6 rounded-lg bg-beaming-orange text-black font-semibold"
                onClick={() => (view === 'pairs' ? fetchGroups(0) : fetchFlagged())}
              >
                Try again
              </button>
            </div>
          ) : view === 'flagged' ? (
            <>
            {/* Two different kinds of hidden row, kept apart on purpose: the
                scraper's old flags are the restorable ones, and would be
                buried under ~25k duplicate collapses if merged into one list. */}
            <div className="flex gap-2 mb-4 flex-wrap">
              {([['flagged', 'Flagged (old scraper)'],
                 ['merged', 'Hidden as duplicates'],
                 ['non_event', 'Hidden as not an event']] as const).map(([s, label]) => (
                <button
                  key={s}
                  className={`px-3 py-1 rounded-lg text-sm ${
                    flaggedScope === s
                      ? 'bg-beaming-orange text-black font-semibold'
                      : 'border border-stone-gray text-off-white'}`}
                  onClick={() => {
                    setFlaggedScope(s);
                    setFlagged([]);
                    setFlaggedTotal(0);
                    setSelectedFlagged(new Set());
                    fetchFlagged(0, s);
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
            {flagged.length === 0 ? (
              <div className="w-full h-64 flex flex-col items-center justify-center gap-2">
                <div className="text-2xl font-bold">Nothing here 🎉</div>
                <div className="text-stone-gray">
                  {flaggedScope === 'merged'
                    ? 'No duplicates have been hidden yet.'
                    : flaggedScope === 'non_event'
                    ? 'Nothing has been classified as not-an-event.'
                    : 'No previously-flagged events to review.'}
                </div>
              </div>
            ) : (
              <div className="flex flex-wrap gap-6">
                {flagged.map((event) => (
                  <div
                    key={`flagged-${event.id}`}
                    className="p-4 bg-stone-gray bg-opacity-20 rounded-2xl flex flex-col items-center gap-3"
                  >
                    <label className="w-64 flex items-center gap-2 text-sm cursor-pointer">
                      <input
                        type="checkbox"
                        checked={selectedFlagged.has(event.id)}
                        onChange={() => toggleFlagged(event.id)}
                      />
                      Select
                    </label>
                    <div className="w-64">
                      <EventCard
                        event={event}
                        disabled={false}
                        isFavorite={false}
                        hideFavorite={true}
                      />
                    </div>
                    {/* Why it is hidden, and what survived in its place, so a
                        restore decision needs no search on the main page. */}
                    <div className="w-64 text-xs text-stone-gray">
                      {event.kept_instead ? (
                        <>
                          Hidden as a duplicate. Kept instead:{' '}
                          <span className="text-off-white">
                            {event.kept_instead.name || 'untitled event'}
                          </span>
                          {event.kept_instead.start_date
                            ? ` (${new Date(event.kept_instead.start_date).toLocaleDateString()})`
                            : ''}
                        </>
                      ) : event.hidden_reason === 'classified_non_event' ? (
                        'The extractor decided this is not an event, so it is kept off the site. Restore if it got that wrong.'
                      ) : (
                        'Flagged by the scraper as not an event.'
                      )}
                    </div>
                    <button
                      className="py-2 px-4 w-64 rounded-lg bg-beaming-orange text-black font-semibold disabled:opacity-50"
                      onClick={() => restore(event.id)}
                      disabled={busyIds.has(event.id) || bulkBusy}
                    >
                      Restore to site
                    </button>
                    <button
                      className="py-2 px-4 w-64 rounded-lg border border-stone-gray text-off-white hover:border-red-500 hover:text-red-400 disabled:opacity-50"
                      onClick={() => removeForever(event.id)}
                      disabled={busyIds.has(event.id) || bulkBusy}
                    >
                      Delete permanently
                    </button>
                  </div>
                ))}
                {flagged.length < flaggedTotal && (
                  <div className="w-full flex justify-center py-4">
                    <button
                      className="py-2 px-6 rounded-lg border border-stone-gray text-off-white hover:border-beaming-orange"
                      onClick={() => fetchFlagged(flagged.length)}
                    >
                      Load more ({flagged.length} of {flaggedTotal})
                    </button>
                  </div>
                )}
              </div>
            )}
            </>
          ) : groups.length === 0 ? (
            <div className="w-full h-64 flex flex-col items-center justify-center gap-2">
              <div className="text-2xl font-bold">All caught up 🎉</div>
              <div className="text-stone-gray">No duplicates left to review.</div>
            </div>
          ) : (
            <div className="flex flex-col gap-8 max-w-6xl">
              {groups.map((g) => {
                const busy = busyIds.has(g.key) || bulkBusy;
                const labels = groupHeaderLabels({
                  eventCount: g.events.length,
                  pairs: g.pairs,
                  strong: g.strong,
                });
                const reasonChips = groupReasonChips(g.pairs);
                const isActive = g.key === activeGroupKey;
                return (
                  <div
                    key={g.key}
                    data-review-group={g.key}
                    className={adminDupesGroupCardClass(isActive)}
                    onClick={() => {
                      if (!isActive) activateGroup(g);
                    }}
                  >
                    <div className={adminDupesGroupHeaderClass()}>
                      <input
                        type="checkbox"
                        checked={selectedGroups.has(g.key)}
                        onChange={() => toggleGroup(g.key)}
                      />
                      <span className="text-beaming-orange font-bold uppercase text-sm tracking-wide">
                        {labels.title}
                      </span>
                      <span className="text-stone-gray text-sm">
                        {labels.match}
                        {g.soonest ? ` · ${new Date(g.soonest + 'T12:00:00').toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })}` : ''}
                        {g.later_dates ? ` · ${g.later_dates} later date${g.later_dates === 1 ? '' : 's'} covered` : ''}
                      </span>
                      <span className="flex-1" />
                      <div className={adminDupesGroupActionsClass()}>
                        <button
                          className="py-2 px-4 rounded-lg border border-stone-gray text-off-white hover:border-beaming-orange disabled:opacity-50 whitespace-nowrap"
                          onClick={() => resolveGroup(g, 'keep_all')}
                          disabled={busy}
                        >
                          {adminDupesKeepAllLabel()}
                        </button>
                        <button
                          className="py-2 px-4 rounded-lg border border-stone-gray text-off-white hover:border-red-500 hover:text-red-400 disabled:opacity-50 whitespace-nowrap"
                          onClick={() => resolveGroup(g, 'delete_all')}
                          disabled={busy}
                        >
                          {adminDupesDeleteAllLabel()}
                        </button>
                      </div>
                    </div>
                    {reasonChips.length > 0 && (
                      <div className="flex flex-wrap gap-2 mb-4" aria-label="Why these look like duplicates">
                        {reasonChips.map((chip) => (
                          <span
                            key={chip.id}
                            className={dupeReasonChipClass()}
                            style={dupeReasonChipStyle(chip.color)}
                          >
                            {chip.label}
                          </span>
                        ))}
                      </div>
                    )}

                    <div className={adminDupesEventRowClass()}>
                      {g.events.map((ev) => {
                        const focused = isActive && ev.id === focusId;
                        const pinned = isActive && keepPicks.includes(ev.id);
                        const suggested = ev.id === g.suggested_keep_id;
                        return (
                          <div
                            key={ev.id}
                            className={adminDupesEventColClass(focused)}
                            onClick={(e) => {
                              e.stopPropagation();
                              setActiveGroupKey(g.key);
                              setFocusId(ev.id);
                              if (!pinningExtras) setKeepPicks([ev.id]);
                            }}
                          >
                            <div className={adminDupesEventWidthClass()}>
                              <EventCard
                                event={ev}
                                disabled={false}
                                isFavorite={false}
                                hideFavorite={true}
                              />
                            </div>
                            {/* Keep-suggestion sits just above Keep this one
                                (owner 2026-12-06) — not above the flyer. */}
                            <div className={`${adminDupesEventWidthClass()} text-xs text-center min-h-4`}>
                              {suggested && g.suggested_keep_reason && (
                                <span className="text-beaming-orange font-semibold">{g.suggested_keep_reason}</span>
                              )}
                              {pinned && keepPicks.length > 1 && (
                                <span className="text-off-white"> · keeping</span>
                              )}
                            </div>
                            <button
                              className={adminDupesKeepButtonClass()}
                              onClick={() => resolveGroup(g, 'keep', ev.id, [ev.id])}
                              disabled={busy}
                            >
                              {focused ? 'Keep this one ⏎' : 'Keep this one'}
                            </button>
                          </div>
                        );
                      })}
                    </div>

                    {busy && (
                      <div className="flex justify-center mt-3">
                        <Spinner colorClass="text-beaming-orange" size={20} />
                      </div>
                    )}
                  </div>
                );
              })}

              {/* Owner: "when you get to the bottom of the page it should load more events" */}
              {groups.length < totalGroups && (
                <div className="flex justify-center">
                  <button
                    className="py-2 px-6 rounded-lg border border-stone-gray text-off-white hover:border-beaming-orange disabled:opacity-50"
                    onClick={() => fetchGroups(groups.length)}
                    disabled={bulkBusy}
                  >
                    Load more ({groups.length} of {totalGroups})
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        <EventDetails
          isEdit={false}
          adminActions
          locationName={
            eventDetailsDialog.event?.forLocation ||
            eventDetailsDialog.event?.venue?.city ||
            undefined
          }
        />
      </div>

      {loader.isVisible && <LoadingDialog />}
      {actionDialog.dialog != null && <ActionDialog />}
      {overlay.isVisible && (
        <InfoOverlay
          message={overlay.message}
          onClose={() => dispatch({ type: HIDE_INFO_OVERLAY })}
        />
      )}
    </div>
  );
};

export default Index;
