import React, { useRef, useState } from 'react';
import { RiDeleteBin6Line } from 'react-icons/ri';
import { Event } from '../../interface/objects/simpleObject';
import {
  deleteEvents,
  requestMiddleware,
} from '../../services/lib/admin';
import {
  hideActionDialog,
  showActionDialog,
} from '../../store/actions/actionDialog';
import {
  hideSpinner,
  showSpinner,
} from '../../store/actions/loadingState';
import { SHOW_INFO_OVERLAY } from '../../store/actions/type';
import { useStore } from '../../store/store';
import {
  ADMIN_SWIPE_ACTION_WIDTH,
  adminDeleteConfirmCopy,
  adminEventIdsToDelete,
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
 * Reveals a red Delete; tap (or release past snap) opens Confirm Delete,
 * then calls the existing admin/event/ DELETE (series expanded).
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

  const runDelete = async () => {
    const ids = adminEventIdsToDelete(event);
    showSpinner()(dispatch);
    if (!(await requestMiddleware(dispatch))) {
      hideSpinner()(dispatch);
      return;
    }
    try {
      await deleteEvents({ events: ids });
      setReveal(0);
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

  const askConfirmDelete = () => {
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
            setReveal(0);
          },
        },
        {
          type: 'delete',
          label: 'Delete',
          onClick: () => {
            hideActionDialog()(dispatch);
            runDelete();
          },
        },
      ],
    })(dispatch);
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

  return (
    <div className={adminSwipeRowShellClass()}>
      <button
        type="button"
        data-admin-swipe-delete
        className={adminSwipeDeleteActionClass()}
        style={{ width: ADMIN_SWIPE_ACTION_WIDTH }}
        aria-label="Delete event"
        onClick={(e) => {
          e.preventDefault();
          e.stopPropagation();
          askConfirmDelete();
        }}
      >
        <span className="flex flex-col items-center gap-1 px-2">
          <RiDeleteBin6Line className="w-5 h-5" />
          Delete
        </span>
      </button>
      <div
        className={adminSwipeForegroundClass()}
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
