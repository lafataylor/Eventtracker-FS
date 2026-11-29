import React from 'react';
import { Option } from '../interface/filterInterface';
import { closePopup } from '../store/actions/popup';
import { useStore } from '../store/store';
import {
  SortOverlayLayout,
  sortOverlayPanelClass,
} from '../utils/adminEventsSortFilter';

interface SortOverlayProps {
  hide: Function;
  value: Option;
  onChange: Function;
  options?: Option[];
  isHidden?: boolean;
  /** popover = absolute menu under Sort (default). inline = sheet block. */
  layout?: SortOverlayLayout;
}

const SortOverlay = ({
  hide,
  value,
  onChange,
  options,
  isHidden,
  layout = 'popover',
}: SortOverlayProps) => {
  const [, dispatch] = useStore();

  const sortOptions: Option[] = options
    ? options
    : [
        { value: 'timestamp_asc', label: 'Event Date (Soonest first)' },
        { value: 'timestamp_desc', label: 'Event Date (Furthest first)' },
        { value: 'created_at_asc', label: 'Date Added (Soonest first)' },
        { value: 'created_at_desc', label: 'Date Added (Furthest first)' },
      ];

  const handleOptionClick = (option: Option) => {
    onChange(option);
    hide();
  };

  if (isHidden) {
    return null;
  }

  return (
    <div
      className={sortOverlayPanelClass(layout)}
      role="menu"
      aria-label="Sort options"
      onClick={(e) => {
        e.stopPropagation();
        closePopup()(dispatch);
      }}
    >
      <div className="w-full flex flex-col gap-1 overflow-y-auto max-h-60">
        {sortOptions.map((option) => (
          <div
            key={option.value}
            role="menuitem"
            onClick={() => handleOptionClick(option)}
            className={`p-2 mr-1 rounded-lg cursor-pointer  ${
              value?.value === option.value
                ? 'bg-beaming-orange'
                : 'hover:bg-beaming-orange'
            }`}
          >
            {option.label}
          </div>
        ))}
      </div>
    </div>
  );
};

export default SortOverlay;
