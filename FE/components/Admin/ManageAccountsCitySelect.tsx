import React, { useEffect, useRef, useState } from 'react';
import { FiCheck, FiChevronDown, FiMapPin, FiPlus } from 'react-icons/fi';
import { CityOption, NEW_CITY_OPTION } from '../../utils/manageAccountsUi';

interface ManageAccountsCitySelectProps {
  options: CityOption[];
  value: string;
  onChange: (city: string) => void;
}

/**
 * Compact city filter matching the owner mock: pin + selected city + count,
 * dropdown with All cities and per-city counts, orange selected row.
 * Bottom row: New city… opens the short setup dialog (LAF-141).
 */
const ManageAccountsCitySelect = ({
  options,
  value,
  onChange,
}: ManageAccountsCitySelectProps) => {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  const selected =
    options.find((o) => o.value === value) || options[0] || {
      value,
      label: value,
      count: 0,
    };

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, [open]);

  return (
    <div ref={rootRef} className="relative w-full z-[5]">
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center gap-2.5 rounded-xl bg-slate-black px-3.5 py-3 text-left border border-stone-gray/30 hover:border-beaming-orange/50"
      >
        <FiMapPin className="w-4 h-4 text-beaming-orange shrink-0" />
        <span className="text-off-white font-medium truncate min-w-0 flex-1">
          <span className={open ? 'text-beaming-orange' : ''}>
            {selected.label}
          </span>
          <span className="text-stone-gray font-normal ml-2">
            {selected.count} account{selected.count === 1 ? '' : 's'}
          </span>
        </span>
        <FiChevronDown
          className={
            'w-4 h-4 text-stone-gray shrink-0 transition-transform ' +
            (open ? 'rotate-180 text-beaming-orange' : '')
          }
        />
      </button>

      {open ? (
        <ul
          role="listbox"
          className="absolute left-0 right-0 mt-2 max-h-72 overflow-y-auto rounded-xl bg-slate-black border border-stone-gray/40 shadow-[0_12px_40px_rgba(0,0,0,0.45)] py-1"
        >
          {options.map((opt) => {
            const isNew = opt.value === NEW_CITY_OPTION;
            const isSelected = !isNew && opt.value === value;
            return (
              <li
                key={opt.value}
                role="option"
                aria-selected={isSelected}
                className={
                  isNew
                    ? 'border-t border-stone-gray/30 mt-1 pt-1'
                    : undefined
                }
              >
                <button
                  type="button"
                  onClick={() => {
                    onChange(opt.value);
                    setOpen(false);
                  }}
                  className={
                    'w-full flex items-center gap-3 px-3.5 py-2.5 text-left text-sm ' +
                    // 2026-12-04 LAF-164: New city… matches Bali/Berlin row color
                    // (off-white), not beaming-orange; selected city stays orange.
                    (isSelected
                      ? 'bg-beaming-orange/15 text-beaming-orange'
                      : 'text-off-white hover:bg-midnight')
                  }
                >
                  {isNew ? (
                    <FiPlus className="w-4 h-4 shrink-0" />
                  ) : null}
                  <span className="min-w-0 flex-1 truncate font-medium">
                    {opt.label}
                  </span>
                  {isNew ? (
                    <span className="w-4 shrink-0" aria-hidden />
                  ) : (
                    <>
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
                    </>
                  )}
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
};

export default ManageAccountsCitySelect;
