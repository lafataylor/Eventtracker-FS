// Day-section body under the orange header.
//
// List, grid, and masonry share this wrapper: rounded-b-xl + overflow-clip,
// with p-0 pt-5 so flyers sit flush. 2026-12-22: that left the last row on
// the clip. On a phone grid the 12px corner cut the bottom-left of the
// first venue letter (Pappy, Zebulon). Keep the rounded look; pb-3 is that
// same 12px, so the last line clears the curve. List and masonry use the
// same wrapper, so they get the same room.

export type EventsSectionBodyOpts = {
  isList: boolean;
  isImageTile: boolean;
  hasEvents: boolean;
  showMap: boolean;
};

export function eventsSectionBodyClass(opts: EventsSectionBodyOpts): string {
  const tileBody =
    (opts.isList || opts.isImageTile) && opts.hasEvents && !opts.showMap;
  const pad = opts.showMap
    ? 'p-0 pt-0 mb-8'
    : tileBody
    ? 'p-0 pt-5 pb-3'
    : 'p-6 pt-8';
  return `-mt-2 rounded-b-xl overflow-clip relative z-0 ${pad}`;
}
