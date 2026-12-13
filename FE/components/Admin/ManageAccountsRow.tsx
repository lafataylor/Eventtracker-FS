import React, { useEffect, useRef, useState } from 'react';
import { BsThreeDotsVertical } from 'react-icons/bs';
import { Account } from '../../interface/objects/simpleObject';
import {
  formatLastRunLabel,
  trackFeedOn,
  trackStoriesOn,
} from '../../utils/manageAccountsUi';
import {
  requestMiddleware,
  updateAdminAccount,
} from '../../services/lib/admin';
import { useStore } from '../../store/store';

interface ManageAccountsRowProps {
  account: Account;
  isLast: boolean;
  onTrackFlagsChange?: (
    accountId: number,
    patch: {
      track_feed?: boolean | null;
      track_stories?: boolean | null;
    }
  ) => void;
  onEditDetails: (account: Account) => void;
  onRequestDelete: (account: Account) => void;
}

function TrackToggle({
  checked,
  disabled,
  onChange,
  label,
}: {
  checked: boolean;
  disabled?: boolean;
  onChange: (next: boolean) => void;
  label: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={
        'relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors ' +
        (checked ? 'bg-beaming-orange' : 'bg-stone-gray/50') +
        (disabled ? ' opacity-50 cursor-not-allowed' : ' cursor-pointer')
      }
    >
      <span
        className={
          'inline-block h-5 w-5 rounded-full bg-off-white shadow transition-transform ' +
          (checked ? 'translate-x-[22px]' : 'translate-x-[2px]')
        }
      />
    </button>
  );
}

const ManageAccountsRow = ({
  account,
  isLast,
  onTrackFlagsChange,
  onEditDetails,
  onRequestDelete,
}: ManageAccountsRowProps) => {
  const [, dispatch] = useStore();
  const [saving, setSaving] = useState<'feed' | 'stories' | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  const feedChecked = trackFeedOn(account);
  const storiesChecked = trackStoriesOn(account);
  const handle = account.user || '';

  useEffect(() => {
    if (!menuOpen) return;
    const onDoc = (e: MouseEvent) => {
      if (!menuRef.current?.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, [menuOpen]);

  const toggleFlag = async (
    field: 'track_feed' | 'track_stories',
    next: boolean
  ) => {
    if (saving) return;
    setSaving(field === 'track_feed' ? 'feed' : 'stories');
    const previous = {
      track_feed: account.track_feed,
      track_stories: account.track_stories,
    };
    onTrackFlagsChange?.(account.id, { [field]: next });
    try {
      if (!(await requestMiddleware(dispatch))) {
        onTrackFlagsChange?.(account.id, previous);
        return;
      }
      await updateAdminAccount({ id: account.id, [field]: next });
    } catch {
      onTrackFlagsChange?.(account.id, previous);
    } finally {
      setSaving(null);
    }
  };

  const pauseTracking = async () => {
    setMenuOpen(false);
    if (!feedChecked && !storiesChecked) return;
    const previous = {
      track_feed: account.track_feed,
      track_stories: account.track_stories,
    };
    onTrackFlagsChange?.(account.id, {
      track_feed: false,
      track_stories: false,
    });
    try {
      if (!(await requestMiddleware(dispatch))) {
        onTrackFlagsChange?.(account.id, previous);
        return;
      }
      await updateAdminAccount({
        id: account.id,
        track_feed: false,
        track_stories: false,
      });
    } catch {
      onTrackFlagsChange?.(account.id, previous);
    }
  };

  return (
    <div
      className={
        'flex items-center gap-2 px-1 py-3 ' +
        (isLast ? '' : 'border-b border-slate-black/80')
      }
    >
      <div className="min-w-0 flex-1">
        <div className="text-off-white font-semibold truncate">
          @{handle}
        </div>
        <div className="text-xs text-stone-gray mt-0.5">
          {formatLastRunLabel(account.last_run)}
        </div>
      </div>

      <div className="w-14 sm:w-16 flex justify-center shrink-0">
        <TrackToggle
          label="Feed"
          checked={feedChecked}
          disabled={saving !== null}
          onChange={(next) => toggleFlag('track_feed', next)}
        />
      </div>
      <div className="w-14 sm:w-16 flex justify-center shrink-0">
        <TrackToggle
          label="Stories"
          checked={storiesChecked}
          disabled={saving !== null}
          onChange={(next) => toggleFlag('track_stories', next)}
        />
      </div>

      <div ref={menuRef} className="relative w-8 shrink-0 flex justify-end">
        <button
          type="button"
          aria-label="Account actions"
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((v) => !v)}
          className="p-1.5 rounded-lg text-stone-gray hover:text-off-white hover:bg-slate-black"
        >
          <BsThreeDotsVertical className="w-4 h-4" />
        </button>
        {menuOpen ? (
          <div
            role="menu"
            className="absolute right-0 top-full mt-1 w-52 rounded-xl bg-slate-black border border-stone-gray/40 shadow-[0_12px_40px_rgba(0,0,0,0.45)] py-1 z-[6]"
          >
            <a
              role="menuitem"
              href={
                handle
                  ? `https://www.instagram.com/${encodeURIComponent(handle)}/`
                  : '#'
              }
              target="_blank"
              rel="noopener noreferrer"
              className="block px-3.5 py-2.5 text-sm text-off-white hover:bg-midnight"
              onClick={() => setMenuOpen(false)}
            >
              View on Instagram
            </a>
            <button
              type="button"
              role="menuitem"
              className="w-full text-left px-3.5 py-2.5 text-sm text-off-white hover:bg-midnight"
              onClick={() => {
                setMenuOpen(false);
                onEditDetails(account);
              }}
            >
              Edit details
            </button>
            <button
              type="button"
              role="menuitem"
              className="w-full text-left px-3.5 py-2.5 text-sm text-off-white hover:bg-midnight disabled:opacity-40"
              disabled={!feedChecked && !storiesChecked}
              onClick={pauseTracking}
            >
              Pause tracking
            </button>
            <button
              type="button"
              role="menuitem"
              className="w-full text-left px-3.5 py-2.5 text-sm text-red-400 hover:bg-midnight"
              onClick={() => {
                setMenuOpen(false);
                onRequestDelete(account);
              }}
            >
              Delete account…
            </button>
          </div>
        ) : null}
      </div>
    </div>
  );
};

export default ManageAccountsRow;
