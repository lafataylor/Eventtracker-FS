import React, { useEffect, useMemo, useState, useRef } from 'react';
import { Event } from '../../interface/objects/simpleObject';
import {
  addToDeletedStack,
  setSelectedEvents,
} from '../../store/actions/selections';
import { useStore } from '../../store/store';
import { Constants } from '../../utils/constants';
import EventsListItem from './EventsListItem';
import AdminSwipeDeleteRow from './AdminSwipeDeleteRow';
import EventCard from '../Dashboard/EventCard';
import {
  columnNameToProperty,
  sortNameToColumnName,
  columnNameToSortOption,
  convertTo24Hr,
  getValueFromColumnName,
  matchSortNameToColumnName,
} from '../../utils/utils';
import {
  requestMiddleware,
  deleteAdminAccounts,
  deleteEvents,
} from '../../services/lib/admin';
import { FaChevronDown, FaArrowDown, FaArrowUp } from 'react-icons/fa';
import { FaBan } from 'react-icons/fa';
import { Option } from '../../interface/filterInterface';
import {
  adminEventsDenseSelectBtnClass,
  adminEventsSectionBodyClass,
  adminEventsSectionHeaderClass,
} from '../../utils/adminEventsDense';

interface EventsSectionProps {
  title: string;
  subTitle?: string;
  events: Event[];
  defaultIsExpanded?: boolean;
  /**
   * Controlled expand for the Manage Events city accordion (LAF-121):
   * parent keeps exactly one city open and only passes that city's events.
   */
  expanded?: boolean;
  onExpandedChange?: (expanded: boolean) => void;
  isAlt: boolean;
  onClick: Function;
  setSelectedColumn: Function;
  selectedColumn: string;
  sortOrder: string;
  setSortBy: Function;
  setSortOrder: Function;
  onEventUpdate: Function;
  /**
   * Phone swipe Delete (LAF-251, 2026-12-12): splice the row in place.
   * Desktop cell edits still use onEventUpdate to reload the inbox.
   */
  onSwipeDeleted?: (event: Event) => void;
  sortBy: Option;
  /** Phone Select mode — checkboxes beside public list rows. */
  selectionMode?: boolean;
  /**
   * When set, render Select/Done beside the section title on mobile
   * (dense Events chrome, 2026-11-27) instead of a separate toolbar row.
   */
  onSelectionModeToggle?: () => void;
  /**
   * Manage Events city dropdown (LAF-124): always-open flat list — no
   * accordion chrome; Select lives beside the sticky city control instead.
   */
  flatList?: boolean;
}

