import { useRouter } from 'next/router';
import React, { useEffect, useRef, useState } from 'react';
import {
  FiClock,
  FiExternalLink,
  FiLink,
  FiMapPin,
  FiUser,
  FiX,
} from 'react-icons/fi';
import {
  FaHeart,
  FaMusic,
  FaRegCalendar,
  FaRegHeart,
} from 'react-icons/fa';
import { FaTicket } from 'react-icons/fa6';
import { HiSparkles } from 'react-icons/hi2';
import { RiDeleteBin6Line, RiEdit2Line, RiInstagramLine } from 'react-icons/ri';
import { Event } from '../../interface/objects/simpleObject';
import {
  deleteEvents,
  requestMiddleware,
  updateEvent,
  uploadImage,
} from '../../services/lib/admin';
import {
  hideActionDialog,
  showActionDialog,
} from '../../store/actions/actionDialog';
import { hideEvent, showEvent } from '../../store/actions/eventDetailsDialog';
import { hideImage, showImage } from '../../store/actions/imageDialog';
import {
  hideLoadingDialog,
  hideSpinner,
  showLoadingDialog,
  showSpinner,
} from '../../store/actions/loadingState';
import { SHOW_INFO_OVERLAY } from '../../store/actions/type';
import { useStore } from '../../store/store';
import { publicLoginPath } from '../../utils/authScreens';
import {
  parseFavoritesShareQuery,
  shouldTreatFavoritesAsReadOnly,
} from '../../utils/favoritesShare';
import {
  adminDeleteConfirmCopy,
  adminEventDetailsDeleteCtaClass,
  adminEventIdsToDelete,
} from '../../utils/adminEventSwipeDelete';
import { Constants } from '../../utils/constants';
import { formatEventDateSpan } from '../../utils/eventDateSpan';
import {
  isMexicoCity,
  isSharedEventPage,
  readLastCity,
  sharedEventClosePath,
} from '../../utils/utils';
import { queryWithoutEvent } from '../../utils/eventDetailDeepLink';
import ImageDialog from './ImageDialog';
import { showMap } from '../../store/actions/mapDialog';
import MapDialog from './MapDialog';
import {
  venueHasMapLinkDestination,
  venueMapLinkQuery,
} from '../../utils/venueGeocodeQuery';
import { Tooltip as ReactTooltip } from 'react-tooltip';
import 'react-tooltip/dist/react-tooltip.css';
import {
  hideFeedbackDialog,
  showFeedbackDialog,
} from '../../store/actions/feedbackDialog';
import FeedbackDialog from './FeedbackDialog';
import copy from 'copy-to-clipboard';
import InfoOverlay from '../Admin/InfoOverlay';
import Spinner from '../Spinner';
import EventService from '../../services/lib/event';
import { favoriteEvent } from '../../store/actions/event';
import { HEART_POP_MS, useHeartPop } from '../../utils/heartPop';
import {
  copyEventLinkLabel,
  eventDetailDisclaimer,
  instagramProfileUrl,
  resolveTicketSalesUrl,
  ticketDetailsLabel,
} from '../../utils/eventDetailCopy';
import { artistDisplayParts } from '../../utils/artistInstagram';
import {
  adminEventsDenseEditOverlayClass,
  adminEventsDenseEditSheetClass,
} from '../../utils/adminEventsDense';
import {
  EVENT_DETAILS_ADDRESS_CLASS,
  EVENT_DETAILS_ARTIST_NAMES_CLASS,
  EVENT_DETAILS_CARD_CLASS,
  EVENT_DETAILS_COPY_CTA_CLASS,
  EVENT_DETAILS_FOOTER_CLASS,
  EVENT_DETAILS_LABEL_PILL_CLASS,
  EVENT_DETAILS_LABEL_VALUE_CLASS,
  EVENT_DETAILS_OUTLINE_CTA_CLASS,
  EVENT_DETAILS_PEOPLE_CARD_CLASS,
  EVENT_DETAILS_PEOPLE_ROW_CLASS,
  EVENT_DETAILS_PEOPLE_VALUE_CLASS,
  EVENT_DETAILS_PILL_CLASS,
  EVENT_DETAILS_PRIMARY_CLASS,
  EVENT_DETAILS_SECTION_HEADING_CLASS,
  EVENT_DETAILS_TITLE_CLASS,
  formatDetailAgeDisplay,
  formatDetailPriceDisplay,
  formatDetailRegionLine,
  formatDetailTimeRange,
  formatDetailWeekdayDate,
  hasDetailText,
  postedByLabel,
  showPeopleCard,
  showSpecsCard,
  showTagsCard,
  splitDetailTags,
  splitOfferingDetailTags,
  eventVisitOriginalLabel,
  eventVisitOriginalUrl,
  suggestEditLabel,
  viewOriginalPostLabel,
} from '../../utils/eventDetailsLayout';
import {
  EVENT_DETAILS_SWIPE_SLIDE_MS,
  browseListForOpenedEvent,
  eventDetailsPrefersReducedMotion,
  eventDetailsSwipeDirection,
  eventDetailsSwipeDragX,
  eventDetailsSwipeEnterFromX,
  eventDetailsSwipeExitX,
  eventDetailsSwipeSheetStyle,
  eventDetailsSwipeShouldFollowPointer,
  neighborBrowseEvent,
  shouldHandleEventDetailsSwipe,
} from '../../utils/eventDetailsSwipe';

interface EventDetailsProps {
  isEdit: boolean;
  locationName?: string;
  /** Clear fixed Manage Events header+search toolbar on mobile. */
  denseAdminChrome?: boolean;
  /**
   * Duplicates review (LAF-271): keep the public sheet (Copy Event Link,
   * posted-by account, other public actions) and put Save / Delete at the
   * bottom. Manage Events stays on the isEdit form.
   */
  adminActions?: boolean;
}

