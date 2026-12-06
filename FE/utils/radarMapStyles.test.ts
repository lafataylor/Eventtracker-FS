// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { RADAR_MAP_STYLES } from './radarMapStyles.ts';

test('RADAR_MAP_STYLES suppresses POI and transit noise', () => {
  const poi = RADAR_MAP_STYLES.find((s) => s.featureType === 'poi' && !s.elementType);
  assert.ok(poi);
  assert.equal(poi?.stylers?.[0]?.visibility, 'off');

  const transit = RADAR_MAP_STYLES.find((s) => s.featureType === 'transit');
  assert.ok(transit);
  assert.equal(transit?.stylers?.[0]?.visibility, 'off');
});

test('RADAR_MAP_STYLES uses charcoal ground geometry', () => {
  const ground = RADAR_MAP_STYLES.find(
    (s) => !s.featureType && s.elementType === 'geometry'
  );
  assert.ok(ground);
  assert.equal(ground?.stylers?.[0]?.color, '#1c1c1c');
});

test('RADAR_MAP_STYLES keeps water dark (not bright default blue)', () => {
  const water = RADAR_MAP_STYLES.find(
    (s) => s.featureType === 'water' && s.elementType === 'geometry'
  );
  assert.ok(water);
  assert.equal(water?.stylers?.[0]?.color, '#0e1218');
});
