// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import {
  applyRadarMapStyles,
  nudgeRadarMapTiles,
  RADAR_MAP_BACKGROUND,
  RADAR_MAP_STYLES,
  RADAR_ORANGE,
  shouldRevealRadarMap,
} from './radarMapStyles.ts';

test('Radar orange constant matches prefs / screenshot #FF9B45', () => {
  assert.equal(RADAR_ORANGE.toLowerCase(), '#ff9b45');
});

test('Radar map background matches charcoal shell', () => {
  assert.equal(RADAR_MAP_BACKGROUND.toLowerCase(), '#151515');
});

test('applyRadarMapStyles pushes muted styles and charcoal background', () => {
  const calls: google.maps.MapOptions[] = [];
  const map = {
    setOptions(opts: google.maps.MapOptions) {
      calls.push(opts);
    },
  };
  assert.equal(applyRadarMapStyles(map), true);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].backgroundColor, RADAR_MAP_BACKGROUND);
  assert.equal(calls[0].styles, RADAR_MAP_STYLES);
  assert.equal(applyRadarMapStyles(null), false);
});

test('nudgeRadarMapTiles zero-pans to refresh tiles without a gesture', () => {
  const pans: Array<[number, number]> = [];
  const map = {
    panBy(x: number, y: number) {
      pans.push([x, y]);
    },
  };
  assert.equal(nudgeRadarMapTiles(map), true);
  assert.deepEqual(pans, [[0, 0]]);
  assert.equal(nudgeRadarMapTiles({}), false);
});

test('shouldRevealRadarMap waits for styles and idle', () => {
  assert.equal(shouldRevealRadarMap(false, false), false);
  assert.equal(shouldRevealRadarMap(true, false), false);
  assert.equal(shouldRevealRadarMap(false, true), false);
  assert.equal(shouldRevealRadarMap(true, true), true);
});

test('radar.css rings use radar-ring not Tailwind ring, and stay orange', () => {
  const css = readFileSync(join(process.cwd(), 'styles/radar.css'), 'utf8');
  assert.match(css, /\.radar-view \.radar-ring\s*\{/);
  assert.match(css, /rgba\(255,\s*155,\s*69/);
  assert.doesNotMatch(css, /\.radar-view \.ring\s*\{/);
  assert.match(css, /radar-styles-ready/);
  assert.match(css, /--radar-orange:\s*#ff9b45/i);
});

test('RadarOverlay className is radar-ring (avoids Tailwind blue .ring)', () => {
  const src = readFileSync(
    join(process.cwd(), 'components/Dashboard/RadarOverlay.tsx'),
    'utf8'
  );
  assert.match(src, /className=["']radar-ring["']/);
  assert.doesNotMatch(src, /className=["']ring["']/);
});

test('EventsSection gates Radar styles without ColorScheme prop', () => {
  const src = readFileSync(
    join(process.cwd(), 'components/Dashboard/EventsSection.tsx'),
    'utf8'
  );
  assert.match(src, /RadarMapStyleGate/);
  assert.match(src, /RenderingType\.RASTER/);
  assert.match(src, /RADAR_MAP_STYLES/);
  assert.match(src, /RADAR_MAP_BACKGROUND/);
  assert.doesNotMatch(
    src,
    /import\s*\{[^}]*\bColorScheme\b[^}]*\}\s*from\s*['"]@vis\.gl\/react-google-maps['"]/
  );
  assert.doesNotMatch(src, /colorScheme=/);
});
