import React, { useLayoutEffect, useRef, useState } from 'react';
import { Event } from '../../interface/objects/simpleObject';
import { useStore } from '../../store/store';
import { showEvent } from '../../store/actions/eventDetailsDialog';
import { MdLocationOn } from 'react-icons/md';
import { MdStar } from 'react-icons/md';
import { FaHeart, FaRegCalendar } from 'react-icons/fa';
import { FaRegHeart } from 'react-icons/fa';
import { FaStar } from 'react-icons/fa';
import { FaRegStar } from 'react-icons/fa';
import EventService from '../../services/lib/event';
import { FaCalendar } from 'react-icons/fa';
import { Constants } from '../../utils/constants';
import {
  buildDesktopListChips,
  buildGenreOfferingChips,
  buildMobileListChips,
} from '../../utils/buildListChips';
import {
  MOBILE_LIST_CHIP_MAX_ROWS,
  fitOfferingChips,
} from '../../utils/fitOfferingChips';
import {
  DESKTOP_LIST_CHIP_CLASS,
  MOBILE_LIST_CHIP_CLASS,
} from '../../utils/listChipStyles';
import {
  effectiveEndDateInput,
  formatEventDateSpan,
} from '../../utils/eventDateSpan';
import { listDateStack } from '../../utils/listDateStack';
import { formatImageTileDate } from '../../utils/imageTileDate';
import { formatGridCardDateOrTime } from '../../utils/gridWeekStartTime';
import { timezoneForServedCity } from '../../utils/servedCities';
import { trimVenueFromImageTileTitle } from '../../utils/imageTileTitle';
import {
  formatListStartTimes,
  formatMobileListStartTime,
} from '../../utils/listStartTime';
import { favoriteEvent } from '../../store/actions/event';
import { useRouter } from 'next/router';
import { isMexicoCity } from '../../utils/utils';
import { HEART_POP_MS, useHeartPop } from '../../utils/heartPop';
import { publicLoginPath } from '../../utils/authScreens';
import {
  desktopListThumbFrameClass,
  flyerCardImageFrameClass,
  imageTileFrameClass,
  imageTileImgClass,
  mobileListThumbFrameClass,
} from '../../utils/imageTileFrame';
import {
  imageTileLocation,
  imageTileMetaLine,
} from '../../utils/imageTileMetaLine';
import { listSubtitle as resolveListSubtitle } from '../../utils/listSubtitle';
import { safeVenue } from '../../utils/eventVenue';
import FlyerThumb from './FlyerThumb';

interface EventCardsProp {
  event: Event;
  disabled?: boolean;
  isFavorite?: boolean;
  highlightedFields?: {
    isNameActive: boolean;
    isDateActive: boolean;
    isPriceActive: boolean;
    isLocationActive: boolean;
  };
  searchQuery?: string;
  language?: string;
  locationName?: string;
  almostOver?: boolean;
  // Venue >20 miles from the city-page center. Quiet cue only.
  outsideRegion?: boolean;
  isInListView?: boolean;
  isInBoardView?: boolean;
  isInMasonryView?: boolean;
  sectionDayStartMs?: number;
  /** Admin list reuse: same public list row, no heart. Public site unchanged. */
  hideFavorite?: boolean;
  /** First-viewport flyer: eager + high fetchPriority (LAF-185). */
  imagePriority?: boolean;
}

function OutsideRegionLabel({ language }: { language?: string }) {
  return (
    <span
      className="text-[10px] font-medium uppercase tracking-wide text-mist-white/45"
      title={
        language === 'es'
          ? 'A más de 20 millas del centro'
          : 'More than 20 miles from city center'
      }
    >
      {language === 'es' ? 'Fuera de la zona' : 'Outside area'}
    </span>
  );
}

const desktopListChipWidthCache = new Map<string, number>();
const mobileListChipWidthCache = new Map<string, number>();

function measureListChipWidth(
  label: string,
  container: HTMLElement,
  className: string,
  cache: Map<string, number>
) {
  const font = getComputedStyle(container).font;
  const cacheKey = `${font}\n${label}`;
  const cached = cache.get(cacheKey);
  if (cached != null) return cached;

  const span = document.createElement('span');
  span.className = className;
  span.textContent = label;
  span.style.position = 'absolute';
  span.style.visibility = 'hidden';
  span.style.pointerEvents = 'none';
  span.setAttribute('aria-hidden', 'true');
  container.appendChild(span);
  const width = Math.ceil(span.getBoundingClientRect().width);
  span.remove();
  cache.set(cacheKey, width);
  return width;
}

function measureDesktopListChipWidth(label: string, container: HTMLElement) {
  return measureListChipWidth(
    label,
    container,
    DESKTOP_LIST_CHIP_CLASS,
    desktopListChipWidthCache
  );
}

function measureMobileListChipWidth(label: string, container: HTMLElement) {
  return measureListChipWidth(
    label,
    container,
    MOBILE_LIST_CHIP_CLASS,
    mobileListChipWidthCache
  );
}

function ListOfferingChip({
  label,
  title,
  extraClassName = '',
  compact = false,
}: {
  label: string;
  title?: string;
  extraClassName?: string;
  compact?: boolean;
}) {
  return (
    <span
      title={title ?? label}
      className={`${compact ? MOBILE_LIST_CHIP_CLASS : DESKTOP_LIST_CHIP_CLASS} ${extraClassName}`.trim()}
    >
      {label}
    </span>
  );
}

