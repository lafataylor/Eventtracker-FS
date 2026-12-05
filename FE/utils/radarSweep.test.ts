// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  RADAR_CENTER_X,
  RADAR_CENTER_Y,
  RADAR_PERIOD_MS,
  RADAR_PIN_REF_ZOOM,
  RADAR_PIN_SCALE_MAX,
  RADAR_PIN_SCALE_MIN,
  detectSweepCrossing,
  isRadarSettled,
  pinAngleDeg,
  radarLayout,
  radarPinScale,
  shouldRestartRadarSweep,
  sweepAngleDeg,
} from './radarSweep.ts';

test('radarLayout extends diameter to every map corner', () => {
  const { cx, cy, diameterPx, ringSizesPx, pinWidthPx, pinHeightPx } =
    radarLayout(1400, 404);

  assert.equal(cx, 1400 * RADAR_CENTER_X);
  assert.equal(cy, 404 * RADAR_CENTER_Y);

  const corners: Array<[number, number]> = [
    [0, 0],
    [1400, 0],
    [0, 404],
    [1400, 404],
  ];
  const maxR = Math.max(
    ...corners.map(([x, y]) => Math.hypot(x - cx, y - cy))
  );
  assert.equal(diameterPx, 2 * maxR + 4);

  // Rings stay concentrated near center (not edge-to-edge).
  const ringBase = Math.min(1400 * 0.38, 404 * 0.85);
  assert.ok(ringSizesPx[0] < diameterPx);
  assert.equal(ringSizesPx[0], ringBase);
  assert.equal(ringSizesPx.length, 4);

  // Prototype pin size on a 1400-wide frame; 4:5 portrait.
  assert.equal(pinWidthPx, 40);
  assert.equal(pinHeightPx, 50);
});

test('radarLayout pins origin to city-center pixels, not viewport fractions', () => {
  // After pan/zoom the served city center can sit anywhere in the container
  // (or even off-screen). Sweep geometry must follow that pixel, not 47%/57%.
  const origin = { x: 80, y: 420 };
  const layout = radarLayout(390, 500, origin);
  assert.equal(layout.cx, 80);
  assert.equal(layout.cy, 420);
  assert.notEqual(layout.cx, 390 * RADAR_CENTER_X);
  assert.notEqual(layout.cy, 500 * RADAR_CENTER_Y);

  const corners: Array<[number, number]> = [
    [0, 0],
    [390, 0],
    [0, 500],
    [390, 500],
  ];
  const maxR = Math.max(
    ...corners.map(([x, y]) => Math.hypot(x - origin.x, y - origin.y))
  );
  assert.equal(layout.diameterPx, 2 * maxR + 4);

  // Null/undefined origin keeps prototype fraction fallback.
  const fallback = radarLayout(390, 500, null);
  assert.equal(fallback.cx, 390 * RADAR_CENTER_X);
  assert.equal(fallback.cy, 500 * RADAR_CENTER_Y);
});

test('sweepAngleDeg matches 8s full rotation', () => {
  assert.equal(sweepAngleDeg(0), 0);
  assert.equal(sweepAngleDeg(RADAR_PERIOD_MS), 360);
  assert.equal(sweepAngleDeg(RADAR_PERIOD_MS / 2), 180);
  assert.equal(isRadarSettled(RADAR_PERIOD_MS - 1), false);
  assert.equal(isRadarSettled(RADAR_PERIOD_MS), true);
});

test('pinAngleDeg uses prototype atan2 convention (0° up)', () => {
  // Directly above center → 0°.
  assert.ok(Math.abs(pinAngleDeg(100, 0, 100, 100) - 0) < 1e-9);
  // Directly to the right → 90°.
  assert.ok(Math.abs(pinAngleDeg(200, 100, 100, 100) - 90) < 1e-9);
  // Directly below → 180°.
  assert.ok(Math.abs(pinAngleDeg(100, 200, 100, 100) - 180) < 1e-9);
});

test('detectSweepCrossing fires once per turn when beam passes pin', () => {
  const pin = 45;
  // First sweep into the pin.
  assert.equal(detectSweepCrossing(40, 50, pin, -1), 0);
  // Same turn already recorded → no re-hit.
  assert.equal(detectSweepCrossing(40, 50, pin, 0), null);
  // Second full rotation crossing.
  assert.equal(detectSweepCrossing(400, 410, pin, 0), 1);
});

test('distant pins still get crossings (angle-only, no range gate)', () => {
  // Same bearing at two radii (prototype hit test is angle-only).
  const near = pinAngleDeg(110, 90, 100, 100);
  const far = pinAngleDeg(400, -200, 100, 100);
  assert.ok(Math.abs(near - far) < 1e-9);
  assert.equal(detectSweepCrossing(far - 2, far + 2, far, -1), 0);
  // A different bearing also hits when the beam crosses it.
  const other = pinAngleDeg(200, 100, 100, 100);
  assert.ok(Math.abs(other - far) > 1);
  assert.equal(detectSweepCrossing(other - 2, other + 2, other, -1), 0);
});

test('radarPinScale grows on zoom-in and shrinks on zoom-out', () => {
  assert.equal(radarPinScale(RADAR_PIN_REF_ZOOM), 1);
  assert.equal(radarPinScale(RADAR_PIN_REF_ZOOM + 1), 2);
  assert.equal(radarPinScale(RADAR_PIN_REF_ZOOM - 1), 0.5);
  assert.equal(radarPinScale(null), 1);
  assert.equal(radarPinScale(RADAR_PIN_REF_ZOOM + 10), RADAR_PIN_SCALE_MAX);
  assert.equal(radarPinScale(RADAR_PIN_REF_ZOOM - 10), RADAR_PIN_SCALE_MIN);
});

test('radarLayout pin size tracks map zoom', () => {
  const atRef = radarLayout(1400, 404, null, RADAR_PIN_REF_ZOOM);
  assert.equal(atRef.pinWidthPx, 40);
  assert.equal(atRef.pinHeightPx, 50);

  const zoomedIn = radarLayout(1400, 404, null, RADAR_PIN_REF_ZOOM + 1);
  assert.equal(zoomedIn.pinWidthPx, 80);
  assert.equal(zoomedIn.pinHeightPx, 100);

  const zoomedOut = radarLayout(1400, 404, null, RADAR_PIN_REF_ZOOM - 1);
  assert.equal(zoomedOut.pinWidthPx, 20);
  assert.equal(zoomedOut.pinHeightPx, 25);
});

// LA flash → CDMX settle must restart the strong sweep (drop .settled).
test('shouldRestartRadarSweep when origin moves from LA to Mexico City', () => {
  const la = { lat: 34.0522, lng: -118.2437 };
  const cdmx = { lat: 19.4326, lng: -99.1332 };
  assert.equal(shouldRestartRadarSweep(la, cdmx), true);
  assert.equal(shouldRestartRadarSweep(null, cdmx), true);
  assert.equal(shouldRestartRadarSweep(cdmx, cdmx), false);
  assert.equal(shouldRestartRadarSweep(cdmx, null), false);
});