function EventDetails({
  isEdit,
  locationName,
  denseAdminChrome = false,
  adminActions = false,
}: EventDetailsProps) {
  const router = useRouter();
  const [state, dispatch] = useStore();
  const { eventDetailsDialog, imageDialog, feedbackDialog } = state;

  const getCurrencySymbol = () => {
    if (isMexicoCity(locationName)) {
      return 'MXN';
    }
    return '$';
  };

  const { pop, heartPopClass, heartPopKey } = useHeartPop();
  const [favoriteStatusJustEdited, setFavoriteStatusJustEdited] =
    useState(false);
  const [hasNewFavoritedValue, setHasNewFavoritedValue] = useState(false);
  const [isFavorite, setIsFavorite] = useState(false);

  const [isEditOfferings, setIsEditOfferings] = useState(false);
  const { auth } = state;

  const { overlay } = auth;
  const shareQuery =
    typeof window !== 'undefined'
      ? parseFavoritesShareQuery(window.location.search)
      : null;
  const signedInEmail =
    typeof window !== 'undefined' ? localStorage.getItem('userEmail') : null;
  const favoritesReadOnly = shouldTreatFavoritesAsReadOnly(
    shareQuery?.email,
    signedInEmail
  );

  const [isMapDialogOpen, setIsMapDialogOpen] = useState(false);

  const [updatedEvent, setUpdatedEvent] = useState<null | Event>(null);

  const [newImageUploading, setNewImageUploading] = useState(false);
  const [newImageUrl, setNewImageUrl] = useState<null | string>(null);
  const swipeStartRef = useRef<{ x: number; y: number } | null>(null);
  const swipeConsumedRef = useRef(false);
  const swipePointerIdRef = useRef<number | null>(null);
  const swipeFollowRef = useRef(false);
  const swipeBusyRef = useRef(false);
  const swipeTimerRef = useRef<number | null>(null);
  const sheetRef = useRef<HTMLDivElement | null>(null);
  const swipeGateRef = useRef({
    isEdit,
    imageDialogOpen: false,
    mapDialogOpen: false,
    feedbackDialogOpen: false,
    event: eventDetailsDialog.event as Event | null,
  });
  const [swipeOffsetX, setSwipeOffsetX] = useState(0);
  const swipeOffsetXRef = useRef(0);
  const [swipeAnimating, setSwipeAnimating] = useState(false);
  const [swipeReducedMotion, setSwipeReducedMotion] = useState(false);
  const swipeReducedMotionRef = useRef(false);
  swipeReducedMotionRef.current = swipeReducedMotion;

  const applySwipeOffset = (next: number) => {
    swipeOffsetXRef.current = next;
    setSwipeOffsetX(next);
  };

  swipeGateRef.current = {
    isEdit,
    imageDialogOpen: Boolean(imageDialog?.imgURL),
    mapDialogOpen: isMapDialogOpen,
    feedbackDialogOpen: Boolean(feedbackDialog?.eventId),
    event: eventDetailsDialog.event as Event | null,
  };

  const canSwipeNow = () =>
    shouldHandleEventDetailsSwipe({
      isEdit: swipeGateRef.current.isEdit,
      imageDialogOpen: swipeGateRef.current.imageDialogOpen,
      mapDialogOpen: swipeGateRef.current.mapDialogOpen,
      feedbackDialogOpen: swipeGateRef.current.feedbackDialogOpen,
    });

  const clearSwipeTimer = () => {
    if (swipeTimerRef.current != null) {
      window.clearTimeout(swipeTimerRef.current);
      swipeTimerRef.current = null;
    }
  };

  const resetSwipeMotion = () => {
    clearSwipeTimer();
    swipeBusyRef.current = false;
    swipeFollowRef.current = false;
    swipePointerIdRef.current = null;
    swipeStartRef.current = null;
    setSwipeAnimating(false);
    applySwipeOffset(0);
  };

  const snapSwipeBack = () => {
    swipeFollowRef.current = false;
    if (swipeReducedMotionRef.current || swipeOffsetXRef.current === 0) {
      setSwipeAnimating(false);
      applySwipeOffset(0);
      return;
    }
    setSwipeAnimating(true);
    applySwipeOffset(0);
    clearSwipeTimer();
    swipeTimerRef.current = window.setTimeout(() => {
      swipeTimerRef.current = null;
      setSwipeAnimating(false);
    }, EVENT_DETAILS_SWIPE_SLIDE_MS);
  };

  const detachSwipeWindowListenersRef = useRef<(() => void) | null>(null);

  const finishEventDetailsSwipe = (clientX: number, clientY: number) => {
    const start = swipeStartRef.current;
    swipeStartRef.current = null;
    swipePointerIdRef.current = null;
    swipeFollowRef.current = false;
    if (detachSwipeWindowListenersRef.current) {
      detachSwipeWindowListenersRef.current();
      detachSwipeWindowListenersRef.current = null;
    }
    const current = swipeGateRef.current.event;
    // pointerup can fire on the sheet and again on window. The first call
    // owns the gesture; a second call must not snap the slide away.
    if (!start || !current) {
      return;
    }
    if (swipeBusyRef.current) return;
    if (!canSwipeNow()) {
      snapSwipeBack();
      return;
    }
    const direction = eventDetailsSwipeDirection(
      start.x,
      start.y,
      clientX,
      clientY
    );
    if (!direction) {
      snapSwipeBack();
      return;
    }
    const list = browseListForOpenedEvent(current.id, current) as Event[];
    const neighbor = neighborBrowseEvent(list, current.id, direction);
    swipeConsumedRef.current = true;
    if (!neighbor) {
      snapSwipeBack();
      return;
    }
    const openNeighbor = () => {
      showEvent({
        ...neighbor,
        viewing_language: neighbor.viewing_language || current.viewing_language,
      })(dispatch);
      if (router.query.event) {
        router.replace(
          {
            pathname: router.pathname,
            query: { ...router.query, event: String(neighbor.id) },
          },
          undefined,
          { shallow: true }
        );
      }
    };
    if (swipeReducedMotionRef.current) {
      openNeighbor();
      setSwipeAnimating(false);
      applySwipeOffset(0);
      return;
    }
    swipeBusyRef.current = true;
    const width = sheetRef.current?.offsetWidth || 360;
    setSwipeAnimating(true);
    applySwipeOffset(eventDetailsSwipeExitX(direction, width));
    clearSwipeTimer();
    swipeTimerRef.current = window.setTimeout(() => {
      openNeighbor();
      setSwipeAnimating(false);
      applySwipeOffset(eventDetailsSwipeEnterFromX(direction, width));
      window.requestAnimationFrame(() => {
        window.requestAnimationFrame(() => {
          setSwipeAnimating(true);
          applySwipeOffset(0);
          swipeTimerRef.current = window.setTimeout(() => {
            swipeTimerRef.current = null;
            swipeBusyRef.current = false;
            setSwipeAnimating(false);
          }, EVENT_DETAILS_SWIPE_SLIDE_MS);
        });
      });
    }, EVENT_DETAILS_SWIPE_SLIDE_MS);
  };

  useEffect(() => {
    setSwipeReducedMotion(eventDetailsPrefersReducedMotion());
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    const onChange = () => setSwipeReducedMotion(media.matches);
    if (media.addEventListener) {
      media.addEventListener('change', onChange);
      return () => media.removeEventListener('change', onChange);
    }
    media.addListener(onChange);
    return () => media.removeListener(onChange);
  }, []);

  useEffect(() => {
    return () => {
      clearSwipeTimer();
      if (detachSwipeWindowListenersRef.current) {
        detachSwipeWindowListenersRef.current();
        detachSwipeWindowListenersRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    if (eventDetailsDialog.event == null) {
      setUpdatedEvent(null);
      resetSwipeMotion();
      return;
    }
    // Keep in-progress admin edits on the same event. A swipe to another
    // event (new id) must replace the working copy so age/price stay in sync.
    setUpdatedEvent((prev) => {
      if (prev && prev.id === eventDetailsDialog.event.id) {
        return prev;
      }
      return eventDetailsDialog.event;
    });
    setFavoriteStatusJustEdited(false);
    setHasNewFavoritedValue(false);
    setIsFavorite(Boolean(eventDetailsDialog.event.is_favorite));
    setNewImageUrl(null);
  }, [eventDetailsDialog.event]);

  const formatProperty = (propertyVal: any) => {
    if (propertyVal) {
      const firstVal = propertyVal.toString().split(Constants.delimiter)[0];
      return firstVal;
    }
    return '...';
  };

  const makePageScrollable = () => {
    const body = document.querySelector('body');
    if (body != null) {
      body.style.overflow = 'auto';
    }
  };

  // Shared-link landings may still briefly sit on /event/share/:id.
  // Prefer the remembered browsing city (Tokyo after a dropdown switch)
  // over the event's account forLocation (often still LA). City-page
  // deep links (?event=) just clear the query and stay put (LAF-183).
  const closeDetails = () => {
    setNewImageUrl(null);
    resetSwipeMotion();
    if (detachSwipeWindowListenersRef.current) {
      detachSwipeWindowListenersRef.current();
      detachSwipeWindowListenersRef.current = null;
    }
    makePageScrollable();
    setIsMapDialogOpen(false);
    hideImage()(dispatch);
    hideFeedbackDialog()(dispatch);
    const event = eventDetailsDialog.event;
    hideEvent()(dispatch);
    if (router.query.event) {
      router.replace(
        {
          pathname: router.pathname,
          query: queryWithoutEvent(router.query),
        },
        undefined,
        { shallow: true }
      );
      return;
    }
    if (!event || !isSharedEventPage(router.pathname)) return;
    const language =
      event.viewing_language === 'es' ||
      (typeof window !== 'undefined' && localStorage.getItem('language') === 'es')
        ? 'es'
        : 'en';
    router.replace(sharedEventClosePath(event, language, readLastCity()));
  };

  useEffect(() => {
    const handleEscapeKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        closeDetails();
      }
    };

    document.addEventListener('keydown', handleEscapeKey);
    return () => {
      document.removeEventListener('keydown', handleEscapeKey);
    };
  }, [dispatch, router.pathname, eventDetailsDialog.event]);

  const formattedDate = (start_date: string) => {
    if (start_date) {
      const date = new Date(start_date);
      const formattingOptions: Intl.DateTimeFormatOptions = {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
      };
      return date.toLocaleDateString('en-US', formattingOptions);
    }
    return '...';
  };

  const formattedTime = (time: string | null): string => {
    if (!time) return '';
    const match = time.match(/(\d+):(\d+)\s*(AM|PM)/i);
    if (!match) return '';
    const [hour, minute, period] = match.slice(1);
    return `${parseInt(hour)}:${minute} ${period.toUpperCase()}`;
  };

  const onSaveEventHandler = () => {
    showLoadingDialog()(dispatch);
    updateEvent({
      id: (updatedEvent as Event).id,
      event: updatedEvent,
    })
      .then(() => {
        hideLoadingDialog()(dispatch);
        router.reload();
      })
      .catch((error) => {
        alert(error);
        hideLoadingDialog()(dispatch);
      });
  };

  // 2026-11-30 LAF-114: Delete from admin details (same API + series
  // expansion as the selection bar / swipe row). Confirm first.
  const onDeleteEventHandler = () => {
    const event = (updatedEvent || eventDetailsDialog.event) as Event;
    const ids = adminEventIdsToDelete(event);
    const copy = adminDeleteConfirmCopy({ seriesCount: ids.length });
    showActionDialog({
      title: copy.title,
      body: copy.body,
      buttons: [
        {
          type: 'cancel',
          label: 'Cancel',
          onClick: () => {
            hideActionDialog()(dispatch);
          },
        },
        {
          type: 'delete',
          label: 'Delete',
          onClick: async () => {
            hideActionDialog()(dispatch);
            showSpinner()(dispatch);
            if (!(await requestMiddleware(dispatch))) {
              hideSpinner()(dispatch);
              return;
            }
            try {
              await deleteEvents({ events: ids });
              hideSpinner()(dispatch);
              closeDetails();
              router.reload();
            } catch (error) {
              hideSpinner()(dispatch);
              dispatch({
                type: SHOW_INFO_OVERLAY,
                payload: {
                  message: 'Could not delete the event. Please try again.',
                  isError: true,
                },
              });
            }
          },
        },
      ],
    })(dispatch);
  };

  const onValueChangeHandler = (propertyName: string, value: any) => {
    if (updatedEvent) {
      const fields = propertyName.split(',');
      const newUpdatedEvent = { ...updatedEvent };

      if (propertyName == 'address') {
        (newUpdatedEvent as any).venue.address = value;
        setUpdatedEvent(newUpdatedEvent);
        return;
      }

      if (propertyName == 'state') {
        const prevState = (newUpdatedEvent as any).venue.state;
        (newUpdatedEvent as any).venue.state = value;
        // address is null on ~60% of venues; .replace() on null threw and left
        // the State edit silently doing nothing (the setUpdatedEvent below
        // never ran). With no address there is nothing to rewrite.
        (newUpdatedEvent as any).venue.address = (
          (newUpdatedEvent as any).venue.address ?? ''
        ).replace(prevState + ',', value + ',');
        setUpdatedEvent(newUpdatedEvent);
        return;
      }

      if (propertyName == 'age_barrier') {
        (newUpdatedEvent as any).age_barrier = value;
        setUpdatedEvent(newUpdatedEvent);
        return;
      }

      if (propertyName == 'price') {
        const trimmedValue = value.replace('$', '');
        (newUpdatedEvent as any).price = trimmedValue;
        setUpdatedEvent(newUpdatedEvent);
        return;
      }

      if (propertyName == 'start_date') {
        (newUpdatedEvent as any).start_date = new Date(value);
        setUpdatedEvent(newUpdatedEvent);
        return;
      }

      if (propertyName == 'start_time') {
        (newUpdatedEvent as any).start_time = value;
        setUpdatedEvent(newUpdatedEvent);
        return;
      }

      if (propertyName == 'second_start_time') {
        (newUpdatedEvent as any).second_start_time = value;
        setUpdatedEvent(newUpdatedEvent);
        return;
      }

      if (propertyName == 'end_date') {
        (newUpdatedEvent as any).end_date = new Date(value);
        setUpdatedEvent(newUpdatedEvent);
        return;
      }

      if (propertyName == 'end_time') {
        (newUpdatedEvent as any).end_time = value;
        setUpdatedEvent(newUpdatedEvent);
        return;
      }

      if (propertyName == 'start_date_time') {
        try {
          if (value.includes(' at ')) {
            const [start_date, start_time] = value.split(' at ');
            (newUpdatedEvent as any).start_date = new Date(start_date);
            (newUpdatedEvent as any).start_time = start_time;
          } else {
            (newUpdatedEvent as any).start_date = new Date(value);
          }

          setUpdatedEvent(newUpdatedEvent);
        } catch (e: any) {
          //pass
        }
        return;
      }

      if (propertyName == 'end_date_time') {
        try {
          if (value.includes(' at ')) {
            const [end_date, end_time] = value.split(' at ');
            (newUpdatedEvent as any).end_date = new Date(end_date);
            (newUpdatedEvent as any).end_time = end_time;
          } else {
            (newUpdatedEvent as any).end_date = new Date(value);
          }

          setUpdatedEvent(newUpdatedEvent);
        } catch (e) {
          //pass
        }
        return;
      }

      let finalValue = value;

      if (fields.length > 1) {
      } else {
        let currentVal = (newUpdatedEvent as any)[fields[0]];

        if (currentVal == null) {
        } else if (
          (newUpdatedEvent as any)[fields[0]].includes(Constants.delimiter)
        ) {
          let values: string[] = (newUpdatedEvent as any)[fields[0]].split(
            Constants.delimiter
          );

          if (values.includes(value)) {
            values.splice(values.indexOf(value), 1);
          }

          if (
            (eventDetailsDialog.event as any)[fields[0]] !=
            (newUpdatedEvent as any)[fields[0]]
          ) {
            values.splice(0, 1);
          }

          values = [value, ...values];

          finalValue = values.join(Constants.delimiter);
        }
      }

      (newUpdatedEvent as any)[fields[0]] = finalValue;
      setUpdatedEvent(newUpdatedEvent);
    }
  };

  if (updatedEvent == null || eventDetailsDialog.event == null) {
    return <></>;
  }

  const getDisplayName = (event: Event, editing: boolean): string | null => {
    if (editing) {
      return event.name;
    }

    if (event.name?.trim()) {
      return event.name;
    }

    if (event.artist?.trim()) {
      return event.artist;
    }

    if (event.promoter?.trim()) {
      return event.promoter;
    }

    if (event.poster?.user?.trim()) {
      return event.poster.user;
    }

    return null;
  };
  const displayName = getDisplayName(eventDetailsDialog.event, isEdit);
  const posterProfileUrl = instagramProfileUrl(
    eventDetailsDialog.event.poster?.user
  );
  const lang = eventDetailsDialog.event.viewing_language;
  const adminOrigLink = (
    eventDetailsDialog.event.orig_link || ''
  ).trim();
  const adminVisitUrl = isEdit
    ? eventVisitOriginalUrl({
        orig_link: eventDetailsDialog.event.orig_link,
        id: eventDetailsDialog.event.id,
      })
    : null;
  const adminVisitLabel = eventVisitOriginalLabel(lang, {
    hasOrigLink: Boolean(adminOrigLink),
  });

  const handleCopyLink = () => {
    const link = `https://lafaslist.com/event/share/${
      (eventDetailsDialog.event as Event).id
    }/`;
    if (copy(link)) {
      dispatch({
        type: 'SHOW_INFO_OVERLAY',
        payload: {
          message:
            lang === 'es'
              ? 'Link del evento copiado exitosamente'
              : 'Event link copied to clipboard',
        },
      });
    } else {
      dispatch({
        type: 'SHOW_INFO_OVERLAY',
        payload: {
          message:
            lang === 'es'
              ? 'Error al copiar el link del evento'
              : 'Error copying event link to clipboard',
        },
      });
    }
  };

  async function handleFavoriteClick(id: number): Promise<void> {
    pop();
    if (!auth.isUserLoggedIn) {
      router.push(publicLoginPath(lang, router.asPath));
      return;
    }
    if (favoritesReadOnly) return;

    setFavoriteStatusJustEdited(true);

    await EventService.addFavoriteEvent({
      event_ids: [id.toString()],
    });

    favoriteEvent()(dispatch);
    setTimeout(() => {
      setFavoriteStatusJustEdited(false);
      setHasNewFavoritedValue(true);
      setIsFavorite(true);
    }, HEART_POP_MS);
  }

  async function handleUnfavoriteClick(id: number): Promise<void> {
    pop();
    if (!auth.isUserLoggedIn) {
      router.push(publicLoginPath(lang, router.asPath));
      return;
    }
    if (favoritesReadOnly) return;
    setFavoriteStatusJustEdited(true);

    await EventService.removeFavoriteEvent({
      event_ids: [id.toString()],
    });

    favoriteEvent()(dispatch);
    setTimeout(() => {
      setFavoriteStatusJustEdited(false);
      setHasNewFavoritedValue(true);
      setIsFavorite(false);
    }, HEART_POP_MS);
  }

  function handleImageEdit(_id: number) {
    const fileInput = document.createElement('input');
    fileInput.type = 'file';
    fileInput.accept = 'image/*';
    fileInput.onchange = async (e) => {
      const file = (e?.target as HTMLInputElement)?.files?.[0];
      if (file) {
        try {
          setNewImageUploading(true);
          const response = (await uploadImage(file)) as any;
          const imageUrl = response?.data?.image_url;
          setNewImageUrl(imageUrl);
          onValueChangeHandler('orig_thumb', imageUrl);
          setNewImageUploading(false);
        } catch (error) {
          console.error('Error uploading image:', error);
          setNewImageUploading(false);
        }
      }
    };
    fileInput.click();
  }

  const openMap = () => {
    const event = eventDetailsDialog.event;
    const venue = event.venue;
    // Address lookup (LAF-287). Empty address must not open the map.
    // A street with no city gets the event's list city, not a guess.
    const fullAddress = venueMapLinkQuery(venue, [
      event.forLocation,
      event.poster?.forLocation,
      locationName,
    ]);
    if (!fullAddress) return;
    setIsMapDialogOpen(true);
    // Stored lat/lng are not the pin. Geocode the street when the map opens.
    showMap(fullAddress, null, {
      venueId: venue?.id,
    })(dispatch);
  };

  const favorited =
    hasNewFavoritedValue
      ? isFavorite
      : Boolean(eventDetailsDialog.event.is_favorite);

  const renderHeart = (className: string) => {
    if (favoriteStatusJustEdited) {
      return (
        <FaHeart
          key={heartPopKey}
          className={`${className} text-beaming-orange animate-heart-pop`}
        />
      );
    }
    if (favorited) {
      return (
        <FaHeart
          key={heartPopKey}
          className={`${className} text-beaming-orange ${heartPopClass}`}
          onClick={(e) => {
            e.stopPropagation();
            handleUnfavoriteClick(eventDetailsDialog.event.id);
          }}
        />
      );
    }
    return (
      <FaRegHeart
        key={heartPopKey}
        className={`${className} text-beaming-orange ${heartPopClass}`}
        onClick={(e) => {
          e.stopPropagation();
          handleFavoriteClick(eventDetailsDialog.event.id);
        }}
      />
    );
  };

  // Specs card values (view mode uses formatted display; edit keeps raw fields).
  const weekdayDate = formatDetailWeekdayDate(
    eventDetailsDialog.event.start_date
  );
  const dateSpan =
    formatEventDateSpan(
      eventDetailsDialog.event.start_date,
      eventDetailsDialog.event.end_date,
      {
        endTime: eventDetailsDialog.event.end_time,
        late: eventDetailsDialog.event.late,
      }
    ) || weekdayDate;
  const timeRange = formatDetailTimeRange(
    eventDetailsDialog.event.start_time,
    eventDetailsDialog.event.end_time,
    eventDetailsDialog.event.late,
    eventDetailsDialog.event.second_start_time
  );
  const venueName = eventDetailsDialog.event.venue?.name?.trim() || '';
  const regionLine = formatDetailRegionLine({
    city: eventDetailsDialog.event.venue?.city,
    state: eventDetailsDialog.event.venue?.state,
    country: eventDetailsDialog.event.venue?.country,
  });
  const streetLine = (eventDetailsDialog.event.venue?.address || '').trim();
  const hasLocation = Boolean(venueName || streetLine || regionLine);
  // Venue tap opens the map only when a street address exists. Love Hour
  // (address null) stays plain text and is not clickable. 2026-12-20.
  const canOpenVenueMap = venueHasMapLinkDestination(
    eventDetailsDialog.event.venue
  );
  const priceDisplay = formatDetailPriceDisplay(
    eventDetailsDialog.event.price,
    { currencySymbol: getCurrencySymbol(), viewingLanguage: lang }
  );
  const ageDisplay = formatDetailAgeDisplay({
    ageBarrier: eventDetailsDialog.event.age_barrier,
    isAgeRestricted: (updatedEvent as Event).is_age_restricted,
    viewingLanguage: lang,
  });

  const hasArtist = hasDetailText(eventDetailsDialog.event.artist);
  const hasOpener = hasDetailText(eventDetailsDialog.event.opener);
  const hasHost = hasDetailText(eventDetailsDialog.event.host);
  const hasPromoter = hasDetailText(eventDetailsDialog.event.promoter);
  const genreTags = splitDetailTags(eventDetailsDialog.event.genres);
  const includeTags = splitOfferingDetailTags(
    eventDetailsDialog.event.offering
  );
  const hasGenres = genreTags.length > 0;
  const hasIncludes = includeTags.length > 0;
  // LAF-181: only a real sales URL — never invent from link_in_bio / IG.
  const ticketHref = resolveTicketSalesUrl(
    eventDetailsDialog.event.ticket_link
  );

  const specsVisible = showSpecsCard({
    isEdit,
    hasDate: Boolean(eventDetailsDialog.event.start_date),
    hasTime: Boolean(timeRange),
    hasLocation,
    hasPrice: Boolean(priceDisplay),
    hasAge: Boolean(ageDisplay),
  });
  const peopleVisible = showPeopleCard({
    isEdit,
    hasArtist,
    hasOpener,
    hasHost,
    hasPromoter,
  });
  const tagsVisible = showTagsCard({
    isEdit,
    hasGenres,
    hasIncludes,
  });

  const labelValueRow = (
    label: string,
    field: string,
    value: string | null | undefined,
    show: boolean
  ) => {
    if (!show) return null;
    return (
      <div key={field} className={EVENT_DETAILS_PEOPLE_ROW_CLASS}>
        <span className={EVENT_DETAILS_LABEL_PILL_CLASS}>{label}</span>
        <div
          className={
            EVENT_DETAILS_PEOPLE_VALUE_CLASS +
            (isEdit ? ' text-beaming-orange flex-1' : ' flex-1')
          }
          contentEditable={isEdit}
          suppressContentEditableWarning
          onInput={
            isEdit
              ? (e) =>
                  onValueChangeHandler(field, (e.target as any).outerText)
              : undefined
          }
        >
          {formatProperty(value)}
        </div>
      </div>
    );
  };

  const posterHandle = eventDetailsDialog.event.poster?.user || '';

  return (
    <>
      <div
        className={adminEventsDenseEditOverlayClass(denseAdminChrome)}
        onClick={() => {
          closeDetails();
        }}
      >
        <div
          ref={sheetRef}
          className={
            'bg-slate-black z-20 max-w-6xl mx-auto w-full flex flex-col p-4 sm:p-5 pb-8 lg:rounded-2xl rounded-2xl shadow-[8px_8px_32px_rgba(0,0,0,0.25)] shadow-transparent-black overflow-auto ' +
            (swipeFollowRef.current ? 'touch-none ' : 'touch-pan-y ') +
            (isEdit ? '' : 'select-none ') +
            adminEventsDenseEditSheetClass(denseAdminChrome)
          }
          style={eventDetailsSwipeSheetStyle({
            offsetX: swipeOffsetX,
            animating: swipeAnimating,
            reducedMotion: swipeReducedMotion,
          })}
          onClick={(e) => {
            e.stopPropagation();
            if (swipeConsumedRef.current) {
              swipeConsumedRef.current = false;
              e.preventDefault();
              return;
            }
            setIsEditOfferings(false);
          }}
          onClickCapture={(e) => {
            if (!swipeConsumedRef.current) return;
            e.preventDefault();
            e.stopPropagation();
            swipeConsumedRef.current = false;
          }}
          onDragStart={(e) => {
            // A mouse swipe that selected text used to start a native drag
            // and cancel the following swipe (desktop, 2026-12-13).
            if (!isEdit) e.preventDefault();
          }}
          onPointerDown={(e) => {
            if (e.pointerType === 'mouse' && e.button !== 0) return;
            if (swipeBusyRef.current) return;
            swipeStartRef.current = { x: e.clientX, y: e.clientY };
            swipePointerIdRef.current = e.pointerId;
            swipeConsumedRef.current = false;
            swipeFollowRef.current = false;
            if (detachSwipeWindowListenersRef.current) {
              detachSwipeWindowListenersRef.current();
            }
            const onMove = (ev: PointerEvent) => {
              if (swipePointerIdRef.current !== ev.pointerId) return;
              const start = swipeStartRef.current;
              if (!start || swipeBusyRef.current) return;
              if (!canSwipeNow()) return;
              if (swipeReducedMotionRef.current) return;
              if (
                !eventDetailsSwipeShouldFollowPointer(
                  start.x,
                  start.y,
                  ev.clientX,
                  ev.clientY
                )
              ) {
                return;
              }
              swipeFollowRef.current = true;
              const dx = ev.clientX - start.x;
              const current = swipeGateRef.current.event;
              if (!current) return;
              const direction = dx < 0 ? 'next' : 'prev';
              const list = browseListForOpenedEvent(
                current.id,
                current
              ) as Event[];
              const neighbor = neighborBrowseEvent(
                list,
                current.id,
                direction
              );
              setSwipeAnimating(false);
              applySwipeOffset(
                eventDetailsSwipeDragX(dx, Boolean(neighbor))
              );
            };
            const onUp = (ev: PointerEvent) => {
              if (
                swipePointerIdRef.current != null &&
                ev.pointerId !== swipePointerIdRef.current
              ) {
                return;
              }
              finishEventDetailsSwipe(ev.clientX, ev.clientY);
            };
            const onCancel = () => {
              if (detachSwipeWindowListenersRef.current) {
                detachSwipeWindowListenersRef.current();
                detachSwipeWindowListenersRef.current = null;
              }
              swipeStartRef.current = null;
              swipePointerIdRef.current = null;
              snapSwipeBack();
            };
            const onTouchMove = (ev: TouchEvent) => {
              // Once the card is following, keep the sheet from scrolling
              // under the finger. React's delegated touchmove is passive.
              if (swipeFollowRef.current) ev.preventDefault();
            };
            window.addEventListener('pointermove', onMove);
            window.addEventListener('pointerup', onUp);
            window.addEventListener('pointercancel', onCancel);
            window.addEventListener('touchmove', onTouchMove, {
              passive: false,
            });
            detachSwipeWindowListenersRef.current = () => {
              window.removeEventListener('pointermove', onMove);
              window.removeEventListener('pointerup', onUp);
              window.removeEventListener('pointercancel', onCancel);
              window.removeEventListener('touchmove', onTouchMove);
            };
          }}
          onPointerUp={(e) => {
            finishEventDetailsSwipe(e.clientX, e.clientY);
          }}
          onPointerCancel={() => {
            swipeStartRef.current = null;
            swipePointerIdRef.current = null;
            if (detachSwipeWindowListenersRef.current) {
              detachSwipeWindowListenersRef.current();
              detachSwipeWindowListenersRef.current = null;
            }
            snapSwipeBack();
          }}
        >
          {/* Title + heart + close — matches mock header */}
          <div className="flex items-start justify-between gap-3 mb-3">
            <h2
              className={
                EVENT_DETAILS_TITLE_CLASS +
                (isEdit ? ' text-beaming-orange' : '') +
                ' flex-1 min-w-0'
              }
              contentEditable={isEdit}
              suppressContentEditableWarning
              onInput={(e) =>
                onValueChangeHandler('name', (e.target as any).outerText)
              }
            >
              {formatProperty(displayName)}
            </h2>
            <div className="flex items-center gap-3 shrink-0 pt-1">
              {!isEdit && !favoritesReadOnly && (
                <span className="hover:cursor-pointer">
                  {renderHeart('w-6 h-6')}
                </span>
              )}
              <FiX
                onClick={() => {
                  closeDetails();
                }}
                className="w-6 h-6 hover:cursor-pointer text-beaming-orange"
              />
            </div>
          </div>

          {/* 2026-11-29: gap (not flyer pb + absolute midnight mat) so
              nothing peeks under the rounded flyer corners. */}
          <div className="flex flex-col lg:flex-row gap-3 lg:gap-6">
            {/* Flyer — image only; spinner placeholder when loading */}
            <div className="w-full lg:w-[48%] lg:max-w-[48%] mx-auto lg:mx-0 relative">
              {eventDetailsDialog.event.orig_thumb == null ||
              newImageUploading ? (
                <div className="flex items-center justify-center bg-midnight rounded-2xl w-full min-h-[220px] aspect-[3/4] max-h-[90vh]">
                  <Spinner colorClass={'text-beaming-orange'} size={48} />
                </div>
              ) : (
                <div
                  className="relative w-full cursor-pointer rounded-2xl overflow-hidden"
                  style={{ maxHeight: '90vh', cursor: 'pointer' }}
                  onClick={(e) => {
                    e.stopPropagation();
                    showImage(eventDetailsDialog.event.orig_thumb)(dispatch);
                  }}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      e.stopPropagation();
                      showImage(eventDetailsDialog.event.orig_thumb)(dispatch);
                    }
                  }}
                >
                  <img
                    className="w-full h-full object-cover rounded-2xl pointer-events-none block"
                    src={newImageUrl ?? eventDetailsDialog.event.orig_thumb}
                    alt="Event Picture"
                    draggable={false}
                  />
                </div>
              )}
              {isEdit && (
                <div
                  className="p-2 absolute right-4 top-2 z-20 bg-beaming-orange rounded-md hover:cursor-pointer border border-2 border-midnight-transparent"
                  onClick={(e) => {
                    e.stopPropagation();
                    handleImageEdit(eventDetailsDialog.event.id);
                  }}
                >
                  <RiEdit2Line className="w-5 h-5 text-slate-black" />
                </div>
              )}
            </div>

            {/* Details column */}
            <div className="flex flex-col flex-1 gap-3 min-w-0">
              {isEdit ? (
                <div className="text-left text-sm text-ash-beige">
                  Click on any event detail to make changes. Save using the
                  button below.
                </div>
              ) : null}

              {/* Card 1 — date / time / place / price / age */}
              {specsVisible && (
                <div className={EVENT_DETAILS_CARD_CLASS}>
                  {(isEdit || eventDetailsDialog.event.start_date) && (
                    <div className="flex items-start gap-3">
                      <FaRegCalendar className="w-4 h-4 mt-1 shrink-0 text-beaming-orange" />
                      {isEdit ? (
                        <div className="flex flex-col gap-2 flex-1">
                          <span
                            className={
                              EVENT_DETAILS_PRIMARY_CLASS +
                              ' text-beaming-orange outline-none focus:bg-white focus:border-2 focus:border-ocean-blue focus:px-2 focus:rounded-md'
                            }
                            contentEditable
                            suppressContentEditableWarning
                            onBlur={(e) =>
                              onValueChangeHandler(
                                'start_date',
                                (e.target as any).outerText
                              )
                            }
                          >
                            {formattedDate(
                              eventDetailsDialog.event.start_date
                            )}
                          </span>
                          <span
                            className={
                              EVENT_DETAILS_PRIMARY_CLASS +
                              ' text-beaming-orange outline-none focus:bg-white focus:border-2 focus:border-ocean-blue focus:px-2 focus:rounded-md'
                            }
                            contentEditable
                            suppressContentEditableWarning
                            onBlur={(e) =>
                              onValueChangeHandler(
                                'end_date',
                                (e.target as any).outerText
                              )
                            }
                          >
                            {eventDetailsDialog.event.end_date
                              ? formattedDate(
                                  eventDetailsDialog.event.end_date
                                )
                              : '...'}
                          </span>
                        </div>
                      ) : (
                        <span className={EVENT_DETAILS_PRIMARY_CLASS}>
                          {dateSpan.includes('–') ? dateSpan : weekdayDate}
                        </span>
                      )}
                    </div>
                  )}

                  {(isEdit || timeRange) && (
                    <div className="flex items-start gap-3">
                      <FiClock
                        size={17}
                        className="mt-1 shrink-0 text-beaming-orange"
                      />
                      {isEdit ? (
                        <div className="flex flex-col gap-2 flex-1">
                          <span
                            className={
                              EVENT_DETAILS_PRIMARY_CLASS +
                              ' text-beaming-orange outline-none focus:bg-white focus:border-2 focus:border-ocean-blue focus:px-2 focus:rounded-md'
                            }
                            contentEditable
                            suppressContentEditableWarning
                            onBlur={(e) =>
                              onValueChangeHandler(
                                'start_time',
                                (e.target as any).outerText
                              )
                            }
                          >
                            {formattedTime(
                              eventDetailsDialog.event.start_time
                            ) || '...'}
                          </span>
                          <span
                            className={
                              EVENT_DETAILS_PRIMARY_CLASS +
                              ' text-beaming-orange outline-none focus:bg-white focus:border-2 focus:border-ocean-blue focus:px-2 focus:rounded-md'
                            }
                            contentEditable
                            suppressContentEditableWarning
                            onBlur={(e) =>
                              onValueChangeHandler(
                                'second_start_time',
                                (e.target as any).outerText
                              )
                            }
                          >
                            {formattedTime(
                              eventDetailsDialog.event.second_start_time ?? null
                            ) || '...'}
                          </span>
                          <span
                            className={
                              EVENT_DETAILS_PRIMARY_CLASS +
                              ' text-beaming-orange outline-none focus:bg-white focus:border-2 focus:border-ocean-blue focus:px-2 focus:rounded-md'
                            }
                            contentEditable
                            suppressContentEditableWarning
                            onBlur={(e) =>
                              onValueChangeHandler(
                                'end_time',
                                (e.target as any).outerText
                              )
                            }
                          >
                            {formattedTime(
                              eventDetailsDialog.event.end_time
                            ) || '...'}
                          </span>
                        </div>
                      ) : (
                        <span className={EVENT_DETAILS_PRIMARY_CLASS}>
                          {timeRange}
                        </span>
                      )}
                    </div>
                  )}

                  {(isEdit || hasLocation) && (
                    <div className="flex items-start gap-3">
                      <FiMapPin className="w-4 h-4 mt-1 shrink-0 text-beaming-orange" />
                      <div className="flex flex-col min-w-0 gap-0.5">
                        <span
                          className={
                            EVENT_DETAILS_PRIMARY_CLASS +
                            (isEdit
                              ? ' text-beaming-orange outline-none focus:bg-white focus:border-2 focus:border-ocean-blue focus:px-2 focus:rounded-md'
                              : canOpenVenueMap
                                ? ' hover:underline hover:!text-teal-ocean hover:cursor-pointer'
                                : '')
                          }
                          contentEditable={isEdit}
                          suppressContentEditableWarning
                          onBlur={
                            isEdit
                              ? (e) =>
                                  onValueChangeHandler(
                                    'address',
                                    (e.target as any).outerText
                                  )
                              : undefined
                          }
                          onClick={() => {
                            if (!isEdit && canOpenVenueMap) openMap();
                          }}
                        >
                          {venueName ||
                            streetLine ||
                            regionLine ||
                            (isEdit ? '...' : '')}
                        </span>
                        {/* Mock: venue name on top, city/region (or street) under. */}
                        {!isEdit && venueName && regionLine ? (
                          <span className={EVENT_DETAILS_ADDRESS_CLASS}>
                            {regionLine}
                          </span>
                        ) : null}
                        {!isEdit &&
                        venueName &&
                        !regionLine &&
                        streetLine &&
                        !streetLine
                          .toLowerCase()
                          .includes(venueName.toLowerCase()) ? (
                          <span className={EVENT_DETAILS_ADDRESS_CLASS}>
                            {streetLine}
                          </span>
                        ) : null}
                        {!isEdit &&
                        !venueName &&
                        streetLine &&
                        regionLine ? (
                          <span className={EVENT_DETAILS_ADDRESS_CLASS}>
                            {regionLine}
                          </span>
                        ) : null}
                      </div>
                    </div>
                  )}

                  {(isEdit || priceDisplay) && (
                    <div className="flex items-start gap-3">
                      <FaTicket className="w-4 h-4 mt-1 shrink-0 text-beaming-orange" />
                      <span
                        className={
                          EVENT_DETAILS_PRIMARY_CLASS +
                          (isEdit
                            ? ' text-beaming-orange outline-none focus:bg-white focus:border-2 focus:border-ocean-blue focus:px-2 focus:rounded-md'
                            : '')
                        }
                        contentEditable={isEdit}
                        suppressContentEditableWarning
                        onInput={
                          isEdit
                            ? (e) =>
                                onValueChangeHandler(
                                  'price',
                                  (e.target as any).outerText
                                )
                            : undefined
                        }
                      >
                        {isEdit
                          ? formatProperty(eventDetailsDialog.event.price)
                          : priceDisplay}
                      </span>
                    </div>
                  )}

                  {(isEdit || ageDisplay) && (
                    <div className="flex items-start gap-3">
                      <FiUser className="w-4 h-4 mt-1 shrink-0 text-beaming-orange" />
                      <span
                        className={
                          EVENT_DETAILS_PRIMARY_CLASS +
                          (isEdit
                            ? ' text-beaming-orange outline-none focus:bg-white focus:border-2 focus:border-ocean-blue focus:px-2 focus:rounded-md'
                            : '')
                        }
                        contentEditable={isEdit}
                        suppressContentEditableWarning
                        onInput={
                          isEdit
                            ? (e) =>
                                onValueChangeHandler(
                                  'age_barrier',
                                  (e.target as any).outerText
                                )
                            : undefined
                        }
                      >
                        {isEdit
                          ? formatProperty(
                              eventDetailsDialog.event.age_barrier
                            ) || ageDisplay || '...'
                          : ageDisplay}
                      </span>
                    </div>
                  )}
                </div>
              )}

              {/* Card 2 — artists / opener / host / promoter */}
              {peopleVisible && (
                <div className={EVENT_DETAILS_PEOPLE_CARD_CLASS}>
                  {(isEdit || hasArtist) && (
                    <div className={EVENT_DETAILS_PEOPLE_ROW_CLASS}>
                      <span className={EVENT_DETAILS_LABEL_PILL_CLASS}>
                        {lang === 'es' ? 'Artista(s)' : 'Artists'}
                      </span>
                      {isEdit ? (
                        <div
                          className={
                            EVENT_DETAILS_PEOPLE_VALUE_CLASS +
                            ' text-beaming-orange flex-1'
                          }
                          contentEditable
                          suppressContentEditableWarning
                          onInput={(e) =>
                            onValueChangeHandler(
                              'artist',
                              (e.target as any).outerText
                            )
                          }
                        >
                          {formatProperty(
                            eventDetailsDialog.event.artist
                          )}
                        </div>
                      ) : (
                        <div
                          className={
                            EVENT_DETAILS_PEOPLE_VALUE_CLASS +
                            ' ' +
                            EVENT_DETAILS_ARTIST_NAMES_CLASS
                          }
                        >
                          {artistDisplayParts(
                            eventDetailsDialog.event.artist,
                            eventDetailsDialog.event.artist_instagram
                          ).map((part, idx, arr) => (
                            <span
                              key={`${part.name}-${idx}`}
                              className="inline-flex max-w-full"
                            >
                              {part.url ? (
                                <a
                                  href={part.url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="underline decoration-beaming-orange/50 underline-offset-2 hover:decoration-beaming-orange"
                                  onClick={(e) => e.stopPropagation()}
                                >
                                  {part.name}
                                </a>
                              ) : (
                                <span>{part.name}</span>
                              )}
                              {idx < arr.length - 1 ? ',' : null}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                  {labelValueRow(
                    lang === 'es' ? 'Con / Opener' : 'With / Opener',
                    'opener',
                    eventDetailsDialog.event.opener,
                    isEdit || hasOpener
                  )}
                  {labelValueRow(
                    lang === 'es' ? 'Organizador' : 'Host',
                    'host',
                    eventDetailsDialog.event.host,
                    isEdit || hasHost
                  )}
                  {labelValueRow(
                    lang === 'es' ? 'Promotor' : 'Promoter',
                    'promoter',
                    eventDetailsDialog.event.promoter,
                    isEdit || hasPromoter
                  )}
                  {isEdit &&
                    labelValueRow(
                      lang === 'es' ? 'Estado' : 'State',
                      'state',
                      eventDetailsDialog.event.venue?.state,
                      true
                    )}
                </div>
              )}

              {/* Card 3 — genres + includes pills */}
              {tagsVisible && (
                <div className={EVENT_DETAILS_CARD_CLASS + ' gap-4'}>
                  {(isEdit || hasGenres) && (
                    <div className="flex flex-col gap-2">
                      <div className={EVENT_DETAILS_SECTION_HEADING_CLASS}>
                        <FaMusic className="w-3.5 h-3.5 text-beaming-orange" />
                        <span>{lang === 'es' ? 'Géneros' : 'Genres'}</span>
                      </div>
                      {isEdit ? (
                        <div
                          className={
                            EVENT_DETAILS_LABEL_VALUE_CLASS +
                            ' text-beaming-orange'
                          }
                          contentEditable
                          suppressContentEditableWarning
                          onInput={(e) =>
                            onValueChangeHandler(
                              'genres',
                              (e.target as any).outerText
                            )
                          }
                        >
                          {formatProperty(eventDetailsDialog.event.genres)}
                        </div>
                      ) : (
                        <div className="flex flex-wrap gap-2">
                          {genreTags.map((tag) => (
                            <span key={tag} className={EVENT_DETAILS_PILL_CLASS}>
                              {tag}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {(isEdit || hasIncludes) && (
                    <div className="flex flex-col gap-2">
                      <div className={EVENT_DETAILS_SECTION_HEADING_CLASS}>
                        <HiSparkles className="w-4 h-4 text-beaming-orange" />
                        <span>{lang === 'es' ? 'Incluye' : 'Includes'}</span>
                      </div>
                      {isEdit ? (
                        isEditOfferings ? (
                          <textarea
                            className="border-2 border-ocean-blue min-h-[6rem] rounded-lg pt-2 px-2 pb-2 text-sm resize-none outline-none bg-slate-black text-beaming-orange"
                            onClick={(e) => e.stopPropagation()}
                            value={
                              (updatedEvent as Event).offering
                                ? ((updatedEvent as Event).offering ?? '')
                                : ''
                            }
                            onChange={(e) =>
                              onValueChangeHandler('offering', e.target.value)
                            }
                          />
                        ) : (
                          <div
                            className={
                              EVENT_DETAILS_LABEL_VALUE_CLASS +
                              ' text-beaming-orange'
                            }
                            onClick={(e) => {
                              e.stopPropagation();
                              setIsEditOfferings(true);
                            }}
                          >
                            {eventDetailsDialog.event.offering
                              ? eventDetailsDialog.event.offering
                              : 'N/A'}
                          </div>
                        )
                      ) : (
                        <div className="flex flex-wrap gap-2">
                          {includeTags.map((tag) => (
                            <span key={tag} className={EVENT_DETAILS_PILL_CLASS}>
                              {tag}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}

              {/* CTAs — Copy (filled); Tickets + Original (outline, LAF-181). */}
              {!isEdit && (
                <div className="flex flex-col items-center gap-3 mt-1 w-full">
                  <button
                    type="button"
                    onClick={handleCopyLink}
                    className={EVENT_DETAILS_COPY_CTA_CLASS}
                  >
                    <FiLink className="w-5 h-5 text-slate-black" />
                    <span className="font-semibold">
                      {copyEventLinkLabel(lang)}
                    </span>
                  </button>

                  {ticketHref ? (
                    <a
                      href={ticketHref}
                      target="_blank"
                      rel="noopener noreferrer"
                      className={EVENT_DETAILS_OUTLINE_CTA_CLASS}
                      title={ticketHref}
                    >
                      <FaTicket className="w-4 h-4" />
                      <span>{ticketDetailsLabel(lang)}</span>
                    </a>
                  ) : null}

                  {eventDetailsDialog.event.orig_link ? (
                    <a
                      href={eventDetailsDialog.event.orig_link}
                      target="_blank"
                      rel="noopener noreferrer"
                      className={EVENT_DETAILS_OUTLINE_CTA_CLASS}
                    >
                      <FiExternalLink className="w-4 h-4" />
                      <span>{viewOriginalPostLabel(lang)}</span>
                    </a>
                  ) : null}
                </div>
              )}

              {/* Footer: Posted by / disclaimer / suggest edit */}
              {!isEdit && (
                <div className="w-full self-start flex flex-col gap-3 pt-2 mt-1 border-t border-white/10 text-left">
                  {posterHandle ? (
                    <p className={EVENT_DETAILS_FOOTER_CLASS}>
                      {postedByLabel(lang)}{' '}
                      {posterProfileUrl ? (
                        <a
                          href={posterProfileUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline text-beaming-orange underline"
                        >
                          <RiInstagramLine className="inline w-3.5 h-3.5 mr-1 align-text-bottom text-light-beige" />
                          {posterHandle}
                        </a>
                      ) : (
                        posterHandle
                      )}
                    </p>
                  ) : null}

                  <p className={EVENT_DETAILS_FOOTER_CLASS}>
                    {eventDetailDisclaimer(lang)}
                  </p>

                  <button
                    type="button"
                    id="give_feedback"
                    className="flex flex-row items-center justify-start gap-1.5 group hover:cursor-pointer bg-transparent border-0 p-0 w-fit"
                    onClick={() =>
                      showFeedbackDialog(eventDetailsDialog.event.id)(dispatch)
                    }
                  >
                    <RiEdit2Line className="text-beaming-orange w-4 h-4" />
                    <span className="text-beaming-orange text-[13px] font-normal group-hover:underline">
                      {suggestEditLabel(lang)}
                    </span>
                  </button>
                  <ReactTooltip
                    anchorId="give_feedback"
                    place="bottom"
                    content={
                      lang === 'es'
                        ? '¿Ves errores en la edición? ¡Repórtalos, por favor!'
                        : 'See errors in the card? Please report them!'
                    }
                    className="z-[10] flex bg-gradient-to-r from-beaming-orange-dark to-beaming-orange-light"
                    style={{ backgroundColor: '#DA702C', color: '#282726' }}
                  />
                </div>
              )}

              {/* Duplicates: public actions stay above; Save / Delete last. */}
              {!isEdit && adminActions && (
                <div className="flex flex-col items-center gap-3 mt-2 w-full">
                  <button
                    type="button"
                    className={EVENT_DETAILS_COPY_CTA_CLASS}
                    onClick={() => onSaveEventHandler()}
                  >
                    <span className="font-semibold">Save Event</span>
                  </button>
                  <button
                    type="button"
                    className={adminEventDetailsDeleteCtaClass()}
                    onClick={() => onDeleteEventHandler()}
                  >
                    <RiDeleteBin6Line className="w-5 h-5 shrink-0" />
                    <span className="font-semibold">Delete Event</span>
                  </button>
                </div>
              )}

              {isEdit && (
                <div className="flex flex-col items-center gap-3 mt-2 w-full">
                  {adminVisitUrl ? (
                    <a
                      href={adminVisitUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className={EVENT_DETAILS_OUTLINE_CTA_CLASS}
                    >
                      <FiExternalLink className="w-4 h-4" />
                      <span>{adminVisitLabel}</span>
                    </a>
                  ) : null}
                  <button
                    type="button"
                    className={EVENT_DETAILS_COPY_CTA_CLASS}
                    onClick={() => onSaveEventHandler()}
                  >
                    <span className="font-semibold">Save Event</span>
                  </button>
                  <button
                    type="button"
                    className={adminEventDetailsDeleteCtaClass()}
                    onClick={() => onDeleteEventHandler()}
                  >
                    <RiDeleteBin6Line className="w-5 h-5 shrink-0" />
                    <span className="font-semibold">Delete Event</span>
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
      <ImageDialog />
      {isMapDialogOpen && <MapDialog setIsMapDialogOpen={setIsMapDialogOpen} />}
      <FeedbackDialog
        existingEvent={eventDetailsDialog.event}
        language={eventDetailsDialog.event.viewing_language}
      />
      {overlay.isVisible && (
        <InfoOverlay
          message={overlay.message}
          onClose={() => dispatch({ type: 'HIDE_INFO_OVERLAY' })}
          language={eventDetailsDialog.event.viewing_language}
        />
      )}
    </>
  );
}

export default EventDetails;
