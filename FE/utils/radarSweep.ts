/**
 * Radar sweep math from the approved sharper-portrait prototype
 * (lafas-radar-sharper-portrait.html). Keep values identical so the
 * live map matches the signed-off animation.
 */

export const RADAR_PERIOD_MS = 8000;
export const RADAR_CENTER_X = 0.47;
export const RADAR_CENTER_Y = 0.57;
// Prototype pin width was w*40/1400 on a 1400-wide frame.
export const RADAR_PIN_WIDTH_RATIO = 40 / 1400;
export const RADAR_PIN_ASPECT = 1.25; // 4:5 portrait
export const RADAR_HIT_MS = 750;
export const RADAR_RING_COUNT = 4;
export const RADAR_RING_STEP = 0.28;

export type RadarLayout = {
  cx: number;
  cy: number;
  diameterPx: number;
  ringSizesPx: number[];
  pinWidthPx: number;
  pinHeightPx: number;
};

/**
 * Overlay geometry: sweep reaches every map corner; rings stay near center.
 * Pass originPx (container pixels of the city map center) so the sweep stays
 * pinned to that lat/lng through pan/zoom. Without it, fall back to the
 * prototype's fixed 47%/57% viewport fractions (static HTML only).
 */
export function radarLayout(
  width: number,
  height: number,
  originPx?: { x: number; y: number } | null
): RadarLayout {
  const w = Math.max(0, width);
  const h = Math.max(0, height);
  const hasOrigin =
    originPx != null &&
    Number.isFinite(originPx.x) &&
    Number.isFinite(originPx.y);
  const cx = hasOrigin ? (originPx as { x: number; y: number }).x : w * RADAR_CENTER_X;
  const cy = hasOrigin ? (originPx as { x: number; y: number }).y : h * RADAR_CENTER_Y;
  const corners: Array<[number, number]> = [
    [0, 0],
    [w, 0],
    [0, h],
    [w, h],
  ];
  const r = Math.max(0, ...corners.map(([x, y]) => Math.hypot(x - cx, y - cy)));
  const ringBase = Math.min(w * 0.38, h * 0.85);
  const ringSizesPx = Array.from({ length: RADAR_RING_COUNT }, (_, i) =>
    ringBase * (1 - i * RADAR_RING_STEP)
  );
  const pinWidthPx = w * RADAR_PIN_WIDTH_RATIO;
  return {
    cx,
    cy,
    diameterPx: 2 * r + 4,
    ringSizesPx,
    pinWidthPx,
    pinHeightPx: pinWidthPx * RADAR_PIN_ASPECT,
  };
}

/** Prototype angle: 0° at up, increasing clockwise via atan2(dx, -dy). */
export function pinAngleDeg(
  pinX: number,
  pinY: number,
  cx: number,
  cy: number
): number {
  return ((Math.atan2(pinX - cx, cy - pinY) * 180) / Math.PI + 360) % 360;
}

export function sweepAngleDeg(elapsedMs: number, periodMs = RADAR_PERIOD_MS): number {
  return (elapsedMs / periodMs) * 360;
}

/**
 * Returns the turn index when the beam crosses pinAngle between oldAngle
 * and newAngle (inclusive), or null if no new crossing this frame.
 * Mirrors the prototype tick() hit test.
 */
export function detectSweepCrossing(
  oldAngle: number,
  newAngle: number,
  pinAngle: number,
  lastTurn: number
): number | null {
  const turn = Math.floor((newAngle - pinAngle) / 360);
  const crossing = turn * 360 + pinAngle;
  if (
    turn >= 0 &&
    crossing >= oldAngle &&
    crossing <= newAngle &&
    turn !== lastTurn
  ) {
    return turn;
  }
  return null;
}

export function isRadarSettled(elapsedMs: number, periodMs = RADAR_PERIOD_MS): boolean {
  return elapsedMs >= periodMs;
}
