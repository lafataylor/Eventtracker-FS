// Shared Tag chip look for list cards and event detail (LAF-158).
// Keep one class pair so detail / flyer surfaces match list view —
// do not invent a second chip style.
//
// LAF-205 (2026-12-06): min-w-0 max-w-full truncate — long offering
// labels (e.g. "Cover $200…") used to keep shrink-0 + nowrap and spill
// past half-width duplicate-review cells / the orange ring. Short chips
// still wrap via the parent flex-wrap; only labels wider than the cell
// get an ellipsis.

export const DESKTOP_LIST_CHIP_CLASS =
  'text-[11px] text-mist-white bg-[#353432] rounded-md px-2.5 py-[3px] whitespace-nowrap min-w-0 max-w-full truncate';

export const MOBILE_LIST_CHIP_CLASS =
  'text-[10px] text-mist-white/80 bg-[#353432] rounded-md px-1.5 py-[2px] whitespace-nowrap min-w-0 max-w-full truncate';
