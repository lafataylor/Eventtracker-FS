/**
 * Coverage radius helpers for New city / Edit city (LAF-150).
 * One miles value biases alias discovery and out-of-region sort —
 * never used to keep/drop events.
 */

export const DEFAULT_COVERAGE_RADIUS_MILES = 20;
export const MIN_COVERAGE_RADIUS_MILES = 1;
export const MAX_COVERAGE_RADIUS_MILES = 100;

/** Statute mile → meters for Maps Circle radius. */
export const MILES_TO_METERS = 1609.344;

export function milesToMeters(miles: number): number {
  return miles * MILES_TO_METERS;
}

export function clampCoverageMiles(miles: number): number {
  if (Number.isNaN(miles)) return DEFAULT_COVERAGE_RADIUS_MILES;
  return Math.min(
    MAX_COVERAGE_RADIUS_MILES,
    Math.max(MIN_COVERAGE_RADIUS_MILES, Math.round(miles))
  );
}

/** Prominent slider label, e.g. "20 mi". */
export function formatCoverageMilesLabel(miles: number): string {
  const n = clampCoverageMiles(miles);
  return `${n} mi`;
}

/**
 * Resolve the single coverage miles value when opening Edit.
 * Prefer coverage_radius_miles, then out_of_region_miles, else default 20.
 */
export function resolveInitialCoverageMiles(
  coverage?: number | null,
  outOfRegion?: number | null
): number {
  if (typeof coverage === 'number' && !Number.isNaN(coverage) && coverage > 0) {
    return clampCoverageMiles(coverage);
  }
  if (
    typeof outOfRegion === 'number' &&
    !Number.isNaN(outOfRegion) &&
    outOfRegion > 0
  ) {
    return clampCoverageMiles(outOfRegion);
  }
  return DEFAULT_COVERAGE_RADIUS_MILES;
}
