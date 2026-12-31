// Overnight Today: two day-header sections — "Earlier tonight" (prior calendar
// day still showing) above the weekday name (e.g. Saturday). Same EventsSection
// chrome for both titles (owner 2026-12 / LAF-177). Outside the overnight
// window this is a single Today / Hoy section as before.
import React from 'react';
import EventsSection from './EventsSection';
import { Event } from '../../interface/objects/simpleObject';
import { ViewMode } from '../../utils/viewMode';
import {
  SITE_WEEKDAY_NAMES,
  getSiteCalendarParts,
  siteCalendarDate,
  siteWeekdaySubtitle,
} from '../../utils/siteTime';
import {
  earlierTonightTitle,
  isOvernightWindowHour,
  splitOvernightTodayEvents,
} from '../../utils/overnightListSplit';

type HighlightedFields = {
  isNameActive: boolean;
  isDateActive: boolean;
  isPriceActive: boolean;
  isLocationActive: boolean;
};

export type TodayEventsSectionsProps = {
  /** "Today" or "Hoy" when not splitting overnight. */
  todayTitle: string;
  events: Event[] | null;
  isAlt: boolean;
  highlightedFields?: HighlightedFields;
  onClick: Function;
  isLoading?: boolean;
  viewMode?: ViewMode;
  locationName?: string;
  language?: string;
  searchQuery?: string;
  isShareable?: boolean;
  isInListView?: boolean;
  /** City IANA zone. Empty → Pacific storage clock. */
  timeZone?: string | null;
};

const TodayEventsSections: React.FC<TodayEventsSectionsProps> = ({
  todayTitle,
  events,
  isAlt,
  highlightedFields,
  onClick,
  isLoading,
  viewMode,
  locationName,
  language,
  searchQuery,
  isShareable,
  isInListView,
  timeZone,
}) => {
  const siteNow = getSiteCalendarParts(new Date(), timeZone);
  const today = siteCalendarDate(new Date(), timeZone);
  const todayMidnight = today.getTime();
  const weekdayName = SITE_WEEKDAY_NAMES[siteNow.dayOfWeek];
  const todaySubTitle =
    language === 'es'
      ? `(${weekdayName})`
      : siteWeekdaySubtitle(siteNow.dayOfWeek);

  const overnight = isOvernightWindowHour(siteNow.hour);
  const list = events ?? [];
  const { earlierTonight, calendarDay } = overnight
    ? splitOvernightTodayEvents(list, todayMidnight)
    : { earlierTonight: [] as Event[], calendarDay: list };

  const shared = {
    isAlt,
    defaultIsExpanded: true,
    highlightedFields,
    onClick,
    isLoading,
    viewMode,
    locationName,
    language,
    searchQuery,
    isShareable,
    isInListView,
  };

  if (overnight && earlierTonight.length > 0) {
    const yesterdayMidnight = todayMidnight - 24 * 60 * 60 * 1000;
    return (
      <>
        <EventsSection
          key="earlierTonightEvents"
          title={earlierTonightTitle(language)}
          subTitle=""
          events={earlierTonight}
          sectionDayStartMs={yesterdayMidnight}
          {...shared}
        />
        <EventsSection
          key="todayCalendarEvents"
          title={weekdayName}
          subTitle=""
          events={calendarDay}
          sectionDayStartMs={todayMidnight}
          {...shared}
        />
      </>
    );
  }

  return (
    <EventsSection
      key="todayEvents"
      title={todayTitle}
      subTitle={todaySubTitle}
      events={events}
      sectionDayStartMs={todayMidnight}
      {...shared}
    />
  );
};

export default TodayEventsSections;
