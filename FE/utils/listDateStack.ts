// Shared stacked-date parts for list cards. Desktop uses weekday + monthDay;
// mobile list uses weekday, padded day, and month. 2026-11-15.
//
// When start and end fall on different calendar days, the same three slots
// carry an en-dash span (SAT–SUN / 28–29 / NOV) so multi-day cards keep a
// date under Today instead of blanking. Owner mock 2026-11-29 / LAF-80.
//
// Callers that know about after-hours nights should pass the effective end
// from effectiveEndDateInput (eventDateSpan) so Late/+1 day collapses to a
// single-day stack (LAF-83). This helper stays a pure calendar compare.

const EN_DASH = '\u2013';

function blankParts() {
  return { weekday: '', monthDay: '', day: '', month: '' };
}

function shortWeekday(date: Date) {
  return date.toLocaleDateString('en-US', { weekday: 'short' }).toUpperCase();
}

function shortMonth(date: Date) {
  return date.toLocaleDateString('en-US', { month: 'short' }).toUpperCase();
}

function paddedDay(date: Date) {
  return String(date.getDate()).padStart(2, '0');
}

function sameCalendarDay(a: Date, b: Date) {
  return (
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate()
  );
}

export function listDateStack(
  startDate: string | null | undefined,
  endDate?: string | null | undefined
) {
  if (!startDate) {
    return blankParts();
  }
  const start = new Date(startDate);
  if (Number.isNaN(start.getTime())) {
    return blankParts();
  }

  const endCandidate = endDate != null ? String(endDate).trim() : '';
  const end = endCandidate ? new Date(endCandidate) : null;
  const hasLaterEnd =
    end != null &&
    !Number.isNaN(end.getTime()) &&
    end > start &&
    !sameCalendarDay(start, end);

  if (!hasLaterEnd) {
    return {
      weekday: shortWeekday(start),
      monthDay: start
        .toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
        .toUpperCase(),
      day: paddedDay(start),
      month: shortMonth(start),
    };
  }

  const endDateObj = end as Date;
  const startMonth = shortMonth(start);
  const endMonth = shortMonth(endDateObj);
  const sameMonth = startMonth === endMonth;

  return {
    weekday: `${shortWeekday(start)}${EN_DASH}${shortWeekday(endDateObj)}`,
    monthDay: sameMonth
      ? `${startMonth} ${start.getDate()}${EN_DASH}${endDateObj.getDate()}`
      : `${startMonth} ${start.getDate()}${EN_DASH}${endMonth} ${endDateObj.getDate()}`,
    day: `${paddedDay(start)}${EN_DASH}${paddedDay(endDateObj)}`,
    month: sameMonth ? startMonth : `${startMonth}${EN_DASH}${endMonth}`,
  };
}
