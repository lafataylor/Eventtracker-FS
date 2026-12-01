import React, { useEffect, useMemo, useRef, useState } from 'react';
import { FiCheck, FiChevronDown, FiMapPin, FiSearch } from 'react-icons/fi';
import {
  AdminEventsCityOption,
  filterAdminEventsCityOptions,
} from '../../utils/adminEventsCity';
import { mobileSafeInputTextClass } from '../../utils/mobileSafeInputText';

interface AdminEventsCitySelectProps {
  options: AdminEventsCityOption[];
  value: string;
  onChange: (city: string) => void;
  /** Select / Done control rendered beside the closed trigger. */
  selectControl?: React.ReactNode;
}

/**
 * Sticky orange city dropdown for Manage Events (LAF-124).
 * Closed: city name + event count (and optional Select). Open: searchable
 * list of All cities + four metros with counts — same shape as Manage
 * Accounts, orange chrome to match the old accordion header.
 */
const AdminEventsCitySelect = ({
  options,
  value,
  onChange,
  selectControl,
}: AdminEventsCitySelectProps) => {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const rootRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const selected =
    options.find((o) => o.value === value) || options[0] || {
      value,
      label: value,
      count: 0,
    };

  const visible = useMemo(
    () => filterAdminEventsCityOptions(options, query),
    [options, query]
  );

  useEffect(() => {
    if (!open) {
      setQuery('');
      return;
    }
    const onDoc = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDoc);
    // Focus search when the menu opens so typing filters cities immediately.
    const t = window.setTimeout(() => searchRef.current?.focus(), 0);
    return () => {
      document.removeEventListener('mousedown', onDoc);
      window.clearTimeout(t);
    };
  }, [open]);

  return (
    <div
      ref={rootRef}
      className={
        'sticky top-[120px] md:top-0 z-[34] -mx-3 md:mx-0 px-3 md:px-0 ' +
        'bg-midnight/95 md:bg-transparent backdrop-blur-sm md:backdrop-blur-none ' +
        'py-2 mb-2'
      }
    >
      <div className="flex items-center gap-2">
        <div className="relative min-w-0 flex-1 z-[5]">
          <button
            type="button"
            aria-haspopup="listbox"
            aria-expanded={open}
            onClick={(e) => {
              e.stopPropagation();
              setOpen((v) => !v);
            }}
            className={
              'w-full flex items-center gap-2.5 rounded-xl bg-beaming-orange ' +
              'px-3.5 py-3 text-left border border-beaming-orange-dark ' +
              'hover:brightness-95'
            }
          >
            <FiMapPin className="w-4 h-4 text-midnight shrink-0" />
            <span className="text-midnight font-semibold truncate min-w-0 flex-1">
              <span>{selected.label}</span>
              <span className="font-medium opacity-80 ml-2">
                {selected.count} event{selected.count === 1 ? '' : 's'}
              </span>
            </span>
            <FiChevronDown
              className={
                'w-4 h-4 text-midnight shrink-0 transition-transform ' +
                (open ? 'rotate-180' : '')
              }
            />
          </button>

          {open ? (
            <div
              className={
                'absolute left-0 right-0 mt-2 rounded-xl bg-slate-black ' +
                'border border-stone-gray/40 shadow-[0_12px_40px_rgba(0,0,0,0.45)] ' +
                'overflow-hidden'
              }
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-center gap-2 px-3 py-2 border-b border-stone-gray/30">
                <FiSearch className="w-4 h-4 text-stone-gray shrink-0" />
                <input
                  ref={searchRef}
                  type="search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search cities"
                  aria-label="Search cities"
                  className={
                    'min-w-0 flex-1 bg-transparent outline-none border-0 ' +
                    'text-off-white placeholder:text-stone-gray ' +
                    mobileSafeInputTextClass()
                  }
                />
              </div>
              <ul role="listbox" className="max-h-72 overflow-y-auto py-1">
                {visible.length === 0 ? (
                  <li className="px-3.5 py-3 text-sm text-stone-gray">
                    No cities match
                  </li>
                ) : (
                  visible.map((opt) => {
                    const isSelected = opt.value === value;
                    return (
                      <li
                        key={opt.value}
                        role="option"
                        aria-selected={isSelected}
                      >
                        <button
                          type="button"
                          onClick={() => {
                            onChange(opt.value);
                            setOpen(false);
                          }}
                          className={
                            'w-full flex items-center gap-3 px-3.5 py-2.5 text-left text-sm ' +
                            (isSelected
                              ? 'bg-beaming-orange/15 text-beaming-orange'
                              : 'text-off-white hover:bg-midnight')
                          }
                        >
                          <span className="min-w-0 flex-1 truncate font-medium">
                            {opt.label}
                          </span>
                          <span
                            className={
                              'tabular-nums shrink-0 ' +
                              (isSelected
                                ? 'text-beaming-orange'
                                : 'text-stone-gray')
                            }
                          >
                            {opt.count}
                          </span>
                          {isSelected ? (
                            <FiCheck className="w-4 h-4 text-beaming-orange shrink-0" />
                          ) : (
                            <span className="w-4 shrink-0" aria-hidden />
                          )}
                        </button>
                      </li>
                    );
                  })
                )}
              </ul>
            </div>
          ) : null}
        </div>
        {selectControl ? (
          <div className="shrink-0">{selectControl}</div>
        ) : null}
      </div>
    </div>
  );
};

export default AdminEventsCitySelect;