const EventsSection = ({
  title,
  subTitle,
  events,
  defaultIsExpanded,
  expanded,
  onExpandedChange,
  isAlt,
  onClick,
  setSelectedColumn,
  selectedColumn,
  sortOrder,
  sortBy,
  setSortOrder,
  setSortBy,
  onEventUpdate,
  onSwipeDeleted,
  selectionMode = false,
  onSelectionModeToggle,
  flatList = false,
}: EventsSectionProps) => {
  const [uncontrolledExpanded, setUncontrolledExpanded] = useState(false);
  const isControlled = expanded !== undefined;
  const isExpanded = flatList
    ? true
    : isControlled
      ? Boolean(expanded)
      : uncontrolledExpanded;
  const [state, dispatch] = useStore();
  const { selections, hiddenColumns } = state;

  const expandedContainerRef = useRef(null);

  useEffect(() => {
    if (isControlled) return;
    if (defaultIsExpanded) {
      setTimeout(() => {
        setUncontrolledExpanded(defaultIsExpanded);
      }, 0);
    }
  }, []);

  const setExpanded = (next: boolean) => {
    if (isControlled) {
      onExpandedChange?.(next);
    } else {
      setUncontrolledExpanded(next);
    }
  };

  const onSelectOrDeselectAllClickedHandler = (isChecked: boolean) => {
    let updatedSelected: Object = { ...selections.events };

    for (let i = 0; i < events.length; i++) {
      if (isChecked) {
        (updatedSelected as any)[events[i].id] = true;
      } else {
        delete (updatedSelected as any)[events[i].id];
      }
    }

    setSelectedEvents(updatedSelected)(dispatch);
  };

  const onSelectOrDeselectHandler = (isChecked: boolean, id: number) => {
    const updatedSelected = { ...selections.events };

    if (isChecked) {
      updatedSelected[id] = isChecked;
    } else {
      delete updatedSelected[id];
    }
    setSelectedEvents(updatedSelected)(dispatch);
  };

  const handleColumnSelect = (column: string, sortOrderValue: string) => {
    const sortOptionValue = columnNameToSortOption(column, sortOrderValue);
    const sortOption = Constants.eventsSortingOptions.find(
      (option) => option.value === sortOptionValue.toString()
    );
    setSortBy(sortOption);
  };

  const handleColumnClick = (column: string) => {
    if (selectedColumn === column) {
      if (sortOrder === 'asc') {
        setSortOrder('desc');
        handleColumnSelect(column, 'desc');
      } else {
        setSortOrder('asc');
        handleColumnSelect(column, 'asc');
      }
    } else {
      setSelectedColumn(column);
      setSortOrder('asc');
      handleColumnSelect(column, 'asc');
    }
  };

  const handleUnpinColumn = (e: React.MouseEvent, column: string) => {
    e.stopPropagation();
    setSelectedColumn('');
    setSortOrder('');
    // setSortBy({ value: '', label: 'None' });
  };

  const columns = useMemo(() => {
    const originalColumns = [...Constants.eventsTableColumns];

    // if (selectedColumn !== '') {
    //   const pinnedColumnIndex = originalColumns.indexOf(selectedColumn);
    //   if (pinnedColumnIndex !== -1) {
    //     originalColumns.splice(pinnedColumnIndex, 1);
    //     return [selectedColumn, ...originalColumns];
    //   }
    // }

    return originalColumns;
  }, [selectedColumn]);

  const sortedEvents = useMemo(() => {
    const allEvents = [...events];
    if (selectedColumn !== '' && selectedColumn !== 'Thumbnail') {
      allEvents.sort((a, b) => {
        const valA = getValueFromColumnName(a, selectedColumn);
        const valB = getValueFromColumnName(b, selectedColumn);

        const isDateColumn = ['Start Date', 'End Date', 'Date'].includes(
          selectedColumn
        );
        const isTimeColumn = ['Start Time', 'End Time', 'Time'].includes(
          selectedColumn
        );
        const isPriceColumn = selectedColumn === 'Ticket Price';
        let valueA: any = valA;
        let valueB: any = valB;

        if (isDateColumn) {
          valueA = valA ? new Date(valA) : new Date(0);
          valueB = valB ? new Date(valB) : new Date(0);
        } else if (isTimeColumn) {
          valueA = valA
            ? new Date(`1970-01-01T${convertTo24Hr(valA)}`)
            : new Date(0);
          valueB = valB
            ? new Date(`1970-01-01T${convertTo24Hr(valB)}`)
            : new Date(0);
        } else if (isPriceColumn) {
          valueA = parseFloat((valA ?? '').replace(/[^0-9.-]+/g, '')) || 0;
          valueB = parseFloat((valB ?? '').replace(/[^0-9.-]+/g, '')) || 0;
        } else {
          valueA = valA ? valA.toString().toLowerCase() : '';
          valueB = valB ? valB.toString().toLowerCase() : '';
        }

        if (sortOrder === 'asc') {
          return valueA < valueB ? -1 : valueA > valueB ? 1 : 0;
        } else {
          return valueA > valueB ? -1 : valueA < valueB ? 1 : 0;
        }
      });
    }

    return allEvents;
  }, [events, selectedColumn, sortOrder]);

  const deleteItemsInStack = async () => {
    if ('items' in selections.events) {
      const stackItems = { ...selections.events.items };
      const data = Object.keys(stackItems);

      if (await requestMiddleware(dispatch)) {
        (selections.events.type === 'account'
          ? deleteAdminAccounts({ accounts: data })
          : deleteEvents({ events: data })
        )
          .then(() => {
            addToDeletedStack(stackItems)(dispatch);
            onEventUpdate();
          })
          .catch((error) => {
            //console.log(error);
          });
      }
    }
  };

  return (
    <div className={adminEventsSectionBodyClass(Boolean(isExpanded))}>
      {!flatList ? (
        <div
          onClick={() => {
            deleteItemsInStack();
            setExpanded(!isExpanded);
            onClick();
          }}
          className={adminEventsSectionHeaderClass()}
        >
          {/* Desktop accordion join fill — hide on phone so it does not bleed
              under the list (owner 2026-11-27 orange bar / clip follow-up). */}
          {isExpanded && (
            <div className="hidden md:block absolute bottom-0 left-0 bg-beaming-orange z-[-10] w-[100%] text-beaming-orange">
              ...
            </div>
          )}
          <FaChevronDown
            className="w-4 pt-[2px] mt-2 h-3 text-black transition-transform duration-200"
            style={{
              transform: isExpanded ? 'rotate(180deg)' : '',
            }}
          />
          <div className="min-w-0 flex-1 flex items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="font-semibold text-black select-none">{title}</div>
              {isExpanded && subTitle && (
                <div className="text-sm select-none text-black">{subTitle}</div>
              )}
            </div>
            {onSelectionModeToggle ? (
              <button
                type="button"
                className={adminEventsDenseSelectBtnClass()}
                onClick={(e) => {
                  e.stopPropagation();
                  onSelectionModeToggle();
                }}
              >
                {selectionMode ? 'Done' : 'Select'}
              </button>
            ) : null}
          </div>
        </div>
      ) : null}
      {isExpanded ? (
        <div
          ref={expandedContainerRef}
          className="flex gap-6 flex-wrap -mt-2 pt-2 rounded-b-xl relative z-1"
        >
          <div
            className={
              'hidden md:block absolute top-0 left-0 w-full h-full opacity-10 ' +
              (isAlt ? 'bg-beaming-orange' : 'bg-beaming-orange')
            }
          ></div>

          {/* Mobile: reuse public site list rows (thumb, title, place, date).
              Owner 2026-11-20 — not the custom mock as primary UI.
              2026-11-27: no nested max-height scroll — the Events page scroll
              body owns scroll so header+toolbar can hide/reveal together. */}
          <div className="md:hidden w-full z-[2] flex flex-col gap-2 pt-2">
            {selectionMode && sortedEvents.length > 0 ? (
              <div className="flex items-center gap-3 px-1 py-2">
                <label className="custom_checkbox relative shrink-0">
                  <input
                    type="checkbox"
                    checked={sortedEvents.every(
                      (event) => event.id in selections.events
                    )}
                    onChange={(e) => {
                      deleteItemsInStack();
                      onSelectOrDeselectAllClickedHandler(e.target.checked);
                    }}
                  />
                  <span className="custom_checkbox_mark"></span>
                </label>
                <span className="text-sm text-stone-gray font-medium">
                  Select all in this group
                </span>
              </div>
            ) : null}
            {sortedEvents.length === 0 ? (
              <div className="text-center text-stone-gray py-8">
                No events found...
              </div>
            ) : (
              sortedEvents.map((event) => (
                <div
                  key={`event_mobile_${event.id}`}
                  className="flex items-stretch gap-2"
                >
                  {selectionMode ? (
                    <label
                      className="custom_checkbox relative shrink-0 self-center pl-1"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <input
                        type="checkbox"
                        checked={event.id in selections.events}
                        onChange={(e) => {
                          deleteItemsInStack();
                          onSelectOrDeselectHandler(
                            e.target.checked,
                            event.id
                          );
                        }}
                      />
                      <span className="custom_checkbox_mark"></span>
                    </label>
                  ) : null}
                  <div className="min-w-0 flex-1 relative">
                    {/* 2026-11-30 LAF-114: Gmail-style swipe-left Delete on
                        phone rows; Select mode disables swipe. */}
                    <AdminSwipeDeleteRow
                      key={`swipe_${event.id}`}
                      event={event}
                      disabled={selectionMode}
                      onDeleted={() => {
                        // Keep the loaded window and scroll (LAF-251).
                        if (onSwipeDeleted) {
                          onSwipeDeleted(event);
                          return;
                        }
                        onEventUpdate();
                      }}
                    >
                      <EventCard
                        event={event}
                        isInListView={true}
                        hideFavorite={true}
                        isFavorite={false}
                        disabled={false}
                      />
                      {event.series_ids && event.series_ids.length > 1 ? (
                        <span className="absolute left-3 bottom-2 z-[2] text-[10px] px-1.5 py-[1px] rounded bg-midnight/80 text-mist-white pointer-events-none">
                          {event.series_ids.length} dates
                        </span>
                      ) : null}
                    </AdminSwipeDeleteRow>
                  </div>
                </div>
              ))
            )}
          </div>

          {/* Desktop table — unchanged */}
          <div className="hidden md:flex flex-col scroll-margin overflow-auto max-h-[calc(100vh-17rem)] rounded-b-xl w-full z-[2]">
            <div className="w-fit sticky z-10 top-0 flex text-midnight font-semibold border-b-2 border-b-beaming-orange">
              <td className="w-[50px] border-r-[1px] border-slate-black text-beaming-orange font-semibold flex justify-center align-middle p-3 whitespace-nowrap bg-beaming-orange-dark">
                <label className="custom_checkbox relative">
                  <input
                    type="checkbox"
                    onChange={(e) => {
                      deleteItemsInStack();
                      onSelectOrDeselectAllClickedHandler(e.target.checked);
                    }}
                  />
                  <span className="custom_checkbox_mark"></span>
                </label>
              </td>
              {columns.map((column, index) => (
                <td
                  key={`column_heading_${index}`}
                  className={
                    'border-r-[1px] min-w-[200px] border-slate-black font-semibold flex items-center justify-center align-middle p-3 whitespace-nowrap bg-beaming-orange-dark select-none hover:cursor-pointer hover:filter hover:brightness-90 ' +
                    ((column as string) in hiddenColumns.columns
                      ? 'hidden '
                      : '') +
                    // (index === 0 && selectedColumn !== ''
                    //   ? '!bg-beaming-orange'
                    //   : '') +
                    ((column as string) === 'Address' ? 'w-[400px]' : '')
                  }
                  onClick={() => {
                    deleteItemsInStack();
                    if (column !== 'Thumbnail') {
                      handleColumnClick(column as string);
                    }
                  }}
                >
                  {column}
                  {selectedColumn === column && (
                    <span className="">
                      {/* <FaBan
                        className="inline ml-4"
                        onClick={(e) => handleUnpinColumn(e, column)}
                      /> */}

                      {selectedColumn != 'Thumbnail' ? (
                        sortOrder === 'asc' ? (
                          <FaArrowUp className="inline ml-1" />
                        ) : (
                          <FaArrowDown className="inline ml-1" />
                        )
                      ) : null}
                    </span>
                  )}
                </td>
              ))}
            </div>
            <tbody>
              {events.length === 0 ? null : (
                <>
                  {sortedEvents.map((event, index) => (
                    <EventsListItem
                      key={`event_row_${index}_${event.id}`}
                      event={event}
                      isSelected={event.id in selections.events}
                      setSelected={(isChecked: boolean) => {
                        deleteItemsInStack();
                        onSelectOrDeselectHandler(isChecked, event.id);
                      }}
                      isLast={events.length - 1 === index}
                      columns={columns}
                      isHighlighted={false}
                      onUpdate={onEventUpdate}
                    />
                  ))}
                </>
              )}
            </tbody>
          </div>
        </div>
      ) : null}
    </div>
  );
};

export default EventsSection;