function EventCard({
  event,
  disabled,
  highlightedFields,
  searchQuery,
  isFavorite,
  language,
  locationName,
  almostOver,
  outsideRegion,
  isInListView,
  isInBoardView,
  isInMasonryView,
  sectionDayStartMs,
  hideFavorite = false,
  imagePriority = false,
}: EventCardsProp) {
  const outsideCueClass = outsideRegion ? 'opacity-80 ' : '';
  const isImageTileView = isInBoardView || isInMasonryView;
  const { pop, heartPopClass, heartPopKey } = useHeartPop();
  const [state, dispatch] = useStore();
  const [justEdited, setJustEdited] = useState(false);
  const router = useRouter();
  const { auth } = state;

  // Helper function to determine currency symbol
  const getCurrencySymbol = () => {
    if (isMexicoCity(locationName)) {
      return 'MXN';
    }
    return '$';
  };

  const formatProperty = (propertyVal: any) => {
    if (propertyVal) {
      const firstVal = propertyVal.toString().split(Constants.delimiter)[0];
      return firstVal;
    }
    return '...';
  };

  // Multi-day runs show both ends; after-hours +1 day Late collapses to
  // one night (LAF-83). Same helper as detail + listDateStack.
  const formattedDate = () =>
    formatEventDateSpan(event.start_date, event.end_date, {
      endTime: event.end_time,
      late: event.late,
      includeStartWeekday: true,
    });

  const eventStartDayStartMs = (() => {
    const d = new Date(event.start_date);
    return new Date(d.getFullYear(), d.getMonth(), d.getDate(), 0, 0, 0, 0).getTime();
  })();

  const hideGridDateForSpanningEvent =
    !isInListView &&
    sectionDayStartMs != null &&
    sectionDayStartMs !== eventStartDayStartMs;

  // List view used to blank the date column when a short multi-day run
  // appeared under a later section day than its start (owner 2026-09-18:
  // avoid "says it starts on the 21st" under Today). LAF-80 / owner mock
  // 2026-11-29: show an en-dash span (SAT–SUN / 28–29 / NOV) instead.
  function formatPrice(price: string) {
    if (!price) {
      return '...';
    }
    const currencySymbol = getCurrencySymbol();
    
    if (!isNaN(parseFloat(price))) {
      if (currencySymbol === 'MXN') {
        return currencySymbol + ' ' + price.replaceAll('$', '').trim();
      } else {
        return currencySymbol + price.replace('$', '').trim();
      }
    }

    if (currencySymbol === 'MXN') {
      return price.replaceAll('$', currencySymbol + ' ').trim();
    } else {
      return price.replaceAll('$', currencySymbol).trim();
    }

    return price.trim();
  }

  const showDetails = () => {
    showEvent({
      ...event,
      is_favorite: isFavorite ?? false,
      viewing_language: language,
    })(dispatch);
    const body = document.querySelector('body');
    if (body != null) {
      body.style.overflow = 'hidden';
    }
  };

  const getGenreOrOffering = (event: Event) => {
    if (event.genres && event.genres.trim() !== '') {
      return event.genres;
    }
    return event.offering ?? null;
  };

  // Flyer / expanded card sparkle row: genres + offerings as list Tag
  // chips (LAF-158). Age stays on the list chip strip only; ticket_link
  // is a detail/share link, not a chip (LAF-181).
  const flyerTagChips = buildGenreOfferingChips({
    offering: event.offering,
    genres: event.genres,
  });

  const getValue = (
    value: string | null,
    fallback1: string | null = null,
    fallback2: string | null = null,
    fallback3: string | null = null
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
    if (fallback3 && fallback3.trim() !== '') {
      return fallback3.split(Constants.delimiter)[0];
    }
    return '...';
  };

  const eventTitle = getValue(event.name, event.artist, event.promoter, event.poster?.user);

  //console.log(eventTitle, searchQuery);

  const nameStyle = (highlightedFields?.isNameActive && eventTitle.toLowerCase().includes(searchQuery?.toLowerCase().trim() ?? '')) || (searchQuery != null && searchQuery?.trim() !== '' && eventTitle.toLowerCase().includes(searchQuery?.toLowerCase().trim() ?? ''))
    ? 'font-bold underline'
    : '';
  const dateStyle = highlightedFields?.isDateActive 
    ? 'font-bold underline'
    : '';
  const priceStyle = highlightedFields?.isPriceActive
    ? 'font-bold underline'
    : '';
  // venue may be null from the API — never read event.venue.* bare (LAF-45).
  const venue = safeVenue(event.venue);

  const searchLower = searchQuery?.toLowerCase().trim() ?? '';
  const locationTextMatchesSearch =
    (!!venue.name && venue.name.toLowerCase().includes(searchLower)) ||
    (!!venue.address && venue.address.toLowerCase().includes(searchLower));
  const locationStyle =
    (highlightedFields?.isLocationActive && locationTextMatchesSearch) ||
    (searchQuery != null && searchQuery?.trim() !== '' && locationTextMatchesSearch)
      ? 'font-bold underline'
      : '';

  const venueDisplayLine = getValue(venue.name, venue.address);
  const hasVenueDisplay =
    (venue.name && venue.name.trim() !== '') ||
    (venue.address && venue.address.trim() !== '');
  // Masonry/grid: location only under the title (LAF-50). List view still
  // shows offerings; image tiles no longer append " · First offering".
  const imageTileMeta = imageTileMetaLine(
    imageTileLocation(venue.name, venue.address)
  );
  // Grid + masonry: short M/D on the venue line. Owner 2026-12-13.
  // Grid only, 2026-12-20: today through this Sunday show the start clock
  // instead of that date. Clock drops :00 (7p) and keeps other minutes
  // (7:15p). Masonry keeps M/D; if it later shows a time, use that clock.
  const imageTileDate = isInBoardView
    ? formatGridCardDateOrTime(
        event.start_date,
        event.start_time,
        undefined,
        event.second_start_time,
        timezoneForServedCity(locationName || '') || undefined
      )
    : formatImageTileDate(event.start_date);
  // Same venue string as the line below. Strip it from the tile title
  // when it is repeated there (LAF-279, owner 2026-12-13). List/detail
  // still render eventTitle.
  const imageTileTitle = trimVenueFromImageTileTitle(eventTitle, imageTileMeta);
  const genreOrOfferingStyle = (searchQuery != null && searchQuery?.trim() !== '' && event.genres?.toLowerCase().includes(searchQuery?.toLowerCase().trim() ?? '')) || (searchQuery != null && searchQuery?.trim() !== '' && event.offering?.toLowerCase().includes(searchQuery?.toLowerCase().trim() ?? ''))
    ? 'font-bold underline'
    : '';

  const getCityAndCountry = () => {
    return `${getValue(venue.city)}, ${getValue(venue.country)}`;
  };

  // List subtitle: Artist → Host → Promoter (LAF-109). Style tags stay on chips.
  const listSubtitle = resolveListSubtitle({
    title: eventTitle,
    artist: event.artist,
    host: event.host,
    promoter: event.promoter,
  });

  // Desktop compact matches mobile: genres → offerings → age, packed
  // into two wrap rows before +N (owner 2026-12-11). Mobile already
  // led with style (LAF-84 / 2026-11-29) and two rows (LAF-107).
  const listOfferingChips = buildDesktopListChips({
    offering: event.offering,
    genres: event.genres,
    age_barrier: event.age_barrier,
    is_age_restricted: event.is_age_restricted,
  });
  const mobileListChips = buildMobileListChips({
    offering: event.offering,
    genres: event.genres,
    age_barrier: event.age_barrier,
    is_age_restricted: event.is_age_restricted,
  });

  const listDateParts = listDateStack(
    event.start_date,
    effectiveEndDateInput(event.start_date, event.end_date, {
      endTime: event.end_time,
      late: event.late,
    })
  );
  // Mobile list date column only (LAF-189): "10:00p", never end time.
  const mobileListStartTime = formatMobileListStartTime(
    event.start_time,
    event.second_start_time
  );
  const listStartTimes = formatListStartTimes(
    event.start_time,
    event.second_start_time
  );

  const listCityLine = (() => {
    const city = venue.city && venue.city.trim() !== '' ? venue.city.trim() : '';
    const region =
      (venue.state && venue.state.trim() !== '' && venue.state) ||
      (venue.country && venue.country.trim() !== '' && venue.country) ||
      '';
    if (city && region) return `${city}, ${region}`;
    return city || region;
  })();

  const offeringChipsKey = listOfferingChips.join('\u0001');
  const mobileChipsKey = mobileListChips.join('\u0001');
  const listChipContainerRef = useRef<HTMLDivElement>(null);
  const mobileListChipContainerRef = useRef<HTMLDivElement>(null);
  const [listChipFit, setListChipFit] = useState({
    visibleIndexes: [] as number[],
    extraCount: 0,
  });
  const [mobileListChipFit, setMobileListChipFit] = useState({
    visibleIndexes: [] as number[],
    extraCount: 0,
  });

  useLayoutEffect(() => {
    if (!isInListView) return;
    const container = listChipContainerRef.current;
    if (!container) return;

    const compute = () => {
      const width = container.clientWidth;
      if (width <= 0) return;
      const gapX = parseFloat(getComputedStyle(container).columnGap);
      setListChipFit(
        fitOfferingChips({
          chipWidths: listOfferingChips.map((label) =>
            measureDesktopListChipWidth(label, container)
          ),
          extraWidthFor: (n) => measureDesktopListChipWidth(`+${n}`, container),
          containerWidth: width,
          gapX: Number.isFinite(gapX) ? gapX : 6,
          maxRows: MOBILE_LIST_CHIP_MAX_ROWS,
        })
      );
    };

    compute();
    const observer = new ResizeObserver(compute);
    observer.observe(container);
    return () => observer.disconnect();
  }, [isInListView, offeringChipsKey]);

  useLayoutEffect(() => {
    if (!isInListView) return;
    const container = mobileListChipContainerRef.current;
    if (!container) return;

    const compute = () => {
      const width = container.clientWidth;
      if (width <= 0) return;
      const gapX = parseFloat(getComputedStyle(container).columnGap);
      setMobileListChipFit(
        fitOfferingChips({
          chipWidths: mobileListChips.map((label) =>
            measureMobileListChipWidth(label, container)
          ),
          extraWidthFor: (n) => measureMobileListChipWidth(`+${n}`, container),
          containerWidth: width,
          gapX: Number.isFinite(gapX) ? gapX : 4,
          maxRows: MOBILE_LIST_CHIP_MAX_ROWS,
        })
      );
    };

    compute();
    const observer = new ResizeObserver(compute);
    observer.observe(container);
    return () => observer.disconnect();
  }, [isInListView, mobileChipsKey]);

  const visibleOfferingChips = listChipFit.visibleIndexes.map(
    (index) => listOfferingChips[index]
  );
  const extraOfferingCount = listChipFit.extraCount;
  const mobileVisibleOfferingChips = mobileListChipFit.visibleIndexes.map(
    (index) => mobileListChips[index]
  );
  const mobileExtraOfferingCount = mobileListChipFit.extraCount;

  const favoriteHeart = (
    <div
      className="relative z-10 flex h-8 w-8 flex-shrink-0 items-center justify-center pointer-events-auto cursor-pointer"
      role="button"
      tabIndex={0}
      aria-label={isFavorite ? 'Remove from favorites' : 'Save to favorites'}
      onClick={(e) => {
        e.stopPropagation();
        e.preventDefault();
        if (justEdited) return;
        if (isFavorite) {
          handleUnfavoriteClick(event.id);
        } else {
          handleFavoriteClick(event.id);
        }
      }}
      onMouseDown={(e) => e.stopPropagation()}
      onPointerDown={(e) => e.stopPropagation()}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          if (justEdited) return;
          if (isFavorite) {
            handleUnfavoriteClick(event.id);
          } else {
            handleFavoriteClick(event.id);
          }
        }
      }}
    >
      {justEdited ? (
        <FaHeart
          key={heartPopKey}
          className="w-7 h-7 text-beaming-orange-transparent animate-heart-pop pointer-events-none"
        />
      ) : isFavorite ? (
        <FaHeart
          key={heartPopKey}
          className={`w-7 h-7 text-beaming-orange pointer-events-none ${heartPopClass}`}
        />
      ) : (
        <FaRegHeart
          key={heartPopKey}
          className={`w-7 h-7 text-beaming-orange pointer-events-none ${heartPopClass}`}
        />
      )}
    </div>
  );

  async function handleFavoriteClick(id: number): Promise<void> {
    pop();
    if (!auth.isUserLoggedIn) {
      router.push(publicLoginPath(language, router.asPath));
      return;
    }
    setJustEdited(true);

    await EventService.addFavoriteEvent({
      event_ids: [id.toString()],
    });

    favoriteEvent()(dispatch);
    setTimeout(() => setJustEdited(false), HEART_POP_MS);
  }

  async function handleUnfavoriteClick(id: number): Promise<void> {
    pop();
    if (!auth.isUserLoggedIn) {
      router.push(publicLoginPath(language, router.asPath));
      return;
    }
    setJustEdited(true);

    await EventService.removeFavoriteEvent({
      event_ids: [id.toString()],
    });

    favoriteEvent()(dispatch);
    setTimeout(() => setJustEdited(false), HEART_POP_MS);
  }

  return (
    <>
    {isImageTileView && (
      <div
        role="button"
        tabIndex={disabled ? -1 : 0}
        onClick={() => {
          if (!disabled) showDetails();
        }}
        onKeyDown={(e) => {
          if (disabled) return;
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            showDetails();
          }
        }}
        className={
          'relative z-[1] flex flex-col gap-1 min-w-0 cursor-pointer ' +
          (isInMasonryView ? 'mb-2 break-inside-avoid ' : '') +
          (almostOver ? 'opacity-70 ' : '') +
          outsideCueClass
        }
      >
        <div className={imageTileFrameClass(!!isInMasonryView)}>
          <FlyerThumb
            src={event.orig_thumb}
            alt=""
            className={imageTileImgClass(!!isInMasonryView)}
            priority={imagePriority}
          />
          {isInMasonryView && !hideFavorite && (
            <div
              className="absolute top-1.5 right-1.5 z-[2] cursor-pointer pointer-events-auto"
              onClick={(e) => {
                e.stopPropagation();
                if (justEdited) return;
                if (isFavorite) {
                  handleUnfavoriteClick(event.id);
                } else {
                  handleFavoriteClick(event.id);
                }
              }}
              onMouseDown={(e) => e.stopPropagation()}
              onPointerDown={(e) => e.stopPropagation()}
              onKeyDown={(e) => {
                e.stopPropagation();
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  if (justEdited) return;
                  if (isFavorite) {
                    handleUnfavoriteClick(event.id);
                  } else {
                    handleFavoriteClick(event.id);
                  }
                }
              }}
              role="button"
              tabIndex={0}
              aria-label={isFavorite ? 'Remove from favorites' : 'Save to favorites'}
            >
              {justEdited ? (
                <FaHeart
                  key={heartPopKey}
                  className="w-5 h-5 text-beaming-orange-transparent animate-heart-pop pointer-events-none"
                />
              ) : isFavorite ? (
                <FaHeart
                  key={heartPopKey}
                  className={`w-5 h-5 text-beaming-orange pointer-events-none ${heartPopClass}`}
                />
              ) : (
                <FaHeart
                  key={heartPopKey}
                  className={`w-5 h-5 text-beaming-orange opacity-25 pointer-events-none ${heartPopClass}`}
                />
              )}
            </div>
          )}
        </div>
        {/* Title on its own line; venue + muted date share the line
            below. Owner 2026-12-13 / LAF-279: two text lines only. */}
        <p
          className={
            'text-[10px] md:text-[11px] font-normal uppercase tracking-wide leading-tight text-mist-white/90 overflow-hidden truncate ' +
            nameStyle
          }
        >
          {imageTileTitle}
        </p>
        {/* 2026-12-06 / LAF-194: no px-2 — title above has none, so
            horizontal padding made the venue look indented. Keep
            font-bold from #170 / LAF-192. Date is quieter than the
            title (text-mist-white/50), same short M/D as PR #230. */}
        {imageTileMeta || imageTileDate ? (
          <div className="flex items-baseline gap-1.5 min-w-0">
            {imageTileMeta ? (
              <p
                className="text-[10px] md:text-[11px] font-bold uppercase tracking-wide leading-tight text-mist-white/90 overflow-hidden truncate min-w-0 flex-1"
              >
                {imageTileMeta}
              </p>
            ) : null}
            {imageTileDate ? (
              <p className="text-[10px] md:text-[11px] font-normal tracking-wide leading-tight text-mist-white/50 shrink-0">
                {imageTileDate}
              </p>
            ) : null}
          </div>
        ) : null}
        {outsideRegion ? (
          <div className="px-2">
            <OutsideRegionLabel language={language} />
          </div>
        ) : null}
      </div>
    )}
    {isInListView && !isImageTileView && (
      <div
        role="button"
        tabIndex={disabled ? -1 : 0}
        onClick={() => {
          if (!disabled) showDetails();
        }}
        onKeyDown={(e) => {
          if (disabled) return;
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            showDetails();
          }
        }}
        className={
          // 2026-11-19 / LAF-52: was title 3fr + date 6.75rem + location/
          // offerings 1fr each. Owner asked to pull the title block left and
          // trim date (WED / OCT 4 / time) so location + offering chips breathe.
          'hidden md:grid w-full items-center gap-x-4 lg:gap-x-5 cursor-pointer rounded-xl bg-slate-black px-3 py-2.5 hover:bg-stone-gray/50 transition-colors ' +
          (event.second_start_time
            ? 'grid-cols-[130px_minmax(0,2.5fr)_1px_minmax(0,1.25fr)_1px_8.75rem_1px_minmax(0,1.25fr)_2.5rem] '
            : 'grid-cols-[130px_minmax(0,2.5fr)_1px_minmax(0,1.25fr)_1px_5.5rem_1px_minmax(0,1.25fr)_2.5rem] ') +
          (almostOver ? 'opacity-70 ' : '') +
          outsideCueClass
        }
      >
        {/* pointer-events-none so a click on title/date/venue/chips
            hits the row, not a child that can swallow it. The heart
            wrapper has pointer-events-auto and its own handler so a
            heart click does not open the event. Owner 2026-11-14 / 15:
            list view, the whole row opens the event, not just the flyer. */}
        <div className={`${desktopListThumbFrameClass()} pointer-events-none`}>
          <FlyerThumb
            src={event.orig_thumb}
            alt="Event Thumbnail"
            className="absolute top-0 left-0 w-full h-full object-cover"
            priority={imagePriority}
          />
        </div>
        <div className="min-w-0 pointer-events-none">
          <p
            className={
              'text-base lg:text-[18px] font-semibold text-mist-white uppercase tracking-wide leading-tight overflow-hidden ' +
              nameStyle
            }
            style={{
              display: '-webkit-box',
              WebkitBoxOrient: 'vertical',
              WebkitLineClamp: 2,
            }}
          >
            {eventTitle}
          </p>
          {listSubtitle && (
            <p className="text-[12px] text-mist-white/50 truncate mt-0.5 leading-snug">
              {listSubtitle}
            </p>
          )}
        </div>
        <div className="w-px self-stretch my-1.5 bg-[#403E3C]" aria-hidden="true" />
        <div className="min-w-0 pointer-events-none">
          {hasVenueDisplay && (
            <>
              <p
                className={
                  'flex items-center gap-1.5 min-w-0 text-base text-mist-white leading-tight ' +
                  locationStyle
                }
              >
                <MdLocationOn className="text-beaming-orange w-5 h-5 flex-shrink-0" />
                <span className="truncate">{venueDisplayLine}</span>
              </p>
              {listCityLine && (
                <p className="text-[13px] text-mist-white/50 truncate mt-0.5 pl-7">
                  {listCityLine}
                </p>
              )}
              {outsideRegion ? (
                <div className="mt-0.5 pl-7">
                  <OutsideRegionLabel language={language} />
                </div>
              ) : null}
            </>
          )}
          {!hasVenueDisplay && outsideRegion ? (
            <OutsideRegionLabel language={language} />
          ) : null}
        </div>
        <div className="w-px self-stretch my-1.5 bg-[#403E3C]" aria-hidden="true" />
        <div className="text-left leading-tight pointer-events-none">
          {listDateParts.weekday && (
            <p className="text-[12px] tracking-[0.12em] text-mist-white/50">
              {listDateParts.weekday}
            </p>
          )}
          {listDateParts.monthDay && (
            <p className="text-base font-semibold text-beaming-orange">
              {listDateParts.monthDay}
            </p>
          )}
          {listStartTimes && (
            <p className="text-[14px] text-mist-white/50 mt-0.5 whitespace-nowrap">
              {listStartTimes}
            </p>
          )}
        </div>
        <div className="w-px self-stretch my-1.5 bg-[#403E3C]" aria-hidden="true" />
        <div
          ref={listChipContainerRef}
          className="min-w-0 overflow-hidden flex flex-wrap items-center justify-end content-start gap-x-1.5 gap-y-1 pointer-events-none"
        >
          {visibleOfferingChips.map((chip, i) => (
            <ListOfferingChip
              key={`${chip}-${i}`}
              label={chip}
              extraClassName={genreOrOfferingStyle}
            />
          ))}
          {extraOfferingCount > 0 && (
            <ListOfferingChip label={`+${extraOfferingCount}`} />
          )}
        </div>
        {!hideFavorite ? favoriteHeart : null}
      </div>
    )}
    {isInListView && !isImageTileView && (
      <div
        role="button"
        tabIndex={disabled ? -1 : 0}
        onClick={() => {
          if (!disabled) showDetails();
        }}
        onKeyDown={(e) => {
          if (disabled) return;
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            showDetails();
          }
        }}
        className={
          'md:hidden w-full flex items-stretch gap-2.5 cursor-pointer rounded-xl bg-slate-black px-2.5 py-2 ' +
          (almostOver ? 'opacity-70 ' : '') +
          outsideCueClass
        }
      >
        {/* Mobile list only: portrait 3:4. Desktop list stays 130×86.
            Owner 2026-11-16 / LAF-17. */}
        <div className={`${mobileListThumbFrameClass()} pointer-events-none`}>
          <FlyerThumb
            src={event.orig_thumb}
            alt=""
            className="absolute inset-0 w-full h-full object-cover"
            priority={imagePriority}
          />
        </div>
        <div className="min-w-0 flex-1 flex flex-col justify-center gap-0.5 pointer-events-none">
          <p
            className={
              'text-[14px] font-semibold text-mist-white leading-tight overflow-hidden ' +
              nameStyle
            }
            style={{
              display: '-webkit-box',
              WebkitBoxOrient: 'vertical',
              WebkitLineClamp: 2,
            }}
          >
            {eventTitle}
          </p>
          {listSubtitle ? (
            <p className="text-[12px] text-mist-white/50 truncate leading-snug">
              {listSubtitle}
            </p>
          ) : null}
          {hasVenueDisplay ? (
            <p
              className={
                'flex items-center gap-1 min-w-0 text-[12px] text-mist-white/80 leading-snug ' +
                locationStyle
              }
            >
              <MdLocationOn className="text-beaming-orange w-3.5 h-3.5 flex-shrink-0" />
              <span className="truncate">{venueDisplayLine}</span>
            </p>
          ) : null}
          {outsideRegion ? <OutsideRegionLabel language={language} /> : null}
          {mobileListChips.length > 0 ? (
            <div
              ref={mobileListChipContainerRef}
              className="min-w-0 overflow-hidden flex flex-wrap items-center gap-x-1 gap-y-1 mt-0.5"
            >
              {mobileVisibleOfferingChips.map((chip, i) => (
                <ListOfferingChip
                  key={`${chip}-${i}`}
                  label={chip}
                  extraClassName={genreOrOfferingStyle}
                  compact
                />
              ))}
              {mobileExtraOfferingCount > 0 && (
                <ListOfferingChip
                  label={`+${mobileExtraOfferingCount}`}
                  compact
                />
              )}
            </div>
          ) : null}
        </div>
        <div
          className="w-px self-stretch my-0.5 bg-[#403E3C] shrink-0"
          aria-hidden="true"
        />
        <div
          className={
            (event.second_start_time ? 'w-[4.75rem] ' : 'w-10 ') +
            'shrink-0 flex flex-col items-center justify-center text-center'
          }
        >
          {listDateParts.weekday ? (
            // /45 is not on Tailwind's opacity scale, so the class never
            // emitted and the weekday rendered browser-default black.
            // Match muted text elsewhere in this row (subtitle, desktop
            // weekday): text-mist-white/50. 2026-11-15.
            // Multi-day spans (THU–SUN) must stay one line in w-10; 10px +
            // letter-spacing still wrapped at the en-dash (owner screenshot
            // 2026-11-29). Shrink + nowrap for spans only; single-day
            // keeps 10px / 0.14em. LAF-80 follow-up.
            <p
              className={
                'text-mist-white/50 leading-none whitespace-nowrap ' +
                (listDateParts.weekday.includes('\u2013')
                  ? 'text-[8px] tracking-normal'
                  : 'text-[10px] tracking-[0.14em]')
              }
            >
              {listDateParts.weekday}
            </p>
          ) : null}
          {listDateParts.day ? (
            <p
              className={
                'font-semibold text-mist-white leading-none mt-[3px] whitespace-nowrap ' +
                (listDateParts.day.includes('\u2013')
                  ? 'text-[12px] '
                  : 'text-[22px] ') +
                dateStyle
              }
            >
              {listDateParts.day}
            </p>
          ) : null}
          {listDateParts.month ? (
            // Cross-month NOV–DEC matches weekday span width; 10px + tracking
            // overflows w-10, so shrink + nowrap for spans only. Single-day
            // month typography unchanged. LAF-80 follow-up 2026-11-29.
            <p
              className={
                'font-semibold text-beaming-orange leading-none mt-[3px] whitespace-nowrap ' +
                (listDateParts.month.includes('\u2013')
                  ? 'text-[8px] tracking-normal'
                  : 'text-[10px] tracking-[0.12em]')
              }
            >
              {listDateParts.month}
            </p>
          ) : null}
          {/* Start only under the date stack; compact "10:00p". Owner
              2026-12-05 / LAF-189 — no end time on mobile list chrome. */}
          {mobileListStartTime ? (
            <p className="text-[10px] leading-none text-mist-white/50 mt-[3px] whitespace-nowrap">
              {mobileListStartTime}
            </p>
          ) : null}
          {!hideFavorite ? (
            <div
              className="relative z-10 mt-1.5 flex h-6 w-6 items-center justify-center pointer-events-auto cursor-pointer"
              role="button"
              tabIndex={0}
              aria-label={
                isFavorite ? 'Remove from favorites' : 'Save to favorites'
              }
              onClick={(e) => {
                e.stopPropagation();
                e.preventDefault();
                if (justEdited) return;
                if (isFavorite) {
                  handleUnfavoriteClick(event.id);
                } else {
                  handleFavoriteClick(event.id);
                }
              }}
              onMouseDown={(e) => e.stopPropagation()}
              onPointerDown={(e) => e.stopPropagation()}
              onKeyDown={(e) => {
                e.stopPropagation();
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  if (justEdited) return;
                  if (isFavorite) {
                    handleUnfavoriteClick(event.id);
                  } else {
                    handleFavoriteClick(event.id);
                  }
                }
              }}
            >
              {justEdited ? (
                <FaHeart
                  key={heartPopKey}
                  className="w-5 h-5 text-beaming-orange-transparent animate-heart-pop pointer-events-none"
                />
              ) : isFavorite ? (
                <FaHeart
                  key={heartPopKey}
                  className={`w-5 h-5 text-beaming-orange pointer-events-none ${heartPopClass}`}
                />
              ) : (
                <FaRegHeart
                  key={heartPopKey}
                  className={`w-5 h-5 text-beaming-orange pointer-events-none ${heartPopClass}`}
                />
              )}
            </div>
          ) : null}
        </div>
      </div>
    )}
    {!isImageTileView && !isInListView && (
    <div
      onClick={() => (disabled ? {} : showDetails())}
      className={
        'w-full flex flex-col gap-[2px] hover:cursor-pointer ' +
        (event.is_event ? ' bg-slate-black border border-2 border-[#403E3C80] ' : 'bg-slate-black border border-2 border-[#403E3C80] ') +
        (almostOver ? ' opacity-70 bg-opacity-50 border-dotted border-2 border-midnight ' : '') +
        outsideCueClass +
        // max-w-full: half-width dupe cells (~w-56) are narrower than
        // md:w-[250px]; without the cap the flyer (and its chips) spilled
        // past the orange ring (LAF-205). City-page parents stay ≥250px.
        (isInListView ? ' md:hidden rounded-xl p-2 z-[1]' : ' p-[0.65rem] rounded-2xl shadow-[8px_8px_24px_rgba(0,0,0,0.15)] z-[1] max-w-full md:w-[250px] justify-between ')
      }
    >
      <div className={`flex  ${isInListView ? 'flex-row w-full ' : 'flex-col'}`}>
        <div className={`flex  ${isInListView ? 'flex-row justify-start gap-3 w-full ' : 'flex-col gap-1'}`}>
          <div className={flyerCardImageFrameClass(!!isInListView)}>
            <FlyerThumb
              className={`absolute top-0 left-0 object-cover rounded-xl bg-midnight ${isInListView ? ' min-w-[100px] h-[100px] '  : ' w-full h-full  '}`}
              src={event.orig_thumb}
              alt="Event Thumbnail"
              priority={imagePriority}
            />
          </div>
          <div className={`flex justify-between items-start ${isInListView ? 'flex-1' : ''}`}>
            <span
              className={`break-words text-mist-white font-semibold  ${isInListView ? ' flex flex-col md:grid md:grid-cols-[20vw_20vw_20vw] items-start md:items-center justify-items-start gap-1 md:gap-4 h-full z-[4] w-[calc(100%-40px)] md:max-w-[80%] text-sm md:text-lg min-w-0' : ' text-xl max-w-[80%]'}`}
            >
              <div className={`flex break-words col-span-1`}>
                <span className={`${nameStyle} font-semibold hidden md:block ${isInListView ? ' break-words text-sm md:text-lg w-[100%] ' : ''}`}>{getValue(
                  event.name,
                  event.artist,
                  event.promoter,
                  event.poster?.user
                )}</span>
                <span className={`${nameStyle} font-semibold block md:hidden ${isInListView ? ' break-words text-[10px] md:text-lg w-[100%] ' : ''}`}>{getValue(
                  event.name,
                  event.artist,
                  event.promoter,
                  event.poster?.user
                )}</span>
              </div>
              <div className={`flex flex-wrap md:flex-row md:gap-2 mt-1 md:mt-0 items-center md:justify-center`}>
                {isInListView && <FaRegCalendar className="w-3 h-3 text-beaming-orange w-4 h-4 mr-2 md:mr-0" />}
                {isInListView && <span
                  className={`!font-bold text-[10px] md:text-[15px] text-beaming-orange ${dateStyle} `}
                >
                  <span className="md:hidden !font-bold">
                    {(formattedDate().endsWith(', 2025')
                      ? formattedDate().slice(0, -6)
                      : formattedDate()
                    ).replace(/,\s*\d{4}/g, '')}
                  </span>
                  <span className="hidden md:inline !font-bold">
                    {formattedDate().endsWith(', 2025')
                      ? formattedDate().slice(0, -6)
                      : formattedDate()}
                  </span>
                </span>}
                {isInListView && listStartTimes && (
                  <span
                    className={`ml-5 hidden md:ml-0 font-bold text-[10px] md:text-[15px] text-beaming-orange ${dateStyle}`}
                  >
                    {listStartTimes}
                  </span>
                )}
              </div>
              <div className={`gap-2 items-center justify-center hidden md:flex`}>
                {isInListView && getGenreOrOffering(event) && (
                  <div className={`flex gap-2 items-start justify-center`}>
                    <img
                      src="/images/offering.svg"
                      className="w-[14px] h-[14px] text-beaming-orange-dark mt-[3px]"
                    />
                    <span
                      className={`font-bold text-[0.8rem] text-[12px] md:text-sm text-beaming-orange ${genreOrOfferingStyle}`}
                    >
                      
                      {getGenreOrOffering(event)}
                    </span>
                  </div>
                )}
              </div>
              <div className={`gap-2 flex items-start justify-start md:hidden w-full min-w-0`}>
                {isInListView && getGenreOrOffering(event) && (
                  <div className={`flex gap-2 items-start justify-start min-w-0 w-full`}>
                    <img
                      src="/images/offering.svg"
                      className="w-[12px] h-[12px] text-beaming-orange-dark mt-[3px] flex-shrink-0"
                    />
                    <span
                      className={`font-bold text-[10px] md:text-sm text-beaming-orange ${genreOrOfferingStyle} min-w-0 break-words whitespace-normal`}
                    >
                      {getGenreOrOffering(event)}
                    </span>
                  </div>
                )}
              </div>
              <div>
                {isInListView && hasVenueDisplay && (
                  <span
                    className={`flex gap-1 items-center justify-start mt-1 hidden md:flex `}
                  >
                    <div className=" ml-[-4px] mr-[1px] mt-[0px]">
                      <MdLocationOn className="w-5 h-5 text-beaming-orange-dark" />
                    </div>
                    <span
                      className={`text-[0.8rem] font-semibold text-mist-white opacity-80 mt-[1px] ${locationStyle} `}
                    >
                      {venueDisplayLine}
                    </span>
                  </span>
                )}
              </div>
              <div className="w-full min-w-0">
                {isInListView && hasVenueDisplay && (
                  <span
                    className={`flex gap-1 items-start justify-start md:hidden w-full min-w-0`}
                  >
                    <div className="ml-[-2px] mr-[1px] mt-[0px] flex-shrink-0">
                      <MdLocationOn className="w-4 h-4 text-beaming-orange-dark" />
                    </div>
                    <span
                      className={`text-[10px] font-semibold text-mist-white opacity-80 mt-[1px] ${locationStyle} min-w-0 break-words whitespace-normal`}
                    >
                      {venueDisplayLine}
                    </span>
                  </span>
                )}
              </div>
              
            </span>

            {/* Grid card heart missed hideFavorite (list/tile paths honored it).
                Admin duplicates reuse this card — no hearts there (2026-12-06). */}
            {!hideFavorite ? (
            <div
              className="relative z-10 mr-1 mt-[6px] flex h-7 w-7 flex-shrink-0 items-center justify-center pointer-events-auto cursor-pointer"
              role="button"
              tabIndex={0}
              aria-label={isFavorite ? 'Remove from favorites' : 'Save to favorites'}
              onClick={(e) => {
                e.stopPropagation();
                e.preventDefault();
                if (justEdited) return;
                if (isFavorite) {
                  handleUnfavoriteClick(event.id);
                } else {
                  handleFavoriteClick(event.id);
                }
              }}
              onMouseDown={(e) => e.stopPropagation()}
              onPointerDown={(e) => e.stopPropagation()}
            >
              {justEdited ? (
                <FaHeart
                  key={heartPopKey}
                  className="w-5 h-5 text-beaming-orange-transparent animate-heart-pop pointer-events-none"
                />
              ) : isFavorite ? (
                <FaHeart
                  key={heartPopKey}
                  className={`w-5 h-5 text-beaming-orange pointer-events-none ${heartPopClass}`}
                />
              ) : (
                <FaRegHeart
                  key={heartPopKey}
                  className={`w-5 h-5 text-beaming-orange pointer-events-none ${heartPopClass}`}
                />
              )}
            </div>
            ) : null}
          </div>
        </div>
        {!hideGridDateForSpanningEvent && (
          <span
            className={`font-bold text-[0.8rem] pt-[0.4em] text-beaming-orange ${dateStyle} ${isInListView ? 'hidden' : ''}`}
          >
            {formattedDate().endsWith(', 2025')
              ? formattedDate().slice(0, -6)
              : formattedDate()}
          </span>
        )}
        {!hideGridDateForSpanningEvent && listStartTimes && (
          <span
            className={`text-[0.8rem] font-bold text-beaming-orange ${dateStyle} ${isInListView ? 'hidden' : ''}`}
          >
            {listStartTimes}
          </span>
        )}
        {hasVenueDisplay && (
          <div
            className={`flex gap-2 items-start justify-start w-[80%] my-2 mt-3 ${isInListView ? 'hidden' : ''}`}
          >
            <div className="w-[10%]  ml-[-4px] mr-[1px] mt-[0px]">
              <MdLocationOn className="w-5 h-5 text-beaming-orange-dark" />
            </div>
            <span
              className={`text-[0.8rem] font-semibold text-mist-white ${locationStyle} max-w-[82%]`}
            >
              {venueDisplayLine}
            </span>
          </div>
        )}
        {outsideRegion && !isInListView ? (
          <div className="mb-1">
            <OutsideRegionLabel language={language} />
          </div>
        ) : null}
        {!hasVenueDisplay && <div className="h-[5px]" />}
        {flyerTagChips.length > 0 && (
          // min-w-0 + overflow-hidden: half-width dupe cells used to let
          // long offering chips paint past the orange ring (LAF-205).
          <div
            className={`flex gap-2 items-start justify-start w-full min-w-0 mb-2 ${isInListView ? 'hidden' : ''}`}
          >
            <div className="shrink-0 ml-[-1px] mt-[3px] mr-[-1px]">
              <img
                src="/images/offering.svg"
                className="w-[14px] h-[14px] text-beaming-orange-dark"
                alt=""
              />
            </div>
            <div
              className={`min-w-0 overflow-hidden flex flex-wrap items-center gap-x-1.5 gap-y-1 ${genreOrOfferingStyle}`}
            >
              {flyerTagChips.map((chip, i) => (
                <ListOfferingChip key={`${chip}-${i}`} label={chip} />
              ))}
            </div>
          </div>
        )}
      </div>
      <div className={`flex justify-between items-end gap-2 pt-4 text-xs ${isInListView ? 'hidden' : ''}`}>
        {/* getValue(venue.city)}, {getValue(venue.country)} */}
        <div className={`flex gap-2 items-center justify-start w-[80%]`}>
          {/*<div className="w-[10%]">
            <MdLocationOn className="w-5 h-5 text-beaming-orange-dark" />
          </div>*/}
          {getCityAndCountry() != '..., ...' && (
            <span className={`text-[0.6rem] text-mist-white ${locationStyle}`}>
              {`${getValue(venue.city)}, ${getValue(
                venue.country
              )}`.replace(/^..., |, ...$/g, '')}
            </span>
          )}
        </div>
        {event.price ? (
          <span
            className={`p-1 px-2 rounded-lg flex items-center h-fit bg-gradient-to-r from-beaming-orange-dark to-beaming-orange text-slate-black font-semibold ${priceStyle}`}
          >
            {formatPrice(event.price)}
          </span>
        ) : (
          <> </>
        )}
      </div>
    </div>
    )}
    </>
  );
}

export default EventCard;