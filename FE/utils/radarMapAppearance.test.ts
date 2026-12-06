// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import {
  RADAR_MAP_BACKGROUND,
  RADAR_MAP_STYLES,
  RADAR_ORANGE,
} from './radarMapStyles.ts';
import {
  DEMO_GOOGLE_MAPS_MAP_ID,
  mapIdForEventsMap,
} from './googleMapsMapId.ts';

test('Radar orange constant matches prefs / screenshot #FF9B45', () => {
  assert.equal(RADAR_ORANGE.toLowerCase(), '#ff9b45');
});

test('Radar map background matches charcoal shell', () => {
  assert.equal(RADAR_MAP_BACKGROUND.toLowerCase(), '#151515');
});

test('mapIdForEventsMap omits mapId on Radar so JSON styles can apply', () => {
  assert.equal(mapIdForEventsMap(true), undefined);
  assert.equal(mapIdForEventsMap(false), DEMO_GOOGLE_MAPS_MAP_ID);
});

test('radar.css rings use radar-ring not Tailwind ring, and stay orange', () => {
  const css = readFileSync(join(process.cwd(), 'styles/radar.css'), 'utf8');
  assert.match(css, /\.radar-view \.radar-ring\s*\{/);
  assert.match(css, /rgba\(255,\s*155,\s*69/);
  assert.doesNotMatch(css, /\.radar-view \.ring\s*\{/);
  // #172 hide-until-idle gate removed — styles stick without mapId.
  assert.doesNotMatch(css, /radar-styles-ready/);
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

test('EventsSection Radar omits mapId, uses HtmlMapMarker, keeps JSON styles', () => {
  const src = readFileSync(
    join(process.cwd(), 'components/Dashboard/EventsSection.tsx'),
    'utf8'
  );
  assert.match(src, /HtmlMapMarker/);
  assert.match(src, /mapIdForEventsMap/);
  assert.match(src, /RenderingType\.RASTER/);
  assert.match(src, /RADAR_MAP_STYLES/);
  assert.match(src, /RADAR_MAP_BACKGROUND/);
  assert.doesNotMatch(src, /RadarMapStyleGate/);
  assert.doesNotMatch(
    src,
    /import\s*\{[^}]*\bColorScheme\b[^}]*\}\s*from\s*['"]@vis\.gl\/react-google-maps['"]/
  );
  assert.doesNotMatch(src, /colorScheme=/);
});

test('HtmlMapMarker is an OverlayView portal (no advanced pin import)', () => {
  const src = readFileSync(
    join(process.cwd(), 'components/Dashboard/HtmlMapMarker.tsx'),
    'utf8'
  );
  assert.match(src, /OverlayView/);
  assert.match(src, /createPortal/);
  assert.match(src, /overlayMouseTarget/);
  assert.match(src, /from\s+['"]@vis\.gl\/react-google-maps['"]/);
  assert.equal(
    (src.match(/from\s+['"]@vis\.gl\/react-google-maps['"]/g) || []).length,
    1
  );
  assert.match(src, /import\s+\{\s*useMap\s*\}\s+from\s+['"]@vis\.gl\/react-google-maps['"]/);
});

test('RADAR_MAP_STYLES still exports muted charcoal ground', () => {
  const ground = RADAR_MAP_STYLES.find(
    (s) => s.featureType === 'landscape' && s.elementType === 'geometry'
  );
  assert.ok(ground);
  assert.equal(ground?.stylers?.[0]?.color, '#1a1a1a');
});
