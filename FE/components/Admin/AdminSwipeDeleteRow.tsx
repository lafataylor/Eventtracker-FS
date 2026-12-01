import React, { useEffect, useRef, useState } from 'react';
import { RiDeleteBin6Line } from 'react-icons/ri';
import { Event } from '../../interface/objects/simpleObject';
import {
  deleteEvents,
  requestMiddleware,
} from '../../services/lib/admin';
import {
  hideSpinner,
  showSpinner,
} from '../../store/actions/loadingState';
import { SHOW_INFO_OVERLAY } from '../../store/actions/type';
import { useStore } from '../../store/store';
import {
  ADMIN_SWIPE_ACTION_WIDTH,
  adminEventIdsToDelete,
  adminSwipeActionVisible,
  adminSwipeDeleteActionClass,
  adminSwipeForegroundClass,
  adminSwipeForegroundStyle,
  adminSwipeMovedEnough,
  adminSwipeRevealFromDelta,
  adminSwipeRowShellClass,
  adminSwipeShouldSnapOpen,
} from '../../utils/adminEventSwipeDelete';

interface AdminSwipeDeleteRowProps {
  event: Event;
  /** When true (Select mode), swipe is off so checkboxes / scroll stay clean. */
  disabled?: boolean;
  onDeleted: () => void;
  children: React.ReactNode;
}

/**
 * Gmail-style swipe-left on a mobile admin event row.
 * Reveals a red Delete and holds; tap Delete deletes immediately
 * (no ActionDialog — swipe + Delete is the confirm). Series expanded.
 * 2026-11-30 LAF-117: drop second confirm after the red Delete press.
 * 2026-11-30 LAF-118: reset translateX on delete / unmount / event recycle
 * so the red Delete never ghosts while scrolling.
 */
const AdminSwipeDeleteRow = ({
  event,
  disabled = false,
  onDeleted,
  children,
}: AdminSwipeDeleteRowProps) => {
  const [, dispatch] = useStore();
  const [revealed, setRevealed] = useState(0);
  const revealedRef = useRef(0);
  const startXRef = useRef(0);
  const startYRef = useRef(0);
  const openAtStartRef = useRef(0);
  const swipingRef = useRef(false);
  const movedRef = useRef(false);

  const setReveal = (value: number) => {
    revealedRef.current = value;
    setRevealed(value);
  };

  const resetReveal = () => {
    swipingRef.current = false;
    movedRef.current = false;
    openAtStartRef.current = 0;
    setReveal(0);
  };

  // Recycle: new event id in this slot must start closed (no stale translateX).
  useEffect(() => {
    resetReveal();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only on id change
  }, [event.id]);

  // Unmount: clear transform state so no compositor layer outlives the row.
  useEffect(() => {
    return () => {
      revealedRef.current = 0;
    };
  }, []);

  // Select mode / disable: close any open reveal.
  useEffect(() => {
    if (disabled) resetReveal();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [disabled]);

  const runDelete = async () => {
    // Close immediately so the red layer is gone before scroll / refetch.
    resetReveal();
    const ids = adminEventIdsToDelete(event);
    showSpinner()(dispatch);
    if (!(await requestMiddleware(dispatch))) {
      hideSpinner()(dispatch);
      return;
    }
    try {
      await deleteEvents({ events: ids });
      onDeleted();
    } catch (error) {
      dispatch({
        type: SHOW_INFO_OVERLAY,
        payload: {
          message: 'Could not delete the event. Please try again.',
          isError: true,
        },
      });
    } finally {
      hideSpinner()(dispatch);
    }
  };

  const onTouchStart = (e: React.TouchEvent) => {
    if (disabled) return;
    const t = e.touches[0];
    startXRef.current = t.clientX;
    startYRef.current = t.clientY;
    openAtStartRef.current = revealedRef.current;
    swipingRef.current = true;
    movedRef.current = false;
  };

  const onTouchMove = (e: React.TouchEvent) => {
    if (disabled || !swipingRef.current) return;
    const t = e.touches[0];
    if (
      adminSwipeMovedEnough(
        startXRef.current,
        startYRef.current,
        t.clientX,
        t.clientY
      )
    ) {
      movedRef.current = true;
    }
    // Only track horizontal once we know it is a swipe (not a scroll).
    if (!movedRef.current) return;
    const next = adminSwipeRevealFromDelta(
      startXRef.current,
      t.clientX,
      openAtStartRef.current
    );
    setReveal(next);
  };

  const onTouchEnd = () => {
    if (disabled || !swipingRef.current) return;
    swipingRef.current = false;
    if (!movedRef.current) return;
    const next = adminSwipeShouldSnapOpen(revealedRef.current)
      ? ADMIN_SWIPE_ACTION_WIDTH
      : 0;
    setReveal(next);
  };

  const onClickCapture = (e: React.MouseEvent | React.TouchEvent) => {
    // After a swipe, the synthetic click would open event details — block it.
    if (movedRef.current || revealedRef.current > 0) {
      e.preventDefault();
      e.stopPropagation();
      movedRef.current = false;
      if (revealedRef.current > 0 && !(e.target as HTMLElement).closest(
        '[data-admin-swipe-delete]'
      )) {
        setReveal(0);
      }
    }
  };

  const showAction = adminSwipeActionVisible(revealed);

  return (
    <div className={adminSwipeRowShellClass()}>
      {showAction ? (
        <button
          type="button"
          data-admin-swipe-delete
          className={adminSwipeDeleteActionClass()}
          style={{ width: ADMIN_SWIPE_ACTION_WIDTH }}
          aria-label="Delete event"
          onClick={(e) => {
            e.preventDefault();
            e.stopPropagation();
            runDelete();
          }}
        >
          <span className="flex flex-col items-center gap-1 px-2">
            <RiDeleteBin6Line className="w-5 h-5" />
            Delete
          </span>
        </button>
      ) : null}
      <div
        className={adminSwipeForegroundClass(revealed)}
        style={adminSwipeForegroundStyle(revealed)}
        onTouchStart={onTouchStart}
        onTouchMove={onTouchMove}
        onTouchEnd={onTouchEnd}
        onClickCapture={onClickCapture}
      >
        {children}
      </div>
    </div>
  );
};

export default AdminSwipeDeleteRow;
